import { z } from 'zod'
import { LABEL_NAME_MAX_LENGTH, nonEmptyStringSchema, slugSchema } from '@/lib/schemas'

export const labelFormSchema = z.object({
  name: nonEmptyStringSchema('Tên nhãn').max(LABEL_NAME_MAX_LENGTH, `Tối đa ${LABEL_NAME_MAX_LENGTH} ký tự.`),
  slug: slugSchema,
  description: z.string().max(500, 'Mô tả tối đa 500 ký tự.'),
})
