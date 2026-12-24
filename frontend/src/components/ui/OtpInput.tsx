import { useRef, type ClipboardEvent, type KeyboardEvent } from 'react'
import { cn } from '@/lib/cn'
import { EMAIL_OTP_LENGTH } from '@/lib/schemas'

export interface OtpInputProps {
  value: string
  onChange: (value: string) => void
  disabled?: boolean
  hasError?: boolean
  length?: number
}

export function OtpInput({
  value,
  onChange,
  disabled = false,
  hasError = false,
  length = EMAIL_OTP_LENGTH,
}: OtpInputProps) {
  const refs = useRef<Array<HTMLInputElement | null>>([])
  const digits = Array.from({ length }, (_, index) => value[index] ?? '')

  function updateAt(index: number, char: string): void {
    const clean = char.replace(/\D/g, '')
    if (!clean) {
      const next = [...digits]
      next[index] = ''
      onChange(next.join('').trimEnd())
      return
    }
    const next = [...digits]
    next[index] = clean[clean.length - 1]
    onChange(next.join(''))
    if (index < length - 1) refs.current[index + 1]?.focus()
  }

  function handleKeyDown(index: number, event: KeyboardEvent<HTMLInputElement>): void {
    if (event.key === 'Backspace' && !digits[index] && index > 0) {
      refs.current[index - 1]?.focus()
    }
    if (event.key === 'ArrowLeft' && index > 0) {
      refs.current[index - 1]?.focus()
    }
    if (event.key === 'ArrowRight' && index < length - 1) {
      refs.current[index + 1]?.focus()
    }
  }

  function handlePaste(event: ClipboardEvent<HTMLInputElement>): void {
    event.preventDefault()
    const pasted = event.clipboardData.getData('text').replace(/\D/g, '').slice(0, length)
    if (!pasted) return
    onChange(pasted)
    const focusIndex = Math.min(pasted.length, length - 1)
    refs.current[focusIndex]?.focus()
  }

  return (
    <div className="flex items-center justify-center gap-2.5" role="group" aria-label="Mã xác thực OTP">
      {digits.map((digit, index) => (
        <input
          key={index}
          ref={(el) => {
            refs.current[index] = el
          }}
          type="text"
          inputMode="numeric"
          autoComplete={index === 0 ? 'one-time-code' : 'off'}
          maxLength={1}
          disabled={disabled}
          value={digit}
          aria-label={`Chữ số OTP thứ ${index + 1}`}
          onChange={(event) => updateAt(index, event.target.value)}
          onKeyDown={(event) => handleKeyDown(index, event)}
          onPaste={handlePaste}
          className={cn(
            'size-12 rounded-xl border bg-surface-2 text-center text-lg font-bold text-primary tabular-nums outline-none transition-all',
            'focus:border-brand focus:ring-2 focus:ring-brand/25 disabled:opacity-50',
            hasError ? 'border-danger' : digit ? 'border-border-strong' : 'border-border-subtle',
          )}
        />
      ))}
    </div>
  )
}
