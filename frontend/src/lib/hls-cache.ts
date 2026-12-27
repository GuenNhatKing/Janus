import Hls, {
  type HlsConfig,
  type Level,
  type Loader,
  type LoaderCallbacks,
  type LoaderConfiguration,
  type LoaderContext,
  type LoaderStats,
} from 'hls.js'

const QUALITY_STORAGE_KEY = 'janus.player_quality'
const MAX_SEGMENT_CACHE_BYTES = 180 * 1024 * 1024
const PLAYLIST_EXPIRY_SKEW_MS = 30_000
const DEFAULT_PLAYLIST_TTL_MS = 20 * 60_000
const DEFAULT_AUTO_MAX_HEIGHT = 720
const PREFETCH_CONCURRENCY = 3

const PLAYLIST_KEY_REGEX =
  /\/api\/v1\/videos\/([0-9a-f-]+)\/hls\/(master\.m3u8|\d+p\/index\.m3u8)/i
const SEGMENT_KEY_REGEX =
  /\/hls\/([0-9a-f-]+)\/(\d+p\/segment_\d+\.ts)(?:$|\?)/i
const PROFILE_FROM_SEGMENT_REGEX = /^(\d+p)\//
const PROFILE_FROM_LEVEL_URL_REGEX = /\/(\d+)p\/index\.m3u8(?:$|\?)/

export type QualityPref = 'auto' | number

export interface QualityLevel {
  index: number
  resolution: number
  bitrate: number
  label: string
}

export interface HlsTimeRangeMs {
  startMs: number
  endMs: number | null
}

function readStoredQuality(): QualityPref {
  try {
    const raw = localStorage.getItem(QUALITY_STORAGE_KEY)
    if (!raw || raw === 'auto') return 'auto'
    const parsed = Number(raw)
    if (Number.isInteger(parsed) && parsed > 0) return parsed
    return 'auto'
  } catch {
    return 'auto'
  }
}

let currentQualityPref: QualityPref =
  typeof window === 'undefined' ? 'auto' : readStoredQuality()

const qualityPrefListeners = new Set<() => void>()

export function getQualityPref(): QualityPref {
  return currentQualityPref
}

export function subscribeQualityPref(listener: () => void): () => void {
  qualityPrefListeners.add(listener)
  return () => {
    qualityPrefListeners.delete(listener)
  }
}

export function saveQualityPref(next: QualityPref): void {
  currentQualityPref = next
  try {
    localStorage.setItem(QUALITY_STORAGE_KEY, String(next))
  } catch {
    // Ignore storage errors (e.g. privacy mode or quota exceeded).
  }
  for (const listener of qualityPrefListeners) listener()
}

export function parseQualityLevels(levels: Level[]): QualityLevel[] {
  const items: QualityLevel[] = levels.map((level, index) => {
    const urlPath = level.url[0] ?? ''
    const urlMatch = PROFILE_FROM_LEVEL_URL_REGEX.exec(urlPath)
    const fromUrl = urlMatch ? Number(urlMatch[1]) : 0
    const fromDimensions =
      level.width > 0 && level.height > 0
        ? Math.min(level.width, level.height)
        : Math.max(level.height, level.width, 0)
    const resolution = fromUrl > 0 ? fromUrl : fromDimensions
    const label =
      resolution > 0
        ? `${resolution}p`
        : level.bitrate > 0
          ? `${Math.round(level.bitrate / 1000)} kbps`
          : `Mức ${index + 1}`
    return {
      index,
      resolution,
      bitrate: level.bitrate || 0,
      label,
    }
  })

  const byLabel = new Map<string, QualityLevel>()
  for (const item of items) {
    const existing = byLabel.get(item.label)
    if (!existing || item.bitrate > existing.bitrate) {
      byLabel.set(item.label, item)
    }
  }

  return Array.from(byLabel.values()).sort(
    (a, b) => b.resolution - a.resolution || b.bitrate - a.bitrate,
  )
}

