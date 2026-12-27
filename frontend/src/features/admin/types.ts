import type {
  AdminAssignableRole,
  AIModerationCategory,
  AIModerationStatus,
  AuditAction,
  AuditTargetType,
  JobName,
  JobStatus,
  UserRole,
  UserModerationActionType,
  VideoStatus,
  WorkerStatus,
  WorkerType,
} from '@/lib/enum-labels'

export interface AdminUserResponse {
  id: string
  email: string
  username: string
  display_name: string
  bio: string | null
  avatar_url: string | null
  role: UserRole
  is_active: boolean
  is_email_verified: boolean
  created_at: string
  updated_at: string
  deleted_at: string | null
}

export interface AdminUserActivityStats {
  videos_by_status: Record<VideoStatus, number>
  deleted_videos: number
  video_views: number
  video_likes_received: number
  video_comments_received: number
  comments_written: number
  video_likes_given: number
  bookmarks: number
  followers: number
  following: number
  reports_submitted: number
  video_reports_received: number
  comment_reports_received: number
  appeals_submitted: number
  moderation_actions: number
}

export interface AdminUserModerationAction {
  id: string
  action_type: UserModerationActionType
  reason: string
  video_id: string | null
  comment_id: string | null
  expires_at: string | null
  created_at: string
  moderator_username: string | null
}

export interface AdminUserDetailsResponse {
  user: AdminUserResponse
  activity: AdminUserActivityStats
  moderation_actions: AdminUserModerationAction[]
  moderation_actions_total: number
  page: number
  page_size: number
  total_pages: number
}

export interface AdminUserUpdatePayload {
  role?: AdminAssignableRole
  is_active?: boolean
}

export interface AdminJobResponse {
  id: string
  video_id: string
  job_name: JobName
  status: JobStatus
  error_message: string | null
  retry_count: number
  created_at: string
  started_at: string | null
  completed_at: string | null
}

export interface AdminJobDetailResponse extends AdminJobResponse {
  video: {
    id: string
    owner_id: string
    status: VideoStatus
    caption: string | null
    created_at: string
    updated_at: string
    deleted_at: string | null
  }
  ai_moderation: {
    category: AIModerationCategory
    status: AIModerationStatus
    model_version: string
    review_threshold: number | string
    block_threshold: number | string
    max_score: number | string | null
    created_at: string
  } | null
}

export interface AdminJobBulkRetryPayload {
  job_name?: JobName
}

export interface AdminJobBulkRetryResponse {
  message: string
  retried_count: number
  retried_video_count: number
  job_ids: string[]
}

export interface ModeratorActivityStats {
  moderator_id: string
  moderator_username: string
  total_actions: number
  claimed_videos: number
  released_videos: number
  approved_videos: number
  rejected_videos: number
  removed_comments: number
  resolved_reports: number
  dismissed_reports: number
  approved_appeals: number
  rejected_appeals: number
  warnings_sent: number
  suspensions_issued: number
}

export interface AdminDashboardStatsResponse {
  total_users: number
  active_users: number
  total_videos: number
  published_videos: number
  pending_review_videos: number
  open_video_reports: number
  open_comment_reports: number
  open_appeals: number
  moderators: ModeratorActivityStats[]
}

export type AdminAnalyticsPeriod = 'day' | 'week' | 'month' | 'year'

export interface AdminAnalyticsSeriesPoint {
  period_start: string
  videos_created: number
  videos_published: number
  users_registered: number
  active_viewers: number
  views: number
  qualified_views: number
  likes: number
  comments: number
  follows: number
  ai_allow: number
  ai_review: number
  ai_block: number
  ai_failed: number
  moderator_approved: number
  moderator_rejected: number
}

export interface AdminAnalyticsResponse {
  period: AdminAnalyticsPeriod
  from_date: string
  to_date: string
  series: AdminAnalyticsSeriesPoint[]
  totals: AdminAnalyticsSeriesPoint
  average_videos_per_active_user: number
  top_labels: { id: string; name: string; score: number }[]
  top_videos: { id: string; caption: string | null; score: number }[]
  top_users_by_followers: {
    id: string
    username: string
    display_name: string
    value: number
  }[]
  top_users_by_interactions: {
    id: string
    username: string
    display_name: string
    value: number
  }[]
  system_health: {
    online_workers: number
    total_workers: number
    pending_jobs: number
    running_jobs: number
    failed_jobs: number
    published_videos_without_embeddings: number
    embedding_coverage_percent: number
  }
}

export interface AuditLogResponse {
  id: string
  actor_id: string
  actor_role: UserRole
  actor_username: string
  action: AuditAction
  target_type: AuditTargetType
  target_id: string
  details: Record<string, unknown> | null
  created_at: string
}

export interface AdminWorkerNodeResponse {
  id: string
  instance_id: string
  worker_type: WorkerType
  hostname: string
  pid: number
  queue_name: string
  status: WorkerStatus
  is_online: boolean
  active_jobs_count: number
  max_jobs: number
  processed_jobs_count: number
  current_job_id: string | null
  started_at: string
  last_heartbeat_at: string
}

export interface AdminWorkerTypeSummaryResponse {
  worker_type: WorkerType
  online_count: number
  busy_count: number
  idle_count: number
  offline_count: number
}

export interface AdminWorkerListResponse {
  heartbeat_interval_seconds: number
  heartbeat_timeout_seconds: number
  total_online: number
  busy_count: number
  idle_count: number
  offline_count: number
  by_type: AdminWorkerTypeSummaryResponse[]
  items: AdminWorkerNodeResponse[]
}
