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

interface Options {
  account_id?: string
  days?: number
  limit?: number
}

const buildParams = (opts: Options): string => {
  const p = new URLSearchParams()
  if (opts.account_id) p.set('account_id', opts.account_id)
  if (opts.days) p.set('days', String(opts.days))
  if (opts.limit) p.set('limit', String(opts.limit))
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
}
