import { useQuery } from '@tanstack/react-query'
import { labelsApi } from './api'

export const labelKeys = {
  all: ['labels'] as const,
  list: (params: Record<string, unknown>) => ['labels', 'list', params] as const,
  detail: (slug: string) => ['labels', 'detail', slug] as const,
  videos: (slug: string, page: number) => ['labels', 'videos', slug, page] as const,
}

export function useLabels(pageSize = 100) {
  return useQuery({
    queryKey: labelKeys.list({ page: 1, page_size: pageSize }),
    queryFn: () => labelsApi.list({ page: 1, page_size: pageSize }),
    staleTime: 5 * 60_000,
  })
}
