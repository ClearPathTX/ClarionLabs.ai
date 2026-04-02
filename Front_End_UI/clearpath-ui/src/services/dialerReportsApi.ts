/**
 * Dialer Reports API Service
 * Admin-only reporting endpoints for dialer analytics
 */
import axios from 'axios'
import { API_URL } from '../config'

// =============================================================================
// Types
// =============================================================================

export interface ReportSummary {
  total_calls: number
  calls_answered: number
  calls_transferred: number
  calls_completed: number
  truly_connected_calls: number
  dead_air_calls: number
  no_answers: number
  busy_signals: number
  voicemails: number
  screening_detected: number
  failed_calls: number
  answer_rate: number
  true_connection_rate: number
  transfer_rate: number
  completion_rate: number
  avg_talk_time: number
  avg_ring_time: number
  avg_wait_time: number
  total_talk_time: number
  total_session_time: number
  total_available_time: number
  total_paused_time: number
  utilization_rate: number
  calls_per_rep_per_day: number
  unique_leads_called: number
  leads_claimed: number
  leads_claimed_rate: number
  active_reps: number
  total_logins: number
  days_in_range: number
  start_date: string
  end_date: string
}

export interface DailyTrendEntry {
  date: string
  total_calls: number
  connected: number
  dead_air: number
  no_answers: number
  voicemails: number
  screening: number
  busy: number
  transfers: number
  avg_talk_time: number
  active_reps: number
}

export interface RepLeaderboardEntry {
  rep_id: number
  rep_name: string
  total_calls: number
  connected_calls: number
  dead_air_calls: number
  transfers: number
  no_answers: number
  voicemails: number
  screening: number
  busy: number
  failed: number
  answer_rate: number
  true_connection_rate: number
  transfer_rate: number
  avg_talk_time: number
  avg_ring_time: number
  total_session_time: number
  utilization_rate: number
  unique_leads: number
  leads_claimed: number
  claim_rate: number
  calls_per_day: number
  days_active: number
}

export interface FacilityBreakdownEntry {
  facility_name: string
  total_calls: number
  transfers: number
  transfer_rate: number
  total_leads: number
  claimed_leads: number
  claim_rate: number
  new_leads: number
}

export interface HourlyHeatmapEntry {
  hour: number
  total_calls: number
  connected_calls: number
  dead_air_calls: number
  connection_rate: number
}

export interface LeadFunnel {
  total_leads: number
  contacted: number
  connected: number
  claimed: number
  claimed_in_range: number
  exhausted: number
  avg_attempts_to_claim: number
  status_breakdown: Record<string, number>
}

export interface OutcomeEntry {
  outcome: string
  count: number
  percentage: number
}

export interface OutcomeDistribution {
  total_calls: number
  truly_connected: number
  dead_air: number
  outcomes: OutcomeEntry[]
}

export interface StateBreakdownEntry {
  state: string
  total_calls: number
  connected: number
  dead_air: number
  connection_rate: number
}

// =============================================================================
// Auth Helper
// =============================================================================

const getAuthHeaders = () => {
  const token = localStorage.getItem('auth_token')
  return {
    headers: {
      Authorization: `Bearer ${token}`,
    },
  }
}

function qs(params: Record<string, string | undefined>): string {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== '') p.append(k, v)
  }
  const s = p.toString()
  return s ? `?${s}` : ''
}

const BASE = `${API_URL}/auto-dialer/admin/reports`

// =============================================================================
// API Functions
// =============================================================================

export const fetchReportSummary = async (startDate: string, endDate: string): Promise<ReportSummary> => {
  const url = `${BASE}/summary${qs({ start_date: startDate, end_date: endDate })}`
  const response = await axios.get<ReportSummary>(url, getAuthHeaders())
  return response.data
}

export const fetchDailyTrends = async (startDate: string, endDate: string): Promise<DailyTrendEntry[]> => {
  const url = `${BASE}/daily-trends${qs({ start_date: startDate, end_date: endDate })}`
  const response = await axios.get<DailyTrendEntry[]>(url, getAuthHeaders())
  return response.data
}

export const fetchRepLeaderboard = async (startDate: string, endDate: string): Promise<RepLeaderboardEntry[]> => {
  const url = `${BASE}/rep-leaderboard${qs({ start_date: startDate, end_date: endDate })}`
  const response = await axios.get<RepLeaderboardEntry[]>(url, getAuthHeaders())
  return response.data
}

export const fetchFacilityBreakdown = async (startDate: string, endDate: string): Promise<FacilityBreakdownEntry[]> => {
  const url = `${BASE}/facility-breakdown${qs({ start_date: startDate, end_date: endDate })}`
  const response = await axios.get<FacilityBreakdownEntry[]>(url, getAuthHeaders())
  return response.data
}

export const fetchHourlyHeatmap = async (startDate: string, endDate: string): Promise<HourlyHeatmapEntry[]> => {
  const url = `${BASE}/hourly-heatmap${qs({ start_date: startDate, end_date: endDate })}`
  const response = await axios.get<HourlyHeatmapEntry[]>(url, getAuthHeaders())
  return response.data
}

export const fetchLeadFunnel = async (startDate: string, endDate: string): Promise<LeadFunnel> => {
  const url = `${BASE}/lead-funnel${qs({ start_date: startDate, end_date: endDate })}`
  const response = await axios.get<LeadFunnel>(url, getAuthHeaders())
  return response.data
}

export const fetchOutcomeDistribution = async (startDate: string, endDate: string): Promise<OutcomeDistribution> => {
  const url = `${BASE}/outcome-distribution${qs({ start_date: startDate, end_date: endDate })}`
  const response = await axios.get<OutcomeDistribution>(url, getAuthHeaders())
  return response.data
}

export const fetchStateBreakdown = async (startDate: string, endDate: string): Promise<StateBreakdownEntry[]> => {
  const url = `${BASE}/state-breakdown${qs({ start_date: startDate, end_date: endDate })}`
  const response = await axios.get<StateBreakdownEntry[]>(url, getAuthHeaders())
  return response.data
}

export const dialerReportsQueryKeys = {
  summary: (s: string, e: string) => ['dialer', 'reports', 'summary', s, e] as const,
  trends: (s: string, e: string) => ['dialer', 'reports', 'trends', s, e] as const,
  leaderboard: (s: string, e: string) => ['dialer', 'reports', 'leaderboard', s, e] as const,
  facilities: (s: string, e: string) => ['dialer', 'reports', 'facilities', s, e] as const,
  hourly: (s: string, e: string) => ['dialer', 'reports', 'hourly', s, e] as const,
  funnel: (s: string, e: string) => ['dialer', 'reports', 'funnel', s, e] as const,
  outcomes: (s: string, e: string) => ['dialer', 'reports', 'outcomes', s, e] as const,
  states: (s: string, e: string) => ['dialer', 'reports', 'states', s, e] as const,
}
