import { createFileRoute, Link, useNavigate, useRouter } from '@tanstack/react-router'
import { ArrowLeft, Bookmark, Clock, Eye, Flag, Heart, MessageCircle, Pencil, UploadCloud } from 'lucide-react'
import { useEffect, useState } from 'react'
import { z } from 'zod'
import { cn } from '@/lib/cn'
import { getErrorMessage } from '@/lib/api-error'
import { isPendingVideoStatus, VIDEO_STATUS_META, VideoStatus } from '@/lib/enum-labels'
import { formatCompactNumber, formatDateTime, formatDurationMs } from '@/lib/format'
import { useAuth } from '@/features/auth/AuthContext'
import { useFollowMutation, useMyFollowingsIds, usePublicUser } from '@/features/users/hooks'
import { videosApi } from '@/features/videos/api'
import {
  useBookmarkedVideoIds,
  useLikedVideoIds,
  useVideoDetail,
  useVideoPlayback,
  useVideoReactions,
} from '@/features/videos/hooks'
import { CommentDrawer } from '@/features/comments/components/CommentDrawer'
import { ReportDialog } from '@/features/videos/components/ReportDialog'
import { AppealModal } from '@/features/videos/components/AppealModal'
import { VideoAIModerationCard } from '@/features/videos/components/VideoAIModerationCard'
import { AuthPromptModal, HlsVideoPlayer, UserIdentity } from '@/components/shared'
import { AlertBanner, Button, Card, CardBody, PageLoader, StatusBadge, useToast } from '@/components/ui'

const searchSchema = z.object({
  t: z.coerce.number().min(0).optional().catch(undefined),
})

export const Route = createFileRoute('/_app/videos/$videoId')({
  validateSearch: (search) => searchSchema.parse(search),
  component: VideoDetailPage,
})

