import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { createFileRoute, Navigate, useNavigate } from '@tanstack/react-router'
import {
  Check,
  ChevronDown,
  ChevronUp,
  Eye,
  Film,
  Flag,
  Hand,
  MessageSquareWarning,
  Play,
  RotateCcw,
  Search,
  ShieldAlert,
  Trash2,
  UserCheck,
  X,
} from 'lucide-react'
import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { z } from 'zod'
import { getErrorMessage } from '@/lib/api-error'
import {
  clearPinnedScope,
  hlsPrefetcher,
  setPinnedVideos,
  type HlsTimeRangeMs,
} from '@/lib/hls-cache'
import {
  AI_CATEGORY_LABEL,
  AI_STATUS_META,
  APPEAL_STATUS_META,
  AppealDecisionStatus,
  AppealStatus,
  isStaffRole,
  MODERATION_STATUS_META,
  ModerationStatus,
  REPORT_STATUS_META,
  ReportResolutionStatus,
  ReportStatus,
  UserRole,
  VIDEO_STATUS_META,
  VideoViolationType,
  VIOLATION_TYPE_LABEL,
  VISIBILITY_META,
} from '@/lib/enum-labels'
import { formatBytes, formatDateTime, formatDurationMs } from '@/lib/format'
import { pageParamSchema } from '@/lib/schemas'
import { useZodForm } from '@/lib/use-zod-form'
import { useAuth } from '@/features/auth/AuthContext'
import { videosApi } from '@/features/videos/api'
import { useVideoPlayback, videoKeys } from '@/features/videos/hooks'
import { moderationApi, modKeys } from '@/features/moderation/api'
import { appealDecisionSchema, rejectReasonSchema } from '@/features/moderation/schemas'
import { ModUserDrawer } from '@/features/moderation/components/ModUserDrawer'
import type {
  ModerationAppealResponse,
  ModerationReportedVideoItemResponse,
  ModerationVideoResponse,
} from '@/features/moderation/types'
import { ReadOnlyRoleBanner } from '@/components/layout/MainLayout'
import { HlsVideoPlayer, UserIdentity } from '@/components/shared'
import {
  AlertBanner,
  Badge,
  Button,
  Card,
  ConfirmDialog,
  DataTable,
  EmptyState,
  FormField,
  Input,
  Modal,
  Pagination,
  Select,
  StatusBadge,
  Tabs,
  Textarea,
  useToast,
  type ColumnDef,
} from '@/components/ui'

const ModTab = {
  QUEUE: 'queue',
  REPORTS: 'reports',
  COMMENTS: 'comments',
  APPEALS: 'appeals',
} as const
type ModTab = (typeof ModTab)[keyof typeof ModTab]

const searchSchema = z.object({
  tab: z.enum(['queue', 'reports', 'comments', 'appeals']).optional(),
  page: pageParamSchema.optional(),
})

export const Route = createFileRoute('/_app/_protected/moderation')({
  validateSearch: (search) => searchSchema.parse(search),
  component: ModerationPage,
})

function formatScore(value: number | string | null | undefined): string {
  if (value === null || value === undefined) return '—'
  const num = Number(value)
  if (!Number.isFinite(num)) return String(value)
  return `${(num * 100).toFixed(1)}%`
}

type ModPreviewTarget =
  | { mode: 'queue'; video: ModerationVideoResponse }
  | { mode: 'report'; group: ModerationReportedVideoItemResponse }
  | { mode: 'appeal'; appeal: ModerationAppealResponse }

function summarizeViolations(
  reports: Array<{ violation_type: VideoViolationType }>,
): Array<{ type: VideoViolationType; count: number }> {
  const counts = new Map<VideoViolationType, number>()
  for (const report of reports) {
    counts.set(report.violation_type, (counts.get(report.violation_type) ?? 0) + 1)
  }
  return Array.from(counts.entries())
    .map(([type, count]) => ({ type, count }))
    .sort((a, b) => b.count - a.count)
}

