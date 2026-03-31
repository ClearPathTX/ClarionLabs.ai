import { authApi } from './authApi'
import { apiFetch } from './apiFetch'
import { API_URL } from '../config'

// ===========================================================================
// Legacy interfaces (kept for backward compat until old endpoints removed)
// ===========================================================================

export interface ChannelKPIs {
  spend: number; impressions: number; clicks: number; leads: number
  vobs: number; viable_vobs: number; pitched: number; admissions: number
  cpc: number; cpl: number; cpvob: number; cost_per_viable: number; cpa: number
  click_to_lead: number; vob_rate: number; vob_to_viable_rate: number
  viable_to_pitched_rate: number; pitched_to_admit_rate: number; admit_rate: number
  conversions?: number | null; conversion_value?: number | null
}

export interface SummaryKPIs extends ChannelKPIs {}

export interface FunnelStage { stage: string; count: number; conversion_rate: number | null }

export interface DailyPoint { date: string; spend: number; leads: number; vobs: number; admissions: number }

export interface KPIResponse {
  period: { start: string; end: string }
  summary: SummaryKPIs
  channels: { google: ChannelKPIs; meta: ChannelKPIs }
  funnel: FunnelStage[]
  daily_trend: DailyPoint[]
  available_data: { google_ads: boolean; meta_ads: boolean; salesforce: boolean; meta_leads: boolean; google_conversions: boolean }
}

export interface CampaignRow {
  campaign_id: string; campaign_name: string; channel: 'google' | 'meta'; status: string
  spend: number; impressions: number; clicks: number; leads: number
  vobs: number; viable_vobs: number; pitched: number; admissions: number
  cpc: number; cpl: number; cpvob: number; cost_per_viable: number; cpa: number
  click_to_lead: number; vob_rate: number; vob_to_viable_rate: number
  viable_to_pitched_rate: number; pitched_to_admit_rate: number; admit_rate: number
  conversions?: number | null; conversion_value?: number | null
}

export interface LeadRow {
  id: number; channel: string; contact_name: string | null; phone: string | null
  campaign_name: string | null; created_at: string | null
  vob_verified: boolean; admitted: boolean; status: string | null; crm_url: string | null
}

export interface LeadsResponse { total: number; page: number; page_size: number; leads: LeadRow[] }

export interface WeeklyRow {
  week_label: string; week_start: string; spend: number; clicks: number; leads: number
  vobs: number; viable_vobs: number; pitched: number; admissions: number
  cpc: number; cpl: number; cpvob: number; cost_per_viable: number; cpa: number
  click_to_lead: number; vob_rate: number; vob_to_viable_rate: number
  viable_to_pitched_rate: number; pitched_to_admit_rate: number
  conversions?: number | null; conversion_value?: number | null
}

// ===========================================================================
// NEW Tab-based interfaces
// ===========================================================================

export interface AvailableTabs {
  google_ads: boolean
  meta_ads: boolean
  sf_leads: boolean
  sf_opportunities: boolean
  available_data: {
    google_ads: boolean; meta_ads: boolean; salesforce: boolean
    meta_leads: boolean; google_conversions: boolean; sf_opportunities: boolean
  }
}

// --- Google Ads ---
export interface GoogleSummary {
  period: { start: string; end: string }
  summary: {
    spend: number; impressions: number; clicks: number
    cpc: number; ctr: number; roas: number
    conversions: number; conversion_value: number
  }
  conversion_goals: ConversionGoal[]
  campaigns: GoogleCampaignRow[]
  daily_trend: DailyTrendPoint[]
}

export interface ConversionGoal {
  name: string; category: string; primary_for_goal: boolean
  conversions: number; value: number
}

export interface GoogleCampaignRow {
  campaign_id: string; campaign_name: string; status: string
  spend: number; impressions: number; clicks: number
  cpc: number; ctr: number; conversions: number; conversion_value: number
}

export interface DailyTrendPoint {
  date: string; spend: number; clicks: number; impressions: number
}

export interface GoogleKeywordRow {
  keyword: string; match_type: string; quality_score: number | null
  clicks: number; impressions: number; ctr: number
  cost: number; conversions: number; cpa: number
}

export interface GoogleSearchTermRow {
  search_term: string; clicks: number; impressions: number
  ctr: number; cost: number; conversions: number; cpa: number
}

// --- Meta Ads ---
export interface MetaDemographicRow {
  age?: string; gender?: string
  spend: number; clicks: number; impressions: number
}

export interface MetaDemographicsResponse {
  period: { start: string; end: string }
  age_breakdown: MetaDemographicRow[]
  gender_breakdown: MetaDemographicRow[]
}

