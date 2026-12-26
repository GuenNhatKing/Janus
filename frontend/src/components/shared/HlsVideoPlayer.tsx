import Hls, { type Level } from 'hls.js'
import {
  AlertCircle,
  Check,
  Maximize2,
  Minimize2,
  Pause,
  Play,
  Settings,
  Volume2,
  VolumeX,
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { cn } from '@/lib/cn'
import { formatDurationSeconds } from '@/lib/format'

const MUTED_STORAGE_KEY = 'janus.player_muted'
const VOLUME_STORAGE_KEY = 'janus.player_volume'
const QUALITY_STORAGE_KEY = 'janus.player_quality'
const DEFAULT_VOLUME = 0.7

type QualityPref = 'auto' | number

interface QualityLevel {
  index: number
  resolution: number
  bitrate: number
  label: string
}

type AudioPrefs = {
  muted: boolean | null
  volume: number
}

function readStoredMuted(): boolean | null {
  try {
    const raw = localStorage.getItem(MUTED_STORAGE_KEY)
    if (raw === 'true') return true
    if (raw === 'false') return false
    return null
  } catch {
    return null
  }
}

function readStoredVolume(): number {
  try {
    const raw = localStorage.getItem(VOLUME_STORAGE_KEY)
    if (raw === null) return DEFAULT_VOLUME
    const parsed = Number(raw)
    if (!Number.isFinite(parsed)) return DEFAULT_VOLUME
    return Math.min(1, Math.max(0, parsed))
  } catch {
    return DEFAULT_VOLUME
  }
}

let audioPrefs: AudioPrefs = {
  muted: typeof window === 'undefined' ? null : readStoredMuted(),
  volume: typeof window === 'undefined' ? DEFAULT_VOLUME : readStoredVolume(),
}

const audioPrefsListeners = new Set<() => void>()

function emitAudioPrefs(): void {
  for (const listener of audioPrefsListeners) listener()
}

function saveMutedPref(next: boolean): void {
  audioPrefs = { ...audioPrefs, muted: next }
  try {
    localStorage.setItem(MUTED_STORAGE_KEY, String(next))
  } catch {
    // Ignore storage errors (e.g. privacy mode or quota exceeded).
  }
  emitAudioPrefs()
}

function saveVolumePref(next: number): void {
  const clamped = Math.min(1, Math.max(0, next))
  audioPrefs = { ...audioPrefs, volume: clamped }
  try {
    localStorage.setItem(VOLUME_STORAGE_KEY, String(clamped))
  } catch {
    // Ignore storage errors (e.g. privacy mode or quota exceeded).
  }
  emitAudioPrefs()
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

let qualityPref: QualityPref = typeof window === 'undefined' ? 'auto' : readStoredQuality()

const qualityPrefListeners = new Set<() => void>()

function saveQualityPref(next: QualityPref): void {
  qualityPref = next
  try {
    localStorage.setItem(QUALITY_STORAGE_KEY, String(next))
  } catch {
    // Ignore storage errors (e.g. privacy mode or quota exceeded).
  }
  for (const listener of qualityPrefListeners) listener()
}

function parseQualityLevels(levels: Level[]): QualityLevel[] {
  const items: QualityLevel[] = levels.map((level, index) => {
    const urlPath = level.url[0] ?? ''
    const urlMatch = /\/(\d+)p\/index\.m3u8(?:$|\?)/.exec(urlPath)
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

function resolveLevelIndex(levels: QualityLevel[], pref: QualityPref): number {
  if (pref === 'auto' || levels.length === 0) return -1
  const exact = levels.find((item) => item.resolution === pref)
  if (exact) return exact.index
  const lowerOrEqual = levels.find((item) => item.resolution > 0 && item.resolution <= pref)
  if (lowerOrEqual) return lowerOrEqual.index
  return levels[levels.length - 1].index
}

function applyQualityToHls(
  hls: Hls,
  levels: QualityLevel[],
  pref: QualityPref,
  immediate: boolean,
): void {
  if (levels.length === 0) return
  if (pref === 'auto') {
    hls.nextLevel = -1
    return
  }
  const targetIndex = resolveLevelIndex(levels, pref)
  if (targetIndex < 0) return
  if (!immediate || hls.currentLevel === targetIndex) {
    hls.loadLevel = targetIndex
  } else {
    hls.currentLevel = targetIndex
  }
}

export interface HlsVideoPlayerProps {
  src: string | null | undefined
  thumbnailUrl?: string | null
  autoPlay?: boolean
  loop?: boolean
  initialTime?: number
  seekRequest?: { time: number; endTime?: number | null; autoPlay?: boolean; seq: number } | null
  muted?: boolean
  onMutedChange?: (muted: boolean) => void
  controls?: boolean
  className?: string
  onPlaybackProgress?: (info: { currentTime: number; duration: number; ended: boolean }) => void
  onNeedRefreshUrl?: () => void
}

export function HlsVideoPlayer({
  src,
  thumbnailUrl,
  autoPlay = false,
  loop = false,
  initialTime,
  seekRequest,
  muted: mutedProp,
  onMutedChange,
  controls = true,
  className,
  onPlaybackProgress,
  onNeedRefreshUrl,
}: HlsVideoPlayerProps) {
  const wrapperRef = useRef<HTMLDivElement>(null)
  const videoRef = useRef<HTMLVideoElement>(null)
  const hlsRef = useRef<Hls | null>(null)
  const qualityLevelsRef = useRef<QualityLevel[]>([])
  const qualityMenuRef = useRef<HTMLDivElement>(null)
  const autoPlayRef = useRef(autoPlay)
  const initialMuted = mutedProp ?? audioPrefs.muted ?? autoPlay
  const mutedRef = useRef(initialMuted)
  const initialTimeRef = useRef(initialTime)
  const readyRef = useRef(false)
  const stopAtTimeRef = useRef<number | null>(null)
  const onNeedRefreshRef = useRef(onNeedRefreshUrl)

  const [internalMuted, setInternalMuted] = useState(initialMuted)
  const [playing, setPlaying] = useState(false)
  const [currentTime, setCurrentTime] = useState(0)
  const [duration, setDuration] = useState(0)
  const [volume, setVolume] = useState(audioPrefs.volume)
  const [selectedQuality, setSelectedQuality] = useState<QualityPref>(qualityPref)
  const selectedQualityRef = useRef<QualityPref>(qualityPref)
  const [levelState, setLevelState] = useState<{
    src: string
    levels: QualityLevel[]
    activeIndex: number
  } | null>(null)
  const [openMenuSrc, setOpenMenuSrc] = useState<string | null>(null)
  const [errorState, setErrorState] = useState<{ src: string; message: string } | null>(null)
  const [fullscreen, setFullscreen] = useState(false)

  const muted = mutedProp ?? internalMuted
  const poster = thumbnailUrl ?? undefined
  const error = errorState && errorState.src === src ? errorState.message : null
  const qualityLevels = levelState && levelState.src === src ? levelState.levels : []
  const activeLevelIndex = levelState && levelState.src === src ? levelState.activeIndex : -1
  const qualityMenuOpen = Boolean(src) && openMenuSrc === src

  useEffect(() => {
    const sync = () => {
      if (mutedProp === undefined && audioPrefs.muted !== null) {
        mutedRef.current = audioPrefs.muted
        setInternalMuted(audioPrefs.muted)
        if (videoRef.current) videoRef.current.muted = audioPrefs.muted
      }
      setVolume(audioPrefs.volume)
      if (videoRef.current) videoRef.current.volume = audioPrefs.volume
    }
    audioPrefsListeners.add(sync)
    return () => {
      audioPrefsListeners.delete(sync)
    }
  }, [mutedProp])

  useEffect(() => {
    const sync = () => {
      if (selectedQualityRef.current === qualityPref) return
      selectedQualityRef.current = qualityPref
      setSelectedQuality(qualityPref)
      if (hlsRef.current && qualityLevelsRef.current.length > 0) {
        applyQualityToHls(hlsRef.current, qualityLevelsRef.current, qualityPref, false)
      }
    }
    qualityPrefListeners.add(sync)
    return () => {
      qualityPrefListeners.delete(sync)
    }
  }, [])

  useEffect(() => {
    if (!qualityMenuOpen) return
    const handlePointerDown = (event: PointerEvent) => {
      const target = event.target
      if (
        qualityMenuRef.current &&
        target instanceof Node &&
        !qualityMenuRef.current.contains(target)
      ) {
        setOpenMenuSrc(null)
      }
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpenMenuSrc(null)
      }
    }
    document.addEventListener('pointerdown', handlePointerDown)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [qualityMenuOpen])

  useEffect(() => {
    autoPlayRef.current = autoPlay
  }, [autoPlay])

  useEffect(() => {
    mutedRef.current = muted
  }, [muted])

  useEffect(() => {
    onNeedRefreshRef.current = onNeedRefreshUrl
  }, [onNeedRefreshUrl])

  function setMuted(next: boolean): void {
    mutedRef.current = next
    setInternalMuted(next)
    onMutedChange?.(next)
    if (mutedProp === undefined) {
      saveMutedPref(next)
    }
    if (videoRef.current) videoRef.current.muted = next
  }

  useEffect(() => {
    const video = videoRef.current
    if (!video || !src) return

    let hls: Hls | null = null
    let refreshed = false
    let networkRetries = 0
    readyRef.current = false

    const tryPlayIfActive = () => {
      if (initialTimeRef.current && initialTimeRef.current > 0) {
        video.currentTime = initialTimeRef.current
        setCurrentTime(initialTimeRef.current)
        initialTimeRef.current = undefined
      }
      if (!autoPlayRef.current) return
      video.muted = mutedRef.current
      video.play().catch(() => {
        if (!video.muted) {
          mutedRef.current = true
          setInternalMuted(true)
          video.muted = true
          video.play().catch(() => setPlaying(false))
        } else {
          setPlaying(false)
        }
      })
    }

    if (Hls.isSupported()) {
      hls = new Hls({
        enableWorker: true,
        lowLatencyMode: false,
        maxBufferLength: 15,
      })
      hlsRef.current = hls
      qualityLevelsRef.current = []
      hls.loadSource(src)
      hls.attachMedia(video)
      hls.on(Hls.Events.MANIFEST_PARSED, () => {
        if (!hls) return
        const parsedLevels = parseQualityLevels(hls.levels)
        qualityLevelsRef.current = parsedLevels
        const targetIndex = resolveLevelIndex(parsedLevels, qualityPref)
        if (targetIndex >= 0) {
          hls.startLevel = targetIndex
          hls.currentLevel = targetIndex
        } else {
          hls.startLevel = -1
          hls.currentLevel = -1
        }
        setLevelState({
          src,
          levels: parsedLevels,
          activeIndex: targetIndex >= 0 ? targetIndex : hls.currentLevel,
        })
        readyRef.current = true
        tryPlayIfActive()
      })
      hls.on(Hls.Events.LEVEL_SWITCHED, (_event, data) => {
        setLevelState((prev) =>
          prev && prev.src === src ? { ...prev, activeIndex: data.level } : prev,
        )
      })
      hls.on(Hls.Events.ERROR, (_event, data) => {
        if (!data.fatal) return

        const httpCode = data.response?.code ?? 0
        if (httpCode === 401 && onNeedRefreshRef.current && !refreshed) {
          refreshed = true
          onNeedRefreshRef.current()
          return
        }

        if (data.type === Hls.ErrorTypes.NETWORK_ERROR) {
          if (httpCode === 403 || httpCode === 404) {
            setErrorState({ src, message: `Không tải được dữ liệu video (HTTP ${httpCode}).` })
            hls?.destroy()
            return
          }
          if (networkRetries < 2) {
            networkRetries += 1
            hls?.startLoad()
            return
          }
          const detail = httpCode > 0 ? `HTTP ${httpCode}` : 'lỗi mạng hoặc CORS từ bộ nhớ'
          setErrorState({ src, message: `Không thể phát video HLS (${detail}).` })
          return
        }

        if (data.type === Hls.ErrorTypes.MEDIA_ERROR) {
          hls?.recoverMediaError()
          return
        }

        setErrorState({ src, message: 'Không thể phát video HLS.' })
      })
    } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
      video.src = src
      const onLoaded = () => {
        readyRef.current = true
        tryPlayIfActive()
      }
      const onNativeError = () => {
        setErrorState({ src, message: 'Không thể phát video HLS.' })
      }
      video.addEventListener('loadedmetadata', onLoaded, { once: true })
      video.addEventListener('error', onNativeError, { once: true })
    } else {
      setErrorState({ src, message: 'Trình duyệt không hỗ trợ phát HLS.' })
    }

    // Destroy Hls instance on slide switch/unmount to release MSE buffers.
    return () => {
      readyRef.current = false
      hlsRef.current = null
      qualityLevelsRef.current = []
      if (hls) {
        hls.destroy()
      } else {
        video.removeAttribute('src')
        video.load()
      }
    }
  }, [src])

  useEffect(() => {
    const video = videoRef.current
    if (!video) return
    video.muted = muted
    video.volume = volume
  }, [muted, volume])

  useEffect(() => {
    const video = videoRef.current
    if (!video || !src) return
    if (autoPlay) {
      if (readyRef.current) {
        video.muted = mutedRef.current
        video.play().catch(() => {})
      }
    } else {
      video.pause()
      if (video.currentTime > 0) {
        video.currentTime = 0
      }
    }
  }, [autoPlay, src])

  useEffect(() => {
    const video = videoRef.current
    if (!video || !seekRequest) return
    const next = Math.max(0, seekRequest.time)
    const clamped = video.duration > 0 ? Math.min(video.duration, next) : next
    video.currentTime = clamped
    setCurrentTime(clamped)
    if (seekRequest.endTime !== undefined && seekRequest.endTime !== null) {
      const clampedEnd =
        video.duration > 0
          ? Math.min(video.duration, seekRequest.endTime)
          : seekRequest.endTime
      stopAtTimeRef.current = clampedEnd > clamped ? clampedEnd : null
    } else {
      stopAtTimeRef.current = null
    }
    if (seekRequest.autoPlay) {
      video.play().catch(() => setPlaying(false))
    }
  }, [seekRequest])

  useEffect(() => {
    const onFullscreenChange = () => setFullscreen(Boolean(document.fullscreenElement))
    document.addEventListener('fullscreenchange', onFullscreenChange)
    return () => document.removeEventListener('fullscreenchange', onFullscreenChange)
  }, [])

  function togglePlay(): void {
    const video = videoRef.current
    if (!video || !src) return
    if (video.paused) {
      video.play().catch(() => setPlaying(false))
    } else {
      video.pause()
    }
  }

  function seekTo(nextTime: number): void {
    const video = videoRef.current
    if (!video || !duration) return
    stopAtTimeRef.current = null
    const clamped = Math.max(0, Math.min(duration, nextTime))
    video.currentTime = clamped
    setCurrentTime(clamped)
  }

  function toggleFullscreen(): void {
    const el = wrapperRef.current
    if (!el) return
    if (document.fullscreenElement) {
      document.exitFullscreen().catch(() => {})
    } else {
      el.requestFullscreen?.().catch(() => {})
    }
  }

  function handleSelectQuality(next: QualityPref): void {
    selectedQualityRef.current = next
    setSelectedQuality(next)
    setOpenMenuSrc(null)
    if (hlsRef.current) {
      applyQualityToHls(hlsRef.current, qualityLevels, next, true)
    }
    if (next !== 'auto' && src) {
      const targetIndex = resolveLevelIndex(qualityLevels, next)
      if (targetIndex >= 0) {
        setLevelState((prev) =>
          prev && prev.src === src ? { ...prev, activeIndex: targetIndex } : prev,
        )
      }
    }
    saveQualityPref(next)
  }

  const progress = duration > 0 ? Math.min(100, (currentTime / duration) * 100) : 0
  const activeLevel = qualityLevels.find((item) => item.index === activeLevelIndex) ?? null
  const selectedManualIndex =
    selectedQuality === 'auto' ? -1 : resolveLevelIndex(qualityLevels, selectedQuality)
  const selectedManualLevel =
    selectedManualIndex >= 0
      ? (qualityLevels.find((item) => item.index === selectedManualIndex) ?? null)
      : null

  return (
    <div
      ref={wrapperRef}
      className={cn('group relative flex size-full items-center justify-center overflow-hidden bg-stage', className)}
    >
      <video
        ref={videoRef}
        poster={poster}
        loop={loop}
        playsInline
        muted={muted}
        preload={autoPlay ? 'auto' : 'metadata'}
        onClick={togglePlay}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onLoadedMetadata={(event) => setDuration(event.currentTarget.duration || 0)}
        onDurationChange={(event) => setDuration(event.currentTarget.duration || 0)}
        onTimeUpdate={(event) => {
          const videoEl = event.currentTarget
          const time = videoEl.currentTime
          const dur = videoEl.duration || 0
          const stopAt = stopAtTimeRef.current
          if (stopAt !== null && time >= stopAt) {
            stopAtTimeRef.current = null
            videoEl.pause()
            videoEl.currentTime = stopAt
            setCurrentTime(stopAt)
            onPlaybackProgress?.({ currentTime: stopAt, duration: dur, ended: false })
            return
          }
          setCurrentTime(time)
          onPlaybackProgress?.({ currentTime: time, duration: dur, ended: false })
        }}
        onEnded={(event) => {
          onPlaybackProgress?.({
            currentTime: event.currentTarget.duration || currentTime,
            duration: event.currentTarget.duration || duration,
            ended: true,
          })
        }}
        className="size-full cursor-pointer object-contain"
      />

      {!playing && !error && src && (
        <button
          type="button"
          onClick={togglePlay}
          aria-label="Phát video"
          className="absolute grid size-14 place-items-center rounded-full border border-white/20 bg-black/55 text-white backdrop-blur-xs transition-transform hover:scale-105"
        >
          <Play className="ml-0.5 size-6 fill-white" />
        </button>
      )}

      {error && (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-stage/95 px-6 text-center">
          <AlertCircle className="size-8 text-danger" />
          <p className="text-sm text-secondary">{error}</p>
        </div>
      )}

      {controls && src && !error && (
        <div
          className={cn(
            'absolute inset-x-0 bottom-0 flex flex-col gap-1.5 bg-linear-to-t from-black/85 via-black/40 to-transparent px-3 pt-6 pb-2.5 opacity-95 transition-opacity',
            qualityMenuOpen ? 'z-30' : 'z-10',
          )}
        >
          <input
            type="range"
            min={0}
            max={duration || 1}
            step={0.1}
            value={currentTime}
            aria-label="Tua video"
            onChange={(event) => seekTo(Number(event.target.value))}
            className="h-1 w-full cursor-pointer appearance-none rounded-full bg-white/25 accent-brand"
            style={{
              background: `linear-gradient(to right, var(--color-brand) ${progress}%, rgba(255,255,255,0.22) ${progress}%)`,
            }}
          />
          <div className="flex items-center justify-between gap-2 text-xs text-white/90">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={togglePlay}
                className="rounded p-1 hover:bg-white/15"
                aria-label={playing ? 'Tạm dừng' : 'Phát'}
              >
                {playing ? <Pause className="size-4" /> : <Play className="size-4" />}
              </button>
              <button
                type="button"
                onClick={() => setMuted(!muted)}
                className="rounded p-1 hover:bg-white/15"
                aria-label={muted ? 'Bật tiếng' : 'Tắt tiếng'}
              >
                {muted || volume === 0 ? <VolumeX className="size-4" /> : <Volume2 className="size-4" />}
              </button>
              <input
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={muted ? 0 : volume}
                aria-label="Âm lượng"
                onChange={(event) => {
                  const next = Number(event.target.value)
                  setVolume(next)
                  saveVolumePref(next)
                  setMuted(next === 0)
                }}
                className="hidden h-1 w-16 cursor-pointer appearance-none rounded-full bg-white/25 accent-brand sm:block"
              />
              <span className="tabular-nums text-[11px] text-white/80">
                {formatDurationSeconds(currentTime)} / {formatDurationSeconds(duration)}
              </span>
            </div>

            <div className="flex items-center gap-1.5">
              {qualityLevels.length > 0 && (
                <div ref={qualityMenuRef} className="relative">
                  <button
                    type="button"
                    onClick={() => setOpenMenuSrc(qualityMenuOpen ? null : src)}
                    aria-label="Chọn độ phân giải"
                    aria-haspopup="menu"
                    aria-expanded={qualityMenuOpen}
                    className={cn(
                      'inline-flex items-center gap-1 whitespace-nowrap rounded px-1.5 py-1 text-[11px] font-medium tabular-nums transition-colors hover:bg-white/15',
                      qualityMenuOpen && 'bg-white/20 text-white',
                    )}
                  >
                    <Settings className="size-3.5" />
                    <span>
                      {selectedQuality === 'auto' ? (
                        <>
                          <span>Tự động</span>
                          {activeLevel && (
                            <span className="hidden text-white/65 sm:inline">
                              {' '}
                              ({activeLevel.label})
                            </span>
                          )}
                        </>
                      ) : (
                        (selectedManualLevel?.label ?? `${selectedQuality}p`)
                      )}
                    </span>
                  </button>

                  {qualityMenuOpen && (
                    <div
                      role="menu"
                      aria-label="Độ phân giải video"
                      className="absolute right-0 bottom-full mb-2 w-40 overflow-hidden rounded-xl border border-border-strong bg-surface-1/95 py-1 text-xs shadow-2xl backdrop-blur-md"
                    >
                      <div className="border-b border-border-subtle px-3 py-1.5 text-[11px] font-semibold text-secondary">
                        Độ phân giải
                      </div>
                      <div className="max-h-44 overflow-y-auto py-1">
                        <button
                          type="button"
                          role="menuitemradio"
                          aria-checked={selectedQuality === 'auto'}
                          onClick={() => handleSelectQuality('auto')}
                          className={cn(
                            'flex w-full items-center justify-between gap-2 px-3 py-1.5 text-left transition-colors hover:bg-surface-2',
                            selectedQuality === 'auto'
                              ? 'bg-brand-soft font-semibold text-brand-hover'
                              : 'text-primary',
                          )}
                        >
                          <span className="truncate">
                            Tự động
                            {activeLevel && selectedQuality === 'auto' ? ` (${activeLevel.label})` : ''}
                          </span>
                          {selectedQuality === 'auto' && <Check className="size-3.5 shrink-0" />}
                        </button>

                        {qualityLevels.map((level) => {
                          const isSelected =
                            selectedQuality !== 'auto' && level.index === selectedManualIndex
                          return (
                            <button
                              key={level.index}
                              type="button"
                              role="menuitemradio"
                              aria-checked={isSelected}
                              onClick={() =>
                                handleSelectQuality(
                                  level.resolution > 0 ? level.resolution : level.index,
                                )
                              }
                              className={cn(
                                'flex w-full items-center justify-between gap-2 px-3 py-1.5 text-left tabular-nums transition-colors hover:bg-surface-2',
                                isSelected
                                  ? 'bg-brand-soft font-semibold text-brand-hover'
                                  : 'text-primary',
                              )}
                            >
                              <span className="inline-flex items-center gap-1.5">
                                <span>{level.label}</span>
                                {level.resolution >= 1080 && (
                                  <span className="rounded bg-surface-3 px-1 py-0.5 text-[9px] leading-none font-bold text-secondary">
                                    HD
                                  </span>
                                )}
                              </span>
                              {isSelected && <Check className="size-3.5 shrink-0" />}
                            </button>
                          )
                        })}
                      </div>
                    </div>
                  )}
                </div>
              )}

              <button
                type="button"
                onClick={toggleFullscreen}
                className="rounded p-1 hover:bg-white/15"
                aria-label={fullscreen ? 'Thu nhỏ' : 'Toàn màn hình'}
              >
                {fullscreen ? <Minimize2 className="size-4" /> : <Maximize2 className="size-4" />}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
