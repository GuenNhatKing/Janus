import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef } from 'react'
import type { NotificationCategory } from '@/lib/enum-labels'
import { notificationsApi } from './api'

export const notificationKeys = {
  all: ['notifications'] as const,
  unreadStatus: () => [...notificationKeys.all, 'unread-status'] as const,
  lists: () => [...notificationKeys.all, 'list'] as const,
  list: (params: {
    page: number
    page_size: number
    is_read?: boolean
    category?: NotificationCategory
  }) => [...notificationKeys.lists(), params] as const,
}

const POLL_INTERVAL_MS = 20_000

export function useNotificationUnreadPolling(enabled: boolean) {
  const queryClient = useQueryClient()
  const lastVersionRef = useRef<number | undefined>(undefined)

  return useQuery({
    queryKey: notificationKeys.unreadStatus(),
    enabled,
    refetchInterval: enabled ? POLL_INTERVAL_MS : false,
    refetchOnWindowFocus: true,
    queryFn: async () => {
      const previousVersion = lastVersionRef.current
      const status = await notificationsApi.getUnreadStatus(previousVersion)
      if (previousVersion !== undefined && status.has_changes) {
        void queryClient.invalidateQueries({ queryKey: notificationKeys.lists() })
      }
      lastVersionRef.current = status.version
      return status
    },
  })
}

export function useNotificationsList(params: {
  page: number
  page_size: number
  is_read?: boolean
  category?: NotificationCategory
}) {
  return useQuery({
    queryKey: notificationKeys.list(params),
    queryFn: () => notificationsApi.list(params),
  })
}

export function useMarkNotificationRead() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (notificationId: string) => notificationsApi.markRead(notificationId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: notificationKeys.all })
    },
  })
}

export function useMarkAllNotificationsRead() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => notificationsApi.markAllRead(),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: notificationKeys.all })
    },
  })
}

export function useDeleteNotification() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (notificationId: string) => notificationsApi.remove(notificationId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: notificationKeys.all })
    },
  })
}
