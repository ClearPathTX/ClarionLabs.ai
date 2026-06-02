import { authApi } from './authApi'
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'
import { getEffectiveFacilityScope } from './currentFacility'

// API key must be provided via environment variable - no fallback to prevent accidental exposure
const API_KEY = import.meta.env.VITE_API_KEY
if (!API_KEY && import.meta.env.MODE === 'production') {
  console.error('VITE_API_KEY environment variable is not set in production!')
}

/**
 * Normalize a Meta ad-account id for the backend.
 *
 * `OrganizationMetaAdsAccount.account_id` is stored WITH the `act_` prefix
 * (Meta Graph API format), but `meta_ads_insights_daily.account_id` and
 * `meta_ads_campaigns.account_id` are written WITHOUT it. Backend handlers
 * also strip via `_strip_act`, but stripping here avoids cache-key splits
 * between the two forms and keeps query strings consistent in DevTools.
 */
export function stripActPrefix(accountId: string): string {
  return accountId.startsWith('act_') ? accountId.slice(4) : accountId
}

// ============================================================================
// Request Cache for Performance Optimization
// ============================================================================
// Caches API responses for 2 minutes to avoid redundant requests
// when switching between tabs or re-rendering components

interface CacheEntry<T> {
  data: T
  timestamp: number
}

const CACHE_TTL = 2 * 60 * 1000  // 2 minutes in milliseconds
const requestCache = new Map<string, CacheEntry<unknown>>()

// In-flight request dedup. If three panels mount simultaneously and all
// call the same endpoint with the same params, they share one fetch promise
// instead of firing three identical requests over the wire.
const inflight = new Map<string, Promise<unknown>>()

function getCacheKey(endpoint: string, options: Record<string, unknown>): string {
  // Normalize so equivalent option sets produce the same key:
  //   • drop undefined / null values
  //   • drop placement/device sentinel 'all' (matches buildParams behavior)
  //   • sort keys so order-of-spread doesn't matter
  // Without this, callers passing `{ placement: 'all' }` would miss cached
  // entries written by callers that omit the field entirely, causing
  // duplicate requests across panels.
  const normalized: Record<string, unknown> = {}
  const keys = Object.keys(options).sort()
  for (const k of keys) {
    const v = options[k]
    if (v === undefined || v === null) continue
    if ((k === 'placement' || k === 'device') && v === 'all') continue
    normalized[k] = v
  }
  // Fold in the effective facility scope: the facility rides the X-Facility-Id
  // header (set by apiFetch), not the options object, so without this a cached
  // "All facilities" response leaks across a facility switch (Epic 12).
  return `${endpoint}:${getEffectiveFacilityScope()}:${JSON.stringify(normalized)}`
}

function getFromCache<T>(key: string): T | null {
  const entry = requestCache.get(key)
  if (entry && Date.now() - entry.timestamp < CACHE_TTL) {
    return entry.data as T
  }
  if (entry) {
    requestCache.delete(key)
  }
  return null
}

function setInCache<T>(key: string, data: T): void {
  requestCache.set(key, { data, timestamp: Date.now() })
}

/** Drop everything from the in-memory cache and abort dedup tracking.
 *  Used by the dashboard's Refresh button so the next fetch wave actually
 *  reaches the network instead of returning the previous response. */
export function clearMetaAdsCache(): void {
  requestCache.clear()
  inflight.clear()
}

// Clear cache when it gets too large (prevent memory leaks)
function pruneCache(): void {
  if (requestCache.size > 100) {
    const now = Date.now()
    for (const [key, entry] of requestCache.entries()) {
      if (now - entry.timestamp > CACHE_TTL) {
        requestCache.delete(key)
      }
    }
  }
}

// ============================================================================
// Types based on clarion_dashboard_metrics.md
// ============================================================================

export interface MetaKPIData {
  value: number
  delta: number
  trend: number[]
  // Epic 12 — benchmarks. Resolved band for tile coloring, or null/absent for
  // metrics with no baseline.
  band?: string | null
}

export interface MetaKPIResponse {
  spend: MetaKPIData
  leads: MetaKPIData
  cpl: MetaKPIData
  impressions: MetaKPIData
  clicks: MetaKPIData
  ctr: MetaKPIData
  reach: MetaKPIData
  frequency: MetaKPIData
}

export interface ConversionFunnel {
  impressions: number
  clicks: number
  landing_page_views: number
  leads: number
  vob_verified: number
  admitted: number
}

