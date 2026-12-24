import { createFileRoute, Navigate, Outlet, useRouterState } from '@tanstack/react-router'
import { useAuth } from '@/features/auth/AuthContext'
import { PageLoader } from '@/components/ui'

export const Route = createFileRoute('/_app/_protected')({
  component: ProtectedGuard,
})

function ProtectedGuard() {
  const { isAuthenticated, isLoading } = useAuth()
  const pathname = useRouterState({ select: (state) => state.location.pathname })

  if (isLoading) return <PageLoader label="Đang xác thực phiên đăng nhập…" />
  if (!isAuthenticated) {
    return <Navigate to="/login" search={pathname === '/login' ? undefined : { redirect: pathname }} replace />
  }
  return <Outlet />
}
