import { z } from 'zod'

export const PASSWORD_MIN_LENGTH = 8
export const USERNAME_MAX_LENGTH = 50
export const DISPLAY_NAME_MAX_LENGTH = 120
export const VIDEO_CAPTION_MAX_LENGTH = 300
export const LABEL_NAME_MAX_LENGTH = 100
export const LABEL_SLUG_MAX_LENGTH = 120
export const EMAIL_OTP_LENGTH = 6
export const AVATAR_MAX_SIZE_BYTES = 5 * 1024 * 1024
export const AVATAR_MIME_TYPES = ['image/jpeg', 'image/png', 'image/webp'] as const

const SPECIAL_CHAR_RE = /[^a-zA-Z0-9\s]/
const WHITESPACE_RE = /\s/
const LINE_BREAK_RE = /[\t\r\n]/
const UPPER_RE = /[A-Z]/
const LOWER_RE = /[a-z]/
const DIGIT_RE = /\d/
const USERNAME_CHAR_RE = /^[a-zA-Z0-9]+$/
const DISPLAY_NAME_CHAR_RE = /^[\p{L}\s]+$/u
const SLUG_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/

export const emailSchema = z
  .string()
  .trim()
  .min(1, 'Vui lòng nhập email.')
  .email('Địa chỉ email không hợp lệ.')
  .transform((value) => value.toLowerCase())

export const usernameSchema = z
  .string()
  .trim()
  .min(1, 'Vui lòng nhập tên người dùng.')
  .max(USERNAME_MAX_LENGTH, `Tên người dùng tối đa ${USERNAME_MAX_LENGTH} ký tự.`)
  .refine((value) => !WHITESPACE_RE.test(value), 'Tên người dùng không được chứa khoảng trắng.')
  .refine((value) => USERNAME_CHAR_RE.test(value), 'Tên người dùng chỉ gồm chữ cái không dấu và số.')
  .transform((value) => value.toLowerCase())

export const displayNameSchema = z
  .string()
  .trim()
  .min(1, 'Vui lòng nhập tên hiển thị.')
  .max(DISPLAY_NAME_MAX_LENGTH, `Tên hiển thị tối đa ${DISPLAY_NAME_MAX_LENGTH} ký tự.`)
  .refine((value) => !LINE_BREAK_RE.test(value), 'Tên hiển thị không được chứa ký tự xuống dòng hoặc tab.')
  .refine((value) => !DIGIT_RE.test(value), 'Tên hiển thị không được chứa chữ số.')
  .refine((value) => DISPLAY_NAME_CHAR_RE.test(value), 'Tên hiển thị chỉ gồm chữ cái và khoảng trắng.')

export const passwordSchema = z
  .string()
  .min(PASSWORD_MIN_LENGTH, `Mật khẩu tối thiểu ${PASSWORD_MIN_LENGTH} ký tự.`)
  .refine((value) => !WHITESPACE_RE.test(value), 'Mật khẩu không được chứa khoảng trắng.')
  .refine((value) => UPPER_RE.test(value), 'Mật khẩu phải có ít nhất 1 chữ in hoa.')
  .refine((value) => LOWER_RE.test(value), 'Mật khẩu phải có ít nhất 1 chữ thường.')
  .refine((value) => DIGIT_RE.test(value), 'Mật khẩu phải có ít nhất 1 chữ số.')
  .refine((value) => SPECIAL_CHAR_RE.test(value), 'Mật khẩu phải có ít nhất 1 ký tự đặc biệt.')

export const nonEmptyStringSchema = (label = 'Trường này') =>
  z.string().trim().min(1, `${label} không được để trống.`)

export const otpSchema = z
  .string()
  .trim()
  .regex(new RegExp(`^\\d{${EMAIL_OTP_LENGTH}}$`), `Mã OTP phải gồm đúng ${EMAIL_OTP_LENGTH} chữ số.`)

export const slugSchema = z
  .string()
  .trim()
  .min(1, 'Vui lòng nhập slug.')
  .max(LABEL_SLUG_MAX_LENGTH, `Slug tối đa ${LABEL_SLUG_MAX_LENGTH} ký tự.`)
  .regex(SLUG_RE, 'Slug chỉ gồm chữ thường, số và dấu gạch ngang.')

export const pageParamSchema = z.coerce.number().int().min(1).catch(1)

export const videoFileSchema = z
  .instanceof(File, { message: 'Vui lòng chọn tệp video MP4.' })
  .refine((file) => file.type === 'video/mp4' || file.name.toLowerCase().endsWith('.mp4'), 'Chỉ hỗ trợ định dạng video MP4.')
  .refine((file) => file.size > 0, 'Tệp video không được rỗng.')

export const avatarFileSchema = z
  .instanceof(File, { message: 'Vui lòng chọn ảnh đại diện.' })
  .refine(
    (file) => (AVATAR_MIME_TYPES as readonly string[]).includes(file.type),
    'Chỉ hỗ trợ ảnh JPEG, PNG hoặc WebP.',
  )
  .refine((file) => file.size > 0 && file.size <= AVATAR_MAX_SIZE_BYTES, 'Dung lượng ảnh tối đa 5 MB.')

export const thumbnailFileSchema = z
  .instanceof(File, { message: 'Vui lòng chọn ảnh bìa.' })
  .refine(
    (file) => (AVATAR_MIME_TYPES as readonly string[]).includes(file.type),
    'Chỉ hỗ trợ ảnh bìa JPEG, PNG hoặc WebP.',
  )
  .refine((file) => file.size > 0 && file.size <= AVATAR_MAX_SIZE_BYTES, 'Dung lượng ảnh bìa tối đa 5 MB.')

export function toSlug(input: string): string {
  return input
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/đ/g, 'd')
    .replace(/Đ/g, 'D')
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9\s-]/g, '')
    .replace(/\s+/g, '-')
    .replace(/-+/g, '-')
}

export function getPasswordChecks(value: string) {
  return [
    { label: `Ít nhất ${PASSWORD_MIN_LENGTH} ký tự`, ok: value.length >= PASSWORD_MIN_LENGTH },
    { label: 'Có chữ in hoa (A-Z)', ok: UPPER_RE.test(value) },
    { label: 'Có chữ thường (a-z)', ok: LOWER_RE.test(value) },
    { label: 'Có chữ số (0-9)', ok: DIGIT_RE.test(value) },
    { label: 'Có ký tự đặc biệt', ok: SPECIAL_CHAR_RE.test(value) },
    { label: 'Không chứa khoảng trắng', ok: value.length > 0 && !WHITESPACE_RE.test(value) },
  ]
}