export interface MetaCampaign {
  campaign_id: string
  campaign_name: string
  status: string
  spend: number
  leads: number
  cpl: number
  ctr: number
  impressions: number
  clicks: number
}

export interface CampaignPacingData {
  campaign_id: string
  campaign_name: string
  status: string
  account_id: string
  account_name?: string
  budget_type: 'daily' | 'lifetime' | 'none'
  budget_amount: number
  today_spend: number
  pacing_pct: number
  expected_pct: number
  delivery_rate: number
  pacing_status: 'on_track' | 'underpacing' | 'overpacing' | 'no_budget' | 'paused'
  data_date: string
  data_label: string
}

export interface MetaAd {
  ad_id: string
  ad_name: string
  campaign_id?: string
  campaign_name: string
  /** Lookup token for the "View ads using this creative" reverse-link drawer.
   *  Returned by `/meta/ads/top/leads`, `/meta/ads/top/efficiency`, and
   *  `/meta/creative/{creative_id}/ads`. May be undefined for legacy ad rows
   *  whose `creative_id` was never populated by the Meta Ads Pipeline. */
  creative_id?: string
  leads: number
  cpl: number
  spend: number
  ctr: number
  // Visual assets stored in S3
  thumbnail_url?: string
  preview_url?: string
  media_type?: 'image' | 'video' | 'carousel'
  // Populated client-side by merging /visual-patterns/account-grades into
  // the /meta/ads/top/leads response. Optional — many ads have no grade row
  // yet (daily grading task only covers ads with image_hash available).
  grade?: AdGradeLetter
  overall_score?: number
}

// ============================================================================
// Ad Creative Grading types — power the CreativeLibraryGrid pill + drawer.
// Backend: app/routes/visual_patterns_api.py
// ============================================================================

export type AdGradeLetter = 'A' | 'B' | 'C' | 'D' | 'F'

export interface AdGradeRow {
  ad_id: string
  account_id: string
  overall_grade: AdGradeLetter
  overall_score: number | null
  visual_score: number | null
  performance_score: number | null
  current_ctr: number | null
  current_cpl: number | null
  current_spend: number | null
  current_leads: number | null
  current_impressions: number | null
  ctr_vs_avg: number | null
  cpl_vs_avg: number | null
  grade_date: string | null
}

export interface VisualFeatures {
  has_faces: boolean
  face_count: number
  has_people: boolean
  mood: string
  image_quality: string
  text_amount: string
  text_readability: string
  has_logo: boolean
  color_temperature: string
  brightness: string
  layout_type: string
  dominant_colors?: unknown[] | null
  main_subject?: string | null
  scene_type?: string | null
  focal_point?: string | null
}

export interface AccountPatternRow {
  pattern_type: string
  pattern_name: string
  lift_percentage: number | null
  confidence_score: number | null
  insight_text: string | null
  recommendation: string | null
  sample_size: number | null
  top_performer_percentage: number | null
  bottom_performer_percentage: number | null
  avg_cpl_with_pattern: number | null
  avg_cpl_without_pattern: number | null
}

export interface AccountPatterns {
  top: AccountPatternRow[]
  bottom: AccountPatternRow[]
  /** True once at least one pattern has sample_size >= 10 (producer's
   *  sigmoid crosses confidence=0.5 at this point). */
  has_sufficient_data: boolean
  sample_size: number
}

export interface AdGradeDetail {
  grade: AdGradeRow
  positive_patterns: string[]
  negative_patterns: string[]
  strengths: string[]
  weaknesses: string[]
  recommendations: string[]
  visual_features: VisualFeatures | null
  account_patterns: AccountPatterns
}

export interface DemographicPerformance {
  segment: string
  leads: number
  cpl: number
  spend: number
  percentage: number
}

export interface AgeGenderHeatmap {
  age_group: string
  male_cpl: number
  female_cpl: number
}

export interface DayOfWeekHeatmapRow {
  day: string        // Sun, Mon, Tue, Wed, Thu, Fri, Sat
  dow: number        // 0=Sun … 6=Sat
  creative_type: string
  spend: number
  leads: number
  cpl: number
}

export interface CTAPerformance {
  cta_type: string
  leads: number
  cpl: number
  ctr: number
  usage_count: number
}

export interface LandingPagePerformance {
  landing_page: string
  leads: number
  cpl: number
  lpv: number
  conversion_rate: number
}

