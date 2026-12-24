export interface UserPublicResponse {
  id: string
  username: string
  display_name: string
  bio: string | null
  avatar_url: string | null
  created_at: string
  updated_at: string
}

export interface UserUpdatePayload {
  username?: string
  display_name?: string
  bio?: string | null
}

export interface AvatarUploadResponse {
  upload_url: string
  expires_in: number
}

export interface AvatarDownloadResponse {
  download_url: string
  expires_in: number | null
}
