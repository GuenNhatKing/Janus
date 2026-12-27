import { apiDelete, apiGet, apiPatch, apiPost, apiPut, uploadToPresignedUrl } from '@/lib/api-client'
import type { PaginatedResponse, PaginationParams } from '@/lib/types'
import type { VideoStatus, VideoVisibility } from '@/lib/enum-labels'
import type { UserResponse } from '@/features/auth/types'
import type { VideoAppealResponse, VideoReportResponse, VideoResponse } from '@/features/videos/types'
import type {
  AvatarUploadResponse,
  FollowListParams,
  UserPublicResponse,
  UserUpdatePayload,
} from './types'

export const usersApi = {
  list(params: PaginationParams & { search?: string }) {
    return apiGet<PaginatedResponse<UserPublicResponse>>('/users/', params)
  },
  getPublic(userId: string) {
    return apiGet<UserPublicResponse>(`/users/${userId}`)
  },
  updateMe(payload: UserUpdatePayload) {
    return apiPatch<UserResponse, UserUpdatePayload>('/users/me', payload)
  },
  async uploadAvatar(file: File, onProgress?: (percent: number) => void): Promise<UserResponse> {
    const mimeType = file.type as 'image/jpeg' | 'image/png' | 'image/webp'
    const { upload_url } = await apiPost<AvatarUploadResponse, { mime_type: string }>(
      '/users/me/avatar/upload-url',
      { mime_type: mimeType },
    )
    await uploadToPresignedUrl(upload_url, file, mimeType, onProgress)
    return apiPost<UserResponse, { mime_type: string }>('/users/me/avatar/complete-upload', {
      mime_type: mimeType,
    })
  },
  getUserVideos(
    userId: string,
    params: PaginationParams & { search?: string; status?: VideoStatus; visibility?: VideoVisibility },
  ) {
    return apiGet<PaginatedResponse<VideoResponse>>(`/users/${userId}/videos`, params)
  },
  getLikedVideos(params: PaginationParams) {
    return apiGet<PaginatedResponse<VideoResponse>>('/users/me/liked-videos', params)
  },
  getBookmarks(params: PaginationParams) {
    return apiGet<PaginatedResponse<VideoResponse>>('/users/me/bookmarks', params)
  },
  getMyReports(params: PaginationParams) {
    return apiGet<PaginatedResponse<VideoReportResponse>>('/users/me/reports', params)
  },
  getMyAppeals(params: PaginationParams & { video_id?: string }) {
    return apiGet<PaginatedResponse<VideoAppealResponse>>('/users/me/appeals', params)
  },
  getFollowers(userId: string, params: FollowListParams) {
    return apiGet<PaginatedResponse<UserPublicResponse>>(`/users/${userId}/followers`, params)
  },
  getFollowings(userId: string, params: FollowListParams) {
    return apiGet<PaginatedResponse<UserPublicResponse>>(`/users/${userId}/followings`, params)
  },
  follow(userId: string, sourceVideoId?: string) {
    return apiPut<void, { source_video_id?: string } | undefined>(
      `/users/${userId}/follow`,
      sourceVideoId ? { source_video_id: sourceVideoId } : undefined,
    )
  },
  unfollow(userId: string) {
    return apiDelete<void>(`/users/${userId}/follow`)
  },
}
