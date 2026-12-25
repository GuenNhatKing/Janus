import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { createFileRoute, Navigate, useNavigate } from '@tanstack/react-router'
import { Check, Eye, Hand, Play, RotateCcw, Search, ShieldAlert, Trash2, UserCheck, X } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { z } from 'zod'
import { getErrorMessage } from '@/lib/api-error'
import {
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
  VideoViolationType,
  VIOLATION_TYPE_LABEL,
  VISIBILITY_META,
} from '@/lib/enum-labels'
import { formatBytes, formatDateTime, formatDurationMs } from '@/lib/format'
import { pageParamSchema } from '@/lib/schemas'
import { useZodForm } from '@/lib/use-zod-form'
import { useAuth } from '@/features/auth/AuthContext'
import { useVideoPlayback } from '@/features/videos/hooks'
import { moderationApi, modKeys } from '@/features/moderation/api'
import { appealDecisionSchema, rejectReasonSchema } from '@/features/moderation/schemas'
import { ModUserDrawer } from '@/features/moderation/components/ModUserDrawer'
import type { ModerationAppealResponse, ModerationVideoResponse } from '@/features/moderation/types'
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

function ModVideoPreviewModal({
  video,
  canWrite,
  claimedByMe,
  isReviewPending,
  onApprove,
  onReject,
  onClose,
}: {
  video: ModerationVideoResponse | null
  canWrite: boolean
  claimedByMe: boolean
  isReviewPending: boolean
  onApprove: (video: ModerationVideoResponse) => void
  onReject: (video: ModerationVideoResponse) => void
  onClose: () => void
}) {
  const [seekRequest, setSeekRequest] = useState<{
    time: number
    endTime?: number | null
    autoPlay?: boolean
    seq: number
  } | null>(null)
  // Backend allows MODERATOR/ADMIN/SUPER_ADMIN to request playback URL for PENDING_REVIEW videos (including PRIVATE).
  const playbackQuery = useVideoPlayback(video?.id, Boolean(video))
  const reviewsQuery = useQuery({
    queryKey: modKeys.reviews(video?.id ?? ''),
    queryFn: () => moderationApi.getReviews(video!.id, { page: 1, page_size: 20 }),
    enabled: Boolean(video),
  })
  const aiModerationsQuery = useQuery({
    queryKey: modKeys.aiModerations(video?.id ?? ''),
    queryFn: () => moderationApi.getAIModerations(video!.id),
    enabled: Boolean(video),
  })

  const aiResults = aiModerationsQuery.data ?? []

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
      open={Boolean(video)}
      title={video?.caption || 'Xem trước video chờ duyệt'}
      description={video ? `Đăng bởi @${video.owner.username} · ${VISIBILITY_META[video.visibility].label}` : undefined}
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
              thumbnailUrl={video?.thumbnail_url}
              seekRequest={seekRequest}
              onNeedRefreshUrl={() => void playbackQuery.refetch()}
            />
          )}
        </div>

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
                        <Badge tone="neutral">{result.category}</Badge>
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

        {video && canWrite && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border-subtle pt-4">
            {claimedByMe ? (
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
                    onClick={() => onReject(video)}
                  >
                    Từ chối
                  </Button>
                  <Button
                    size="sm"
                    leftIcon={<Check className="size-3.5" />}
                    isLoading={isReviewPending}
                    onClick={() => onApprove(video)}
                  >
                    Duyệt
                  </Button>
                </div>
              </>
            ) : (
              <span className="text-xs text-muted">
                {video.claimed_by
                  ? `Video đang được @${video.claimed_by.username} nhận duyệt.`
                  : 'Nhận duyệt video trong hàng đợi để mở thao tác Duyệt / Từ chối.'}
              </span>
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

  const [previewVideo, setPreviewVideo] = useState<ModerationVideoResponse | null>(null)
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
    queryKey: modKeys.reports({ page, status: reportStatus, violation_type: violationFilter || undefined }),
    queryFn: () =>
      moderationApi.listReports({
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
      setPreviewVideo(null)
      setRejectTarget(null)
      rejectForm.reset()
      void queryClient.invalidateQueries({ queryKey: ['moderation', 'videos'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const reportMutation = useMutation({
    mutationFn: ({ id, status }: { id: string; status: ReportResolutionStatus }) =>
      moderationApi.updateReport(id, status),
    onSuccess: () => {
      toast.success('Đã cập nhật trạng thái báo cáo.')
      void queryClient.invalidateQueries({ queryKey: ['moderation', 'reports'] })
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
      appealForm.reset()
      void queryClient.invalidateQueries({ queryKey: ['moderation', 'appeals'] })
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
        const claimedByMe = row.claimed_by?.id === user.id
        const unclaimed = !row.claimed_by
        return (
          <div className="flex flex-wrap items-center gap-1.5">
            <Button size="sm" variant="ghost" leftIcon={<Eye className="size-3.5" />} onClick={() => setPreviewVideo(row)}>
              Xem
            </Button>
            {canWrite && unclaimed && (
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
            {(reportsQuery.data?.items ?? []).length === 0 && !reportsQuery.isLoading ? (
              <div className="p-8">
                <EmptyState title="Không có báo cáo video nào" className="border-0 bg-transparent" />
              </div>
            ) : (
              (reportsQuery.data?.items ?? []).map((report) => (
                <div key={report.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusBadge meta={REPORT_STATUS_META[report.status]} />
                      <Badge tone="danger">{VIOLATION_TYPE_LABEL[report.violation_type]}</Badge>
                      <span className="text-xs text-muted tabular-nums">{formatDateTime(report.created_at)}</span>
                    </div>
                    <p className="text-sm font-medium text-primary">
                      Video: {report.video.caption || report.video.id}
                    </p>
                    {report.detail && <p className="text-xs text-secondary">“{report.detail}”</p>}
                    <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
                      <button
                        type="button"
                        onClick={() => setInspectUserId(report.video.owner.id)}
                        className="hover:text-primary hover:underline"
                      >
                        Tác giả: @{report.video.owner.username}
                      </button>
                      {report.reporter && <span>Người báo cáo: @{report.reporter.username}</span>}
                    </div>
                  </div>
                  {canWrite && report.status === ReportStatus.OPEN && (
                    <div className="flex items-center gap-2">
                      <Button
                        size="sm"
                        onClick={() =>
                          reportMutation.mutate({ id: report.id, status: ReportResolutionStatus.RESOLVED })
                        }
                      >
                        Xác nhận xử lý
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() =>
                          reportMutation.mutate({ id: report.id, status: ReportResolutionStatus.DISMISSED })
                        }
                      >
                        Bác bỏ
                      </Button>
                    </div>
                  )}
                </div>
              ))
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
              (commentsQuery.data?.items ?? []).map((comment) => (
                <div key={comment.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-start sm:justify-between">
                  <div className="space-y-1.5">
                    <button type="button" onClick={() => setInspectUserId(comment.author.id)}>
                      <UserIdentity
                        displayName={comment.author.display_name}
                        username={comment.author.username}
                        avatarUrl={comment.author.avatar_url}
                        size="sm"
                      />
                    </button>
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
                    <Button
                      size="sm"
                      variant="danger"
                      leftIcon={<Trash2 className="size-3.5" />}
                      onClick={() => setDeleteCommentId(comment.id)}
                    >
                      Ẩn bình luận
                    </Button>
                  )}
                </div>
              ))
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
              (appealsQuery.data?.items ?? []).map((appeal) => (
                <div key={appeal.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
                  <div className="space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusBadge meta={APPEAL_STATUS_META[appeal.status]} />
                      <span className="text-xs text-muted tabular-nums">{formatDateTime(appeal.created_at)}</span>
                    </div>
                    <p className="text-sm font-medium text-primary">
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
                  {canWrite && appeal.status === AppealStatus.OPEN && (
                    <div className="flex items-center gap-2">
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
                    </div>
                  )}
                </div>
              ))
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
        video={previewVideo}
        canWrite={canWrite}
        claimedByMe={Boolean(previewVideo && previewVideo.claimed_by?.id === user.id)}
        isReviewPending={reviewMutation.isPending}
        onApprove={(video) =>
          reviewMutation.mutate({ videoId: video.id, status: ModerationStatus.APPROVE })
        }
        onReject={(video) => {
          setPreviewVideo(null)
          rejectForm.reset()
          setRejectTarget(video)
        }}
        onClose={() => setPreviewVideo(null)}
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