export interface QualityRanking {
  ranking: string
  ad_count: number
  percentage: number
}

export interface ProblemAd {
  ad_name: string
  quality_ranking: string
  engagement_ranking: string
  conversion_ranking: string
  spend: number
}

export interface VideoMetrics {
  video_plays: number
  watched_25: number
  watched_50: number
  watched_75: number
  watched_100: number
  thruplay: number
}

export interface VideoAdPerformance {
  ad_name: string
  thruplay_rate: number
  avg_watch_time: number
  cost_per_thruplay: number
  leads: number
}

export interface TimeSeriesPoint {
  date: string
  leads: number
  cpl: number
  spend: number
}

export interface MediaGalleryImage {
  image_hash: string
  video_id?: string
  media_type?: 'image' | 'video'
  url: string
  size: number
  last_modified: string
}

export interface ImagePerformance {
  image_hash: string
  image_name: string | null
  image_url: string | null
  width: number | null
  height: number | null
  downloaded_at: string | null
  account_id: string
  date_range: { start: string; end: string }
  creatives: {
    count: number
    details: Array<{
      creative_id: string
      name: string | null
      headline: string | null
      body: string | null
      cta_type: string | null
      link_url: string | null
    }>
  }
  ads_linked: number
  performance: {
    spend: number
    impressions: number
    clicks: number
    leads: number
    cpl: number
    ctr: number
  }
  has_direct_performance: boolean
  account_context: {
    total_spend: number
    total_impressions: number
    total_clicks: number
    total_leads: number
    total_ads: number
    avg_cpl: number
    avg_ctr: number
  }
  account_image_count: number
  data_note: string | null
}

export interface MediaGalleryResponse {
  account_id: string
  total_images: number
  images: MediaGalleryImage[]
}

export interface S3StatusResponse {
  connected: boolean
  can_list: boolean
  can_read: boolean
  bucket: string
  region: string
  error: string | null
}

export interface StatePerformance {
  state_code: string
  state_name: string
  leads: number
  spend: number
  cpl: number
  impressions: number
  percentage: number
}

export interface CityPerformance {
  city_name: string
  state: string
  state_code: string
  lat: number
  lng: number
  radius?: number
  leads: number
  spend: number
  cpl: number
  impressions: number
}

export interface RadiusBandPerformance {
  band: string
  band_min: number
  city_count: number
  leads: number
  spend: number
  cpl: number
  impressions: number
  percentage: number
}

export interface DMAPerformance {
  dma_name: string
  dma_code: number
  city_count: number
  leads: number
  spend: number
  cpl: number
  impressions: number
  percentage: number
  is_estimated: boolean
}

export interface MetaAccount {
  account_id: string
  name: string
  currency?: string
  campaign_count: number
  total_spend: number
  total_leads: number
}

// === Breakdowns response types (Workstream C) ===

export interface VideoRetentionPoint {
  stage: string  // '3-second' | '25%' | '50%' | '75%' | '100%' | 'Thruplay'
  count: number
  retention_pct: number  // pct of impressions
}

export interface VideoRetentionResponse {
  ad_id: string | null
  impressions: number
  three_second_views: number
  hook_rate: number     // pct: 3-sec / impressions
  hold_rate: number     // pct: thruplay / 3-sec
  thruplay_rate: number // pct: thruplay / impressions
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

export interface DeviceRow {
  device: string  // mobile | desktop | tablet
  spend: number
  leads: number
  cpl: number
  percentage: number
}

export interface OSRow {
  os: string  // iOS | Android | Windows | macOS
  spend: number
  leads: number
  cpl: number
  ctr: number
}

export interface DeviceBreakdownResponse {
  devices: DeviceRow[]
  os_rows: OSRow[]
}

export interface MetaApiOptions {
  days?: number
  start_date?: string
  end_date?: string
  account_id?: string
  campaign_id?: string
  min_spend?: number
  min_leads?: number
  status?: 'active' | 'all'
  /** Placement filter — 'feed' | 'reels' | 'stories' | 'audience_network' | 'marketplace'.
   *  Backend endpoints that don't accept it will ignore harmlessly. */
  placement?: string
  /** Device filter — 'mobile' | 'desktop' | 'tablet'. */
  device?: string
  /** Ad-set filter — used by drill-down endpoints. */
  adset_id?: string
  /** Ad filter — used by drill-down endpoints. */
  ad_id?: string
}

// ============================================================================
// Drill-down types (Workstream B)
// ============================================================================

export interface MetaAdSet {
  adset_id: string
  adset_name: string
  campaign_id: string | null
  campaign_name: string | null
  status: string
  spend: number
  leads: number
  cpl: number
  ctr: number
  impressions: number
  clicks: number
  reach?: number
  frequency?: number
}

// ============================================================================
// API Service
// ============================================================================

class MetaAdsApiService {
  private baseUrl: string
  private apiKey: string

