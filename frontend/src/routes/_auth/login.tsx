import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { useState, type FormEvent } from 'react'
import { z } from 'zod'
import { useZodForm } from '@/lib/use-zod-form'
import { normalizeApiError } from '@/lib/api-error'
import { useAuth } from '@/features/auth/AuthContext'
import { loginSchema } from '@/features/auth/schemas'
import { AuthCard } from '@/features/auth/components/AuthCard'
import { AlertBanner, Button, FormField, Input } from '@/components/ui'

const searchSchema = z.object({
  redirect: z.string().optional(),
})

export const Route = createFileRoute('/_auth/login')({
  validateSearch: (search) => searchSchema.parse(search),
  component: LoginPage,
})

function LoginPage() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const { redirect } = Route.useSearch()
  const [submitting, setSubmitting] = useState(false)
  const form = useZodForm(loginSchema, { username: '', password: '' })

  async function handleSubmit(event: FormEvent): Promise<void> {
    event.preventDefault()
    const data = form.validate()
    if (!data) return
    setSubmitting(true)
    try {
      await login(data)
      if (redirect && redirect.startsWith('/')) {
        window.location.assign(redirect)
      } else {
        void navigate({ to: '/' })
      }
    } catch (error) {
      const normalized = normalizeApiError(error, 'Đăng nhập thất bại.')
      form.applyApiError(error, normalized.message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthCard
      title="Đăng nhập vào Janus"
      subtitle="Sử dụng tên người dùng (username) hoặc email đã xác thực để tiếp tục."
      footer={
        <>
          Chưa có tài khoản?{' '}
          <Link to="/register" className="font-semibold text-brand-hover hover:underline">
            Đăng ký ngay
          </Link>
        </>
      }
    >
      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        <FormField label="Tên người dùng hoặc Email" htmlFor="login-username" error={form.errors.username}>
          <Input
            id="login-username"
            autoComplete="username"
            placeholder="username hoặc email@example.com"
            value={form.values.username}
            hasError={Boolean(form.errors.username)}
            onChange={(event) => form.setField('username', event.target.value)}
          />
        </FormField>

        <FormField label="Mật khẩu" htmlFor="login-password" error={form.errors.password}>
          <Input
            id="login-password"
            type="password"
            autoComplete="current-password"
            placeholder="Nhập mật khẩu"
            value={form.values.password}
            hasError={Boolean(form.errors.password)}
            onChange={(event) => form.setField('password', event.target.value)}
          />
        </FormField>

        <AlertBanner>{form.formError}</AlertBanner>

        <Button type="submit" block size="lg" isLoading={submitting}>
          Đăng nhập
        </Button>

        <p className="text-center text-xs text-muted">
          Chưa xác thực email?{' '}
          <Link to="/verify-email" className="text-secondary hover:text-primary hover:underline">
            Nhập mã OTP
          </Link>
        </p>
      </form>
    </AuthCard>
  )
}
