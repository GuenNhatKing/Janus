import { AlertCircle, CheckCircle2, Info, Loader2 } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/cn'

export function Spinner({ label, className }: { label?: string; className?: string }) {
  return (
    <div className={cn('inline-flex items-center gap-2 text-sm text-secondary', className)} role="status">
      <Loader2 className="size-4 animate-spin text-brand" />
      {label && <span>{label}</span>}
    </div>
  )
}

export function PageLoader({ label = 'Đang tải dữ liệu…' }: { label?: string }) {
  return (
    <div className="flex min-h-[40vh] w-full items-center justify-center p-8">
      <Spinner label={label} />
    </div>
  )
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn('animate-pulse rounded-lg bg-surface-3', className)} />
}

type AlertTone = 'danger' | 'warning' | 'success' | 'info'

const ALERT_STYLES: Record<AlertTone, string> = {
  danger: 'border-danger/30 bg-danger-soft text-danger',
  warning: 'border-warning/30 bg-warning-soft text-warning',
  success: 'border-success/30 bg-success-soft text-success',
  info: 'border-info/30 bg-info-soft text-info',
}

export function AlertBanner({
  tone = 'danger',
  children,
  className,
}: {
  tone?: AlertTone
  children: ReactNode
  className?: string
}) {
  if (!children) return null
  const Icon = tone === 'success' ? CheckCircle2 : tone === 'info' ? Info : AlertCircle
  return (
    <div
      role="alert"
      className={cn(
        'flex items-start gap-2.5 rounded-lg border px-3.5 py-2.5 text-xs leading-relaxed',
        ALERT_STYLES[tone],
        className,
      )}
    >
      <Icon className="mt-0.5 size-4 shrink-0" />
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  )
}

export function EmptyState({
  icon,
  title,
  description,
  action,
  className,
}: {
  icon?: ReactNode
  title: string
  description?: string
  action?: ReactNode
  className?: string
}) {
  return (
    <div
      className={cn(
        'mx-auto flex w-full max-w-md flex-col items-center justify-center rounded-2xl border border-dashed border-border-strong bg-subtle/60 px-6 py-10 text-center',
        className,
      )}
    >
      {icon && (
        <div className="mb-3 grid size-12 place-items-center rounded-2xl bg-surface-2 text-secondary">
          {icon}
        </div>
      )}
      <h3 className="text-sm font-semibold text-primary">{title}</h3>
      {description && <p className="mt-1.5 text-xs leading-relaxed text-secondary">{description}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}
