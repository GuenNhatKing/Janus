import axios, { type AxiosRequestConfig, type InternalAxiosRequestConfig } from 'axios'

const ACCESS_TOKEN_KEY = 'janus.access_token'
const REFRESH_TOKEN_KEY = 'janus.refresh_token'
const RAW_BASE = import.meta.env.VITE_API_BASE_URL || '/api/v1'
export const API_BASE_URL = RAW_BASE.endsWith('/') ? RAW_BASE.slice(0, -1) : RAW_BASE

export interface AuthTokenPair {
  access_token: string
  refresh_token: string
  token_type?: string
}

export const tokenStorage = {
  getAccessToken(): string | null {
    return localStorage.getItem(ACCESS_TOKEN_KEY)
  },
  getRefreshToken(): string | null {
    return localStorage.getItem(REFRESH_TOKEN_KEY)
  },
  setTokens(tokens: AuthTokenPair): void {
    localStorage.setItem(ACCESS_TOKEN_KEY, tokens.access_token)
    localStorage.setItem(REFRESH_TOKEN_KEY, tokens.refresh_token)
  },
  clear(): void {
    localStorage.removeItem(ACCESS_TOKEN_KEY)
    localStorage.removeItem(REFRESH_TOKEN_KEY)
  },
}

type SessionExpiredListener = () => void
let onSessionExpired: SessionExpiredListener | null = null

export function registerSessionExpiredHandler(listener: SessionExpiredListener): () => void {
  onSessionExpired = listener
  return () => {
    if (onSessionExpired === listener) onSessionExpired = null
  }
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 30_000,
})

interface RetryableConfig extends InternalAxiosRequestConfig {
  _retry?: boolean
}

const SKIP_REFRESH_PATHS = ['/auth/login', '/auth/refresh', '/auth/register']

// Single in-flight refresh promise prevents concurrent 401s from invalidating rotated refresh tokens.
let refreshPromise: Promise<string> | null = null

async function rotateAccessToken(): Promise<string> {
  if (refreshPromise) return refreshPromise

  const refreshToken = tokenStorage.getRefreshToken()
  if (!refreshToken) {
    tokenStorage.clear()
    onSessionExpired?.()
    throw new Error('Phiên đăng nhập đã hết hạn.')
  }

  refreshPromise = axios
    .post<AuthTokenPair>(`${API_BASE_URL}/auth/refresh`, {
      refresh_token: refreshToken,
    })
    .then(({ data }) => {
      tokenStorage.setTokens(data)
      return data.access_token
    })
    .catch((err) => {
      tokenStorage.clear()
      onSessionExpired?.()
      throw err
    })
    .finally(() => {
      refreshPromise = null
    })

  return refreshPromise
}

apiClient.interceptors.request.use((config) => {
  const token = tokenStorage.getAccessToken()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const config = error.config as RetryableConfig | undefined
    const status = error.response?.status
    const url = config?.url ?? ''
    const shouldSkip = SKIP_REFRESH_PATHS.some((path) => url.includes(path))

    if (status === 401 && config && !config._retry && !shouldSkip && tokenStorage.getRefreshToken()) {
      config._retry = true
      const nextToken = await rotateAccessToken()
      config.headers.Authorization = `Bearer ${nextToken}`
      return apiClient(config)
    }

    return Promise.reject(error)
  },
)

export function cleanParams(params?: object): Record<string, unknown> | undefined {
  if (!params) return undefined
  const entries = Object.entries(params).filter(([, value]) => value !== undefined && value !== null && value !== '')
  return entries.length ? Object.fromEntries(entries) : undefined
}

export async function apiGet<T>(url: string, params?: object, config?: AxiosRequestConfig): Promise<T> {
  const { data } = await apiClient.get<T>(url, { ...config, params: cleanParams(params) })
  return data
}

export async function apiPost<TRes, TReq = unknown>(
  url: string,
  body?: TReq,
  config?: AxiosRequestConfig,
): Promise<TRes> {
  const { data } = await apiClient.post<TRes>(url, body, config)
  return data
}

export async function apiPostForm<TRes>(
  url: string,
  fields: Record<string, string>,
  config?: AxiosRequestConfig,
): Promise<TRes> {
  const form = new URLSearchParams(fields)
  const { data } = await apiClient.post<TRes>(url, form, {
    ...config,
    headers: { 'Content-Type': 'application/x-www-form-urlencoded', ...config?.headers },
  })
  return data
}

export async function apiPatch<TRes, TReq = unknown>(
  url: string,
  body?: TReq,
  config?: AxiosRequestConfig,
): Promise<TRes> {
  const { data } = await apiClient.patch<TRes>(url, body, config)
  return data
}

export async function apiPut<TRes, TReq = unknown>(
  url: string,
  body?: TReq,
  config?: AxiosRequestConfig,
): Promise<TRes> {
  const { data } = await apiClient.put<TRes>(url, body, config)
  return data
}

export async function apiDelete<TRes = void>(url: string, config?: AxiosRequestConfig): Promise<TRes> {
  const { data } = await apiClient.delete<TRes>(url, config)
  return data
}

export async function uploadToPresignedUrl(
  uploadUrl: string,
  file: Blob,
  contentType: string,
  onProgress?: (percent: number) => void,
  signal?: AbortSignal,
): Promise<void> {
  await axios.put(uploadUrl, file, {
    headers: { 'Content-Type': contentType },
    signal,
    timeout: 0,
    onUploadProgress: (event) => {
      if (!onProgress || !event.total) return
      onProgress(Math.min(100, Math.round((event.loaded / event.total) * 100)))
    },
  })
}
