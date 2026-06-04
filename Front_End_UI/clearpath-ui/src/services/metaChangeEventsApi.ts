/**
 * Meta Ads Change Events API client.
 *
 * Backs the dashboard's "Changes" tab and (Phase 2) the chart annotation
 * overlays. Data is sourced from `meta_ads_change_events` — Meta's
 * Activity Log / Change History — populated by the Meta Ads Pipeline.
 *
 * Caching matches metaAdsApi.ts: 2-min TTL with in-flight dedup so three
 * panels mounting at once share one fetch.
 */
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'
import { stripActPrefix } from './metaAdsApi'

// ---------------------------------------------------------------------------
// Types — match Pydantic models in app/routes/meta_change_events_api.py
// ---------------------------------------------------------------------------

export interface ChangeEventDiff {
  field: string
  before: unknown
  after: unknown
}

/** One row in the activity feed. */
export interface ChangeEventRow {
  id: number
  event_time: string                // ISO 8601
  event_type: string
  translated_event_type: string | null
  object_id: string
  /** Raw Meta object_type ("CAMPAIGN_GROUP" / "CAMPAIGN" / "ADGROUP" / "ACCOUNT").
   *  Kept around for power-user filtering; do NOT render. */
  object_type_raw: string
  /** Canonical UI label ("campaign" / "ad set" / "ad" / "account") — render this. */
  object_type: string
  object_name: string | null
  actor_id: string | null
  actor_name: string | null
  account_id: string
  /** Joined from organization_meta_ads_accounts — null when the account is
   *  not in the org's connected-account table (orphan / deleted). */
  account_name: string | null
  headline: string
  /** lucide-react icon name hint */
  icon: string
  diff: ChangeEventDiff[]
  /** "high" | "medium" | "low" */
  significance: 'high' | 'medium' | 'low'
  extra_data: unknown
  /** Pipeline write time (NOT event time) — useful for per-row freshness. */
  synced_at: string | null
}

export interface FacetBucket {
  value: string
  label: string
  count: number
}

export interface ChangeEventFacets {
  event_types: FacetBucket[]
  object_types: FacetBucket[]
  actors: FacetBucket[]
  significance: FacetBucket[]
}

export interface ChangeEventFeedResponse {
  events: ChangeEventRow[]
  next_cursor: number | null
  has_more: boolean
  total_in_window: number
  facets: ChangeEventFacets
}

export interface ChangeEventDayBucket {
  date: string                      // YYYY-MM-DD
  count: number
  high_count: number
  sample_event_ids: number[]
}

export interface ChangeEventSummaryResponse {
  total: number
  by_day: ChangeEventDayBucket[]
  by_object_type: FacetBucket[]
  by_event_type: FacetBucket[]
  top_actors: FacetBucket[]
  top_changed_objects: FacetBucket[]
}

export interface MetricSlicePoint {
  date: string
  spend: number
  impressions: number
  clicks: number
  leads: number
}

export interface ChangeEventDetailResponse {
  event: ChangeEventRow
  metric_slice: MetricSlicePoint[]
  metric_slice_object_level: string
}

// ---------------------------------------------------------------------------
// Impact attribution (Tier 2 + 3)
// ---------------------------------------------------------------------------

export interface ImpactMetrics {
  days: number
  spend: number
  impressions: number
  clicks: number
  leads: number
  cpl: number | null
  cpm: number | null
  ctr: number | null
}

export interface ImpactLead {
  lead_id: number
  name: string
  created_at: string | null
}

export type ImpactConfidence = 'high' | 'medium' | 'low' | 'insufficient_data' | 'unavailable'

export interface ImpactResponse {
  event_id: number
  applicable: boolean
  window_days: number
  object_level: string
  pre: ImpactMetrics | null
  post: ImpactMetrics | null
  spend_delta_pct: number | null
  leads_delta_abs: number | null
  cpl_delta_pct: number | null
  ctr_delta_pct: number | null
  headline_metric: 'cpl' | 'leads' | 'spend' | 'ctr'
  headline_delta_pct: number | null
  headline_is_improvement: boolean | null
  confidence: ImpactConfidence
  co_event_count: number
  leads_pre_count: number
  leads_post_count: number
  leads_attributed: ImpactLead[]
}

