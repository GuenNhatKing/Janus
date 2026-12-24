import { cn } from '@/lib/cn'
import { ROLE_META, UserRole } from '@/lib/enum-labels'
import { getInitials } from '@/lib/format'
import { Badge } from '@/components/ui'

const SIZE_CLASSES = {
  sm: 'size-8 text-[11px]',
  md: 'size-10 text-xs',
  lg: 'size-16 text-lg',
  xl: 'size-20 text-xl',
} as const

export function Avatar({
  src,
  name,
  size = 'md',
  className,
}: {
  src?: string | null
  name?: string | null
  size?: keyof typeof SIZE_CLASSES
  className?: string
}) {
  return (
    <span
      className={cn(
        'relative inline-grid shrink-0 place-items-center overflow-hidden rounded-full border border-border-subtle bg-linear-to-br from-brand to-surface-3 font-bold text-white select-none',
        SIZE_CLASSES[size],
        className,
      )}
    >
      {src ? (
        <img src={src} alt={name ?? 'Ảnh đại diện'} className="size-full object-cover" loading="lazy" />
      ) : (
        getInitials(name)
      )}
    </span>
  )
}

export function UserIdentity({
  displayName,
  username,
  avatarUrl,
  role,
  size = 'md',
  className,
}: {
  displayName: string
  username: string
  avatarUrl?: string | null
  role?: UserRole | null
  size?: 'sm' | 'md' | 'lg'
  className?: string
}) {
  const showRole = role && role !== UserRole.USER
  return (
    <div className={cn('flex min-w-0 items-center gap-2.5', className)}>
      <Avatar src={avatarUrl} name={displayName || username} size={size} />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5">
          <span className="truncate text-sm font-semibold text-primary">{displayName}</span>
          {showRole && <Badge tone={ROLE_META[role].tone}>{ROLE_META[role].label}</Badge>}
        </div>
        <span className="block truncate text-xs text-secondary">@{username}</span>
      </div>
    </div>
  )
}
