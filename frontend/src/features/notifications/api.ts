import { apiDelete, apiGet, apiPatch } from '@/lib/api-client'
import type { PaginationParams } from '@/lib/types'
import type { NotificationCategory } from '@/lib/enum-labels'
import type {
  NotificationListResponse,
  NotificationMessageResponse,
  NotificationResponse,
  NotificationUnreadStatusResponse,
} from './types'

export const notificationsApi = {
  getUnreadStatus(sinceVersion?: number) {
    return apiGet<NotificationUnreadStatusResponse>('/notifications/unread-status', {
      since_version: sinceVersion,
    })
  },
  list(
    params: PaginationParams & {
      is_read?: boolean
      category?: NotificationCategory
    },
  ) {
    return apiGet<NotificationListResponse>('/notifications/', params)
  },
  markRead(notificationId: string) {
    return apiPatch<NotificationResponse>(`/notifications/${notificationId}/read`)
  },
  markAllRead() {
    return apiPatch<NotificationMessageResponse>('/notifications/read-all')
  },
  remove(notificationId: string) {
    return apiDelete<NotificationMessageResponse>(`/notifications/${notificationId}`)
  },
}