export interface RankedImpactRow {
  event_id: number
  event_time: string
  event_type: string
  object_id: string
  object_type: string
  object_name: string | null
  actor_name: string | null
  account_id: string
  account_name: string | null
  headline: string
  icon: string
  significance: 'high' | 'medium' | 'low'
  confidence: ImpactConfidence
  headline_metric: 'cpl' | 'leads' | 'spend' | 'ctr'
  headline_delta_pct: number | null
  headline_is_improvement: boolean | null
  leads_delta_abs: number | null
  impact_magnitude: number
}

export interface RankedImpactResponse {
  events: RankedImpactRow[]
  window_days: number
  total_considered: number
}

// ---------------------------------------------------------------------------
// Deep tier — multi-window + admit funnel + causal baseline + cohorts + trajectory
// ---------------------------------------------------------------------------

export interface AdmitFunnel {
  leads_pre: number
  leads_post: number
  leads_delta: number
  admits_pre: number
  admits_post: number
  admits_delta: number
  revenue_pre: number | null
  revenue_post: number | null
  revenue_delta: number | null
  cpa_pre: number | null
  cpa_post: number | null
  cpa_delta_pct: number | null
  admit_lookback_days: number
}

export interface CausalBaseline {
  leads_delta_abs: number | null
  cpl_delta_pct: number | null
  spend_delta_pct: number | null
  adjusted_cpl_delta_pct: number | null
  adjusted_leads_delta_abs: number | null
  available: boolean
}

export interface WindowedImpact {
  window_days: number
  pre: ImpactMetrics | null
  post: ImpactMetrics | null
  spend_delta_pct: number | null
  leads_delta_abs: number | null
  cpl_delta_pct: number | null
  ctr_delta_pct: number | null
  confidence: ImpactConfidence
  co_event_count: number
  funnel: AdmitFunnel | null
  baseline: CausalBaseline | null
}

export interface MultiWindowImpactResponse {
  event_id: number
  applicable: boolean
  object_level: string
  windows: WindowedImpact[]
}

export interface CohortStats {
  event_type: string
  sample_size: number
  high_confidence_count: number
  wins: number
  regressions: number
  no_change: number
  median_cpl_delta_pct: number | null
  median_leads_delta_abs: number | null
  median_admits_delta_abs: number | null
  total_leads_attributed: number
  total_admits_attributed: number
  last_event_at: string | null
}

export interface CohortsResponse {
  cohorts: CohortStats[]
  window_days: number
}

export interface TrajectoryDay {
  date: string
  spend: number
  impressions: number
  clicks: number
  leads: number
}

export interface TrajectoryChange {
  event_id: number
  event_time: string
  object_type: string
  object_id: string
  object_name: string | null
  actor_name: string | null
  event_type: string
  significance: 'high' | 'medium' | 'low'
  headline: string
}

export interface CumulativeState {
  days: number
  net_spend_delta_pct: number | null
  net_leads_delta_abs: number
  net_cpl_delta_pct: number | null
  total_high_impact_changes: number
  total_changes: number
}

export interface AccountTrajectoryResponse {
  series: TrajectoryDay[]
  changes: TrajectoryChange[]
  cumulative: CumulativeState
  window_days: number
}

// ---------------------------------------------------------------------------
// Tier 5a — Actor scorecards
// ---------------------------------------------------------------------------

export interface ActorScorecard {
  actor_id: string | null
  actor_name: string
  total_changes: number
  high_impact_changes: number
  wins: number
  regressions: number
  top_event_type: string | null
  last_change_at: string | null
}

export interface ActorScorecardsResponse {
  actors: ActorScorecard[]
  window_days: number
  total_actors: number
}

// ---------------------------------------------------------------------------
// Tier 5b — Campaign pulse
// ---------------------------------------------------------------------------

