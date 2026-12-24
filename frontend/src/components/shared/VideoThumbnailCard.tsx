import { Eye, Film, Lock, Play } from 'lucide-react'
import { useState } from 'react'
import { cn } from '@/lib/cn'
import { VIDEO_STATUS_META, VideoStatus, VideoVisibility } from '@/lib/enum-labels'
import { formatCompactNumber, formatDurationMs } from '@/lib/format'
import { resolveThumbnailUrl } from '@/lib/storage-url'
import { StatusBadge } from '@/components/ui'

export interface ThumbnailVideoData {
  id: string
  caption: string | null
  thumbnail_path: string | null
  video_duration_ms: number | null
  view_count: number
  status: VideoStatus
  visibility: VideoVisibility
  width?: number | null
  height?: number | null
}

export function VideoThumbnailCard({
  video,
  showStatus = false,
  onClick,
  className,
}: {
  video: ThumbnailVideoData
  showStatus?: boolean
  onClick?: () => void
  className?: string
}) {
  const [imgFailed, setImgFailed] = useState(false)
  const thumbnailUrl = resolveThumbnailUrl(video.thumbnail_path)
  const showImage = Boolean(thumbnailUrl) && !imgFailed

  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        'group flex w-full flex-col overflow-hidden rounded-xl border border-border-subtle bg-surface-1 text-left transition-all',
        'hover:border-border-strong hover:bg-surface-2/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand/50',
        className,
      )}
    >
      <div className="relative aspect-[9/14] w-full overflow-hidden bg-stage">
        {showImage ? (
          <img
            src={thumbnailUrl!}
            alt={video.caption || 'Ảnh bìa video'}
            onError={() => setImgFailed(true)}
            className="size-full object-cover transition-transform duration-300 group-hover:scale-105"
            loading="lazy"
          />
        ) : (
          <div className="flex size-full flex-col items-center justify-center gap-2 bg-linear-to-br from-surface-2 via-stage to-brand/15 p-4 text-center">
            <div className="grid size-12 place-items-center rounded-2xl border border-white/10 bg-white/5 text-brand-hover">
              <Film className="size-6" />
            </div>
            {video.caption && (
              <p className="line-clamp-3 text-xs font-medium text-secondary">{video.caption}</p>
            )}
          </div>
        )}

        <div className="pointer-events-none absolute inset-0 bg-linear-to-t from-black/75 via-transparent to-black/25" />

        <div className="absolute inset-0 flex items-center justify-center opacity-0 transition-opacity group-hover:opacity-100">
          <span className="grid size-12 place-items-center rounded-full bg-brand/90 text-white shadow-lg">
            <Play className="ml-0.5 size-5 fill-white" />
          </span>
        </div>

        <div className="absolute top-2.5 right-2.5 left-2.5 flex items-start justify-between gap-1.5">
          {showStatus ? (
            <StatusBadge meta={VIDEO_STATUS_META[video.status]} />
          ) : (
            <span />
          )}
          {video.visibility === VideoVisibility.PRIVATE && (
            <span className="inline-flex items-center gap-1 rounded-full bg-black/65 px-2 py-0.5 text-[10px] font-medium text-white backdrop-blur-xs">
              <Lock className="size-3" /> Riêng tư
            </span>
          )}
        </div>

        <div className="absolute inset-x-2.5 bottom-2.5 flex items-center justify-between text-[11px] font-medium text-white/90">
          <span className="inline-flex items-center gap-1 tabular-nums">
            <Eye className="size-3.5" />
            {formatCompactNumber(video.view_count)}
          </span>
          {video.video_duration_ms ? (
            <span className="rounded bg-black/65 px-1.5 py-0.5 text-[10px] tabular-nums backdrop-blur-xs">
              {formatDurationMs(video.video_duration_ms)}
            </span>
          ) : null}
        </div>
      </div>

      <div className="p-3">
        <p className="line-clamp-2 text-sm font-medium text-primary">
          {video.caption || 'Không có tiêu đề'}
        </p>
      </div>
    </button>
  )
}
