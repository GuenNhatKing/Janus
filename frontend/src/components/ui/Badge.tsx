import type { ReactNode } from 'react'
import { cn } from '@/lib/cn'
import type { BadgeTone, EnumMeta } from '@/lib/enum-labels'

const TONE_CLASSES: Record<BadgeTone, string> = {
  neutral: 'bg-surface-3 text-secondary border-border-subtle',
  brand: 'bg-brand-soft text-brand-hover border-brand/25',
  accent: 'bg-accent-soft text-accent border-accent/25',
  success: 'bg-success-soft text-success border-success/25',
  warning: 'bg-warning-soft text-warning border-warning/25',
  danger: 'bg-danger-soft text-danger border-danger/25',
  info: 'bg-info-soft text-info border-info/25',
}

export interface BadgeProps {
  tone?: BadgeTone
  dot?: boolean
  className?: string
  children: ReactNode
}

export function Badge({ tone = 'neutral', dot = false, className, children }: BadgeProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[11px] font-semibold',
        TONE_CLASSES[tone],
        className,
      )}
    >
      {dot && <span className="size-1.5 rounded-full bg-current" />}
      {children}
    </span>
  )
}

export function StatusBadge({ meta, dot = true, className }: { meta: EnumMeta; dot?: boolean; className?: string }) {
  return (
    <Badge tone={meta.tone} dot={dot} className={className}>
      {meta.label}
    </Badge>
  )
}