export interface CampaignPulse {
  campaign_id: string
  campaign_name: string | null
  account_id: string
  total_changes: number
  high_impact_changes: number
  last_change_at: string | null
  last_change_actor: string | null
  last_change_headline: string | null
  daily_counts: number[]
}

export interface CampaignPulseResponse {
  campaigns: CampaignPulse[]
  window_days: number
}

// ---------------------------------------------------------------------------
// Tier 4 — Creative diff
// ---------------------------------------------------------------------------

export interface CreativeAsset {
  creative_id: string | null
  headline: string | null
  body: string | null
  cta_type: string | null
  link_url: string | null
  thumbnail_url: string | null
  media_type: string | null
  available: boolean
  not_available_reason: string | null
}

export interface CreativeDiffResponse {
  event_id: number
  applicable: boolean
  not_applicable_reason: string | null
  old: CreativeAsset | null
  new: CreativeAsset | null
}

// ---------------------------------------------------------------------------
// Tier 5c — Change sessions
// ---------------------------------------------------------------------------

export interface ChangeSession {
  session_id: string
  actor_id: string | null
  actor_name: string
  account_id: string
  account_name: string | null
  started_at: string
  ended_at: string
  event_count: number
  high_impact_count: number
  sample_event_ids: number[]
  distinct_object_count: number
}

export interface ChangeSessionsResponse {
  sessions: ChangeSession[]
  window_days: number
}

export interface ContextField {
  label: string
  value: string | null
  /** 'text' | 'money' | 'status' | 'count' | 'badge' */
  kind: string
  unit: string | null
  hint: string | null
}

export interface ChangeEventContextResponse {
  object_type: string                   // canonical UI label
  object_id: string
  object_name: string | null
  account_id: string
  account_name: string | null
  found: boolean
  not_found_reason: string | null
  fields: ContextField[]
  parent_campaign_id: string | null
  parent_campaign_name: string | null
  parent_adset_id: string | null
  parent_adset_name: string | null
}

export interface ChangeEventsHealthResponse {
  rows_total: number
  latest_synced_at: string | null
  latest_event_time: string | null
  sync_lag_minutes: number | null
  is_stale: boolean
  stale_threshold_hours: number
  accounts_connected: number
  accounts_with_data: number
}

// ---------------------------------------------------------------------------
// Query option shape — superset across feed + summary calls.
// ---------------------------------------------------------------------------

export interface ChangeEventsQueryOptions {
  days?: number
  /** Custom range start (YYYY-MM-DD). Replaces `days` when set. */
  start_date?: string
  /** Custom range end (YYYY-MM-DD). Replaces `days` when set. */
  end_date?: string
  /** Alternate ISO 8601 timestamps (used by detail-level callers, not the picker). */
  since?: string
  until?: string
  account_id?: string
  object_id?: string
  object_type?: string              // canonical UI label
  event_type?: string               // substring
  actor_id?: string
  significance?: 'high'
  search?: string
  cursor?: number
  limit?: number
  /** Ignored by the change-events backend (events have no placement granularity).
   *  Accepted so MetaScope can be spread directly without TypeScript errors. */
  placement?: string
  device?: string
}

// ---------------------------------------------------------------------------
// In-memory cache (mirrors metaAdsApi.ts pattern)
// ---------------------------------------------------------------------------

interface CacheEntry<T> {
  data: T
  timestamp: number
}

const CACHE_TTL = 2 * 60 * 1000
const requestCache = new Map<string, CacheEntry<unknown>>()
const inflight = new Map<string, Promise<unknown>>()

function cacheKey(endpoint: string, options: Record<string, unknown>): string {
  const normalized: Record<string, unknown> = {}
  const keys = Object.keys(options).sort()
  for (const k of keys) {
    const v = options[k]
    if (v === undefined || v === null || v === '') continue
    normalized[k] = v
  }
  return `${endpoint}:${JSON.stringify(normalized)}`
}

function readCache<T>(key: string): T | null {
  const entry = requestCache.get(key)
  if (entry && Date.now() - entry.timestamp < CACHE_TTL) {
    return entry.data as T
  }
  if (entry) requestCache.delete(key)
  return null
}

