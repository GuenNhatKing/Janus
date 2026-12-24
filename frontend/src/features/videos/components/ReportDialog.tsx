import { useState, type FormEvent } from 'react'
import { useZodForm } from '@/lib/use-zod-form'
import { VIOLATION_TYPE_LABEL, type VideoViolationType } from '@/lib/enum-labels'
import { videoReportSchema } from '../schemas'
import { AlertBanner, Button, FormField, Modal, Select, Textarea, useToast } from '@/components/ui'

export function ReportDialog({
  open,
  title,
  onClose,
  onSubmit,
}: {
  open: boolean
  title: string
  onClose: () => void
  onSubmit: (payload: { violation_type: VideoViolationType; detail?: string }) => Promise<unknown>
}) {
  const toast = useToast()
  const [submitting, setSubmitting] = useState(false)
  const form = useZodForm(videoReportSchema, {
    violation_type: '' as VideoViolationType,
    detail: '',
  })

  async function handleSubmit(event: FormEvent): Promise<void> {
    event.preventDefault()
    const data = form.validate()
    if (!data) return
    setSubmitting(true)
    try {
      await onSubmit({
        violation_type: data.violation_type,
        detail: data.detail.trim() || undefined,
      })
      toast.success('Đã gửi báo cáo vi phạm.')
      form.reset()
      onClose()
    } catch (error) {
      form.applyApiError(error, 'Không thể gửi báo cáo.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Modal open={open} title={title} size="md" onClose={onClose}>
      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        <FormField label="Loại vi phạm" htmlFor="report-type" error={form.errors.violation_type}>
          <Select
            id="report-type"
            value={form.values.violation_type}
            hasError={Boolean(form.errors.violation_type)}
            onChange={(event) => form.setField('violation_type', event.target.value as VideoViolationType)}
          >
            <option value="">Chọn loại vi phạm</option>
            {Object.entries(VIOLATION_TYPE_LABEL).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
        </FormField>

        <FormField
          label="Chi tiết bổ sung"
          htmlFor="report-detail"
          optional
          error={form.errors.detail}
          counter={{ current: form.values.detail.length, max: 1000 }}
        >
          <Textarea
            id="report-detail"
            rows={3}
            maxLength={1000}
            placeholder="Mô tả mốc thời gian hoặc lý do cụ thể..."
            value={form.values.detail}
            hasError={Boolean(form.errors.detail)}
            onChange={(event) => form.setField('detail', event.target.value)}
          />
        </FormField>

        <AlertBanner>{form.formError}</AlertBanner>

        <div className="flex justify-end gap-2 pt-2">
          <Button variant="ghost" onClick={onClose} disabled={submitting}>
            Hủy
          </Button>
          <Button type="submit" isLoading={submitting}>
            Gửi báo cáo
          </Button>
        </div>
      </form>
    </Modal>
  )
}
