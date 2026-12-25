import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Search, Users } from 'lucide-react'
import { useEffect, useState } from 'react'
import { getErrorMessage } from '@/lib/api-error'
import { useAuth } from '@/features/auth/AuthContext'
import { AlertBanner, EmptyState, Input, Modal, Pagination, Skeleton, useToast } from '@/components/ui'
import { usersApi } from '../api'
import { useFollowMutation, userKeys } from '../hooks'
import type { FollowListParams, UserPublicResponse } from '../types'
import { FollowUserItem } from './FollowUserItem'

const MODAL_PAGE_SIZE = 15

export interface FollowListModalProps {
  open: boolean
  userId: string
  mode: 'followers' | 'followings'
  onClose: () => void
  onRequireAuth?: () => void
}

export function FollowListModal({
  open,
  userId,
  mode,
  onClose,
  onRequireAuth,
}: FollowListModalProps) {
  const title = mode === 'followers' ? 'Người theo dõi' : 'Đang theo dõi'

  return (
    <Modal open={open} title={title} size="md" onClose={onClose}>
      {open && (
        <FollowListModalBody
          key={`${userId}-${mode}`}
          userId={userId}
          mode={mode}
          onClose={onClose}
          onRequireAuth={onRequireAuth}
        />
      )}
    </Modal>
  )
}

function FollowListModalBody({
  userId,
  mode,
  onClose,
  onRequireAuth,
}: Omit<FollowListModalProps, 'open'>) {
  const { user: currentUser, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const toast = useToast()
  const followMutation = useFollowMutation(currentUser?.id)

  const [searchInput, setSearchInput] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [page, setPage] = useState(1)
  const [pendingUserId, setPendingUserId] = useState<string | null>(null)

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const normalized = searchInput.trim()
      setDebouncedSearch((prev) => {
        if (prev !== normalized) {
          setPage(1)
        }
        return normalized
      })
    }, 300)
    return () => window.clearTimeout(timer)
  }, [searchInput])

  const params: FollowListParams = {
    page,
    page_size: MODAL_PAGE_SIZE,
    search: debouncedSearch || undefined,
  }

  const listQuery = useQuery({
    queryKey:
      mode === 'followers' ? userKeys.followers(userId, params) : userKeys.followings(userId, params),
    queryFn: () =>
      mode === 'followers'
        ? usersApi.getFollowers(userId, params)
        : usersApi.getFollowings(userId, params),
    enabled: Boolean(userId),
  })

  async function handleToggleFollow(target: UserPublicResponse): Promise<void> {
    if (!isAuthenticated) {
      onRequireAuth?.()
      return
    }
    setPendingUserId(target.id)
    try {
      await followMutation.mutateAsync({
        targetUserId: target.id,
        follow: !target.is_following,
      })
      void queryClient.invalidateQueries({
        queryKey:
          mode === 'followers'
            ? ['users', userId, 'followers']
            : ['users', userId, 'followings'],
      })
    } catch (error) {
      toast.error(getErrorMessage(error, 'Không thể cập nhật trạng thái theo dõi.'))
    } finally {
      setPendingUserId(null)
    }
  }

  const items = listQuery.data?.items ?? []

  return (
    <div className="space-y-4">
      <div className="relative">
        <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
        <Input
          type="search"
          value={searchInput}
          onChange={(event) => setSearchInput(event.target.value)}
          placeholder="Tìm theo tên hoặc @username..."
          aria-label="Tìm kiếm người dùng"
          className="pl-9"
        />
      </div>

      {listQuery.isError ? (
        <AlertBanner>{getErrorMessage(listQuery.error, 'Không thể tải danh sách.')}</AlertBanner>
      ) : listQuery.isLoading ? (
        <div className="space-y-2.5">
          {Array.from({ length: 5 }).map((_, index) => (
            <Skeleton key={index} className="h-12 w-full rounded-xl" />
          ))}
        </div>
      ) : items.length === 0 ? (
        <EmptyState
          icon={<Users className="size-5" />}
          title={
            debouncedSearch
              ? 'Không tìm thấy người dùng phù hợp'
              : mode === 'followers'
                ? 'Chưa có người theo dõi nào'
                : 'Chưa theo dõi ai'
          }
          description={
            debouncedSearch
              ? 'Thử tìm kiếm với từ khóa khác.'
              : undefined
          }
          className="border-0 bg-transparent py-6"
        />
      ) : (
        <ul className="divide-y divide-border-subtle">
          {items.map((item) => (
            <li key={item.id} className="py-2.5 first:pt-0 last:pb-0">
              <FollowUserItem
                user={item}
                currentUserId={currentUser?.id}
                isPending={pendingUserId === item.id}
                onToggleFollow={(target) => void handleToggleFollow(target)}
                onNavigate={onClose}
              />
            </li>
          ))}
        </ul>
      )}

      {listQuery.data && (
        <Pagination
          page={listQuery.data.page}
          totalPages={listQuery.data.total_pages}
          total={listQuery.data.total}
          onPageChange={setPage}
          className="-mx-5 px-5 pt-3 pb-0"
        />
      )}
    </div>
  )
}
