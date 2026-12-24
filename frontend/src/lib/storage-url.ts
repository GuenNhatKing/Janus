const RAW_PUBLIC_STORAGE = import.meta.env.VITE_STORAGE_PUBLIC_URL?.trim() || ''
const PUBLIC_STORAGE_BASE = RAW_PUBLIC_STORAGE.replace(/\/+$/, '')

export function resolveThumbnailUrl(thumbnailPath: string | null | undefined): string | null {
  if (!thumbnailPath) return null
  if (/^https?:\/\//i.test(thumbnailPath)) return thumbnailPath
  if (!PUBLIC_STORAGE_BASE) return null
  const normalized = thumbnailPath.replace(/^\/+/, '')
  return `${PUBLIC_STORAGE_BASE}/${normalized}`
}
