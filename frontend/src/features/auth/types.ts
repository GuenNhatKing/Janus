import type { UserRole } from '@/lib/enum-labels'

export interface UserResponse {
  id: string
  email: string
  username: string
  display_name: string
  bio: string | null
  avatar_url: string | null
  role: UserRole
  is_active: boolean
  is_email_verified: boolean
  created_at: string
  updated_at: string
}

export interface TokenResponse {
  access_token: string
  refresh_token: string
  token_type: string
}

export interface RegisterPayload {
  email: string
  username: string
  display_name: string
  password: string
}

export interface LoginPayload {
  username: string
  password: string
}

export interface ChangePasswordPayload {
  old_password: string
  new_password: string
}
