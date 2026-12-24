import { createRootRoute, Link, Outlet } from '@tanstack/react-router'
import { Button, EmptyState } from '@/components/ui'

export const Route = createRootRoute({
  component: () => <Outlet />,
  notFoundComponent: () => (
    <div className="flex min-h-dvh items-center justify-center bg-canvas p-6">
      <EmptyState
        title="Không tìm thấy trang"
        description="Đường dẫn bạn truy cập không tồn tại hoặc đã bị gỡ bỏ."
        action={
          <Link to="/">
            <Button>Về trang chủ</Button>
          </Link>
        }
      />
    </div>
  ),
})