export function resolveLevelIndex(levels: QualityLevel[], pref: QualityPref): number {
  if (pref === 'auto' || levels.length === 0) return -1
  const exact = levels.find((item) => item.resolution === pref)
  if (exact) return exact.index
  const lowerOrEqual = levels.find((item) => item.resolution > 0 && item.resolution <= pref)
  if (lowerOrEqual) return lowerOrEqual.index
  return levels[levels.length - 1].index
}

export function resolveDefaultAutoLevelIndex(levels: QualityLevel[]): number {
  if (levels.length === 0) return -1
  const exact = levels.find((item) => item.resolution === DEFAULT_AUTO_MAX_HEIGHT)
  if (exact) return exact.index
  const lowerOrEqual = levels.find(
    (item) => item.resolution > 0 && item.resolution <= DEFAULT_AUTO_MAX_HEIGHT,
  )
  if (lowerOrEqual) return lowerOrEqual.index
  return levels[levels.length - 1].index
}

interface PlaylistCacheEntry {
  videoId: string
  key: string
  data: string
  expiresAtMs: number
  lastAccessed: number
}

interface SegmentCacheEntry {
  videoId: string
  key: string
  data: ArrayBuffer
  byteLength: number
  isFirstSegment: boolean
  lastAccessed: number
}

let accessCounter = 0
let totalSegmentBytes = 0

const playlistCache = new Map<string, PlaylistCacheEntry>()
const segmentCache = new Map<string, SegmentCacheEntry>()
const inflightPlaylists = new Map<string, Promise<string>>()
const inflightSegments = new Map<string, Promise<ArrayBuffer>>()
const prefetchedProfileByVideo = new Map<string, string>()
const pinnedScopes = new Map<string, Set<string>>()

function nextAccessTick(): number {
  accessCounter += 1
  return accessCounter
}

function extractVideoIdFromUrl(url: string): string | null {
  const playlistMatch = PLAYLIST_KEY_REGEX.exec(url)
  if (playlistMatch) return playlistMatch[1].toLowerCase()
  const segmentMatch = SEGMENT_KEY_REGEX.exec(url)
  if (segmentMatch) return segmentMatch[1].toLowerCase()
  return null
}

function getPlaylistCacheInfo(
  url: string,
): { key: string; videoId: string; path: string } | null {
  const match = PLAYLIST_KEY_REGEX.exec(url)
  if (!match) return null
  const videoId = match[1].toLowerCase()
  const path = match[2].toLowerCase()
  return {
    key: `playlist:${videoId}:${path}`,
    videoId,
    path,
  }
}

function getSegmentCacheInfo(
  url: string,
): { key: string; videoId: string; segmentPath: string; profile: string; isFirstSegment: boolean } | null {
  const match = SEGMENT_KEY_REGEX.exec(url)
  if (!match) return null
  const videoId = match[1].toLowerCase()
  const segmentPath = match[2].toLowerCase()
  const profileMatch = PROFILE_FROM_SEGMENT_REGEX.exec(segmentPath)
  const profile = profileMatch ? profileMatch[1] : ''
  return {
    key: `segment:${videoId}:${segmentPath}`,
    videoId,
    segmentPath,
    profile,
    isFirstSegment: segmentPath.endsWith('/segment_00000.ts'),
  }
}

function getPlaylistExpiryMs(url: string): number {
  try {
    const parsed = new URL(url, window.location.origin)
    const token = parsed.searchParams.get('token')
    if (token) {
      const parts = token.split('.')
      if (parts.length >= 2) {
        const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/')
        const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), '=')
        const payload = JSON.parse(atob(padded)) as { exp?: unknown }
        if (typeof payload.exp === 'number' && Number.isFinite(payload.exp)) {
          return payload.exp * 1000 - PLAYLIST_EXPIRY_SKEW_MS
        }
      }
    }
  } catch {
    // Fallback to conservative default TTL if token cannot be decoded.
  }
  return Date.now() + DEFAULT_PLAYLIST_TTL_MS
}

