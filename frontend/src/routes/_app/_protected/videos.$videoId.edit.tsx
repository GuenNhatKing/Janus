import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { ArrowLeft, ImagePlus, Trash2, UploadCloud } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { uploadToPresignedUrl } from '@/lib/api-client'
import { getErrorMessage } from '@/lib/api-error'
import {
  isPendingVideoStatus,
  AppealStatus,
  VIDEO_STATUS_META,
  VideoStatus,
  VideoVisibility,
} from '@/lib/enum-labels'
import { thumbnailFileSchema, VIDEO_CAPTION_MAX_LENGTH, videoFileSchema } from '@/lib/schemas'
import { useZodForm } from '@/lib/use-zod-form'
import { useAuth } from '@/features/auth/AuthContext'
import { usersApi } from '@/features/users/api'
import { userKeys } from '@/features/users/hooks'
import { videosApi } from '@/features/videos/api'
import { useVideoDetail, useVideoLabels, useVideoPlayback, videoKeys } from '@/features/videos/hooks'
import { videoMetadataSchema } from '@/features/videos/schemas'
import { AppealModal } from '@/features/videos/components/AppealModal'
import { VideoAIModerationCard } from '@/features/videos/components/VideoAIModerationCard'
import { LabelMultiSelect } from '@/features/labels/components/LabelMultiSelect'
import { HlsVideoPlayer } from '@/components/shared'
import {
  AlertBanner,
  Button,
  Card,
  CardBody,
  CardHeader,
  ConfirmDialog,
  FormField,
  Input,
  PageLoader,
  Select,
  StatusBadge,
  Switch,
  Textarea,
  useToast,
} from '@/components/ui'

export const Route = createFileRoute('/_app/_protected/videos/$videoId/edit')({
  component: EditVideoPage,
})

