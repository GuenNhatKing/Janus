import { createFileRoute, Navigate, Outlet, useRouterState } from '@tanstack/react-router'
import { useAuth } from '@/features/auth/AuthContext'
import { PageLoader } from '@/components/ui'

export const Route = createFileRoute('/_app/_protected')({
  component: ProtectedGuard,
})

function ProtectedGuard() {
  const { isAuthenticated, isLoading } = useAuth()
  const { location } = useRouterState()

  if (isLoading) return <PageLoader label="Đang xác thực phiên đăng nhập…" />
  if (!isAuthenticated) {
    return <Navigate to="/login" search={{ redirect: location.href }} replace />
  }
  return <Outlet />
}
