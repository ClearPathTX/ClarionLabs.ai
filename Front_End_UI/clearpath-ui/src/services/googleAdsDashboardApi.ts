import { authApi } from './authApi'
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'
import { getEffectiveFacilityScope } from './currentFacility'

const API_KEY = import.meta.env.VITE_API_KEY

// ============================================================================
// Lightweight response cache (mirrors metaAdsApi)
// ============================================================================

interface CacheEntry<T> {
  data: T
  timestamp: number
}

const CACHE_TTL = 2 * 60 * 1000
const cache = new Map<string, CacheEntry<unknown>>()

function cacheKey(endpoint: string, opts: Record<string, unknown>): string {
  // Fold the effective facility scope into the key. The facility is sent as
  // the X-Facility-Id header (by apiFetch), not as a query option — so without
  // this, switching facilities would serve a stale cross-facility response
  // (Epic 12 cache-leak). The `${endpoint}:` prefix is preserved so
  // invalidateCachePrefix still matches all variants of an endpoint.
  return `${endpoint}:${getEffectiveFacilityScope()}:${JSON.stringify(opts)}`
}

function getFromCache<T>(key: string): T | null {
  const entry = cache.get(key)
  if (entry && Date.now() - entry.timestamp < CACHE_TTL) return entry.data as T
  if (entry) cache.delete(key)
  return null
}

function setInCache<T>(key: string, data: T): void {
  cache.set(key, { data, timestamp: Date.now() })
}

/** Invalidate every cache entry whose key starts with `endpointPrefix`.
 *  Used by mutation methods (dismiss/restore) so subsequent GETs re-fetch
 *  from the network instead of returning the now-stale list.
 *
 *  Cache keys are formatted `${endpoint}:${JSON.stringify(opts)}` so a
 *  prefix match catches all option variants of the same endpoint. */
function invalidateCachePrefix(endpointPrefix: string): void {
  for (const key of Array.from(cache.keys())) {
    if (key.startsWith(`${endpointPrefix}:`)) {
      cache.delete(key)
    }
  }
}

// ============================================================================
// Types (mirror app/routes/google_ads_dashboard_api.py pydantic models)
// ============================================================================

export interface KPIMetric {
  value: number
  delta: number
  prev_value: number
  // Epic 12 — benchmarks. Resolved band for tile coloring, or null/absent for
  // metrics with no baseline.
  band?: string | null
}

export interface GoogleAdsKPIs {
  spend: KPIMetric
  clicks: KPIMetric
  impressions: KPIMetric
  ctr: KPIMetric
  cpc: KPIMetric
  conversions: KPIMetric
  cost_per_conversion: KPIMetric
  roas: KPIMetric
}

export interface GoogleAdsAccount {
  customer_id: string
  campaign_count: number
  total_spend: number
}

export interface GoogleAdsCampaignOption {
  campaign_id: string
  campaign_name: string
  status?: string
  channel_type?: string
}

export interface GA4Status {
  connected: boolean
  property_ids: string[]
  last_sync: string | null
}

export interface TimeSeriesPoint {
  date: string
  spend: number
  clicks: number
  impressions: number
  conversions: number
  conversion_value: number
}

export interface FunnelStage {
  stage: string
  count: number
  conversion_rate: number
}

export interface ImpressionShareGauge {
  search_impression_share: number
  search_top_impression_share: number
  search_absolute_top_impression_share: number
  lost_is_budget_estimate: number
  lost_is_rank_estimate: number
}

export interface CampaignRow {
  campaign_id: string
  campaign_name: string
  status: string | null
  channel_type: string | null
  bidding_strategy: string | null
  budget_amount: number
  target_roas: number | null
  spend: number
  clicks: number
  impressions: number
  conversions: number
  cost_per_conversion: number
  roas: number
  ctr: number
  cpc: number
  optimization_score: number | null
  pacing_pct: number
  is_shared_budget: boolean
}

export interface AdGroupRow {
  ad_group_id: string
  ad_group_name: string
  campaign_id: string
  campaign_name: string
  status: string | null
  spend: number
  clicks: number
  impressions: number
  conversions: number
  cost_per_conversion: number
  ctr: number
}