function writeCache<T>(key: string, data: T): void {
  requestCache.set(key, { data, timestamp: Date.now() })
  if (requestCache.size > 100) {
    const now = Date.now()
    for (const [k, entry] of requestCache.entries()) {
      if (now - entry.timestamp > CACHE_TTL) requestCache.delete(k)
    }
  }
}

/** Drop the cache + in-flight dedup. Called by the dashboard Refresh button. */
export function clearMetaChangeEventsCache(): void {
  requestCache.clear()
  inflight.clear()
}

// ---------------------------------------------------------------------------
// Fetcher
// ---------------------------------------------------------------------------

function buildQueryString(options: ChangeEventsQueryOptions): string {
  const params = new URLSearchParams()
  // Explicit date range (custom / all-time) wins over the rolling days lookback.
  if (options.start_date && options.end_date) {
    params.append('start_date', options.start_date)
    params.append('end_date', options.end_date)
  } else if (options.days !== undefined) {
    params.append('days', String(options.days))
  }
  if (options.since) params.append('since', options.since)
  if (options.until) params.append('until', options.until)
  if (options.account_id) params.append('account_id', stripActPrefix(options.account_id))
  if (options.object_id) params.append('object_id', options.object_id)
  if (options.object_type) params.append('object_type', options.object_type)
  if (options.event_type) params.append('event_type', options.event_type)
  if (options.actor_id) params.append('actor_id', options.actor_id)
  if (options.significance) params.append('significance', options.significance)
  if (options.search) params.append('search', options.search)
  if (options.cursor !== undefined) params.append('cursor', String(options.cursor))
  if (options.limit !== undefined) params.append('limit', String(options.limit))
  // placement / device intentionally dropped — events have no placement granularity.
  const qs = params.toString()
  return qs ? `?${qs}` : ''
}

async function fetchJSON<T>(path: string, options: ChangeEventsQueryOptions, useCache = true): Promise<T> {
  const qs = buildQueryString(options)
  const url = `${API_URL}${path}${qs}`
  const key = cacheKey(path, options as Record<string, unknown>)

  if (useCache) {
    const cached = readCache<T>(key)
    if (cached) return cached
    const pending = inflight.get(key)
    if (pending) return pending as Promise<T>
  }

  const promise = (async () => {
    const response = await apiFetch(url, {
      method: 'GET',
      headers: { 'Content-Type': 'application/json' },
    })
    if (!response.ok) {
      throw new Error(`Failed to fetch ${path}: ${response.status} ${response.statusText}`)
    }
    const data = (await response.json()) as T
    if (useCache) writeCache(key, data)
    return data
  })()

  if (useCache) {
    inflight.set(key, promise)
    promise.finally(() => {
      if (inflight.get(key) === promise) inflight.delete(key)
    })
  }
  return promise
}

// ---------------------------------------------------------------------------
// Public API
// ---------------------------------------------------------------------------

