export interface LabelResponse {
  id: string
  name: string
  slug: string
  description: string | null
}

export interface LabelCreatePayload {
  name: string
  slug: string
  description?: string | null
}

export interface LabelUpdatePayload {
  name?: string
  slug?: string
  description?: string | null
}
