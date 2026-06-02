/**
 * Client for /meta/dashboard/* endpoints introduced by the V2 redesign.
 *
 * Only covers widgets that have no equivalent in the legacy metaAdsApi.
 * Everything else reuses metaAdsApi (kpis, time-series, campaigns, etc.).
 */
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'
import { authApi } from './authApi'
import { stripActPrefix } from './metaAdsApi'
import { getEffectiveFacilityScope } from './currentFacility'

const API_KEY = import.meta.env.VITE_API_KEY

/** Bearer token for backend auth — uses the user JWT when signed in,
 *  otherwise falls back to the static API key. Without this header every
 *  /meta/dashboard/* call would 401 (the route uses get_tenant_context,
 *  which requires a valid Bearer token). */
function getAuthHeader(): string {
  const token = authApi.getToken()
  if (token && !token.startsWith('mock-')) {
    return `Bearer ${token}`
  }
  if (!API_KEY) {
    throw new Error('API key not configured. Set VITE_API_KEY.')
  }
  return `Bearer ${API_KEY}`
}

// Cache + in-flight dedup for /meta/dashboard/* responses. Three panels
// asking for the same widget at once share one network call; subsequent
// calls within 2 minutes hit the in-memory cache.
interface V2CacheEntry { data: unknown; timestamp: number }
const V2_CACHE_TTL = 2 * 60 * 1000
const v2Cache = new Map<string, V2CacheEntry>()
const v2Inflight = new Map<string, Promise<unknown>>()

/** Drop the v2 cache + in-flight map. Called by the dashboard's Refresh
 *  button so the next request wave bypasses cached data. */
export function clearMetaDashboardV2Cache(): void {
  v2Cache.clear()
  v2Inflight.clear()
}

function v2GetFromCache<T>(key: string): T | null {
  const e = v2Cache.get(key)
  if (e && Date.now() - e.timestamp < V2_CACHE_TTL) return e.data as T
  if (e) v2Cache.delete(key)
  return null
}

function v2PruneCache() {
  if (v2Cache.size > 100) {
    const now = Date.now()
    for (const [k, e] of v2Cache.entries()) {
      if (now - e.timestamp > V2_CACHE_TTL) v2Cache.delete(k)
    }
  }
}

async function fetchJson<T>(path: string, label: string): Promise<T> {
  // Fold the effective facility scope into the cache key. The facility rides
  // the X-Facility-Id header (set by apiFetch), not the path — so without this
  // a cached response leaks across a facility switch and the panel only updates
  // on a full reload (which clears this in-memory cache). Same fix as
  // metaAdsApi/googleAdsDashboardApi (Epic 12 cache-leak).
  const cacheKey = `${getEffectiveFacilityScope()}:${path}`
  const cached = v2GetFromCache<T>(cacheKey)
  if (cached) return cached
  const pending = v2Inflight.get(cacheKey)
  if (pending) return pending as Promise<T>

  const promise = (async () => {
    const res = await apiFetch(`${API_URL}${path}`, {
      headers: { Authorization: getAuthHeader() },
    })
    if (!res.ok) throw new Error(`${label} request failed: ${res.status}`)
    const data = (await res.json()) as T
    v2Cache.set(cacheKey, { data, timestamp: Date.now() })
    v2PruneCache()
    return data
  })()
  v2Inflight.set(cacheKey, promise)
  promise.finally(() => {
    if (v2Inflight.get(cacheKey) === promise) v2Inflight.delete(cacheKey)
  })
  return promise
}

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
  cta_label: string | null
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
  // ABO budget aggregates (86e17zmb2). Null when no ABO ad sets exist.
  total_daily_budget_cents?: number | null
  abo_adset_count?: number
  is_cbo_only?: boolean
}

export type LearningLabel = 'done' | 'active' | 'limited' | 'paused'

export type BudgetLevel = 'adset' | 'campaign' | 'none'
export type AdSetPacingStatus = 'ok' | 'warn' | 'crit' | 'na'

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
  // ABO budget fields (86e17zmb2). Optional so CBO ad sets serialize cleanly.
  daily_budget?: number | null     // cents
  lifetime_budget?: number | null  // cents
  budget_level?: BudgetLevel
  pacing_pct?: number | null       // actual / expected × 100
  pacing_status?: AdSetPacingStatus
  lifetime_runway_days?: number | null
}

export type BudgetPacingRisk = 'critical' | 'warning' | 'info' | 'ok'