function isVideoPinned(videoId: string): boolean {
  for (const ids of pinnedScopes.values()) {
    if (ids.has(videoId)) return true
  }
  return false
}

export function setPinnedVideos(scope: string, videoIds: Iterable<string>): void {
  const next = new Set<string>()
  for (const id of videoIds) {
    if (id) next.add(id.toLowerCase())
  }
  pinnedScopes.set(scope, next)
}

export function clearPinnedScope(scope: string): void {
  pinnedScopes.delete(scope)
}

export function invalidateVideoPlaylists(videoIdOrUrl: string): void {
  const videoId = (extractVideoIdFromUrl(videoIdOrUrl) ?? videoIdOrUrl).toLowerCase()
  for (const [key, entry] of playlistCache.entries()) {
    if (entry.videoId === videoId) {
      playlistCache.delete(key)
    }
  }
}

export function getPrefetchedLevelIndex(
  videoIdOrUrl: string,
  levels: QualityLevel[],
): number {
  const videoId = (extractVideoIdFromUrl(videoIdOrUrl) ?? videoIdOrUrl).toLowerCase()
  const profile = prefetchedProfileByVideo.get(videoId)
  if (!profile) return -1
  const match = levels.find((item) => item.label.toLowerCase() === profile)
  return match ? match.index : -1
}

function getCachedPlaylist(key: string): string | null {
  const entry = playlistCache.get(key)
  if (!entry) return null
  if (Date.now() >= entry.expiresAtMs) {
    playlistCache.delete(key)
    return null
  }
  entry.lastAccessed = nextAccessTick()
  return entry.data
}

function setCachedPlaylist(url: string, data: string): void {
  const info = getPlaylistCacheInfo(url)
  if (!info) return
  const expiresAtMs = getPlaylistExpiryMs(url)
  if (expiresAtMs <= Date.now()) return
  playlistCache.set(info.key, {
    videoId: info.videoId,
    key: info.key,
    data,
    expiresAtMs,
    lastAccessed: nextAccessTick(),
  })
}

function getCachedSegment(key: string): ArrayBuffer | null {
  const entry = segmentCache.get(key)
  if (!entry) return null
  entry.lastAccessed = nextAccessTick()
  return entry.data.slice(0)
}

function evictSegmentsIfNeeded(): void {
  if (totalSegmentBytes <= MAX_SEGMENT_CACHE_BYTES) return

  const entries = Array.from(segmentCache.values())
  const unpinnedNonFirst: SegmentCacheEntry[] = []
  const unpinnedFirst: SegmentCacheEntry[] = []
  const pinned: SegmentCacheEntry[] = []

  for (const entry of entries) {
    if (isVideoPinned(entry.videoId)) {
      pinned.push(entry)
    } else if (entry.isFirstSegment) {
      unpinnedFirst.push(entry)
    } else {
      unpinnedNonFirst.push(entry)
    }
  }

  const byAge = (a: SegmentCacheEntry, b: SegmentCacheEntry) => a.lastAccessed - b.lastAccessed
  unpinnedNonFirst.sort(byAge)
  unpinnedFirst.sort(byAge)
  pinned.sort(byAge)

  const candidates = [...unpinnedNonFirst, ...unpinnedFirst, ...pinned]
  for (const entry of candidates) {
    if (totalSegmentBytes <= MAX_SEGMENT_CACHE_BYTES) break
    if (segmentCache.delete(entry.key)) {
      totalSegmentBytes = Math.max(0, totalSegmentBytes - entry.byteLength)
    }
  }
}