export interface AdRow {
  ad_id: string
  ad_type: string | null
  ad_status: string | null
  ad_strength: string | null
  campaign_id: string | null
  campaign_name: string | null
  ad_group_id: string | null
  ad_group_name: string | null
  headline: string | null
  description_1: string | null
  description_2: string | null
  spend: number
  clicks: number
  impressions: number
  conversions: number
  cost_per_conversion: number
  ctr: number
  device: string | null
}

export interface KeywordRow {
  keyword_text: string
  match_type: string | null
  campaign_name: string | null
  ad_group_name: string | null
  quality_score: number | null
  clicks: number
  impressions: number
  cost: number
  conversions: number
  cost_per_conversion: number
  ctr: number
  cpc: number
}

export interface SearchTermRow {
  search_term: string
  matched_keyword: string | null
  campaign_name: string | null
  impressions: number
  clicks: number
  cost: number
  conversions: number
  cost_per_conversion: number
  ctr: number
  is_wasted: boolean
  ad_network_type: string | null
}

export interface ConversionActionRow {
  conversion_action_id: string
  conversion_action_name: string
  category: string | null
  action_type: string | null
  primary_for_goal: boolean
  all_conversions: number
  all_conversions_value: number
}

export interface QualityScoreBucket {
  quality_score: number
  keyword_count: number
}

export interface AdStrengthBucket {
  ad_strength: string
  ad_count: number
}

export interface MatchTypeRow {
  match_type: string
  spend: number
  clicks: number
  impressions: number
  conversions: number
  cost_per_conversion: number
  ctr: number
}

export interface LandingPageRow {
  landing_page: string
  sessions: number
  active_users: number
  engaged_sessions: number
  bounce_rate: number
  avg_session_duration: number
  conversions: number
}

export interface GA4GeoRow {
  state: string
  sessions: number
  conversions: number
}

export interface ScrollDepthRow {
  page_path: string
  percent_scrolled: number
  event_count: number
}

export interface HourlyRow {
  hour: number
  day_of_week: string | null
  sessions: number
  conversions: number
}

export interface SiteSearchRow {
  search_term: string
  event_count: number
  users: number
}

export interface GA4Envelope<T> {
  ga4_connected: boolean
  data: T[]
}

export interface LostBudgetRow {
  campaign_id: string
  campaign_name: string
  spend: number
  current_conversions: number
  current_revenue: number
  avg_impression_share: number
  lost_clicks_estimate: number
  lost_conversions_estimate: number
  lost_revenue_estimate: number
}

export interface ChannelValueRow {
  channel_type: string
  spend: number
  conversions: number
  conversion_value: number
  roas: number
}

export interface TriggeringSearchTermRow {
  search_term: string
  campaign_name: string | null
  ad_network_type: string | null
  impressions: number
  clicks: number
  cost: number
  conversions: number
  cost_per_conversion: number
  ctr: number
}

export interface MatchedKeywordRow {
  keyword_text: string
  match_type: string | null
  keyword_criterion_id: string | null
  campaign_name: string | null
  ad_group_name: string | null
  impressions: number
  clicks: number
  cost: number
  conversions: number
}

export interface ConversionActionTrendPoint {
  date: string
  conversions: number
  conversion_value: number
}

export interface ConversionActionMeta {
  conversion_action_id: string
  conversion_action_name: string
  category: string | null
  action_type: string | null
  origin: string | null
  primary_for_goal: boolean
  counting_type: string | null
  attribution_model: string | null
}

export interface ConversionActionDetailResponse {
  meta: ConversionActionMeta
  trend: ConversionActionTrendPoint[]
}

export interface ConversionActionByCampaignRow {
  campaign_id: string
  campaign_name: string | null
  conversions: number
  conversion_value: number
}

export interface LandingPageTrendPoint {
  date: string
  sessions: number
  active_users: number
  engaged_sessions: number
  bounce_rate: number
  avg_session_duration: number
  conversions: number
}

export interface LandingPageScrollBucket {
  percent_scrolled: number
  event_count: number
}

export interface LandingPageHourlyPoint {
  hour: number
  sessions: number
  conversions: number
}

