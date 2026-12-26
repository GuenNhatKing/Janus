import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { useState } from 'react'
import { z } from 'zod'
import { pageParamSchema } from '@/lib/schemas'
import { getErrorMessage } from '@/lib/api-error'
import { useAuth } from '@/features/auth/AuthContext'
import { usersApi } from '@/features/users/api'
import { useFollowMutation, usePublicUser, userKeys } from '@/features/users/hooks'
import { FollowListModal } from '@/features/users/components/FollowListModal'
import { Avatar, AuthPromptModal, VideoThumbnailCard } from '@/components/shared'
import { AlertBanner, Button, EmptyState, PageLoader, Pagination, useToast } from '@/components/ui'

const searchSchema = z.object({
  page: pageParamSchema.optional(),
})

export const Route = createFileRoute('/_app/users/$userId')({
  validateSearch: (search) => searchSchema.parse(search),
  component: PublicUserProfilePage,
})

function PublicUserProfilePage() {
  const { userId } = Route.useParams()
  const { page = 1 } = Route.useSearch()
  const navigate = useNavigate()
  const toast = useToast()
  const { user: currentUser, isAuthenticated } = useAuth()
  const [followModal, setFollowModal] = useState<'followers' | 'followings' | null>(null)
  const [authPrompt, setAuthPrompt] = useState(false)

  const profileQuery = usePublicUser(userId)
  const videosQuery = useQuery({
    queryKey: userKeys.videos(userId, { page, page_size: 12 }),
    queryFn: () => usersApi.getUserVideos(userId, { page, page_size: 12 }),
  })
  const followersQuery = useQuery({
    queryKey: userKeys.followers(userId, { page: 1, page_size: 1 }),
    queryFn: () => usersApi.getFollowers(userId, { page: 1, page_size: 1 }),
  })
  const followingsQuery = useQuery({
    queryKey: userKeys.followings(userId, { page: 1, page_size: 1 }),
    queryFn: () => usersApi.getFollowings(userId, { page: 1, page_size: 1 }),
  })
  const followMutation = useFollowMutation(currentUser?.id)

  const isMe = currentUser?.id === userId

  if (profileQuery.isLoading) return <PageLoader label="Đang tải hồ sơ…" />
  if (profileQuery.isError || !profileQuery.data) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-10">
        <AlertBanner>{getErrorMessage(profileQuery.error, 'Không tìm thấy người dùng.')}</AlertBanner>
      </div>
    )
  }

  const profile = profileQuery.data
  const isFollowing = profile.is_following

  async function handleFollowToggle(): Promise<void> {
    if (!isAuthenticated) {
      setAuthPrompt(true)
      return
    }
    try {
      await followMutation.mutateAsync({ targetUserId: userId, follow: !isFollowing })
    } catch (err) {
      toast.error(getErrorMessage(err))
    }
  }

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 px-4 py-6 lg:px-6">
      <div className="flex flex-col gap-5 rounded-2xl border border-border-subtle bg-surface-1 p-6 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-4">
          <Avatar src={profile.avatar_url} name={profile.display_name} size="xl" />
          <div className="space-y-1">
            <h1 className="text-2xl font-bold tracking-tight text-primary">{profile.display_name}</h1>
            <p className="text-sm text-secondary">@{profile.username}</p>
            {profile.bio && <p className="max-w-xl pt-1 text-sm text-primary/90">{profile.bio}</p>}
            <div className="flex items-center gap-4 pt-2 text-xs text-secondary">
              <button
                type="button"
                onClick={() => setFollowModal('followers')}
                className="transition-colors hover:text-primary"
              >
                <strong className="tabular-nums text-primary">{followersQuery.data?.total ?? 0}</strong> người theo dõi
              </button>
              {isMe ? (
                <Link to="/following" className="transition-colors hover:text-primary">
                  <strong className="tabular-nums text-primary">{followingsQuery.data?.total ?? 0}</strong> đang theo dõi
                </Link>
              ) : (
                <button
                  type="button"
                  onClick={() => setFollowModal('followings')}
                  className="transition-colors hover:text-primary"
                >
                  <strong className="tabular-nums text-primary">{followingsQuery.data?.total ?? 0}</strong> đang theo dõi
                </button>
              )}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {isMe ? (
            <Link to="/profile">
              <Button variant="secondary">Quản lý hồ sơ</Button>
            </Link>
          ) : (
            <Button
              variant={isFollowing ? 'secondary' : 'primary'}
              isLoading={followMutation.isPending}
              onClick={handleFollowToggle}
            >
              {isFollowing ? 'Đang theo dõi' : 'Theo dõi'}
            </Button>
          )}
        </div>
      </div>

      <section className="space-y-4">
        <h2 className="text-base font-semibold text-primary">
          Video đã đăng ({videosQuery.data?.total ?? 0})
        </h2>
        {(videosQuery.data?.items ?? []).length === 0 ? (
          <EmptyState title="Người dùng này chưa có video công khai nào" />
        ) : (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
              {(videosQuery.data?.items ?? []).map((video) => (
                <VideoThumbnailCard
                  key={video.id}
                  video={video}
                  showStatus={isMe}
                  onClick={() =>
                    void navigate({
                      to: '/',
                      search: {
                        source: 'user',
                        userId,
                        view: 'video',
                        videoId: video.id,
                        page,
                      },
                    })
                  }
                />
              ))}
            </div>
            <Pagination
              page={videosQuery.data?.page ?? 1}
              totalPages={videosQuery.data?.total_pages ?? 1}
              total={videosQuery.data?.total}
              onPageChange={(nextPage) =>
                void navigate({ to: '/users/$userId', params: { userId }, search: { page: nextPage } })
              }
              className="rounded-xl border border-border-subtle bg-surface-1"
            />
          </div>
        )}
      </section>

      <FollowListModal
        open={Boolean(followModal)}
        userId={userId}
        mode={followModal ?? 'followers'}
        onClose={() => setFollowModal(null)}
        onRequireAuth={() => setAuthPrompt(true)}
      />

      <AuthPromptModal
        open={authPrompt}
        onClose={() => setAuthPrompt(false)}
        actionLabel="theo dõi người dùng này"
      />
    </div>
  )
}
