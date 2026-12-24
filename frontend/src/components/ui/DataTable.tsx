import { ChevronLeft, ChevronRight } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/cn'
import { Button } from './Button'
import { EmptyState, Skeleton } from './Feedback'

export interface ColumnDef<T> {
  key: string
  header: string
  className?: string
  render: (row: T) => ReactNode
}

export interface DataTableProps<T> {
  columns: ColumnDef<T>[]
  data: T[]
  getRowKey: (row: T) => string
  isLoading?: boolean
  emptyTitle?: string
  emptyDescription?: string
  className?: string
}

export function DataTable<T>({
  columns,
  data,
  getRowKey,
  isLoading = false,
  emptyTitle = 'Không có dữ liệu',
  emptyDescription,
  className,
}: DataTableProps<T>) {
  if (isLoading) {
    return (
      <div className="space-y-2.5 p-4">
        {Array.from({ length: 5 }).map((_, index) => (
          <Skeleton key={index} className="h-12 w-full" />
        ))}
      </div>
    )
  }

  if (data.length === 0) {
    return (
      <div className="p-6">
        <EmptyState title={emptyTitle} description={emptyDescription} className="border-0 bg-transparent py-6" />
      </div>
    )
  }

  return (
    <div className={cn('w-full overflow-x-auto', className)}>
      <table className="w-full border-collapse text-left text-sm">
        <thead>
          <tr className="border-b border-border-subtle bg-surface-2/70">
            {columns.map((column) => (
              <th
                key={column.key}
                className={cn(
                  'whitespace-nowrap px-4 py-3 text-xs font-semibold text-secondary',
                  column.className,
                )}
              >
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-border-subtle">
          {data.map((row) => (
            <tr key={getRowKey(row)} className="transition-colors hover:bg-surface-2/50">
              {columns.map((column) => (
                <td key={column.key} className={cn('px-4 py-3.5 align-middle text-primary', column.className)}>
                  {column.render(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export interface PaginationProps {
  page: number
  totalPages: number
  total?: number
  onPageChange: (page: number) => void
  className?: string
}

export function Pagination({ page, totalPages, total, onPageChange, className }: PaginationProps) {
  if (totalPages <= 1 && (total === undefined || total === 0)) return null

  return (
    <div
      className={cn(
        'flex flex-wrap items-center justify-between gap-3 border-t border-border-subtle px-4 py-3 text-xs text-secondary',
        className,
      )}
    >
      <span className="tabular-nums">
        Trang <strong className="text-primary">{page}</strong> / {Math.max(1, totalPages)}
        {total !== undefined && <span className="ml-2 text-muted">({total.toLocaleString('vi-VN')} mục)</span>}
      </span>
      <div className="flex items-center gap-1.5">
        <Button
          variant="ghost"
          size="sm"
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
          leftIcon={<ChevronLeft className="size-3.5" />}
        >
          Trước
        </Button>
        <Button
          variant="ghost"
          size="sm"
          disabled={page >= totalPages}
          onClick={() => onPageChange(page + 1)}
          rightIcon={<ChevronRight className="size-3.5" />}
        >
          Sau
        </Button>
      </div>
    </div>
  )
}