  constructor() {
    this.baseUrl = API_URL
    this.apiKey = API_KEY
  }

  private getAuthHeader(): string {
    const token = authApi.getToken()
    if (token && !token.startsWith('mock-')) {
      return `Bearer ${token}`
    }
    // Require valid API key - throw if not configured
    if (!this.apiKey) {
      throw new Error('API key not configured. Please set VITE_API_KEY environment variable.')
    }
    return `Bearer ${this.apiKey}`
  }

  private buildParams(options: MetaApiOptions): URLSearchParams {
    const params = new URLSearchParams()
    if (options.days) params.append('days', options.days.toString())
    if (options.start_date) params.append('start_date', options.start_date)
    if (options.end_date) params.append('end_date', options.end_date)
    if (options.account_id) params.append('account_id', stripActPrefix(options.account_id))
    if (options.campaign_id) params.append('campaign_id', options.campaign_id)
    if (options.min_spend) params.append('min_spend', options.min_spend.toString())
    if (options.min_leads) params.append('min_leads', options.min_leads.toString())
    if (options.status) params.append('status', options.status)
    // Drill-down + breakdown filters (Workstream B). Endpoints that don't yet
    // accept these will ignore them harmlessly until backend support lands.
    if (options.placement && options.placement !== 'all') {
      params.append('placement', options.placement)
    }
    if (options.device && options.device !== 'all') {
      params.append('device', options.device)
    }
    if (options.adset_id) params.append('adset_id', options.adset_id)
    if (options.ad_id) params.append('ad_id', options.ad_id)
    return params
  }

  private async fetch<T>(endpoint: string, options: MetaApiOptions = {}, useCache: boolean = true): Promise<T> {
    const params = this.buildParams(options)
    const url = `${this.baseUrl}/meta${endpoint}${params.toString() ? '?' + params.toString() : ''}`
    const cacheKey = getCacheKey(endpoint, options as Record<string, unknown>)

    // Check cache first
    if (useCache) {
      const cached = getFromCache<T>(cacheKey)
      if (cached) return cached
      const pending = inflight.get(cacheKey)
      if (pending) return pending as Promise<T>
    }

    const promise = (async () => {
      const response = await apiFetch(url, {
        method: 'GET',
        headers: {
          'Authorization': this.getAuthHeader(),
          'Content-Type': 'application/json',
        },
      })
      if (!response.ok) {
        throw new Error(`Failed to fetch ${endpoint}: ${response.statusText}`)
      }
      const data = await response.json()
      if (useCache) {
        setInCache(cacheKey, data)
        pruneCache()
      }
      return data as T
    })()

    if (useCache) {
      inflight.set(cacheKey, promise)
      promise.finally(() => {
        if (inflight.get(cacheKey) === promise) inflight.delete(cacheKey)
      })
    }
    return promise
  }

  // ============================================================================
  // Account Endpoints
  // ============================================================================

  async getAccounts(): Promise<MetaAccount[]> {
    return this.fetch<MetaAccount[]>('/accounts', {})
  }

  // ============================================================================
  // Executive Summary Endpoints
  // ============================================================================

  async getKPIs(options: MetaApiOptions = {}): Promise<MetaKPIResponse> {
    return this.fetch<MetaKPIResponse>('/kpis', options)
  }

  async getConversionFunnel(options: MetaApiOptions = {}): Promise<ConversionFunnel> {
    return this.fetch<ConversionFunnel>('/funnel', options)
  }

  async getTimeSeries(options: MetaApiOptions = {}): Promise<TimeSeriesPoint[]> {
    return this.fetch<TimeSeriesPoint[]>('/timeseries', options)
  }

  async getTopCampaigns(options: MetaApiOptions = {}, limit: number = 5): Promise<MetaCampaign[]> {
    const params = this.buildParams(options)
    params.append('limit', limit.toString())
    params.append('sort_by', 'leads')
    const url = `${this.baseUrl}/meta/campaigns?${params.toString()}`

    const response = await apiFetch(url, {
      method: 'GET',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })

    if (!response.ok) {
      throw new Error(`Failed to fetch top campaigns: ${response.statusText}`)
    }

    return await response.json()
  }

