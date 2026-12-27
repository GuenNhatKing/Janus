import { useInfiniteQuery, useQuery, useQueryClient } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { ArrowLeft, ChevronDown, ChevronUp, Film, Search, Sparkles, Upload, Users } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { z } from 'zod'
import { cn } from '@/lib/cn'
import { getErrorMessage } from '@/lib/api-error'
import { clearPinnedScope, hlsPrefetcher, setPinnedVideos } from '@/lib/hls-cache'
import { pageParamSchema } from '@/lib/schemas'
import { useAuth } from '@/features/auth/AuthContext'
import { labelsApi } from '@/features/labels/api'
import { labelKeys, useLabels } from '@/features/labels/hooks'
import { usersApi } from '@/features/users/api'
import { useMyFollowingsIds, userKeys } from '@/features/users/hooks'
import { videosApi } from '@/features/videos/api'
import type { VideoFeedItem, VideoResponse } from '@/features/videos/types'
import {
  useBookmarkedVideoIds,
  useLikedVideoIds,
  useVideoDetail,
  videoKeys,
} from '@/features/videos/hooks'
import { VideoDetailDrawer } from '@/features/videos/components/VideoDetailDrawer'
import { VideoSlide } from '@/features/videos/components/VideoSlide'
import { CommentDrawer } from '@/features/comments/components/CommentDrawer'
import { UserIdentity, VideoThumbnailCard } from '@/components/shared'
import { AlertBanner, Badge, Button, EmptyState, PageLoader, Pagination, Skeleton } from '@/components/ui'

const searchSchema = z.object({
  q: z.string().optional(),
  mode: z.enum(['keyword', 'hybrid']).optional(),
  view: z.enum(['video', 'grid']).optional(),
  tab: z.enum(['videos', 'users']).optional(),
  page: pageParamSchema.optional(),
  videoId: z.string().optional(),
  source: z.enum(['bookmarks', 'liked', 'grid', 'label', 'user']).optional(),
  labelSlug: z.string().optional(),
  userId: z.string().optional(),
  panel: z.enum(['comments', 'details']).optional(),
})

export const Route = createFileRoute('/_app/')({
  validateSearch: (search) => searchSchema.parse(search),
  component: HomeFeedPage,
})