export interface LandingPageDetailResponse {
  ga4_connected: boolean
  trend: LandingPageTrendPoint[]
  scroll_buckets: LandingPageScrollBucket[]
  hourly: {
    data: LandingPageHourlyPoint[]
    landing_page_specific: boolean
  }
}

export interface LandingPageAttributionData {
  sessions: number
  avg_bounce_rate: number
  avg_engagement_rate: number
  avg_session_duration: number
  ga4_conversions: number
  total_leads: number
  vob_leads: number
  admits: number
  session_to_lead_rate: number
  lead_to_admit_rate: number
}

export interface LandingPageAttributionResponse {
  ga4_connected: boolean
  data: LandingPageAttributionData | null
}

export interface DayDeviceCell {
  day_of_week: string
  device: string | null
  impressions: number
  clicks: number
  cost: number
  conversions: number
}

export interface QualityScoreTrendPoint {
  date: string
  avg_quality_score: number
  keyword_count: number
}

export interface KeywordRecommendation {
  id: number
  search_term: string
  campaign_id: string
  campaign_name: string
  opportunity_score: number
  confidence: number
  conversions: number
  cost: number
  ctr: number
  cpa: number
  volume: number
  recommended_match_type: string | null
  estimated_monthly_impact: number
  status: string
  created_at: string
}

export interface NegativeKeywordRecommendation {
  id: number
  search_term: string
  campaign_id: string
  campaign_name: string
  risk_score: number
  confidence: number
  clicks: number
  cost: number
  conversions: number
  reason: string | null
  recommended_match_type: string | null
  estimated_monthly_savings: number
  status: string
  created_at: string
}

export interface GoogleAdsApiOptions {
  days?: number
  start_date?: string
  end_date?: string
  customer_id?: string | number
  campaign_id?: string | number
  ad_group_id?: string | number
  ad_id?: string | number
  limit?: number
}

export interface AdDeviceRow {
  device: string | null
  spend: number
  clicks: number
  impressions: number
  conversions: number
}

export interface AdDetail {
  ad_id: string
  ad_type: string | null
  ad_status: string | null
  ad_strength: string | null
  campaign_id: string
  campaign_name: string | null
  ad_group_id: string
  ad_group_name: string | null
  headline: string | null
  description_1: string | null
  description_2: string | null
  spend: number
  clicks: number
  impressions: number
  conversions: number
  conversion_value: number
  ctr: number
  cpc: number
  cost_per_conversion: number
  roas: number
  devices: AdDeviceRow[]
}

// ============================================================================
// Service
// ============================================================================

class GoogleAdsDashboardApiService {
  private baseUrl: string
  private apiKey: string

  constructor() {
    this.baseUrl = API_URL
    this.apiKey = API_KEY
  }

  private authHeader(): string {
    const token = authApi.getToken()
    if (token && !token.startsWith('mock-')) return `Bearer ${token}`
    if (!this.apiKey) throw new Error('API key not configured')
    return `Bearer ${this.apiKey}`
  }

  private buildParams(options: GoogleAdsApiOptions): URLSearchParams {
    const p = new URLSearchParams()
    if (options.days !== undefined) p.append('days', String(options.days))
    if (options.start_date) p.append('start_date', options.start_date)
    if (options.end_date) p.append('end_date', options.end_date)
    if (options.customer_id !== undefined && options.customer_id !== null && options.customer_id !== '')
      p.append('customer_id', String(options.customer_id))
    if (options.campaign_id !== undefined && options.campaign_id !== null && options.campaign_id !== '')
      p.append('campaign_id', String(options.campaign_id))
    if (options.ad_group_id !== undefined && options.ad_group_id !== null && options.ad_group_id !== '')
      p.append('ad_group_id', String(options.ad_group_id))
    if (options.ad_id !== undefined && options.ad_id !== null && options.ad_id !== '')
      p.append('ad_id', String(options.ad_id))
    if (options.limit !== undefined) p.append('limit', String(options.limit))
    return p
  }

  private async fetch<T>(endpoint: string, options: GoogleAdsApiOptions = {}, useCache = true): Promise<T> {
    return this.fetchWithExtras<T>(endpoint, options, undefined, useCache)
  }

