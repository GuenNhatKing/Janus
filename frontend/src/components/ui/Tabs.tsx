import type { ReactNode } from 'react'
import { cn } from '@/lib/cn'

export interface TabItem<T extends string = string> {
  id: T
  label: string
  count?: number
  icon?: ReactNode
}

export interface TabsProps<T extends string = string> {
  items: TabItem<T>[]
  value: T
  onChange: (value: T) => void
  variant?: 'pill' | 'underline'
  className?: string
}

export function Tabs<T extends string = string>({
  items,
  value,
  onChange,
  variant = 'pill',
  className,
}: TabsProps<T>) {
  if (variant === 'underline') {
    return (
      <div
        role="tablist"
        className={cn(
          'flex items-center gap-1 overflow-x-auto border-b border-border-subtle',
          className,
        )}
      >
        {items.map((item) => {
          const active = item.id === value
          return (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => onChange(item.id)}
              className={cn(
                'relative inline-flex shrink-0 items-center gap-2 px-4 py-3 text-sm font-medium transition-colors',
                active ? 'text-primary' : 'text-secondary hover:text-primary',
              )}
            >
              {item.icon}
              <span>{item.label}</span>
              {item.count !== undefined && (
                <span
                  className={cn(
                    'rounded-full px-2 py-0.5 text-[11px] font-semibold tabular-nums',
                    active ? 'bg-brand-soft text-brand-hover' : 'bg-surface-2 text-muted',
                  )}
                >
                  {item.count}
                </span>
              )}
              {active && <span className="absolute inset-x-2 bottom-0 h-0.5 rounded-full bg-brand" />}
            </button>
          )
        })}
      </div>
    )
  }

  return (
    <div
      role="tablist"
      className={cn(
        'inline-flex max-w-full items-center gap-1 overflow-x-auto rounded-full border border-border-subtle bg-surface-1 p-1',
        className,
      )}
    >
      {items.map((item) => {
        const active = item.id === value
        return (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(item.id)}
            className={cn(
              'inline-flex h-8 shrink-0 items-center gap-1.5 rounded-full px-3.5 text-xs font-semibold transition-colors',
              active
                ? 'bg-brand text-white shadow-sm'
                : 'text-secondary hover:bg-surface-2 hover:text-primary',
            )}
          >
            {item.icon}
            <span>{item.label}</span>
            {item.count !== undefined && (
              <span className={cn('tabular-nums', active ? 'text-white/85' : 'text-muted')}>
                ({item.count})
              </span>
            )}
          </button>
        )
      })}
    </div>
  )
}
