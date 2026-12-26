import { createFileRoute, useNavigate } from '@tanstack/react-router'
import { Bell, CheckCheck } from 'lucide-react'
import { z } from 'zod'
import { getErrorMessage } from '@/lib/api-error'
import {
  NOTIFICATION_CATEGORY_LABEL,
  NotificationCategory,
  NotificationType,
} from '@/lib/enum-labels'
import { pageParamSchema } from '@/lib/schemas'
import {
  useDeleteNotification,
  useMarkAllNotificationsRead,
  useMarkNotificationRead,
  useNotificationsList,
} from '@/features/notifications/hooks'
import { NotificationItem } from '@/features/notifications/components/NotificationItem'
import type { NotificationResponse } from '@/features/notifications/types'
import {
  AlertBanner,
  Button,
  Card,
  CardBody,
  EmptyState,
  PageLoader,
  Pagination,
  Select,
  Tabs,
  useToast,
} from '@/components/ui'

const searchSchema = z.object({
  tab: z.enum(['all', 'unread']).optional(),
  category: z
    .enum([
      NotificationCategory.VIDEO_STATUS,
      NotificationCategory.IMAGE_MODERATION,
      NotificationCategory.APPEAL,
      NotificationCategory.MODERATION_AND_VIOLATION,
      NotificationCategory.SOCIAL,
    ])
    .optional(),
  page: pageParamSchema.optional(),
})

export const Route = createFileRoute('/_app/_protected/notifications')({
  validateSearch: (search) => searchSchema.parse(search),
  component: NotificationsPage,
})

function NotificationsPage() {
  const { tab = 'all', category, page = 1 } = Route.useSearch()
  const navigate = useNavigate()
  const toast = useToast()

  const query = useNotificationsList({
    page,
    page_size: 20,
    is_read: tab === 'unread' ? false : undefined,
    category,
  })
  const markReadMutation = useMarkNotificationRead()
  const markAllMutation = useMarkAllNotificationsRead()
  const deleteMutation = useDeleteNotification()

  const unreadCount = query.data?.unread_count ?? 0

  function updateSearch(patch: {
    tab?: 'all' | 'unread'
    category?: NotificationCategory | undefined
    page?: number
  }): void {
    void navigate({
      to: '/notifications',
      search: {
        tab: patch.tab ?? tab,
        category: 'category' in patch ? patch.category : category,
        page: patch.page ?? 1,
      },
      replace: true,
    })
  }

  function handleNavigateTarget(notification: NotificationResponse): void {
    if (!notification.is_read) {
      markReadMutation.mutate(notification.id)
    }

    if (
      notification.type === NotificationType.NEW_FOLLOWER &&
      notification.actor?.id
    ) {
      void navigate({ to: '/users/$userId', params: { userId: notification.actor.id } })
      return
    }

    if (
      notification.type === NotificationType.AVATAR_APPROVED ||
      notification.type === NotificationType.AVATAR_REJECTED
    ) {
      void navigate({ to: '/profile' })
      return
    }

    if (
      (notification.type === NotificationType.THUMBNAIL_APPROVED ||
        notification.type === NotificationType.THUMBNAIL_REJECTED ||
        notification.type === NotificationType.VIDEO_PENDING_REVIEW ||
        notification.type === NotificationType.VIDEO_REJECTED ||
        notification.type === NotificationType.VIDEO_FAILED ||
        notification.type === NotificationType.APPEAL_REJECTED) &&
      notification.video_id
    ) {
      void navigate({
        to: '/videos/$videoId/edit',
        params: { videoId: notification.video_id },
      })
      return
    }

    if (notification.video_id) {
      const isCommentEvent =
        notification.type === NotificationType.VIDEO_COMMENTED ||
        notification.type === NotificationType.COMMENT_REPLIED ||
        notification.type === NotificationType.COMMENT_LIKED
      void navigate({
        to: '/',
        search: {
          view: 'video',
          videoId: notification.video_id,
          panel: isCommentEvent ? 'comments' : undefined,
        },
      })
      return
    }

    if (notification.type === NotificationType.VIDEO_DELETED) {
      void navigate({ to: '/profile' })
    }
  }

  function handleMarkAllRead(): void {
    markAllMutation.mutate(undefined, {
      onSuccess: () => toast.success('Đã đánh dấu tất cả thông báo là đã đọc.'),
      onError: (err) => toast.error(getErrorMessage(err, 'Không thể cập nhật thông báo.')),
    })
  }

  function handleDelete(notificationId: string): void {
    deleteMutation.mutate(notificationId, {
      onSuccess: () => toast.success('Đã xóa thông báo.'),
      onError: (err) => toast.error(getErrorMessage(err, 'Không thể xóa thông báo.')),
    })
  }

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 px-4 py-6 lg:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-primary">Thông báo</h1>
          <p className="mt-1 text-sm text-secondary">
            Theo dõi trạng thái video, ảnh tải lên, khiếu nại, cảnh báo và tương tác mới.
          </p>
        </div>
        <Button
          variant="secondary"
          size="sm"
          disabled={unreadCount === 0}
          isLoading={markAllMutation.isPending}
          leftIcon={<CheckCheck className="size-4" />}
          onClick={handleMarkAllRead}
        >
          Đánh dấu tất cả đã đọc
        </Button>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <Tabs
          value={tab}
          onChange={(nextTab) => updateSearch({ tab: nextTab as 'all' | 'unread', page: 1 })}
          items={[
            { id: 'all', label: 'Tất cả' },
            { id: 'unread', label: 'Chưa đọc', count: unreadCount },
          ]}
        />
        <div className="w-full sm:w-52">
          <Select
            aria-label="Lọc theo phân loại thông báo"
            value={category ?? ''}
            onChange={(event) => {
              const value = event.target.value
              updateSearch({
                category: value ? (value as NotificationCategory) : undefined,
                page: 1,
              })
            }}
          >
            <option value="">Tất cả phân loại</option>
            {Object.values(NotificationCategory).map((item) => (
              <option key={item} value={item}>
                {NOTIFICATION_CATEGORY_LABEL[item]}
              </option>
            ))}
          </Select>
        </div>
      </div>

      {query.isLoading ? (
        <PageLoader label="Đang tải thông báo…" />
      ) : query.isError ? (
        <AlertBanner>{getErrorMessage(query.error, 'Không thể tải danh sách thông báo.')}</AlertBanner>
      ) : !query.data || query.data.items.length === 0 ? (
        <Card>
          <CardBody>
            <EmptyState
              icon={<Bell className="size-6" />}
              title={tab === 'unread' ? 'Bạn đã đọc hết thông báo' : 'Chưa có thông báo nào'}
              description="Các cập nhật về video, ảnh tải lên, khiếu nại và tương tác sẽ xuất hiện tại đây."
            />
          </CardBody>
        </Card>
      ) : (
        <div className="space-y-3">
          {query.data.items.map((item) => (
            <NotificationItem
              key={item.id}
              notification={item}
              deleting={deleteMutation.isPending}
              onSelect={handleNavigateTarget}
              onDelete={handleDelete}
            />
          ))}

          {query.data.total_pages > 1 && (
            <div className="pt-2">
              <Pagination
                page={query.data.page}
                totalPages={query.data.total_pages}
                onPageChange={(nextPage) => updateSearch({ page: nextPage })}
              />
            </div>
          )}
        </div>
      )}
    </div>
  )
}
