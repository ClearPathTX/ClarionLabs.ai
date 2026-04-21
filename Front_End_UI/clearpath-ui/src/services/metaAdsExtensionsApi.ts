/**
 * Meta Ads Extensions API client.
 * Calls the /meta/* extension endpoints added in
 * app/routes/meta_dashboard_extensions_api.py.
 */
import { authApi } from './authApi'
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'

const API_KEY = import.meta.env.VITE_API_KEY

function authHeader(): string {
  const token = authApi.getToken()
  if (token && !token.startsWith('mock-')) return `Bearer ${token}`
  if (!API_KEY) throw new Error('API key not configured')
  return `Bearer ${API_KEY}`
}

export interface VideoRetentionPoint {
  stage: string
  count: number
  retention_pct: number
}

export interface VideoRetentionResponse {
  ad_id: string | null
  impressions: number
  three_second_views: number
  hook_rate: number
  hold_rate: number
  thruplay_rate: number
  curve: VideoRetentionPoint[]
}

export interface CopyPerformanceRow {
  headline: string | null
  body: string | null
  ad_count: number
  impressions: number
  clicks: number
  spend: number
  leads: number
  ctr: number
  cpl: number
}

export interface ObjectStoryRow {
  cta_type: string | null
  link_domain: string | null
  ad_count: number
  impressions: number
  leads: number
  cpl: number
}

export interface DemoTimeSeriesPoint {
  date: string
  age: string
  gender: string
  spend: number
  impressions: number
  leads: number
}

export interface LeadFormSummary {
  form_id: string
  form_name: string | null
  ad_id: string | null
  page_id: string | null
  lead_count: number
  last_lead_at: string | null
  status_counts: Record<string, number>
}

export interface FormResponseAnalysis {
  question: string
  answer_distribution: Record<string, number>
  total_responses: number
}

export interface PageSummary {
  page_id: string
  page_name: string | null
  is_active: boolean
  is_subscribed: boolean
  subscription_error: string | null
  leads_count: number
  last_lead_received_at: string | null
}

export interface ExtendedKPIs {
  hook_rate: number
  hold_rate: number
  thruplay_rate: number
  cost_per_lpv: number
  landing_page_views: number
  quality_ranking_distribution: Record<string, number>
}

export interface MetaExtOptions {
  days?: number
  start_date?: string
  end_date?: string
  account_id?: string
  campaign_id?: string
  ad_id?: string
  group_by?: 'headline' | 'body' | 'combined'
  page_id?: string
  form_id?: string
}

function buildParams(opts: MetaExtOptions = {}): URLSearchParams {
  const p = new URLSearchParams()
  if (opts.days !== undefined) p.append('days', String(opts.days))
  if (opts.start_date) p.append('start_date', opts.start_date)
  if (opts.end_date) p.append('end_date', opts.end_date)
  if (opts.account_id) p.append('account_id', opts.account_id)
  if (opts.campaign_id) p.append('campaign_id', opts.campaign_id)
  if (opts.ad_id) p.append('ad_id', opts.ad_id)
  if (opts.group_by) p.append('group_by', opts.group_by)
  if (opts.page_id) p.append('page_id', opts.page_id)
  return p
}

async function get<T>(endpoint: string, opts: MetaExtOptions = {}): Promise<T> {
  const params = buildParams(opts)
  const url = `${API_URL}/meta${endpoint}${params.toString() ? '?' + params.toString() : ''}`
  const res = await apiFetch(url, {
    method: 'GET',
    headers: { Authorization: authHeader(), 'Content-Type': 'application/json' },
  })
  if (!res.ok) throw new Error(`Failed to fetch ${endpoint}: ${res.statusText}`)
  return res.json()
}

export const metaAdsExtensionsApi = {
  getVideoRetention: (opts: MetaExtOptions = {}) => get<VideoRetentionResponse>('/creative/video-retention', opts),
  getCopyPerformance: (opts: MetaExtOptions = {}) => get<CopyPerformanceRow[]>('/creative/copy-performance', opts),
  getObjectStory: (opts: MetaExtOptions = {}) => get<ObjectStoryRow[]>('/creative/object-story', opts),
  getDemoTimeSeries: (opts: MetaExtOptions = {}) => get<DemoTimeSeriesPoint[]>('/demographics/time-series', opts),
  getLeadForms: (opts: MetaExtOptions = {}) => get<LeadFormSummary[]>('/lead-forms', opts),
  getFormResponses: (formId: string, opts: MetaExtOptions = {}) =>
    get<FormResponseAnalysis[]>(`/lead-forms/${encodeURIComponent(formId)}/responses`, opts),
  getPages: () => get<PageSummary[]>('/lead-forms/pages'),
  getLeadVolumeTrend: (opts: MetaExtOptions = {}) =>
    get<{ date: string; count: number }[]>('/lead-forms/volume-trend', opts),
  getExtendedKPIs: (opts: MetaExtOptions = {}) => get<ExtendedKPIs>('/kpis/extended', opts),
}