  /** Same caching path as fetch(), but allows extra query params not in
   * GoogleAdsApiOptions (status filters, network, search-term values, etc.).
   * The extras participate in the cache key so different combinations
   * cache independently. Path interpolation can be done by the caller via
   * `endpoint` (e.g. `/conversion-actions/${id}/detail`). */
  private async fetchWithExtras<T>(
    endpoint: string,
    options: GoogleAdsApiOptions = {},
    extras?: Record<string, string | number | boolean | undefined>,
    useCache = true,
  ): Promise<T> {
    const params = this.buildParams(options)
    if (extras) {
      for (const [k, v] of Object.entries(extras)) {
        if (v === undefined || v === null || v === '') continue
        params.append(k, String(v))
      }
    }
    const url = `${this.baseUrl}/google-ads-dashboard${endpoint}${params.toString() ? '?' + params.toString() : ''}`
    const key = cacheKey(endpoint, { ...options, ...(extras ?? {}) } as Record<string, unknown>)
    if (useCache) {
      const cached = getFromCache<T>(key)
      if (cached) return cached
    }
    const res = await apiFetch(url, {
      method: 'GET',
      headers: { Authorization: this.authHeader(), 'Content-Type': 'application/json' },
    })
    if (!res.ok) throw new Error(`Failed to fetch ${endpoint}: ${res.statusText}`)
    const data = await res.json()
    if (useCache) setInCache(key, data)
    return data
  }

  // ---- Accounts & filters ----
  getAccounts(): Promise<GoogleAdsAccount[]> {
    return this.fetch('/accounts')
  }
  getCampaigns(options: GoogleAdsApiOptions = {}): Promise<GoogleAdsCampaignOption[]> {
    return this.fetch('/campaigns', options)
  }
  getGA4Status(): Promise<GA4Status> {
    return this.fetch('/ga4-status', {}, false)
  }

  // ---- Exec Summary ----
  getKPIs(options: GoogleAdsApiOptions = {}): Promise<GoogleAdsKPIs> {
    return this.fetch('/kpis', options)
  }
  getTimeSeries(options: GoogleAdsApiOptions = {}): Promise<TimeSeriesPoint[]> {
    return this.fetch('/time-series', options)
  }
  getFunnel(options: GoogleAdsApiOptions = {}): Promise<FunnelStage[]> {
    return this.fetch('/funnel', options)
  }
  getImpressionShare(options: GoogleAdsApiOptions = {}): Promise<ImpressionShareGauge> {
    return this.fetch('/impression-share', options)
  }
  getOptimizationScore(options: GoogleAdsApiOptions = {}): Promise<{ optimization_score: number; campaign_count: number }> {
    return this.fetch('/optimization-score', options)
  }
  getTopCampaigns(options: GoogleAdsApiOptions = {}): Promise<CampaignRow[]> {
    return this.fetch('/top-campaigns', options)
  }

  // ---- Campaigns / Ad Groups / Ads ----
  getCampaignsTable(options: GoogleAdsApiOptions = {}): Promise<CampaignRow[]> {
    return this.fetch('/campaigns-table', options)
  }
  getAdGroups(options: GoogleAdsApiOptions = {}): Promise<AdGroupRow[]> {
    return this.fetch('/ad-groups', options)
  }
  getAds(options: GoogleAdsApiOptions = {}, problemOnly = false): Promise<AdRow[]> {
    return this.fetchWithExtras('/ads', options, { problem_only: problemOnly ? 'true' : undefined })
  }
  getAdStrengthDistribution(options: GoogleAdsApiOptions = {}): Promise<AdStrengthBucket[]> {
    return this.fetch('/ad-strength-distribution', options)
  }
  getAdDetail(adId: string | number, options: GoogleAdsApiOptions = {}): Promise<AdDetail> {
    return this.fetchWithExtras(`/ads/${adId}/detail`, options)
  }

