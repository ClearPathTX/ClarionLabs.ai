import { authApi } from './authApi'
import { apiFetch } from './apiFetch'
import { API_URL } from '../config'

export interface ChannelKPIs {
  spend: number
  impressions: number
  clicks: number
  leads: number
  vobs: number
  viable_vobs: number
  pitched: number
  admissions: number
  cpc: number
  cpl: number
  cpvob: number
  cost_per_viable: number
  cpa: number
  click_to_lead: number
  vob_rate: number
  vob_to_viable_rate: number
  viable_to_pitched_rate: number
  pitched_to_admit_rate: number
  admit_rate: number
}

export interface SummaryKPIs {
  spend: number
  impressions: number
  clicks: number
  leads: number
  vobs: number
  viable_vobs: number
  pitched: number
  admissions: number
  cpc: number
  cpl: number
  cpvob: number
  cost_per_viable: number
  cpa: number
  click_to_lead: number
  vob_rate: number
  vob_to_viable_rate: number
  viable_to_pitched_rate: number
  pitched_to_admit_rate: number
  admit_rate: number
}

export interface FunnelStage {
  stage: string
  count: number
  conversion_rate: number | null
}

export interface DailyPoint {
  date: string
  spend: number
  leads: number
  vobs: number
  admissions: number
}

export interface KPIResponse {
  period: { start: string; end: string }
  summary: SummaryKPIs
  channels: { google: ChannelKPIs; meta: ChannelKPIs }
  funnel: FunnelStage[]
  daily_trend: DailyPoint[]
}

export interface CampaignRow {
  campaign_id: string
  campaign_name: string
  channel: 'google' | 'meta'
  status: string
  spend: number
  impressions: number
  clicks: number
  leads: number
  vobs: number
  viable_vobs: number
  pitched: number
  admissions: number
  cpc: number
  cpl: number
  cpvob: number
  cost_per_viable: number
  cpa: number
  click_to_lead: number
  vob_rate: number
  vob_to_viable_rate: number
  viable_to_pitched_rate: number
  pitched_to_admit_rate: number
  admit_rate: number
}

export interface LeadRow {
  id: number
  channel: string
  contact_name: string | null
  phone: string | null
  campaign_name: string | null
  created_at: string | null
  vob_verified: boolean
  admitted: boolean
  status: string | null
  crm_url: string | null
}

export interface LeadsResponse {
  total: number
  page: number
  page_size: number
  leads: LeadRow[]
}

export interface WeeklyRow {
  week_label: string
  week_start: string
  spend: number
  clicks: number
  leads: number
  vobs: number
  viable_vobs: number
  pitched: number
  admissions: number
  cpc: number
  cpl: number
  cpvob: number
  cost_per_viable: number
  cpa: number
  click_to_lead: number
  vob_rate: number
  vob_to_viable_rate: number
  viable_to_pitched_rate: number
  pitched_to_admit_rate: number
}

function authHeader(): Record<string, string> {
  const token = authApi.getToken()
  return token ? { Authorization: `Bearer ${token}` } : {}
}

export const synthReportApi = {
  async getKPIs(startDate?: string, endDate?: string): Promise<KPIResponse> {
    const params = new URLSearchParams()
    if (startDate) params.append('start_date', startDate)
    if (endDate) params.append('end_date', endDate)
    const res = await apiFetch(`${API_URL}/synth-report/kpis?${params}`, {
      headers: authHeader(),
    })
    if (!res.ok) throw new Error(`SynthReport KPIs failed: ${res.status}`)
    return res.json()
  },

  async getCampaigns(
    startDate?: string,
    endDate?: string,
    channel?: string,
  ): Promise<CampaignRow[]> {
    const params = new URLSearchParams()
    if (startDate) params.append('start_date', startDate)
    if (endDate) params.append('end_date', endDate)
    if (channel && channel !== 'all') params.append('channel', channel)
    const res = await apiFetch(`${API_URL}/synth-report/campaigns?${params}`, {
      headers: authHeader(),
    })
    if (!res.ok) throw new Error(`SynthReport campaigns failed: ${res.status}`)
    return res.json()
  },

  async getLeads(opts: {
    startDate?: string
    endDate?: string
    channel?: string
    campaignId?: string
    stage?: string
    page?: number
    pageSize?: number
  }): Promise<LeadsResponse> {
    const params = new URLSearchParams()
    if (opts.startDate) params.append('start_date', opts.startDate)
    if (opts.endDate) params.append('end_date', opts.endDate)
    if (opts.channel && opts.channel !== 'all') params.append('channel', opts.channel)
    if (opts.campaignId) params.append('campaign_id', opts.campaignId)
    if (opts.stage && opts.stage !== 'all') params.append('stage', opts.stage)
    if (opts.page) params.append('page', String(opts.page))
    if (opts.pageSize) params.append('page_size', String(opts.pageSize))
    const res = await apiFetch(`${API_URL}/synth-report/leads?${params}`, {
      headers: authHeader(),
    })
    if (!res.ok) throw new Error(`SynthReport leads failed: ${res.status}`)
    return res.json()
  },

  async getWeekly(startDate?: string, endDate?: string, channel?: string): Promise<WeeklyRow[]> {
    const params = new URLSearchParams()
    if (startDate) params.append('start_date', startDate)
    if (endDate) params.append('end_date', endDate)
    if (channel && channel !== 'all') params.append('channel', channel)
    const res = await apiFetch(`${API_URL}/synth-report/weekly?${params}`, {
      headers: authHeader(),
    })
    if (!res.ok) throw new Error(`SynthReport weekly failed: ${res.status}`)
    return res.json()
  },
}
