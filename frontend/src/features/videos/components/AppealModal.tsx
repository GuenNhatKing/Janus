import { useState, type FormEvent } from 'react'
import { useZodForm } from '@/lib/use-zod-form'
import { videosApi } from '../api'
import { videoAppealSchema } from '../schemas'
import { AlertBanner, Button, FormField, Modal, Textarea, useToast } from '@/components/ui'

export function AppealModal({
  open,
  videoId,
  onClose,
  onSubmitted,
}: {
  open: boolean
  videoId: string
  onClose: () => void
  onSubmitted?: () => void
}) {
  const toast = useToast()
  const [submitting, setSubmitting] = useState(false)
  const form = useZodForm(videoAppealSchema, { detail: '' })

  async function handleSubmit(event: FormEvent): Promise<void> {
    event.preventDefault()
    const data = form.validate()
    if (!data) return
    setSubmitting(true)
    try {
      await videosApi.appeal(videoId, data.detail)
      toast.success('Đã gửi khiếu nại. Kiểm duyệt viên sẽ sớm xem xét lại video.')
      form.reset()
      onSubmitted?.()
      onClose()
    } catch (error) {
      form.applyApiError(error, 'Không thể gửi khiếu nại.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Modal
      open={open}
      title="Gửi khiếu nại video"
      description="Giải trình lý do bạn cho rằng video không vi phạm tiêu chuẩn cộng đồng."
      size="md"
      onClose={onClose}
    >
      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        <FormField
          label="Nội dung khiếu nại"
          htmlFor="appeal-detail"
          error={form.errors.detail}
          counter={{ current: form.values.detail.length, max: 1000 }}
        >
          <Textarea
            id="appeal-detail"
            rows={4}
            maxLength={1000}
            placeholder="Trình bày rõ bối cảnh hoặc dẫn chứng cho video của bạn..."
            value={form.values.detail}
            hasError={Boolean(form.errors.detail)}
            onChange={(event) => form.setField('detail', event.target.value)}
          />
        </FormField>

        <AlertBanner>{form.formError}</AlertBanner>

        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose} disabled={submitting}>
            Hủy
          </Button>
          <Button type="submit" isLoading={submitting}>
            Gửi khiếu nại
          </Button>
        </div>
      </form>
    </Modal>
  )
}
