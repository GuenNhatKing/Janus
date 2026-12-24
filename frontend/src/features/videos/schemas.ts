import { z } from 'zod'
import { VideoViolationType, VideoVisibility } from '@/lib/enum-labels'
import { nonEmptyStringSchema, VIDEO_CAPTION_MAX_LENGTH } from '@/lib/schemas'

export const videoMetadataSchema = z.object({
  caption: z.string().max(VIDEO_CAPTION_MAX_LENGTH, `Tiêu đề tối đa ${VIDEO_CAPTION_MAX_LENGTH} ký tự.`),
  description: z.string().max(2000, 'Mô tả tối đa 2000 ký tự.'),
  visibility: z.enum([VideoVisibility.PUBLIC, VideoVisibility.PRIVATE]),
  allow_comments: z.boolean(),
})

export const videoReportSchema = z.object({
  violation_type: z.nativeEnum(VideoViolationType, { message: 'Vui lòng chọn loại vi phạm.' }),
  detail: z.string().max(1000, 'Chi tiết tối đa 1000 ký tự.'),
})

export const videoAppealSchema = z.object({
  detail: nonEmptyStringSchema('Lý do khiếu nại').max(1000, 'Lý do khiếu nại tối đa 1000 ký tự.'),
})
