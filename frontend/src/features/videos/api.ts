import { apiDelete, apiGet, apiPatch, apiPost, apiPut, uploadToPresignedUrl } from '@/lib/api-client'
import type { MessageResponse, PaginatedResponse, PaginationParams } from '@/lib/types'
import type { VideoStatus, VideoViolationType, VideoVisibility } from '@/lib/enum-labels'
import type { LabelResponse } from '@/features/labels/types'
import type {
  ThumbnailMimeType,
  ThumbnailUploadPayload,
  ThumbnailUploadResponse,
  VideoAIModerationResponse,
  VideoAppealResponse,
  VideoCreatePayload,
  VideoFeedResponse,
  VideoPlaybackResponse,
  VideoReportResponse,
  VideoResponse,
  VideoUpdatePayload,
  VideoUploadCompleteResponse,
  VideoUploadResponse,
  VideoViewPayload,
  VideoViewResponse,
} from './types'

export const videosApi = {
  getFeed(limit = 10) {
    return apiGet<VideoFeedResponse>('/videos/feed', { limit })
  },
  list(
    params: PaginationParams & {
      search?: string
      search_mode?: 'keyword' | 'hybrid'
      status?: VideoStatus
      visibility?: VideoVisibility
      owner_id?: string
    },
  ) {
    return apiGet<PaginatedResponse<VideoResponse>>('/videos/', params)
  },
  getById(videoId: string) {
    return apiGet<VideoResponse>(`/videos/${videoId}`)
  },
  getPlayback(videoId: string) {
    return apiGet<VideoPlaybackResponse>(`/videos/${videoId}/playback`)
  },
  getAIModerations(videoId: string) {
    return apiGet<VideoAIModerationResponse[]>(`/videos/${videoId}/ai-moderations`)
  },
  create(payload: VideoCreatePayload) {
    return apiPost<VideoUploadResponse, VideoCreatePayload>('/videos/', payload)
  },
  renewUploadUrl(videoId: string) {
    return apiPost<VideoUploadResponse>(`/videos/${videoId}/upload-url`)
  },
  completeUpload(videoId: string) {
    return apiPost<VideoUploadCompleteResponse>(`/videos/${videoId}/complete-upload`)
  },
  update(videoId: string, payload: VideoUpdatePayload) {
    return apiPatch<VideoResponse, VideoUpdatePayload>(`/videos/${videoId}`, payload)
  },
  remove(videoId: string) {
    return apiDelete<MessageResponse>(`/videos/${videoId}`)
  },
  getLabels(videoId: string) {
    return apiGet<{ video_id: string; labels: LabelResponse[] }>(`/videos/${videoId}/labels`)
  },
  updateLabels(videoId: string, labelIds: string[]) {
    return apiPut<{ video_id: string; labels: LabelResponse[] }, { label_ids: string[] }>(
      `/videos/${videoId}/labels`,
      { label_ids: labelIds },
    )
  },
  async uploadThumbnail(videoId: string, file: File, onProgress?: (percent: number) => void): Promise<VideoResponse> {
    const mimeType: ThumbnailMimeType =
      file.type === 'image/png' || file.type === 'image/webp' ? file.type : 'image/jpeg'
    const { upload_url, thumbnail_path } = await apiPost<
      ThumbnailUploadResponse,
      ThumbnailUploadPayload
    >(`/videos/${videoId}/thumbnail/upload-url`, { mime_type: mimeType })
    await uploadToPresignedUrl(upload_url, file, mimeType, onProgress)
    return videosApi.update(videoId, { thumbnail_path })
  },
  trackView(videoId: string, payload: VideoViewPayload) {
    return apiPost<VideoViewResponse, VideoViewPayload>(`/videos/${videoId}/view`, payload)
  },
  like(videoId: string) {
    return apiPut<MessageResponse>(`/videos/${videoId}/like`)
  },
  unlike(videoId: string) {
    return apiDelete<MessageResponse>(`/videos/${videoId}/like`)
  },
  bookmark(videoId: string) {
    return apiPut<MessageResponse>(`/videos/${videoId}/bookmark`)
  },
  unbookmark(videoId: string) {
    return apiDelete<MessageResponse>(`/videos/${videoId}/bookmark`)
  },
  report(videoId: string, payload: { violation_type: VideoViolationType; detail?: string }) {
    return apiPost<VideoReportResponse, { violation_type: VideoViolationType; detail?: string }>(
      `/videos/${videoId}/reports`,
      payload,
    )
  },
  appeal(videoId: string, detail: string) {
    return apiPost<VideoAppealResponse, { detail: string }>(`/videos/${videoId}/appeals`, { detail })
  },
}
