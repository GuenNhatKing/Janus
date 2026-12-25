import type { NotificationCategory, NotificationType } from '@/lib/enum-labels'

export interface NotificationActorResponse {
  id: string
  username: string
  display_name: string
  avatar_url: string | null
}

export interface NotificationResponse {
  id: string
  category: NotificationCategory
  type: NotificationType
  title: string
  message: string
  actor_count: number
  actor: NotificationActorResponse | null
  video_id: string | null
  comment_id: string | null
  appeal_id: string | null
  payload: Record<string, unknown> | null
  is_read: boolean
  read_at: string | null
  created_at: string
  updated_at: string
}

export interface NotificationListResponse {
  items: NotificationResponse[]
  total: number
  page: number
  page_size: number
  total_pages: number
  unread_count: number
}

export interface NotificationUnreadStatusResponse {
  unread_count: number
  version: number
  has_changes: boolean
}

export interface NotificationMessageResponse {
  message: string
  unread_count: number
}
