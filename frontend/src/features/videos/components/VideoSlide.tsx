import { Link } from '@tanstack/react-router'
import { Bookmark, Flag, Heart, Info, MessageCircle } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { cn } from '@/lib/cn'
import { getErrorMessage } from '@/lib/api-error'
import { formatCompactNumber } from '@/lib/format'
import { useAuth } from '@/features/auth/AuthContext'
import { useFollowMutation, usePublicUser } from '@/features/users/hooks'
import { CommentDrawer } from '@/features/comments/components/CommentDrawer'
import { Avatar, AuthPromptModal, HlsVideoPlayer } from '@/components/shared'
import { useToast } from '@/components/ui'
import type { LabelResponse } from '@/features/labels/types'
import { videosApi } from '../api'
import { useVideoPlayback, useVideoReactions } from '../hooks'
import type { VideoFeedOwner, VideoResponse } from '../types'
import { ReportDialog } from './ReportDialog'
import { VideoDetailDrawer } from './VideoDetailDrawer'

export function VideoSlide({
  video,
  owner: initialOwner,
  labels = [],
  playbackUrl: initialPlaybackUrl,
  isActive,
  shouldKeepLoaded = false,
  initialLiked = false,
  initialBookmarked = false,
  initialFollowing = false,
  commentCount,
  commentsOpen = false,
  detailsOpen = false,
  onToggleComments,
  onToggleDetails,
  onLikeStateChange,
  onCommentCountChange,
  onFollowStateChange,
}: {
  video: VideoResponse
  owner?: VideoFeedOwner
  labels?: LabelResponse[]
  playbackUrl?: string
  isActive: boolean
  shouldKeepLoaded?: boolean
  initialLiked?: boolean
  initialBookmarked?: boolean
  initialFollowing?: boolean
  commentCount?: number
  commentsOpen?: boolean
  detailsOpen?: boolean
  onToggleComments?: () => void
  onToggleDetails?: () => void
  onLikeStateChange?: (videoId: string, state: { count: number; baseServerCount: number } | null) => void
  onCommentCountChange?: (videoId: string, total: number) => void
  onFollowStateChange?: (ownerId: string, following: boolean) => void
}) {
  const { user, isAuthenticated } = useAuth()
  const toast = useToast()
  const { likeMutation, bookmarkMutation } = useVideoReactions()
  const followMutation = useFollowMutation(user?.id)

  const shouldPreload = isActive || shouldKeepLoaded
  const needsOwnerFetch = !initialOwner
  const ownerQuery = usePublicUser(needsOwnerFetch ? video.owner_id : null)
  const owner = initialOwner ?? ownerQuery.data

  const playbackQuery = useVideoPlayback(video.id, shouldPreload && !initialPlaybackUrl)
  const resolvedPlaybackUrl = initialPlaybackUrl ?? playbackQuery.data?.playback_url ?? null

  const [likeOverride, setLikeOverride] = useState<{
    videoId: string
    liked: boolean
    count: number
    baseServerCount: number
  } | null>(null)
  const [localCommentCountState, setLocalCommentCountState] = useState<{
    videoId: string
    total: number
  } | null>(null)
  const [bookmarkedOverride, setBookmarkedOverride] = useState<boolean | null>(null)
  const [followingOverride, setFollowingOverride] = useState<boolean | null>(null)
  const [commentOpen, setCommentOpen] = useState(false)
  const [detailOpen, setDetailOpen] = useState(false)
  const [reportOpen, setReportOpen] = useState(false)
  const [authPrompt, setAuthPrompt] = useState<string | null>(null)

  const activeLikeOverride =
    likeOverride && likeOverride.videoId === video.id ? likeOverride : null
  const liked = activeLikeOverride ? activeLikeOverride.liked : initialLiked
  const likeCount = activeLikeOverride
    ? video.like_count !== activeLikeOverride.baseServerCount
      ? video.like_count
      : activeLikeOverride.count
    : video.like_count
  const localCommentCount =
    localCommentCountState && localCommentCountState.videoId === video.id
      ? localCommentCountState.total
      : undefined
  const displayedCommentCount = commentCount ?? localCommentCount ?? video.comment_count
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
    const prevOverride = activeLikeOverride
    const next = !liked
    const nextCount = Math.max(0, likeCount + (next ? 1 : -1))
    const baseServerCount = video.like_count
    setLikeOverride({ videoId: video.id, liked: next, count: nextCount, baseServerCount })
    onLikeStateChange?.(video.id, { count: nextCount, baseServerCount })
    try {
      await likeMutation.mutateAsync({ videoId: video.id, liked: next })
    } catch (err) {
      setLikeOverride(prevOverride)
      onLikeStateChange?.(
        video.id,
        prevOverride
          ? { count: prevOverride.count, baseServerCount: prevOverride.baseServerCount }
          : null,
      )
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
    onFollowStateChange?.(video.owner_id, next)
    try {
      await followMutation.mutateAsync({
        targetUserId: video.owner_id,
        follow: next,
        sourceVideoId: next ? video.id : undefined,
      })
    } catch (err) {
      setFollowingOverride(!next)
      onFollowStateChange?.(video.owner_id, !next)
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

              {(video.caption || video.description) && (
                <button
                  type="button"
                  onClick={() => (onToggleDetails ? onToggleDetails() : setDetailOpen(true))}
                  className="block w-full text-left"
                  title="Xem chi tiết video"
                >
                  <p className="truncate text-sm font-medium leading-snug text-white transition-colors hover:text-white/80">
                    {video.caption || video.description}
                  </p>
                </button>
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
            label={formatCompactNumber(displayedCommentCount)}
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

          <ActionButton
            active={onToggleDetails ? detailsOpen : detailOpen}
            activeClass="text-brand bg-brand-soft border-brand/30"
            label="Chi tiết"
            ariaLabel={detailsOpen ? 'Đóng chi tiết video' : 'Xem chi tiết video'}
            onClick={() => (onToggleDetails ? onToggleDetails() : setDetailOpen(true))}
          >
            <Info className="size-5" />
          </ActionButton>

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
          commentCount={displayedCommentCount}
          onTotalChange={(id, total) => {
            setLocalCommentCountState({ videoId: id, total })
            onCommentCountChange?.(id, total)
          }}
          onClose={() => setCommentOpen(false)}
        />
      )}

      {!onToggleDetails && (
        <VideoDetailDrawer
          open={detailOpen}
          video={video}
          owner={owner}
          labels={labels}
          likeCount={likeCount}
          following={following}
          onClose={() => setDetailOpen(false)}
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
