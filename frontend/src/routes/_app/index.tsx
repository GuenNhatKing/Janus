import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { ChevronDown, ChevronUp, Film, Search, Sparkles, Upload, Users } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { z } from 'zod'
import { cn } from '@/lib/cn'
import { getErrorMessage } from '@/lib/api-error'
import { pageParamSchema } from '@/lib/schemas'
import { useAuth } from '@/features/auth/AuthContext'
import { useLabels } from '@/features/labels/hooks'
import { usersApi } from '@/features/users/api'
import { useMyFollowingsIds } from '@/features/users/hooks'
import { videosApi } from '@/features/videos/api'
import type { VideoFeedItem, VideoResponse } from '@/features/videos/types'
import { useBookmarkedVideoIds, useLikedVideoIds, videoKeys } from '@/features/videos/hooks'
import { VideoSlide } from '@/features/videos/components/VideoSlide'
import { UserIdentity, VideoThumbnailCard } from '@/components/shared'
import { AlertBanner, Badge, Button, EmptyState, PageLoader, Pagination, Skeleton } from '@/components/ui'

const searchSchema = z.object({
  q: z.string().optional(),
  mode: z.enum(['keyword', 'hybrid']).optional(),
  view: z.enum(['video', 'grid']).optional(),
  tab: z.enum(['videos', 'users']).optional(),
  page: pageParamSchema.optional(),
})

export const Route = createFileRoute('/_app/')({
  validateSearch: (search) => searchSchema.parse(search),
  component: HomeFeedPage,
})