export interface MetaCreativeRow {
  ad_id: string; ad_name: string
  headline: string | null; body: string | null
  thumbnail_url: string | null; media_type: string | null
  spend: number; clicks: number; impressions: number
  ctr: number; leads: number; cpl: number
}

export interface MetaQualityRankings {
  period: { start: string; end: string }
  quality: Record<string, number>
  engagement: Record<string, number>
  conversion: Record<string, number>
}

export interface MetaSummary {
  period: { start: string; end: string }
  summary: {
    spend: number; impressions: number; clicks: number; reach: number; leads: number
    cpc: number; ctr: number; cpm: number; cpl: number
  }
  campaigns: MetaCampaignRow[]
  daily_trend: DailyTrendPoint[]
}

export interface MetaCampaignRow {
  campaign_id: string; campaign_name: string; status: string; objective: string | null
  spend: number; impressions: number; clicks: number; leads: number
  cpc: number; ctr: number; cpl: number
}

// --- SF Leads ---
export interface SFFunnelStage {
  stage: string; label: string; color: string; count: number; rate: number
  amount?: number
}

export interface SFConversionMetrics {
  vob_rate: number; viable_rate: number; admit_rate: number
}

export interface SFLeadsSummary {
  period: { start: string; end: string }
  total_leads: number; unmapped_count: number; funnel: SFFunnelStage[]
  conversion_metrics: SFConversionMetrics
}

export interface SFLeadRow {
  id: number; salesforce_id: string; name: string | null
  stage_status: string; funnel_stage: string | null; lead_source: string | null
  owner_name: string | null; company: string | null
  created_date: string | null; days_since_created: number | null
  gclid: string | null; fbclid: string | null
}

export interface SFLeadsListResponse {
  total: number; page: number; page_size: number; leads: SFLeadRow[]
}

export interface SourceBreakdownRow {
  group_name: string; group_label: string; total: number
  new: number; pending_vob: number; viable_vob: number; pitched: number; admitted: number
}

export interface SourceBreakdownResponse {
  period: { start: string; end: string }; breakdown: SourceBreakdownRow[]
}

export interface FilterOption { value: string; label: string }

export interface SFFilterOptions {
  source_groups: FilterOption[]
  funnel_stages: FilterOption[]
  owners: string[]
}

export interface SFTrendPoint { date: string; count: number; amount?: number }

export interface SFTrendResponse {
  period: { start: string; end: string }; daily: SFTrendPoint[]
}

export interface SFOwnerBreakdownRow {
  owner_name: string; total: number
  new: number; pending_vob: number; referred_out: number
  viable_vob: number; pitched: number; admitted: number
}

export interface SFOwnerBreakdownResponse {
  period: { start: string; end: string }; breakdown: SFOwnerBreakdownRow[]
}

export interface SFOppOwnerBreakdownRow {
  owner_name: string; total_count: number; total_amount: number
  stages: Record<string, { count: number; amount: number }>
}

export interface SFOppOwnerBreakdownResponse {
  period: { start: string; end: string }; breakdown: SFOppOwnerBreakdownRow[]
}

// --- SF Opportunities ---
export interface SFOppConversionMetrics {
  win_rate: number; avg_deal_size: number; pipeline_value: number
}

export interface SFOppsSummary {
  period: { start: string; end: string }
  total_opportunities: number; total_amount: number; unmapped_count: number
  funnel: SFFunnelStage[]
  conversion_metrics: SFOppConversionMetrics
}

export interface SFOppRow {
  id: number; salesforce_id: string; name: string
  stage_name: string; funnel_stage: string | null; lead_source: string | null
  owner_name: string | null
  amount: number | null; probability: number | null
  close_date: string | null; days_to_close: number | null
  is_won: boolean; is_closed: boolean
  created_date: string | null
}

export interface SFOppsListResponse {
  total: number; page: number; page_size: number; opportunities: SFOppRow[]
}

export interface OppSourceBreakdownRow {
  group_name: string; group_label: string
  total_count: number; total_amount: number
  stages: Record<string, { count: number; amount: number }>
}

export interface OppSourceBreakdownResponse {
  period: { start: string; end: string }; breakdown: OppSourceBreakdownRow[]
}

// --- Saved Views ---
export interface SavedView {
  id: number; report_type: string; name: string
  filters: Record<string, unknown>; is_default: boolean
  created_at: string | null; updated_at: string | null
}

// ===========================================================================
// API helpers
// ===========================================================================

function authHeader(): Record<string, string> {
  const token = authApi.getToken()
  return token ? { Authorization: `Bearer ${token}` } : {}
}

function qs(params: Record<string, string | undefined>): string {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== '') p.append(k, v)
  }
  return p.toString()
}

