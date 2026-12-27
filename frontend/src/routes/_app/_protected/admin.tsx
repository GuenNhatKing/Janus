import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { createFileRoute, Navigate, useNavigate } from '@tanstack/react-router'
import {
  Activity,
  Cpu,
  Film,
  Flag,
  MessageSquareWarning,
  Pencil,
  Plus,
  RefreshCw,
  RotateCcw,
  Server,
  ShieldAlert,
  Trash2,
  Users,
  WifiOff,
  Zap,
} from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { z } from 'zod'
import { getErrorMessage } from '@/lib/api-error'
import {
  AdminAssignableRole,
  AI_STATUS_META,
  AUDIT_ACTION_LABEL,
  AUDIT_TARGET_LABEL,
  type AuditAction,
  type AuditTargetType,
  isAdminRole,
  JOB_NAME_LABEL,
  JOB_STATUS_META,
  JobName,
  JobStatus,
  ROLE_META,
  UserRole,
  VIDEO_STATUS_META,
  USER_ACTION_META,
  WORKER_STATUS_META,
  WORKER_TYPE_LABEL,
  WorkerStatus,
  WorkerType,
} from '@/lib/enum-labels'
import { formatDateTime, formatRelativeTime } from '@/lib/format'
import { pageParamSchema, toSlug } from '@/lib/schemas'
import { useZodForm } from '@/lib/use-zod-form'
import { useAuth } from '@/features/auth/AuthContext'
import { labelsApi } from '@/features/labels/api'
import { labelKeys } from '@/features/labels/hooks'
import type { LabelResponse } from '@/features/labels/types'
import { adminApi, adminKeys } from '@/features/admin/api'
import { AdminAnalyticsPanel } from '@/features/admin/components/AdminAnalyticsPanel'
import { labelFormSchema } from '@/features/admin/schemas'
import type {
  AdminJobBulkRetryPayload,
  AdminJobResponse,
  AdminUserResponse,
  AdminWorkerNodeResponse,
  AuditLogResponse,
  ModeratorActivityStats,
} from '@/features/admin/types'
import { UserIdentity } from '@/components/shared'
import {
  AlertBanner,
  Badge,
  Button,
  Card,
  CardHeader,
  ConfirmDialog,
  DataTable,
  FormField,
  Input,
  Modal,
  Pagination,
  Select,
  Spinner,
  StatCard,
  StatusBadge,
  Tabs,
  Textarea,
  useToast,
  type ColumnDef,
} from '@/components/ui'

const AdminTab = {
  OVERVIEW: 'overview',
  USERS: 'users',
  LABELS: 'labels',
  JOBS: 'jobs',
  WORKERS: 'workers',
  AUDIT: 'audit',
  ANALYTICS: 'analytics',
} as const
type AdminTab = (typeof AdminTab)[keyof typeof AdminTab]

const searchSchema = z.object({
  tab: z.enum(['overview', 'users', 'labels', 'jobs', 'workers', 'audit', 'analytics']).optional(),
  page: pageParamSchema.optional(),
})

export const Route = createFileRoute('/_app/_protected/admin')({
  validateSearch: (search) => searchSchema.parse(search),
  component: AdminPage,
})

