import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { usersApi } from './api'
import type { FollowListParams } from './types'

export const userKeys = {
  all: ['users'] as const,
  list: (params: Record<string, unknown>) => ['users', 'list', params] as const,
  detail: (userId: string) => ['users', 'detail', userId] as const,
  videos: (userId: string, params: Record<string, unknown>) => ['users', userId, 'videos', params] as const,
  liked: (page: number) => ['users', 'me', 'liked', page] as const,
  bookmarks: (page: number) => ['users', 'me', 'bookmarks', page] as const,
  reports: (page: number) => ['users', 'me', 'reports', page] as const,
  appeals: (page: number) => ['users', 'me', 'appeals', page] as const,
  appealForVideo: (videoId: string) => ['users', 'me', 'appeals', 'video', videoId] as const,
  followers: (userId: string, params: FollowListParams) => ['users', userId, 'followers', params] as const,
  followings: (userId: string, params: FollowListParams) => ['users', userId, 'followings', params] as const,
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
  const params: FollowListParams = { page: 1, page_size: 100 }
  return useQuery({
    queryKey: userKeys.followings(userId ?? '', params),
    queryFn: () => usersApi.getFollowings(userId!, params),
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
      void queryClient.invalidateQueries({ queryKey: userKeys.detail(vars.targetUserId) })
      void queryClient.invalidateQueries({ queryKey: ['users', 'list'] })
    },
  })
}
