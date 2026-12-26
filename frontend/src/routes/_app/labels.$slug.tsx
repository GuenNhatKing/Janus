import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { ArrowLeft, Hash } from 'lucide-react'
import { z } from 'zod'
import { pageParamSchema } from '@/lib/schemas'
import { getErrorMessage } from '@/lib/api-error'
import { labelsApi } from '@/features/labels/api'
import { labelKeys } from '@/features/labels/hooks'
import { VideoThumbnailCard } from '@/components/shared'
import { AlertBanner, EmptyState, PageLoader, Pagination } from '@/components/ui'

const searchSchema = z.object({
  page: pageParamSchema.optional(),
})

export const Route = createFileRoute('/_app/labels/$slug')({
  validateSearch: (search) => searchSchema.parse(search),
  component: LabelVideosPage,
})

function LabelVideosPage() {
  const { slug } = Route.useParams()
  const { page = 1 } = Route.useSearch()
  const navigate = useNavigate()

  const labelQuery = useQuery({
    queryKey: labelKeys.detail(slug),
    queryFn: () => labelsApi.getBySlug(slug),
  })

  const videosQuery = useQuery({
    queryKey: labelKeys.videos(slug, page),
    queryFn: () => labelsApi.getVideos(slug, { page, page_size: 16 }),
  })

  if (labelQuery.isLoading || videosQuery.isLoading) return <PageLoader label="Đang tải video theo nhãn…" />

  if (labelQuery.isError) {
    return (
      <div className="mx-auto max-w-3xl space-y-4 px-4 py-10">
        <AlertBanner>{getErrorMessage(labelQuery.error, 'Không tìm thấy nhãn.')}</AlertBanner>
        <Link to="/" search={{ view: 'grid' }} className="inline-flex items-center gap-1.5 text-sm text-secondary hover:text-primary">
          <ArrowLeft className="size-4" /> Quay lại khám phá
        </Link>
      </div>
    )
  }

  const label = labelQuery.data
  const videos = videosQuery.data?.items ?? []

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 px-4 py-6 lg:px-6">
      <div className="space-y-2">
        <Link to="/" search={{ view: 'grid' }} className="inline-flex items-center gap-1.5 text-xs text-secondary hover:text-primary">
          <ArrowLeft className="size-3.5" /> Khám phá
        </Link>
        <div className="flex items-center gap-3">
          <span className="grid size-11 place-items-center rounded-xl bg-brand-soft text-brand">
            <Hash className="size-5" />
          </span>
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-primary">{label?.name ?? slug}</h1>
            {label?.description && <p className="text-sm text-secondary">{label.description}</p>}
          </div>
        </div>
      </div>

      {videos.length === 0 ? (
        <EmptyState title="Chưa có video nào thuộc nhãn này" />
      ) : (
        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
            {videos.map((video) => (
              <VideoThumbnailCard
                key={video.id}
                video={video}
                onClick={() =>
                  void navigate({
                    to: '/',
                    search: {
                      source: 'label',
                      labelSlug: slug,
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
              void navigate({ to: '/labels/$slug', params: { slug }, search: { page: nextPage } })
            }
            className="rounded-xl border border-border-subtle bg-surface-1"
          />
        </div>
      )}
    </div>
  )
}
