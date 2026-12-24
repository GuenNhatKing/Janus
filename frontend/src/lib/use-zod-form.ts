import { useState } from 'react'
import type { z } from 'zod'
import { normalizeApiError } from './api-error'

export type FieldErrors = Record<string, string>

export function extractZodErrors(error: z.ZodError): FieldErrors {
  const fieldErrors: FieldErrors = {}
  for (const issue of error.issues) {
    const key = String(issue.path[0] ?? 'form')
    if (!fieldErrors[key]) {
      fieldErrors[key] = issue.message
    }
  }
  return fieldErrors
}

export function useZodForm<TSchema extends z.ZodType>(
  schema: TSchema,
  initialValues: z.input<TSchema>,
) {
  const [values, setValues] = useState<z.input<TSchema>>(initialValues)
  const [errors, setErrors] = useState<FieldErrors>({})
  const [formError, setFormError] = useState<string>('')

  function setField<K extends keyof z.input<TSchema>>(field: K, value: z.input<TSchema>[K]): void {
    setValues((prev) => ({ ...(prev as Record<string, unknown>), [field]: value }) as z.input<TSchema>)
    setErrors((prev) => {
      if (!prev[String(field)]) return prev
      const next = { ...prev }
      delete next[String(field)]
      return next
    })
    if (formError) setFormError('')
  }

  function validate(overrideValues?: z.input<TSchema>): z.output<TSchema> | null {
    const result = schema.safeParse(overrideValues ?? values)
    if (!result.success) {
      setErrors(extractZodErrors(result.error))
      return null
    }
    setErrors({})
    setFormError('')
    return result.data
  }

  function applyApiError(error: unknown, fallback?: string): void {
    const normalized = normalizeApiError(error, fallback)
    if (Object.keys(normalized.fieldErrors).length > 0) {
      setErrors((prev) => ({ ...prev, ...normalized.fieldErrors }))
    }
    setFormError(normalized.message)
  }

  function reset(nextValues: z.input<TSchema> = initialValues): void {
    setValues(nextValues)
    setErrors({})
    setFormError('')
  }

  return {
    values,
    setValues,
    errors,
    setErrors,
    formError,
    setFormError,
    setField,
    validate,
    applyApiError,
    reset,
  }
}
