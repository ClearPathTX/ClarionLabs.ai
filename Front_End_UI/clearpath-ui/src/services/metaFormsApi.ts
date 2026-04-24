/**
 * API client for the Meta lead-forms → CTM forwarding settings page.
 * Admin-only: all endpoints require a ClearPath admin JWT.
 */

import { authApi } from './authApi'
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'

export interface LinkedAd {
  ad_id?: string | null
  ad_name?: string | null
  campaign_name?: string | null
  last_seen_at?: string | null
}

export interface MetaForm {
  id: string
  organization_id: string
  page_id: string | null
  page_name: string | null
  form_id: string
  form_name: string | null
  ctm_receiver_url: string | null
  ctm_form_reactor_id: string | null
  forwarding_enabled: boolean
  first_seen_at: string | null
  last_seen_at: string | null
  last_forwarded_at: string | null
  last_forward_error: string | null
  last_forward_status_code: number | null
  forward_error_count: number
  linked_ads: LinkedAd[]
}

export interface MetaFormUpdate {
  ctm_receiver_url?: string | null
  ctm_form_reactor_id?: string | null
  forwarding_enabled?: boolean
}

export interface CtmReactor {
  id: string
  ctm_reactor_id: string
  name: string | null
  tracking_source: string | null
  receiver_url: string | null
  is_active: boolean
  linked_forms_count: number
  last_synced_at: string | null
}

export interface CtmReactorUpdate {
  receiver_url?: string | null
}

export interface MetaFormTestResult {
  ok: boolean
  status_code: number | null
  request_payload: Record<string, any>
  response_body: string | null
  error: string | null
}

export interface MetaFormAdsResponse {
  form_id: string
  ads: Array<{
    ad_id: string | null
    ad_name: string | null
    adset_id: string | null
    adset_name: string | null
    campaign_id: string | null
    campaign_name: string | null
  }>
}

class MetaFormsApiService {
  private baseUrl: string

  constructor() {
    this.baseUrl = `${API_URL}/meta-forms`
  }

  private async request<T>(
    endpoint: string,
    options: RequestInit = {}
  ): Promise<T> {
    const url = `${this.baseUrl}${endpoint}`
    const token = authApi.getToken()
    if (!token) {
      throw new Error('Not authenticated')
    }

    const response = await apiFetch(url, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
        ...(options.headers || {}),
      },
    })

    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Unknown error' }))
      throw new Error(err.detail || `HTTP ${response.status}`)
    }

    if (response.status === 204) {
      return undefined as unknown as T
    }

    return response.json() as Promise<T>
  }

  async listForms(): Promise<MetaForm[]> {
    return this.request<MetaForm[]>('/')
  }

  async updateForm(formId: string, update: MetaFormUpdate): Promise<MetaForm> {
    return this.request<MetaForm>(`/${encodeURIComponent(formId)}`, {
      method: 'PATCH',
      body: JSON.stringify(update),
    })
  }

  async refresh(): Promise<{ queued: boolean; task_id: string | null }> {
    return this.request('/refresh', { method: 'POST' })
  }

  async getAds(formId: string): Promise<MetaFormAdsResponse> {
    return this.request<MetaFormAdsResponse>(`/${encodeURIComponent(formId)}/ads`)
  }

  async testForwarding(formId: string): Promise<MetaFormTestResult> {
    return this.request<MetaFormTestResult>(
      `/${encodeURIComponent(formId)}/test`,
      { method: 'POST' }
    )
  }

  async listCtmReactors(): Promise<CtmReactor[]> {
    return this.request<CtmReactor[]>('/ctm-reactors')
  }

  async updateCtmReactor(
    reactorId: string,
    update: CtmReactorUpdate,
  ): Promise<CtmReactor> {
    return this.request<CtmReactor>(
      `/ctm-reactors/${encodeURIComponent(reactorId)}`,
      { method: 'PATCH', body: JSON.stringify(update) },
    )
  }

  async refreshCtmReactors(): Promise<{ queued: boolean; task_id: string | null }> {
    return this.request('/ctm-reactors/refresh', { method: 'POST' })
  }
}

export const metaFormsApi = new MetaFormsApiService()
