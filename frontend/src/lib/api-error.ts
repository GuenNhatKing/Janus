import { isAxiosError } from 'axios'
import { formatDateTime } from './format'

export interface NormalizedApiError {
  status: number
  message: string
  fieldErrors: Record<string, string>
  retryAfterSeconds: number | null
}

interface FastApiValidationIssue {
  loc?: Array<string | number>
  msg?: string
  type?: string
}

function parseRetryAfter(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value) && value > 0) return Math.ceil(value)
  if (typeof value === 'string') {
    const parsed = Number.parseInt(value, 10)
    if (Number.isFinite(parsed) && parsed > 0) return parsed
  }
  return null
}

const UTC_DATETIME_PATTERN = /(\d{2})\/(\d{2})\/(\d{4}) (\d{2}):(\d{2}) UTC/g

function localizeUtcTimestamps(message: string): string {
  return message.replace(UTC_DATETIME_PATTERN, (match, day, month, year, hour, minute) => {
    const iso = `${year}-${month}-${day}T${hour}:${minute}:00Z`
    const formatted = formatDateTime(iso)
    return formatted === '—' ? match : formatted
  })
}

export function normalizeApiError(error: unknown, fallback = 'Đã xảy ra lỗi. Vui lòng thử lại.'): NormalizedApiError {
  if (isAxiosError(error)) {
    const status = error.response?.status ?? 0
    const data = error.response?.data as { detail?: string | FastApiValidationIssue[] } | undefined
    const retryAfterSeconds = parseRetryAfter(error.response?.headers?.['retry-after'])
    const fieldErrors: Record<string, string> = {}

    if (typeof data?.detail === 'string' && data.detail.trim()) {
      return {
        status,
        message: localizeUtcTimestamps(data.detail),
        fieldErrors,
        retryAfterSeconds,
      }
    }

    if (Array.isArray(data?.detail)) {
      for (const issue of data.detail) {
        const loc = issue.loc ?? []
        const field = String(loc[loc.length - 1] ?? '')
        if (field && issue.msg) {
          fieldErrors[field] = issue.msg.replace(/^Value error,\s*/i, '')
        }
      }
      const firstMessage = Object.values(fieldErrors)[0]
      return {
        status,
        message: firstMessage || 'Dữ liệu gửi lên không hợp lệ.',
        fieldErrors,
        retryAfterSeconds,
      }
    }

    if (status === 0) {
      return {
        status: 0,
        message: 'Không kết nối được tới máy chủ. Vui lòng kiểm tra kết nối mạng.',
        fieldErrors,
        retryAfterSeconds: null,
      }
    }

    return {
      status,
      message: `${fallback} (HTTP ${status})`,
      fieldErrors,
      retryAfterSeconds,
    }
  }

  if (error instanceof Error && error.message) {
    return {
      status: 0,
      message: error.message,
      fieldErrors: {},
      retryAfterSeconds: null,
    }
  }

  return {
    status: 0,
    message: fallback,
    fieldErrors: {},
    retryAfterSeconds: null,
  }
}

export function getErrorMessage(error: unknown, fallback?: string): string {
  return normalizeApiError(error, fallback).message
}
