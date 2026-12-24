import { Link } from '@tanstack/react-router'
import { ArrowLeft, Check, Play, X } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/cn'
import { getPasswordChecks } from '@/lib/schemas'

export function AuthCard({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string
  subtitle: string
  children: ReactNode
  footer?: ReactNode
}) {
  return (
    <div className="w-full max-w-md rounded-2xl border border-border-subtle bg-surface-1/95 p-7 shadow-2xl backdrop-blur-sm">
      <div className="flex items-center justify-between gap-2">
        <Link to="/" className="inline-flex items-center gap-2.5 text-lg font-extrabold tracking-tight text-primary">
          <span className="grid size-8 place-items-center rounded-lg bg-brand text-white shadow-md shadow-brand/30">
            <Play className="ml-0.5 size-4 fill-white" />
          </span>
          <span>Janus</span>
        </Link>
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-secondary hover:text-primary"
        >
          <ArrowLeft className="size-3.5" />
          Trang chủ
        </Link>
      </div>
      <div className="mt-6">
        <h1 className="text-xl font-bold tracking-tight text-primary">{title}</h1>
        <p className="mt-1.5 text-xs leading-relaxed text-secondary">{subtitle}</p>
      </div>
      <div className="mt-6">{children}</div>
      {footer && <div className="mt-5 text-center text-xs text-secondary">{footer}</div>}
    </div>
  )
}

export function PasswordChecklist({ value }: { value: string }) {
  const checks = getPasswordChecks(value)
  return (
    <ul className="grid grid-cols-1 gap-1.5 rounded-lg border border-border-subtle bg-subtle/70 p-3 sm:grid-cols-2">
      {checks.map((item) => (
        <li
          key={item.label}
          className={cn(
            'flex items-center gap-1.5 text-[11px]',
            item.ok ? 'text-success' : 'text-muted',
          )}
        >
          {item.ok ? <Check className="size-3.5 shrink-0" /> : <X className="size-3.5 shrink-0" />}
          <span>{item.label}</span>
        </li>
      ))}
    </ul>
  )
}