function VideoDetailPage() {
  const { videoId } = Route.useParams()
  const { t: startTime } = Route.useSearch()
  const navigate = useNavigate()
  const router = useRouter()
  const { user, isAuthenticated } = useAuth()
  const toast = useToast()
  const videoQuery = useVideoDetail(videoId, {
    refetchInterval: (query) => {
      const data = query.state.data
      if (
        data &&
        user?.id === data.owner_id &&
        data.status !== VideoStatus.UPLOADING &&
        isPendingVideoStatus(data.status)
      ) {
        return 3000
      }
      return false
    },
  })
  const video = videoQuery.data
  const ownerQuery = usePublicUser(video?.owner_id)
  const playbackQuery = useVideoPlayback(videoId, Boolean(video?.hls_master_path))
  const likedIds = useLikedVideoIds(isAuthenticated)
  const bookmarkedIds = useBookmarkedVideoIds(isAuthenticated)
  const followingsIds = useMyFollowingsIds(user?.id)
  const { likeMutation, bookmarkMutation } = useVideoReactions()
  const followMutation = useFollowMutation(user?.id)

  const [commentOpen, setCommentOpen] = useState(false)
  const [isDesktop, setIsDesktop] = useState(() =>
    typeof window !== 'undefined' ? window.matchMedia('(min-width: 1024px)').matches : true,
  )
  const [reportOpen, setReportOpen] = useState(false)

  useEffect(() => {
    const mql = window.matchMedia('(min-width: 1024px)')
    const onChange = (event: MediaQueryListEvent) => setIsDesktop(event.matches)
    mql.addEventListener('change', onChange)
    return () => mql.removeEventListener('change', onChange)
  }, [])
  const [appealOpen, setAppealOpen] = useState(false)
  const [authPrompt, setAuthPrompt] = useState<string | null>(null)
  const [likedOverride, setLikedOverride] = useState<boolean | null>(null)
  const [bookmarkedOverride, setBookmarkedOverride] = useState<boolean | null>(null)
  const [followingOverride, setFollowingOverride] = useState<boolean | null>(null)
  const [likeDelta, setLikeDelta] = useState(0)
  const [seekRequest, setSeekRequest] = useState<{
    time: number
    endTime?: number | null
    autoPlay?: boolean
    seq: number
  } | null>(null)

  function handleSeekToRange(startMs: number, endMs: number): void {
    const startSec = Math.max(0, startMs) / 1000
    const endSec = Math.max(0, endMs) / 1000
    const hasRange = endSec > startSec
    setSeekRequest((prev) => ({
      time: startSec,
      endTime: hasRange ? endSec : null,
      autoPlay: true,
      seq: (prev?.seq ?? 0) + 1,
    }))
  }

  const liked = likedOverride ?? (video ? likedIds.data?.has(video.id) ?? false : false)
  const bookmarked = bookmarkedOverride ?? (video ? bookmarkedIds.data?.has(video.id) ?? false : false)
  const following = followingOverride ?? (video ? followingsIds.data?.has(video.owner_id) ?? false : false)
  const likeCount = Math.max(0, (video?.like_count ?? 0) + likeDelta)

  if (videoQuery.isLoading) return <PageLoader label="Đang tải video…" />
  if (videoQuery.isError || !video) {
    return (
      <div className="mx-auto max-w-2xl space-y-4 px-4 py-12">
        <AlertBanner>{getErrorMessage(videoQuery.error, 'Không tìm thấy video.')}</AlertBanner>
        <Link to="/">
          <Button variant="ghost" leftIcon={<ArrowLeft className="size-4" />}>
            Quay lại trang chủ
          </Button>
        </Link>
      </div>
    )
  }

  const isOwner = user?.id === video.owner_id

  function handleBack(): void {
    if (router.history.canGoBack()) {
      router.history.back()
    } else {
      void navigate({ to: '/' })
    }
  }

  async function toggleLike(): Promise<void> {
    if (!isAuthenticated) return setAuthPrompt('thích video này')
    const next = !liked
    setLikedOverride(next)
    setLikeDelta((prev) => prev + (next ? 1 : -1))
    try {
      await likeMutation.mutateAsync({ videoId: video!.id, liked: next })
    } catch (err) {
      setLikedOverride(!next)
      setLikeDelta((prev) => prev + (next ? -1 : 1))
      toast.error(getErrorMessage(err))
    }
  }

  async function toggleBookmark(): Promise<void> {
    if (!isAuthenticated) return setAuthPrompt('lưu video này')
    const next = !bookmarked
    setBookmarkedOverride(next)
    try {
      await bookmarkMutation.mutateAsync({ videoId: video!.id, bookmarked: next })
      toast.success(next ? 'Đã lưu video.' : 'Đã bỏ lưu video.')
    } catch (err) {
      setBookmarkedOverride(!next)
      toast.error(getErrorMessage(err))
    }
  }

  async function toggleFollow(): Promise<void> {
    if (!isAuthenticated) return setAuthPrompt('theo dõi tác giả này')
    const next = !following
    setFollowingOverride(next)
    try {
      await followMutation.mutateAsync({
        targetUserId: video!.owner_id,
        follow: next,
        sourceVideoId: next ? video!.id : undefined,
      })
    } catch (err) {
      setFollowingOverride(!next)
      toast.error(getErrorMessage(err))
    }
  }

  return (
    <div className="w-full lg:flex lg:h-[calc(100dvh-60px)]">
      <div className="min-w-0 flex-1 lg:overflow-y-auto">
        <div className="mx-auto w-full max-w-6xl space-y-5 px-4 py-6 lg:px-6">
      <div className="flex items-center justify-between gap-3">
        <button
          type="button"
          onClick={handleBack}
          className="inline-flex items-center gap-1.5 text-sm text-secondary hover:text-primary"
        >
          <ArrowLeft className="size-4" /> Quay lại
        </button>
        <div className="flex items-center gap-2">
          {video.status !== VideoStatus.PUBLISHED && <StatusBadge meta={VIDEO_STATUS_META[video.status]} />}
          {isOwner && video.status === VideoStatus.UPLOADING && (
            <Link to="/videos/$videoId/edit" params={{ videoId: video.id }}>
              <Button size="sm" leftIcon={<UploadCloud className="size-3.5" />}>
                Tải lên
              </Button>
            </Link>
          )}
          {isOwner && (
            <Link to="/videos/$videoId/edit" params={{ videoId: video.id }}>
              <Button variant="secondary" size="sm" leftIcon={<Pencil className="size-3.5" />}>
                Chỉnh sửa
              </Button>
            </Link>
          )}
          {isOwner && video.status === VideoStatus.REJECTED && (
            <Button variant="amber" size="sm" onClick={() => setAppealOpen(true)}>
              Gửi khiếu nại
            </Button>
          )}
        </div>
      </div>

      <div
        className={cn(
          'grid grid-cols-1 gap-6',
          !(commentOpen && isDesktop) && 'lg:grid-cols-[minmax(0,1fr)_360px]',
        )}
      >
        <div className="aspect-video w-full overflow-hidden rounded-2xl border border-border-subtle bg-stage shadow-xl lg:aspect-[16/10]">
          {playbackQuery.data?.playback_url ? (
            <HlsVideoPlayer
              src={playbackQuery.data.playback_url}
              thumbnailUrl={video.thumbnail_url}
              initialTime={startTime}
              seekRequest={seekRequest}
              autoPlay
              onNeedRefreshUrl={() => void playbackQuery.refetch()}
            />
          ) : isOwner && video.status === VideoStatus.UPLOADING ? (
            <div className="flex size-full flex-col items-center justify-center gap-3 p-6 text-center">
              <div className="grid size-12 place-items-center rounded-2xl bg-brand-soft text-brand">
                <UploadCloud className="size-6" />
              </div>
              <div className="space-y-1">
                <p className="text-sm font-medium text-primary">Video chưa được tải lên hoàn tất</p>
                <p className="text-xs text-secondary">Vui lòng tải tệp video MP4 lên để hệ thống xử lý.</p>
              </div>
              <Link to="/videos/$videoId/edit" params={{ videoId: video.id }}>
                <Button size="sm" leftIcon={<UploadCloud className="size-3.5" />}>
                  Tải video lên
                </Button>
              </Link>
            </div>
          ) : (
            <div className="flex size-full items-center justify-center p-6 text-center text-sm text-secondary">
              {playbackQuery.isLoading
                ? 'Đang chuẩn bị luồng phát HLS…'
                : 'Video chưa sẵn sàng phát trực tuyến.'}
            </div>
          )}
        </div>

        <Card className="h-fit">
          <CardBody className="space-y-5">
            <div className="flex items-center justify-between gap-3">
              <Link to="/users/$userId" params={{ userId: video.owner_id }} className="min-w-0 flex-1">
                <UserIdentity
                  displayName={ownerQuery.data?.display_name ?? 'Người dùng Janus'}
                  username={ownerQuery.data?.username ?? video.owner_id.slice(0, 8)}
                  avatarUrl={ownerQuery.data?.avatar_url}
                />
              </Link>
              {!isOwner && (
                <Button size="sm" variant={following ? 'secondary' : 'primary'} onClick={toggleFollow}>
                  {following ? 'Đang theo dõi' : 'Theo dõi'}
                </Button>
              )}
            </div>

            <div className="space-y-2">
              <h1 className="text-lg font-bold leading-snug text-primary">
                {video.caption || 'Không có tiêu đề'}
              </h1>
              {video.description && (
                <p className="whitespace-pre-wrap text-sm leading-relaxed text-secondary">
                  {video.description}
                </p>
              )}
            </div>

            <div className="flex flex-wrap gap-4 border-y border-border-subtle py-3 text-xs text-secondary">
              <span className="inline-flex items-center gap-1.5 tabular-nums">
                <Eye className="size-4 text-muted" /> {formatCompactNumber(video.view_count)} lượt xem
              </span>
              <span className="inline-flex items-center gap-1.5 tabular-nums">
                <Clock className="size-4 text-muted" /> {formatDurationMs(video.video_duration_ms)}
              </span>
              <span>Đăng {formatDateTime(video.published_at ?? video.created_at)}</span>
            </div>

            <div className="grid grid-cols-2 gap-2">
              <Button
                variant={liked ? 'primary' : 'secondary'}
                leftIcon={<Heart className={cn('size-4', liked && 'fill-white')} />}
                onClick={toggleLike}
              >
                {formatCompactNumber(likeCount)}
              </Button>
              <Button
                variant={commentOpen ? 'primary' : 'secondary'}
                leftIcon={<MessageCircle className="size-4" />}
                aria-label={commentOpen ? 'Đóng bình luận' : 'Mở bình luận'}
                aria-pressed={commentOpen}
                onClick={() => setCommentOpen((prev) => !prev)}
              >
                {formatCompactNumber(video.comment_count)}
              </Button>
              <Button
                variant={bookmarked ? 'amber' : 'secondary'}
                leftIcon={<Bookmark className={cn('size-4', bookmarked && 'fill-current')} />}
                onClick={toggleBookmark}
              >
                {bookmarked ? 'Đã lưu' : 'Lưu'}
              </Button>
              {!isOwner && (
                <Button
                  variant="ghost"
                  leftIcon={<Flag className="size-4" />}
                  onClick={() => (isAuthenticated ? setReportOpen(true) : setAuthPrompt('báo cáo video này'))}
                >
                  Báo cáo
                </Button>
              )}
            </div>
          </CardBody>
        </Card>
      </div>

      {isOwner && (
        <VideoAIModerationCard
          videoId={video.id}
          videoStatus={video.status}
          canSeekPlayback={Boolean(playbackQuery.data?.playback_url)}
          onSeekToRange={handleSeekToRange}
        />
      )}
        </div>
      </div>

      {commentOpen && (
        isDesktop ? (
          <aside className="flex h-full w-[360px] shrink-0 border-l border-border-subtle bg-surface-1 xl:w-[400px]">
            <CommentDrawer
              key={video.id}
              open
              variant="panel"
              videoId={video.id}
              allowComments={video.allow_comments}
              commentCount={video.comment_count}
              onClose={() => setCommentOpen(false)}
            />
          </aside>
        ) : (
          <CommentDrawer
            key={`mobile-${video.id}`}
            open
            variant="drawer"
            videoId={video.id}
            allowComments={video.allow_comments}
            commentCount={video.comment_count}
            onClose={() => setCommentOpen(false)}
          />
        )
      )}

      <ReportDialog
        open={reportOpen}
        title="Báo cáo video vi phạm"
        onClose={() => setReportOpen(false)}
        onSubmit={(payload) => videosApi.report(video.id, payload)}
      />

      <AppealModal
        open={appealOpen}
        videoId={video.id}
        onClose={() => setAppealOpen(false)}
        onSubmitted={() => void videoQuery.refetch()}
      />

      <AuthPromptModal
        open={Boolean(authPrompt)}
        onClose={() => setAuthPrompt(null)}
        actionLabel={authPrompt ?? 'thực hiện thao tác này'}
      />
    </div>
  )
}
