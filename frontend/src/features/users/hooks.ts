import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { usersApi } from './api'

export const userKeys = {
  all: ['users'] as const,
  list: (params: Record<string, unknown>) => ['users', 'list', params] as const,
  detail: (userId: string) => ['users', 'detail', userId] as const,
  videos: (userId: string, params: Record<string, unknown>) => ['users', userId, 'videos', params] as const,
  liked: (page: number) => ['users', 'me', 'liked', page] as const,
  bookmarks: (page: number) => ['users', 'me', 'bookmarks', page] as const,
  reports: (page: number) => ['users', 'me', 'reports', page] as const,
  appeals: (page: number) => ['users', 'me', 'appeals', page] as const,
  followers: (userId: string, page: number) => ['users', userId, 'followers', page] as const,
  followings: (userId: string, page: number) => ['users', userId, 'followings', page] as const,
}

export function usePublicUser(userId?: string | null) {
  return useQuery({
    queryKey: userKeys.detail(userId ?? ''),
    queryFn: () => usersApi.getPublic(userId!),
    enabled: Boolean(userId),
    staleTime: 5 * 60_000,
  })
}

export function useMyFollowingsIds(userId?: string | null) {
  return useQuery({
    queryKey: userKeys.followings(userId ?? '', 1),
    queryFn: () => usersApi.getFollowings(userId!, { page: 1, page_size: 100 }),
    enabled: Boolean(userId),
    select: (data) => new Set(data.items.map((item) => item.id)),
  })
}

export function useFollowMutation(currentUserId?: string | null) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      targetUserId,
      follow,
      sourceVideoId,
    }: {
      targetUserId: string
      follow: boolean
      sourceVideoId?: string
    }) => (follow ? usersApi.follow(targetUserId, sourceVideoId) : usersApi.unfollow(targetUserId)),
    onSuccess: (_data, vars) => {
      if (currentUserId) {
        void queryClient.invalidateQueries({ queryKey: ['users', currentUserId, 'followings'] })
      }
      void queryClient.invalidateQueries({ queryKey: ['users', vars.targetUserId, 'followers'] })
    },
  })
}
