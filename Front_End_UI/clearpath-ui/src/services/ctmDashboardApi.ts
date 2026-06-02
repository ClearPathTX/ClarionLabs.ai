import { authApi } from './authApi'
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'

// ============================================================================
// Types
// ============================================================================

export interface CTMKPIs {
  total_calls: number
  answered_calls: number
  missed_calls: number
  qualified_calls: number
  qualified_call_rate: number
  unique_callers: number
  answer_rate: number
  miss_rate: number
  avg_duration_seconds: number
  avg_ring_time_seconds: number
  avg_talk_time_seconds: number
  date_range: { start: string; end: string }
  // Epic 12 — benchmarks. Band per displayed metric key (only metrics with a
  // CTM baseline appear), for KPI card coloring.
  bands?: Record<string, string | null>
  // True when the scoped facility has CTM tracking numbers mapped. Lets the
  // empty state distinguish "no numbers mapped → map them" from "numbers
  // mapped but no calls in range → just empty". Absent/true in all-facilities.
  facility_has_ctm_numbers?: boolean
}

export interface VolumeTrendPoint {
  date: string
  total: number
  answered: number
  missed: number
  avg_duration: number
}

export interface CallStatusBreakdown {
  status: string
  count: number
  avg_duration: number
}

export interface CallOutcome {
  outcome: string
  count: number
  avg_duration: number
}

export interface TrackingSource {
  tracking_source: string
  total_calls: number
  avg_duration: number
  total_duration: number
  unique_callers: number
}

export interface TrackingNumber {
  tracking_number: string
  tracking_source: string | null
  total_calls: number
  avg_duration: number
  unique_callers: number
}

export interface TopKeyword {
  keyword: string
  call_count: number
  avg_duration: number
}

export interface AgentPerformance {
  agent_name: string
  total_calls: number
  avg_duration: number
  avg_talk_time: number
  avg_likelihood: number
  total_ring_time: number
  total_talk_time: number
  total_duration: number
  total_wait_time: number
  total_time: number
}

export interface GeoState {
  state: string
  call_count: number
  percentage: number
  avg_duration: number
}

export interface AttributionRow {
  source: string | null
  medium: string | null
  campaign: string | null
  call_count: number
  avg_duration: number
}

export interface Attribution {
  utm: AttributionRow[]
  ga: AttributionRow[]
}

export interface FirstCallAnalysis {
  first_call_count: number
  repeat_call_count: number
  total: number
  first_call_rate: number
  first_call_avg_duration: number
  repeat_call_avg_duration: number
  first_call_avg_likelihood: number
  repeat_call_avg_likelihood: number
}

export interface CallLogEntry {
  call_id: number
  call_datetime: string | null
  call_status: string | null
  call_duration_seconds: number | null
  talk_time: number | null
  ring_time: number | null
  call_outcome: string | null
  agent_name: string | null
  tracking_source: string | null
  tracking_number: string | null
  keyword: string | null
  state: string | null
  is_first_call: boolean | null
  likelihood: number | null
  utm_source: string | null
  utm_medium: string | null
  utm_campaign: string | null
  source: string | null
  recording_url: string | null
}

export interface CallLogResponse {
  total: number
  page: number
  page_size: number
  total_pages: number
  calls: CallLogEntry[]
}

export interface LikelihoodBucket {
  range: string
  count: number
}

export interface AgentProfileKPIs {
  total_calls: number
  answered_calls: number
  missed_calls: number
  qualified_calls: number
  unique_callers: number
  first_calls: number
  answer_rate: number
  miss_rate: number
  qualification_rate: number
  avg_duration_seconds: number
  avg_talk_time_seconds: number
  avg_ring_time_seconds: number
  avg_likelihood: number
  total_duration: number
  total_talk_time: number
  total_ring_time: number
  date_range: { start: string; end: string }
}

export interface AgentStatusBreakdown {
  status: string
  count: number
}

export interface AgentOutcome {
  outcome: string
  count: number
}

export interface AgentKeyword {
  keyword: string
  call_count: number
  avg_duration: number
}

export interface AgentSource {
  source: string
  call_count: number
  avg_duration: number
}

export interface AgentGeo {
  state: string
  call_count: number
  percentage: number
}

export interface HeatmapCell {
  dow: number
  hour: number
  count: number
}

export interface HourlyBucket {
  hour: number
  count: number
}

export interface AgentRecentCall {
  call_id: number
  call_datetime: string | null
  call_status: string | null
  call_duration_seconds: number | null
  talk_time: number | null
  ring_time: number | null
  call_outcome: string | null
  tracking_source: string | null
  keyword: string | null
  state: string | null
  is_first_call: boolean | null
  likelihood: number | null
  recording_url: string | null
}