function AdminPage() {
  const { user: currentAdmin } = useAuth()
  const { tab = AdminTab.OVERVIEW, page = 1 } = Route.useSearch()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const toast = useToast()

  const [userSearch, setUserSearch] = useState('')
  const [roleFilter, setRoleFilter] = useState<UserRole | ''>('')
  const [activeFilter, setActiveFilter] = useState<string>('')
  const [jobNameFilter, setJobNameFilter] = useState<JobName | ''>('')
  const [jobStatusFilter, setJobStatusFilter] = useState<JobStatus | ''>('')
  const [workerTypeFilter, setWorkerTypeFilter] = useState<WorkerType | ''>('')
  const [workerStatusFilter, setWorkerStatusFilter] = useState<WorkerStatus | ''>('')
  const [auditRoleFilter, setAuditRoleFilter] = useState<UserRole | ''>('')
  const [auditActionFilter, setAuditActionFilter] = useState<AuditAction | ''>('')
  const [auditTargetFilter, setAuditTargetFilter] = useState<AuditTargetType | ''>('')
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null)
  const [selectedUserId, setSelectedUserId] = useState<string | null>(null)
  const [selectedUserHistoryPage, setSelectedUserHistoryPage] = useState(1)
  const [selectedAuditLog, setSelectedAuditLog] = useState<AuditLogResponse | null>(null)
  const [deleteUserTarget, setDeleteUserTarget] = useState<AdminUserResponse | null>(null)
  const [deleteVideoId, setDeleteVideoId] = useState<string | null>(null)
  const [labelModalOpen, setLabelModalOpen] = useState(false)
  const [editingLabel, setEditingLabel] = useState<LabelResponse | null>(null)
  const [deleteLabelTarget, setDeleteLabelTarget] = useState<LabelResponse | null>(null)
  const [confirmRetryAllOpen, setConfirmRetryAllOpen] = useState(false)
  const [savingLabel, setSavingLabel] = useState(false)

  const labelForm = useZodForm(labelFormSchema, { name: '', slug: '', description: '' })

  const isAuthorized = Boolean(currentAdmin && isAdminRole(currentAdmin.role))

  const statsQuery = useQuery({
    queryKey: adminKeys.stats,
    queryFn: () => adminApi.getStats(),
    enabled: isAuthorized && tab === AdminTab.OVERVIEW,
  })

  const workersOverviewQuery = useQuery({
    queryKey: adminKeys.workers({}),
    queryFn: () => adminApi.listWorkers(),
    enabled: isAuthorized && tab === AdminTab.OVERVIEW,
    refetchInterval: 30_000,
  })

  const workersQuery = useQuery({
    queryKey: adminKeys.workers({ worker_type: workerTypeFilter, status: workerStatusFilter }),
    queryFn: () =>
      adminApi.listWorkers({
        worker_type: workerTypeFilter || undefined,
        status: workerStatusFilter || undefined,
      }),
    enabled: isAuthorized && tab === AdminTab.WORKERS,
    refetchInterval: 30_000,
  })

  const usersQuery = useQuery({
    queryKey: adminKeys.users({ page, search: userSearch, role: roleFilter, is_active: activeFilter }),
    queryFn: () =>
      adminApi.listUsers({
        page,
        page_size: 20,
        search: userSearch.trim() || undefined,
        role: roleFilter || undefined,
        is_active: activeFilter === '' ? undefined : activeFilter === 'true',
      }),
    enabled: isAuthorized && tab === AdminTab.USERS,
  })

  const labelsQuery = useQuery({
    queryKey: labelKeys.list({ page, page_size: 20 }),
    queryFn: () => labelsApi.list({ page, page_size: 20 }),
    enabled: isAuthorized && tab === AdminTab.LABELS,
  })

  const jobsQuery = useQuery({
    queryKey: adminKeys.jobs({ page, job_name: jobNameFilter, status: jobStatusFilter }),
    queryFn: () =>
      adminApi.listJobs({
        page,
        page_size: 20,
        job_name: jobNameFilter || undefined,
        status: jobStatusFilter || undefined,
      }),
    enabled: isAuthorized && tab === AdminTab.JOBS,
  })

  const jobDetailQuery = useQuery({
    queryKey: adminKeys.jobDetail(selectedJobId ?? ''),
    queryFn: () => adminApi.getJob(selectedJobId!),
    enabled: isAuthorized && Boolean(selectedJobId),
  })

  const userDetailsQuery = useQuery({
    queryKey: adminKeys.userDetails(selectedUserId ?? '', selectedUserHistoryPage),
    queryFn: () =>
      adminApi.getUserDetails(selectedUserId!, {
        page: selectedUserHistoryPage,
        page_size: 5,
      }),
    enabled: isAuthorized && Boolean(selectedUserId),
  })

  const auditQuery = useQuery({
    queryKey: adminKeys.auditLogs({
      page,
      actor_role: auditRoleFilter,
      action: auditActionFilter,
      target_type: auditTargetFilter,
    }),
    queryFn: () =>
      adminApi.listAuditLogs({
        page,
        page_size: 20,
        actor_role: auditRoleFilter || undefined,
        action: auditActionFilter || undefined,
        target_type: auditTargetFilter || undefined,
      }),
    enabled: isAuthorized && tab === AdminTab.AUDIT,
  })

  const updateUserMutation = useMutation({
    mutationFn: ({ id, role, is_active }: { id: string; role?: AdminAssignableRole; is_active?: boolean }) =>
      adminApi.updateUser(id, { role, is_active }),
    onSuccess: () => {
      toast.success('Đã cập nhật tài khoản.')
      void queryClient.invalidateQueries({ queryKey: ['admin', 'users'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const deleteUserMutation = useMutation({
    mutationFn: (id: string) => adminApi.deleteUser(id),
    onSuccess: () => {
      toast.success('Đã xóa mềm tài khoản.')
      setDeleteUserTarget(null)
      void queryClient.invalidateQueries({ queryKey: ['admin', 'users'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const deleteVideoMutation = useMutation({
    mutationFn: (videoId: string) => adminApi.deleteVideo(videoId),
    onSuccess: () => {
      toast.success('Đã xóa video vi phạm.')
      setDeleteVideoId(null)
      setSelectedJobId(null)
      void queryClient.invalidateQueries({ queryKey: adminKeys.all })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const retryJobMutation = useMutation({
    mutationFn: (jobId: string) => adminApi.retryJob(jobId),
    onSuccess: () => {
      toast.success('Đã đưa tác vụ vào hàng đợi chạy lại.')
      void queryClient.invalidateQueries({ queryKey: ['admin', 'jobs'] })
      void queryClient.invalidateQueries({ queryKey: ['admin', 'audit-logs'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const retryAllJobsMutation = useMutation({
    mutationFn: (payload?: AdminJobBulkRetryPayload) => adminApi.retryAllJobs(payload),
    onSuccess: (data) => {
      setConfirmRetryAllOpen(false)
      toast.success(data.message)
      void queryClient.invalidateQueries({ queryKey: ['admin', 'jobs'] })
      void queryClient.invalidateQueries({ queryKey: ['admin', 'audit-logs'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const deleteLabelMutation = useMutation({
    mutationFn: (id: string) => adminApi.deleteLabel(id),
    onSuccess: () => {
      toast.success('Đã xóa nhãn.')
      setDeleteLabelTarget(null)
      void queryClient.invalidateQueries({ queryKey: labelKeys.all })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  if (!currentAdmin || !isAdminRole(currentAdmin.role)) {
    return <Navigate to="/" replace />
  }

  const isSuperAdmin = currentAdmin.role === UserRole.SUPER_ADMIN

  function openCreateLabel(): void {
    setEditingLabel(null)
    labelForm.reset({ name: '', slug: '', description: '' })
    setLabelModalOpen(true)
  }

  function openEditLabel(label: LabelResponse): void {
    setEditingLabel(label)
    labelForm.reset({ name: label.name, slug: label.slug, description: label.description ?? '' })
    setLabelModalOpen(true)
  }

  async function handleSaveLabel(event: FormEvent): Promise<void> {
    event.preventDefault()
    const data = labelForm.validate()
    if (!data) return
    setSavingLabel(true)
    try {
      const payload = { name: data.name, slug: data.slug, description: data.description.trim() || null }
      if (editingLabel) {
        await adminApi.updateLabel(editingLabel.id, payload)
        toast.success('Đã cập nhật nhãn.')
      } else {
        await adminApi.createLabel(payload)
        toast.success('Đã tạo nhãn mới.')
      }
      setLabelModalOpen(false)
      void queryClient.invalidateQueries({ queryKey: labelKeys.all })
    } catch (error) {
      labelForm.applyApiError(error, 'Không thể lưu nhãn.')
    } finally {
      setSavingLabel(false)
    }
  }

  const modColumns: ColumnDef<ModeratorActivityStats>[] = [
    { key: 'username', header: 'Moderator', render: (row) => <strong className="text-sm">@{row.moderator_username}</strong> },
    { key: 'total', header: 'Tổng thao tác', render: (row) => <span className="tabular-nums font-semibold">{row.total_actions}</span> },
    { key: 'approved', header: 'Duyệt video', render: (row) => <span className="tabular-nums text-success">{row.approved_videos}</span> },
    { key: 'rejected', header: 'Từ chối', render: (row) => <span className="tabular-nums text-danger">{row.rejected_videos}</span> },
    { key: 'comments', header: 'Ẩn BL', render: (row) => <span className="tabular-nums">{row.removed_comments}</span> },
    { key: 'reports', header: 'Báo cáo', render: (row) => <span className="tabular-nums">{row.resolved_reports + row.dismissed_reports}</span> },
    { key: 'appeals', header: 'Khiếu nại', render: (row) => <span className="tabular-nums">{row.approved_appeals + row.rejected_appeals}</span> },
    { key: 'enforce', header: 'Cảnh cáo / Đình chỉ', render: (row) => <span className="tabular-nums">{row.warnings_sent} / {row.suspensions_issued}</span> },
  ]

  const userColumns: ColumnDef<AdminUserResponse>[] = [
    {
      key: 'user',
      header: 'Tài khoản',
      render: (row) => (
        <div className="space-y-0.5">
          <UserIdentity displayName={row.display_name} username={row.username} avatarUrl={row.avatar_url} size="sm" />
          <p className="pl-10 text-[11px] text-muted">{row.email}</p>
        </div>
      ),
    },
    {
      key: 'role',
      header: 'Vai trò',
      render: (row) => {
        const canModify =
          row.role !== UserRole.SUPER_ADMIN &&
          row.id !== currentAdmin.id &&
          (isSuperAdmin || row.role !== UserRole.ADMIN)
        return canModify ? (
          <Select
            className="h-8 w-36 text-xs"
            value={row.role}
            onChange={(event) =>
              updateUserMutation.mutate({ id: row.id, role: event.target.value as AdminAssignableRole })
            }
          >
            <option value={AdminAssignableRole.USER}>Người dùng</option>
            <option value={AdminAssignableRole.MODERATOR}>Kiểm duyệt viên</option>
            {isSuperAdmin && <option value={AdminAssignableRole.ADMIN}>Quản trị viên</option>}
          </Select>
        ) : (
          <Badge tone={ROLE_META[row.role].tone}>{ROLE_META[row.role].label}</Badge>
        )
      },
    },
    {
      key: 'status',
      header: 'Trạng thái',
      render: (row) => (
        <Badge tone={row.is_active ? 'success' : 'danger'} dot>
          {row.is_active ? 'Hoạt động' : 'Đã khóa'}
        </Badge>
      ),
    },
    {
      key: 'actions',
      header: 'Thao tác',
      render: (row) => {
        const canModify =
          row.role !== UserRole.SUPER_ADMIN &&
          row.id !== currentAdmin.id &&
          (isSuperAdmin || row.role !== UserRole.ADMIN)
        return (
          <div className="flex items-center gap-1.5">
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                setSelectedUserId(row.id)
                setSelectedUserHistoryPage(1)
              }}
            >
              Chi tiết
            </Button>
            {canModify && (
              <>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() =>
                    updateUserMutation.mutate({ id: row.id, is_active: !row.is_active })
                  }
                >
                  {row.is_active ? 'Khóa' : 'Mở khóa'}
                </Button>
                <Button size="sm" variant="danger" onClick={() => setDeleteUserTarget(row)}>
                  Xóa
                </Button>
              </>
            )}
          </div>
        )
      },
    },
  ]

  const jobColumns: ColumnDef<AdminJobResponse>[] = [
    {
      key: 'name',
      header: 'Tác vụ',
      render: (row) => <span className="text-xs font-semibold">{JOB_NAME_LABEL[row.job_name]}</span>,
    },
    {
      key: 'video',
      header: 'Mã video',
      render: (row) => <span className="font-mono text-xs text-secondary">{row.video_id.slice(0, 8)}…</span>,
    },
    {
      key: 'status',
      header: 'Trạng thái',
      render: (row) => <StatusBadge meta={JOB_STATUS_META[row.status]} />,
    },
    {
      key: 'retry',
      header: 'Số lần thử',
      render: (row) => <span className="text-xs tabular-nums">{row.retry_count}</span>,
    },
    {
      key: 'created_at',
      header: 'Tạo lúc',
      render: (row) => <span className="text-xs text-muted tabular-nums">{formatDateTime(row.created_at)}</span>,
    },
    {
      key: 'actions',
      header: 'Thao tác',
      render: (row) => (
        <div className="flex items-center gap-1.5">
          <Button size="sm" variant="ghost" onClick={() => setSelectedJobId(row.id)}>
            Chi tiết
          </Button>
          {row.status === JobStatus.FAILED && row.job_name !== JobName.UPLOADING && (
            <Button
              size="sm"
              variant="amber"
              leftIcon={<RotateCcw className="size-3.5" />}
              isLoading={retryJobMutation.isPending && retryJobMutation.variables === row.id}
              onClick={() => retryJobMutation.mutate(row.id)}
            >
              Chạy lại
            </Button>
          )}
        </div>
      ),
    },
  ]

  const auditColumns: ColumnDef<AuditLogResponse>[] = [
    {
      key: 'actor',
      header: 'Người thực hiện',
      render: (row) => (
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold">@{row.actor_username}</span>
          <Badge tone={ROLE_META[row.actor_role].tone}>{row.actor_role}</Badge>
        </div>
      ),
    },
    {
      key: 'action',
      header: 'Hành động',
      render: (row) => <span className="text-xs font-medium">{AUDIT_ACTION_LABEL[row.action]}</span>,
    },
    {
      key: 'target',
      header: 'Đối tượng',
      render: (row) => (
        <span className="text-xs text-secondary">
          {AUDIT_TARGET_LABEL[row.target_type]} · {row.target_id.slice(0, 8)}…
        </span>
      ),
    },
    {
      key: 'time',
      header: 'Thời gian',
      render: (row) => <span className="text-xs text-muted tabular-nums">{formatDateTime(row.created_at)}</span>,
    },
    {
      key: 'details',
      header: 'Chi tiết',
      render: (row) =>
        row.details ? (
          <Button size="sm" variant="ghost" onClick={() => setSelectedAuditLog(row)}>
            Xem
          </Button>
        ) : (
          <span className="text-xs text-muted">—</span>
        ),
    },
  ]

  const workerColumns: ColumnDef<AdminWorkerNodeResponse>[] = [
    {
      key: 'worker_type',
      header: 'Loại worker & Queue',
      render: (row) => (
        <div className="space-y-0.5">
          <p className="text-xs font-semibold text-primary">{WORKER_TYPE_LABEL[row.worker_type]}</p>
          <p className="font-mono text-[11px] text-muted">{row.queue_name}</p>
        </div>
      ),
    },
    {
      key: 'hostname',
      header: 'Máy chủ / Container',
      render: (row) => (
        <div className="space-y-0.5">
          <p className="font-mono text-xs text-primary">{row.hostname}</p>
          <p className="text-[11px] text-muted tabular-nums">PID {row.pid}</p>
        </div>
      ),
    },
    {
      key: 'status',
      header: 'Trạng thái',
      render: (row) => <StatusBadge meta={WORKER_STATUS_META[row.status]} />,
    },
    {
      key: 'load',
      header: 'Tải / Đã xử lý',
      render: (row) => (
        <div className="space-y-0.5 text-xs tabular-nums">
          <p className="text-primary">
            Đang chạy: <strong>{row.active_jobs_count}/{row.max_jobs}</strong>
          </p>
          <p className="text-[11px] text-muted">
            Hoàn tất: {row.processed_jobs_count}
            {row.current_job_id ? ` · Job ${row.current_job_id.slice(0, 8)}…` : ''}
          </p>
        </div>
      ),
    },
    {
      key: 'heartbeat',
      header: 'Heartbeat gần nhất',
      render: (row) => (
        <div className="space-y-0.5 text-xs tabular-nums">
          <p className="text-secondary">{formatDateTime(row.last_heartbeat_at)}</p>
          <p className="text-[11px] text-muted">{formatRelativeTime(row.last_heartbeat_at)}</p>
        </div>
      ),
    },
    {
      key: 'started_at',
      header: 'Khởi chạy lúc',
      render: (row) => (
        <span className="text-xs text-muted tabular-nums">{formatDateTime(row.started_at)}</span>
      ),
    },
  ]

  const stats = statsQuery.data
  const workersOverview = workersOverviewQuery.data
  const workersData = workersQuery.data

  return (
    <div className="mx-auto w-full max-w-[1440px] space-y-5 px-4 py-6 lg:px-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-primary">Trung tâm quản trị</h1>
        </div>
        <Button
          variant="ghost"
          size="sm"
          leftIcon={<RefreshCw className="size-3.5" />}
          onClick={() => void queryClient.invalidateQueries({ queryKey: adminKeys.all })}
        >
          Làm mới
        </Button>
      </div>

      <Tabs
        value={tab}
        onChange={(nextTab) => void navigate({ to: '/admin', search: { tab: nextTab, page: 1 } })}
        items={[
          { id: AdminTab.OVERVIEW, label: 'Tổng quan' },
          { id: AdminTab.USERS, label: 'Tài khoản' },
          { id: AdminTab.LABELS, label: 'Nhãn nội dung' },
          { id: AdminTab.JOBS, label: 'Background & AI Jobs' },
          { id: AdminTab.WORKERS, label: 'Workers' },
          { id: AdminTab.AUDIT, label: 'Nhật ký hệ thống' },
          { id: AdminTab.ANALYTICS, label: 'Phân tích' },
        ]}
      />

      {tab === AdminTab.ANALYTICS && <AdminAnalyticsPanel />}

      {tab === AdminTab.OVERVIEW && (
        statsQuery.isLoading ? (
          <div className="flex justify-center py-12">
            <Spinner label="Đang tải thống kê…" />
          </div>
        ) : (
          <div className="space-y-5">
            <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
              <StatCard label="Tổng người dùng" value={stats?.total_users ?? 0} hint={`${stats?.active_users ?? 0} đang hoạt động`} tone="info" icon={<Users className="size-4" />} />
              <StatCard label="Video hệ thống" value={stats?.total_videos ?? 0} hint={`${stats?.published_videos ?? 0} đã xuất bản`} tone="success" icon={<Film className="size-4" />} />
              <StatCard label="Chờ hậu kiểm" value={stats?.pending_review_videos ?? 0} tone="warning" icon={<Activity className="size-4" />} />
              <StatCard label="Khiếu nại mở" value={stats?.open_appeals ?? 0} tone="brand" icon={<ShieldAlert className="size-4" />} />
              <StatCard label="Báo cáo video mở" value={stats?.open_video_reports ?? 0} tone="danger" icon={<Flag className="size-4" />} />
              <StatCard label="Báo cáo BL mở" value={stats?.open_comment_reports ?? 0} tone="accent" icon={<MessageSquareWarning className="size-4" />} />
              <StatCard
                label="Workers kết nối"
                value={workersOverview?.total_online ?? 0}
                hint={
                  workersOverview
                    ? `${workersOverview.busy_count} đang xử lý · ${workersOverview.idle_count} nhàn rỗi`
                    : 'Tự làm mới mỗi 30 giây'
                }
                tone={(workersOverview?.total_online ?? 0) > 0 ? 'success' : 'danger'}
                icon={<Server className="size-4" />}
              />
            </div>

            <Card>
              <CardHeader title="Hiệu suất Kiểm duyệt viên" description="Thống kê tổng hợp toàn bộ thao tác hậu kiểm của từng Moderator." />
              <DataTable
                columns={modColumns}
                data={stats?.moderators ?? []}
                getRowKey={(row) => row.moderator_id}
                emptyTitle="Chưa có dữ liệu hoạt động của Moderator"
              />
            </Card>
          </div>
        )
      )}

      {tab === AdminTab.USERS && (
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border-subtle px-4 py-3">
            <Input
              className="h-9 max-w-sm text-xs"
              placeholder="Tìm theo username, tên hoặc email…"
              value={userSearch}
              onChange={(event) => setUserSearch(event.target.value)}
            />
            <div className="flex flex-wrap items-center gap-2">
              <Select
                className="h-9 w-40 text-xs"
                value={roleFilter}
                onChange={(event) => setRoleFilter(event.target.value as UserRole | '')}
              >
                <option value="">Tất cả vai trò</option>
                <option value={UserRole.USER}>Người dùng</option>
                <option value={UserRole.MODERATOR}>Kiểm duyệt viên</option>
                <option value={UserRole.ADMIN}>Quản trị viên</option>
              </Select>
              <Select
                className="h-9 w-36 text-xs"
                value={activeFilter}
                onChange={(event) => setActiveFilter(event.target.value)}
              >
                <option value="">Mọi trạng thái</option>
                <option value="true">Hoạt động</option>
                <option value="false">Đã khóa</option>
              </Select>
            </div>
          </div>
          <DataTable
            columns={userColumns}
            data={usersQuery.data?.items ?? []}
            getRowKey={(row) => row.id}
            isLoading={usersQuery.isLoading}
            emptyTitle="Không tìm thấy tài khoản phù hợp"
          />
          <Pagination
            page={usersQuery.data?.page ?? 1}
            totalPages={usersQuery.data?.total_pages ?? 1}
            total={usersQuery.data?.total}
            onPageChange={(nextPage) =>
              void navigate({ to: '/admin', search: { tab: AdminTab.USERS, page: nextPage } })
            }
          />
        </Card>
      )}

      {tab === AdminTab.LABELS && (
        <Card>
          <CardHeader
            title="Quản lý nhãn nội dung"
            actions={
              <Button size="sm" leftIcon={<Plus className="size-3.5" />} onClick={openCreateLabel}>
                Thêm nhãn
              </Button>
            }
          />
          <DataTable
            columns={[
              { key: 'name', header: 'Tên nhãn', render: (row) => <strong className="text-sm">{row.name}</strong> },
              { key: 'slug', header: 'Slug', render: (row) => <span className="font-mono text-xs text-secondary">{row.slug}</span> },
              { key: 'desc', header: 'Mô tả', render: (row) => <span className="text-xs text-muted">{row.description || '—'}</span> },
              {
                key: 'actions',
                header: 'Thao tác',
                render: (row) => (
                  <div className="flex items-center gap-1.5">
                    <Button size="sm" variant="ghost" leftIcon={<Pencil className="size-3.5" />} onClick={() => openEditLabel(row)}>
                      Sửa
                    </Button>
                    <Button size="sm" variant="danger" leftIcon={<Trash2 className="size-3.5" />} onClick={() => setDeleteLabelTarget(row)}>
                      Xóa
                    </Button>
                  </div>
                ),
              },
            ]}
            data={labelsQuery.data?.items ?? []}
            getRowKey={(row) => row.id}
            isLoading={labelsQuery.isLoading}
            emptyTitle="Chưa có nhãn nội dung nào"
          />
          <Pagination
            page={labelsQuery.data?.page ?? 1}
            totalPages={labelsQuery.data?.total_pages ?? 1}
            total={labelsQuery.data?.total}
            onPageChange={(nextPage) =>
              void navigate({ to: '/admin', search: { tab: AdminTab.LABELS, page: nextPage } })
            }
          />
        </Card>
      )}

      {tab === AdminTab.JOBS && (
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border-subtle px-4 py-3">
            <div className="flex flex-wrap items-center gap-3">
              <Select
                className="h-9 w-48 text-xs"
                value={jobNameFilter}
                onChange={(event) => setJobNameFilter(event.target.value as JobName | '')}
              >
                <option value="">Tất cả loại tác vụ</option>
                {Object.entries(JOB_NAME_LABEL).map(([key, label]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
              </Select>
              <Select
                className="h-9 w-40 text-xs"
                value={jobStatusFilter}
                onChange={(event) => setJobStatusFilter(event.target.value as JobStatus | '')}
              >
                <option value="">Tất cả trạng thái</option>
                {Object.entries(JOB_STATUS_META).map(([key, meta]) => (
                  <option key={key} value={key}>
                    {meta.label}
                  </option>
                ))}
              </Select>
            </div>
            {jobStatusFilter === JobStatus.FAILED && jobNameFilter !== JobName.UPLOADING && (
              <Button
                size="sm"
                variant="amber"
                leftIcon={<RotateCcw className="size-3.5" />}
                disabled={jobsQuery.isLoading || (jobsQuery.data?.total ?? 0) === 0 || retryAllJobsMutation.isPending}
                isLoading={retryAllJobsMutation.isPending}
                onClick={() => setConfirmRetryAllOpen(true)}
              >
                {jobNameFilter
                  ? `Chạy lại tất cả (${JOB_NAME_LABEL[jobNameFilter]})`
                  : 'Chạy lại tất cả'}
              </Button>
            )}
          </div>
          <DataTable
            columns={jobColumns}
            data={jobsQuery.data?.items ?? []}
            getRowKey={(row) => row.id}
            isLoading={jobsQuery.isLoading}
            emptyTitle="Không có tác vụ nào"
          />
          <Pagination
            page={jobsQuery.data?.page ?? 1}
            totalPages={jobsQuery.data?.total_pages ?? 1}
            total={jobsQuery.data?.total}
            onPageChange={(nextPage) =>
              void navigate({ to: '/admin', search: { tab: AdminTab.JOBS, page: nextPage } })
            }
          />
        </Card>
      )}

      {tab === AdminTab.WORKERS && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <StatCard
              label="Đang kết nối"
              value={workersData?.total_online ?? 0}
              hint={
                workersData
                  ? `Heartbeat mỗi ${workersData.heartbeat_interval_seconds}s`
                  : undefined
              }
              tone="success"
              icon={<Server className="size-4" />}
            />
            <StatCard
              label="Đang xử lý"
              value={workersData?.busy_count ?? 0}
              tone="info"
              icon={<Zap className="size-4" />}
            />
            <StatCard
              label="Nhàn rỗi"
              value={workersData?.idle_count ?? 0}
              tone="brand"
              icon={<Cpu className="size-4" />}
            />
            <StatCard
              label="Ngắt kết nối"
              value={workersData?.offline_count ?? 0}
              hint={
                workersData
                  ? `Timeout sau ${workersData.heartbeat_timeout_seconds}s`
                  : undefined
              }
              tone="danger"
              icon={<WifiOff className="size-4" />}
            />
          </div>

          <Card>
            <CardHeader
              title="Tổng hợp theo loại Worker"
              description="Các loại worker có 0 node kết nối sẽ được đánh dấu cảnh báo để kịp thời kiểm tra."
            />
            <div className="grid grid-cols-1 gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
              {(workersData?.by_type ?? []).map((summary) => {
                const isMissing = summary.online_count === 0
                return (
                  <div
                    key={summary.worker_type}
                    className={
                      isMissing
                        ? 'rounded-xl border border-danger/30 bg-surface-2 p-3'
                        : 'rounded-xl border border-border-subtle bg-surface-2 p-3'
                    }
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-primary">
                        {WORKER_TYPE_LABEL[summary.worker_type]}
                      </span>
                      <Badge tone={isMissing ? 'danger' : 'success'} dot>
                        {summary.online_count} online
                      </Badge>
                    </div>
                    <p className="mt-2 text-[11px] text-muted tabular-nums">
                      {summary.busy_count} xử lý · {summary.idle_count} nhàn rỗi · {summary.offline_count} offline
                    </p>
                  </div>
                )
              })}
            </div>
          </Card>

          <Card>
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border-subtle px-4 py-3">
              <div className="flex flex-wrap items-center gap-3">
                <Select
                  className="h-9 w-52 text-xs"
                  value={workerTypeFilter}
                  onChange={(event) => setWorkerTypeFilter(event.target.value as WorkerType | '')}
                >
                  <option value="">Tất cả loại worker</option>
                  {Object.entries(WORKER_TYPE_LABEL).map(([key, label]) => (
                    <option key={key} value={key}>
                      {label}
                    </option>
                  ))}
                </Select>
                <Select
                  className="h-9 w-44 text-xs"
                  value={workerStatusFilter}
                  onChange={(event) => setWorkerStatusFilter(event.target.value as WorkerStatus | '')}
                >
                  <option value="">Tất cả trạng thái</option>
                  {Object.entries(WORKER_STATUS_META).map(([key, meta]) => (
                    <option key={key} value={key}>
                      {meta.label}
                    </option>
                  ))}
                </Select>
              </div>
              <span className="text-xs text-muted">Tự động làm mới mỗi 30 giây</span>
            </div>
            <DataTable
              columns={workerColumns}
              data={workersData?.items ?? []}
              getRowKey={(row) => row.id}
              isLoading={workersQuery.isLoading}
              emptyTitle="Chưa có worker nào ghi nhận kết nối"
            />
          </Card>
        </div>
      )}

      {tab === AdminTab.AUDIT && (
        <Card>
          <div className="flex flex-wrap items-center gap-2 border-b border-border-subtle px-4 py-3">
            <Select
              className="h-9 w-44 text-xs"
              value={auditRoleFilter}
              onChange={(event) => setAuditRoleFilter(event.target.value as UserRole | '')}
            >
              <option value="">Tất cả vai trò</option>
              <option value={UserRole.MODERATOR}>Kiểm duyệt viên</option>
              <option value={UserRole.ADMIN}>Quản trị viên</option>
              <option value={UserRole.SUPER_ADMIN}>Siêu quản trị</option>
            </Select>
            <Select
              className="h-9 w-52 text-xs"
              value={auditActionFilter}
              onChange={(event) => setAuditActionFilter(event.target.value as AuditAction | '')}
            >
              <option value="">Tất cả hành động</option>
              {Object.entries(AUDIT_ACTION_LABEL).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </Select>
            <Select
              className="h-9 w-44 text-xs"
              value={auditTargetFilter}
              onChange={(event) => setAuditTargetFilter(event.target.value as AuditTargetType | '')}
            >
              <option value="">Tất cả đối tượng</option>
              {Object.entries(AUDIT_TARGET_LABEL).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </Select>
          </div>
          <DataTable
            columns={auditColumns}
            data={auditQuery.data?.items ?? []}
            getRowKey={(row) => row.id}
            isLoading={auditQuery.isLoading}
            emptyTitle="Chưa có nhật ký hệ thống nào"
          />
          <Pagination
            page={auditQuery.data?.page ?? 1}
            totalPages={auditQuery.data?.total_pages ?? 1}
            total={auditQuery.data?.total}
            onPageChange={(nextPage) =>
              void navigate({ to: '/admin', search: { tab: AdminTab.AUDIT, page: nextPage } })
            }
          />
        </Card>
      )}

      <Modal
        open={Boolean(selectedJobId)}
        title="Chi tiết tác vụ"
        size="lg"
        onClose={() => setSelectedJobId(null)}
      >
        {jobDetailQuery.isLoading ? (
          <Spinner label="Đang tải chi tiết…" />
        ) : jobDetailQuery.data ? (
          <div className="space-y-4 text-sm">
            <div className="grid grid-cols-2 gap-3 rounded-xl border border-border-subtle bg-surface-2 p-4 text-xs">
              <div>
                <span className="text-muted">Tác vụ</span>
                <p className="mt-0.5 font-semibold">{JOB_NAME_LABEL[jobDetailQuery.data.job_name]}</p>
              </div>
              <div>
                <span className="text-muted">Trạng thái Job</span>
                <div className="mt-0.5">
                  <StatusBadge meta={JOB_STATUS_META[jobDetailQuery.data.status]} />
                </div>
              </div>
              <div>
                <span className="text-muted">Trạng thái Video</span>
                <div className="mt-0.5">
                  <StatusBadge meta={VIDEO_STATUS_META[jobDetailQuery.data.video.status]} />
                </div>
              </div>
              <div>
                <span className="text-muted">Số lần thử lại</span>
                <p className="mt-0.5 font-semibold tabular-nums">{jobDetailQuery.data.retry_count}</p>
              </div>
            </div>

            {jobDetailQuery.data.error_message && (
              <AlertBanner>{jobDetailQuery.data.error_message}</AlertBanner>
            )}

            {jobDetailQuery.data.ai_moderation && (
              <div className="space-y-2 rounded-xl border border-border-subtle bg-surface-2 p-4 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-primary">
                    Kết quả AI ({jobDetailQuery.data.ai_moderation.category})
                  </span>
                  <StatusBadge meta={AI_STATUS_META[jobDetailQuery.data.ai_moderation.status]} />
                </div>
                <div className="grid grid-cols-2 gap-2 pt-1 text-secondary">
                  <span>Model: <strong className="text-primary">{jobDetailQuery.data.ai_moderation.model_version}</strong></span>
                  <span>Max score: <strong className="text-primary tabular-nums">{String(jobDetailQuery.data.ai_moderation.max_score ?? '—')}</strong></span>
                  <span>Ngưỡng review: <strong className="text-primary tabular-nums">{String(jobDetailQuery.data.ai_moderation.review_threshold)}</strong></span>
                  <span>Ngưỡng block: <strong className="text-primary tabular-nums">{String(jobDetailQuery.data.ai_moderation.block_threshold)}</strong></span>
                </div>
              </div>
            )}
            {!jobDetailQuery.data.video.deleted_at && (
              <div className="flex justify-end border-t border-border-subtle pt-3">
                <Button
                  size="sm"
                  variant="danger"
                  leftIcon={<Trash2 className="size-3.5" />}
                  onClick={() => setDeleteVideoId(jobDetailQuery.data.video.id)}
                >
                  Xóa video vi phạm
                </Button>
              </div>
            )}
          </div>
        ) : null}
      </Modal>

      <Modal
        open={Boolean(selectedAuditLog)}
        title="Chi tiết nhật ký hệ thống"
        size="lg"
        onClose={() => setSelectedAuditLog(null)}
      >
        {selectedAuditLog && (
          <div className="space-y-3 text-xs">
            <p className="text-secondary">
              <strong className="text-primary">@{selectedAuditLog.actor_username}</strong> —{' '}
              {AUDIT_ACTION_LABEL[selectedAuditLog.action]} ({formatDateTime(selectedAuditLog.created_at)})
            </p>
            <pre className="max-h-80 overflow-auto rounded-xl border border-border-subtle bg-stage p-4 font-mono text-[11px] text-primary">
              {JSON.stringify(selectedAuditLog.details, null, 2)}
            </pre>
          </div>
        )}
      </Modal>

      <Modal
        open={labelModalOpen}
        title={editingLabel ? 'Chỉnh sửa nhãn' : 'Tạo nhãn mới'}
        onClose={() => setLabelModalOpen(false)}
      >
        <form onSubmit={handleSaveLabel} className="space-y-4">
          <FormField label="Tên nhãn" error={labelForm.errors.name}>
            <Input
              value={labelForm.values.name}
              onChange={(event) => {
                const name = event.target.value
                labelForm.setField('name', name)
                if (!editingLabel) labelForm.setField('slug', toSlug(name))
              }}
            />
          </FormField>
          <FormField label="Slug" error={labelForm.errors.slug} hint="Chỉ gồm chữ thường, số và dấu gạch ngang.">
            <Input
              value={labelForm.values.slug}
              onChange={(event) => labelForm.setField('slug', event.target.value)}
            />
          </FormField>
          <FormField label="Mô tả" optional error={labelForm.errors.description}>
            <Textarea
              rows={3}
              value={labelForm.values.description}
              onChange={(event) => labelForm.setField('description', event.target.value)}
            />
          </FormField>
          <AlertBanner>{labelForm.formError}</AlertBanner>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setLabelModalOpen(false)}>
              Hủy
            </Button>
            <Button type="submit" isLoading={savingLabel}>
              Lưu nhãn
            </Button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={Boolean(deleteVideoId)}
        title="Xóa video vi phạm"
        description="Hành động này sẽ xóa tệp gốc/HLS trên lưu trữ, xóa mềm video và ghi nhật ký VIDEO_DELETED."
        confirmLabel="Xóa video"
        isLoading={deleteVideoMutation.isPending}
        onConfirm={() => deleteVideoId && deleteVideoMutation.mutate(deleteVideoId)}
        onClose={() => setDeleteVideoId(null)}
      />

      <ConfirmDialog
        open={Boolean(deleteUserTarget)}
        title="Xóa mềm tài khoản"
        description={`Bạn chắc chắn muốn xóa mềm tài khoản @${deleteUserTarget?.username ?? ''}? Phiên đăng nhập hiện tại của họ sẽ bị thu hồi.`}
        confirmLabel="Xóa tài khoản"
        isLoading={deleteUserMutation.isPending}
        onConfirm={() => deleteUserTarget && deleteUserMutation.mutate(deleteUserTarget.id)}
        onClose={() => setDeleteUserTarget(null)}
      />

      <ConfirmDialog
        open={confirmRetryAllOpen}
        title={
          jobNameFilter
            ? `Chạy lại tất cả tác vụ ${JOB_NAME_LABEL[jobNameFilter]}`
            : 'Chạy lại tất cả tác vụ thất bại'
        }
        description={
          jobNameFilter
            ? `Hệ thống sẽ chỉ chạy lại các tác vụ “${JOB_NAME_LABEL[jobNameFilter]}” đang ở trạng thái thất bại thuộc những video bị lỗi (chưa bị xóa).`
            : 'Hệ thống sẽ chạy lại toàn bộ các tác vụ thất bại hợp lệ (không bao gồm tác vụ tải lên) thuộc những video bị lỗi chưa bị xóa.'
        }
        confirmLabel="Chạy lại tất cả"
        variant="amber"
        isLoading={retryAllJobsMutation.isPending}
        onConfirm={() =>
          retryAllJobsMutation.mutate(
            jobNameFilter ? { job_name: jobNameFilter } : undefined,
          )
        }
        onClose={() => setConfirmRetryAllOpen(false)}
      />

      <ConfirmDialog
        open={Boolean(deleteLabelTarget)}
        title="Xóa nhãn nội dung"
        description={`Bạn chắc chắn muốn xóa nhãn “${deleteLabelTarget?.name ?? ''}”? Các liên kết gắn nhãn trên video sẽ bị gỡ bỏ.`}
        confirmLabel="Xóa nhãn"
        isLoading={deleteLabelMutation.isPending}
        onConfirm={() => deleteLabelTarget && deleteLabelMutation.mutate(deleteLabelTarget.id)}
        onClose={() => setDeleteLabelTarget(null)}
      />

      <Modal
        open={Boolean(selectedUserId)}
        title="Chi tiết tài khoản"
        description={
          userDetailsQuery.data
            ? `@${userDetailsQuery.data.user.username}`
            : undefined
        }
        size="xl"
        onClose={() => setSelectedUserId(null)}
      >
        {userDetailsQuery.isLoading ? (
          <div className="flex justify-center py-10">
            <Spinner label="Đang tải thông tin tài khoản…" />
          </div>
        ) : userDetailsQuery.isError ? (
          <AlertBanner>{getErrorMessage(userDetailsQuery.error)}</AlertBanner>
        ) : userDetailsQuery.data ? (
          <div className="space-y-6">
            <section className="space-y-3">
              <UserIdentity
                displayName={userDetailsQuery.data.user.display_name}
                username={userDetailsQuery.data.user.username}
                avatarUrl={userDetailsQuery.data.user.avatar_url}
                size="md"
              />
              <div className="flex flex-wrap gap-2">
                <Badge tone={ROLE_META[userDetailsQuery.data.user.role].tone}>
                  {ROLE_META[userDetailsQuery.data.user.role].label}
                </Badge>
                <Badge tone={userDetailsQuery.data.user.is_active ? 'success' : 'danger'} dot>
                  {userDetailsQuery.data.user.is_active ? 'Hoạt động' : 'Đã khóa'}
                </Badge>
                <Badge tone={userDetailsQuery.data.user.is_email_verified ? 'success' : 'warning'}>
                  {userDetailsQuery.data.user.is_email_verified ? 'Email đã xác minh' : 'Email chưa xác minh'}
                </Badge>
              </div>
              <dl className="space-y-2 rounded-lg border border-border-subtle bg-surface-2 p-3 text-xs">
                <div className="flex justify-between gap-3">
                  <dt className="text-muted">Email</dt>
                  <dd className="break-all text-right text-primary">{userDetailsQuery.data.user.email}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-muted">ID</dt>
                  <dd className="break-all text-right font-mono text-secondary">{userDetailsQuery.data.user.id}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-muted">Ngày tạo</dt>
                  <dd className="text-right text-primary">{formatDateTime(userDetailsQuery.data.user.created_at)}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-muted">Cập nhật</dt>
                  <dd className="text-right text-primary">{formatDateTime(userDetailsQuery.data.user.updated_at)}</dd>
                </div>
                {userDetailsQuery.data.user.deleted_at && (
                  <div className="flex justify-between gap-3">
                    <dt className="text-muted">Đã xóa lúc</dt>
                    <dd className="text-right text-danger">{formatDateTime(userDetailsQuery.data.user.deleted_at)}</dd>
                  </div>
                )}
              </dl>
              {userDetailsQuery.data.user.bio && (
                <p className="whitespace-pre-wrap break-words text-xs leading-relaxed text-secondary">
                  {userDetailsQuery.data.user.bio}
                </p>
              )}
            </section>

            <section className="space-y-3">
              <h3 className="text-sm font-semibold text-primary">Hoạt động</h3>
              <div className="grid grid-cols-2 gap-2">
                <StatCard
                  label="Video"
                  value={Object.values(userDetailsQuery.data.activity.videos_by_status).reduce(
                    (sum, count) => sum + count,
                    0,
                  )}
                  className="p-3"
                />
                <StatCard
                  label="Lượt xem video"
                  value={userDetailsQuery.data.activity.video_views}
                  className="p-3"
                />
                <StatCard
                  label="Lượt thích nhận được"
                  value={userDetailsQuery.data.activity.video_likes_received}
                  className="p-3"
                />
                <StatCard
                  label="Bình luận nhận được"
                  value={userDetailsQuery.data.activity.video_comments_received}
                  className="p-3"
                />
              </div>
              <div className="space-y-2">
                {Object.entries(userDetailsQuery.data.activity.videos_by_status).map(
                  ([status, count]) => (
                    <div key={status} className="flex items-center justify-between gap-2 text-xs">
                      <span className="text-secondary">
                        {VIDEO_STATUS_META[status as keyof typeof VIDEO_STATUS_META].label}
                      </span>
                      <Badge tone={VIDEO_STATUS_META[status as keyof typeof VIDEO_STATUS_META].tone}>
                        {count}
                      </Badge>
                    </div>
                  ),
                )}
                <div className="grid grid-cols-2 gap-x-3 gap-y-2 border-t border-border-subtle pt-3 text-xs">
                  <span className="text-muted">Video đã xóa</span>
                  <span className="text-right text-primary">{userDetailsQuery.data.activity.deleted_videos}</span>
                  <span className="text-muted">Bình luận đã viết</span>
                  <span className="text-right text-primary">{userDetailsQuery.data.activity.comments_written}</span>
                  <span className="text-muted">Lượt thích / đã lưu</span>
                  <span className="text-right text-primary">
                    {userDetailsQuery.data.activity.video_likes_given} /{' '}
                    {userDetailsQuery.data.activity.bookmarks}
                  </span>
                  <span className="text-muted">Theo dõi / người theo dõi</span>
                  <span className="text-right text-primary">
                    {userDetailsQuery.data.activity.following} / {userDetailsQuery.data.activity.followers}
                  </span>
                  <span className="text-muted">Báo cáo đã gửi / nhận</span>
                  <span className="text-right text-primary">
                    {userDetailsQuery.data.activity.reports_submitted} /{' '}
                    {userDetailsQuery.data.activity.video_reports_received +
                      userDetailsQuery.data.activity.comment_reports_received}
                  </span>
                  <span className="text-muted">Khiếu nại đã gửi</span>
                  <span className="text-right text-primary">{userDetailsQuery.data.activity.appeals_submitted}</span>
                </div>
              </div>
            </section>

            <section className="space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-primary">Lịch sử kiểm duyệt</h3>
                <span className="text-xs text-muted">
                  {userDetailsQuery.data.moderation_actions_total} thao tác
                </span>
              </div>
              {userDetailsQuery.data.moderation_actions.length === 0 ? (
                <p className="rounded-lg border border-dashed border-border-strong px-3 py-5 text-center text-xs text-muted">
                  Tài khoản chưa có lịch sử kiểm duyệt.
                </p>
              ) : (
                <div className="space-y-2">
                  {userDetailsQuery.data.moderation_actions.map((action) => (
                    <article
                      key={action.id}
                      className="space-y-2 rounded-lg border border-border-subtle bg-surface-2 p-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <Badge tone={USER_ACTION_META[action.action_type].tone}>
                          {USER_ACTION_META[action.action_type].label}
                        </Badge>
                        <time className="text-[11px] text-muted">{formatDateTime(action.created_at)}</time>
                      </div>
                      <p className="whitespace-pre-wrap break-words text-xs leading-relaxed text-primary">
                        {action.reason}
                      </p>
                      <div className="space-y-1 text-[11px] text-muted">
                        <p>
                          Người thực hiện:{' '}
                          {action.moderator_username
                            ? `@${action.moderator_username}`
                            : 'Không còn tài khoản'}
                        </p>
                        {action.expires_at && <p>Hết hạn: {formatDateTime(action.expires_at)}</p>}
                        {action.video_id && (
                          <p className="break-all">Video: {action.video_id}</p>
                        )}
                        {action.comment_id && (
                          <p className="break-all">Bình luận: {action.comment_id}</p>
                        )}
                      </div>
                    </article>
                  ))}
                </div>
              )}
              {userDetailsQuery.data.total_pages > 1 && (
                <Pagination
                  page={userDetailsQuery.data.page}
                  totalPages={userDetailsQuery.data.total_pages}
                  total={userDetailsQuery.data.moderation_actions_total}
                  onPageChange={setSelectedUserHistoryPage}
                />
              )}
            </section>
          </div>
        ) : null}
      </Modal>
    </div>
  )
}