function HomeFeedPage() {
  const { q, mode = 'hybrid', view, tab = 'videos', page = 1 } = Route.useSearch()
  const navigate = useNavigate()
  const { user, isAuthenticated, isLoading: authLoading } = useAuth()
  const [searchDraft, setSearchDraft] = useState<string | null>(null)
  const searchInput = searchDraft ?? q ?? ''
  const [activeIndex, setActiveIndex] = useState(0)
  const containerRef = useRef<HTMLDivElement>(null)

  const effectiveView = q || view === 'grid' ? 'grid' : 'video'
  const labelsQuery = useLabels(20)
  const likedIdsQuery = useLikedVideoIds(isAuthenticated)
  const bookmarkedIdsQuery = useBookmarkedVideoIds(isAuthenticated)
  const followingsQuery = useMyFollowingsIds(user?.id)

  const [feedItems, setFeedItems] = useState<VideoFeedItem[]>([])
  const [feedLoadingMore, setFeedLoadingMore] = useState(false)
  const [feedHasMore, setFeedHasMore] = useState(true)
  const loadingMoreRef = useRef(false)

  const feedQuery = useQuery({
    queryKey: videoKeys.feed,
    queryFn: () => videosApi.getFeed(10),
    enabled: !q && effectiveView === 'video' && isAuthenticated && !authLoading,
    staleTime: 60_000,
  })

  const guestVerticalQuery = useInfiniteQuery({
    queryKey: ['videos', 'vertical-guest'] as const,
    initialPageParam: 1,
    queryFn: ({ pageParam }) => videosApi.list({ page: pageParam, page_size: 12 }),
    getNextPageParam: (lastPage) => (lastPage.page < lastPage.total_pages ? lastPage.page + 1 : undefined),
    enabled: !q && effectiveView === 'video' && !isAuthenticated && !authLoading,
  })

  const publicVideosQuery = useQuery({
    queryKey: videoKeys.list({ page, page_size: 16, search: q, search_mode: q ? mode : 'keyword' }),
    queryFn: () =>
      videosApi.list({
        page,
        page_size: 16,
        search: q,
        search_mode: q ? mode : 'keyword',
      }),
    enabled: Boolean(q) || effectiveView === 'grid',
  })

  const usersSearchQuery = useQuery({
    queryKey: ['users', 'list', { page, page_size: 12, search: q }],
    queryFn: () => usersApi.list({ page, page_size: 12, search: q }),
    enabled: Boolean(q) && tab === 'users',
  })

  const verticalItems: Array<VideoFeedItem | VideoResponse> = isAuthenticated
    ? feedItems.length > 0
      ? feedItems
      : (feedQuery.data?.items ?? [])
    : (guestVerticalQuery.data?.pages.flatMap((p) => p.items) ?? [])

  const loadMoreAuthFeed = useCallback(async () => {
    if (loadingMoreRef.current || !feedHasMore) return
    loadingMoreRef.current = true
    setFeedLoadingMore(true)
    try {
      const next = await videosApi.getFeed(10)
      if (!next.items.length) {
        setFeedHasMore(false)
        return
      }
      setFeedItems((prev) => {
        const base = prev.length > 0 ? prev : (feedQuery.data?.items ?? [])
        const seen = new Set(base.map((item) => item.id))
        const unique = next.items.filter((item) => !seen.has(item.id))
        if (unique.length === 0) {
          setFeedHasMore(false)
          return base
        }
        return [...base, ...unique]
      })
    } finally {
      loadingMoreRef.current = false
      setFeedLoadingMore(false)
    }
  }, [feedHasMore, feedQuery.data?.items])

  useEffect(() => {
    if (effectiveView !== 'video' || verticalItems.length === 0) return
    if (activeIndex < verticalItems.length - 3) return
    if (isAuthenticated) {
      if (feedHasMore && !feedLoadingMore && feedQuery.data) {
        void loadMoreAuthFeed()
      }
    } else if (guestVerticalQuery.hasNextPage && !guestVerticalQuery.isFetchingNextPage) {
      void guestVerticalQuery.fetchNextPage()
    }
  }, [
    activeIndex,
    effectiveView,
    verticalItems.length,
    isAuthenticated,
    feedHasMore,
    feedLoadingMore,
    feedQuery.data,
    loadMoreAuthFeed,
    guestVerticalQuery,
  ])

  useEffect(() => {
    if (effectiveView !== 'video') return
    const container = containerRef.current
    if (!container) return
    const onScroll = () => {
      const center = container.getBoundingClientRect().top + container.clientHeight / 2
      const slides = Array.from(container.querySelectorAll('article'))
      let bestIdx = 0
      let bestDist = Infinity
      slides.forEach((slide, idx) => {
        const rect = slide.getBoundingClientRect()
        const dist = Math.abs(rect.top + rect.height / 2 - center)
        if (dist < bestDist) {
          bestDist = dist
          bestIdx = idx
        }
      })
      setActiveIndex(bestIdx)
    }
    container.addEventListener('scroll', onScroll, { passive: true })
    onScroll()
    return () => container.removeEventListener('scroll', onScroll)
  }, [effectiveView, verticalItems.length])

  const scrollToSlide = useCallback(
    (targetIndex: number) => {
      const container = containerRef.current
      if (!container) return
      const clamped = Math.max(0, Math.min(verticalItems.length - 1, targetIndex))
      const slides = container.querySelectorAll('article')
      slides[clamped]?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    },
    [verticalItems.length],
  )

  useEffect(() => {
    if (effectiveView !== 'video' || verticalItems.length === 0) return
    const onKeyDown = (event: KeyboardEvent) => {
      const tag = (event.target as HTMLElement | null)?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return
      if (event.key === 'ArrowDown') {
        event.preventDefault()
        scrollToSlide(activeIndex + 1)
      } else if (event.key === 'ArrowUp') {
        event.preventDefault()
        scrollToSlide(activeIndex - 1)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [effectiveView, verticalItems.length, activeIndex, scrollToSlide])

  function submitSearch(event: FormEvent): void {
    event.preventDefault()
    const clean = searchInput.trim()
    setSearchDraft(null)
    void navigate({
      to: '/',
      search: clean ? { q: clean, mode, view: 'grid', tab, page: 1 } : { view: 'grid' },
    })
  }

  if (effectiveView === 'video') {
    const isLoading = authLoading || (isAuthenticated ? feedQuery.isLoading : guestVerticalQuery.isLoading)
    const activeError = isAuthenticated ? feedQuery.error : guestVerticalQuery.error

    if (isLoading) return <PageLoader label="Đang tải luồng video…" />

    if (activeError) {
      return (
        <div className="mx-auto flex max-w-lg flex-col items-center gap-4 px-4 py-16">
          <AlertBanner>{getErrorMessage(activeError, 'Không tải được danh sách video.')}</AlertBanner>
          <Button
            variant="ghost"
            onClick={() => (isAuthenticated ? feedQuery.refetch() : guestVerticalQuery.refetch())}
          >
            Thử lại
          </Button>
        </div>
      )
    }

    if (verticalItems.length === 0) {
      return (
        <div className="flex flex-1 items-center justify-center p-6">
          <EmptyState
            icon={<Film className="size-6" />}
            title="Chưa có video nào để phát"
            description="Hãy tải video đầu tiên lên Janus hoặc chuyển sang chế độ xem lưới để khám phá."
            action={
              <Link to={isAuthenticated ? '/upload' : '/login'}>
                <Button leftIcon={<Upload className="size-4" />}>
                  {isAuthenticated ? 'Tải video lên' : 'Đăng nhập ngay'}
                </Button>
              </Link>
            }
          />
        </div>
      )
    }

    return (
      <div className="relative h-[calc(100dvh-124px)] w-full lg:h-[calc(100dvh-60px)]">
        <div
          ref={containerRef}
          className="no-scrollbar h-full w-full snap-y snap-mandatory overflow-y-auto bg-canvas"
        >
          {verticalItems.map((item: VideoFeedItem | VideoResponse, idx) => {
            const feedItem = 'playback_url' in item ? (item as VideoFeedItem) : null
            return (
              <VideoSlide
                key={item.id}
                video={item}
                owner={feedItem?.owner}
                labels={feedItem?.labels}
                playbackUrl={feedItem?.playback_url}
                isActive={idx === activeIndex}
                isNext={idx === activeIndex + 1}
                initialLiked={likedIdsQuery.data?.has(item.id) ?? false}
                initialBookmarked={bookmarkedIdsQuery.data?.has(item.id) ?? false}
                initialFollowing={followingsQuery.data?.has(item.owner_id) ?? false}
              />
            )
          })}
        </div>

        <div className="fixed right-5 top-1/2 z-20 hidden -translate-y-1/2 flex-col gap-3 md:flex">
          <button
            type="button"
            disabled={activeIndex <= 0}
            onClick={() => scrollToSlide(activeIndex - 1)}
            aria-label="Video trước"
            className="grid size-11 place-items-center rounded-full border border-border-subtle bg-surface-1/90 text-primary shadow-lg backdrop-blur-xs transition-all hover:border-border-strong hover:bg-surface-2 disabled:cursor-not-allowed disabled:opacity-35"
          >
            <ChevronUp className="size-5" />
          </button>
          <button
            type="button"
            disabled={activeIndex >= verticalItems.length - 1}
            onClick={() => scrollToSlide(activeIndex + 1)}
            aria-label="Video tiếp theo"
            className="grid size-11 place-items-center rounded-full border border-border-subtle bg-surface-1/90 text-primary shadow-lg backdrop-blur-xs transition-all hover:border-border-strong hover:bg-surface-2 disabled:cursor-not-allowed disabled:opacity-35"
          >
            <ChevronDown className="size-5" />
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 px-4 py-6 lg:px-6">
      <div className="flex flex-col gap-4 rounded-2xl border border-border-subtle bg-surface-1 p-4 sm:flex-row sm:items-center sm:justify-between">
        <form onSubmit={submitSearch} className="flex flex-1 items-center gap-2">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
            <input
              type="search"
              value={searchInput}
              onChange={(event) => setSearchDraft(event.target.value)}
              placeholder="Tìm video theo nội dung, từ khóa hoặc ngữ nghĩa..."
              className="h-10 w-full rounded-lg border border-border-subtle bg-surface-2 pr-3 pl-9 text-sm text-primary placeholder:text-muted outline-none focus:border-brand focus:ring-2 focus:ring-brand/20"
            />
          </div>
          <Button type="submit">Tìm</Button>
        </form>

        {q && (
          <div className="inline-flex items-center gap-1 rounded-full border border-border-subtle bg-surface-2 p-1">
            <button
              type="button"
              onClick={() => void navigate({ to: '/', search: { q, mode: 'hybrid', view: 'grid', tab, page: 1 } })}
              className={cn(
                'inline-flex h-7 items-center gap-1 rounded-full px-3 text-xs font-medium transition-colors',
                mode === 'hybrid' ? 'bg-accent-soft text-accent' : 'text-secondary hover:text-primary',
              )}
            >
              <Sparkles className="size-3.5" /> Hybrid AI
            </button>
            <button
              type="button"
              onClick={() => void navigate({ to: '/', search: { q, mode: 'keyword', view: 'grid', tab, page: 1 } })}
              className={cn(
                'inline-flex h-7 items-center rounded-full px-3 text-xs font-medium transition-colors',
                mode === 'keyword' ? 'bg-surface-3 text-primary' : 'text-secondary hover:text-primary',
              )}
            >
              Từ khóa
            </button>
          </div>
        )}
      </div>

      {(labelsQuery.data?.items ?? []).length > 0 && (
        <div className="flex items-center gap-2 overflow-x-auto pb-1">
          {(labelsQuery.data?.items ?? []).map((label) => (
            <Link key={label.id} to="/labels/$slug" params={{ slug: label.slug }} className="shrink-0">
              <Badge
                tone="neutral"
                className="px-3 py-1 text-xs transition-colors hover:border-brand/40 hover:bg-brand-soft hover:text-brand-hover"
              >
                #{label.name}
              </Badge>
            </Link>
          ))}
        </div>
      )}

      {q && (
        <div className="flex items-center justify-between gap-3 border-b border-border-subtle pb-3">
          <p className="text-sm text-secondary">
            Kết quả cho <strong className="text-primary">“{q}”</strong>
          </p>
          <div className="flex items-center gap-1">
            <Button
              size="sm"
              variant={tab === 'videos' ? 'secondary' : 'ghost'}
              onClick={() => void navigate({ to: '/', search: { q, mode, view: 'grid', tab: 'videos', page: 1 } })}
              leftIcon={<Film className="size-3.5" />}
            >
              Video
            </Button>
            <Button
              size="sm"
              variant={tab === 'users' ? 'secondary' : 'ghost'}
              onClick={() => void navigate({ to: '/', search: { q, mode, view: 'grid', tab: 'users', page: 1 } })}
              leftIcon={<Users className="size-3.5" />}
            >
              Người dùng
            </Button>
          </div>
        </div>
      )}

      {q && tab === 'users' ? (
        usersSearchQuery.isLoading ? (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {Array.from({ length: 6 }).map((_, i) => (
              <Skeleton key={i} className="h-20 rounded-xl" />
            ))}
          </div>
        ) : (usersSearchQuery.data?.items ?? []).length === 0 ? (
          <EmptyState title="Không tìm thấy người dùng phù hợp" />
        ) : (
          <div className="space-y-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {(usersSearchQuery.data?.items ?? []).map((item) => (
                <Link
                  key={item.id}
                  to="/users/$userId"
                  params={{ userId: item.id }}
                  className="rounded-xl border border-border-subtle bg-surface-1 p-4 transition-colors hover:border-border-strong hover:bg-surface-2"
                >
                  <UserIdentity
                    displayName={item.display_name}
                    username={item.username}
                    avatarUrl={item.avatar_url}
                  />
                  {item.bio && <p className="mt-2 line-clamp-2 text-xs text-muted">{item.bio}</p>}
                </Link>
              ))}
            </div>
            <Pagination
              page={usersSearchQuery.data?.page ?? 1}
              totalPages={usersSearchQuery.data?.total_pages ?? 1}
              total={usersSearchQuery.data?.total}
              onPageChange={(nextPage) =>
                void navigate({ to: '/', search: { q, mode, view: 'grid', tab: 'users', page: nextPage } })
              }
              className="rounded-xl border border-border-subtle bg-surface-1"
            />
          </div>
        )
      ) : publicVideosQuery.isLoading ? (
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
          {Array.from({ length: 8 }).map((_, i) => (
            <Skeleton key={i} className="aspect-[9/14] rounded-xl" />
          ))}
        </div>
      ) : (publicVideosQuery.data?.items ?? []).length === 0 ? (
        <EmptyState
          icon={<Film className="size-6" />}
          title={q ? 'Không tìm thấy video phù hợp' : 'Chưa có video công khai nào'}
          description={q ? 'Thử đổi từ khóa hoặc chuyển sang chế độ Hybrid AI.' : undefined}
        />
      ) : (
        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
            {(publicVideosQuery.data?.items ?? []).map((video) => (
              <VideoThumbnailCard
                key={video.id}
                video={video}
                onClick={() => void navigate({ to: '/videos/$videoId', params: { videoId: video.id } })}
              />
            ))}
          </div>
          <Pagination
            page={publicVideosQuery.data?.page ?? 1}
            totalPages={publicVideosQuery.data?.total_pages ?? 1}
            total={publicVideosQuery.data?.total}
            onPageChange={(nextPage) =>
              void navigate({ to: '/', search: { q, mode, view: 'grid', tab: 'videos', page: nextPage } })
            }
            className="rounded-xl border border-border-subtle bg-surface-1"
          />
        </div>
      )}
    </div>
  )
}