function ModVideoPreviewModal({
  target,
  canWrite,
  currentUserId,
  isReviewPending,
  isBulkReportPending,
  isAppealPending,
  onApprove,
  onReject,
  onResolveAllReports,
  onDismissAllReports,
  onDecideAppeal,
  onClose,
}: {
  target: ModPreviewTarget | null
  canWrite: boolean
  currentUserId: string
  isReviewPending: boolean
  isBulkReportPending: boolean
  isAppealPending: boolean
  onApprove: (video: ModerationVideoResponse) => void
  onReject: (video: ModerationVideoResponse) => void
  onResolveAllReports: (videoId: string) => void
  onDismissAllReports: (videoId: string) => void
  onDecideAppeal: (appeal: ModerationAppealResponse, decision: AppealDecisionStatus) => void
  onClose: () => void
}) {
  const [seekRequest, setSeekRequest] = useState<{
    time: number
    endTime?: number | null
    autoPlay?: boolean
    seq: number
  } | null>(null)

  const videoId =
    target?.mode === 'queue'
      ? target.video.id
      : target?.mode === 'report'
        ? target.group.video.id
        : target?.mode === 'appeal'
          ? target.appeal.video.id
          : undefined

  // For appeals we only have ModerationVideoInfoResponse; fetch full ModerationVideoResponse for thumbnail & metadata.
  const videoDetailQuery = useQuery({
    queryKey: modKeys.videoDetail(videoId ?? ''),
    queryFn: () => moderationApi.getVideo(videoId!),
    enabled: Boolean(target?.mode === 'appeal' && videoId),
  })

  const baseVideo =
    target?.mode === 'queue'
      ? target.video
      : target?.mode === 'report'
        ? target.group.video
        : target?.mode === 'appeal'
          ? videoDetailQuery.data ?? target.appeal.video
          : null

  const thumbnailUrl =
    target?.mode === 'queue'
      ? target.video.thumbnail_url
      : target?.mode === 'report'
        ? target.group.video.thumbnail_url
        : videoDetailQuery.data?.thumbnail_url ?? target?.appeal.video.thumbnail_url ?? null

  // Backend allows MODERATOR/ADMIN/SUPER_ADMIN to request playback URL for any non-deleted video.
  const playbackQuery = useVideoPlayback(videoId, Boolean(target && videoId))
  const reviewsQuery = useQuery({
    queryKey: modKeys.reviews(videoId ?? ''),
    queryFn: () => moderationApi.getReviews(videoId!, { page: 1, page_size: 20 }),
    enabled: Boolean(target && videoId),
  })
  const aiModerationsQuery = useQuery({
    queryKey: modKeys.aiModerations(videoId ?? ''),
    queryFn: () => moderationApi.getAIModerations(videoId!),
    enabled: Boolean(target && videoId),
  })

  const aiResults = aiModerationsQuery.data ?? []
  const queueVideo = target?.mode === 'queue' ? target.video : null
  const isOwnQueueVideo = Boolean(queueVideo && queueVideo.owner.id === currentUserId)
  const claimedByMe = Boolean(queueVideo && queueVideo.claimed_by?.id === currentUserId)
  const reportGroup = target?.mode === 'report' ? target.group : null
  const isOwnReportedVideo = Boolean(reportGroup && reportGroup.video.owner.id === currentUserId)
  const reportViolations = reportGroup ? summarizeViolations(reportGroup.reports) : []
  const hasOpenReports = Boolean(
    reportGroup && reportGroup.reports.some((report) => report.status === ReportStatus.OPEN),
  )
  const appealItem = target?.mode === 'appeal' ? target.appeal : null
  const isOwnAppeal = Boolean(
    appealItem &&
      (appealItem.appellant.id === currentUserId || appealItem.video.owner.id === currentUserId),
  )

  const modalTitle =
    baseVideo?.caption ||
    (target?.mode === 'appeal'
      ? 'Xem video khiếu nại'
      : target?.mode === 'report'
        ? 'Xem video bị báo cáo'
        : 'Xem trước video chờ duyệt')

  function handleSeekToMs(startMs: number, endMs?: number | null): void {
    const startSec = Math.max(0, startMs) / 1000
    const endSec = endMs !== undefined && endMs !== null ? Math.max(0, endMs) / 1000 : null
    const hasRange = endSec !== null && endSec > startSec
    setSeekRequest((prev) => ({
      time: startSec,
      endTime: hasRange ? endSec : null,
      autoPlay: hasRange,
      seq: (prev?.seq ?? 0) + 1,
    }))
  }

  return (
    <Modal
      open={Boolean(target)}
      title={modalTitle}
      description={
        baseVideo
          ? `Đăng bởi @${baseVideo.owner.username} · ${VISIBILITY_META[baseVideo.visibility].label} · ${VIDEO_STATUS_META[baseVideo.status].label}`
          : undefined
      }
      size="xl"
      onClose={onClose}
    >
      <div className="space-y-4">
        <div className="aspect-video w-full overflow-hidden rounded-xl bg-stage">
          {playbackQuery.isLoading ? (
            <div className="flex size-full items-center justify-center text-sm text-secondary">
              Đang tạo URL phát HLS…
            </div>
          ) : playbackQuery.isError ? (
            <div className="flex size-full items-center justify-center p-6">
              <AlertBanner>{getErrorMessage(playbackQuery.error, 'Không thể phát video này.')}</AlertBanner>
            </div>
          ) : (
            <HlsVideoPlayer
              src={playbackQuery.data?.playback_url}
              thumbnailUrl={thumbnailUrl}
              seekRequest={seekRequest}
              onNeedRefreshUrl={() => void playbackQuery.refetch()}
            />
          )}
        </div>

        {reportGroup && (
          <div className="space-y-2 rounded-xl border border-warning/30 bg-surface-2 p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="flex items-center gap-1.5 text-xs font-semibold text-primary">
                <Flag className="size-3.5 text-warning" />
                Tóm tắt báo cáo ({reportGroup.report_count})
              </h3>
              <span className="text-[11px] text-muted tabular-nums">
                Mới nhất: {formatDateTime(reportGroup.latest_reported_at)}
              </span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {reportViolations.map(({ type, count }) => (
                <Badge key={type} tone="danger">
                  {VIOLATION_TYPE_LABEL[type]} ×{count}
                </Badge>
              ))}
            </div>
          </div>
        )}

        {appealItem && (
          <div className="space-y-2 rounded-xl border border-accent/30 bg-surface-2 p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="flex items-center gap-1.5 text-xs font-semibold text-primary">
                <MessageSquareWarning className="size-3.5 text-accent" />
                Nội dung khiếu nại từ @{appealItem.appellant.username}
              </h3>
              <div className="flex items-center gap-2">
                <StatusBadge meta={APPEAL_STATUS_META[appealItem.status]} dot={false} />
                <span className="text-[11px] text-muted tabular-nums">
                  {formatDateTime(appealItem.created_at)}
                </span>
              </div>
            </div>
            <p className="text-xs leading-relaxed text-secondary">“{appealItem.detail}”</p>
            {appealItem.decision_reason && (
              <p className="text-[11px] text-muted">
                Quyết định trước đó: {appealItem.decision_reason}
              </p>
            )}
          </div>
        )}

        <div className="space-y-3 rounded-xl border border-border-subtle bg-surface-2 p-3.5">
          <div className="flex items-center justify-between gap-2">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold text-secondary">
              <ShieldAlert className="size-3.5 text-accent" />
              Kết quả & bằng chứng từ mô hình AI
            </h3>
            {aiResults.length > 0 && (
              <span className="text-[11px] text-muted">{aiResults.length} mô hình</span>
            )}
          </div>

          {aiModerationsQuery.isLoading ? (
            <p className="text-xs text-muted">Đang tải kết quả kiểm duyệt AI…</p>
          ) : aiModerationsQuery.isError ? (
            <AlertBanner>
              {getErrorMessage(aiModerationsQuery.error, 'Không thể tải kết quả kiểm duyệt AI.')}
            </AlertBanner>
          ) : aiResults.length === 0 ? (
            <p className="text-xs text-muted">Chưa có kết quả từ mô hình AI cho video này.</p>
          ) : (
            <div className="space-y-3">
              {aiResults.map((result) => {
                const scoreNum = result.max_score !== null ? Number(result.max_score) : null
                const reviewPct = Math.max(0, Math.min(100, Number(result.review_threshold) * 100))
                const blockPct = Math.max(0, Math.min(100, Number(result.block_threshold) * 100))
                const scorePct = scoreNum !== null && Number.isFinite(scoreNum) ? Math.max(0, Math.min(100, scoreNum * 100)) : 0
                const barTone =
                  result.status === 'BLOCK'
                    ? 'bg-danger'
                    : result.status === 'REVIEW'
                      ? 'bg-warning'
                      : result.status === 'ALLOW'
                        ? 'bg-success'
                        : 'bg-brand'

                return (
                  <div
                    key={result.id}
                    className="space-y-2.5 rounded-lg border border-border-subtle bg-surface-1 p-3"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone="neutral">{AI_CATEGORY_LABEL[result.category] ?? result.category}</Badge>
                        <StatusBadge meta={AI_STATUS_META[result.status]} dot={false} />
                        <span className="text-[11px] text-muted font-mono">{result.model_version}</span>
                      </div>
                      <span className="text-[11px] text-muted tabular-nums">
                        {formatDateTime(result.created_at)}
                      </span>
                    </div>

                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                        <span className="text-secondary">
                          Điểm cao nhất:{' '}
                          <span className="font-semibold text-primary tabular-nums">
                            {formatScore(result.max_score)}
                          </span>
                        </span>
                        <span className="text-[11px] text-muted tabular-nums">
                          Ngưỡng hậu kiểm: {formatScore(result.review_threshold)} · Ngưỡng chặn:{' '}
                          {formatScore(result.block_threshold)}
                        </span>
                      </div>
                      <div className="relative h-2 w-full overflow-hidden rounded-full bg-surface-3">
                        {scoreNum !== null && (
                          <div
                            className={`h-full rounded-full transition-all ${barTone}`}
                            style={{ width: `${scorePct}%` }}
                          />
                        )}
                        <div
                          className="absolute inset-y-0 w-0.5 bg-warning"
                          style={{ left: `${reviewPct}%` }}
                          title={`Ngưỡng hậu kiểm: ${formatScore(result.review_threshold)}`}
                        />
                        <div
                          className="absolute inset-y-0 w-0.5 bg-danger"
                          style={{ left: `${blockPct}%` }}
                          title={`Ngưỡng chặn: ${formatScore(result.block_threshold)}`}
                        />
                      </div>
                    </div>

                    {result.evidences.length > 0 ? (
                      <div className="space-y-1.5 pt-1">
                        <p className="text-[11px] font-medium text-secondary">
                          Bằng chứng theo mốc thời gian ({result.evidences.length})
                        </p>
                        <div className="flex flex-wrap gap-1.5">
                          {result.evidences.map((evidence) => (
                            <button
                              key={evidence.id}
                              type="button"
                              onClick={() => handleSeekToMs(evidence.start_time_ms, evidence.end_time_ms)}
                              className="inline-flex items-center gap-1.5 rounded-md border border-border-subtle bg-surface-2 px-2 py-1 text-[11px] text-primary transition-colors hover:border-brand hover:bg-surface-3"
                              title="Bấm để phát đoạn bằng chứng này và tự dừng khi kết thúc"
                            >
                              <Play className="size-3 text-brand" />
                              <span className="tabular-nums font-medium">
                                {formatDurationMs(evidence.start_time_ms)} – {formatDurationMs(evidence.end_time_ms)}
                              </span>
                              <span className="text-muted tabular-nums">
                                ({formatScore(evidence.max_score)})
                              </span>
                            </button>
                          ))}
                        </div>
                      </div>
                    ) : (
                      <p className="text-[11px] text-muted">Không ghi nhận đoạn thời gian bằng chứng nào.</p>
                    )}
                  </div>
                )
              })}
            </div>
          )}
        </div>

        {(reviewsQuery.data?.items ?? []).length > 0 && (
          <div className="space-y-2 rounded-xl border border-border-subtle bg-surface-2 p-3.5">
            <h3 className="text-xs font-semibold text-secondary">Lịch sử kiểm duyệt</h3>
            <ul className="space-y-2">
              {(reviewsQuery.data?.items ?? []).map((review) => (
                <li key={review.id} className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="flex items-center gap-2">
                    <StatusBadge meta={MODERATION_STATUS_META[review.status]} dot={false} />
                    {review.moderator && <span className="text-secondary">@{review.moderator.username}</span>}
                    {review.reject_reason && <span className="text-muted">— {review.reject_reason}</span>}
                  </div>
                  <span className="text-muted tabular-nums">{formatDateTime(review.created_at)}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {queueVideo && canWrite && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border-subtle pt-4">
            {isOwnQueueVideo ? (
              <span className="text-xs text-muted">
                Bạn không thể kiểm duyệt video do chính mình tải lên.
              </span>
            ) : claimedByMe ? (
              <>
                <span className="text-xs text-muted">
                  Sau khi xem video và kết quả AI, chọn quyết định kiểm duyệt:
                </span>
                <div className="flex items-center gap-2">
                  <Button
                    size="sm"
                    variant="danger"
                    leftIcon={<X className="size-3.5" />}
                    disabled={isReviewPending}
                    onClick={() => onReject(queueVideo)}
                  >
                    Từ chối
                  </Button>
                  <Button
                    size="sm"
                    leftIcon={<Check className="size-3.5" />}
                    isLoading={isReviewPending}
                    onClick={() => onApprove(queueVideo)}
                  >
                    Duyệt
                  </Button>
                </div>
              </>
            ) : (
              <span className="text-xs text-muted">
                {queueVideo.claimed_by
                  ? `Video đang được @${queueVideo.claimed_by.username} nhận duyệt.`
                  : 'Nhận duyệt video trong hàng đợi để mở thao tác Duyệt / Từ chối.'}
              </span>
            )}
          </div>
        )}

        {reportGroup && canWrite && hasOpenReports && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border-subtle pt-4">
            {isOwnReportedVideo ? (
              <span className="text-xs text-muted">
                Bạn không thể xử lý báo cáo trên video của chính mình.
              </span>
            ) : (
              <>
                <span className="text-xs text-muted">
                  Xác nhận xử lý sẽ đồng thời gỡ video sang trạng thái Bị từ chối.
                </span>
                <div className="flex items-center gap-2">
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={isBulkReportPending}
                    onClick={() => onDismissAllReports(reportGroup.video.id)}
                  >
                    Bác bỏ tất cả
                  </Button>
                  <Button
                    size="sm"
                    variant="danger"
                    isLoading={isBulkReportPending}
                    onClick={() => onResolveAllReports(reportGroup.video.id)}
                  >
                    Xác nhận xử lý &amp; gỡ video
                  </Button>
                </div>
              </>
            )}
          </div>
        )}

        {appealItem && canWrite && appealItem.status === AppealStatus.OPEN && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border-subtle pt-4">
            {isOwnAppeal ? (
              <span className="text-xs text-muted">
                Bạn không thể xử lý khiếu nại cho video của chính mình.
              </span>
            ) : (
              <>
                <span className="text-xs text-muted">
                  Sau khi xem video và lịch sử từ chối, chọn quyết định khiếu nại:
                </span>
                <div className="flex items-center gap-2">
                  <Button
                    size="sm"
                    variant="danger"
                    leftIcon={<X className="size-3.5" />}
                    disabled={isAppealPending}
                    onClick={() => onDecideAppeal(appealItem, AppealDecisionStatus.REJECTED)}
                  >
                    Từ chối
                  </Button>
                  <Button
                    size="sm"
                    leftIcon={<Check className="size-3.5" />}
                    disabled={isAppealPending}
                    onClick={() => onDecideAppeal(appealItem, AppealDecisionStatus.APPROVED)}
                  >
                    Chấp thuận
                  </Button>
                </div>
              </>
            )}
          </div>
        )}
      </div>
    </Modal>
  )
}

function ModerationPage() {
  const { user } = useAuth()
  const { tab = ModTab.QUEUE, page = 1 } = Route.useSearch()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const toast = useToast()

  const isAuthorized = Boolean(user && isStaffRole(user.role))
  const canWrite = user?.role === UserRole.MODERATOR
  const [searchText, setSearchText] = useState('')
  const [claimFilter, setClaimFilter] = useState<string>('')
  const [reportStatus, setReportStatus] = useState<ReportStatus>(ReportStatus.OPEN)
  const [violationFilter, setViolationFilter] = useState<VideoViolationType | ''>('')
  const [appealStatus, setAppealStatus] = useState<AppealStatus>(AppealStatus.OPEN)

  const [previewTarget, setPreviewTarget] = useState<ModPreviewTarget | null>(null)
  const [expandedReportVideoIds, setExpandedReportVideoIds] = useState<Record<string, boolean>>({})
  const [rejectTarget, setRejectTarget] = useState<ModerationVideoResponse | null>(null)
  const [appealTarget, setAppealTarget] = useState<{
    appeal: ModerationAppealResponse
    decision: AppealDecisionStatus
  } | null>(null)
  const [deleteCommentId, setDeleteCommentId] = useState<string | null>(null)
  const [inspectUserId, setInspectUserId] = useState<string | null>(null)

  const rejectForm = useZodForm(rejectReasonSchema, { reason: '' })
  const appealForm = useZodForm(appealDecisionSchema, { decision_reason: '' })

  const queueQuery = useQuery({
    queryKey: modKeys.videos({ page, search: searchText, is_claimed: claimFilter }),
    queryFn: () =>
      moderationApi.listVideos({
        page,
        page_size: 20,
        search: searchText.trim() || undefined,
        is_claimed: claimFilter === '' ? undefined : claimFilter === 'true',
      }),
    enabled: isAuthorized && tab === ModTab.QUEUE,
  })

  const reportsQuery = useQuery({
    queryKey: modKeys.groupedReports({ page, status: reportStatus, violation_type: violationFilter || undefined }),
    queryFn: () =>
      moderationApi.listGroupedReports({
        page,
        page_size: 20,
        status: reportStatus,
        violation_type: violationFilter || undefined,
      }),
    enabled: isAuthorized && tab === ModTab.REPORTS,
  })

  const commentsQuery = useQuery({
    queryKey: modKeys.comments({ page, status: reportStatus, violation_type: violationFilter || undefined }),
    queryFn: () =>
      moderationApi.listComments({
        page,
        page_size: 20,
        status: reportStatus,
        violation_type: violationFilter || undefined,
      }),
    enabled: isAuthorized && tab === ModTab.COMMENTS,
  })

  const appealsQuery = useQuery({
    queryKey: modKeys.appeals({ page, status: appealStatus }),
    queryFn: () => moderationApi.listAppeals({ page, page_size: 20, status: appealStatus }),
    enabled: isAuthorized && tab === ModTab.APPEALS,
  })

  const currentPageVideoIds = useMemo(() => {
    const ids: string[] = []
    if (tab === ModTab.QUEUE) {
      for (const item of queueQuery.data?.items ?? []) ids.push(item.id)
    } else if (tab === ModTab.REPORTS) {
      for (const group of reportsQuery.data?.items ?? []) ids.push(group.video.id)
    } else if (tab === ModTab.APPEALS) {
      for (const appeal of appealsQuery.data?.items ?? []) ids.push(appeal.video.id)
    }
    return Array.from(new Set(ids))
  }, [appealsQuery.data?.items, queueQuery.data?.items, reportsQuery.data?.items, tab])

  // Prefetch playback URLs, AI evidence metadata, opening segments, and AI evidence segments for the current page.
  useEffect(() => {
    if (!isAuthorized || currentPageVideoIds.length === 0) {
      hlsPrefetcher.cancelScope('moderation')
      clearPinnedScope('moderation-page')
      return
    }

    let cancelled = false
    setPinnedVideos('moderation-page', currentPageVideoIds)
    hlsPrefetcher.cancelScope('moderation')

    currentPageVideoIds.forEach((videoId, index) => {
      hlsPrefetcher.enqueue({
        scope: 'moderation',
        videoId,
        priority: index,
        includeHead: true,
        resolvePlaybackUrl: async () => {
          const playback = await queryClient.fetchQuery({
            queryKey: videoKeys.playback(videoId),
            queryFn: () => videosApi.getPlayback(videoId),
            staleTime: 25 * 60_000,
          })
          return playback.playback_url
        },
      })

      void queryClient
        .fetchQuery({
          queryKey: modKeys.aiModerations(videoId),
          queryFn: () => moderationApi.getAIModerations(videoId),
          staleTime: 60_000,
        })
        .then((results) => {
          if (cancelled) return
          const rangesMs: HlsTimeRangeMs[] = []
          for (const result of results) {
            for (const evidence of result.evidences) {
              rangesMs.push({
                startMs: evidence.start_time_ms,
                endMs: evidence.end_time_ms,
              })
            }
          }
          if (rangesMs.length > 0) {
            hlsPrefetcher.enqueue({
              scope: 'moderation',
              videoId,
              priority: index + 0.5,
              includeHead: true,
              rangesMs,
              resolvePlaybackUrl: async () => {
                const playback = await queryClient.fetchQuery({
                  queryKey: videoKeys.playback(videoId),
                  queryFn: () => videosApi.getPlayback(videoId),
                  staleTime: 25 * 60_000,
                })
                return playback.playback_url
              },
            })
          }
        })
        .catch(() => {
          // Background AI prefetch failures should not interrupt moderation list rendering.
        })
    })

    return () => {
      cancelled = true
    }
  }, [currentPageVideoIds, isAuthorized, queryClient])

  useEffect(() => {
    return () => {
      hlsPrefetcher.cancelScope('moderation')
      clearPinnedScope('moderation-page')
    }
  }, [])

  const claimMutation = useMutation({
    mutationFn: (videoId: string) => moderationApi.claimVideo(videoId),
    onSuccess: () => {
      toast.success('Đã nhận kiểm duyệt video.')
      void queryClient.invalidateQueries({ queryKey: ['moderation', 'videos'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const releaseMutation = useMutation({
    mutationFn: (videoId: string) => moderationApi.releaseVideo(videoId),
    onSuccess: () => {
      toast.info('Đã nhả video về hàng đợi.')
      void queryClient.invalidateQueries({ queryKey: ['moderation', 'videos'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const reviewMutation = useMutation({
    mutationFn: ({ videoId, status, reject_reason }: { videoId: string; status: ModerationStatus; reject_reason?: string }) =>
      moderationApi.createReview(videoId, { status, reject_reason }),
    onSuccess: () => {
      toast.success('Đã lưu quyết định kiểm duyệt.')
      setPreviewTarget(null)
      setRejectTarget(null)
      rejectForm.reset()
      void queryClient.invalidateQueries({ queryKey: ['moderation', 'videos'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const reportMutation = useMutation({
    mutationFn: ({ id, status }: { id: string; status: ReportResolutionStatus }) =>
      moderationApi.updateReport(id, status),
    onSuccess: (_data, vars) => {
      toast.success(
        vars.status === ReportResolutionStatus.RESOLVED
          ? 'Đã xác nhận báo cáo và gỡ video.'
          : 'Đã bác bỏ báo cáo.',
      )
      void queryClient.invalidateQueries({ queryKey: ['moderation', 'reports'] })
      void queryClient.invalidateQueries({ queryKey: ['moderation', 'videos'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const bulkReportMutation = useMutation({
    mutationFn: ({ videoId, status }: { videoId: string; status: ReportResolutionStatus }) =>
      moderationApi.updateVideoReports(videoId, status),
    onSuccess: (data) => {
      toast.success(
        data.status === ReportStatus.RESOLVED
          ? `Đã xử lý ${data.updated_count} báo cáo và gỡ video.`
          : `Đã bác bỏ ${data.updated_count} báo cáo.`,
      )
      setPreviewTarget((prev) =>
        prev?.mode === 'report' && prev.group.video.id === data.video_id ? null : prev,
      )
      void queryClient.invalidateQueries({ queryKey: ['moderation', 'reports'] })
      void queryClient.invalidateQueries({ queryKey: ['moderation', 'videos'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const deleteCommentMutation = useMutation({
    mutationFn: (commentId: string) => moderationApi.deleteComment(commentId),
    onSuccess: () => {
      toast.success('Đã ẩn bình luận vi phạm.')
      setDeleteCommentId(null)
      void queryClient.invalidateQueries({ queryKey: ['moderation', 'comments'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const appealMutation = useMutation({
    mutationFn: ({
      appealId,
      status,
      decision_reason,
    }: {
      appealId: string
      status: AppealDecisionStatus
      decision_reason?: string
    }) => moderationApi.updateAppeal(appealId, { status, decision_reason }),
    onSuccess: () => {
      toast.success('Đã xử lý khiếu nại.')
      setAppealTarget(null)
      setPreviewTarget((prev) => (prev?.mode === 'appeal' ? null : prev))
      appealForm.reset()
      void queryClient.invalidateQueries({ queryKey: ['moderation', 'appeals'] })
      void queryClient.invalidateQueries({ queryKey: ['moderation', 'videos'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  if (!user || !isStaffRole(user.role)) {
    return <Navigate to="/" replace />
  }

  function handleRejectSubmit(event: FormEvent): void {
    event.preventDefault()
    if (!rejectTarget) return
    const data = rejectForm.validate()
    if (!data) return
    reviewMutation.mutate({
      videoId: rejectTarget.id,
      status: ModerationStatus.REJECT,
      reject_reason: data.reason,
    })
  }

  function handleAppealSubmit(event: FormEvent): void {
    event.preventDefault()
    if (!appealTarget) return
    const data = appealForm.validate()
    if (!data) return
    appealMutation.mutate({
      appealId: appealTarget.appeal.id,
      status: appealTarget.decision,
      decision_reason: data.decision_reason.trim() || undefined,
    })
  }

  const videoColumns: ColumnDef<ModerationVideoResponse>[] = [
    {
      key: 'video',
      header: 'Video',
      render: (row) => (
        <div className="min-w-[200px]">
          <p className="line-clamp-1 font-medium text-primary">{row.caption || 'Không có tiêu đề'}</p>
          <p className="mt-0.5 text-xs text-muted tabular-nums">
            {formatDurationMs(row.video_duration_ms)} · {formatBytes(row.size_bytes)} · {formatDateTime(row.created_at)}
          </p>
        </div>
      ),
    },
    {
      key: 'owner',
      header: 'Tác giả',
      render: (row) => (
        <button type="button" onClick={() => setInspectUserId(row.owner.id)} className="text-left hover:opacity-80">
          <UserIdentity displayName={row.owner.display_name} username={row.owner.username} avatarUrl={row.owner.avatar_url} size="sm" />
        </button>
      ),
    },
    {
      key: 'visibility',
      header: 'Hiển thị',
      render: (row) => <StatusBadge meta={VISIBILITY_META[row.visibility]} dot={false} />,
    },
    {
      key: 'claimed',
      header: 'Người nhận',
      render: (row) =>
        row.claimed_by ? (
          <Badge tone="info" dot>
            @{row.claimed_by.username}
          </Badge>
        ) : (
          <span className="text-xs text-muted">Chưa nhận</span>
        ),
    },
    {
      key: 'actions',
      header: 'Thao tác',
      render: (row) => {
        const isOwnVideo = row.owner.id === user.id
        const claimedByMe = row.claimed_by?.id === user.id
        const unclaimed = !row.claimed_by
        return (
          <div className="flex flex-wrap items-center gap-1.5">
            <Button
              size="sm"
              variant="ghost"
              leftIcon={<Eye className="size-3.5" />}
              onMouseEnter={() => hlsPrefetcher.boostVideo(row.id)}
              onClick={() => setPreviewTarget({ mode: 'queue', video: row })}
            >
              Xem
            </Button>
            {isOwnVideo && <Badge tone="neutral">Video của bạn</Badge>}
            {canWrite && !isOwnVideo && unclaimed && (
              <Button
                size="sm"
                variant="secondary"
                leftIcon={<Hand className="size-3.5" />}
                isLoading={claimMutation.isPending}
                onClick={() => claimMutation.mutate(row.id)}
              >
                Nhận duyệt
              </Button>
            )}
            {canWrite && claimedByMe && (
              <Button
                size="sm"
                variant="ghost"
                leftIcon={<RotateCcw className="size-3.5" />}
                onClick={() => releaseMutation.mutate(row.id)}
              >
                Nhả
              </Button>
            )}
          </div>
        )
      },
    },
  ]

  return (
    <div className="mx-auto w-full max-w-[1440px] space-y-5 px-4 py-6 lg:px-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-primary">Kiểm duyệt nội dung</h1>
        </div>
        <Tabs
          value={tab}
          onChange={(nextTab) => void navigate({ to: '/moderation', search: { tab: nextTab, page: 1 } })}
          items={[
            { id: ModTab.QUEUE, label: 'Hàng đợi video' },
            { id: ModTab.REPORTS, label: 'Báo cáo video' },
            { id: ModTab.COMMENTS, label: 'Bình luận vi phạm' },
            { id: ModTab.APPEALS, label: 'Khiếu nại' },
          ]}
        />
      </div>

      {!canWrite && (
        <ReadOnlyRoleBanner message="Bạn đang truy cập với vai trò Quản trị viên (Chỉ xem). Các thao tác duyệt, từ chối và xử phạt chỉ dành riêng cho Kiểm duyệt viên (MODERATOR)." />
      )}

      {tab === ModTab.QUEUE && (
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border-subtle px-4 py-3">
            <div className="relative flex-1 min-w-[220px] max-w-sm">
              <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
              <Input
                value={searchText}
                onChange={(event) => setSearchText(event.target.value)}
                placeholder="Tìm theo tiêu đề video…"
                className="h-9 pl-9 text-xs"
              />
            </div>
            <Select
              className="h-9 w-44 text-xs"
              value={claimFilter}
              onChange={(event) => setClaimFilter(event.target.value)}
            >
              <option value="">Tất cả trạng thái nhận</option>
              <option value="false">Chưa có người nhận</option>
              <option value="true">Đã nhận duyệt</option>
            </Select>
          </div>
          <DataTable
            columns={videoColumns}
            data={queueQuery.data?.items ?? []}
            getRowKey={(row) => row.id}
            isLoading={queueQuery.isLoading}
            emptyTitle="Hàng đợi trống"
            emptyDescription="Hiện không có video nào đang chờ hậu kiểm."
          />
          <Pagination
            page={queueQuery.data?.page ?? 1}
            totalPages={queueQuery.data?.total_pages ?? 1}
            total={queueQuery.data?.total}
            onPageChange={(nextPage) =>
              void navigate({ to: '/moderation', search: { tab: ModTab.QUEUE, page: nextPage } })
            }
          />
        </Card>
      )}

      {tab === ModTab.REPORTS && (
        <Card>
          <div className="flex flex-wrap justify-end gap-2 border-b border-border-subtle px-4 py-3">
            <Select
              className="h-9 w-56 text-xs"
              value={violationFilter}
              onChange={(event) => {
                setViolationFilter(event.target.value as VideoViolationType | '')
                void navigate({ to: '/moderation', search: { tab: ModTab.REPORTS, page: 1 } })
              }}
            >
              <option value="">Tất cả loại vi phạm</option>
              {Object.entries(VIOLATION_TYPE_LABEL).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </Select>
            <Select
              className="h-9 w-40 text-xs"
              value={reportStatus}
              onChange={(event) => {
                setReportStatus(event.target.value as ReportStatus)
                void navigate({ to: '/moderation', search: { tab: ModTab.REPORTS, page: 1 } })
              }}
            >
              <option value={ReportStatus.OPEN}>Đang mở</option>
              <option value={ReportStatus.RESOLVED}>Đã xử lý</option>
              <option value={ReportStatus.DISMISSED}>Đã bác bỏ</option>
            </Select>
          </div>
          <div className="divide-y divide-border-subtle">
            {(reportsQuery.data?.items ?? []).length === 0 && !reportsQuery.isLoading ? (
              <div className="p-8">
                <EmptyState title="Không có báo cáo video nào" className="border-0 bg-transparent" />
              </div>
            ) : (
              (reportsQuery.data?.items ?? []).map((group) => {
                const isOwnVideo = group.video.owner.id === user.id
                const isExpanded = Boolean(expandedReportVideoIds[group.video.id])
                const violationSummary = summarizeViolations(group.reports)
                const isBulkTargetPending =
                  bulkReportMutation.isPending && bulkReportMutation.variables?.videoId === group.video.id
                return (
                  <div key={group.video.id} className="p-4">
                    <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                      <div className="flex min-w-0 flex-1 gap-3.5">
                        <button
                          type="button"
                          onMouseEnter={() => hlsPrefetcher.boostVideo(group.video.id)}
                          onClick={() => setPreviewTarget({ mode: 'report', group })}
                          className="group relative aspect-video w-28 shrink-0 overflow-hidden rounded-lg border border-border-subtle bg-stage sm:w-32"
                          title="Bấm để xem video"
                        >
                          {group.video.thumbnail_url ? (
                            <img
                              src={group.video.thumbnail_url}
                              alt={group.video.caption || 'Thumbnail video'}
                              className="size-full object-cover transition-transform group-hover:scale-105"
                            />
                          ) : (
                            <div className="flex size-full items-center justify-center text-muted">
                              <Film className="size-5" />
                            </div>
                          )}
                          <span className="absolute inset-0 flex items-center justify-center bg-black/35 opacity-0 transition-opacity group-hover:opacity-100">
                            <Play className="size-5 fill-white text-white" />
                          </span>
                        </button>

                        <div className="min-w-0 flex-1 space-y-1.5">
                          <div className="flex flex-wrap items-center gap-2">
                            <Badge tone="warning" dot>
                              {group.report_count} báo cáo
                            </Badge>
                            <StatusBadge meta={VIDEO_STATUS_META[group.video.status]} dot={false} />
                            <StatusBadge meta={VISIBILITY_META[group.video.visibility]} dot={false} />
                            <span className="text-xs text-muted tabular-nums">
                              Mới nhất: {formatDateTime(group.latest_reported_at)}
                            </span>
                          </div>
                          <p className="line-clamp-1 text-sm font-medium text-primary">
                            {group.video.caption || group.video.id}
                          </p>
                          <div className="flex flex-wrap items-center gap-1.5">
                            {violationSummary.map(({ type, count }) => (
                              <Badge key={type} tone="danger">
                                {VIOLATION_TYPE_LABEL[type]} ×{count}
                              </Badge>
                            ))}
                          </div>
                          <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
                            <button
                              type="button"
                              onClick={() => setInspectUserId(group.video.owner.id)}
                              className="hover:text-primary hover:underline"
                            >
                              Tác giả: @{group.video.owner.username}
                            </button>
                            <span className="tabular-nums">{formatDurationMs(group.video.video_duration_ms)}</span>
                            <span className="tabular-nums">{formatBytes(group.video.size_bytes)}</span>
                          </div>
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-2 lg:shrink-0 lg:justify-end">
                        {isOwnVideo && <Badge tone="neutral">Video của bạn</Badge>}
                        <Button
                          size="sm"
                          variant="secondary"
                          leftIcon={<Eye className="size-3.5" />}
                          onMouseEnter={() => hlsPrefetcher.boostVideo(group.video.id)}
                          onClick={() => setPreviewTarget({ mode: 'report', group })}
                        >
                          Xem video
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          leftIcon={isExpanded ? <ChevronUp className="size-3.5" /> : <ChevronDown className="size-3.5" />}
                          onClick={() =>
                            setExpandedReportVideoIds((prev) => ({
                              ...prev,
                              [group.video.id]: !prev[group.video.id],
                            }))
                          }
                        >
                          {isExpanded ? 'Thu gọn' : `Chi tiết (${group.report_count})`}
                        </Button>
                        {canWrite && !isOwnVideo && reportStatus === ReportStatus.OPEN && (
                          <>
                            <Button
                              size="sm"
                              variant="danger"
                              isLoading={isBulkTargetPending}
                              onClick={() =>
                                bulkReportMutation.mutate({
                                  videoId: group.video.id,
                                  status: ReportResolutionStatus.RESOLVED,
                                })
                              }
                            >
                              Xác nhận xử lý tất cả
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              disabled={isBulkTargetPending}
                              onClick={() =>
                                bulkReportMutation.mutate({
                                  videoId: group.video.id,
                                  status: ReportResolutionStatus.DISMISSED,
                                })
                              }
                            >
                              Bác bỏ tất cả
                            </Button>
                          </>
                        )}
                      </div>
                    </div>

                    {isExpanded && (
                      <div className="mt-3.5 divide-y divide-border-subtle rounded-xl border border-border-subtle bg-surface-2/60">
                        {group.reports.map((report) => {
                          const isSinglePending =
                            reportMutation.isPending && reportMutation.variables?.id === report.id
                          return (
                            <div
                              key={report.id}
                              className="flex flex-col gap-2.5 p-3 sm:flex-row sm:items-center sm:justify-between"
                            >
                              <div className="space-y-1">
                                <div className="flex flex-wrap items-center gap-2">
                                  <StatusBadge meta={REPORT_STATUS_META[report.status]} dot={false} />
                                  <Badge tone="danger">{VIOLATION_TYPE_LABEL[report.violation_type]}</Badge>
                                  <span className="text-[11px] text-muted tabular-nums">
                                    {formatDateTime(report.created_at)}
                                  </span>
                                </div>
                                {report.detail && (
                                  <p className="text-xs text-secondary">“{report.detail}”</p>
                                )}
                                <p className="text-[11px] text-muted">
                                  {report.reporter
                                    ? `Người báo cáo: @${report.reporter.username}`
                                    : 'Người báo cáo: Tài khoản đã xóa'}
                                </p>
                              </div>
                              {canWrite && !isOwnVideo && report.status === ReportStatus.OPEN && (
                                <div className="flex items-center gap-2">
                                  <Button
                                    size="sm"
                                    isLoading={isSinglePending}
                                    onClick={() =>
                                      reportMutation.mutate({
                                        id: report.id,
                                        status: ReportResolutionStatus.RESOLVED,
                                      })
                                    }
                                  >
                                    Xác nhận xử lý
                                  </Button>
                                  <Button
                                    size="sm"
                                    variant="ghost"
                                    disabled={isSinglePending}
                                    onClick={() =>
                                      reportMutation.mutate({
                                        id: report.id,
                                        status: ReportResolutionStatus.DISMISSED,
                                      })
                                    }
                                  >
                                    Bác bỏ
                                  </Button>
                                </div>
                              )}
                            </div>
                          )
                        })}
                      </div>
                    )}
                  </div>
                )
              })
            )}
          </div>
          <Pagination
            page={reportsQuery.data?.page ?? 1}
            totalPages={reportsQuery.data?.total_pages ?? 1}
            total={reportsQuery.data?.total}
            onPageChange={(nextPage) =>
              void navigate({ to: '/moderation', search: { tab: ModTab.REPORTS, page: nextPage } })
            }
          />
        </Card>
      )}

      {tab === ModTab.COMMENTS && (
        <Card>
          <div className="flex flex-wrap justify-end gap-2 border-b border-border-subtle px-4 py-3">
            <Select
              className="h-9 w-56 text-xs"
              value={violationFilter}
              onChange={(event) => setViolationFilter(event.target.value as VideoViolationType | '')}
            >
              <option value="">Tất cả loại vi phạm</option>
              {Object.entries(VIOLATION_TYPE_LABEL).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </Select>
            <Select
              className="h-9 w-40 text-xs"
              value={reportStatus}
              onChange={(event) => setReportStatus(event.target.value as ReportStatus)}
            >
              <option value={ReportStatus.OPEN}>Đang mở</option>
              <option value={ReportStatus.RESOLVED}>Đã xử lý</option>
              <option value={ReportStatus.DISMISSED}>Đã bác bỏ</option>
            </Select>
          </div>
          <div className="divide-y divide-border-subtle">
            {(commentsQuery.data?.items ?? []).length === 0 && !commentsQuery.isLoading ? (
              <div className="p-8">
                <EmptyState title="Không có bình luận bị báo cáo" className="border-0 bg-transparent" />
              </div>
            ) : (
              (commentsQuery.data?.items ?? []).map((comment) => {
                const isOwnComment = comment.author.id === user.id
                return (
                <div key={comment.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-start sm:justify-between">
                  <div className="space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <button type="button" onClick={() => setInspectUserId(comment.author.id)}>
                        <UserIdentity
                          displayName={comment.author.display_name}
                          username={comment.author.username}
                          avatarUrl={comment.author.avatar_url}
                          size="sm"
                        />
                      </button>
                      {isOwnComment && <Badge tone="neutral">Bình luận của bạn</Badge>}
                    </div>
                    <p className="text-sm text-primary">{comment.content}</p>
                    <div className="flex flex-wrap gap-1.5">
                      {comment.reports.map((report) => (
                        <Badge key={report.id} tone="warning">
                          {VIOLATION_TYPE_LABEL[report.violation_type]}
                        </Badge>
                      ))}
                    </div>
                  </div>
                  {canWrite && !comment.deleted_at && (
                    isOwnComment ? (
                      <span className="text-xs text-muted">Không thể tự xử lý</span>
                    ) : (
                      <Button
                        size="sm"
                        variant="danger"
                        leftIcon={<Trash2 className="size-3.5" />}
                        onClick={() => setDeleteCommentId(comment.id)}
                      >
                        Ẩn bình luận
                      </Button>
                    )
                  )}
                </div>
                )
              })
            )}
          </div>
          <Pagination
            page={commentsQuery.data?.page ?? 1}
            totalPages={commentsQuery.data?.total_pages ?? 1}
            total={commentsQuery.data?.total}
            onPageChange={(nextPage) =>
              void navigate({ to: '/moderation', search: { tab: ModTab.COMMENTS, page: nextPage } })
            }
          />
        </Card>
      )}

      {tab === ModTab.APPEALS && (
        <Card>
          <div className="flex justify-end border-b border-border-subtle px-4 py-3">
            <Select
              className="h-9 w-44 text-xs"
              value={appealStatus}
              onChange={(event) => setAppealStatus(event.target.value as AppealStatus)}
            >
              <option value={AppealStatus.OPEN}>Đang chờ</option>
              <option value={AppealStatus.APPROVED}>Chấp thuận</option>
              <option value={AppealStatus.REJECTED}>Từ chối</option>
            </Select>
          </div>
          <div className="divide-y divide-border-subtle">
            {(appealsQuery.data?.items ?? []).length === 0 && !appealsQuery.isLoading ? (
              <div className="p-8">
                <EmptyState title="Không có đơn khiếu nại nào" className="border-0 bg-transparent" />
              </div>
            ) : (
              (appealsQuery.data?.items ?? []).map((appeal) => {
                const isOwnAppeal =
                  appeal.appellant.id === user.id || appeal.video.owner.id === user.id
                return (
                <div key={appeal.id} className="flex flex-col gap-3 p-4 lg:flex-row lg:items-center lg:justify-between">
                  <div className="flex min-w-0 flex-1 gap-3.5">
                    <button
                      type="button"
                      onMouseEnter={() => hlsPrefetcher.boostVideo(appeal.video.id)}
                      onClick={() => setPreviewTarget({ mode: 'appeal', appeal })}
                      className="group relative aspect-video w-28 shrink-0 overflow-hidden rounded-lg border border-border-subtle bg-stage sm:w-32"
                      title="Bấm để xem video"
                    >
                      {appeal.video.thumbnail_url ? (
                        <img
                          src={appeal.video.thumbnail_url}
                          alt={appeal.video.caption || 'Thumbnail video'}
                          className="size-full object-cover transition-transform group-hover:scale-105"
                        />
                      ) : (
                        <div className="flex size-full items-center justify-center text-muted">
                          <Film className="size-5" />
                        </div>
                      )}
                      <span className="absolute inset-0 flex items-center justify-center bg-black/35 opacity-0 transition-opacity group-hover:opacity-100">
                        <Play className="size-5 fill-white text-white" />
                      </span>
                    </button>

                    <div className="min-w-0 flex-1 space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge meta={APPEAL_STATUS_META[appeal.status]} />
                        {isOwnAppeal && <Badge tone="neutral">Khiếu nại của bạn</Badge>}
                        <span className="text-xs text-muted tabular-nums">{formatDateTime(appeal.created_at)}</span>
                      </div>
                      <p className="line-clamp-1 text-sm font-medium text-primary">
                        Video: {appeal.video.caption || appeal.video.id}
                      </p>
                      <p className="text-xs text-secondary">Lý do khiếu nại: “{appeal.detail}”</p>
                      <button
                        type="button"
                        onClick={() => setInspectUserId(appeal.appellant.id)}
                        className="inline-flex items-center gap-1 text-xs text-brand-hover hover:underline"
                      >
                        <UserCheck className="size-3.5" /> Người khiếu nại: @{appeal.appellant.username}
                      </button>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      size="sm"
                      variant="secondary"
                      leftIcon={<Eye className="size-3.5" />}
                      onMouseEnter={() => hlsPrefetcher.boostVideo(appeal.video.id)}
                      onClick={() => setPreviewTarget({ mode: 'appeal', appeal })}
                    >
                      Xem video
                    </Button>
                    {canWrite && !isOwnAppeal && appeal.status === AppealStatus.OPEN && (
                      <>
                        <Button
                          size="sm"
                          onClick={() => {
                            appealForm.reset()
                            setAppealTarget({ appeal, decision: AppealDecisionStatus.APPROVED })
                          }}
                        >
                          Chấp thuận
                        </Button>
                        <Button
                          size="sm"
                          variant="danger"
                          onClick={() => {
                            appealForm.reset()
                            setAppealTarget({ appeal, decision: AppealDecisionStatus.REJECTED })
                          }}
                        >
                          Từ chối
                        </Button>
                      </>
                    )}
                  </div>
                </div>
                )
              })
            )}
          </div>
          <Pagination
            page={appealsQuery.data?.page ?? 1}
            totalPages={appealsQuery.data?.total_pages ?? 1}
            total={appealsQuery.data?.total}
            onPageChange={(nextPage) =>
              void navigate({ to: '/moderation', search: { tab: ModTab.APPEALS, page: nextPage } })
            }
          />
        </Card>
      )}

      <ModVideoPreviewModal
        target={previewTarget}
        canWrite={canWrite}
        currentUserId={user.id}
        isReviewPending={reviewMutation.isPending}
        isBulkReportPending={bulkReportMutation.isPending}
        isAppealPending={appealMutation.isPending}
        onApprove={(video) =>
          reviewMutation.mutate({ videoId: video.id, status: ModerationStatus.APPROVE })
        }
        onReject={(video) => {
          setPreviewTarget(null)
          rejectForm.reset()
          setRejectTarget(video)
        }}
        onResolveAllReports={(videoId) =>
          bulkReportMutation.mutate({ videoId, status: ReportResolutionStatus.RESOLVED })
        }
        onDismissAllReports={(videoId) =>
          bulkReportMutation.mutate({ videoId, status: ReportResolutionStatus.DISMISSED })
        }
        onDecideAppeal={(appeal, decision) => {
          appealForm.reset()
          setAppealTarget({ appeal, decision })
        }}
        onClose={() => setPreviewTarget(null)}
      />

      <Modal open={Boolean(rejectTarget)} title="Từ chối video" onClose={() => setRejectTarget(null)}>
        <form onSubmit={handleRejectSubmit} className="space-y-4">
          <FormField label="Lý do từ chối" error={rejectForm.errors.reason}>
            <Textarea
              rows={3}
              placeholder="Ghi rõ lý do để tác giả biết và có thể khiếu nại nếu cần..."
              value={rejectForm.values.reason}
              onChange={(event) => rejectForm.setField('reason', event.target.value)}
            />
          </FormField>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setRejectTarget(null)}>
              Hủy
            </Button>
            <Button type="submit" variant="danger" isLoading={reviewMutation.isPending}>
              Xác nhận từ chối
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={Boolean(appealTarget)}
        title={
          appealTarget?.decision === AppealDecisionStatus.APPROVED
            ? 'Chấp thuận khiếu nại'
            : 'Từ chối khiếu nại'
        }
        onClose={() => setAppealTarget(null)}
      >
        <form onSubmit={handleAppealSubmit} className="space-y-4">
          <FormField label="Lý do quyết định" optional error={appealForm.errors.decision_reason}>
            <Textarea
              rows={3}
              placeholder="Ghi chú quyết định xử lý khiếu nại..."
              value={appealForm.values.decision_reason}
              onChange={(event) => appealForm.setField('decision_reason', event.target.value)}
            />
          </FormField>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setAppealTarget(null)}>
              Hủy
            </Button>
            <Button
              type="submit"
              variant={appealTarget?.decision === AppealDecisionStatus.APPROVED ? 'primary' : 'danger'}
              isLoading={appealMutation.isPending}
            >
              Xác nhận
            </Button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={Boolean(deleteCommentId)}
        title="Ẩn bình luận vi phạm"
        description="Bình luận sẽ bị ẩn khỏi video và các báo cáo mở liên quan sẽ tự động chuyển sang Đã xử lý."
        confirmLabel="Ẩn bình luận"
        isLoading={deleteCommentMutation.isPending}
        onConfirm={() => deleteCommentId && deleteCommentMutation.mutate(deleteCommentId)}
        onClose={() => setDeleteCommentId(null)}
      />

      <ModUserDrawer
        userId={inspectUserId}
        canWrite={canWrite}
        onClose={() => setInspectUserId(null)}
      />
    </div>
  )
}