export interface AgentProfile {
  agent_name: string
  kpis: AgentProfileKPIs
  daily_trend: VolumeTrendPoint[]
  status_breakdown: AgentStatusBreakdown[]
  outcomes: AgentOutcome[]
  top_keywords: AgentKeyword[]
  top_sources: AgentSource[]
  geo: AgentGeo[]
  hourly_heatmap: HeatmapCell[]
  hourly_distribution: HourlyBucket[]
  likelihood_distribution: LikelihoodBucket[]
  recent_calls: AgentRecentCall[]
}

export interface CTMAllResponse {
  kpis: CTMKPIs
  volume_trend: VolumeTrendPoint[]
  call_status: CallStatusBreakdown[]
  tracking_sources: TrackingSource[]
  tracking_numbers: TrackingNumber[]
  top_keywords: TopKeyword[]
  agents: AgentPerformance[]
  geo: GeoState[]
  attribution: Attribution
  first_call: FirstCallAnalysis
  likelihood: LikelihoodBucket[]
}

export interface CTMApiOptions {
  days?: number
  startDate?: string
  endDate?: string
  client?: string
  [key: string]: unknown
}

export interface CTMClient {
  client: string
  call_count: number
}

// ============================================================================
// API
// ============================================================================

function buildParams(options: CTMApiOptions): string {
  const p = new URLSearchParams()
  if (options.startDate && options.endDate) {
    p.set('start_date', options.startDate)
    p.set('end_date', options.endDate)
  } else if (options.days) {
    p.set('days', String(options.days))
  }
  if (options.client) {
    p.set('client', options.client)
  }
  for (const [k, v] of Object.entries(options)) {
    if (!['days', 'startDate', 'endDate', 'client'].includes(k) && v !== undefined && v !== null) {
      p.set(k, String(v))
    }
  }
  return p.toString() ? `?${p.toString()}` : ''
}

async function ctmFetch<T>(endpoint: string): Promise<T> {
  const token = authApi.getToken()
  const res = await apiFetch(`${API_URL}/ctm-dashboard/${endpoint}`, {
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
    },
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `CTM API error ${res.status}`)
  }
  return res.json()
}

export const ctmDashboardApi = {
  async getClients(options: CTMApiOptions = {}): Promise<CTMClient[]> {
    return ctmFetch(`clients${buildParams(options)}`)
  },

  async getKPIs(options: CTMApiOptions = {}): Promise<CTMKPIs> {
    return ctmFetch(`kpis${buildParams(options)}`)
  },

  async getVolumeTrend(options: CTMApiOptions = {}): Promise<VolumeTrendPoint[]> {
    return ctmFetch(`volume-trend${buildParams(options)}`)
  },

  async getCallStatus(options: CTMApiOptions = {}): Promise<CallStatusBreakdown[]> {
    return ctmFetch(`call-status${buildParams(options)}`)
  },

  async getOutcomes(options: CTMApiOptions = {}): Promise<CallOutcome[]> {
    return ctmFetch(`outcomes${buildParams(options)}`)
  },

  async getTrackingSources(options: CTMApiOptions & { limit?: number } = {}): Promise<TrackingSource[]> {
    return ctmFetch(`tracking-sources${buildParams(options)}`)
  },

  async getTrackingNumbers(options: CTMApiOptions & { limit?: number } = {}): Promise<TrackingNumber[]> {
    return ctmFetch(`tracking-numbers${buildParams(options)}`)
  },

  async getTopKeywords(options: CTMApiOptions & { limit?: number } = {}): Promise<TopKeyword[]> {
    return ctmFetch(`top-keywords${buildParams(options)}`)
  },

  async getAgents(options: CTMApiOptions = {}): Promise<AgentPerformance[]> {
    return ctmFetch(`agents${buildParams(options)}`)
  },

  async getGeo(options: CTMApiOptions & { limit?: number } = {}): Promise<GeoState[]> {
    return ctmFetch(`geo${buildParams(options)}`)
  },

  async getAttribution(options: CTMApiOptions = {}): Promise<Attribution> {
    return ctmFetch(`attribution${buildParams(options)}`)
  },

  async getFirstCallAnalysis(options: CTMApiOptions = {}): Promise<FirstCallAnalysis> {
    return ctmFetch(`first-call${buildParams(options)}`)
  },

  async getCalls(options: CTMApiOptions & {
    call_status?: string
    agent_name?: string
    page?: number
    page_size?: number
  } = {}): Promise<CallLogResponse> {
    return ctmFetch(`calls${buildParams(options)}`)
  },

  async getLikelihood(options: CTMApiOptions = {}): Promise<LikelihoodBucket[]> {
    return ctmFetch(`likelihood${buildParams(options)}`)
  },

  async getAll(options: CTMApiOptions = {}): Promise<CTMAllResponse> {
    return ctmFetch(`all${buildParams(options)}`)
  },

  async getAgentProfile(agentName: string, options: CTMApiOptions = {}): Promise<AgentProfile> {
    return ctmFetch(`agents/${encodeURIComponent(agentName)}${buildParams(options)}`)
  },
}
