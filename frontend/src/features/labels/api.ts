import { apiGet } from '@/lib/api-client'
import type { PaginatedResponse, PaginationParams } from '@/lib/types'
import type { VideoResponse } from '@/features/videos/types'
import type { LabelResponse } from './types'

export const labelsApi = {
  list(params: PaginationParams & { search?: string } = {}) {
    return apiGet<PaginatedResponse<LabelResponse>>('/labels/', params)
  },
  getBySlug(slug: string) {
    return apiGet<LabelResponse>(`/labels/${slug}`)
  },
  getVideos(slug: string, params: PaginationParams = {}) {
    return apiGet<PaginatedResponse<VideoResponse>>(`/labels/${slug}/videos`, params)
  },
}
