export interface VideoCommentResponse {
  id: string
  video_id: string
  author_id: string
  parent_id: string | null
  content: string
  like_count: number
  reply_count: number
  created_at: string
  updated_at: string
}
