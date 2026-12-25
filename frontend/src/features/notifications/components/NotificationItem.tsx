import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  Clock,
  Heart,
  Image as ImageIcon,
  MessageSquare,
  Scale,
  Trash2,
  UserPlus,
  XCircle,
} from 'lucide-react'
import { cn } from '@/lib/cn'
import {
  NOTIFICATION_CATEGORY_META,
  NotificationType,
} from '@/lib/enum-labels'
import { formatRelativeTime } from '@/lib/format'
import { Avatar } from '@/components/shared'
import { Badge, IconButton } from '@/components/ui'
import type { NotificationResponse } from '../types'

function getNotificationIconMeta(type: NotificationType) {
  switch (type) {
    case NotificationType.VIDEO_PUBLISHED:
    case NotificationType.APPEAL_APPROVED:
      return { icon: CheckCircle2, className: 'bg-success-soft text-success' }
    case NotificationType.VIDEO_PENDING_REVIEW:
      return { icon: Clock, className: 'bg-warning-soft text-warning' }
    case NotificationType.VIDEO_REJECTED:
    case NotificationType.APPEAL_REJECTED:
    case NotificationType.VIDEO_FAILED:
      return { icon: XCircle, className: 'bg-danger-soft text-danger' }
    case NotificationType.THUMBNAIL_APPROVED:
    case NotificationType.AVATAR_APPROVED:
      return { icon: ImageIcon, className: 'bg-success-soft text-success' }
    case NotificationType.THUMBNAIL_REJECTED:
    case NotificationType.AVATAR_REJECTED:
      return { icon: ImageIcon, className: 'bg-danger-soft text-danger' }
    case NotificationType.USER_WARNED:
      return { icon: AlertTriangle, className: 'bg-warning-soft text-warning' }
    case NotificationType.USER_SUSPENDED:
    case NotificationType.VIDEO_DELETED:
    case NotificationType.COMMENT_REMOVED:
      return { icon: Ban, className: 'bg-danger-soft text-danger' }
    case NotificationType.NEW_FOLLOWER:
      return { icon: UserPlus, className: 'bg-brand-soft text-brand' }
    case NotificationType.VIDEO_COMMENTED:
    case NotificationType.COMMENT_REPLIED:
      return { icon: MessageSquare, className: 'bg-info-soft text-info' }
    case NotificationType.VIDEO_LIKED:
    case NotificationType.COMMENT_LIKED:
      return { icon: Heart, className: 'bg-brand-soft text-brand' }
    default:
      return { icon: Scale, className: 'bg-surface-2 text-secondary' }
  }
}

export function NotificationItem({
  notification,
  onSelect,
  onDelete,
  deleting = false,
}: {
  notification: NotificationResponse
  onSelect: (notification: NotificationResponse) => void
  onDelete: (notificationId: string) => void
  deleting?: boolean
}) {
  const iconMeta = getNotificationIconMeta(notification.type)
  const Icon = iconMeta.icon
  const categoryMeta = NOTIFICATION_CATEGORY_META[notification.category]

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={() => onSelect(notification)}
      onKeyDown={(event) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault()
          onSelect(notification)
        }
      }}
      className={cn(
        'group flex cursor-pointer items-start gap-3.5 rounded-xl border p-4 transition-colors',
        notification.is_read
          ? 'border-border-subtle bg-surface-1 hover:bg-surface-2/70'
          : 'border-brand/30 bg-brand-soft/40 hover:bg-brand-soft/60',
      )}
    >
      <div className="relative shrink-0">
        {notification.actor ? (
          <Avatar
            src={notification.actor.avatar_url}
            name={notification.actor.display_name}
            size="md"
          />
        ) : (
          <div className={cn('grid size-10 place-items-center rounded-full', iconMeta.className)}>
            <Icon className="size-5" />
          </div>
        )}
        {notification.actor && notification.actor_count > 1 && (
          <span className="absolute -right-1 -bottom-1 inline-flex min-w-5 items-center justify-center rounded-full border border-subtle bg-brand px-1 text-[10px] font-bold text-white tabular-nums">
            +{notification.actor_count - 1}
          </span>
        )}
      </div>

      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <p className={cn('text-sm', notification.is_read ? 'font-medium text-primary' : 'font-semibold text-primary')}>
            {notification.title}
          </p>
          <Badge tone={categoryMeta.tone}>{categoryMeta.label}</Badge>
          {!notification.is_read && (
            <span className="size-2 shrink-0 rounded-full bg-brand" aria-label="Chưa đọc" />
          )}
        </div>
        <p className="text-sm leading-relaxed text-secondary">{notification.message}</p>
        <p className="text-xs text-muted">{formatRelativeTime(notification.updated_at)}</p>
      </div>

      <div className="shrink-0">
        <IconButton
          aria-label="Xóa thông báo"
          disabled={deleting}
          className="opacity-70 transition-opacity group-hover:opacity-100 hover:bg-danger-soft hover:text-danger"
          onClick={(event) => {
            event.stopPropagation()
            onDelete(notification.id)
          }}
        >
          <Trash2 className="size-4" />
        </IconButton>
      </div>
    </div>
  )
}
