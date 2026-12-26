import { createFileRoute, Link } from '@tanstack/react-router'
import { CheckCircle2, Clock, Film, ShieldAlert, UploadCloud, X } from 'lucide-react'
import { useRef, useState, type ChangeEvent, type DragEvent, type FormEvent } from 'react'
import { cn } from '@/lib/cn'
import { uploadToPresignedUrl } from '@/lib/api-client'
import { getErrorMessage } from '@/lib/api-error'
import {
  isPendingVideoStatus,
  VIDEO_STATUS_META,
  VideoStatus,
  VideoVisibility,
} from '@/lib/enum-labels'
import { formatBytes } from '@/lib/format'
import { VIDEO_CAPTION_MAX_LENGTH, videoFileSchema } from '@/lib/schemas'
import { useZodForm } from '@/lib/use-zod-form'
import { videosApi } from '@/features/videos/api'
import { useVideoDetail } from '@/features/videos/hooks'
import { videoMetadataSchema } from '@/features/videos/schemas'
import { LabelMultiSelect } from '@/features/labels/components/LabelMultiSelect'
import {
  AlertBanner,
  Button,
  Card,
  CardBody,
  CardHeader,
  FormField,
  Input,
  Select,
  Spinner,
  StatusBadge,
  Switch,
  Textarea,
  useToast,
} from '@/components/ui'

export const Route = createFileRoute('/_app/_protected/upload')({
  component: UploadPage,
})