function setCachedSegment(url: string, data: ArrayBuffer): void {
  const info = getSegmentCacheInfo(url)
  if (!info) return
  const copy = data.slice(0)
  const existing = segmentCache.get(info.key)
  if (existing) {
    totalSegmentBytes = Math.max(0, totalSegmentBytes - existing.byteLength)
  }
  segmentCache.set(info.key, {
    videoId: info.videoId,
    key: info.key,
    data: copy,
    byteLength: copy.byteLength,
    isFirstSegment: info.isFirstSegment,
    lastAccessed: nextAccessTick(),
  })
  totalSegmentBytes += copy.byteLength
  if (info.isFirstSegment && info.profile) {
    prefetchedProfileByVideo.set(info.videoId, info.profile)
  }
  evictSegmentsIfNeeded()
}

function createEmptyStats(): LoaderStats {
  return {
    aborted: false,
    loaded: 0,
    retry: 0,
    total: 0,
    chunkCount: 0,
    bwEstimate: 0,
    loading: { start: 0, first: 0, end: 0 },
    parsing: { start: 0, end: 0 },
    buffering: { start: 0, first: 0, end: 0 },
  }
}

function markCacheHitStats(stats: LoaderStats, size: number): void {
  const now = performance.now()
  stats.aborted = false
  stats.loaded = size
  stats.total = size
  stats.chunkCount = 1
  stats.loading = {
    start: now,
    first: now + 0.5,
    end: now + 1,
  }
}

export class CachedHlsLoader implements Loader<LoaderContext> {
  context: LoaderContext | null = null
  stats: LoaderStats = createEmptyStats()
  private inner: Loader<LoaderContext>
  private aborted = false
  private destroyed = false

  constructor(config: HlsConfig) {
    const BaseLoader = Hls.DefaultConfig.loader
    this.inner = new BaseLoader(config) as Loader<LoaderContext>
  }

  destroy(): void {
    this.destroyed = true
    this.aborted = true
    this.inner.destroy()
  }

  abort(): void {
    this.aborted = true
    this.stats.aborted = true
    this.inner.abort()
  }

  getCacheAge(): number | null {
    return this.inner.getCacheAge?.() ?? null
  }

  getResponseHeader(name: string): string | null {
    return this.inner.getResponseHeader?.(name) ?? null
  }

  load(
    context: LoaderContext,
    config: LoaderConfiguration,
    callbacks: LoaderCallbacks<LoaderContext>,
  ): void {
    this.context = context
    this.aborted = false
    this.stats = createEmptyStats()

    if (context.rangeStart !== undefined || context.rangeEnd !== undefined) {
      this.inner.load(context, config, callbacks)
      return
    }

    const isPlaylist =
      (context.type === 'manifest' || context.type === 'level') &&
      context.responseType === 'text'
    const isSegment =
      context.type === 'media-fragment' && context.responseType === 'arraybuffer'

    if (isPlaylist) {
      const info = getPlaylistCacheInfo(context.url)
      if (info) {
        const cached = getCachedPlaylist(info.key)
        if (cached !== null) {
          this.deliverCachedText(context, callbacks, cached)
          return
        }
        const pending = inflightPlaylists.get(info.key)
        if (pending) {
          pending
            .then((text) => {
              if (!this.aborted && !this.destroyed) {
                this.deliverCachedText(context, callbacks, text)
              }
            })
            .catch(() => {
              if (!this.aborted && !this.destroyed) {
                this.loadFromInnerAndCache(context, config, callbacks, 'playlist')
              }
            })
          return
        }
        this.loadFromInnerAndCache(context, config, callbacks, 'playlist')
        return
      }
    }

    if (isSegment) {
      const info = getSegmentCacheInfo(context.url)
      if (info) {
        const cached = getCachedSegment(info.key)
        if (cached !== null) {
          this.deliverCachedBuffer(context, callbacks, cached)
          return
        }
        const pending = inflightSegments.get(info.key)
        if (pending) {
          pending
            .then((buffer) => {
              if (!this.aborted && !this.destroyed) {
                this.deliverCachedBuffer(context, callbacks, buffer.slice(0))
              }
            })
            .catch(() => {
              if (!this.aborted && !this.destroyed) {
                this.loadFromInnerAndCache(context, config, callbacks, 'segment')
              }
            })
          return
        }
        this.loadFromInnerAndCache(context, config, callbacks, 'segment')
        return
      }
    }

    this.inner.load(context, config, callbacks)
  }