async function get<T>(path: string, params: Record<string, string | undefined> = {}): Promise<T> {
  const q = qs(params)
  const url = `${API_URL}/synth-report/${path}${q ? `?${q}` : ''}`
  const res = await apiFetch(url, { headers: authHeader() })
  if (!res.ok) throw new Error(`SynthReport ${path} failed: ${res.status}`)
  return res.json()
}

// ===========================================================================
// Exported API
// ===========================================================================

export const synthReportApi = {
  // --- Legacy endpoints (still used until old UI is fully removed) ---
  async getKPIs(startDate?: string, endDate?: string): Promise<KPIResponse> {
    return get<KPIResponse>('kpis', { start_date: startDate, end_date: endDate })
  },
  async getCampaigns(startDate?: string, endDate?: string, channel?: string): Promise<CampaignRow[]> {
    return get<CampaignRow[]>('campaigns', { start_date: startDate, end_date: endDate, channel: channel !== 'all' ? channel : undefined })
  },
  async getLeads(opts: { startDate?: string; endDate?: string; channel?: string; campaignId?: string; stage?: string; page?: number; pageSize?: number }): Promise<LeadsResponse> {
    return get<LeadsResponse>('leads', {
      start_date: opts.startDate, end_date: opts.endDate,
      channel: opts.channel !== 'all' ? opts.channel : undefined,
      campaign_id: opts.campaignId, stage: opts.stage !== 'all' ? opts.stage : undefined,
      page: opts.page ? String(opts.page) : undefined, page_size: opts.pageSize ? String(opts.pageSize) : undefined,
    })
  },
  async getWeekly(startDate?: string, endDate?: string, channel?: string): Promise<WeeklyRow[]> {
    return get<WeeklyRow[]>('weekly', { start_date: startDate, end_date: endDate, channel: channel !== 'all' ? channel : undefined })
  },

  // --- NEW Tab endpoints ---
  async getAvailableTabs(): Promise<AvailableTabs> {
    return get<AvailableTabs>('available-tabs')
  },

  // Google
  async getGoogleSummary(startDate?: string, endDate?: string): Promise<GoogleSummary> {
    return get<GoogleSummary>('google/summary', { start_date: startDate, end_date: endDate })
  },
  async getGoogleKeywords(opts: { startDate?: string; endDate?: string; campaignId?: string; limit?: number }): Promise<{ period: { start: string; end: string }; keywords: GoogleKeywordRow[] }> {
    return get('google/keywords', { start_date: opts.startDate, end_date: opts.endDate, campaign_id: opts.campaignId, limit: opts.limit ? String(opts.limit) : undefined })
  },
  async getGoogleSearchTerms(opts: { startDate?: string; endDate?: string; campaignId?: string; limit?: number }): Promise<{ period: { start: string; end: string }; search_terms: GoogleSearchTermRow[] }> {
    return get('google/search-terms', { start_date: opts.startDate, end_date: opts.endDate, campaign_id: opts.campaignId, limit: opts.limit ? String(opts.limit) : undefined })
  },

  // Meta
  async getMetaSummary(startDate?: string, endDate?: string): Promise<MetaSummary> {
    return get<MetaSummary>('meta/summary', { start_date: startDate, end_date: endDate })
  },
  async getMetaDemographics(opts: { startDate?: string; endDate?: string; campaignId?: string }): Promise<MetaDemographicsResponse> {
    return get<MetaDemographicsResponse>('meta/demographics', { start_date: opts.startDate, end_date: opts.endDate, campaign_id: opts.campaignId })
  },
  async getMetaCreatives(opts: { startDate?: string; endDate?: string; limit?: number }): Promise<{ period: { start: string; end: string }; creatives: MetaCreativeRow[] }> {
    return get('meta/creatives', { start_date: opts.startDate, end_date: opts.endDate, limit: opts.limit ? String(opts.limit) : undefined })
  },
  async getMetaQualityRankings(startDate?: string, endDate?: string): Promise<MetaQualityRankings> {
    return get<MetaQualityRankings>('meta/quality-rankings', { start_date: startDate, end_date: endDate })
  },

  // SF Leads
  async getSFLeadsSummary(startDate?: string, endDate?: string): Promise<SFLeadsSummary> {
    return get<SFLeadsSummary>('sf-leads/summary', { start_date: startDate, end_date: endDate })
  },
  async getSFLeadsList(opts: { startDate?: string; endDate?: string; sourceGroup?: string; stage?: string; owner?: string; sortBy?: string; sortDir?: string; page?: number; pageSize?: number }): Promise<SFLeadsListResponse> {
    return get<SFLeadsListResponse>('sf-leads/leads', {
      start_date: opts.startDate, end_date: opts.endDate,
      source_group: opts.sourceGroup, stage: opts.stage,
      owner: opts.owner, sort_by: opts.sortBy, sort_dir: opts.sortDir,
      page: opts.page ? String(opts.page) : undefined, page_size: opts.pageSize ? String(opts.pageSize) : undefined,
    })
  },
  async getSFLeadsSourceBreakdown(startDate?: string, endDate?: string): Promise<SourceBreakdownResponse> {
    return get<SourceBreakdownResponse>('sf-leads/source-breakdown', { start_date: startDate, end_date: endDate })
  },
  async getSFLeadsFilterOptions(startDate?: string, endDate?: string): Promise<SFFilterOptions> {
    return get<SFFilterOptions>('sf-leads/filter-options', { start_date: startDate, end_date: endDate })
  },
  async getSFLeadsTrend(opts: { startDate?: string; endDate?: string; sourceGroup?: string; stage?: string; owner?: string }): Promise<SFTrendResponse> {
    return get<SFTrendResponse>('sf-leads/trend', {
      start_date: opts.startDate, end_date: opts.endDate,
      source_group: opts.sourceGroup, stage: opts.stage, owner: opts.owner,
    })
  },
  async getSFLeadsOwnerBreakdown(opts: { startDate?: string; endDate?: string; sourceGroup?: string; stage?: string }): Promise<SFOwnerBreakdownResponse> {
    return get<SFOwnerBreakdownResponse>('sf-leads/owner-breakdown', {
      start_date: opts.startDate, end_date: opts.endDate,
      source_group: opts.sourceGroup, stage: opts.stage,
    })
  },

  // SF Opportunities
  async getSFOppsSummary(startDate?: string, endDate?: string): Promise<SFOppsSummary> {
    return get<SFOppsSummary>('sf-opps/summary', { start_date: startDate, end_date: endDate })
  },
  async getSFOppsList(opts: { startDate?: string; endDate?: string; sourceGroup?: string; stage?: string; owner?: string; sortBy?: string; sortDir?: string; page?: number; pageSize?: number }): Promise<SFOppsListResponse> {
    return get<SFOppsListResponse>('sf-opps/opportunities', {
      start_date: opts.startDate, end_date: opts.endDate,
      source_group: opts.sourceGroup, stage: opts.stage,
      owner: opts.owner, sort_by: opts.sortBy, sort_dir: opts.sortDir,
      page: opts.page ? String(opts.page) : undefined, page_size: opts.pageSize ? String(opts.pageSize) : undefined,
    })
  },
  async getSFOppsSourceBreakdown(startDate?: string, endDate?: string): Promise<OppSourceBreakdownResponse> {
    return get<OppSourceBreakdownResponse>('sf-opps/source-breakdown', { start_date: startDate, end_date: endDate })
  },
  async getSFOppsFilterOptions(startDate?: string, endDate?: string): Promise<SFFilterOptions> {
    return get<SFFilterOptions>('sf-opps/filter-options', { start_date: startDate, end_date: endDate })
  },
  async getSFOppsTrend(opts: { startDate?: string; endDate?: string; sourceGroup?: string; stage?: string; owner?: string }): Promise<SFTrendResponse> {
    return get<SFTrendResponse>('sf-opps/trend', {
      start_date: opts.startDate, end_date: opts.endDate,
      source_group: opts.sourceGroup, stage: opts.stage, owner: opts.owner,
    })
  },
  async getSFOppsOwnerBreakdown(opts: { startDate?: string; endDate?: string; sourceGroup?: string; stage?: string }): Promise<SFOppOwnerBreakdownResponse> {
    return get<SFOppOwnerBreakdownResponse>('sf-opps/owner-breakdown', {
      start_date: opts.startDate, end_date: opts.endDate,
      source_group: opts.sourceGroup, stage: opts.stage,
    })
  },

  // Saved Views
  async getSavedViews(reportType?: string): Promise<SavedView[]> {
    return get<SavedView[]>('views', { report_type: reportType })
  },
  async createSavedView(data: { report_type: string; name: string; filters: Record<string, unknown>; is_default?: boolean }): Promise<SavedView> {
    const res = await apiFetch(`${API_URL}/synth-report/views`, {
      method: 'POST', headers: { ...authHeader(), 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    })
    if (!res.ok) throw new Error(`Create view failed: ${res.status}`)
    return res.json()
  },
  async deleteSavedView(id: number): Promise<void> {
    const res = await apiFetch(`${API_URL}/synth-report/views/${id}`, {
      method: 'DELETE', headers: authHeader(),
    })
    if (!res.ok) throw new Error(`Delete view failed: ${res.status}`)
  },
}
