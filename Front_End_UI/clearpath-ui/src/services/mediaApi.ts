import { API_URL } from '../config'
import { apiFetch } from './apiFetch'

export interface GenerateMediaRequest {
  media_type: 'image' | 'video'
  prompt: string
  video_length?: number
  overlay_text?: string
  cta_text?: string
  has_logo?: boolean
  logo_base64?: string
}

export interface GeneratedMedia {
  id: string
  type: 'image' | 'video'
  url: string
  prompt: string
  status: 'pending' | 'processing' | 'complete' | 'error'
  error?: string
  created_at: string
}

export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
}

export interface MediaChatRequest {
  message: string
  conversation_history: ChatMessage[]
}

export interface MediaChatResponse {
  message: string
  generated_media?: GeneratedMedia
  suggested_settings?: {
    media_type?: 'image' | 'video'
    video_length?: number
    overlay_text?: string
    cta_text?: string
  }
}

const getAuthHeaders = () => {
  const token = localStorage.getItem('auth_token')
  return {
    'Content-Type': 'application/json',
    ...(token ? { 'Authorization': `Bearer ${token}` } : {})
  }
}

export const mediaApi = {
  /**
   * Generate media (image or video) using Sora
   */
  async generateMedia(request: GenerateMediaRequest): Promise<GeneratedMedia> {
    const response = await apiFetch(`${API_URL}/media/generate`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(request)
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Generation failed' }))
      throw new Error(error.detail || 'Failed to generate media')
    }

    return response.json()
  },

  /**
   * Chat with the creative assistant
   */
  async chat(request: MediaChatRequest): Promise<MediaChatResponse> {
    const response = await apiFetch(`${API_URL}/media/chat`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(request)
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Chat failed' }))
      throw new Error(error.detail || 'Failed to get response')
    }

    return response.json()
  },

  /**
   * Get generation status for async operations
   */
  async getGenerationStatus(generationId: string): Promise<GeneratedMedia> {
    const response = await apiFetch(`${API_URL}/media/status/${generationId}`, {
      method: 'GET',
      headers: getAuthHeaders()
    })

    if (!response.ok) {
      throw new Error('Failed to get generation status')
    }

    return response.json()
  },

  /**
   * Get user's media generation history
   */
  async getHistory(limit: number = 20, offset: number = 0): Promise<GeneratedMedia[]> {
    const response = await apiFetch(`${API_URL}/media/history?limit=${limit}&offset=${offset}`, {
      method: 'GET',
      headers: getAuthHeaders()
    })

    if (!response.ok) {
      throw new Error('Failed to get media history')
    }

    return response.json()
  },

  /**
   * Delete generated media
   */
  async deleteMedia(mediaId: string): Promise<void> {
    const response = await apiFetch(`${API_URL}/media/${mediaId}`, {
      method: 'DELETE',
      headers: getAuthHeaders()
    })

    if (!response.ok) {
      throw new Error('Failed to delete media')
    }
  }
}
