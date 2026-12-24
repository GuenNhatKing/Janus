import { useQueryClient } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Bookmark, Clock, ExternalLink, Eye, Flag, Heart, MessageCircle } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { cn } from '@/lib/cn'
import { getErrorMessage } from '@/lib/api-error'
import { formatCompactNumber, formatRelativeTime } from '@/lib/format'
import { useAuth } from '@/features/auth/AuthContext'
import { useFollowMutation, usePublicUser, userKeys } from '@/features/users/hooks'
import { CommentDrawer } from '@/features/comments/components/CommentDrawer'
import { Avatar, AuthPromptModal, HlsVideoPlayer } from '@/components/shared'
import { Badge, useToast } from '@/components/ui'
import type { LabelResponse } from '@/features/labels/types'
import { videosApi } from '../api'
import { useVideoPlayback, useVideoReactions, videoKeys } from '../hooks'
import type { VideoFeedOwner, VideoResponse } from '../types'
import { ReportDialog } from './ReportDialog'

export function VideoSlide({
  video,
  owner: initialOwner,
  labels = [],
  playbackUrl: initialPlaybackUrl,
  isActive,
  isNext = false,
  initialLiked = false,
  initialBookmarked = false,
  initialFollowing = false,
  commentsOpen = false,
  onToggleComments,
}: {
  video: VideoResponse
  owner?: VideoFeedOwner
  labels?: LabelResponse[]
  playbackUrl?: string
  isActive: boolean
  isNext?: boolean
  initialLiked?: boolean
  initialBookmarked?: boolean
  initialFollowing?: boolean
  commentsOpen?: boolean
  onToggleComments?: () => void
}) {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const toast = useToast()
  const { likeMutation, bookmarkMutation } = useVideoReactions()
  const followMutation = useFollowMutation(user?.id)

  const shouldPreload = isActive || isNext
  const needsOwnerFetch = !initialOwner
  const ownerQuery = usePublicUser(needsOwnerFetch ? video.owner_id : null)
  const owner = initialOwner ?? ownerQuery.data

  const playbackQuery = useVideoPlayback(video.id, shouldPreload && !initialPlaybackUrl)
  const resolvedPlaybackUrl = initialPlaybackUrl ?? playbackQuery.data?.playback_url ?? null

  const [likedOverride, setLikedOverride] = useState<boolean | null>(null)
  const [likeDelta, setLikeDelta] = useState(0)
  const [bookmarkedOverride, setBookmarkedOverride] = useState<boolean | null>(null)
  const [followingOverride, setFollowingOverride] = useState<boolean | null>(null)
  const [commentOpen, setCommentOpen] = useState(false)
  const [reportOpen, setReportOpen] = useState(false)
  const [authPrompt, setAuthPrompt] = useState<string | null>(null)
  const [expanded, setExpanded] = useState(false)

  const liked = likedOverride ?? initialLiked
  const likeCount = Math.max(0, video.like_count + likeDelta)
  const bookmarked = bookmarkedOverride ?? initialBookmarked
  const following = followingOverride ?? initialFollowing

  const watchRef = useRef({
    eventId: '',
    maxTimeMs: 0,
    replays: 0,
    lastTime: 0,
    sent: false,
  })

  const flushView = useCallback(async () => {
    if (!isAuthenticated || !video.video_duration_ms) return
    const state = watchRef.current
    if (state.sent || state.maxTimeMs < 500) return
    state.sent = true
    try {
      await videosApi.trackView(video.id, {
        event_id: state.eventId,
        watch_time: Math.round(state.maxTimeMs),
        replay_count: state.replays,
      })
    } catch {
      // View tracking failures should never disrupt playback.
    }
  }, [isAuthenticated, video.id, video.video_duration_ms])

  // Start a fresh watch session when becoming active, and flush it in cleanup before resetting.
  useEffect(() => {
    if (!isActive) return
    watchRef.current = {
      eventId: crypto.randomUUID(),
      maxTimeMs: 0,
      replays: 0,
      lastTime: 0,
      sent: false,
    }
    return () => {
      void flushView()
    }
  }, [video.id, isActive, flushView])

  const currentPlaybackSecRef = useRef(0)

  function seedDetailCache(): void {
    queryClient.setQueryData(videoKeys.detail(video.id), video)
    if (resolvedPlaybackUrl) {
      queryClient.setQueryData(videoKeys.playback(video.id), {
        playback_url: resolvedPlaybackUrl,
        expires_in: 3600,
      })
    }
    if (owner) {
      queryClient.setQueryData(userKeys.detail(video.owner_id), owner)
    }
  }

  const handleProgress = useCallback(
    ({ currentTime, duration, ended }: { currentTime: number; duration: number; ended: boolean }) => {
      currentPlaybackSecRef.current = currentTime
      const state = watchRef.current
      const currentMs = currentTime * 1000
      if (currentMs > state.maxTimeMs) state.maxTimeMs = currentMs
      if (state.lastTime > 1 && currentTime < 0.5 && duration > 1) {
        state.replays += 1
      }
      state.lastTime = currentTime

      const thresholdMs = (video.video_duration_ms || duration * 1000) * 0.3
      if (!state.sent && thresholdMs > 0 && state.maxTimeMs >= thresholdMs) {
        void flushView()
      }
      if (ended && !state.sent) {
        void flushView()
      }
    },
    [flushView, video.video_duration_ms],
  )

  const isOwner = user?.id === video.owner_id

  async function handleLike(): Promise<void> {
    if (!isAuthenticated) {
      setAuthPrompt('thích video này')
      return
    }
    const next = !liked
    setLikedOverride(next)
    setLikeDelta((prev) => prev + (next ? 1 : -1))
    try {
      await likeMutation.mutateAsync({ videoId: video.id, liked: next })
    } catch (err) {
      setLikedOverride(!next)
      setLikeDelta((prev) => prev + (next ? -1 : 1))
      toast.error(getErrorMessage(err, 'Không thể thực hiện thao tác.'))
    }
  }

  async function handleBookmark(): Promise<void> {
    if (!isAuthenticated) {
      setAuthPrompt('lưu video này')
      return
    }
    const next = !bookmarked
    setBookmarkedOverride(next)
    try {
      await bookmarkMutation.mutateAsync({ videoId: video.id, bookmarked: next })
      toast.success(next ? 'Đã lưu video.' : 'Đã bỏ lưu video.')
    } catch (err) {
      setBookmarkedOverride(!next)
      toast.error(getErrorMessage(err, 'Không thể thực hiện thao tác.'))
    }
  }

  async function handleFollow(): Promise<void> {
    if (!isAuthenticated) {
      setAuthPrompt('theo dõi tác giả này')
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

  return (
    <article className="relative flex h-[calc(100dvh-124px)] w-full shrink-0 snap-start items-center justify-center px-2 py-3 lg:h-[calc(100dvh-60px)] lg:px-6 lg:py-4">
      <div className="relative flex h-full w-full max-w-[560px] items-center justify-center gap-3 sm:gap-4">
        <div className="relative h-full w-full overflow-hidden rounded-2xl border border-border-subtle bg-stage shadow-2xl">
          <HlsVideoPlayer
            src={shouldPreload ? resolvedPlaybackUrl : null}
            thumbnailUrl={video.thumbnail_url}
            autoPlay={isActive}
            loop
            onPlaybackProgress={handleProgress}
            onNeedRefreshUrl={() => {
              void playbackQuery.refetch()
            }}
          />

          <div className="pointer-events-none absolute inset-x-0 bottom-12 z-10 bg-linear-to-t from-black/85 via-black/45 to-transparent px-4 pt-12 pb-3">
            <div className="pointer-events-auto space-y-2">
              <div className="flex flex-wrap items-center gap-2.5">
                <Link
                  to="/users/$userId"
                  params={{ userId: video.owner_id }}
                  className="inline-flex min-w-0 items-center gap-2"
                >
                  <Avatar
                    src={owner?.avatar_url}
                    name={owner?.display_name ?? owner?.username ?? 'J'}
                    size="sm"
                  />
                  <div className="min-w-0">
                    <span className="block truncate text-sm font-semibold text-white">
                      {owner?.display_name ?? 'Người dùng Janus'}
                    </span>
                    <span className="block truncate text-[11px] text-white/70">
                      @{owner?.username ?? video.owner_id.slice(0, 8)}
                    </span>
                  </div>
                </Link>
                {!isOwner && (
                  <button
                    type="button"
                    onClick={handleFollow}
                    className={cn(
                      'rounded-full border px-3 py-1 text-xs font-semibold transition-colors',
                      following
                        ? 'border-white/30 bg-white/15 text-white'
                        : 'border-brand bg-brand text-white hover:bg-brand-hover',
                    )}
                  >
                    {following ? 'Đang theo dõi' : 'Theo dõi'}
                  </button>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-3 text-[11px] text-white/75">
                <span className="inline-flex items-center gap-1 tabular-nums">
                  <Eye className="size-3.5" /> {formatCompactNumber(video.view_count)} lượt xem
                </span>
                <span className="inline-flex items-center gap-1">
                  <Clock className="size-3.5" /> {formatRelativeTime(video.published_at ?? video.created_at)}
                </span>
              </div>

              {(video.caption || video.description) && (
                <div>
                  <p className={cn('text-sm leading-snug text-white', !expanded && 'line-clamp-2')}>
                    {video.caption || video.description}
                  </p>
                  {(video.caption?.length ?? 0) > 90 && (
                    <button
                      type="button"
                      onClick={() => setExpanded((prev) => !prev)}
                      className="mt-0.5 text-xs font-medium text-brand-hover hover:underline"
                    >
                      {expanded ? 'Thu gọn' : 'Xem thêm'}
                    </button>
                  )}
                </div>
              )}

              {labels.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {labels.map((label) => (
                    <Link key={label.id} to="/labels/$slug" params={{ slug: label.slug }}>
                      <Badge tone="neutral" className="border-white/15 bg-black/45 text-white/90 hover:border-brand/50">
                        #{label.name}
                      </Badge>
                    </Link>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>

        <div className="absolute right-3 bottom-24 z-20 flex flex-col items-center gap-3 sm:static sm:self-end sm:pb-6">
          <ActionButton
            active={liked}
            activeClass="text-brand bg-brand-soft border-brand/30"
            label={formatCompactNumber(likeCount)}
            ariaLabel="Thích video"
            onClick={handleLike}
          >
            <Heart className={cn('size-5', liked && 'fill-brand')} />
          </ActionButton>

          <ActionButton
            active={onToggleComments ? commentsOpen : commentOpen}
            activeClass="text-brand bg-brand-soft border-brand/30"
            label={formatCompactNumber(video.comment_count)}
            ariaLabel={commentsOpen ? 'Đóng bình luận' : 'Mở bình luận'}
            onClick={() => (onToggleComments ? onToggleComments() : setCommentOpen(true))}
          >
            <MessageCircle className="size-5" />
          </ActionButton>

          <ActionButton
            active={bookmarked}
            activeClass="text-accent bg-accent-soft border-accent/30"
            label={bookmarked ? 'Đã lưu' : 'Lưu'}
            ariaLabel={bookmarked ? 'Bỏ lưu video' : 'Lưu video'}
            onClick={handleBookmark}
          >
            <Bookmark className={cn('size-5', bookmarked && 'fill-accent')} />
          </ActionButton>

          <Link
            to="/videos/$videoId"
            params={{ videoId: video.id }}
            search={() => ({
              t: currentPlaybackSecRef.current > 0.5 ? Math.floor(currentPlaybackSecRef.current) : undefined,
            })}
            onClick={seedDetailCache}
            aria-label="Mở trang chi tiết video"
            className="flex flex-col items-center gap-1 text-[11px] font-medium text-white/85 sm:text-secondary"
          >
            <span className="grid size-11 place-items-center rounded-full border border-white/15 bg-black/50 backdrop-blur-xs transition-colors hover:border-border-strong hover:text-primary sm:border-border-subtle sm:bg-surface-1">
              <ExternalLink className="size-4" />
            </span>
            <span>Chi tiết</span>
          </Link>

          {!isOwner && (
            <ActionButton
              label="Báo cáo"
              ariaLabel="Báo cáo video"
              onClick={() => (isAuthenticated ? setReportOpen(true) : setAuthPrompt('báo cáo video này'))}
            >
              <Flag className="size-4" />
            </ActionButton>
          )}
        </div>
      </div>

      {!onToggleComments && (
        <CommentDrawer
          open={commentOpen}
          videoId={video.id}
          allowComments={video.allow_comments}
          commentCount={video.comment_count}
          onClose={() => setCommentOpen(false)}
        />
      )}

      <ReportDialog
        open={reportOpen}
        title="Báo cáo video vi phạm"
        onClose={() => setReportOpen(false)}
        onSubmit={(payload) => videosApi.report(video.id, payload)}
      />

      <AuthPromptModal
        open={Boolean(authPrompt)}
        onClose={() => setAuthPrompt(null)}
        actionLabel={authPrompt ?? 'thực hiện thao tác này'}
      />
    </article>
  )
}

function ActionButton({
  active = false,
  activeClass,
  label,
  ariaLabel,
  onClick,
  children,
}: {
  active?: boolean
  activeClass?: string
  label: string
  ariaLabel: string
  onClick: () => void
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={ariaLabel}
      className="flex flex-col items-center gap-1 text-[11px] font-medium text-white/85 sm:text-secondary"
    >
      <span
        className={cn(
          'grid size-11 place-items-center rounded-full border border-white/15 bg-black/50 backdrop-blur-xs transition-all hover:scale-105 hover:border-border-strong hover:text-primary sm:border-border-subtle sm:bg-surface-1',
          active && activeClass,
        )}
      >
        {children}
      </span>
      <span className="tabular-nums">{label}</span>
    </button>
  )
}
