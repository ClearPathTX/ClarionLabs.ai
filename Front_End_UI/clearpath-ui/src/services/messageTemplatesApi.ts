import { authApi } from './authApi'
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'

export interface MessageTemplate {
  id: number
  name: string
  content: string
  facility_name: string | null
  form_id: string | null
  campaign_id: string | null
  media_url: string | null
  is_active: boolean
  priority: number
  created_at: string
  updated_at: string | null
  created_by: number | null
}

export interface MessageTemplateCreate {
  name: string
  content: string
  facility_name?: string | null
  form_id?: string | null
  campaign_id?: string | null
  media_url?: string | null
  is_active?: boolean
  priority?: number
}

export interface MessageTemplateUpdate {
  name?: string
  content?: string
  facility_name?: string | null
  form_id?: string | null
  campaign_id?: string | null
  media_url?: string | null
  is_active?: boolean
  priority?: number
}

export interface MessageTemplateListResponse {
  templates: MessageTemplate[]
  total: number
}

export interface SendTestMessageRequest {
  template_id: number
  phone_number: string
  test_data?: Record<string, string>
}

export interface SendTestMessageResponse {
  success: boolean
  message_handle: string | null
  preview_content: string
  error: string | null
}

class MessageTemplatesApiService {
  private baseUrl: string

  constructor() {
    this.baseUrl = API_URL
  }

  private getAuthHeader(): string {
    const token = authApi.getToken()
    if (token && !token.startsWith('mock-')) {
      return `Bearer ${token}`
    }
    return ''
  }

  async getTemplates(params?: {
    facility_name?: string
    is_active?: boolean
    skip?: number
    limit?: number
  }): Promise<MessageTemplateListResponse> {
    const searchParams = new URLSearchParams()
    if (params?.facility_name) searchParams.set('facility_name', params.facility_name)
    if (params?.is_active !== undefined) searchParams.set('is_active', String(params.is_active))
    if (params?.skip) searchParams.set('skip', String(params.skip))
    if (params?.limit) searchParams.set('limit', String(params.limit))

    const query = searchParams.toString()
    const response = await apiFetch(`${this.baseUrl}/message-templates${query ? `?${query}` : ''}`, {
      method: 'GET',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })

    if (!response.ok) {
      throw new Error(`Failed to fetch templates: ${response.statusText}`)
    }

    return await response.json()
  }

  async getTemplate(id: number): Promise<MessageTemplate> {
    const response = await apiFetch(`${this.baseUrl}/message-templates/${id}`, {
      method: 'GET',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })

    if (!response.ok) {
      throw new Error(`Failed to fetch template: ${response.statusText}`)
    }

    return await response.json()
  }

  async createTemplate(template: MessageTemplateCreate): Promise<MessageTemplate> {
    const response = await apiFetch(`${this.baseUrl}/message-templates`, {
      method: 'POST',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(template),
    })

    if (!response.ok) {
      throw new Error(`Failed to create template: ${response.statusText}`)
    }

    return await response.json()
  }

  async updateTemplate(id: number, updates: MessageTemplateUpdate): Promise<MessageTemplate> {
    const response = await apiFetch(`${this.baseUrl}/message-templates/${id}`, {
      method: 'PUT',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(updates),
    })

    if (!response.ok) {
      throw new Error(`Failed to update template: ${response.statusText}`)
    }

    return await response.json()
  }

  async deleteTemplate(id: number): Promise<void> {
    const response = await apiFetch(`${this.baseUrl}/message-templates/${id}`, {
      method: 'DELETE',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })

    if (!response.ok) {
      throw new Error(`Failed to delete template: ${response.statusText}`)
    }
  }

  async sendTestMessage(request: SendTestMessageRequest): Promise<SendTestMessageResponse> {
    const response = await apiFetch(`${this.baseUrl}/message-templates/test`, {
      method: 'POST',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(request),
    })

    if (!response.ok) {
      throw new Error(`Failed to send test message: ${response.statusText}`)
    }

    return await response.json()
  }

  async getFacilities(): Promise<string[]> {
    const response = await apiFetch(`${this.baseUrl}/message-templates/facilities/list`, {
      method: 'GET',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })

    if (!response.ok) {
      throw new Error(`Failed to fetch facilities: ${response.statusText}`)
    }

    return await response.json()
  }
}

export const messageTemplatesApi = new MessageTemplatesApiService()
