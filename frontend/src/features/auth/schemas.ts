import { z } from 'zod'
import {
  displayNameSchema,
  emailSchema,
  nonEmptyStringSchema,
  otpSchema,
  passwordSchema,
  usernameSchema,
} from '@/lib/schemas'

export const loginSchema = z.object({
  username: nonEmptyStringSchema('Tên người dùng hoặc email'),
  password: nonEmptyStringSchema('Mật khẩu'),
})

export const registerSchema = z.object({
  email: emailSchema,
  username: usernameSchema,
  display_name: displayNameSchema,
  password: passwordSchema,
})

export const requestOtpSchema = z.object({
  email: emailSchema,
})

export const confirmOtpSchema = z.object({
  email: emailSchema,
  otp: otpSchema,
})

export const changePasswordSchema = z
  .object({
    old_password: nonEmptyStringSchema('Mật khẩu hiện tại'),
    new_password: passwordSchema,
    confirm_password: z.string().min(1, 'Vui lòng nhập lại mật khẩu mới.'),
  })
  .refine((data) => data.new_password === data.confirm_password, {
    message: 'Mật khẩu xác nhận không khớp.',
    path: ['confirm_password'],
  })
