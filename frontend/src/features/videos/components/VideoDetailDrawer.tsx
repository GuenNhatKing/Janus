import { Link } from '@tanstack/react-router'
import { Calendar, Clock, Globe, Hash, Lock, Maximize2, Pencil, X } from 'lucide-react'
import { useState } from 'react'
import { getErrorMessage } from '@/lib/api-error'
import { VIDEO_STATUS_META, VideoStatus, VideoVisibility } from '@/lib/enum-labels'
import {
  formatCompactNumber,
  formatDateTime,
  formatDurationMs,
  formatRelativeTime,
} from '@/lib/format'
import { useAuth } from '@/features/auth/AuthContext'
import type { LabelResponse } from '@/features/labels/types'
import { useFollowMutation, usePublicUser } from '@/features/users/hooks'
import { Avatar, AuthPromptModal } from '@/components/shared'
import { Badge, Button, Drawer, IconButton, StatusBadge, useToast } from '@/components/ui'
import { useVideoLabels } from '../hooks'
import type { VideoFeedOwner, VideoResponse } from '../types'

function formatDateParts(iso: string | null | undefined): { top: string; bottom: string } {
  if (!iso) return { top: '—', bottom: '' }
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return { top: '—', bottom: '' }

  const now = new Date()
  const isSameDay =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate()

  if (isSameDay) {
    return {
      top: formatRelativeTime(iso),
      bottom: 'Hôm nay',
    }
  }

  const day = date.getDate()
  const month = date.getMonth() + 1
  return {
    top: `${day} thg ${month}`,
    bottom: String(date.getFullYear()),
  }
}

