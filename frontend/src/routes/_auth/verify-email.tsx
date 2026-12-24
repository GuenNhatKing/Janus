import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { useEffect, useState, type FormEvent } from 'react'
import { z } from 'zod'
import { normalizeApiError } from '@/lib/api-error'
import { useZodForm } from '@/lib/use-zod-form'
import { authApi } from '@/features/auth/api'
import { confirmOtpSchema, requestOtpSchema } from '@/features/auth/schemas'
import { AuthCard } from '@/features/auth/components/AuthCard'
import { AlertBanner, Button, FormField, Input, OtpInput, useToast } from '@/components/ui'

const searchSchema = z.object({
  email: z.string().optional(),
})

export const Route = createFileRoute('/_auth/verify-email')({
  validateSearch: (search) => searchSchema.parse(search),
  component: VerifyEmailPage,
})

function VerifyEmailPage() {
  const { email: initialEmail } = Route.useSearch()
  const navigate = useNavigate()
  const toast = useToast()
  const [submitting, setSubmitting] = useState(false)
  const [resending, setResending] = useState(false)
  const [cooldown, setCooldown] = useState(0)

  const form = useZodForm(confirmOtpSchema, {
    email: initialEmail ?? '',
    otp: '',
  })

  useEffect(() => {
    if (cooldown <= 0) return
    const timer = window.setInterval(() => {
      setCooldown((prev) => (prev > 1 ? prev - 1 : 0))
    }, 1000)
    return () => window.clearInterval(timer)
  }, [cooldown])

  async function handleConfirm(event: FormEvent): Promise<void> {
    event.preventDefault()
    const data = form.validate()
    if (!data) return
    setSubmitting(true)
    try {
      await authApi.confirmEmailOtp(data.email, data.otp)
      toast.success('Xác thực email thành công! Bạn có thể đăng nhập ngay.')
      void navigate({ to: '/login' })
    } catch (error) {
      form.applyApiError(error, 'Mã OTP không hợp lệ hoặc đã hết hạn.')
    } finally {
      setSubmitting(false)
    }
  }

  async function handleResend(): Promise<void> {
    const parsed = requestOtpSchema.safeParse({ email: form.values.email })
    if (!parsed.success) {
      form.setErrors({ email: parsed.error.issues[0]?.message ?? 'Email không hợp lệ.' })
      return
    }
    setResending(true)
    form.setFormError('')
    try {
      await authApi.requestEmailOtp(parsed.data.email)
      setCooldown(60)
      toast.success('Đã gửi lại mã OTP tới email của bạn.')
    } catch (error) {
      const normalized = normalizeApiError(error, 'Không thể gửi lại mã OTP.')
      if (normalized.retryAfterSeconds) {
        setCooldown(normalized.retryAfterSeconds)
      }
      form.setFormError(normalized.message)
    } finally {
      setResending(false)
    }
  }

  return (
    <AuthCard
      title="Xác thực Email"
      subtitle="Nhập mã OTP gồm 6 chữ số đã được gửi tới hộp thư của bạn."
      footer={
        <Link to="/login" className="font-semibold text-brand-hover hover:underline">
          Quay lại đăng nhập
        </Link>
      }
    >
      <form onSubmit={handleConfirm} className="space-y-4" noValidate>
        <FormField label="Email đã đăng ký" htmlFor="verify-email" error={form.errors.email}>
          <Input
            id="verify-email"
            type="email"
            placeholder="ban@example.com"
            value={form.values.email}
            hasError={Boolean(form.errors.email)}
            onChange={(event) => form.setField('email', event.target.value)}
          />
        </FormField>

        <FormField label="Mã OTP (6 chữ số)" error={form.errors.otp}>
          <OtpInput
            value={form.values.otp}
            hasError={Boolean(form.errors.otp)}
            disabled={submitting}
            onChange={(next) => form.setField('otp', next)}
          />
        </FormField>

        <AlertBanner>{form.formError}</AlertBanner>

        <Button type="submit" block size="lg" isLoading={submitting}>
          Xác nhận mã OTP
        </Button>

        <div className="flex items-center justify-between pt-1 text-xs">
          <span className="text-muted">Chưa nhận được mã?</span>
          <button
            type="button"
            disabled={cooldown > 0 || resending}
            onClick={handleResend}
            className="font-semibold text-brand-hover hover:underline disabled:text-muted disabled:no-underline"
          >
            {cooldown > 0 ? `Gửi lại sau ${cooldown}s` : resending ? 'Đang gửi…' : 'Gửi lại mã OTP'}
          </button>
        </div>
      </form>
    </AuthCard>
  )
}
