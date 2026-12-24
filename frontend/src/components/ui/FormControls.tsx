import type { InputHTMLAttributes, ReactNode, SelectHTMLAttributes, TextareaHTMLAttributes } from 'react'
import { cn } from '@/lib/cn'

export interface FormFieldProps {
  label?: string
  htmlFor?: string
  optional?: boolean
  hint?: string
  error?: string
  counter?: { current: number; max: number }
  className?: string
  children: ReactNode
}

export function FormField({
  label,
  htmlFor,
  optional,
  hint,
  error,
  counter,
  className,
  children,
}: FormFieldProps) {
  return (
    <div className={cn('space-y-1.5', className)}>
      {(label || counter) && (
        <div className="flex items-center justify-between gap-2">
          {label ? (
            <label htmlFor={htmlFor} className="text-xs font-medium text-secondary">
              {label}
              {optional && <span className="ml-1.5 font-normal text-muted">(không bắt buộc)</span>}
            </label>
          ) : (
            <span />
          )}
          {counter && (
            <span
              className={cn(
                'text-[11px] tabular-nums',
                counter.current >= counter.max ? 'text-danger' : 'text-muted',
              )}
            >
              {counter.current}/{counter.max}
            </span>
          )}
        </div>
      )}
      {children}
      {error ? (
        <p role="alert" className="text-xs text-danger">
          {error}
        </p>
      ) : hint ? (
        <p className="text-xs text-muted">{hint}</p>
      ) : null}
    </div>
  )
}

const CONTROL_BASE =
  'rounded-lg border border-border-subtle bg-surface-2 text-sm text-primary placeholder:text-muted outline-none transition-colors focus:border-brand focus:ring-2 focus:ring-brand/20 disabled:opacity-60 disabled:cursor-not-allowed'

function hasUnprefixedClass(className: string | undefined, prefix: string): boolean {
  return Boolean(className && new RegExp(`(?:^|\\s)${prefix}`).test(className))
}

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  hasError?: boolean
}

export function Input({ hasError, className, ...props }: InputProps) {
  return (
    <input
      className={cn(
        CONTROL_BASE,
        !hasUnprefixedClass(className, 'w-') && 'w-full',
        !hasUnprefixedClass(className, 'h-') && 'h-10',
        'px-3.5',
        hasError && 'border-danger focus:border-danger focus:ring-danger/20',
        className,
      )}
      {...props}
    />
  )
}

export interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  hasError?: boolean
}

export function Textarea({ hasError, className, rows = 3, ...props }: TextareaProps) {
  return (
    <textarea
      rows={rows}
      className={cn(
        CONTROL_BASE,
        !hasUnprefixedClass(className, 'w-') && 'w-full',
        'px-3.5 py-2.5 leading-relaxed resize-y',
        hasError && 'border-danger focus:border-danger focus:ring-danger/20',
        className,
      )}
      {...props}
    />
  )
}

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  hasError?: boolean
}

export function Select({ hasError, className, children, ...props }: SelectProps) {
  return (
    <select
      className={cn(
        CONTROL_BASE,
        !hasUnprefixedClass(className, 'w-') && 'w-full',
        !hasUnprefixedClass(className, 'h-') && 'h-10',
        'px-3 pr-8',
        hasError && 'border-danger focus:border-danger focus:ring-danger/20',
        className,
      )}
      {...props}
    >
      {children}
    </select>
  )
}

export interface SwitchProps {
  checked: boolean
  onChange: (checked: boolean) => void
  label?: string
  description?: string
  disabled?: boolean
}

export function Switch({ checked, onChange, label, description, disabled }: SwitchProps) {
  return (
    <label className={cn('inline-flex items-center gap-3 select-none', disabled ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer')}>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={cn(
          'relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border transition-colors',
          checked ? 'bg-brand border-brand' : 'bg-surface-3 border-border-strong',
        )}
      >
        <span
          className={cn(
            'inline-block size-4 rounded-full bg-white shadow transition-transform',
            checked ? 'translate-x-6' : 'translate-x-1',
          )}
        />
      </button>
      {(label || description) && (
        <span className="flex flex-col">
          {label && <span className="text-sm font-medium text-primary">{label}</span>}
          {description && <span className="text-xs text-muted">{description}</span>}
        </span>
      )}
    </label>
  )
}