export function VideoDetailDrawer({
  open,
  video,
  owner: initialOwner,
  labels: initialLabels,
  likeCount,
  following: initialFollowing = false,
  variant = 'drawer',
  onClose,
}: {
  open: boolean
  video: VideoResponse
  owner?: VideoFeedOwner
  labels?: LabelResponse[]
  likeCount?: number
  following?: boolean
  variant?: 'drawer' | 'panel'
  onClose: () => void
}) {
  const { user, isAuthenticated } = useAuth()
  const toast = useToast()
  const followMutation = useFollowMutation(user?.id)

  const ownerQuery = usePublicUser(!initialOwner ? video.owner_id : null)
  const owner = initialOwner ?? ownerQuery.data

  const shouldFetchLabels = open && (!initialLabels || initialLabels.length === 0)
  const labelsQuery = useVideoLabels(video.id, shouldFetchLabels)
  const labels =
    initialLabels && initialLabels.length > 0 ? initialLabels : (labelsQuery.data?.labels ?? [])

  const [followingOverride, setFollowingOverride] = useState<boolean | null>(null)
  const [authPrompt, setAuthPrompt] = useState(false)

  const following = followingOverride ?? initialFollowing
  const isOwner = user?.id === video.owner_id
  const displayLikes = likeCount ?? video.like_count
  const publishedAt = video.published_at ?? video.created_at
  const dateParts = formatDateParts(publishedAt)
  const title = video.caption || 'Không có tiêu đề'

  async function handleFollow(): Promise<void> {
    if (!isAuthenticated) {
      setAuthPrompt(true)
      return
    }
    const next = !following
    setFollowingOverride(next)
    try {
      await followMutation.mutateAsync({
        targetUserId: video.owner_id,
        follow: next,
        sourceVideoId: next ? video.id : undefined,
      })
    } catch (err) {
      setFollowingOverride(!next)
      toast.error(getErrorMessage(err, 'Không thể theo dõi người dùng.'))
    }
  }

  const content = (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-3">
        <Link
          to="/users/$userId"
          params={{ userId: video.owner_id }}
          className="inline-flex min-w-0 flex-1 items-center gap-2.5 group"
        >
          <Avatar
            src={owner?.avatar_url}
            name={owner?.display_name ?? owner?.username ?? 'J'}
            size="md"
          />
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold text-primary group-hover:underline">
              {owner?.display_name ?? 'Người dùng Janus'}
            </p>
            <p className="truncate text-xs text-secondary">
              @{owner?.username ?? video.owner_id.slice(0, 8)}
            </p>
          </div>
        </Link>

        {isOwner ? (
          <Link to="/videos/$videoId/edit" params={{ videoId: video.id }} className="shrink-0">
            <Button size="sm" variant="secondary" leftIcon={<Pencil className="size-3.5" />}>
              Chỉnh sửa
            </Button>
          </Link>
        ) : (
          <Button
            size="sm"
            variant={following ? 'secondary' : 'primary'}
            className="shrink-0 rounded-full"
            onClick={() => void handleFollow()}
          >
            {following ? 'Đang theo dõi' : 'Theo dõi'}
          </Button>
        )}
      </div>

      <div className="grid grid-cols-3 gap-2 border-y border-border-subtle py-4 text-center">
        <div>
          <p className="text-lg font-bold tabular-nums text-primary">
            {formatCompactNumber(displayLikes)}
          </p>
          <p className="mt-0.5 text-[11px] text-secondary">Lượt thích</p>
        </div>
        <div>
          <p className="text-lg font-bold tabular-nums text-primary">
            {formatCompactNumber(video.view_count)}
          </p>
          <p className="mt-0.5 text-[11px] text-secondary">Lượt xem</p>
        </div>
        <div>
          <p className="text-lg font-bold tabular-nums text-primary">{dateParts.top}</p>
          <p className="mt-0.5 text-[11px] tabular-nums text-secondary">{dateParts.bottom}</p>
        </div>
      </div>

      <div className="space-y-4 rounded-xl bg-surface-2 p-4">
        {video.description ? (
          <div className="space-y-1.5">
            <h3 className="text-xs font-semibold text-secondary">Mô tả</h3>
            <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-primary/95">
              {video.description}
            </p>
          </div>
        ) : (
          <p className="text-xs text-muted">Video này chưa có mô tả chi tiết.</p>
        )}

        {labels.length > 0 && (
          <div className="space-y-2 border-t border-border-subtle pt-3">
            <h3 className="inline-flex items-center gap-1.5 text-xs font-semibold text-secondary">
              <Hash className="size-3.5 text-muted" />
              Nhãn
            </h3>
            <div className="flex flex-wrap gap-1.5">
              {labels.map((label) => (
                <Link key={label.id} to="/labels/$slug" params={{ slug: label.slug }}>
                  <Badge
                    tone="neutral"
                    className="border-border-strong/60 bg-surface-1 px-2.5 py-1 text-xs text-primary transition-colors hover:border-brand/50 hover:bg-brand-soft hover:text-brand-hover"
                  >
                    #{label.name}
                  </Badge>
                </Link>
              ))}
            </div>
          </div>
        )}

        <div className="space-y-2 border-t border-border-subtle pt-3 text-xs text-secondary">
          <div className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5">
              <Clock className="size-3.5 text-muted" /> Thời lượng
            </span>
            <span className="font-medium tabular-nums text-primary">
              {video.video_duration_ms ? formatDurationMs(video.video_duration_ms) : '—'}
            </span>
          </div>

          {video.width && video.height && (
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5">
                <Maximize2 className="size-3.5 text-muted" /> Độ phân giải
              </span>
              <span className="font-medium tabular-nums text-primary">
                {video.width}×{video.height}
              </span>
            </div>
          )}

          <div className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5">
              <Calendar className="size-3.5 text-muted" /> Ngày đăng
            </span>
            <span className="font-medium tabular-nums text-primary">
              {formatDateTime(publishedAt)}
            </span>
          </div>

          <div className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5">
              {video.visibility === VideoVisibility.PUBLIC ? (
                <Globe className="size-3.5 text-muted" />
              ) : (
                <Lock className="size-3.5 text-muted" />
              )}
              Hiển thị
            </span>
            <span className="font-medium text-primary">
              {video.visibility === VideoVisibility.PUBLIC ? 'Công khai' : 'Riêng tư'}
            </span>
          </div>

          {isOwner && video.status !== VideoStatus.PUBLISHED && (
            <div className="flex items-center justify-between gap-2 pt-1">
              <span>Trạng thái</span>
              <StatusBadge meta={VIDEO_STATUS_META[video.status]} />
            </div>
          )}
        </div>
      </div>
    </div>
  )

  if (variant === 'panel') {
    if (!open) return null
    return (
      <>
        <div
          className="flex h-full w-full flex-col overflow-hidden rounded-2xl border border-border-subtle bg-surface-1 shadow-2xl"
          role="region"
          aria-label="Chi tiết video"
        >
          <div className="flex items-start justify-between gap-3 border-b border-border-subtle px-5 py-4">
            <h2 className="min-w-0 text-base font-bold leading-snug text-primary break-words">
              {title}
            </h2>
            <IconButton onClick={onClose} aria-label="Đóng chi tiết">
              <X className="size-4" />
            </IconButton>
          </div>
          <div className="flex-1 overflow-y-auto px-5 py-4">{content}</div>
        </div>

        <AuthPromptModal
          open={authPrompt}
          onClose={() => setAuthPrompt(false)}
          actionLabel="theo dõi tác giả này"
        />
      </>
    )
  }

  return (
    <>
      <Drawer
        open={open}
        title={title}
        backdrop="blur"
        onClose={onClose}
      >
        {content}
      </Drawer>

      <AuthPromptModal
        open={authPrompt}
        onClose={() => setAuthPrompt(false)}
        actionLabel="theo dõi tác giả này"
      />
    </>
  )
}