  // ============================================================================
  // Campaign & Ad Performance Endpoints
  // ============================================================================

  async getCampaigns(options: MetaApiOptions = {}): Promise<MetaCampaign[]> {
    return this.fetch<MetaCampaign[]>('/campaigns', options)
  }

  // ============================================================================
  // Drill-down endpoints (Workstream B)
  // ============================================================================

  /**
   * Fetch ad sets that belong to a single campaign — used by the cascade
   * drill-down in CampaignsManagerTable. Hits /meta/dashboard/ad-sets which
   * already accepts campaign_id (see meta_dashboard_v2_api.py:743).
   */
  async getAdSetsForCampaign(
    campaignId: string,
    opts: MetaApiOptions = {},
  ): Promise<MetaAdSet[]> {
    const params = this.buildParams({ ...opts, campaign_id: campaignId })
    const url = `${this.baseUrl}/meta/dashboard/ad-sets?${params.toString()}`

    const response = await apiFetch(url, {
      method: 'GET',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })
    if (!response.ok) {
      throw new Error(`Failed to fetch ad sets for campaign: ${response.statusText}`)
    }
    const rows = await response.json()
    return (rows as Array<Record<string, unknown>>).map(r => ({
      adset_id: String(r.adset_id),
      adset_name: String(r.adset_name ?? ''),
      campaign_id: (r.campaign_id as string | null) ?? null,
      campaign_name: (r.campaign_name as string | null) ?? null,
      status: String((r as { status?: string }).status ?? 'ACTIVE'),
      spend: Number(r.spend ?? 0),
      leads: Number(r.leads ?? 0),
      cpl: Number(r.cpl ?? 0),
      ctr: Number(r.ctr ?? 0),
      impressions: Number(r.impressions ?? 0),
      clicks: Number(r.clicks ?? 0),
      reach: r.reach !== undefined ? Number(r.reach) : undefined,
      frequency: r.frequency !== undefined ? Number(r.frequency) : undefined,
    }))
  }

  /**
   * Fetch ads belonging to a single ad-set — used by the deepest level of the
   * campaign cascade. The current /meta/ads/top/leads endpoint does NOT accept
   * adset_id (see meta_api.py:855); we pass it anyway so the backend can pick
   * it up once added, but for now we filter client-side as a fallback by
   * fetching a generous account-scoped list.
   *
   * TODO(backend): teach /meta/ads/top/leads (and /meta/ads/top/efficiency,
   * /meta/ads) to accept adset_id alongside campaign_id.
   */
  async getAdsForAdSet(
    adsetId: string,
    opts: MetaApiOptions = {},
  ): Promise<MetaAd[]> {
    const params = this.buildParams({ ...opts, adset_id: adsetId })
    params.append('limit', '50')
    const url = `${this.baseUrl}/meta/ads/top/leads?${params.toString()}`

    const response = await apiFetch(url, {
      method: 'GET',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })
    if (!response.ok) {
      throw new Error(`Failed to fetch ads for ad-set: ${response.statusText}`)
    }
    const rows: Array<MetaAd & { adset_id?: string }> = await response.json()
    // Defensive client-side filter — backend may not yet honour adset_id.
    const filtered = rows.filter(r => !r.adset_id || r.adset_id === adsetId)
    return filtered.length > 0 ? filtered : rows
  }

  /**
   * Fetch every ad in the org that shares a given creative — used by the
   * "View ads using this creative" reverse-link drawer in the Ads tab.
   *
   * Backend: GET /meta/creative/{creative_id}/ads (added in 86e16xn3b).
   * Returns 404 if the creative doesn't exist or doesn't belong to this
   * tenant; we treat that as an empty list (drawer renders an empty state).
   */
  async getAdsByCreative(
    creativeId: string,
    opts: MetaApiOptions = {},
  ): Promise<MetaAd[]> {
    if (!creativeId) return []
    try {
      // Path param is the lookup key. fetch() composes ${baseUrl}/meta${endpoint}
      // so we just include the encoded id in the endpoint string.
      return await this.fetch<MetaAd[]>(
        `/creative/${encodeURIComponent(creativeId)}/ads`,
        opts,
      )
    } catch (err) {
      console.error('getAdsByCreative failed', err)
      return []
    }
  }

