import { Check } from 'lucide-react'
import { cn } from '@/lib/cn'
import { useLabels } from '@/features/labels/hooks'
import { Spinner } from '@/components/ui'

export function LabelMultiSelect({
  value,
  onChange,
  disabled = false,
}: {
  value: string[]
  onChange: (ids: string[]) => void
  disabled?: boolean
}) {
  const { data, isLoading } = useLabels(100)
  const labels = data?.items ?? []

  if (isLoading) return <Spinner label="Đang tải danh sách nhãn…" />
  if (labels.length === 0) return <p className="text-xs text-muted">Chưa có nhãn nội dung nào.</p>

  function toggle(id: string): void {
    if (disabled) return
    if (value.includes(id)) {
      onChange(value.filter((item) => item !== id))
    } else {
      onChange([...value, id])
    }
  }

  return (
    <div className="flex flex-wrap gap-2">
      {labels.map((label) => {
        const selected = value.includes(label.id)
        return (
          <button
            key={label.id}
            type="button"
            disabled={disabled}
            onClick={() => toggle(label.id)}
            className={cn(
              'inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors',
              selected
                ? 'border-brand/40 bg-brand-soft text-brand-hover'
                : 'border-border-subtle bg-surface-2 text-secondary hover:border-border-strong hover:text-primary',
              disabled && 'opacity-50 cursor-not-allowed',
            )}
          >
            {selected && <Check className="size-3.5" />}
            <span>{label.name}</span>
          </button>
        )
      })}
    </div>
  )
}
