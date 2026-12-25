import { apiDelete, apiGet, apiPatch, apiPost } from '@/lib/api-client'
import type { MessageResponse, PaginatedResponse, PaginationParams } from '@/lib/types'
import type {
  AppealDecisionStatus,
  AppealStatus,
  ModerationStatus,
  ReportResolutionStatus,
  ReportStatus,
  VideoViolationType,
  VideoVisibility,
} from '@/lib/enum-labels'
import type {
  ModerationAIResultResponse,
  ModerationAppealResponse,
  ModerationBulkReportUpdateResponse,
  ModerationCommentResponse,
  ModerationReportedVideoItemResponse,
  ModerationReportResponse,
  ModerationReviewResponse,
  ModerationVideoResponse,
  UserModerationActionResponse,
  UserModerationHistoryResponse,
} from './types'

export const modKeys = {
  all: ['moderation'] as const,
  videos: (params: Record<string, unknown>) => ['moderation', 'videos', params] as const,
  videoDetail: (videoId: string) => ['moderation', 'video', videoId] as const,
  reviews: (videoId: string) => ['moderation', 'reviews', videoId] as const,
  aiModerations: (videoId: string) => ['moderation', 'ai-moderations', videoId] as const,
  comments: (params: Record<string, unknown>) => ['moderation', 'comments', params] as const,
  reports: (params: Record<string, unknown>) => ['moderation', 'reports', params] as const,
  groupedReports: (params: Record<string, unknown>) => ['moderation', 'reports', 'grouped', params] as const,
  appeals: (params: Record<string, unknown>) => ['moderation', 'appeals', params] as const,
  userHistory: (userId: string, page: number) => ['moderation', 'users', userId, page] as const,
}

export const moderationApi = {
  listVideos(
    params: PaginationParams & { search?: string; is_claimed?: boolean; visibility?: VideoVisibility },
  ) {
    return apiGet<PaginatedResponse<ModerationVideoResponse>>('/mod/videos', params)
  },
  getVideo(videoId: string) {
    return apiGet<ModerationVideoResponse>(`/mod/videos/${videoId}`)
  },
  claimVideo(videoId: string) {
    return apiPost<ModerationVideoResponse>(`/mod/videos/${videoId}/claim`)
  },
  releaseVideo(videoId: string) {
    return apiPost<ModerationVideoResponse>(`/mod/videos/${videoId}/release`)
  },
  getAIModerations(videoId: string) {
    return apiGet<ModerationAIResultResponse[]>(`/mod/videos/${videoId}/ai-moderations`)
  },
  getReviews(videoId: string, params: PaginationParams = {}) {
    return apiGet<PaginatedResponse<ModerationReviewResponse>>(
      `/mod/videos/${videoId}/moderation-reviews`,
      params,
    )
  },
  createReview(videoId: string, payload: { status: ModerationStatus; reject_reason?: string }) {
    return apiPost<ModerationReviewResponse, { status: ModerationStatus; reject_reason?: string }>(
      `/mod/videos/${videoId}/moderation-reviews`,
      payload,
    )
  },
  listComments(
    params: PaginationParams & {
      search?: string
      status?: ReportStatus
      violation_type?: VideoViolationType
    },
  ) {
    return apiGet<PaginatedResponse<ModerationCommentResponse>>('/mod/comments', params)
  },
  deleteComment(commentId: string) {
    return apiDelete<MessageResponse>(`/mod/comments/${commentId}`)
  },
  listReports(params: PaginationParams & { status?: ReportStatus; violation_type?: VideoViolationType }) {
    return apiGet<PaginatedResponse<ModerationReportResponse>>('/mod/reports', params)
  },
  listGroupedReports(
    params: PaginationParams & { status?: ReportStatus; violation_type?: VideoViolationType },
  ) {
    return apiGet<PaginatedResponse<ModerationReportedVideoItemResponse>>('/mod/reports/videos', params)
  },
  updateReport(reportId: string, status: ReportResolutionStatus) {
    return apiPatch<ModerationReportResponse, { status: ReportResolutionStatus }>(
      `/mod/reports/${reportId}`,
      { status },
    )
  },
  updateVideoReports(videoId: string, status: ReportResolutionStatus) {
    return apiPatch<ModerationBulkReportUpdateResponse, { status: ReportResolutionStatus }>(
      `/mod/reports/videos/${videoId}`,
      { status },
    )
  },
  listAppeals(params: PaginationParams & { status?: AppealStatus }) {
    return apiGet<PaginatedResponse<ModerationAppealResponse>>('/mod/appeals', params)
  },
  updateAppeal(
    appealId: string,
    payload: { status: AppealDecisionStatus; decision_reason?: string },
  ) {
    return apiPatch<ModerationAppealResponse, { status: AppealDecisionStatus; decision_reason?: string }>(
      `/mod/appeals/${appealId}`,
      payload,
    )
  },
  getUserHistory(userId: string, params: PaginationParams = {}) {
    return apiGet<UserModerationHistoryResponse>(`/mod/users/${userId}`, params)
  },
  warnUser(userId: string, payload: { reason: string; video_id?: string; comment_id?: string }) {
    return apiPost<UserModerationActionResponse, { reason: string; video_id?: string; comment_id?: string }>(
      `/mod/users/${userId}/warnings`,
      payload,
    )
  },
  suspendUser(
    userId: string,
    payload: { reason: string; duration_days: number; video_id?: string; comment_id?: string },
  ) {
    return apiPost<
      UserModerationActionResponse,
      { reason: string; duration_days: number; video_id?: string; comment_id?: string }
    >(`/mod/users/${userId}/suspend`, payload)
  },
}
