import { apiDelete, apiGet, apiPatch, apiPost, apiPut } from '@/lib/api-client'
import type { MessageResponse, PaginatedResponse, PaginationParams } from '@/lib/types'
import type { VideoViolationType } from '@/lib/enum-labels'
import type { VideoCommentResponse } from './types'

export const commentsApi = {
  listByVideo(videoId: string, params: PaginationParams = {}) {
    return apiGet<PaginatedResponse<VideoCommentResponse>>(`/videos/${videoId}/comments`, params)
  },
  listReplies(commentId: string, params: PaginationParams = {}) {
    return apiGet<PaginatedResponse<VideoCommentResponse>>(`/comments/${commentId}/replies`, params)
  },
  create(videoId: string, payload: { content: string; parent_id?: string | null }) {
    return apiPost<VideoCommentResponse, { content: string; parent_id?: string | null }>(
      `/videos/${videoId}/comments`,
      payload,
    )
  },
  update(commentId: string, content: string) {
    return apiPatch<VideoCommentResponse, { content: string }>(`/comments/${commentId}`, { content })
  },
  remove(commentId: string) {
    return apiDelete<MessageResponse>(`/comments/${commentId}`)
  },
  like(commentId: string) {
    return apiPut<MessageResponse>(`/comments/${commentId}/like`)
  },
  unlike(commentId: string) {
    return apiDelete<MessageResponse>(`/comments/${commentId}/like`)
  },
  report(commentId: string, payload: { violation_type: VideoViolationType; detail?: string }) {
    return apiPost<unknown, { violation_type: VideoViolationType; detail?: string }>(
      `/comments/${commentId}/reports`,
      payload,
    )
  },
}