function EditVideoPage() {
  const { videoId } = Route.useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const toast = useToast()
  const { user } = useAuth()
  const thumbInputRef = useRef<HTMLInputElement>(null)
  const videoInputRef = useRef<HTMLInputElement>(null)

  const videoQuery = useVideoDetail(videoId, {
    refetchInterval: (query) => {
      const status = query.state.data?.status
      if (status && status !== VideoStatus.UPLOADING && isPendingVideoStatus(status)) return 3000
      return false
    },
  })
  const video = videoQuery.data
  const myAppealQuery = useQuery({
    queryKey: userKeys.appealForVideo(videoId),
    queryFn: () => usersApi.getMyAppeals({ page: 1, page_size: 1, video_id: videoId }),
    enabled: video?.status === VideoStatus.REJECTED,
  })
  const hasOpenAppeal = myAppealQuery.data?.items.some(
    (appeal) => appeal.status === AppealStatus.OPEN,
  ) ?? false
  const playbackQuery = useVideoPlayback(videoId, Boolean(video?.hls_master_path))
  const labelsQuery = useVideoLabels(videoId, Boolean(video))

  const [labelIdsOverride, setLabelIdsOverride] = useState<string[] | null>(null)
  const labelIds = labelIdsOverride ?? (labelsQuery.data?.labels.map((label) => label.id) ?? [])
  const [saving, setSaving] = useState(false)
  const [thumbBusy, setThumbBusy] = useState(false)
  const [uploadingVideo, setUploadingVideo] = useState(false)
  const [uploadProgress, setUploadProgress] = useState(0)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [appealOpen, setAppealOpen] = useState(false)
  const [seekRequest, setSeekRequest] = useState<{
    time: number
    endTime?: number | null
    autoPlay?: boolean
    seq: number
  } | null>(null)

  function handleSeekToRange(startMs: number, endMs: number): void {
    const startSec = Math.max(0, startMs) / 1000
    const endSec = Math.max(0, endMs) / 1000
    const hasRange = endSec > startSec
    setSeekRequest((prev) => ({
      time: startSec,
      endTime: hasRange ? endSec : null,
      autoPlay: true,
      seq: (prev?.seq ?? 0) + 1,
    }))
  }

  const form = useZodForm(videoMetadataSchema, {
    caption: '',
    description: '',
    visibility: VideoVisibility.PUBLIC,
    allow_comments: true,
  })

  useEffect(() => {
    if (!video) return
    form.reset({
      caption: video.caption ?? '',
      description: video.description ?? '',
      visibility: video.visibility,
      allow_comments: video.allow_comments,
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [video?.id])

  const deleteMutation = useMutation({
    mutationFn: () => videosApi.remove(videoId),
    onSuccess: () => {
      toast.success('Đã xóa video.')
      void queryClient.invalidateQueries({ queryKey: ['users'] })
      void navigate({ to: '/profile' })
    },
    onError: (err) => toast.error(getErrorMessage(err, 'Không thể xóa video.')),
  })

  if (videoQuery.isLoading) return <PageLoader label="Đang tải thông tin video…" />
  if (videoQuery.isError || !video) {
    return (
      <div className="mx-auto max-w-2xl space-y-4 px-4 py-10">
        <AlertBanner>{getErrorMessage(videoQuery.error, 'Không tìm thấy video.')}</AlertBanner>
        <Link to="/profile">
          <Button variant="ghost">Quay lại hồ sơ</Button>
        </Link>
      </div>
    )
  }

  if (user && video.owner_id !== user.id) {
    return (
      <div className="mx-auto max-w-2xl px-4 py-10">
        <AlertBanner>Bạn không có quyền chỉnh sửa video này.</AlertBanner>
      </div>
    )
  }

  async function handleSave(event: FormEvent): Promise<void> {
    event.preventDefault()
    const data = form.validate()
    if (!data) return
    setSaving(true)
    try {
      await videosApi.update(videoId, {
        caption: data.caption.trim() || null,
        description: data.description.trim() || null,
        visibility: data.visibility,
        allow_comments: data.allow_comments,
      })
      if (labelIdsOverride !== null) {
        await videosApi.updateLabels(videoId, labelIdsOverride)
        await queryClient.invalidateQueries({ queryKey: videoKeys.labels(videoId) })
      }
      await queryClient.invalidateQueries({ queryKey: videoKeys.detail(videoId) })
      toast.success('Đã lưu thay đổi video.')
    } catch (error) {
      form.applyApiError(error, 'Không thể cập nhật video.')
    } finally {
      setSaving(false)
    }
  }

  async function handleThumbnailChange(file: File | undefined): Promise<void> {
    if (!file) return
    const parsed = thumbnailFileSchema.safeParse(file)
    if (!parsed.success) {
      toast.error(parsed.error.issues[0]?.message ?? 'Ảnh bìa không hợp lệ.')
      return
    }
    setThumbBusy(true)
    try {
      await videosApi.uploadThumbnail(videoId, parsed.data)
      await queryClient.invalidateQueries({ queryKey: videoKeys.detail(videoId) })
      toast.success('Đã tải ảnh bìa lên. Ảnh của bạn sẽ được áp dụng sau khi hoàn tất kiểm duyệt.')
    } catch (error) {
      toast.error(getErrorMessage(error, 'Không thể tải ảnh bìa.'))
    } finally {
      setThumbBusy(false)
      if (thumbInputRef.current) thumbInputRef.current.value = ''
    }
  }

  async function handleResumeUpload(file: File | undefined): Promise<void> {
    if (!file || !video) return
    const parsed = videoFileSchema.safeParse(file)
    if (!parsed.success) {
      toast.error(parsed.error.issues[0]?.message ?? 'Tệp video không hợp lệ.')
      return
    }
    setUploadingVideo(true)
    setUploadProgress(0)
    try {
      const contentType = video.mime_type || 'video/mp4'
      const renewed = await videosApi.renewUploadUrl(videoId)
      await uploadToPresignedUrl(renewed.upload_url, parsed.data, contentType, setUploadProgress)
      await videosApi.completeUpload(videoId)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: videoKeys.detail(videoId) }),
        queryClient.invalidateQueries({ queryKey: videoKeys.aiModerations(videoId) }),
        queryClient.invalidateQueries({ queryKey: ['users'] }),
      ])
      toast.success('Đã tải video lên thành công! Hệ thống đang chuyển mã và kiểm duyệt AI.')
    } catch (error) {
      toast.error(getErrorMessage(error, 'Tải video thất bại.'))
    } finally {
      setUploadingVideo(false)
      if (videoInputRef.current) videoInputRef.current.value = ''
    }
  }

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 px-4 py-6 lg:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <Link to="/profile" className="inline-flex items-center gap-1.5 text-xs text-secondary hover:text-primary">
            <ArrowLeft className="size-3.5" /> Hồ sơ của tôi
          </Link>
          <div className="flex items-center gap-3">
            <h1 className="text-2xl font-bold tracking-tight text-primary">Chỉnh sửa video</h1>
            <StatusBadge meta={VIDEO_STATUS_META[video.status]} />
          </div>
        </div>
        <div className="flex items-center gap-2">
          {video.status === VideoStatus.UPLOADING && (
            <>
              <input
                ref={videoInputRef}
                type="file"
                accept="video/mp4,.mp4"
                hidden
                disabled={uploadingVideo}
                onChange={(event) => void handleResumeUpload(event.target.files?.[0])}
              />
              <Button
                size="sm"
                isLoading={uploadingVideo}
                leftIcon={<UploadCloud className="size-3.5" />}
                onClick={() => videoInputRef.current?.click()}
              >
                {uploadingVideo ? `Đang tải lên (${uploadProgress}%)` : 'Tải video lên'}
              </Button>
            </>
          )}
          {video.status === VideoStatus.REJECTED && (
            <Button
              variant="amber"
              size="sm"
              disabled={myAppealQuery.isPending || myAppealQuery.isError || hasOpenAppeal}
              onClick={() => setAppealOpen(true)}
            >
              {myAppealQuery.isPending
                ? 'Đang kiểm tra khiếu nại…'
                : hasOpenAppeal
                  ? 'Đã gửi khiếu nại'
                  : 'Gửi khiếu nại'}
            </Button>
          )}
          <Button
            variant="danger"
            size="sm"
            leftIcon={<Trash2 className="size-3.5" />}
            onClick={() => setConfirmDelete(true)}
          >
            Xóa video
          </Button>
        </div>
      </div>

      {video.status === VideoStatus.REJECTED && myAppealQuery.isError && (
        <AlertBanner>
          {getErrorMessage(myAppealQuery.error, 'Không thể kiểm tra trạng thái khiếu nại.')}
        </AlertBanner>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_380px]">
        <Card>
          <CardHeader title="Thông tin cơ bản" />
          <CardBody>
            <form onSubmit={handleSave} className="space-y-5" noValidate>
              <FormField
                label="Tiêu đề / Caption"
                htmlFor="edit-caption"
                error={form.errors.caption}
                counter={{ current: form.values.caption.length, max: VIDEO_CAPTION_MAX_LENGTH }}
              >
                <Input
                  id="edit-caption"
                  maxLength={VIDEO_CAPTION_MAX_LENGTH}
                  value={form.values.caption}
                  hasError={Boolean(form.errors.caption)}
                  onChange={(event) => form.setField('caption', event.target.value)}
                />
              </FormField>

              <FormField label="Mô tả chi tiết" htmlFor="edit-desc" error={form.errors.description}>
                <Textarea
                  id="edit-desc"
                  rows={4}
                  value={form.values.description}
                  hasError={Boolean(form.errors.description)}
                  onChange={(event) => form.setField('description', event.target.value)}
                />
              </FormField>

              <div className="space-y-2">
                <span className="text-xs font-medium text-secondary">Cập nhật nhãn nội dung (tùy chọn)</span>
                <LabelMultiSelect value={labelIds} onChange={setLabelIdsOverride} />
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <FormField label="Chế độ hiển thị" htmlFor="edit-visibility">
                  <Select
                    id="edit-visibility"
                    value={form.values.visibility}
                    onChange={(event) =>
                      form.setField('visibility', event.target.value as VideoVisibility)
                    }
                  >
                    <option value={VideoVisibility.PUBLIC}>Công khai</option>
                    <option value={VideoVisibility.PRIVATE}>Riêng tư</option>
                  </Select>
                </FormField>
                <div className="flex items-end pb-1">
                  <Switch
                    checked={form.values.allow_comments}
                    onChange={(checked) => form.setField('allow_comments', checked)}
                    label="Cho phép bình luận"
                  />
                </div>
              </div>

              <AlertBanner>{form.formError}</AlertBanner>

              <div className="flex justify-end gap-2 border-t border-border-subtle pt-4">
                {video.status === VideoStatus.PUBLISHED && (
                  <Link to="/" search={{ view: 'video', videoId }}>
                    <Button variant="ghost">Xem trên feed</Button>
                  </Link>
                )}
                <Button type="submit" isLoading={saving}>
                  Lưu thay đổi
                </Button>
              </div>
            </form>
          </CardBody>
        </Card>

        <div className="space-y-5">
          <Card>
            <CardHeader title="Xem trước video" />
            <div className="aspect-video bg-stage">
              {playbackQuery.data?.playback_url ? (
                <HlsVideoPlayer
                  src={playbackQuery.data.playback_url}
                  thumbnailUrl={video.thumbnail_url}
                  seekRequest={seekRequest}
                  onNeedRefreshUrl={() => void playbackQuery.refetch()}
                />
              ) : video.status === VideoStatus.UPLOADING ? (
                <div className="flex size-full flex-col items-center justify-center gap-3 p-6 text-center">
                  <div className="grid size-11 place-items-center rounded-2xl bg-brand-soft text-brand">
                    <UploadCloud className="size-5" />
                  </div>
                  <div className="space-y-1">
                    <p className="text-sm font-medium text-primary">Video chưa được tải lên hoàn tất</p>
                    <p className="text-xs text-muted">Chọn tệp MP4 để tiếp tục tải lên và xử lý.</p>
                  </div>
                  {uploadingVideo && (
                    <div className="w-full max-w-[220px] space-y-1">
                      <div className="h-1.5 overflow-hidden rounded-full bg-surface-3">
                        <div
                          className="h-full rounded-full bg-brand transition-all duration-150"
                          style={{ width: `${uploadProgress}%` }}
                        />
                      </div>
                      <p className="text-[11px] font-medium tabular-nums text-secondary">{uploadProgress}%</p>
                    </div>
                  )}
                  <Button
                    size="sm"
                    isLoading={uploadingVideo}
                    leftIcon={<UploadCloud className="size-3.5" />}
                    onClick={() => videoInputRef.current?.click()}
                  >
                    {uploadingVideo ? `Đang tải lên (${uploadProgress}%)` : 'Chọn video tải lên'}
                  </Button>
                </div>
              ) : (
                <div className="flex size-full items-center justify-center p-4 text-center text-xs text-muted">
                  Luồng phát HLS chưa sẵn sàng.
                </div>
              )}
            </div>
          </Card>

          <Card>
            <CardHeader
              title="Ảnh bìa tùy chỉnh"
              description="Chỉ áp dụng khi video đã xuất bản (JPEG, PNG hoặc WebP, tối đa 5 MB). Ảnh tải lên sẽ được áp dụng sau khi hoàn tất kiểm duyệt."
            />
            <CardBody className="flex items-center justify-between gap-3">
              <input
                ref={thumbInputRef}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                hidden
                onChange={(event) => void handleThumbnailChange(event.target.files?.[0])}
              />
              <Button
                variant="secondary"
                disabled={video.status !== VideoStatus.PUBLISHED}
                isLoading={thumbBusy}
                leftIcon={<ImagePlus className="size-4" />}
                onClick={() => thumbInputRef.current?.click()}
              >
                Tải ảnh bìa mới
              </Button>
              {video.status === VideoStatus.PUBLISHED && (
                <Link
                  to="/"
                  search={{ view: 'video', videoId }}
                  className="text-xs text-secondary hover:text-primary"
                >
                  Mở trên feed
                </Link>
              )}
            </CardBody>
          </Card>
        </div>
      </div>

      <VideoAIModerationCard
        videoId={video.id}
        videoStatus={video.status}
        canSeekPlayback={Boolean(playbackQuery.data?.playback_url)}
        onSeekToRange={handleSeekToRange}
      />

      <ConfirmDialog
        open={confirmDelete}
        title="Xóa video"
        description="Hành động này sẽ xóa tệp video và không thể hoàn tác. Bạn chắc chắn muốn tiếp tục?"
        confirmLabel="Xóa vĩnh viễn"
        isLoading={deleteMutation.isPending}
        onConfirm={() => deleteMutation.mutate()}
        onClose={() => setConfirmDelete(false)}
      />

      <AppealModal
        open={appealOpen}
        videoId={videoId}
        onClose={() => setAppealOpen(false)}
        onSubmitted={() => {
          void queryClient.invalidateQueries({ queryKey: userKeys.appealForVideo(videoId) })
          void videoQuery.refetch()
        }}
      />
    </div>
  )
}
