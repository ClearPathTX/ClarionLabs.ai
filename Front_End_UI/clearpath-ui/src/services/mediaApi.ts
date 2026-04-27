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
  /** AI model override. Images: 'gpt-image','mystic','flux-2-pro','flux-2-turbo','hyperflux'. Videos: 'veo','wan-t2v','wan-i2v'. */
  model?: string
  /** Meta ad placement — auto-resolves image size */
  placement?: 'feed' | 'stories_reels' | 'right_column' | 'carousel'
  /** Primary text / body copy above the ad image in Feed */
  primary_text?: string
  [key: string]: unknown
}

export interface GeneratedMedia {
  id: string
  type: 'image' | 'video'
  url: string
  prompt: string
  status: 'pending' | 'processing' | 'complete' | 'error'
  error?: string
  created_at: string
  job_id?: string
  placement?: string
  primary_text?: string
}

export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
}

export interface MediaChatRequest {
  message: string
  conversation_history: ChatMessage[]
  account_id?: string | null
  logo_base64?: string | null
}

export interface MediaChatResponse {
  message: string
  generated_media?: GeneratedMedia
  suggested_settings?: {
    media_type?: 'image' | 'video'
    video_length?: number
    overlay_text?: string
    cta_text?: string
    primary_text?: string
    placement?: string
    style_preset?: string
    mood_tone?: string
    image_size?: string
  }
}

// --- Editing tool types ---

export interface UpscaleRequest {
  image_url: string
  scale_factor: '2x' | '4x' | '8x' | '16x'
}

export interface RelightRequest {
  image_url: string
  prompt: string
}

export interface StyleTransferRequest {
  image_url: string
  reference_image_url: string
}

// --- Audio types ---

export interface MusicRequest {
  prompt: string
  duration_seconds: number
}

export interface SoundEffectRequest {
  text: string
  duration_seconds: number
}

export interface AudioResult {
  url: string
  status: string
  tool: string
  job_id: string
}

// --- Capabilities (model picker data) ---

export interface ModelInfo {
  label: string
  description: string
  speed?: string
  quality?: string
  available: boolean
  default?: boolean
}

export interface Capabilities {
  available: boolean
  image_models: Record<string, ModelInfo>
  video_models: Record<string, ModelInfo>
  edit_tools: Record<string, ModelInfo>
  audio_tools: Record<string, ModelInfo>
}

export interface EditResult {
  id: string
  url: string
  status: string
  tool: string
  job_id: string
}

// --- Freepik search types ---

export interface FreepikImageResult {
  id: string
  url: string
  thumbnail_url: string
  width: number
  height: number
  alt_text: string | null
  attribution: string | null
  source: string
}

export interface FreepikSearchResponse {
  results: FreepikImageResult[]
  total: number
  page: number
  per_page: number
}

const getAuthHeaders = () => {
  const token = localStorage.getItem('auth_token')
  return {
    'Content-Type': 'application/json',
    ...(token ? { 'Authorization': `Bearer ${token}` } : {})
  }
}

async function jsonOrThrow<T>(response: Response, fallbackMsg: string): Promise<T> {
  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: fallbackMsg }))
    throw new Error(error.detail || fallbackMsg)
  }
  return response.json()
}

export const mediaApi = {
  // ---------------------------------------------------------------
  // Generation
  // ---------------------------------------------------------------

  async generateMedia(request: GenerateMediaRequest): Promise<GeneratedMedia> {
    const response = await apiFetch(`${API_URL}/media/generate`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(request)
    })
    return jsonOrThrow(response, 'Failed to generate media')
  },

  async chat(request: MediaChatRequest): Promise<MediaChatResponse> {
    const response = await apiFetch(`${API_URL}/media/chat`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(request)
    })
    return jsonOrThrow(response, 'Failed to get response')
  },

  async getGenerationStatus(generationId: string): Promise<GeneratedMedia> {
    const response = await apiFetch(`${API_URL}/media/status/${generationId}`, {
      method: 'GET',
      headers: getAuthHeaders()
    })
    return jsonOrThrow(response, 'Failed to get generation status')
  },

  async getHistory(limit: number = 20, offset: number = 0): Promise<GeneratedMedia[]> {
    const response = await apiFetch(`${API_URL}/media/history?limit=${limit}&offset=${offset}`, {
      method: 'GET',
      headers: getAuthHeaders()
    })
    return jsonOrThrow(response, 'Failed to get media history')
  },

  async deleteMedia(mediaId: string): Promise<void> {
    const response = await apiFetch(`${API_URL}/media/${mediaId}`, {
      method: 'DELETE',
      headers: getAuthHeaders()
    })
    if (!response.ok) throw new Error('Failed to delete media')
  },

  // ---------------------------------------------------------------
  // Capabilities (model picker)
  // ---------------------------------------------------------------

  async getCapabilities(): Promise<Capabilities> {
    const response = await apiFetch(`${API_URL}/media/capabilities`, {
      method: 'GET',
      headers: getAuthHeaders()
    })
    return jsonOrThrow(response, 'Failed to load capabilities')
  },

  // ---------------------------------------------------------------
  // Image editing tools (Freepik)
  // ---------------------------------------------------------------

  async upscaleImage(request: UpscaleRequest): Promise<EditResult> {
    const response = await apiFetch(`${API_URL}/media/edit/upscale`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(request)
    })
    return jsonOrThrow(response, 'Upscale failed')
  },

  async relightImage(request: RelightRequest): Promise<EditResult> {
    const response = await apiFetch(`${API_URL}/media/edit/relight`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(request)
    })
    return jsonOrThrow(response, 'Relight failed')
  },

  async styleTransfer(request: StyleTransferRequest): Promise<EditResult> {
    const response = await apiFetch(`${API_URL}/media/edit/style-transfer`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(request)
    })
    return jsonOrThrow(response, 'Style transfer failed')
  },

  // ---------------------------------------------------------------
  // Audio generation (Freepik)
  // ---------------------------------------------------------------

  async generateMusic(request: MusicRequest): Promise<AudioResult> {
    const response = await apiFetch(`${API_URL}/media/audio/music`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(request)
    })
    return jsonOrThrow(response, 'Music generation failed')
  },

  async generateSoundEffect(request: SoundEffectRequest): Promise<AudioResult> {
    const response = await apiFetch(`${API_URL}/media/audio/sound-effect`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(request)
    })
    return jsonOrThrow(response, 'Sound effect generation failed')
  },

  // ---------------------------------------------------------------
  // Freepik Stock Image Search
  // ---------------------------------------------------------------

  async searchFreepikImages(query: string, page = 1, perPage = 20): Promise<FreepikSearchResponse> {
    const params = new URLSearchParams({ q: query, page: String(page), per_page: String(perPage) })
    const response = await apiFetch(`${API_URL}/media/search/freepik?${params}`, {
      method: 'GET',
      headers: getAuthHeaders(),
    })
    return jsonOrThrow(response, 'Freepik search failed')
  },

  // ---------------------------------------------------------------
  // Canvas Export (save Fabric.js canvas as media)
  // ---------------------------------------------------------------

  async exportCanvas(dataUrl: string, prompt?: string, placement?: string, primaryText?: string): Promise<GeneratedMedia> {
    const response = await apiFetch(`${API_URL}/media/canvas/export`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify({
        data_url: dataUrl,
        prompt: prompt ?? 'Canvas export',
        placement: placement ?? 'feed',
        primary_text: primaryText ?? '',
      })
    })
    return jsonOrThrow(response, 'Canvas export failed')
  },
}
