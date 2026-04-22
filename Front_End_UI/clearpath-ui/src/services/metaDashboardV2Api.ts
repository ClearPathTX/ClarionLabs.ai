/**
 * Client for /meta/dashboard/* endpoints introduced by the V2 redesign.
 *
 * Only covers widgets that have no equivalent in the legacy metaAdsApi.
 * Everything else reuses metaAdsApi (kpis, time-series, campaigns, etc.).
 */
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'

export interface HealthIssue {
  scope: string
  description: string
  weekly_impact_usd: number
  severity: 'critical' | 'warn'
}

export interface HealthResponse {
  score: number
  score_label: string
  critical_count: number
  warn_count: number
  total_weekly_cost_at_risk_usd: number
  top_issue: HealthIssue | null
  pacing_score: number
  cpl_score: number
  frequency_score: number
  roas_score: number
}

export type InsightKind = 'alert' | 'warn' | 'win' | 'info'

export interface InsightCard {
  kind: InsightKind
  icon: string
  title: string
  description: string
  tags: string[]
  cta_label: string
  cta_action: string | null
}

export interface AdSetSummary {
  total_ad_sets: number
  active_count: number
  learning_count: number
  limited_count: number
  paused_count: number
  avg_frequency: number
  total_reach: number
  freq_target: number
}

export type LearningLabel = 'done' | 'active' | 'limited' | 'paused'

export interface AdSetRow {
  adset_id: string
  adset_name: string
  campaign_id: string | null
  campaign_name: string | null
  learning_label: LearningLabel
  audience_size: number | null
  impressions: number
  reach: number
  frequency: number
  spend: number
  clicks: number
  ctr: number
  leads: number
  cpl: number
}

export type FatigueRisk = 'high' | 'med' | 'low'

export interface FatigueRow {
  adset_id: string
  adset_name: string
  campaign_name: string | null
  frequency: number
  ctr_delta_pct: number
  cpl: number
  days_running: number
  risk: FatigueRisk
  ctr_spark: number[]
}

export interface FrequencyHeatmap {
  audiences: string[]
  days: string[]
  matrix: number[][]
}

export interface FormatMixRow {
  format: string
  spend: number
  spend_pct: number
  ads: number
  cpl: number
  ctr: number
}

export type RotationBucketKey = 'fresh' | 'stable' | 'fatigued'

export interface RotationBucket {
  bucket: RotationBucketKey
  count: number
  threshold_days: string
}

export interface RotationHealth {
  total_ads: number
  fatigued_count: number
  buckets: RotationBucket[]
}

export interface LeadSummary {
  new_count: number
  qualified_count: number
  admitted_count: number
  disqualified_count: number
  total_count: number
}

export interface LeadSourceRow {
  source: string
  leads: number
  qualified: number
  admitted: number
  cpl: number
}

interface Options {
  account_id?: string
  days?: number
  limit?: number
  campaign_id?: string
  top_n?: number
}

const buildParams = (opts: Options): string => {
  const p = new URLSearchParams()
  if (opts.account_id) p.set('account_id', opts.account_id)
  if (opts.days) p.set('days', String(opts.days))
  if (opts.limit) p.set('limit', String(opts.limit))
  if (opts.campaign_id) p.set('campaign_id', opts.campaign_id)
  if (opts.top_n) p.set('top_n', String(opts.top_n))
  const s = p.toString()
  return s ? `?${s}` : ''
}

export const metaDashboardV2Api = {
  async getHealth(opts: Options = {}): Promise<HealthResponse> {
    const res = await apiFetch(`${API_URL}/meta/dashboard/health${buildParams(opts)}`)
    if (!res.ok) throw new Error(`Health request failed: ${res.status}`)
    return res.json()
  },

  async getInsights(opts: Options = {}): Promise<InsightCard[]> {
    const res = await apiFetch(`${API_URL}/meta/dashboard/insights${buildParams(opts)}`)
    if (!res.ok) throw new Error(`Insights request failed: ${res.status}`)
    return res.json()
  },

  async getAdSetSummary(opts: Options = {}): Promise<AdSetSummary> {
    const res = await apiFetch(`${API_URL}/meta/dashboard/ad-sets/summary${buildParams(opts)}`)
    if (!res.ok) throw new Error(`Ad-set summary request failed: ${res.status}`)
    return res.json()
  },

  async getAdSets(opts: Options = {}): Promise<AdSetRow[]> {
    const res = await apiFetch(`${API_URL}/meta/dashboard/ad-sets${buildParams(opts)}`)
    if (!res.ok) throw new Error(`Ad-sets request failed: ${res.status}`)
    return res.json()
  },

  async getAdSetFatigue(opts: Options = {}): Promise<FatigueRow[]> {
    const res = await apiFetch(`${API_URL}/meta/dashboard/ad-sets/fatigue${buildParams(opts)}`)
    if (!res.ok) throw new Error(`Ad-set fatigue request failed: ${res.status}`)
    return res.json()
  },

  async getFrequencyHeatmap(opts: Options = {}): Promise<FrequencyHeatmap> {
    const res = await apiFetch(`${API_URL}/meta/dashboard/ad-sets/frequency-heatmap${buildParams(opts)}`)
    if (!res.ok) throw new Error(`Heatmap request failed: ${res.status}`)
    return res.json()
  },

  async getFormatMix(opts: Options = {}): Promise<FormatMixRow[]> {
    const res = await apiFetch(`${API_URL}/meta/dashboard/ads/format-mix${buildParams(opts)}`)
    if (!res.ok) throw new Error(`Format-mix request failed: ${res.status}`)
    return res.json()
  },

  async getRotationHealth(opts: Options = {}): Promise<RotationHealth> {
    const res = await apiFetch(`${API_URL}/meta/dashboard/ads/rotation-health${buildParams(opts)}`)
    if (!res.ok) throw new Error(`Rotation-health request failed: ${res.status}`)
    return res.json()
  },

  async getLeadSummary(opts: Options = {}): Promise<LeadSummary> {
    const res = await apiFetch(`${API_URL}/meta/dashboard/leads/summary${buildParams(opts)}`)
    if (!res.ok) throw new Error(`Lead summary request failed: ${res.status}`)
    return res.json()
  },

  async getLeadSourceAttribution(opts: Options = {}): Promise<LeadSourceRow[]> {
    const res = await apiFetch(`${API_URL}/meta/dashboard/leads/source-attribution${buildParams(opts)}`)
    if (!res.ok) throw new Error(`Source-attribution request failed: ${res.status}`)
    return res.json()
  },
}
