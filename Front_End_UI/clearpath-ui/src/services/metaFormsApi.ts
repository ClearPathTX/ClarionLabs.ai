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
  meta_created_time: string | null  // From Meta Graph API; drives the date sort/group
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
  first_seen_at: string | null
  created_at: string | null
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

// =============================================================================
// Per-lead CTM forwarding monitoring
// =============================================================================

export type CtmForwardStatus = 'success' | 'failed' | 'queued' | 'skipped' | null

export interface FormLead {
  lead_id: number
  name: string | null
  phone: string | null
  state: string | null
  created_at: string | null
  ctm_forward_status: CtmForwardStatus
  ctm_forwarded_at: string | null
  ctm_last_attempt_at: string | null
  ctm_attempt_count: number
  ctm_last_error: string | null
  ctm_last_status_code: number | null
}

export interface FormLeadsPage {
  items: FormLead[]
  total: number
  limit: number
  offset: number
  page_stats: {
    success: number
    failed: number
    queued: number
    skipped: number
    unknown: number
  }
}

export interface FormSyncStats {
  form_id: string
  forwarding_enabled: boolean
  ctm_receiver_url_set: boolean
  total_leads: number
  success_count: number
  failed_count: number
  queued_count: number
  unknown_count: number
  last_24h: { success: number; failed: number }
  last_7d: { success: number; failed: number }
  oldest_unsynced_at: string | null
  newest_failure_at: string | null
  latest_error: string | null
}

export interface ManualSyncBody {
  start: string  // ISO 8601
  end: string    // ISO 8601
  only_failed?: boolean
  force?: boolean
  override_disabled?: boolean
}

export interface ManualSyncResponse {
  queued: boolean
  task_id: string | null
  estimated_leads: number
  message: string | null
}

export type FormHealth = 'healthy' | 'degraded' | 'failing' | 'inactive'

export interface FormHealthCard {
  form_id: string
  form_name: string | null
  page_id: string | null
  page_name: string | null
  forwarding_enabled: boolean
  ctm_receiver_url_set: boolean
  success_24h: number
  failed_24h: number
  queued: number
  last_forwarded_at: string | null
  latest_error: string | null
  health: FormHealth
}

export interface MonitoringOverview {
  forms: FormHealthCard[]
  totals: {
    success_24h: number
    failed_24h: number
    forms_failing: number
  }
}

export interface ListFormLeadsParams {
  status?: 'all' | 'success' | 'failed' | 'queued' | 'skipped' | 'unknown'
  start?: string
  end?: string
  limit?: number
  offset?: number
  q?: string
}

export interface BulkResyncResponse {
  queued: number
  skipped_already_synced: number
  missing: number
  task_ids: string[]
}

export interface LeadDetail {
  lead_id: number
  form_id: string | null
  form_name: string | null
  page_id: string | null
  name: string | null
  phone: string | null
  email: string | null
  state: string | null
  facility_name: string | null
  campaign_id: string | null
  campaign_name: string | null
  ad_id: string | null
  ad_name: string | null
  created_at: string | null
  form_responses: Record<string, unknown>
  ctm_forward_status: CtmForwardStatus
  ctm_forwarded_at: string | null
  ctm_last_attempt_at: string | null
  ctm_attempt_count: number
  ctm_last_error: string | null
  ctm_last_status_code: number | null
  ctm_receiver_url: string | null  // masked tail only
  forwarding_enabled: boolean
  payload_pairs: Array<[string, string]>
  payload_body: string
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

  // -------------------------------------------------------------------------
  // Monitoring + manual sync
  // -------------------------------------------------------------------------

  async listFormLeads(formId: string, params: ListFormLeadsParams = {}): Promise<FormLeadsPage> {
    const qs = new URLSearchParams()
    if (params.status) qs.set('status', params.status)
    if (params.start) qs.set('start', params.start)
    if (params.end) qs.set('end', params.end)
    if (params.limit !== undefined) qs.set('limit', String(params.limit))
    if (params.offset !== undefined) qs.set('offset', String(params.offset))
    if (params.q) qs.set('q', params.q)
    const query = qs.toString()
    return this.request<FormLeadsPage>(
      `/${encodeURIComponent(formId)}/leads${query ? `?${query}` : ''}`,
    )
  }

  async bulkResyncLeads(
    leadIds: number[],
    opts: { force?: boolean } = {},
  ): Promise<BulkResyncResponse> {
    return this.request<BulkResyncResponse>('/leads/bulk-resync', {
      method: 'POST',
      body: JSON.stringify({ lead_ids: leadIds, force: !!opts.force }),
    })
  }

  async getLeadDetail(leadId: number): Promise<LeadDetail> {
    return this.request<LeadDetail>(`/leads/${leadId}/detail`)
  }

  async getFormSyncStats(formId: string): Promise<FormSyncStats> {
    return this.request<FormSyncStats>(`/${encodeURIComponent(formId)}/sync-stats`)
  }

  async manualSyncForm(formId: string, body: ManualSyncBody): Promise<ManualSyncResponse> {
    return this.request<ManualSyncResponse>(
      `/${encodeURIComponent(formId)}/manual-sync`,
      { method: 'POST', body: JSON.stringify(body) },
    )
  }

  async getMonitoringOverview(): Promise<MonitoringOverview> {
    return this.request<MonitoringOverview>('/monitoring/overview')
  }

  async resyncSingleLead(
    leadId: number,
    body: { force?: boolean } = {},
  ): Promise<{ task_id: string | null; status: string }> {
    return this.request(`/leads/${leadId}/resync`, {
      method: 'POST',
      body: JSON.stringify({ force: !!body.force }),
    })
  }
}

export const metaFormsApi = new MetaFormsApiService()