  private deliverCachedText(
    context: LoaderContext,
    callbacks: LoaderCallbacks<LoaderContext>,
    text: string,
  ): void {
    queueMicrotask(() => {
      if (this.aborted || this.destroyed) return
      markCacheHitStats(this.stats, text.length)
      callbacks.onSuccess(
        { url: context.url, data: text, code: 200 },
        this.stats,
        context,
        null,
      )
    })
  }

  private deliverCachedBuffer(
    context: LoaderContext,
    callbacks: LoaderCallbacks<LoaderContext>,
    buffer: ArrayBuffer,
  ): void {
    queueMicrotask(() => {
      if (this.aborted || this.destroyed) return
      markCacheHitStats(this.stats, buffer.byteLength)
      callbacks.onSuccess(
        { url: context.url, data: buffer, code: 200 },
        this.stats,
        context,
        null,
      )
    })
  }

  private loadFromInnerAndCache(
    context: LoaderContext,
    config: LoaderConfiguration,
    callbacks: LoaderCallbacks<LoaderContext>,
    kind: 'playlist' | 'segment',
  ): void {
    const wrappedCallbacks: LoaderCallbacks<LoaderContext> = {
      ...callbacks,
      onSuccess: (response, stats, ctx, networkDetails) => {
        if (kind === 'playlist' && typeof response.data === 'string') {
          setCachedPlaylist(ctx.url, response.data)
        } else if (kind === 'segment' && response.data instanceof ArrayBuffer) {
          setCachedSegment(ctx.url, response.data)
        }
        callbacks.onSuccess(response, stats, ctx, networkDetails)
      },
    }
    this.inner.load(context, config, wrappedCallbacks)
  }
}

interface ParsedMasterVariant {
  url: string
  width: number
  height: number
  bitrate: number
  resolution: number
}

function parseMasterVariants(content: string, masterUrl: string): ParsedMasterVariant[] {
  const lines = content.split(/\r?\n/)
  const variants: ParsedMasterVariant[] = []
  let pendingAttrs: string | null = null

  for (const rawLine of lines) {
    const line = rawLine.trim()
    if (!line) continue
    if (line.startsWith('#EXT-X-STREAM-INF:')) {
      pendingAttrs = line.slice('#EXT-X-STREAM-INF:'.length)
      continue
    }
    if (line.startsWith('#')) continue
    if (pendingAttrs !== null) {
      const bwMatch = /BANDWIDTH=(\d+)/i.exec(pendingAttrs)
      const resMatch = /RESOLUTION=(\d+)x(\d+)/i.exec(pendingAttrs)
      const width = resMatch ? Number(resMatch[1]) : 0
      const height = resMatch ? Number(resMatch[2]) : 0
      let resolvedUrl = line
      try {
        resolvedUrl = new URL(line, masterUrl).toString()
      } catch {
        // Keep raw URI if URL resolution fails.
      }
      const urlProfileMatch = PROFILE_FROM_LEVEL_URL_REGEX.exec(resolvedUrl)
      const fromUrl = urlProfileMatch ? Number(urlProfileMatch[1]) : 0
      const fromDimensions =
        width > 0 && height > 0 ? Math.min(width, height) : Math.max(width, height, 0)
      variants.push({
        url: resolvedUrl,
        width,
        height,
        bitrate: bwMatch ? Number(bwMatch[1]) : 0,
        resolution: fromUrl > 0 ? fromUrl : fromDimensions,
      })
      pendingAttrs = null
    }
  }
  return variants
}

