import { z } from 'zod'
import { nonEmptyStringSchema } from '@/lib/schemas'

export const rejectReasonSchema = z.object({
  reason: nonEmptyStringSchema('Lý do từ chối').max(1000, 'Tối đa 1000 ký tự.'),
})

export const appealDecisionSchema = z.object({
  decision_reason: z.string().max(1000, 'Tối đa 1000 ký tự.'),
})

export const warningSchema = z.object({
  reason: nonEmptyStringSchema('Lý do cảnh cáo').max(1000, 'Tối đa 1000 ký tự.'),
})

export const suspendSchema = z.object({
  reason: nonEmptyStringSchema('Lý do đình chỉ').max(1000, 'Tối đa 1000 ký tự.'),
  duration_days: z.coerce.number().refine((v) => [3, 7, 14, 30].includes(v), {
    message: 'Chọn thời hạn 3, 7, 14 hoặc 30 ngày.',
  }),
})
