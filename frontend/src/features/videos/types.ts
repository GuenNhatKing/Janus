import type {
  AIModerationCategory,
  AIModerationStatus,
  AppealStatus,
  ReportStatus,
  VideoStatus,
  VideoViolationType,
  VideoVisibility,
} from '@/lib/enum-labels'
import type { LabelResponse } from '@/features/labels/types'

export interface VideoResponse {
  id: string
  owner_id: string
  thumbnail_url: string | null
  hls_master_path: string | null
  mime_type: string
  size_bytes: number | null
  video_duration_ms: number | null
  width: number | null
  height: number | null
  caption: string | null
  description: string | null
  visibility: VideoVisibility
  allow_comments: boolean
  status: VideoStatus
  view_count: number
  like_count: number
  comment_count: number
  published_at: string | null
  created_at: string
  updated_at: string
}

export interface VideoFeedOwner {
  id: string
  username: string
  display_name: string
  avatar_url: string | null
}

export interface VideoFeedItem extends VideoResponse {
  owner: VideoFeedOwner
  labels: LabelResponse[]
  playback_url: string
  playback_expires_in: number
}

export interface VideoFeedResponse {
  items: VideoFeedItem[]
}

export interface VideoUploadResponse {
  video_id: string
  upload_url: string
  storage_path: string
  expires_in: number
}

export interface VideoUploadCompleteResponse {
  message: string
  video_status: VideoStatus
}

export interface VideoPlaybackResponse {
  playback_url: string
  expires_in: number
}

export type ThumbnailMimeType = 'image/jpeg' | 'image/png' | 'image/webp'

export interface ThumbnailUploadPayload {
  mime_type?: ThumbnailMimeType
}

export interface ThumbnailUploadResponse {
  upload_url: string
  thumbnail_path: string
  expires_in: number
}

export interface VideoReportResponse {
  id: string
  video_id: string
  violation_type: VideoViolationType
  detail: string | null
  status: ReportStatus
  created_at: string
}

export interface VideoAppealResponse {
  id: string
  video_id: string
  detail: string
  status: AppealStatus
  created_at: string
}

export interface VideoCreatePayload {
  mime_type?: 'video/mp4'
  caption?: string | null
  description?: string | null
  visibility?: VideoVisibility
  allow_comments?: boolean
}

export interface VideoUpdatePayload {
  caption?: string | null
  description?: string | null
  visibility?: VideoVisibility
  allow_comments?: boolean
  thumbnail_path?: string | null
}

export interface VideoViewPayload {
  event_id: string
  watch_time: number
  replay_count: number
}

export interface VideoViewResponse {
  accepted: boolean
  qualified_view: boolean
}

export interface VideoAIEvidenceResponse {
  id: string
  start_time_ms: number
  end_time_ms: number
  max_score: number | string
}

export interface VideoAIModerationResponse {
  id: string
  category: AIModerationCategory
  status: AIModerationStatus
  max_score: number | string | null
  created_at: string
  evidences: VideoAIEvidenceResponse[]
}