  // ---- Keywords / Search Terms ----
  getKeywords(options: GoogleAdsApiOptions = {}): Promise<KeywordRow[]> {
    return this.fetch('/keywords', options)
  }
  getQualityScoreDistribution(options: GoogleAdsApiOptions = {}): Promise<QualityScoreBucket[]> {
    return this.fetch('/quality-score-distribution', options)
  }
  getSearchTerms(options: GoogleAdsApiOptions = {}, network = 'SEARCH', wastedThreshold = 20): Promise<SearchTermRow[]> {
    return this.fetchWithExtras('/search-terms', options, {
      network,
      wasted_threshold: wastedThreshold,
    })
  }
  getSearchTermsConverting(options: GoogleAdsApiOptions = {}): Promise<SearchTermRow[]> {
    return this.fetch('/search-terms-converting', options)
  }
  getMatchTypePerformance(options: GoogleAdsApiOptions = {}): Promise<MatchTypeRow[]> {
    return this.fetch('/match-type-performance', options)
  }

  // ---- Conversions ----
  getConversionActions(options: GoogleAdsApiOptions = {}): Promise<ConversionActionRow[]> {
    return this.fetch('/conversion-actions', options)
  }
  getConversionValueByChannel(options: GoogleAdsApiOptions = {}): Promise<ChannelValueRow[]> {
    return this.fetch('/conversion-value-by-channel', options)
  }
  getLostBudgetEstimator(options: GoogleAdsApiOptions = {}): Promise<LostBudgetRow[]> {
    return this.fetch('/lost-budget-estimator', options)
  }

  // ---- GA4 ----
  getGA4LandingPages(options: GoogleAdsApiOptions = {}): Promise<GA4Envelope<LandingPageRow>> {
    return this.fetch('/ga4/landing-pages', options)
  }
  getGA4Geo(options: GoogleAdsApiOptions = {}): Promise<GA4Envelope<GA4GeoRow>> {
    return this.fetch('/ga4/geo-sessions', options)
  }
  getGA4ScrollDepth(options: GoogleAdsApiOptions = {}): Promise<GA4Envelope<ScrollDepthRow>> {
    return this.fetch('/ga4/scroll-depth', options)
  }
  getGA4Hourly(options: GoogleAdsApiOptions = {}): Promise<GA4Envelope<HourlyRow>> {
    return this.fetch('/ga4/hourly', options)
  }
  getGA4SiteSearch(options: GoogleAdsApiOptions = {}): Promise<GA4Envelope<SiteSearchRow>> {
    return this.fetch('/ga4/site-search', options)
  }
  getGA4SessionsVsClicks(options: GoogleAdsApiOptions = {}): Promise<GA4Envelope<{ date: string; google_ads_clicks: number; ga4_sessions: number; match_rate: number }>> {
    return this.fetch('/ga4/sessions-vs-clicks', options)
  }

  // ---- Drill-down (V2) ----
  getDayDeviceBreakdown(options: GoogleAdsApiOptions = {}): Promise<DayDeviceCell[]> {
    return this.fetch('/day-device-breakdown', options)
  }
  getQualityScoreTrend(options: GoogleAdsApiOptions = {}): Promise<QualityScoreTrendPoint[]> {
    return this.fetch('/keywords/quality-score-trend', options)
  }
  getSearchTermRecommendations(options: GoogleAdsApiOptions = {}, status = 'pending'): Promise<KeywordRecommendation[]> {
    return this.fetchWithExtras('/search-term-recommendations', options, { status })
  }
  getSearchTermNegativeRecommendations(options: GoogleAdsApiOptions = {}, status = 'pending'): Promise<NegativeKeywordRecommendation[]> {
    return this.fetchWithExtras('/search-term-recommendations/negatives', options, { status })
  }

  // ---- Drill detail (Phase 2) ----
  getKeywordTriggeringSearchTerms(
    options: GoogleAdsApiOptions = {},
    keywordText: string,
    matchType?: string,
  ): Promise<TriggeringSearchTermRow[]> {
    return this.fetchWithExtras('/keywords/triggering-search-terms', options, {
      keyword_text: keywordText,
      match_type: matchType,
    })
  }

  getSearchTermMatchedKeywords(
    options: GoogleAdsApiOptions = {},
    searchTerm: string,
  ): Promise<MatchedKeywordRow[]> {
    return this.fetchWithExtras('/search-terms/matched-keywords', options, {
      search_term: searchTerm,
    })
  }

  getConversionActionDetail(
    actionId: string | number,
    options: GoogleAdsApiOptions = {},
  ): Promise<ConversionActionDetailResponse> {
    return this.fetchWithExtras(`/conversion-actions/${actionId}/detail`, options)
  }