export const metaChangeEventsApi = {
  /** Paginated activity feed + facets. */
  list(options: ChangeEventsQueryOptions = {}): Promise<ChangeEventFeedResponse> {
    return fetchJSON<ChangeEventFeedResponse>('/meta/dashboard/changes', options)
  },

  /** Counts by day / object / event / actor. Used by overview cards + marker overlay. */
  summary(options: ChangeEventsQueryOptions = {}): Promise<ChangeEventSummaryResponse> {
    return fetchJSON<ChangeEventSummaryResponse>('/meta/dashboard/changes/summary', options)
  },

  /** Pipeline freshness — surfaces a banner if the writer is stale. */
  health(): Promise<ChangeEventsHealthResponse> {
    return fetchJSON<ChangeEventsHealthResponse>('/meta/dashboard/changes/health', {})
  },

  /** Single event detail + ±N day metric slice. */
  detail(eventId: number, windowDays?: number): Promise<ChangeEventDetailResponse> {
    const qs = windowDays !== undefined ? `?window_days=${windowDays}` : ''
    return apiFetch(`${API_URL}/meta/dashboard/changes/${eventId}${qs}`, {
      method: 'GET',
      headers: { 'Content-Type': 'application/json' },
    }).then(async (r) => {
      if (!r.ok) throw new Error(`Failed to fetch change event ${eventId}: ${r.statusText}`)
      return (await r.json()) as ChangeEventDetailResponse
    })
  },

  /** Object snapshot for the event — current state of the campaign/ad set/ad. */
  context(eventId: number): Promise<ChangeEventContextResponse> {
    return apiFetch(`${API_URL}/meta/dashboard/changes/${eventId}/context`, {
      method: 'GET',
      headers: { 'Content-Type': 'application/json' },
    }).then(async (r) => {
      if (!r.ok) throw new Error(`Failed to fetch change event context ${eventId}: ${r.statusText}`)
      return (await r.json()) as ChangeEventContextResponse
    })
  },

  /** Pre/post impact + lead attribution + confidence for a single event. */
  impact(eventId: number, windowDays?: number): Promise<ImpactResponse> {
    const qs = windowDays !== undefined ? `?window_days=${windowDays}` : ''
    return apiFetch(`${API_URL}/meta/dashboard/changes/${eventId}/impact${qs}`, {
      method: 'GET',
      headers: { 'Content-Type': 'application/json' },
    }).then(async (r) => {
      if (!r.ok) throw new Error(`Failed to fetch impact for ${eventId}: ${r.statusText}`)
      return (await r.json()) as ImpactResponse
    })
  },

  /** Top events by absolute impact magnitude — backs the OverviewTab panel. */
  ranked(options: {
    days?: number
    windowDays?: number
    accountId?: string
    limit?: number
    minConfidence?: 'high' | 'medium' | 'any'
  } = {}): Promise<RankedImpactResponse> {
    const params = new URLSearchParams()
    if (options.days !== undefined) params.append('days', String(options.days))
    if (options.windowDays !== undefined) params.append('window_days', String(options.windowDays))
    if (options.accountId) params.append('account_id', stripActPrefix(options.accountId))
    if (options.limit !== undefined) params.append('limit', String(options.limit))
    if (options.minConfidence) params.append('min_confidence', options.minConfidence)
    const qs = params.toString()
    return apiFetch(`${API_URL}/meta/dashboard/changes/ranked${qs ? '?' + qs : ''}`, {
      method: 'GET',
      headers: { 'Content-Type': 'application/json' },
    }).then(async (r) => {
      if (!r.ok) throw new Error(`Failed to fetch ranked changes: ${r.statusText}`)
      return (await r.json()) as RankedImpactResponse
    })
  },

  /** Per-actor activity + impact summary (Tier 5a). */
  actors(options: {
    days?: number
    accountId?: string
    limit?: number
  } = {}): Promise<ActorScorecardsResponse> {
    const params = new URLSearchParams()
    if (options.days !== undefined) params.append('days', String(options.days))
    if (options.accountId) params.append('account_id', stripActPrefix(options.accountId))
    if (options.limit !== undefined) params.append('limit', String(options.limit))
    const qs = params.toString()
    return apiFetch(`${API_URL}/meta/dashboard/changes/actors${qs ? '?' + qs : ''}`, {
      method: 'GET',
      headers: { 'Content-Type': 'application/json' },
    }).then(async (r) => {
      if (!r.ok) throw new Error(`Failed to fetch actor scorecards: ${r.statusText}`)
      return (await r.json()) as ActorScorecardsResponse
    })
  },

  /** Per-campaign pulse — total changes, high count, daily sparkline (Tier 5b). */
  campaignPulse(options: {
    days?: number
    accountId?: string
    campaignIds?: string[]
  } = {}): Promise<CampaignPulseResponse> {
    const params = new URLSearchParams()
    if (options.days !== undefined) params.append('days', String(options.days))
    if (options.accountId) params.append('account_id', stripActPrefix(options.accountId))
    if (options.campaignIds && options.campaignIds.length > 0) {
      params.append('campaign_ids', options.campaignIds.join(','))
    }
    const qs = params.toString()
    return apiFetch(`${API_URL}/meta/dashboard/changes/pulse/campaigns${qs ? '?' + qs : ''}`, {
      method: 'GET',
      headers: { 'Content-Type': 'application/json' },
    }).then(async (r) => {
      if (!r.ok) throw new Error(`Failed to fetch campaign pulse: ${r.statusText}`)
      return (await r.json()) as CampaignPulseResponse
    })
  },

  /** Coordinated change sessions (Tier 5c). */
  sessions(options: {
    days?: number
    accountId?: string
    inactivityMinutes?: number
    minClusterSize?: number
  } = {}): Promise<ChangeSessionsResponse> {
    const params = new URLSearchParams()
    if (options.days !== undefined) params.append('days', String(options.days))
    if (options.accountId) params.append('account_id', stripActPrefix(options.accountId))
    if (options.inactivityMinutes !== undefined) params.append('inactivity_minutes', String(options.inactivityMinutes))
    if (options.minClusterSize !== undefined) params.append('min_cluster_size', String(options.minClusterSize))
    const qs = params.toString()
    return apiFetch(`${API_URL}/meta/dashboard/changes/sessions${qs ? '?' + qs : ''}`, {
      method: 'GET',
      headers: { 'Content-Type': 'application/json' },
    }).then(async (r) => {
      if (!r.ok) throw new Error(`Failed to fetch change sessions: ${r.statusText}`)
      return (await r.json()) as ChangeSessionsResponse
    })
  },

  /** Multi-window pre/post + admit funnel + causal baseline for one event. */
  funnel(eventId: number, windows?: number[]): Promise<MultiWindowImpactResponse> {
    const qs = windows && windows.length > 0 ? `?windows=${windows.join(',')}` : ''
    return apiFetch(`${API_URL}/meta/dashboard/changes/${eventId}/funnel${qs}`, {
      method: 'GET',
      headers: { 'Content-Type': 'application/json' },
    }).then(async (r) => {
      if (!r.ok) throw new Error(`Failed to fetch funnel for ${eventId}: ${r.statusText}`)
      return (await r.json()) as MultiWindowImpactResponse
    })
  },

  /** Per-event-type cohort impact aggregates across the org's history. */
  cohorts(options: {
    days?: number
    accountId?: string
  } = {}): Promise<CohortsResponse> {
    const params = new URLSearchParams()
    if (options.days !== undefined) params.append('days', String(options.days))
    if (options.accountId) params.append('account_id', stripActPrefix(options.accountId))
    const qs = params.toString()
    return apiFetch(`${API_URL}/meta/dashboard/changes/cohorts${qs ? '?' + qs : ''}`, {
      method: 'GET',
      headers: { 'Content-Type': 'application/json' },
    }).then(async (r) => {
      if (!r.ok) throw new Error(`Failed to fetch cohorts: ${r.statusText}`)
      return (await r.json()) as CohortsResponse
    })
  },

  /** Account trajectory — daily metric series + chronological changes. */
  trajectory(accountId: string, days = 90): Promise<AccountTrajectoryResponse> {
    return apiFetch(
      `${API_URL}/meta/dashboard/changes/accounts/${stripActPrefix(accountId)}/trajectory?days=${days}`,
      { method: 'GET', headers: { 'Content-Type': 'application/json' } },
    ).then(async (r) => {
      if (!r.ok) throw new Error(`Failed to fetch trajectory: ${r.statusText}`)
      return (await r.json()) as AccountTrajectoryResponse
    })
  },

  /** Old vs new creative for `creative_updated` events (Tier 4). */
  creativeDiff(eventId: number): Promise<CreativeDiffResponse> {
    return apiFetch(`${API_URL}/meta/dashboard/changes/${eventId}/creative-diff`, {
      method: 'GET',
      headers: { 'Content-Type': 'application/json' },
    }).then(async (r) => {
      if (!r.ok) throw new Error(`Failed to fetch creative diff: ${r.statusText}`)
      return (await r.json()) as CreativeDiffResponse
    })
  },
}