function UploadPage() {
  const toast = useToast()
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [fileError, setFileError] = useState('')
  const [labelIds, setLabelIds] = useState<string[]>([])
  const [dragging, setDragging] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [progress, setProgress] = useState(0)
  const [uploadedVideoId, setUploadedVideoId] = useState<string | null>(null)

  const form = useZodForm(videoMetadataSchema, {
    caption: '',
    description: '',
    visibility: VideoVisibility.PUBLIC,
    allow_comments: true,
  })

  const statusQuery = useVideoDetail(uploadedVideoId, {
    refetchInterval: (query) => {
      const status = query.state.data?.status
      if (!status || isPendingVideoStatus(status)) return 3000
      return false
    },
  })

  const currentStatus = statusQuery.data?.status

  function pickFile(nextFile: File | undefined): void {
    if (!nextFile) return
    const parsed = videoFileSchema.safeParse(nextFile)
    if (!parsed.success) {
      setFile(null)
      setFileError(parsed.error.issues[0]?.message ?? 'Tệp video không hợp lệ.')
      return
    }
    setFile(parsed.data)
    setFileError('')
  }

  function handleDrop(event: DragEvent<HTMLDivElement>): void {
    event.preventDefault()
    setDragging(false)
    pickFile(event.dataTransfer.files?.[0])
  }

  function resetAll(): void {
    setFile(null)
    setFileError('')
    setLabelIds([])
    setProgress(0)
    setUploadedVideoId(null)
    form.reset()
  }

  async function handleSubmit(event: FormEvent): Promise<void> {
    event.preventDefault()
    const fileParsed = videoFileSchema.safeParse(file)
    if (!fileParsed.success) {
      setFileError(fileParsed.error.issues[0]?.message ?? 'Vui lòng chọn tệp video MP4.')
      return
    }
    const meta = form.validate()
    if (!meta) return

    setUploading(true)
    setProgress(0)
    try {
      const created = await videosApi.create({
        mime_type: 'video/mp4',
        caption: meta.caption.trim() || null,
        description: meta.description.trim() || null,
        visibility: meta.visibility,
        allow_comments: meta.allow_comments,
      })

      await uploadToPresignedUrl(created.upload_url, fileParsed.data, 'video/mp4', setProgress)

      if (labelIds.length > 0) {
        await videosApi.updateLabels(created.video_id, labelIds)
      }

      await videosApi.completeUpload(created.video_id)
      setUploadedVideoId(created.video_id)
      toast.success('Đã tải video lên thành công! Hệ thống đang chuyển mã và kiểm duyệt AI.')
    } catch (error) {
      form.applyApiError(error, getErrorMessage(error, 'Tải video thất bại.'))
    } finally {
      setUploading(false)
    }
  }

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 px-4 py-6 lg:px-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-primary">Tải video mới</h1>
        <p className="mt-1 text-sm text-secondary">
          Video tải lên sẽ tự động chuyển mã HLS đa độ phân giải và kiểm duyệt AI (NSFW &amp; Bạo lực).
        </p>
      </div>

      {uploadedVideoId && currentStatus ? (
        <Card>
          <CardHeader
            title="Tiến trình xử lý video"
            description={`Mã video: ${uploadedVideoId}`}
            actions={<StatusBadge meta={VIDEO_STATUS_META[currentStatus]} />}
          />
          <CardBody className="space-y-6">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
              <StepItem
                done
                active={false}
                title="1. Tải lên S3"
                desc="Hoàn tất 100%"
              />
              <StepItem
                done={currentStatus !== VideoStatus.UPLOADING && currentStatus !== VideoStatus.TRANSCODING}
                active={currentStatus === VideoStatus.TRANSCODING}
                title="2. Chuyển mã HLS"
                desc="1080p / 720p / 480p"
              />
              <StepItem
                done={
                  currentStatus === VideoStatus.PUBLISHED ||
                  currentStatus === VideoStatus.PENDING_REVIEW ||
                  currentStatus === VideoStatus.REJECTED ||
                  currentStatus === VideoStatus.FAILED
                }
                active={currentStatus === VideoStatus.AI_MODERATING || currentStatus === VideoStatus.PROCESSING}
                title="3. Kiểm duyệt AI"
                desc="NSFW & Bạo lực"
              />
              <StepItem
                done={currentStatus === VideoStatus.PUBLISHED}
                active={currentStatus === VideoStatus.PENDING_REVIEW}
                failed={currentStatus === VideoStatus.REJECTED || currentStatus === VideoStatus.FAILED}
                title="4. Kết quả"
                desc={VIDEO_STATUS_META[currentStatus].label}
              />
            </div>

            {isPendingVideoStatus(currentStatus) && (
              <div className="flex items-center gap-3 rounded-xl border border-warning/30 bg-warning-soft px-4 py-3 text-sm text-warning">
                <Spinner className="text-warning" />
                <span>Hệ thống đang xử lý video, trạng thái sẽ tự động cập nhật…</span>
              </div>
            )}

            {currentStatus === VideoStatus.PUBLISHED && (
              <div className="flex items-center gap-3 rounded-xl border border-success/30 bg-success-soft px-4 py-3 text-sm text-success">
                <CheckCircle2 className="size-5 shrink-0" />
                <span>Video đã vượt qua kiểm duyệt AI và được xuất bản!</span>
              </div>
            )}

            {currentStatus === VideoStatus.PENDING_REVIEW && (
              <div className="flex items-center gap-3 rounded-xl border border-warning/30 bg-warning-soft px-4 py-3 text-sm text-warning">
                <Clock className="size-5 shrink-0" />
                <span>Video đang chờ kiểm duyệt viên xem xét thủ công trước khi hiển thị công khai.</span>
              </div>
            )}

            {(currentStatus === VideoStatus.REJECTED || currentStatus === VideoStatus.FAILED) && (
              <div className="flex items-center gap-3 rounded-xl border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
                <ShieldAlert className="size-5 shrink-0" />
                <span>
                  {currentStatus === VideoStatus.REJECTED
                    ? 'Video đã bị từ chối do vi phạm tiêu chuẩn. Bạn có thể gửi khiếu nại ở trang chỉnh sửa video.'
                    : 'Quá trình xử lý video gặp sự cố. Quản trị viên có thể chạy lại tác vụ.'}
                </span>
              </div>
            )}

            <div className="flex flex-wrap justify-end gap-2 border-t border-border-subtle pt-4">
              <Button variant="ghost" onClick={resetAll}>
                Tải video khác
              </Button>
              <Link to="/videos/$videoId/edit" params={{ videoId: uploadedVideoId }}>
                <Button variant={currentStatus === VideoStatus.PUBLISHED ? 'secondary' : 'primary'}>
                  Quản lý video
                </Button>
              </Link>
              {currentStatus === VideoStatus.PUBLISHED && (
                <Link to="/" search={{ view: 'video', videoId: uploadedVideoId }}>
                  <Button>Xem trên feed</Button>
                </Link>
              )}
            </div>
          </CardBody>
        </Card>
      ) : (
        <form onSubmit={handleSubmit} className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_320px]" noValidate>
          <Card>
            <CardBody className="space-y-5">
              <div
                onDragOver={(event) => {
                  event.preventDefault()
                  setDragging(true)
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={handleDrop}
                onClick={() => !uploading && fileInputRef.current?.click()}
                className={cn(
                  'flex cursor-pointer flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors',
                  dragging ? 'border-brand bg-brand-soft' : 'border-border-strong bg-subtle hover:border-brand/60',
                  fileError && 'border-danger',
                  uploading && 'cursor-not-allowed opacity-60',
                )}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="video/mp4,.mp4"
                  hidden
                  disabled={uploading}
                  onChange={(event: ChangeEvent<HTMLInputElement>) => pickFile(event.target.files?.[0])}
                />
                {file ? (
                  <>
                    <div className="grid size-12 place-items-center rounded-2xl bg-brand-soft text-brand">
                      <Film className="size-6" />
                    </div>
                    <div>
                      <p className="text-sm font-semibold text-primary">{file.name}</p>
                      <p className="mt-0.5 text-xs text-secondary">{formatBytes(file.size)} · video/mp4</p>
                    </div>
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={uploading}
                      leftIcon={<X className="size-3.5" />}
                      onClick={(event) => {
                        event.stopPropagation()
                        setFile(null)
                      }}
                    >
                      Chọn tệp khác
                    </Button>
                  </>
                ) : (
                  <>
                    <div className="grid size-12 place-items-center rounded-2xl bg-surface-2 text-secondary">
                      <UploadCloud className="size-6" />
                    </div>
                    <div>
                      <p className="text-sm font-semibold text-primary">Kéo thả hoặc nhấn để chọn video MP4</p>
                      <p className="mt-0.5 text-xs text-muted">Thời lượng tối đa khuyến nghị 5 phút</p>
                    </div>
                  </>
                )}
              </div>
              {fileError && <p className="text-xs text-danger">{fileError}</p>}

              <FormField
                label="Tiêu đề / Caption"
                htmlFor="upload-caption"
                optional
                error={form.errors.caption}
                counter={{ current: form.values.caption.length, max: VIDEO_CAPTION_MAX_LENGTH }}
              >
                <Input
                  id="upload-caption"
                  maxLength={VIDEO_CAPTION_MAX_LENGTH}
                  placeholder="Viết tiêu đề ngắn gọn cho video..."
                  value={form.values.caption}
                  hasError={Boolean(form.errors.caption)}
                  disabled={uploading}
                  onChange={(event) => form.setField('caption', event.target.value)}
                />
              </FormField>

              <FormField
                label="Mô tả chi tiết"
                htmlFor="upload-desc"
                optional
                error={form.errors.description}
              >
                <Textarea
                  id="upload-desc"
                  rows={4}
                  placeholder="Nội dung, hashtags hoặc ghi chú thêm..."
                  value={form.values.description}
                  hasError={Boolean(form.errors.description)}
                  disabled={uploading}
                  onChange={(event) => form.setField('description', event.target.value)}
                />
              </FormField>

              <div className="space-y-2">
                <span className="text-xs font-medium text-secondary">Nhãn nội dung</span>
                <LabelMultiSelect value={labelIds} onChange={setLabelIds} disabled={uploading} />
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <FormField label="Chế độ hiển thị" htmlFor="upload-visibility">
                  <Select
                    id="upload-visibility"
                    value={form.values.visibility}
                    disabled={uploading}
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
                    disabled={uploading}
                    onChange={(checked) => form.setField('allow_comments', checked)}
                    label="Cho phép bình luận"
                    description="Người xem có thể bình luận và trả lời."
                  />
                </div>
              </div>

              {uploading && (
                <div className="space-y-1.5">
                  <div className="flex justify-between text-xs text-secondary">
                    <span>Đang tải tệp trực tiếp lên kho lưu trữ…</span>
                    <span className="tabular-nums font-semibold text-primary">{progress}%</span>
                  </div>
                  <div className="h-2 overflow-hidden rounded-full bg-surface-3">
                    <div
                      className="h-full rounded-full bg-brand transition-all duration-150"
                      style={{ width: `${progress}%` }}
                    />
                  </div>
                </div>
              )}

              <AlertBanner>{form.formError}</AlertBanner>

              <div className="flex justify-end border-t border-border-subtle pt-4">
                <Button type="submit" size="lg" isLoading={uploading} disabled={!file}>
                  {uploading ? `Đang tải lên (${progress}%)` : 'Tải lên và xử lý'}
                </Button>
              </div>
            </CardBody>
          </Card>

          <Card className="h-fit">
            <CardHeader title="Lưu ý trước khi đăng" />
            <CardBody>
              <ul className="space-y-3 text-xs leading-relaxed text-secondary">
                <li>• Chỉ hỗ trợ định dạng video <strong className="text-primary">MP4</strong>.</li>
                <li>• Hệ thống tự động tạo ảnh bìa mặc định và chuyển mã HLS 6 giây/segment.</li>
                <li>• Hai mô hình AI (<strong className="text-primary">ResNet50 NSFW</strong> &amp; <strong className="text-primary">SlowFast Violence</strong>) sẽ phân tích song song.</li>
                <li>• Video đạt ngưỡng an toàn sẽ xuất bản ngay; trường hợp nghi ngờ sẽ chuyển vào hàng đợi hậu kiểm.</li>
              </ul>
            </CardBody>
          </Card>
        </form>
      )}
    </div>
  )
}

function StepItem({
  title,
  desc,
  done,
  active,
  failed = false,
}: {
  title: string
  desc: string
  done: boolean
  active: boolean
  failed?: boolean
}) {
  return (
    <div
      className={cn(
        'rounded-xl border p-3.5',
        failed
          ? 'border-danger/40 bg-danger-soft/60'
          : done
            ? 'border-success/35 bg-success-soft/50'
            : active
              ? 'border-warning/40 bg-warning-soft/50'
              : 'border-border-subtle bg-surface-2/60',
      )}
    >
      <p className="text-xs font-semibold text-primary">{title}</p>
      <p className="mt-0.5 text-[11px] text-secondary">{desc}</p>
    </div>
  )
}