function pickVariantForPrefetch(
  variants: ParsedMasterVariant[],
  pref: QualityPref,
): ParsedMasterVariant | null {
  if (variants.length === 0) return null
  const levels: QualityLevel[] = variants.map((variant, index) => ({
    index,
    resolution: variant.resolution,
    bitrate: variant.bitrate,
    label: variant.resolution > 0 ? `${variant.resolution}p` : `Mức ${index + 1}`,
  }))
  const sorted = [...levels].sort(
    (a, b) => b.resolution - a.resolution || b.bitrate - a.bitrate,
  )
  const targetIdx =
    pref === 'auto'
      ? resolveDefaultAutoLevelIndex(sorted)
      : resolveLevelIndex(sorted, pref)
  if (targetIdx < 0) return variants[0]
  return variants[targetIdx] ?? variants[0]
}

interface ParsedSegmentEntry {
  url: string
  startSec: number
  endSec: number
}

function parseMediaSegments(content: string, playlistUrl: string): ParsedSegmentEntry[] {
  const lines = content.split(/\r?\n/)
  const segments: ParsedSegmentEntry[] = []
  let pendingDuration: number | null = null
  let cursorSec = 0

  for (const rawLine of lines) {
    const line = rawLine.trim()
    if (!line) continue
    if (line.startsWith('#EXTINF:')) {
      const durStr = line.slice('#EXTINF:'.length).split(',')[0]?.trim() ?? ''
      const dur = Number(durStr)
      pendingDuration = Number.isFinite(dur) && dur >= 0 ? dur : 0
      continue
    }
    if (line.startsWith('#')) continue
    let resolvedUrl = line
    try {
      resolvedUrl = new URL(line, playlistUrl).toString()
    } catch {
      // Keep raw URI if URL resolution fails.
    }
    const duration = pendingDuration ?? 0
    segments.push({
      url: resolvedUrl,
      startSec: cursorSec,
      endSec: cursorSec + duration,
    })
    cursorSec += duration
    pendingDuration = null
  }

  return segments
}

async function fetchPlaylistCached(url: string): Promise<string> {
  const info = getPlaylistCacheInfo(url)
  if (info) {
    const cached = getCachedPlaylist(info.key)
    if (cached !== null) return cached
    const pending = inflightPlaylists.get(info.key)
    if (pending) return pending
  }

  const promise = (async () => {
    const response = await fetch(url)
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`)
    }
    const text = await response.text()
    setCachedPlaylist(url, text)
    return text
  })()

  if (info) {
    inflightPlaylists.set(info.key, promise)
    void promise.finally(() => {
      if (inflightPlaylists.get(info.key) === promise) {
        inflightPlaylists.delete(info.key)
      }
    })
  }
  return promise
}

async function fetchSegmentCached(url: string): Promise<ArrayBuffer> {
  const info = getSegmentCacheInfo(url)
  if (info) {
    const cached = getCachedSegment(info.key)
    if (cached !== null) return cached
    const pending = inflightSegments.get(info.key)
    if (pending) return pending
  }

  const promise = (async () => {
    const response = await fetch(url)
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`)
    }
    const buffer = await response.arrayBuffer()
    setCachedSegment(url, buffer)
    return buffer
  })()

  if (info) {
    inflightSegments.set(info.key, promise)
    void promise.finally(() => {
      if (inflightSegments.get(info.key) === promise) {
        inflightSegments.delete(info.key)
      }
    })
  }
  return promise
}

export interface PrefetchTaskInput {
  scope: string
  videoId: string
  priority: number
  includeHead?: boolean
  rangesMs?: HlsTimeRangeMs[]
  resolvePlaybackUrl: () => Promise<string | null>
}

interface QueuedPrefetchTask extends PrefetchTaskInput {
  key: string
  generation: number
}

class HlsPrefetcher {
  private queue: QueuedPrefetchTask[] = []
  private activeCount = 0
  private activeKeys = new Set<string>()
  private scopeGenerations = new Map<string, number>()

