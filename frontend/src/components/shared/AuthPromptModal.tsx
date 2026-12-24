import { Link } from '@tanstack/react-router'
import { LogIn } from 'lucide-react'
import { Button, Modal } from '@/components/ui'

export function AuthPromptModal({
  open,
  onClose,
  redirectTo = '/',
  actionLabel = 'thực hiện thao tác này',
}: {
  open: boolean
  onClose: () => void
  redirectTo?: string
  actionLabel?: string
}) {
  return (
    <Modal open={open} title="Yêu cầu đăng nhập" size="sm" onClose={onClose}>
      <div className="space-y-4 text-center">
        <div className="mx-auto grid size-12 place-items-center rounded-2xl bg-brand-soft text-brand">
          <LogIn className="size-6" />
        </div>
        <p className="text-sm text-secondary">
          Bạn cần đăng nhập để {actionLabel}.
        </p>
        <div className="flex items-center justify-center gap-2 pt-1">
          <Link to="/login" search={{ redirect: redirectTo }} onClick={onClose}>
            <Button>Đăng nhập</Button>
          </Link>
          <Link to="/register" onClick={onClose}>
            <Button variant="ghost">Đăng ký</Button>
          </Link>
        </div>
      </div>
    </Modal>
  )
}
