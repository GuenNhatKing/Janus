import type {
  AIModerationCategory,
  AIModerationStatus,
  AppealStatus,
  ModerationStatus,
  ReportStatus,
  UserModerationActionType,
  UserRole,
  VideoStatus,
  VideoViolationType,
  VideoVisibility,
} from '@/lib/enum-labels'
import type { VideoResponse } from '@/features/videos/types'

export interface ModerationUserResponse {
  id: string
  username: string
  display_name: string
  avatar_url: string | null
}

export interface ModerationVideoResponse extends VideoResponse {
  owner: ModerationUserResponse
  claimed_by: ModerationUserResponse | null
  claimed_at: string | null
}

export interface ModerationReviewResponse {
  id: string
  video_id: string
  moderator_id: string | null
  moderator: ModerationUserResponse | null
  status: ModerationStatus
  reject_reason: string | null
  created_at: string
}

export interface ModerationAIEvidenceResponse {
  id: string
  start_time_ms: number
  end_time_ms: number
  max_score: number | string
}

export interface ModerationAIResultResponse {
  id: string
  category: AIModerationCategory
  status: AIModerationStatus
  model_version: string
  max_score: number | string | null
  review_threshold: number | string
  block_threshold: number | string
  created_at: string
  evidences: ModerationAIEvidenceResponse[]
}

export interface ModerationVideoInfoResponse {
  id: string
  owner_id: string
  owner: ModerationUserResponse
  caption: string | null
  status: VideoStatus
  visibility: VideoVisibility
  thumbnail_url: string | null
}

export interface ModerationReportResponse {
  id: string
  video_id: string
  reporter_id: string | null
  reporter: ModerationUserResponse | null
  violation_type: VideoViolationType
  detail: string | null
  status: ReportStatus
  created_at: string
  video: ModerationVideoInfoResponse
}

export interface ModerationVideoReportItemResponse {
  id: string
  video_id: string
  reporter_id: string | null
  reporter: ModerationUserResponse | null
  violation_type: VideoViolationType
  detail: string | null
  status: ReportStatus
  created_at: string
}

export interface ModerationReportedVideoItemResponse {
  video: ModerationVideoResponse
  report_count: number
  latest_reported_at: string
  reports: ModerationVideoReportItemResponse[]
}

export interface ModerationBulkReportUpdateResponse {
  video_id: string
  status: ReportStatus
  updated_count: number
  video_status: VideoStatus
}

export interface ModerationAppealResponse {
  id: string
  video_id: string
  appellant_id: string
  appellant: ModerationUserResponse
  moderator_id: string | null
  moderator: ModerationUserResponse | null
  detail: string
  status: AppealStatus
  decision_reason: string | null
  created_at: string
  decided_at: string | null
  video: ModerationVideoInfoResponse
}

export interface ModerationCommentResponse {
  id: string
  video_id: string
  author_id: string
  parent_id: string | null
  content: string
  like_count: number
  reply_count: number
  created_at: string
  updated_at: string
  deleted_at: string | null
  author: ModerationUserResponse
  video: { id: string; owner_id: string; caption: string | null }
  reports: Array<{
    id: string
    reporter_id: string | null
    reporter: ModerationUserResponse | null
    violation_type: VideoViolationType
    detail: string | null
    status: ReportStatus
    created_at: string
  }>
}

export interface UserModerationActionResponse {
  id: string
  user_id: string
  moderator_id: string | null
  moderator: ModerationUserResponse | null
  action_type: UserModerationActionType
  reason: string
  video_id: string | null
  comment_id: string | null
  expires_at: string | null
  created_at: string
}

export interface UserModerationHistoryResponse {
  user: {
    id: string
    email: string
    username: string
    display_name: string
    avatar_url: string | null
    role: UserRole
  }
  items: UserModerationActionResponse[]
  total: number
  page: number
  page_size: number
  total_pages: number
}