  private getScopeGeneration(scope: string): number {
    return this.scopeGenerations.get(scope) ?? 0
  }

  enqueue(input: PrefetchTaskInput): void {
    const videoId = input.videoId.toLowerCase()
    const key = `${input.scope}:${videoId}`
    const generation = this.getScopeGeneration(input.scope)

    const existingIdx = this.queue.findIndex((item) => item.key === key)
    if (existingIdx >= 0) {
      const existing = this.queue[existingIdx]
      this.queue[existingIdx] = {
        ...existing,
        ...input,
        videoId,
        key,
        generation,
        priority: Math.min(existing.priority, input.priority),
        includeHead: Boolean(existing.includeHead || input.includeHead),
        rangesMs: input.rangesMs ?? existing.rangesMs,
      }
      this.sortQueue()
      this.pump()
      return
    }

    if (this.activeKeys.has(key)) return

    this.queue.push({
      ...input,
      videoId,
      key,
      generation,
      includeHead: input.includeHead ?? true,
    })
    this.sortQueue()
    this.pump()
  }

  boostVideo(videoId: string): void {
    const normalized = videoId.toLowerCase()
    let changed = false
    for (const task of this.queue) {
      if (task.videoId === normalized && task.priority > -1) {
        task.priority = -1
        changed = true
      }
    }
    if (changed) {
      this.sortQueue()
      this.pump()
    }
  }

  cancelScope(scope: string): void {
    this.scopeGenerations.set(scope, this.getScopeGeneration(scope) + 1)
    this.queue = this.queue.filter((task) => task.scope !== scope)
  }

  private sortQueue(): void {
    this.queue.sort((a, b) => a.priority - b.priority)
  }

  private pump(): void {
    while (this.activeCount < PREFETCH_CONCURRENCY && this.queue.length > 0) {
      const task = this.queue.shift()
      if (!task) break
      if (task.generation !== this.getScopeGeneration(task.scope)) continue
      this.activeCount += 1
      this.activeKeys.add(task.key)
      void this.runTask(task).finally(() => {
        this.activeCount -= 1
        this.activeKeys.delete(task.key)
        this.pump()
      })
    }
  }

  private isStale(task: QueuedPrefetchTask): boolean {
    return task.generation !== this.getScopeGeneration(task.scope)
  }

  private async runTask(task: QueuedPrefetchTask): Promise<void> {
    try {
      const masterUrl = await task.resolvePlaybackUrl()
      if (!masterUrl || this.isStale(task)) return

      const masterPlaylist = await fetchPlaylistCached(masterUrl)
      if (this.isStale(task)) return

      const variants = parseMasterVariants(masterPlaylist, masterUrl)
      const selected = pickVariantForPrefetch(variants, getQualityPref())
      if (!selected) return

      const mediaPlaylist = await fetchPlaylistCached(selected.url)
      if (this.isStale(task)) return

      const segments = parseMediaSegments(mediaPlaylist, selected.url)
      if (segments.length === 0) return

      const targets = new Set<string>()
      if (task.includeHead) {
        targets.add(segments[0].url)
      }

      if (task.rangesMs && task.rangesMs.length > 0) {
        for (const range of task.rangesMs) {
          const startSec = Math.max(0, range.startMs / 1000 - 0.5)
          const endSec =
            range.endMs !== null
              ? Math.max(startSec, range.endMs / 1000)
              : startSec + 6
          for (const seg of segments) {
            if (seg.endSec >= startSec && seg.startSec <= endSec) {
              targets.add(seg.url)
            }
          }
        }
      }

      for (const segmentUrl of targets) {
        if (this.isStale(task)) return
        await fetchSegmentCached(segmentUrl)
      }
    } catch {
      // Background prefetch failures (e.g. 404/409/abort) should never disrupt the UI.
    }
  }
}

export const hlsPrefetcher = new HlsPrefetcher()