  async getPacingData(accountId?: string): Promise<CampaignPacingData[]> {
    const params = new URLSearchParams()
    if (accountId) params.append('account_id', stripActPrefix(accountId))
    const url = `${this.baseUrl}/meta/campaigns/pacing?${params.toString()}`
    const response = await apiFetch(url, {
      method: 'GET',
      headers: { 'Authorization': this.getAuthHeader(), 'Content-Type': 'application/json' },
    })
    if (!response.ok) throw new Error(`Failed to fetch pacing data: ${response.statusText}`)
    return await response.json()
  }

  async getTopAdsByLeads(options: MetaApiOptions = {}, limit: number = 10): Promise<MetaAd[]> {
    const params = this.buildParams(options)
    params.append('limit', limit.toString())
    const url = `${this.baseUrl}/meta/ads/top/leads?${params.toString()}`

    const response = await apiFetch(url, {
      method: 'GET',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })

    if (!response.ok) {
      throw new Error(`Failed to fetch top ads: ${response.statusText}`)
    }

    return await response.json()
  }

  async getTopAdsByEfficiency(options: MetaApiOptions = {}, limit: number = 10): Promise<MetaAd[]> {
    const params = this.buildParams(options)
    params.append('limit', limit.toString())
    const url = `${this.baseUrl}/meta/ads/top/efficiency?${params.toString()}`

    const response = await apiFetch(url, {
      method: 'GET',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })

    if (!response.ok) {
      throw new Error(`Failed to fetch efficient ads: ${response.statusText}`)
    }

    return await response.json()
  }

  async getProblemAds(_options: MetaApiOptions = {}): Promise<ProblemAd[]> {
    // Problem ads endpoint not yet implemented, return empty array
    return []
  }

  // ============================================================================
  // Audience Analysis Endpoints
  // ============================================================================

  async getPerformanceByAge(options: MetaApiOptions = {}): Promise<DemographicPerformance[]> {
    return this.fetch<DemographicPerformance[]>('/demographics/age', options)
  }

  async getPerformanceByGender(options: MetaApiOptions = {}): Promise<DemographicPerformance[]> {
    return this.fetch<DemographicPerformance[]>('/demographics/gender', options)
  }

  async getAgeGenderHeatmap(options: MetaApiOptions = {}): Promise<AgeGenderHeatmap[]> {
    return this.fetch<AgeGenderHeatmap[]>('/demographics/age-gender-heatmap', options)
  }

  async getDayOfWeekHeatmap(options: MetaApiOptions = {}): Promise<DayOfWeekHeatmapRow[]> {
    return this.fetch<DayOfWeekHeatmapRow[]>('/creative/day-of-week-heatmap', options)
  }

  async getPerformanceByInterest(options: MetaApiOptions = {}): Promise<DemographicPerformance[]> {
    return this.fetch<DemographicPerformance[]>('/demographics/interest', options)
  }

  async getPerformanceByLocation(options: MetaApiOptions = {}): Promise<DemographicPerformance[]> {
    return this.fetch<DemographicPerformance[]>('/demographics/location', options)
  }

  async getStatePerformance(options: MetaApiOptions = {}): Promise<StatePerformance[]> {
    return this.fetch<StatePerformance[]>('/demographics/states', options)
  }

  async getCityPerformance(options: MetaApiOptions = {}): Promise<CityPerformance[]> {
    return this.fetch<CityPerformance[]>('/demographics/cities', options)
  }

  async getRadiusBandPerformance(options: MetaApiOptions = {}): Promise<RadiusBandPerformance[]> {
    return this.fetch<RadiusBandPerformance[]>('/demographics/cities-by-radius', options)
  }

  async getDMAPerformance(options: MetaApiOptions = {}): Promise<DMAPerformance[]> {
    return this.fetch<DMAPerformance[]>('/demographics/dma', options)
  }

  async getPerformanceByPlatform(options: MetaApiOptions = {}): Promise<DemographicPerformance[]> {
    return this.fetch<DemographicPerformance[]>('/demographics/platform', options)
  }

  async getPerformanceByAudienceType(_options: MetaApiOptions = {}): Promise<DemographicPerformance[]> {
    // Audience type data not available in current schema
    return []
  }

  // ============================================================================
  // Creative Analysis Endpoints
  // ============================================================================

  async getPerformanceByCTA(options: MetaApiOptions = {}): Promise<CTAPerformance[]> {
    return this.fetch<CTAPerformance[]>('/creative/cta-performance', options)
  }

