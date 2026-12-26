import { useMutation, useQuery, useQueryClient, type UseQueryOptions } from '@tanstack/react-query'
import { usersApi } from '@/features/users/api'
import { videosApi } from './api'
import type { VideoAIModerationResponse, VideoResponse } from './types'

export const videoKeys = {
  all: ['videos'] as const,
  feed: ['videos', 'feed'] as const,
  list: (params: Record<string, unknown>) => ['videos', 'list', params] as const,
  detail: (videoId: string) => ['videos', 'detail', videoId] as const,
  labels: (videoId: string) => ['videos', 'labels', videoId] as const,
  playback: (videoId: string) => ['videos', 'playback', videoId] as const,
  aiModerations: (videoId: string) => ['videos', 'ai-moderations', videoId] as const,
}

export function useVideoLabels(videoId?: string | null, enabled = true) {
  return useQuery({
    queryKey: videoKeys.labels(videoId ?? ''),
    queryFn: () => videosApi.getLabels(videoId!),
    enabled: Boolean(videoId) && enabled,
    staleTime: 60_000,
  })
}

export function useVideoDetail(
  videoId?: string | null,
  options?: { refetchInterval?: UseQueryOptions<VideoResponse>['refetchInterval'] },
) {
  return useQuery({
    queryKey: videoKeys.detail(videoId ?? ''),
    queryFn: () => videosApi.getById(videoId!),
    enabled: Boolean(videoId),
    refetchInterval: options?.refetchInterval,
  })
}

export function useVideoPlayback(videoId?: string | null, enabled = true) {
  return useQuery({
    queryKey: videoKeys.playback(videoId ?? ''),
    queryFn: () => videosApi.getPlayback(videoId!),
    enabled: Boolean(videoId) && enabled,
    staleTime: 25 * 60_000,
  })
}

export function useVideoAIModerations(
  videoId?: string | null,
  options?: {
    enabled?: boolean
    refetchInterval?: UseQueryOptions<VideoAIModerationResponse[]>['refetchInterval']
  },
) {
  return useQuery({
    queryKey: videoKeys.aiModerations(videoId ?? ''),
    queryFn: () => videosApi.getAIModerations(videoId!),
    enabled: Boolean(videoId) && (options?.enabled ?? true),
    refetchInterval: options?.refetchInterval,
  })
}

export function useLikedVideoIds(enabled: boolean) {
  return useQuery({
    queryKey: ['users', 'me', 'liked', 1] as const,
    queryFn: () => usersApi.getLikedVideos({ page: 1, page_size: 100 }),
    enabled,
    select: (data) => new Set(data.items.map((item) => item.id)),
  })
}

export function useBookmarkedVideoIds(enabled: boolean) {
  return useQuery({
    queryKey: ['users', 'me', 'bookmarks', 1] as const,
    queryFn: () => usersApi.getBookmarks({ page: 1, page_size: 100 }),
    enabled,
    select: (data) => new Set(data.items.map((item) => item.id)),
  })
}

export function useVideoReactions() {
  const queryClient = useQueryClient()
  const likeMutation = useMutation({
    mutationFn: ({ videoId, liked }: { videoId: string; liked: boolean }) =>
      liked ? videosApi.like(videoId) : videosApi.unlike(videoId),
    onSuccess: (_data, vars) => {
      void queryClient.invalidateQueries({ queryKey: ['users', 'me', 'liked'] })
      void queryClient.invalidateQueries({ queryKey: videoKeys.detail(vars.videoId) })
    },
  })

  const bookmarkMutation = useMutation({
    mutationFn: ({ videoId, bookmarked }: { videoId: string; bookmarked: boolean }) =>
      bookmarked ? videosApi.bookmark(videoId) : videosApi.unbookmark(videoId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['users', 'me', 'bookmarks'] })
    },
  })

  return { likeMutation, bookmarkMutation }
}