export interface BudgetPacingRow {
  adset_id: string
  adset_name: string
  campaign_id: string | null
  campaign_name: string | null
  daily_budget: number | null     // cents
  lifetime_budget: number | null  // cents
  budget_type: 'daily' | 'lifetime'
  spend_window: number
  avg_daily_spend: number
  pacing_pct: number | null
  lifetime_runway_days: number | null
  risk: BudgetPacingRisk
  spend_spark: number[]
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
  campaign_id: string
  leads: number
  qualified: number
  admitted: number
  cpl: number
}

interface Options {
  account_id?: string
  days?: number
  // Epic 12 date-range follow-up: these dashboard endpoints accept a custom
  // window too (backend get_date_range honors start_date/end_date over days).
  // Required so the shared MetaScope object reaches health/insights/leads
  // endpoints — without them a custom range was silently dropped here.
  start_date?: string
  end_date?: string
  limit?: number
  campaign_id?: string
  top_n?: number
}

const buildParams = (opts: Options): string => {
  const p = new URLSearchParams()
  if (opts.account_id) p.set('account_id', stripActPrefix(opts.account_id))
  if (opts.days) p.set('days', String(opts.days))
  if (opts.start_date) p.set('start_date', opts.start_date)
  if (opts.end_date) p.set('end_date', opts.end_date)
  if (opts.limit) p.set('limit', String(opts.limit))
  if (opts.campaign_id) p.set('campaign_id', opts.campaign_id)
  if (opts.top_n) p.set('top_n', String(opts.top_n))
  const s = p.toString()
  return s ? `?${s}` : ''
}

export const metaDashboardV2Api = {
  async getHealth(opts: Options = {}): Promise<HealthResponse> {
    return fetchJson<HealthResponse>(`/meta/dashboard/health${buildParams(opts)}`, 'Health')
  },

  async getInsights(opts: Options = {}): Promise<InsightCard[]> {
    return fetchJson<InsightCard[]>(`/meta/dashboard/insights${buildParams(opts)}`, 'Insights')
  },

  async getAdSetSummary(opts: Options = {}): Promise<AdSetSummary> {
    return fetchJson<AdSetSummary>(`/meta/dashboard/ad-sets/summary${buildParams(opts)}`, 'Ad-set summary')
  },

  async getAdSets(opts: Options = {}): Promise<AdSetRow[]> {
    return fetchJson<AdSetRow[]>(`/meta/dashboard/ad-sets${buildParams(opts)}`, 'Ad-sets')
  },

  async getAdSetFatigue(opts: Options = {}): Promise<FatigueRow[]> {
    return fetchJson<FatigueRow[]>(`/meta/dashboard/ad-sets/fatigue${buildParams(opts)}`, 'Ad-set fatigue')
  },

  // === ABO Budget Pacing (86e17zmb2 Part 2) ===
  async getAdSetBudgetPacing(opts: Options = {}): Promise<BudgetPacingRow[]> {
    return fetchJson<BudgetPacingRow[]>(
      `/meta/dashboard/ad-sets/budget-pacing${buildParams(opts)}`,
      'Ad-set budget pacing',
    )
  },

  async getFrequencyHeatmap(opts: Options = {}): Promise<FrequencyHeatmap> {
    return fetchJson<FrequencyHeatmap>(`/meta/dashboard/ad-sets/frequency-heatmap${buildParams(opts)}`, 'Heatmap')
  },

  async getFormatMix(opts: Options = {}): Promise<FormatMixRow[]> {
    return fetchJson<FormatMixRow[]>(`/meta/dashboard/ads/format-mix${buildParams(opts)}`, 'Format-mix')
  },

  async getRotationHealth(opts: Options = {}): Promise<RotationHealth> {
    return fetchJson<RotationHealth>(`/meta/dashboard/ads/rotation-health${buildParams(opts)}`, 'Rotation-health')
  },

  async getLeadSummary(opts: Options = {}): Promise<LeadSummary> {
    return fetchJson<LeadSummary>(`/meta/dashboard/leads/summary${buildParams(opts)}`, 'Lead summary')
  },

  async getLeadSourceAttribution(opts: Options = {}): Promise<LeadSourceRow[]> {
    return fetchJson<LeadSourceRow[]>(`/meta/dashboard/leads/source-attribution${buildParams(opts)}`, 'Source-attribution')
  },
}
