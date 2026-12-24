import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { useState, type FormEvent } from 'react'
import { useZodForm } from '@/lib/use-zod-form'
import { DISPLAY_NAME_MAX_LENGTH, USERNAME_MAX_LENGTH } from '@/lib/schemas'
import { useAuth } from '@/features/auth/AuthContext'
import { registerSchema } from '@/features/auth/schemas'
import { AuthCard, PasswordChecklist } from '@/features/auth/components/AuthCard'
import { AlertBanner, Button, FormField, Input, useToast } from '@/components/ui'

export const Route = createFileRoute('/_auth/register')({
  component: RegisterPage,
})

function RegisterPage() {
  const { register } = useAuth()
  const navigate = useNavigate()
  const toast = useToast()
  const [submitting, setSubmitting] = useState(false)

  const form = useZodForm(registerSchema, {
    email: '',
    username: '',
    display_name: '',
    password: '',
  })

  async function handleSubmit(event: FormEvent): Promise<void> {
    event.preventDefault()
    const data = form.validate()
    if (!data) return
    setSubmitting(true)
    try {
      await register(data)
      toast.success('Đăng ký thành công! Vui lòng kiểm tra email để lấy mã OTP.')
      void navigate({ to: '/verify-email', search: { email: data.email } })
    } catch (error) {
      form.applyApiError(error, 'Đăng ký thất bại.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthCard
      title="Tạo tài khoản Janus"
      subtitle="Điền thông tin bên dưới. Hệ thống sẽ gửi mã OTP xác thực qua email."
      footer={
        <>
          Đã có tài khoản?{' '}
          <Link to="/login" className="font-semibold text-brand-hover hover:underline">
            Đăng nhập
          </Link>
        </>
      }
    >
      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        <FormField label="Email" htmlFor="reg-email" error={form.errors.email}>
          <Input
            id="reg-email"
            type="email"
            autoComplete="email"
            placeholder="ban@example.com"
            value={form.values.email}
            hasError={Boolean(form.errors.email)}
            onChange={(event) => form.setField('email', event.target.value)}
          />
        </FormField>

        <FormField
          label="Tên người dùng (username)"
          htmlFor="reg-username"
          error={form.errors.username}
          hint="Chữ cái không dấu và số, không khoảng trắng."
          counter={{ current: form.values.username.length, max: USERNAME_MAX_LENGTH }}
        >
          <Input
            id="reg-username"
            autoComplete="username"
            maxLength={USERNAME_MAX_LENGTH}
            placeholder="janususer"
            value={form.values.username}
            hasError={Boolean(form.errors.username)}
            onChange={(event) => form.setField('username', event.target.value)}
          />
        </FormField>

        <FormField
          label="Tên hiển thị"
          htmlFor="reg-display-name"
          error={form.errors.display_name}
          hint="Chỉ gồm chữ cái và khoảng trắng."
          counter={{ current: form.values.display_name.length, max: DISPLAY_NAME_MAX_LENGTH }}
        >
          <Input
            id="reg-display-name"
            maxLength={DISPLAY_NAME_MAX_LENGTH}
            placeholder="Nguyễn Văn A"
            value={form.values.display_name}
            hasError={Boolean(form.errors.display_name)}
            onChange={(event) => form.setField('display_name', event.target.value)}
          />
        </FormField>

        <FormField label="Mật khẩu" htmlFor="reg-password" error={form.errors.password}>
          <Input
            id="reg-password"
            type="password"
            autoComplete="new-password"
            placeholder="Tạo mật khẩu mạnh"
            value={form.values.password}
            hasError={Boolean(form.errors.password)}
            onChange={(event) => form.setField('password', event.target.value)}
          />
        </FormField>

        <PasswordChecklist value={form.values.password} />

        <AlertBanner>{form.formError}</AlertBanner>

        <Button type="submit" block size="lg" isLoading={submitting}>
          Tạo tài khoản
        </Button>
      </form>
    </AuthCard>
  )
}
