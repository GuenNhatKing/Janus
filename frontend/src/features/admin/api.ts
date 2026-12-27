import { apiDelete, apiGet, apiPatch, apiPost } from '@/lib/api-client'
import type { MessageResponse, PaginatedResponse, PaginationParams } from '@/lib/types'
import type {
  AuditAction,
  AuditTargetType,
  JobName,
  JobStatus,
  UserRole,
  WorkerStatus,
  WorkerType,
} from '@/lib/enum-labels'
import type { LabelCreatePayload, LabelResponse, LabelUpdatePayload } from '@/features/labels/types'
import type {
  AdminDashboardStatsResponse,
  AdminAnalyticsPeriod,
  AdminAnalyticsResponse,
  AdminJobBulkRetryPayload,
  AdminJobBulkRetryResponse,
  AdminJobDetailResponse,
  AdminJobResponse,
  AdminUserDetailsResponse,
  AdminUserResponse,
  AdminUserUpdatePayload,
  AdminWorkerListResponse,
  AuditLogResponse,
} from './types'

export const adminKeys = {
  all: ['admin'] as const,
  stats: ['admin', 'stats'] as const,
  analytics: (period: AdminAnalyticsPeriod) => ['admin', 'analytics', period] as const,
  workers: (params: Record<string, unknown>) => ['admin', 'workers', params] as const,
  users: (params: Record<string, unknown>) => ['admin', 'users', params] as const,
  userDetails: (userId: string, page: number) => ['admin', 'users', userId, 'details', page] as const,
  jobs: (params: Record<string, unknown>) => ['admin', 'jobs', params] as const,
  jobDetail: (jobId: string) => ['admin', 'jobs', 'detail', jobId] as const,
  auditLogs: (params: Record<string, unknown>) => ['admin', 'audit-logs', params] as const,
}

export const adminApi = {
  getStats() {
    return apiGet<AdminDashboardStatsResponse>('/admin/dashboard/stats')
  },
  getAnalytics(period: AdminAnalyticsPeriod) {
    return apiGet<AdminAnalyticsResponse>('/admin/analytics', { period })
  },
  listWorkers(params?: { worker_type?: WorkerType; status?: WorkerStatus }) {
    return apiGet<AdminWorkerListResponse>('/admin/workers', params)
  },
  listUsers(params: PaginationParams & { search?: string; role?: UserRole; is_active?: boolean }) {
    return apiGet<PaginatedResponse<AdminUserResponse>>('/admin/users', params)
  },
  getUserDetails(userId: string, params: PaginationParams = {}) {
    return apiGet<AdminUserDetailsResponse>(`/admin/users/${userId}/details`, params)
  },
  updateUser(userId: string, payload: AdminUserUpdatePayload) {
    return apiPatch<AdminUserResponse, AdminUserUpdatePayload>(`/admin/users/${userId}`, payload)
  },
  deleteUser(userId: string) {
    return apiDelete<void>(`/admin/users/${userId}`)
  },
  deleteVideo(videoId: string) {
    return apiDelete<MessageResponse>(`/admin/videos/${videoId}`)
  },
  listJobs(params: PaginationParams & { job_name?: JobName; status?: JobStatus; video_id?: string }) {
    return apiGet<PaginatedResponse<AdminJobResponse>>('/admin/jobs', params)
  },
  getJob(jobId: string) {
    return apiGet<AdminJobDetailResponse>(`/admin/jobs/${jobId}`)
  },
  retryJob(jobId: string) {
    return apiPost<{ message: string; job_id: string; status: JobStatus; outbox_event_id: string }>(
      `/admin/jobs/${jobId}/retry`,
    )
  },
  retryAllJobs(payload?: AdminJobBulkRetryPayload) {
    return apiPost<AdminJobBulkRetryResponse, AdminJobBulkRetryPayload>(
      '/admin/jobs/retry-all',
      payload,
    )
  },
  listAuditLogs(
    params: PaginationParams & {
      actor_role?: UserRole
      action?: AuditAction
      target_type?: AuditTargetType
    },
  ) {
    return apiGet<PaginatedResponse<AuditLogResponse>>('/admin/audit-logs', params)
  },
  createLabel(payload: LabelCreatePayload) {
    return apiPost<LabelResponse, LabelCreatePayload>('/admin/labels', payload)
  },
  updateLabel(labelId: string, payload: LabelUpdatePayload) {
    return apiPatch<LabelResponse, LabelUpdatePayload>(`/admin/labels/${labelId}`, payload)
  },
  deleteLabel(labelId: string) {
    return apiDelete<void>(`/admin/labels/${labelId}`)
  },
}
