import type { HTMLAttributes, ReactNode } from 'react'
import { cn } from '@/lib/cn'
import type { BadgeTone } from '@/lib/enum-labels'

export function Card({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn('rounded-xl border border-border-subtle bg-surface-1 overflow-hidden', className)}
      {...props}
    />
  )
}

export function CardHeader({
  title,
  description,
  actions,
  className,
}: {
  title: string
  description?: string
  actions?: ReactNode
  className?: string
}) {
  return (
    <div
      className={cn(
        'flex flex-wrap items-center justify-between gap-4 border-b border-border-subtle px-5 py-4',
        className,
      )}
    >
      <div className="min-w-0">
        <h2 className="text-base font-semibold text-primary tracking-tight">{title}</h2>
        {description && <p className="mt-0.5 text-xs text-secondary">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}

export function CardBody({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('p-5', className)} {...props} />
}

const STAT_BAR: Record<BadgeTone, string> = {
  brand: 'bg-brand',
  accent: 'bg-accent',
  success: 'bg-success',
  warning: 'bg-warning',
  danger: 'bg-danger',
  info: 'bg-info',
  neutral: 'bg-border-strong',
}

export function StatCard({
  label,
  value,
  hint,
  tone = 'brand',
  icon,
  className,
}: {
  label: string
  value: string | number
  hint?: string
  tone?: BadgeTone
  icon?: ReactNode
  className?: string
}) {
  return (
    <div
      className={cn(
        'relative flex flex-col justify-between gap-3 rounded-xl border border-border-subtle bg-surface-1 p-5 overflow-hidden',
        className,
      )}
    >
      <span className={cn('absolute inset-y-4 left-0 w-1 rounded-r-full', STAT_BAR[tone])} />
      <div className="flex items-center justify-between gap-2 pl-1">
        <span className="text-xs font-medium text-secondary">{label}</span>
        {icon && <span className="text-muted">{icon}</span>}
      </div>
      <div className="pl-1">
        <strong className="block text-2xl font-bold tracking-tight text-primary tabular-nums sm:text-3xl">
          {typeof value === 'number' ? value.toLocaleString('vi-VN') : value}
        </strong>
        {hint && <span className="mt-1 block text-xs text-muted">{hint}</span>}
      </div>
    </div>
  )
}