function HomeFeedPage() {
  const {
    q,
    mode = 'hybrid',
    view,
    tab = 'videos',
    page = 1,
    videoId,
    source,
    labelSlug,
    userId,
    panel,
  } = Route.useSearch()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { user, isAuthenticated, isLoading: authLoading } = useAuth()
  const [searchDraft, setSearchDraft] = useState<string | null>(null)
  const searchInput = searchDraft ?? q ?? ''
  const [activeIndex, setActiveIndex] = useState(0)
  const [activePanelState, setActivePanelState] = useState<'comments' | 'details' | null | undefined>(
    undefined,
  )
  const activePanel = activePanelState === undefined ? (panel ?? null) : activePanelState
  const [likeCountsByVideo, setLikeCountsByVideo] = useState<
    Record<string, { count: number; baseServerCount: number }>
  >({})
  const [commentCountsByVideo, setCommentCountsByVideo] = useState<Record<string, number>>({})
  const [followStatesByOwner, setFollowStatesByOwner] = useState<Record<string, boolean>>({})
  const recentVisitedIdsRef = useRef<string[]>([])
  const [isDesktop, setIsDesktop] = useState(() =>
    typeof window !== 'undefined' ? window.matchMedia('(min-width: 1024px)').matches : true,
  )
  const containerRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const mql = window.matchMedia('(min-width: 1024px)')
    const onChange = (event: MediaQueryListEvent) => setIsDesktop(event.matches)
    mql.addEventListener('change', onChange)
    return () => mql.removeEventListener('change', onChange)
  }, [])
  const scrolledVideoKeyRef = useRef<string | null>(null)

  const effectiveView = view === 'video' ? 'video' : q || view === 'grid' ? 'grid' : 'video'
  const isBookmarksVideoFeed = effectiveView === 'video' && source === 'bookmarks'
  const isLikedVideoFeed = effectiveView === 'video' && source === 'liked'
  const isLabelVideoFeed = effectiveView === 'video' && source === 'label' && Boolean(labelSlug)
  const isUserVideoFeed = effectiveView === 'video' && source === 'user' && Boolean(userId)
  const isSearchVideoFeed =
    effectiveView === 'video' &&
    Boolean(q) &&
    !isBookmarksVideoFeed &&
    !isLikedVideoFeed &&
    !isLabelVideoFeed &&
    !isUserVideoFeed
  const isGridVideoFeed = effectiveView === 'video' && !q && source === 'grid'
  const isPublicListVideoFeed = isSearchVideoFeed || isGridVideoFeed
  const isDefaultVideoFeed =
    effectiveView === 'video' &&
    !isPublicListVideoFeed &&
    !isBookmarksVideoFeed &&
    !isLikedVideoFeed &&
    !isLabelVideoFeed &&
    !isUserVideoFeed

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
    enabled: isDefaultVideoFeed && isAuthenticated && !authLoading,
    staleTime: 60_000,
  })

  const guestVerticalQuery = useInfiniteQuery({
    queryKey: ['videos', 'vertical-guest'] as const,
    initialPageParam: 1,
    queryFn: ({ pageParam }) => videosApi.list({ page: pageParam, page_size: 12 }),
    getNextPageParam: (lastPage) => (lastPage.page < lastPage.total_pages ? lastPage.page + 1 : undefined),
    enabled: isDefaultVideoFeed && !isAuthenticated && !authLoading,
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
    enabled: isPublicListVideoFeed || effectiveView === 'grid',
  })

  const bookmarksFeedQuery = useQuery({
    queryKey: userKeys.bookmarks(page),
    queryFn: () => usersApi.getBookmarks({ page, page_size: 12 }),
    enabled: isBookmarksVideoFeed && isAuthenticated && !authLoading,
  })

  const likedFeedQuery = useQuery({
    queryKey: userKeys.liked(page),
    queryFn: () => usersApi.getLikedVideos({ page, page_size: 12 }),
    enabled: isLikedVideoFeed && isAuthenticated && !authLoading,
  })

  const labelFeedQuery = useQuery({
    queryKey: labelKeys.videos(labelSlug ?? '', page),
    queryFn: () => labelsApi.getVideos(labelSlug!, { page, page_size: 16 }),
    enabled: isLabelVideoFeed,
  })

  const userFeedQuery = useQuery({
    queryKey: userKeys.videos(userId ?? '', { page, page_size: 12 }),
    queryFn: () => usersApi.getUserVideos(userId!, { page, page_size: 12 }),
    enabled: isUserVideoFeed,
  })

  const pinnedVideoQuery = useVideoDetail(
    effectiveView === 'video' && isDefaultVideoFeed && videoId ? videoId : null,
  )

  const searchContextKey = `${q ?? ''}|${mode}|${page}`
  const [extraSearchState, setExtraSearchState] = useState<{
    key: string
    items: VideoResponse[]
    nextPage: number | null
  }>({ key: '', items: [], nextPage: null })
  const loadingMoreSearchRef = useRef(false)

  const bookmarksContextKey = `${page}`
  const [extraBookmarksState, setExtraBookmarksState] = useState<{
    key: string
    items: VideoResponse[]
    nextPage: number | null
  }>({ key: '', items: [], nextPage: null })
  const loadingMoreBookmarksRef = useRef(false)

  const likedContextKey = `${page}`
  const [extraLikedState, setExtraLikedState] = useState<{
    key: string
    items: VideoResponse[]
    nextPage: number | null
  }>({ key: '', items: [], nextPage: null })
  const loadingMoreLikedRef = useRef(false)

  const labelContextKey = `${labelSlug ?? ''}|${page}`
  const [extraLabelState, setExtraLabelState] = useState<{
    key: string
    items: VideoResponse[]
    nextPage: number | null
  }>({ key: '', items: [], nextPage: null })
  const loadingMoreLabelRef = useRef(false)

  const userContextKey = `${userId ?? ''}|${page}`
  const [extraUserState, setExtraUserState] = useState<{
    key: string
    items: VideoResponse[]
    nextPage: number | null
  }>({ key: '', items: [], nextPage: null })
  const loadingMoreUserRef = useRef(false)

  const usersSearchQuery = useQuery({
    queryKey: ['users', 'list', { page, page_size: 12, search: q }],
    queryFn: () => usersApi.list({ page, page_size: 12, search: q }),
    enabled: Boolean(q) && tab === 'users' && effectiveView === 'grid',
  })

  const verticalItems = useMemo<Array<VideoFeedItem | VideoResponse>>(() => {
    if (isBookmarksVideoFeed) {
      const base = bookmarksFeedQuery.data?.items ?? []
      const extra = extraBookmarksState.key === bookmarksContextKey ? extraBookmarksState.items : []
      if (extra.length === 0) return base
      const seen = new Set(base.map((item) => item.id))
      return [...base, ...extra.filter((item) => !seen.has(item.id))]
    }
    if (isLikedVideoFeed) {
      const base = likedFeedQuery.data?.items ?? []
      const extra = extraLikedState.key === likedContextKey ? extraLikedState.items : []
      if (extra.length === 0) return base
      const seen = new Set(base.map((item) => item.id))
      return [...base, ...extra.filter((item) => !seen.has(item.id))]
    }
    if (isLabelVideoFeed) {
      const base = labelFeedQuery.data?.items ?? []
      const extra = extraLabelState.key === labelContextKey ? extraLabelState.items : []
      if (extra.length === 0) return base
      const seen = new Set(base.map((item) => item.id))
      return [...base, ...extra.filter((item) => !seen.has(item.id))]
    }
    if (isUserVideoFeed) {
      const base = userFeedQuery.data?.items ?? []
      const extra = extraUserState.key === userContextKey ? extraUserState.items : []
      if (extra.length === 0) return base
      const seen = new Set(base.map((item) => item.id))
      return [...base, ...extra.filter((item) => !seen.has(item.id))]
    }
    if (isPublicListVideoFeed) {
      const base = publicVideosQuery.data?.items ?? []
      const extra = extraSearchState.key === searchContextKey ? extraSearchState.items : []
      if (extra.length === 0) return base
      const seen = new Set(base.map((item) => item.id))
      return [...base, ...extra.filter((item) => !seen.has(item.id))]
    }
    const baseFeed = isAuthenticated
      ? feedItems.length > 0
        ? feedItems
        : (feedQuery.data?.items ?? [])
      : (guestVerticalQuery.data?.pages.flatMap((p) => p.items) ?? [])

    const pinned = pinnedVideoQuery.data
    if (pinned && videoId && !baseFeed.some((item) => item.id === pinned.id)) {
      return [pinned, ...baseFeed]
    }
    return baseFeed
  }, [
    isBookmarksVideoFeed,
    bookmarksFeedQuery.data?.items,
    extraBookmarksState,
    bookmarksContextKey,
    isLikedVideoFeed,
    likedFeedQuery.data?.items,
    extraLikedState,
    likedContextKey,
    isLabelVideoFeed,
    labelFeedQuery.data?.items,
    extraLabelState,
    labelContextKey,
    isUserVideoFeed,
    userFeedQuery.data?.items,
    extraUserState,
    userContextKey,
    isPublicListVideoFeed,
    publicVideosQuery.data?.items,
    extraSearchState,
    searchContextKey,
    isAuthenticated,
    feedItems,
    feedQuery.data?.items,
    guestVerticalQuery.data?.pages,
    pinnedVideoQuery.data,
    videoId,
  ])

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

  const loadMoreSearchFeed = useCallback(async () => {
    const initialData = publicVideosQuery.data
    if (!initialData || loadingMoreSearchRef.current) return
    const currentNextPage =
      extraSearchState.key === searchContextKey
        ? extraSearchState.nextPage
        : initialData.page < initialData.total_pages
          ? initialData.page + 1
          : null
    if (!currentNextPage) return
    loadingMoreSearchRef.current = true
    try {
      const next = await videosApi.list({
        page: currentNextPage,
        page_size: 16,
        search: q,
        search_mode: q ? mode : 'keyword',
      })
      const nextPageAfter = next.page < next.total_pages ? next.page + 1 : null
      setExtraSearchState((prev) => {
        const existing = prev.key === searchContextKey ? prev.items : []
        const seen = new Set([...initialData.items, ...existing].map((item) => item.id))
        const unique = next.items.filter((item) => !seen.has(item.id))
        return {
          key: searchContextKey,
          items: [...existing, ...unique],
          nextPage: nextPageAfter,
        }
      })
    } finally {
      loadingMoreSearchRef.current = false
    }
  }, [extraSearchState, mode, publicVideosQuery.data, q, searchContextKey])

  const loadMoreBookmarksFeed = useCallback(async () => {
    const initialData = bookmarksFeedQuery.data
    if (!initialData || loadingMoreBookmarksRef.current) return
    const currentNextPage =
      extraBookmarksState.key === bookmarksContextKey
        ? extraBookmarksState.nextPage
        : initialData.page < initialData.total_pages
          ? initialData.page + 1
          : null
    if (!currentNextPage) return
    loadingMoreBookmarksRef.current = true
    try {
      const next = await usersApi.getBookmarks({ page: currentNextPage, page_size: 12 })
      const nextPageAfter = next.page < next.total_pages ? next.page + 1 : null
      setExtraBookmarksState((prev) => {
        const existing = prev.key === bookmarksContextKey ? prev.items : []
        const seen = new Set([...initialData.items, ...existing].map((item) => item.id))
        const unique = next.items.filter((item) => !seen.has(item.id))
        return {
          key: bookmarksContextKey,
          items: [...existing, ...unique],
          nextPage: nextPageAfter,
        }
      })
    } finally {
      loadingMoreBookmarksRef.current = false
    }
  }, [bookmarksContextKey, bookmarksFeedQuery.data, extraBookmarksState])

  const loadMoreLikedFeed = useCallback(async () => {
    const initialData = likedFeedQuery.data
    if (!initialData || loadingMoreLikedRef.current) return
    const currentNextPage =
      extraLikedState.key === likedContextKey
        ? extraLikedState.nextPage
        : initialData.page < initialData.total_pages
          ? initialData.page + 1
          : null
    if (!currentNextPage) return
    loadingMoreLikedRef.current = true
    try {
      const next = await usersApi.getLikedVideos({ page: currentNextPage, page_size: 12 })
      const nextPageAfter = next.page < next.total_pages ? next.page + 1 : null
      setExtraLikedState((prev) => {
        const existing = prev.key === likedContextKey ? prev.items : []
        const seen = new Set([...initialData.items, ...existing].map((item) => item.id))
        const unique = next.items.filter((item) => !seen.has(item.id))
        return {
          key: likedContextKey,
          items: [...existing, ...unique],
          nextPage: nextPageAfter,
        }
      })
    } finally {
      loadingMoreLikedRef.current = false
    }
  }, [extraLikedState, likedContextKey, likedFeedQuery.data])

  const loadMoreLabelFeed = useCallback(async () => {
    const initialData = labelFeedQuery.data
    if (!initialData || !labelSlug || loadingMoreLabelRef.current) return
    const currentNextPage =
      extraLabelState.key === labelContextKey
        ? extraLabelState.nextPage
        : initialData.page < initialData.total_pages
          ? initialData.page + 1
          : null
    if (!currentNextPage) return
    loadingMoreLabelRef.current = true
    try {
      const next = await labelsApi.getVideos(labelSlug, { page: currentNextPage, page_size: 16 })
      const nextPageAfter = next.page < next.total_pages ? next.page + 1 : null
      setExtraLabelState((prev) => {
        const existing = prev.key === labelContextKey ? prev.items : []
        const seen = new Set([...initialData.items, ...existing].map((item) => item.id))
        const unique = next.items.filter((item) => !seen.has(item.id))
        return {
          key: labelContextKey,
          items: [...existing, ...unique],
          nextPage: nextPageAfter,
        }
      })
    } finally {
      loadingMoreLabelRef.current = false
    }
  }, [extraLabelState, labelContextKey, labelFeedQuery.data, labelSlug])

  const loadMoreUserFeed = useCallback(async () => {
    const initialData = userFeedQuery.data
    if (!initialData || !userId || loadingMoreUserRef.current) return
    const currentNextPage =
      extraUserState.key === userContextKey
        ? extraUserState.nextPage
        : initialData.page < initialData.total_pages
          ? initialData.page + 1
          : null
    if (!currentNextPage) return
    loadingMoreUserRef.current = true
    try {
      const next = await usersApi.getUserVideos(userId, { page: currentNextPage, page_size: 12 })
      const nextPageAfter = next.page < next.total_pages ? next.page + 1 : null
      setExtraUserState((prev) => {
        const existing = prev.key === userContextKey ? prev.items : []
        const seen = new Set([...initialData.items, ...existing].map((item) => item.id))
        const unique = next.items.filter((item) => !seen.has(item.id))
        return {
          key: userContextKey,
          items: [...existing, ...unique],
          nextPage: nextPageAfter,
        }
      })
    } finally {
      loadingMoreUserRef.current = false
    }
  }, [extraUserState, userContextKey, userFeedQuery.data, userId])

  useEffect(() => {
    if (effectiveView !== 'video' || verticalItems.length === 0) return
    if (activeIndex < verticalItems.length - 3) return
    if (isBookmarksVideoFeed) {
      void loadMoreBookmarksFeed()
    } else if (isLikedVideoFeed) {
      void loadMoreLikedFeed()
    } else if (isLabelVideoFeed) {
      void loadMoreLabelFeed()
    } else if (isUserVideoFeed) {
      void loadMoreUserFeed()
    } else if (isPublicListVideoFeed) {
      void loadMoreSearchFeed()
    } else if (isDefaultVideoFeed) {
      if (isAuthenticated) {
        if (feedHasMore && !feedLoadingMore && feedQuery.data) {
          void loadMoreAuthFeed()
        }
      } else if (guestVerticalQuery.hasNextPage && !guestVerticalQuery.isFetchingNextPage) {
        void guestVerticalQuery.fetchNextPage()
      }
    }
  }, [
    activeIndex,
    effectiveView,
    verticalItems.length,
    isBookmarksVideoFeed,
    isLikedVideoFeed,
    isLabelVideoFeed,
    isUserVideoFeed,
    isPublicListVideoFeed,
    isDefaultVideoFeed,
    isAuthenticated,
    feedHasMore,
    feedLoadingMore,
    feedQuery.data,
    loadMoreAuthFeed,
    loadMoreBookmarksFeed,
    loadMoreLikedFeed,
    loadMoreLabelFeed,
    loadMoreUserFeed,
    loadMoreSearchFeed,
    guestVerticalQuery,
  ])

  // Preload the opening segment for every fetched video and pin the last 10 watched videos in memory.
  useEffect(() => {
    if (effectiveView !== 'video' || verticalItems.length === 0) {
      hlsPrefetcher.cancelScope('feed')
      clearPinnedScope('feed-heads')
      clearPinnedScope('feed-recent')
      return
    }

    const clampedActive = Math.max(0, Math.min(verticalItems.length - 1, activeIndex))
    const activeItem = verticalItems[clampedActive]
    if (activeItem) {
      const nextVisited = [
        activeItem.id,
        ...recentVisitedIdsRef.current.filter((id) => id !== activeItem.id),
      ].slice(0, 10)
      recentVisitedIdsRef.current = nextVisited
    }

    const windowStart = Math.max(0, clampedActive - 10)
    const windowEnd = Math.min(verticalItems.length - 1, clampedActive + 2)
    const recentPinned = new Set<string>(recentVisitedIdsRef.current)
    for (let i = windowStart; i <= windowEnd; i += 1) {
      recentPinned.add(verticalItems[i].id)
    }

    setPinnedVideos('feed-recent', recentPinned)
    setPinnedVideos(
      'feed-heads',
      verticalItems.map((item) => item.id),
    )

    hlsPrefetcher.cancelScope('feed')
    const ordered: Array<{ item: VideoFeedItem | VideoResponse; priority: number }> = []
    let priority = 0
    for (let i = clampedActive; i < verticalItems.length; i += 1) {
      ordered.push({ item: verticalItems[i], priority })
      priority += 1
    }
    for (let i = clampedActive - 1; i >= 0; i -= 1) {
      ordered.push({ item: verticalItems[i], priority })
      priority += 1
    }

    for (const { item, priority: taskPriority } of ordered) {
      const embeddedUrl = 'playback_url' in item ? item.playback_url : undefined
      hlsPrefetcher.enqueue({
        scope: 'feed',
        videoId: item.id,
        priority: taskPriority,
        includeHead: true,
        resolvePlaybackUrl: async () => {
          if (embeddedUrl) return embeddedUrl
          const playback = await queryClient.fetchQuery({
            queryKey: videoKeys.playback(item.id),
            queryFn: () => videosApi.getPlayback(item.id),
            staleTime: 25 * 60_000,
          })
          return playback.playback_url
        },
      })
    }
  }, [activeIndex, effectiveView, queryClient, verticalItems])

  useEffect(() => {
    return () => {
      hlsPrefetcher.cancelScope('feed')
      clearPinnedScope('feed-heads')
      clearPinnedScope('feed-recent')
    }
  }, [])

  useEffect(() => {
    if (effectiveView !== 'video' || !videoId || verticalItems.length === 0) return
    const key = `${source ?? 'feed'}|${labelSlug ?? ''}|${userId ?? ''}|${q ?? ''}|${mode}|${page}|${videoId}`
    if (scrolledVideoKeyRef.current === key) return
    const targetIdx = verticalItems.findIndex((item) => item.id === videoId)
    if (targetIdx === -1) return
    const container = containerRef.current
    if (!container) return
    const slides = container.querySelectorAll('article')
    const targetSlide = slides[targetIdx]
    if (!targetSlide) return
    scrolledVideoKeyRef.current = key
    targetSlide.scrollIntoView({ behavior: 'auto', block: 'start' })
    setActiveIndex(targetIdx)
  }, [effectiveView, labelSlug, mode, page, q, source, userId, verticalItems, videoId])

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

  function togglePanel(target: 'comments' | 'details'): void {
    setActivePanelState((prev) => {
      const current = prev === undefined ? (panel ?? null) : prev
      return current === target ? null : target
    })
  }

  if (effectiveView === 'video') {
    const isLoading = isBookmarksVideoFeed
      ? authLoading || bookmarksFeedQuery.isLoading
      : isLikedVideoFeed
        ? authLoading || likedFeedQuery.isLoading
        : isLabelVideoFeed
          ? labelFeedQuery.isLoading
          : isUserVideoFeed
            ? userFeedQuery.isLoading
            : isPublicListVideoFeed
              ? publicVideosQuery.isLoading
              : authLoading ||
                (Boolean(videoId) && pinnedVideoQuery.isLoading && verticalItems.length === 0) ||
                (isAuthenticated ? feedQuery.isLoading : guestVerticalQuery.isLoading)
    const activeError = isBookmarksVideoFeed
      ? bookmarksFeedQuery.error
      : isLikedVideoFeed
        ? likedFeedQuery.error
        : isLabelVideoFeed
          ? labelFeedQuery.error
          : isUserVideoFeed
            ? userFeedQuery.error
            : isPublicListVideoFeed
              ? publicVideosQuery.error
              : isAuthenticated
                ? feedQuery.error
                : guestVerticalQuery.error

    if (isLoading) return <PageLoader label="Đang tải luồng video…" />

    if (activeError) {
      return (
        <div className="mx-auto flex max-w-lg flex-col items-center gap-4 px-4 py-16">
          <AlertBanner>{getErrorMessage(activeError, 'Không tải được danh sách video.')}</AlertBanner>
          <Button
            variant="ghost"
            onClick={() =>
              isBookmarksVideoFeed
                ? bookmarksFeedQuery.refetch()
                : isLikedVideoFeed
                  ? likedFeedQuery.refetch()
                  : isLabelVideoFeed
                    ? labelFeedQuery.refetch()
                    : isUserVideoFeed
                      ? userFeedQuery.refetch()
                      : isPublicListVideoFeed
                        ? publicVideosQuery.refetch()
                        : isAuthenticated
                          ? feedQuery.refetch()
                          : guestVerticalQuery.refetch()
            }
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
            title={
              isBookmarksVideoFeed
                ? 'Bạn chưa lưu video nào'
                : isLikedVideoFeed
                  ? 'Bạn chưa thích video nào'
                  : isLabelVideoFeed
                    ? 'Chưa có video nào thuộc nhãn này'
                    : isUserVideoFeed
                      ? 'Người dùng này chưa có video công khai nào'
                      : isSearchVideoFeed
                        ? 'Không tìm thấy video phù hợp'
                        : 'Chưa có video nào để phát'
            }
            description={
              isBookmarksVideoFeed
                ? 'Hãy lưu các video yêu thích từ trang feed để xem lại tại đây.'
                : isSearchVideoFeed
                  ? 'Thử đổi từ khóa hoặc quay lại trang tìm kiếm.'
                  : 'Hãy tải video đầu tiên lên Janus hoặc chuyển sang chế độ xem lưới để khám phá.'
            }
            action={
              isBookmarksVideoFeed ? (
                <Link to="/profile" search={{ tab: 'bookmarks', page }}>
                  <Button variant="secondary" leftIcon={<ArrowLeft className="size-4" />}>
                    Quay lại Đã lưu
                  </Button>
                </Link>
              ) : isLikedVideoFeed ? (
                <Link to="/profile" search={{ tab: 'liked', page }}>
                  <Button variant="secondary" leftIcon={<ArrowLeft className="size-4" />}>
                    Quay lại Đã thích
                  </Button>
                </Link>
              ) : isLabelVideoFeed && labelSlug ? (
                <Link to="/labels/$slug" params={{ slug: labelSlug }} search={{ page }}>
                  <Button variant="secondary" leftIcon={<ArrowLeft className="size-4" />}>
                    Quay lại nhãn
                  </Button>
                </Link>
              ) : isUserVideoFeed && userId ? (
                <Link to="/users/$userId" params={{ userId }} search={{ page }}>
                  <Button variant="secondary" leftIcon={<ArrowLeft className="size-4" />}>
                    Quay lại hồ sơ
                  </Button>
                </Link>
              ) : isSearchVideoFeed ? (
                <Link to="/" search={{ q, mode, view: 'grid', tab: 'videos', page }}>
                  <Button variant="secondary" leftIcon={<ArrowLeft className="size-4" />}>
                    Quay lại tìm kiếm
                  </Button>
                </Link>
              ) : (
                <Link to={isAuthenticated ? '/upload' : '/login'}>
                  <Button leftIcon={<Upload className="size-4" />}>
                    {isAuthenticated ? 'Tải video lên' : 'Đăng nhập ngay'}
                  </Button>
                </Link>
              )
            }
          />
        </div>
      )
    }

    const activeVideo = verticalItems[activeIndex] ?? verticalItems[0]
    const activeFeedItem = 'playback_url' in activeVideo ? (activeVideo as VideoFeedItem) : null
    const activeLikeEntry = likeCountsByVideo[activeVideo.id]
    const activeLikeCount =
      activeLikeEntry && activeVideo.like_count === activeLikeEntry.baseServerCount
        ? activeLikeEntry.count
        : activeVideo.like_count
    const activeCommentCount = commentCountsByVideo[activeVideo.id] ?? activeVideo.comment_count
    const activeFollowing =
      followStatesByOwner[activeVideo.owner_id] ??
      followingsQuery.data?.has(activeVideo.owner_id) ??
      false

    const showBackButton =
      isSearchVideoFeed ||
      isGridVideoFeed ||
      isBookmarksVideoFeed ||
      isLikedVideoFeed ||
      isLabelVideoFeed ||
      isUserVideoFeed

    return (
      <div className="relative flex h-[calc(100dvh-124px)] w-full lg:h-[calc(100dvh-60px)]">
        <div className="relative min-w-0 flex-1">
          {showBackButton && (
            <div className="absolute top-3 left-3 z-20 lg:top-4 lg:left-5">
              {isBookmarksVideoFeed ? (
                <Link
                  to="/profile"
                  search={{ tab: 'bookmarks', page }}
                  className="inline-flex items-center gap-1.5 rounded-full border border-border-subtle bg-surface-1/90 px-3 py-1.5 text-xs font-medium text-primary shadow-md backdrop-blur-xs transition-colors hover:border-border-strong hover:bg-surface-2"
                >
                  <ArrowLeft className="size-3.5" />
                  <span>Đã lưu</span>
                </Link>
              ) : isLikedVideoFeed ? (
                <Link
                  to="/profile"
                  search={{ tab: 'liked', page }}
                  className="inline-flex items-center gap-1.5 rounded-full border border-border-subtle bg-surface-1/90 px-3 py-1.5 text-xs font-medium text-primary shadow-md backdrop-blur-xs transition-colors hover:border-border-strong hover:bg-surface-2"
                >
                  <ArrowLeft className="size-3.5" />
                  <span>Đã thích</span>
                </Link>
              ) : isLabelVideoFeed && labelSlug ? (
                <Link
                  to="/labels/$slug"
                  params={{ slug: labelSlug }}
                  search={{ page }}
                  className="inline-flex max-w-[240px] items-center gap-1.5 rounded-full border border-border-subtle bg-surface-1/90 px-3 py-1.5 text-xs font-medium text-primary shadow-md backdrop-blur-xs transition-colors hover:border-border-strong hover:bg-surface-2"
                >
                  <ArrowLeft className="size-3.5 shrink-0" />
                  <span className="truncate">#{labelSlug}</span>
                </Link>
              ) : isUserVideoFeed && userId ? (
                <Link
                  to="/users/$userId"
                  params={{ userId }}
                  search={{ page }}
                  className="inline-flex items-center gap-1.5 rounded-full border border-border-subtle bg-surface-1/90 px-3 py-1.5 text-xs font-medium text-primary shadow-md backdrop-blur-xs transition-colors hover:border-border-strong hover:bg-surface-2"
                >
                  <ArrowLeft className="size-3.5" />
                  <span>Hồ sơ</span>
                </Link>
              ) : isSearchVideoFeed ? (
                <Link
                  to="/"
                  search={{ q, mode, view: 'grid', tab: 'videos', page }}
                  className="inline-flex max-w-[240px] items-center gap-1.5 rounded-full border border-border-subtle bg-surface-1/90 px-3 py-1.5 text-xs font-medium text-primary shadow-md backdrop-blur-xs transition-colors hover:border-border-strong hover:bg-surface-2"
                >
                  <ArrowLeft className="size-3.5 shrink-0" />
                  <span className="truncate">Kết quả: “{q}”</span>
                </Link>
              ) : (
                <Link
                  to="/"
                  search={{ view: 'grid', tab: 'videos', page }}
                  className="inline-flex items-center gap-1.5 rounded-full border border-border-subtle bg-surface-1/90 px-3 py-1.5 text-xs font-medium text-primary shadow-md backdrop-blur-xs transition-colors hover:border-border-strong hover:bg-surface-2"
                >
                  <ArrowLeft className="size-3.5" />
                  <span>Quay lại lưới</span>
                </Link>
              )}
            </div>
          )}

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
                  shouldKeepLoaded={idx >= activeIndex - 10 && idx <= activeIndex + 2}
                  initialLiked={likedIdsQuery.data?.has(item.id) ?? false}
                  initialBookmarked={bookmarkedIdsQuery.data?.has(item.id) ?? false}
                  initialFollowing={
                    followStatesByOwner[item.owner_id] ??
                    followingsQuery.data?.has(item.owner_id) ??
                    false
                  }
                  commentCount={commentCountsByVideo[item.id] ?? item.comment_count}
                  commentsOpen={activePanel === 'comments' && idx === activeIndex}
                  detailsOpen={activePanel === 'details' && idx === activeIndex}
                  onToggleComments={() => togglePanel('comments')}
                  onToggleDetails={() => togglePanel('details')}
                  onLikeStateChange={(id, state) =>
                    setLikeCountsByVideo((prev) => {
                      if (!state) {
                        if (!(id in prev)) return prev
                        const next = { ...prev }
                        delete next[id]
                        return next
                      }
                      return { ...prev, [id]: state }
                    })
                  }
                  onCommentCountChange={(id, total) =>
                    setCommentCountsByVideo((prev) =>
                      prev[id] === total ? prev : { ...prev, [id]: total },
                    )
                  }
                  onFollowStateChange={(ownerId, nextFollowing) =>
                    setFollowStatesByOwner((prev) => ({ ...prev, [ownerId]: nextFollowing }))
                  }
                />
              )
            })}
          </div>
        </div>

        {activePanel && activeVideo && (
          isDesktop ? (
            <aside className="mr-16 flex h-full w-[380px] shrink-0 py-4 xl:mr-20 xl:w-[460px] 2xl:w-[520px]">
              {activePanel === 'comments' ? (
                <CommentDrawer
                  key={`comments-${activeVideo.id}`}
                  open
                  variant="panel"
                  videoId={activeVideo.id}
                  allowComments={activeVideo.allow_comments}
                  commentCount={activeCommentCount}
                  onTotalChange={(id, total) =>
                    setCommentCountsByVideo((prev) =>
                      prev[id] === total ? prev : { ...prev, [id]: total },
                    )
                  }
                  onClose={() => setActivePanelState(null)}
                />
              ) : (
                <VideoDetailDrawer
                  key={`details-${activeVideo.id}`}
                  open
                  variant="panel"
                  video={activeVideo}
                  owner={activeFeedItem?.owner}
                  labels={activeFeedItem?.labels}
                  likeCount={activeLikeCount}
                  following={activeFollowing}
                  onClose={() => setActivePanelState(null)}
                />
              )}
            </aside>
          ) : activePanel === 'comments' ? (
            <CommentDrawer
              key={`mobile-comments-${activeVideo.id}`}
              open
              variant="drawer"
              videoId={activeVideo.id}
              allowComments={activeVideo.allow_comments}
              commentCount={activeCommentCount}
              onTotalChange={(id, total) =>
                setCommentCountsByVideo((prev) =>
                  prev[id] === total ? prev : { ...prev, [id]: total },
                )
              }
              onClose={() => setActivePanelState(null)}
            />
          ) : (
            <VideoDetailDrawer
              key={`mobile-details-${activeVideo.id}`}
              open
              variant="drawer"
              video={activeVideo}
              owner={activeFeedItem?.owner}
              labels={activeFeedItem?.labels}
              likeCount={activeLikeCount}
              following={activeFollowing}
              onClose={() => setActivePanelState(null)}
            />
          )
        )}

        <div className="absolute right-5 top-1/2 z-20 hidden -translate-y-1/2 flex-col gap-3 md:flex">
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
              placeholder="Tìm video, chủ đề, người dùng..."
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
              <Sparkles className="size-3.5" /> Thông minh
            </button>
            <button
              type="button"
              onClick={() => void navigate({ to: '/', search: { q, mode: 'keyword', view: 'grid', tab, page: 1 } })}
              className={cn(
                'inline-flex h-7 items-center gap-1 rounded-full px-3 text-xs font-medium transition-colors',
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
          description={q ? 'Thử đổi từ khóa hoặc chuyển sang chế độ Thông minh.' : undefined}
        />
      ) : (
        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
            {(publicVideosQuery.data?.items ?? []).map((video) => (
              <VideoThumbnailCard
                key={video.id}
                video={video}
                onClick={() =>
                  void navigate({
                    to: '/',
                    search: {
                      q,
                      mode: q ? mode : undefined,
                      view: 'video',
                      videoId: video.id,
                      page,
                      source: q ? undefined : 'grid',
                    },
                  })
                }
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
