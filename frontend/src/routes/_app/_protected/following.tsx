import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { Search, Users } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { z } from 'zod'
import { getErrorMessage } from '@/lib/api-error'
import { pageParamSchema } from '@/lib/schemas'
import { useAuth } from '@/features/auth/AuthContext'
import { usersApi } from '@/features/users/api'
import { useFollowMutation, userKeys } from '@/features/users/hooks'
import type { FollowListParams, UserPublicResponse } from '@/features/users/types'
import { FollowUserItem } from '@/features/users/components/FollowUserItem'
import { AlertBanner, Button, EmptyState, Input, Pagination, Skeleton, useToast } from '@/components/ui'

const PAGE_SIZE = 18

const searchSchema = z.object({
  q: z.string().optional(),
  page: pageParamSchema.optional(),
})

export const Route = createFileRoute('/_app/_protected/following')({
  validateSearch: (search) => searchSchema.parse(search),
  component: FollowingPage,
})

function FollowingPage() {
  const { user } = useAuth()
  const { q, page = 1 } = Route.useSearch()
  const navigate = useNavigate()
  const toast = useToast()
  const followMutation = useFollowMutation(user?.id)

  const [searchDraft, setSearchDraft] = useState<string | null>(null)
  const [pendingUserId, setPendingUserId] = useState<string | null>(null)
  const searchInput = searchDraft ?? q ?? ''

  const params: FollowListParams = {
    page,
    page_size: PAGE_SIZE,
    search: q || undefined,
  }

  const followingsQuery = useQuery({
    queryKey: userKeys.followings(user?.id ?? '', params),
    queryFn: () => usersApi.getFollowings(user!.id, params),
    enabled: Boolean(user?.id),
  })

  if (!user) return null

  function handleSearchSubmit(event: FormEvent): void {
    event.preventDefault()
    const clean = searchInput.trim()
    setSearchDraft(null)
    void navigate({
      to: '/following',
      search: clean ? { q: clean, page: 1 } : { page: 1 },
    })
  }

  function handleClearSearch(): void {
    setSearchDraft(null)
    void navigate({ to: '/following', search: { page: 1 } })
  }

  async function handleToggleFollow(target: UserPublicResponse): Promise<void> {
    setPendingUserId(target.id)
    try {
      await followMutation.mutateAsync({
        targetUserId: target.id,
        follow: !target.is_following,
      })
    } catch (error) {
      toast.error(getErrorMessage(error, 'Không thể cập nhật trạng thái theo dõi.'))
    } finally {
      setPendingUserId(null)
    }
  }

  const items = followingsQuery.data?.items ?? []

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 px-4 py-6 lg:px-6">
      <div className="flex flex-col gap-4 rounded-2xl border border-border-subtle bg-surface-1 p-5 sm:flex-row sm:items-center sm:justify-between">
        <div className="space-y-1">
          <h1 className="text-2xl font-bold tracking-tight text-primary">Đang theo dõi</h1>
          <p className="text-sm text-secondary">
            {followingsQuery.data ? (
              <>
                Bạn đang theo dõi{' '}
                <strong className="tabular-nums text-primary">{followingsQuery.data.total}</strong> người dùng
                {q ? ` khớp với “${q}”` : ''}.
              </>
            ) : (
              'Danh sách những người dùng bạn đang theo dõi.'
            )}
          </p>
        </div>

        <form onSubmit={handleSearchSubmit} className="flex w-full items-center gap-2 sm:w-auto">
          <div className="relative flex-1 sm:w-72">
            <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
            <Input
              type="search"
              value={searchInput}
              onChange={(event) => setSearchDraft(event.target.value)}
              placeholder="Tìm theo tên hoặc @username..."
              aria-label="Tìm kiếm người đang theo dõi"
              className="pl-9"
            />
          </div>
          <Button type="submit">Tìm</Button>
          {q && (
            <Button type="button" variant="ghost" onClick={handleClearSearch}>
              Xóa
            </Button>
          )}
        </form>
      </div>

      {followingsQuery.isError ? (
        <AlertBanner>{getErrorMessage(followingsQuery.error, 'Không thể tải danh sách đang theo dõi.')}</AlertBanner>
      ) : followingsQuery.isLoading ? (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }).map((_, index) => (
            <Skeleton key={index} className="h-24 rounded-xl" />
          ))}
        </div>
      ) : items.length === 0 ? (
        <EmptyState
          icon={<Users className="size-6" />}
          title={q ? 'Không tìm thấy người dùng phù hợp' : 'Bạn chưa theo dõi ai'}
          description={
            q
              ? 'Thử đổi từ khóa tìm kiếm hoặc xóa bộ lọc.'
              : 'Khám phá thêm nhà sáng tạo mới và nhấn Theo dõi để cập nhật tại đây.'
          }
          action={
            q ? (
              <Button variant="secondary" onClick={handleClearSearch}>
                Xóa tìm kiếm
              </Button>
            ) : (
              <Link to="/">
                <Button>Khám phá ngay</Button>
              </Link>
            )
          }
        />
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {items.map((item) => (
              <div
                key={item.id}
                className="rounded-xl border border-border-subtle bg-surface-1 p-4 transition-colors hover:border-border-strong"
              >
                <FollowUserItem
                  user={item}
                  currentUserId={user.id}
                  isPending={pendingUserId === item.id}
                  showBio
                  onToggleFollow={(target) => void handleToggleFollow(target)}
                />
              </div>
            ))}
          </div>

          {followingsQuery.data && (
            <Pagination
              page={followingsQuery.data.page}
              totalPages={followingsQuery.data.total_pages}
              total={followingsQuery.data.total}
              onPageChange={(nextPage) =>
                void navigate({
                  to: '/following',
                  search: { q: q || undefined, page: nextPage },
                })
              }
              className="rounded-xl border border-border-subtle bg-surface-1"
            />
          )}
        </div>
      )}
    </div>
  )
}
