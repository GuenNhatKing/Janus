import { apiGet, apiPost, apiPostForm } from '@/lib/api-client'
import type { MessageResponse } from '@/lib/types'
import type {
  ChangePasswordPayload,
  LoginPayload,
  RegisterPayload,
  TokenResponse,
  UserResponse,
} from './types'

export const authApi = {
  register(payload: RegisterPayload) {
    return apiPost<UserResponse, RegisterPayload>('/auth/register', payload)
  },
  login(payload: LoginPayload) {
    return apiPostForm<TokenResponse>('/auth/login', {
      username: payload.username,
      password: payload.password,
    })
  },
  logout() {
    return apiPost<MessageResponse>('/auth/logout')
  },
  requestEmailOtp(email: string) {
    return apiPost<MessageResponse, { email: string }>('/auth/email-verification/request', { email })
  },
  confirmEmailOtp(email: string, otp: string) {
    return apiPost<MessageResponse, { email: string; otp: string }>('/auth/email-verification/confirm', {
      email,
      otp,
    })
  },
  changePassword(payload: ChangePasswordPayload) {
    return apiPost<MessageResponse, ChangePasswordPayload>('/auth/change-password', payload)
  },
  getMe() {
    return apiGet<UserResponse>('/users/me')
  },
}
