import { Play, ShieldAlert } from 'lucide-react'
import { getErrorMessage } from '@/lib/api-error'
import {
  AI_CATEGORY_LABEL,
  AI_STATUS_META,
  AIModerationStatus,
  isPendingVideoStatus,
  VideoStatus,
} from '@/lib/enum-labels'
import { formatDateTime, formatDurationMs } from '@/lib/format'
import { useVideoAIModerations } from '@/features/videos/hooks'
import { AlertBanner, Badge, Card, CardBody, CardHeader, StatusBadge } from '@/components/ui'

function formatScore(value: number | string | null | undefined): string {
  if (value === null || value === undefined) return '—'
  const num = Number(value)
  if (!Number.isFinite(num)) return String(value)
  return `${(num * 100).toFixed(1)}%`
}

function getScoreBarTone(status: AIModerationStatus): string {
  switch (status) {
    case AIModerationStatus.BLOCK:
      return 'bg-danger'
    case AIModerationStatus.REVIEW:
      return 'bg-warning'
    case AIModerationStatus.ALLOW:
      return 'bg-success'
    default:
      return 'bg-brand'
  }
}

function getEmptyStateMessage(videoStatus: VideoStatus): string {
  switch (videoStatus) {
    case VideoStatus.UPLOADING:
      return 'Vui lòng hoàn tất tải video lên để hệ thống bắt đầu kiểm duyệt AI.'
    case VideoStatus.TRANSCODING:
      return 'Video đang được chuyển mã HLS. Kết quả kiểm duyệt AI sẽ xuất hiện sau khi hoàn tất.'
    case VideoStatus.AI_MODERATING:
    case VideoStatus.PROCESSING:
      return 'Hệ thống đang khởi tạo mô hình kiểm duyệt AI cho video này…'
    default:
      return 'Chưa có kết quả từ mô hình AI cho video này.'
  }
}

export interface VideoAIModerationCardProps {
  videoId: string
  videoStatus: VideoStatus
  canSeekPlayback: boolean
  onSeekToRange?: (startMs: number, endMs: number) => void
}

export function VideoAIModerationCard({
  videoId,
  videoStatus,
  canSeekPlayback,
  onSeekToRange,
}: VideoAIModerationCardProps) {
  const aiQuery = useVideoAIModerations(videoId, {
    refetchInterval: (query) => {
      if (videoStatus === VideoStatus.UPLOADING) return false
      if (isPendingVideoStatus(videoStatus)) return 3000
      const items = query.state.data ?? []
      const hasPendingBranch = items.some(
        (item) =>
          item.status === AIModerationStatus.PENDING ||
          item.status === AIModerationStatus.RUNNING,
      )
      return hasPendingBranch ? 3000 : false
    },
  })

  const results = aiQuery.data ?? []

  return (
    <Card className="h-fit">
      <CardHeader
        title="Kết quả kiểm duyệt AI"
        description="Chỉ hiển thị cho bạn (chủ sở hữu video)."
        actions={
          results.length > 0 ? (
            <span className="text-[11px] text-muted">{results.length} danh mục</span>
          ) : undefined
        }
      />
      <CardBody className="space-y-3">
        {aiQuery.isLoading ? (
          <p className="text-xs text-muted">Đang tải kết quả kiểm duyệt AI…</p>
        ) : aiQuery.isError ? (
          <AlertBanner>
            {getErrorMessage(aiQuery.error, 'Không thể tải kết quả kiểm duyệt AI.')}
          </AlertBanner>
        ) : results.length === 0 ? (
          <div className="flex items-start gap-2.5 rounded-xl border border-border-subtle bg-surface-2 p-3 text-xs text-secondary">
            <ShieldAlert className="mt-0.5 size-4 shrink-0 text-accent" />
            <p>{getEmptyStateMessage(videoStatus)}</p>
          </div>
        ) : (
          <div className="space-y-3">
            {results.map((result) => {
              const scoreNum = result.max_score !== null ? Number(result.max_score) : null
              const scorePct =
                scoreNum !== null && Number.isFinite(scoreNum)
                  ? Math.max(0, Math.min(100, scoreNum * 100))
                  : 0
              const barTone = getScoreBarTone(result.status)

              return (
                <div
                  key={result.id}
                  className="space-y-2.5 rounded-xl border border-border-subtle bg-surface-2 p-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone="neutral">{AI_CATEGORY_LABEL[result.category]}</Badge>
                      <StatusBadge meta={AI_STATUS_META[result.status]} dot={false} />
                    </div>
                    <span className="text-[11px] text-muted tabular-nums">
                      {formatDateTime(result.created_at)}
                    </span>
                  </div>

                  <div className="space-y-1">
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <span className="text-secondary">Điểm cao nhất</span>
                      <span className="font-semibold text-primary tabular-nums">
                        {formatScore(result.max_score)}
                      </span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-surface-3">
                      {scoreNum !== null && (
                        <div
                          className={`h-full rounded-full transition-all ${barTone}`}
                          style={{ width: `${scorePct}%` }}
                        />
                      )}
                    </div>
                  </div>

                  {result.evidences.length > 0 ? (
                    <div className="space-y-1.5 pt-0.5">
                      <p className="text-[11px] font-medium text-secondary">
                        Các mốc thời gian ghi nhận ({result.evidences.length})
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        {result.evidences.map((evidence) =>
                          canSeekPlayback && onSeekToRange ? (
                            <button
                              key={evidence.id}
                              type="button"
                              onClick={() =>
                                onSeekToRange(evidence.start_time_ms, evidence.end_time_ms)
                              }
                              className="inline-flex items-center gap-1.5 rounded-md border border-border-subtle bg-surface-1 px-2 py-1 text-[11px] text-primary transition-colors hover:border-brand hover:bg-surface-3"
                              title="Bấm để phát đoạn này và tự dừng khi kết thúc"
                            >
                              <Play className="size-3 text-brand" />
                              <span className="font-medium tabular-nums">
                                {formatDurationMs(evidence.start_time_ms)} –{' '}
                                {formatDurationMs(evidence.end_time_ms)}
                              </span>
                              <span className="text-muted tabular-nums">
                                ({formatScore(evidence.max_score)})
                              </span>
                            </button>
                          ) : (
                            <span
                              key={evidence.id}
                              className="inline-flex items-center gap-1.5 rounded-md border border-border-subtle bg-surface-1 px-2 py-1 text-[11px] text-secondary"
                            >
                              <span className="font-medium tabular-nums">
                                {formatDurationMs(evidence.start_time_ms)} –{' '}
                                {formatDurationMs(evidence.end_time_ms)}
                              </span>
                              <span className="text-muted tabular-nums">
                                ({formatScore(evidence.max_score)})
                              </span>
                            </span>
                          ),
                        )}
                      </div>
                    </div>
                  ) : (
                    <p className="text-[11px] text-muted">
                      Không ghi nhận mốc thời gian cảnh báo nào.
                    </p>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </CardBody>
    </Card>
  )
}