  async getPerformanceByLandingPage(options: MetaApiOptions = {}): Promise<LandingPagePerformance[]> {
    return this.fetch<LandingPagePerformance[]>('/creative/landing-page-performance', options)
  }

  async getQualityRankings(options: MetaApiOptions = {}): Promise<QualityRanking[]> {
    return this.fetch<QualityRanking[]>('/creative/quality-rankings', options)
  }

  async getVideoFunnel(_options: MetaApiOptions = {}): Promise<VideoMetrics> {
    // Video funnel endpoint not yet implemented
    return { video_plays: 0, watched_25: 0, watched_50: 0, watched_75: 0, watched_100: 0, thruplay: 0 }
  }

  async getVideoPerformance(_options: MetaApiOptions = {}): Promise<VideoAdPerformance[]> {
    // Video performance endpoint not yet implemented
    return []
  }

  // Get ads with visual previews (images/videos from S3).
  // Backend caps limit at 50 on /ads/top/leads. /meta/ads doesn't exist;
  // /meta/ads/top/leads is the canonical "ads with visuals" endpoint.
  async getAdsWithVisuals(options: MetaApiOptions = {}, limit: number = 20): Promise<MetaAd[]> {
    const params = this.buildParams(options)
    params.append('limit', Math.min(limit, 50).toString())
    const url = `${this.baseUrl}/meta/ads/top/leads?${params.toString()}`

    const response = await apiFetch(url, {
      method: 'GET',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })

    if (!response.ok) {
      throw new Error(`Failed to fetch ads with visuals: ${response.statusText}`)
    }

    return await response.json()
  }

  // Get S3 media gallery for an account
  async getMediaGallery(accountId: string, limit: number = 50): Promise<MediaGalleryResponse> {
    const url = `${this.baseUrl}/meta/media/gallery/${stripActPrefix(accountId)}?limit=${limit}`

    const response = await apiFetch(url, {
      method: 'GET',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })

    if (!response.ok) {
      throw new Error(`Failed to fetch media gallery: ${response.statusText}`)
    }

    return await response.json()
  }

  // Check S3 connection status
  async getS3Status(): Promise<S3StatusResponse> {
    const url = `${this.baseUrl}/meta/media/status`

    const response = await apiFetch(url, {
      method: 'GET',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })

    if (!response.ok) {
      throw new Error(`Failed to check S3 status: ${response.statusText}`)
    }

    return await response.json()
  }

  // Get image performance data
  async getImagePerformance(accountId: string, imageHash: string, days: number = 30): Promise<ImagePerformance> {
    const url = `${this.baseUrl}/meta/image/performance/${accountId}/${imageHash}?days=${days}`

    const response = await apiFetch(url, {
      method: 'GET',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })

    if (!response.ok) {
      throw new Error(`Failed to fetch image performance: ${response.statusText}`)
    }

    return await response.json()
  }

  // ============================================================================
  // === Breakdowns (Workstream C) ===
  // ============================================================================
  // Surfaces backend-already-computed breakdowns the dashboard didn't expose:
  // placement, device/OS, time-of-day, video retention, and copy/headline A/B.

  async getPlacementBreakdown(options: MetaApiOptions = {}): Promise<DemographicPerformance[]> {
    // Backend: /meta/demographics/platform — Facebook / Instagram / Auto split
    return this.fetch<DemographicPerformance[]>('/demographics/platform', options)
  }

  async getDeviceBreakdown(options: MetaApiOptions = {}): Promise<DeviceBreakdownResponse> {
    // TODO(backend): no /meta/demographics/device endpoint yet. Return an empty
    // shape so the panel renders an empty-state. When the route lands, swap
    // this stub for `this.fetch<DeviceBreakdownResponse>('/demographics/device', options)`.
    void options
    return { devices: [], os_rows: [] }
  }

  async getHourlyHeatmap(options: MetaApiOptions = {}): Promise<DayOfWeekHeatmapRow[]> {
    // Backend exposes daily-granularity heatmap only. Hourly extension is
    // a follow-up; until then we render a 7×1 strip in TimeOfDayHeatmap.
    return this.fetch<DayOfWeekHeatmapRow[]>('/creative/day-of-week-heatmap', options)
  }

