import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { getErrorMessage } from '@/lib/api-error'
import { adminApi, adminKeys } from '@/features/admin/api'
import type {
  AdminAnalyticsPeriod,
  AdminAnalyticsResponse,
  AdminAnalyticsSeriesPoint,
} from '@/features/admin/types'
import {
  AlertBanner,
  Card,
  CardBody,
  CardHeader,
  Select,
  Spinner,
  StatCard,
} from '@/components/ui'

const PERIOD_OPTIONS: { value: AdminAnalyticsPeriod; label: string }[] = [
  { value: 'day', label: 'Theo ngày · 30 ngày gần nhất' },
  { value: 'week', label: 'Theo tuần · 12 tuần gần nhất' },
  { value: 'month', label: 'Theo tháng · 12 tháng gần nhất' },
  { value: 'year', label: 'Theo năm · 5 năm gần nhất' },
]

type ChartMetric = {
  key: keyof AdminAnalyticsSeriesPoint
  label: string
  color: string
}

function formatBucketLabel(value: string, period: AdminAnalyticsPeriod): string {
  const date = new Date(value)
  if (period === 'year') return String(date.getFullYear())
  if (period === 'month') {
    return new Intl.DateTimeFormat('vi-VN', { month: '2-digit', year: '2-digit' }).format(date)
  }
  return new Intl.DateTimeFormat('vi-VN', { day: '2-digit', month: '2-digit' }).format(date)
}

function AnalyticsChart({
  title,
  description,
  points,
  period,
  metrics,
}: {
  title: string
  description: string
  points: AdminAnalyticsSeriesPoint[]
  period: AdminAnalyticsPeriod
  metrics: ChartMetric[]
}) {
  const maximum = Math.max(
    1,
    ...points.flatMap((point) => metrics.map((metric) => Number(point[metric.key]))),
  )

  return (
    <Card>
      <CardHeader title={title} description={description} />
      <CardBody>
        <div className="mb-3 flex flex-wrap gap-x-4 gap-y-2">
          {metrics.map((metric) => (
            <span key={metric.key} className="inline-flex items-center gap-1.5 text-[11px] text-secondary">
              <span className={`size-2 rounded-full ${metric.color}`} />
              {metric.label}
            </span>
          ))}
        </div>
        <div
          className="flex min-h-48 items-end gap-1 overflow-x-auto pb-2"
          role="img"
          aria-label={title}
        >
          {points.map((point) => (
            <div
              key={point.period_start}
              className="flex min-w-7 flex-1 flex-col items-center gap-2"
              title={metrics
                .map((metric) => `${metric.label}: ${point[metric.key]}`)
                .join(' · ')}
            >
              <div className="flex h-40 w-full items-end justify-center gap-0.5">
                {metrics.map((metric) => {
                  const value = Number(point[metric.key])
                  return (
                    <span
                      key={metric.key}
                      className={`w-2 min-w-1.5 rounded-t-sm ${metric.color}`}
                      style={{ height: `${value ? Math.max((value / maximum) * 100, 2) : 0}%` }}
                    />
                  )
                })}
              </div>
              <span className="whitespace-nowrap text-[10px] text-muted">
                {formatBucketLabel(point.period_start, period)}
              </span>
            </div>
          ))}
        </div>
      </CardBody>
    </Card>
  )
}

function RankingList({
  title,
  items,
  emptyText,
}: {
  title: string
  items: { id: string; name: string; value: number }[]
  emptyText: string
}) {
  return (
    <Card>
      <CardHeader title={title} />
      <CardBody>
        {items.length === 0 ? (
          <p className="py-3 text-center text-xs text-muted">{emptyText}</p>
        ) : (
          <ol className="space-y-3">
            {items.map((item, index) => (
              <li key={item.id} className="flex items-center justify-between gap-3 text-xs">
                <span className="min-w-0 truncate text-secondary">
                  <span className="mr-2 text-muted">{index + 1}.</span>
                  {item.name}
                </span>
                <strong className="shrink-0 tabular-nums text-primary">
                  {item.value.toLocaleString('vi-VN')}
                </strong>
              </li>
            ))}
          </ol>
        )}
      </CardBody>
    </Card>
  )
}

