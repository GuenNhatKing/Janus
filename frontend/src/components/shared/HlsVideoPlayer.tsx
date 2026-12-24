import Hls from 'hls.js'
import { AlertCircle, Maximize2, Minimize2, Pause, Play, Volume2, VolumeX } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { cn } from '@/lib/cn'
import { formatDurationSeconds } from '@/lib/format'
import { resolveThumbnailUrl } from '@/lib/storage-url'

export interface HlsVideoPlayerProps {
  src: string | null | undefined
  thumbnailPath?: string | null
  autoPlay?: boolean
  loop?: boolean
  muted?: boolean
  onMutedChange?: (muted: boolean) => void
  controls?: boolean
  className?: string
  onPlaybackProgress?: (info: { currentTime: number; duration: number; ended: boolean }) => void
  onNeedRefreshUrl?: () => void
}

export function HlsVideoPlayer({
  src,
  thumbnailPath,
  autoPlay = false,
  loop = false,
  muted: mutedProp,
  onMutedChange,
  controls = true,
  className,
  onPlaybackProgress,
  onNeedRefreshUrl,
}: HlsVideoPlayerProps) {
  const wrapperRef = useRef<HTMLDivElement>(null)
  const videoRef = useRef<HTMLVideoElement>(null)
  const [internalMuted, setInternalMuted] = useState(mutedProp ?? autoPlay)
  const [playing, setPlaying] = useState(false)
  const [currentTime, setCurrentTime] = useState(0)
  const [duration, setDuration] = useState(0)
  const [volume, setVolume] = useState(0.7)
  const [error, setError] = useState<string | null>(null)
  const [fullscreen, setFullscreen] = useState(false)

  const muted = mutedProp ?? internalMuted
  const poster = resolveThumbnailUrl(thumbnailPath) ?? undefined

  function setMuted(next: boolean): void {
    setInternalMuted(next)
    onMutedChange?.(next)
    if (videoRef.current) videoRef.current.muted = next
  }

  useEffect(() => {
    const video = videoRef.current
    if (!video || !src) return

    let hls: Hls | null = null
    let refreshed = false
    setError(null)
    setCurrentTime(0)

    const tryPlay = () => {
      if (!autoPlay) return
      video.muted = muted
      video.play().catch(() => {
        if (!video.muted) {
          setMuted(true)
          video.play().catch(() => setPlaying(false))
        }
      })
    }

    if (Hls.isSupported()) {
      hls = new Hls({
        enableWorker: true,
        lowLatencyMode: false,
      })
      hls.loadSource(src)
      hls.attachMedia(video)
      hls.on(Hls.Events.MANIFEST_PARSED, tryPlay)
      hls.on(Hls.Events.ERROR, (_event, data) => {
        if (!data.fatal) return
        if (data.response?.code === 401 && onNeedRefreshUrl && !refreshed) {
          refreshed = true
          onNeedRefreshUrl()
          return
        }
        if (data.type === Hls.ErrorTypes.NETWORK_ERROR) {
          hls?.startLoad()
        } else if (data.type === Hls.ErrorTypes.MEDIA_ERROR) {
          hls?.recoverMediaError()
        } else {
          setError('Không thể phát video HLS.')
        }
      })
    } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
      video.src = src
      video.addEventListener('loadedmetadata', tryPlay, { once: true })
    } else {
      setError('Trình duyệt không hỗ trợ phát HLS.')
    }

    // Destroy Hls instance on slide switch/unmount to release MSE buffers.
    return () => {
      if (hls) {
        hls.destroy()
      } else {
        video.removeAttribute('src')
        video.load()
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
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
      video.play().catch(() => {})
    } else {
      video.pause()
    }
  }, [autoPlay, src])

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

  const progress = duration > 0 ? Math.min(100, (currentTime / duration) * 100) : 0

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
        onClick={togglePlay}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onLoadedMetadata={(event) => setDuration(event.currentTarget.duration || 0)}
        onDurationChange={(event) => setDuration(event.currentTarget.duration || 0)}
        onTimeUpdate={(event) => {
          const time = event.currentTarget.currentTime
          const dur = event.currentTarget.duration || 0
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
        <div className="absolute inset-x-0 bottom-0 z-10 flex flex-col gap-1.5 bg-linear-to-t from-black/85 via-black/40 to-transparent px-3 pt-6 pb-2.5 opacity-95 transition-opacity">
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
                  setMuted(next === 0)
                }}
                className="hidden h-1 w-16 cursor-pointer appearance-none rounded-full bg-white/25 accent-brand sm:block"
              />
              <span className="tabular-nums text-[11px] text-white/80">
                {formatDurationSeconds(currentTime)} / {formatDurationSeconds(duration)}
              </span>
            </div>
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
      )}
    </div>
  )
}
