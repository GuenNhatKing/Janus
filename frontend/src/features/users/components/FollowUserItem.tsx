import { Link } from '@tanstack/react-router'
import { UserIdentity } from '@/components/shared'
import { Button } from '@/components/ui'
import { cn } from '@/lib/cn'
import type { UserPublicResponse } from '../types'

export interface FollowUserItemProps {
  user: UserPublicResponse
  currentUserId?: string | null
  isPending?: boolean
  showBio?: boolean
  onToggleFollow: (user: UserPublicResponse) => void
  onNavigate?: () => void
  className?: string
}

export function FollowUserItem({
  user,
  currentUserId,
  isPending = false,
  showBio = false,
  onToggleFollow,
  onNavigate,
  className,
}: FollowUserItemProps) {
  const isMe = currentUserId === user.id

  return (
    <div className={cn('flex items-center justify-between gap-3', className)}>
      <Link
        to="/users/$userId"
        params={{ userId: user.id }}
        onClick={onNavigate}
        className="min-w-0 flex-1 rounded-lg transition-colors hover:opacity-90"
      >
        <UserIdentity
          displayName={user.display_name}
          username={user.username}
          avatarUrl={user.avatar_url}
          size={showBio ? 'md' : 'sm'}
        />
        {showBio && user.bio && (
          <p className="mt-2 line-clamp-2 text-xs leading-relaxed text-muted">{user.bio}</p>
        )}
      </Link>

      {!isMe && (
        <Button
          size="sm"
          variant={user.is_following ? 'secondary' : 'primary'}
          isLoading={isPending}
          onClick={() => onToggleFollow(user)}
          className="shrink-0"
        >
          {user.is_following ? 'Đang theo dõi' : 'Theo dõi'}
        </Button>
      )}
    </div>
  )
}
