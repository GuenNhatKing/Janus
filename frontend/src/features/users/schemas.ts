import { z } from 'zod'
import { displayNameSchema, usernameSchema } from '@/lib/schemas'

export const updateProfileSchema = z.object({
  username: usernameSchema,
  display_name: displayNameSchema,
  bio: z.string().max(500, 'Giới thiệu tối đa 500 ký tự.'),
})