  getConversionActionByCampaign(
    actionId: string | number,
    options: GoogleAdsApiOptions = {},
  ): Promise<ConversionActionByCampaignRow[]> {
    return this.fetchWithExtras(`/conversion-actions/${actionId}/by-campaign`, options)
  }

  getLandingPageDetail(
    options: GoogleAdsApiOptions = {},
    landingPage: string,
  ): Promise<LandingPageDetailResponse> {
    return this.fetchWithExtras('/ga4/landing-pages/detail', options, {
      landing_page: landingPage,
    })
  }

  getLandingPageAttribution(
    options: GoogleAdsApiOptions = {},
    landingPage: string,
  ): Promise<LandingPageAttributionResponse> {
    return this.fetchWithExtras('/ga4/landing-pages/attribution', options, {
      landing_page: landingPage,
    })
  }

  // ---- Exports ----
  exportCampaignsToCSV(rows: CampaignRow[], filename = 'google_ads_campaigns'): void {
    if (!rows.length) return
    const headers = ['Campaign ID', 'Name', 'Status', 'Channel', 'Bidding', 'Spend', 'Clicks', 'Impressions', 'CTR %', 'CPC', 'Conversions', 'Cost/Conv', 'ROAS']
    const csv = [
      headers.join(','),
      ...rows.map(r =>
        [
          r.campaign_id,
          `"${r.campaign_name}"`,
          r.status || '',
          r.channel_type || '',
          r.bidding_strategy || '',
          r.spend.toFixed(2),
          r.clicks,
          r.impressions,
          r.ctr.toFixed(2),
          r.cpc.toFixed(2),
          r.conversions.toFixed(2),
          r.cost_per_conversion.toFixed(2),
          r.roas.toFixed(2),
        ].join(',')
      ),
    ].join('\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${filename}.csv`
    link.click()
    window.URL.revokeObjectURL(url)
  }

  exportKeywordsToCSV(rows: KeywordRow[], filename = 'google_ads_keywords'): void {
    if (!rows.length) return
    const headers = ['Keyword', 'Match Type', 'Campaign', 'Ad Group', 'QS', 'Clicks', 'Impressions', 'Cost', 'CTR %', 'CPC', 'Conv', 'Cost/Conv']
    const csv = [
      headers.join(','),
      ...rows.map(r =>
        [
          `"${r.keyword_text}"`,
          r.match_type || '',
          `"${r.campaign_name || ''}"`,
          `"${r.ad_group_name || ''}"`,
          r.quality_score ?? '',
          r.clicks,
          r.impressions,
          r.cost.toFixed(2),
          r.ctr.toFixed(2),
          r.cpc.toFixed(2),
          r.conversions.toFixed(2),
          r.cost_per_conversion.toFixed(2),
        ].join(',')
      ),
    ].join('\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${filename}.csv`
    link.click()
    window.URL.revokeObjectURL(url)
  }

  // ---- Search-term recommendation lifecycle (dismiss / restore) ----
  // Mutates skip the cache and invalidate the matching GET cache entries
  // on success so a subsequent `getSearchTermRecommendations()` doesn't
  // return the now-stale list.

  private async patchRecStatus<T>(path: string): Promise<T> {
    const url = `${this.baseUrl}/google-ads-dashboard${path}`
    const res = await apiFetch(url, {
      method: 'PATCH',
      headers: { Authorization: this.authHeader(), 'Content-Type': 'application/json' },
    })
    if (!res.ok) throw new Error(`Failed to PATCH ${path}: ${res.statusText}`)
    return (await res.json()) as T
  }

  async dismissKeywordRec(id: number): Promise<KeywordRecommendation> {
    const row = await this.patchRecStatus<KeywordRecommendation>(
      `/search-term-recommendations/${id}/dismiss`,
    )
    invalidateCachePrefix('/search-term-recommendations')
    return row
  }

  async restoreKeywordRec(id: number): Promise<KeywordRecommendation> {
    const row = await this.patchRecStatus<KeywordRecommendation>(
      `/search-term-recommendations/${id}/restore`,
    )
    invalidateCachePrefix('/search-term-recommendations')
    return row
  }

  async dismissNegativeKeywordRec(id: number): Promise<NegativeKeywordRecommendation> {
    const row = await this.patchRecStatus<NegativeKeywordRecommendation>(
      `/search-term-recommendations/negatives/${id}/dismiss`,
    )
    invalidateCachePrefix('/search-term-recommendations/negatives')
    invalidateCachePrefix('/search-term-recommendations')
    return row
  }

  async restoreNegativeKeywordRec(id: number): Promise<NegativeKeywordRecommendation> {
    const row = await this.patchRecStatus<NegativeKeywordRecommendation>(
      `/search-term-recommendations/negatives/${id}/restore`,
    )
    invalidateCachePrefix('/search-term-recommendations/negatives')
    invalidateCachePrefix('/search-term-recommendations')
    return row
  }

  // ---- CSV exports for the recommendation tables ----
  // Mirror the pattern of exportSearchTermsToCSV below (Blob + link.click).

  exportKeywordRecsToCSV(
    rows: KeywordRecommendation[],
    filename = 'google_ads_keyword_recommendations',
  ): void {
    if (!rows.length) return
    const headers = [
      'Search Term', 'Campaign', 'Match', 'Opportunity Score', 'Confidence',
      'Conversions', 'Cost', 'CTR %', 'CPA', 'Volume', 'Est. Monthly Impact',
      'Status', 'Created',
    ]
    const csv = [
      headers.join(','),
      ...rows.map(r =>
        [
          `"${r.search_term}"`,
          `"${r.campaign_name || ''}"`,
          r.recommended_match_type || '',
          r.opportunity_score.toFixed(1),
          r.confidence.toFixed(2),
          r.conversions,
          r.cost.toFixed(2),
          (r.ctr * 100).toFixed(2),
          r.cpa.toFixed(2),
          r.volume,
          r.estimated_monthly_impact.toFixed(2),
          r.status,
          r.created_at,
        ].join(','),
      ),
    ].join('\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${filename}.csv`
    link.click()
    window.URL.revokeObjectURL(url)
  }

  exportNegativeRecsToCSV(
    rows: NegativeKeywordRecommendation[],
    filename = 'google_ads_negative_recommendations',
  ): void {
    if (!rows.length) return
    const headers = [
      'Search Term', 'Campaign', 'Reason', 'Match', 'Risk Score', 'Confidence',
      'Clicks', 'Cost', 'Conversions', 'Est. Monthly Savings', 'Status', 'Created',
    ]
    const csv = [
      headers.join(','),
      ...rows.map(r =>
        [
          `"${r.search_term}"`,
          `"${r.campaign_name || ''}"`,
          `"${r.reason || ''}"`,
          r.recommended_match_type || '',
          r.risk_score.toFixed(1),
          r.confidence.toFixed(2),
          r.clicks,
          r.cost.toFixed(2),
          r.conversions,
          r.estimated_monthly_savings.toFixed(2),
          r.status,
          r.created_at,
        ].join(','),
      ),
    ].join('\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${filename}.csv`
    link.click()
    window.URL.revokeObjectURL(url)
  }

  exportSearchTermsToCSV(rows: SearchTermRow[], filename = 'google_ads_search_terms'): void {
    if (!rows.length) return
    const headers = ['Search Term', 'Matched Keyword', 'Campaign', 'Network', 'Impressions', 'Clicks', 'Cost', 'Conversions', 'Cost/Conv', 'CTR %', 'Wasted']
    const csv = [
      headers.join(','),
      ...rows.map(r =>
        [
          `"${r.search_term}"`,
          `"${r.matched_keyword || ''}"`,
          `"${r.campaign_name || ''}"`,
          r.ad_network_type || '',
          r.impressions,
          r.clicks,
          r.cost.toFixed(2),
          r.conversions.toFixed(2),
          r.cost_per_conversion.toFixed(2),
          r.ctr.toFixed(2),
          r.is_wasted ? 'YES' : 'NO',
        ].join(',')
      ),
    ].join('\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${filename}.csv`
    link.click()
    window.URL.revokeObjectURL(url)
  }
}

export const googleAdsDashboardApi = new GoogleAdsDashboardApiService()