export function AdminAnalyticsPanel() {
  const [period, setPeriod] = useState<AdminAnalyticsPeriod>('day')
  const analyticsQuery = useQuery({
    queryKey: adminKeys.analytics(period),
    queryFn: () => adminApi.getAnalytics(period),
  })

  const analytics: AdminAnalyticsResponse | undefined = analyticsQuery.data

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-primary">Thống kê & phân tích</h2>
          <p className="mt-1 text-xs text-secondary">
            Tăng trưởng nội dung, kiểm duyệt, hành vi xem và sức khỏe hệ thống.
          </p>
        </div>
        <Select
          className="h-9 min-w-56 text-xs"
          value={period}
          onChange={(event) => setPeriod(event.target.value as AdminAnalyticsPeriod)}
          aria-label="Khoảng thời gian thống kê"
        >
          {PERIOD_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </Select>
      </div>

      {analyticsQuery.isLoading ? (
        <div className="flex justify-center py-12">
          <Spinner label="Đang tải dữ liệu phân tích…" />
        </div>
      ) : analyticsQuery.isError ? (
        <AlertBanner>{getErrorMessage(analyticsQuery.error)}</AlertBanner>
      ) : analytics ? (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatCard
              label="Video được tạo"
              value={analytics.totals.videos_created}
              hint={`${analytics.totals.videos_published.toLocaleString('vi-VN')} đã xuất bản trong kỳ`}
              tone="brand"
            />
            <StatCard
              label="Người xem duy nhất"
              value={analytics.totals.active_viewers}
              hint={`Trung bình ${analytics.average_videos_per_active_user} video / người xem`}
              tone="info"
            />
            <StatCard
              label="Lượt xem"
              value={analytics.totals.views}
              hint={`${analytics.totals.qualified_views.toLocaleString('vi-VN')} lượt xem đủ chuẩn`}
              tone="success"
            />
            <StatCard
              label="Tài khoản mới"
              value={analytics.totals.users_registered}
              hint="Trong kỳ đang chọn"
              tone="accent"
            />
          </div>

          <div className="grid gap-4 xl:grid-cols-2">
            <AnalyticsChart
              title="Tăng trưởng nội dung"
              description="Video mới, video xuất bản và người dùng đăng ký."
              points={analytics.series}
              period={period}
              metrics={[
                { key: 'videos_created', label: 'Video tạo', color: 'bg-brand' },
                { key: 'videos_published', label: 'Xuất bản', color: 'bg-success' },
                { key: 'users_registered', label: 'Tài khoản mới', color: 'bg-info' },
              ]}
            />
            <AnalyticsChart
              title="Tương tác và lượt xem"
              description="Lượt xem đủ chuẩn khi xem ít nhất 30% thời lượng video."
              points={analytics.series}
              period={period}
              metrics={[
                { key: 'views', label: 'Lượt xem', color: 'bg-brand' },
                { key: 'qualified_views', label: 'Đủ chuẩn', color: 'bg-success' },
                { key: 'likes', label: 'Thích', color: 'bg-danger' },
                { key: 'comments', label: 'Bình luận', color: 'bg-warning' },
                { key: 'follows', label: 'Theo dõi', color: 'bg-accent' },
              ]}
            />
            <AnalyticsChart
              title="Kết quả kiểm duyệt"
              description="Trạng thái AI và quyết định moderator theo thời gian."
              points={analytics.series}
              period={period}
              metrics={[
                { key: 'ai_allow', label: 'AI đạt', color: 'bg-success' },
                { key: 'ai_review', label: 'AI cần xem', color: 'bg-warning' },
                { key: 'ai_block', label: 'AI chặn', color: 'bg-danger' },
                { key: 'ai_failed', label: 'AI lỗi', color: 'bg-border-strong' },
                { key: 'moderator_approved', label: 'Mod duyệt', color: 'bg-info' },
                { key: 'moderator_rejected', label: 'Mod từ chối', color: 'bg-accent' },
              ]}
            />
          </div>

          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            <RankingList
              title="Nhãn nổi bật trong kỳ"
              items={analytics.top_labels.map((item) => ({
                id: item.id,
                name: item.name,
                value: item.score,
              }))}
              emptyText="Chưa có tương tác theo nhãn."
            />
            <RankingList
              title="Video tương tác cao"
              items={analytics.top_videos.map((item) => ({
                id: item.id,
                name: item.caption || `Video ${item.id.slice(0, 8)}`,
                value: item.score,
              }))}
              emptyText="Chưa có tương tác video trong kỳ."
            />
            <RankingList
              title="Top follower (toàn thời gian)"
              items={analytics.top_users_by_followers.map((item) => ({
                id: item.id,
                name: `@${item.username}`,
                value: item.value,
              }))}
              emptyText="Chưa có người theo dõi."
            />
            <RankingList
              title="Người tương tác nhiều"
              items={analytics.top_users_by_interactions.map((item) => ({
                id: item.id,
                name: `@${item.username}`,
                value: item.value,
              }))}
              emptyText="Chưa có tương tác trong kỳ."
            />
          </div>
          <p className="text-[11px] text-muted">
            Điểm tương tác: lượt xem = 1, thích = 3, bình luận = 5, theo dõi = 8. Xu hướng nhãn
            được tính theo nhãn hiện gắn với video; thay đổi nhãn không lưu lại lịch sử nhãn tại
            thời điểm phát sinh tương tác. Trạng thái AI được nhóm theo lúc tạo bản ghi vì hệ thống
            chưa lưu mốc hoàn tất riêng. Tracking được đồng bộ từ hàng đợi nền nên có thể trễ nếu
            web worker chưa xử lý.
          </p>

          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatCard
              label="Workers trực tuyến"
              value={`${analytics.system_health.online_workers}/${analytics.system_health.total_workers}`}
              tone={analytics.system_health.online_workers ? 'success' : 'danger'}
            />
            <StatCard label="Job đang chờ" value={analytics.system_health.pending_jobs} tone="warning" />
            <StatCard label="Job đang chạy" value={analytics.system_health.running_jobs} tone="info" />
            <StatCard label="Job thất bại" value={analytics.system_health.failed_jobs} tone="danger" />
            <StatCard
              label="Độ phủ embedding"
              value={`${analytics.system_health.embedding_coverage_percent}%`}
              hint={`${analytics.system_health.published_videos_without_embeddings} video xuất bản chưa có vector`}
              tone={analytics.system_health.published_videos_without_embeddings ? 'warning' : 'success'}
            />
          </div>
        </>
      ) : null}
    </div>
  )
}