  async getVideoRetention(options: { ad_id?: string } & MetaApiOptions = {}): Promise<VideoRetentionResponse> {
    const params = this.buildParams(options)
    const url = `${this.baseUrl}/meta/creative/video-retention${params.toString() ? '?' + params.toString() : ''}`
    const response = await apiFetch(url, {
      method: 'GET',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })
    if (!response.ok) {
      throw new Error(`Failed to fetch video retention: ${response.statusText}`)
    }
    return await response.json()
  }

  async getCopyPerformance(options: MetaApiOptions & { group_by?: 'headline' | 'body' | 'combined'; limit?: number } = {}): Promise<CopyPerformanceRow[]> {
    const params = this.buildParams(options)
    if (options.group_by) params.append('group_by', options.group_by)
    if (options.limit) params.append('limit', options.limit.toString())
    const url = `${this.baseUrl}/meta/creative/copy-performance${params.toString() ? '?' + params.toString() : ''}`
    const response = await apiFetch(url, {
      method: 'GET',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })
    if (!response.ok) {
      throw new Error(`Failed to fetch copy performance: ${response.statusText}`)
    }
    return await response.json()
  }

  // ============================================================================
  // Export Functions
  // ============================================================================

  exportCampaignsToCSV(campaigns: MetaCampaign[], filename: string = 'meta_campaigns'): void {
    if (!campaigns || campaigns.length === 0) {
      console.warn('No campaigns to export')
      return
    }

    const headers = ['Campaign ID', 'Campaign Name', 'Status', 'Spend', 'Leads', 'CPL', 'CTR', 'Impressions', 'Clicks']

    const csvRows = [
      headers.join(','),
      ...campaigns.map(campaign =>
        [
          campaign.campaign_id,
          `"${campaign.campaign_name}"`,
          campaign.status,
          campaign.spend.toFixed(2),
          campaign.leads,
          campaign.cpl.toFixed(2),
          (campaign.ctr * 100).toFixed(2),
          campaign.impressions,
          campaign.clicks
        ].join(',')
      )
    ]

    const csvContent = csvRows.join('\n')
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' })
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${filename}.csv`
    link.click()
    window.URL.revokeObjectURL(url)
  }

  // ============================================================================
  // Ad Creative Grading — /visual-patterns/* endpoints
  // ============================================================================
  // The private `fetch<T>` helper hard-codes the `/meta` prefix, so these
  // call a small parallel helper that hits `/visual-patterns/*` while still
  // riding the shared requestCache + inflight map so `clearMetaAdsCache()`
  // wipes them too.

  private async fetchVisualPatterns<T>(
    path: string,
    params: Record<string, string | number | undefined>,
    useCache: boolean = true,
  ): Promise<T> {
    const search = new URLSearchParams()
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== null && v !== '') {
        search.append(k, String(v))
      }
    }
    const qs = search.toString()
    const cacheKey = getCacheKey(`/visual-patterns${path}`, params)
    if (useCache) {
      const cached = getFromCache<T>(cacheKey)
      if (cached) return cached
      const pending = inflight.get(cacheKey)
      if (pending) return pending as Promise<T>
    }
    const url = `${this.baseUrl}/visual-patterns${path}${qs ? '?' + qs : ''}`
    const promise = (async () => {
      const response = await apiFetch(url, {
        method: 'GET',
        headers: {
          Authorization: this.getAuthHeader(),
          'Content-Type': 'application/json',
        },
      })
      if (!response.ok) {
        throw new Error(`Failed to fetch ${path}: ${response.statusText}`)
      }
      const data = (await response.json()) as T
      if (useCache) {
        setInCache(cacheKey, data)
        pruneCache()
      }
      return data
    })()
    if (useCache) {
      inflight.set(cacheKey, promise)
      promise.finally(() => {
        if (inflight.get(cacheKey) === promise) inflight.delete(cacheKey)
      })
    }
    return promise
  }

  async getAccountGrades(
    accountId: string,
    options: { days?: number; min_grade?: AdGradeLetter } = {},
  ): Promise<AdGradeRow[]> {
    return this.fetchVisualPatterns<AdGradeRow[]>('/account-grades', {
      account_id: stripActPrefix(accountId),
      days: options.days,
      min_grade: options.min_grade,
    })
  }

  async getAdGradeDetail(adId: string, accountId: string): Promise<AdGradeDetail> {
    return this.fetchVisualPatterns<AdGradeDetail>(
      `/ad-grade-detail/${encodeURIComponent(adId)}`,
      { account_id: stripActPrefix(accountId) },
    )
  }
}

export const metaAdsApi = new MetaAdsApiService()
