/**
 * SaaS Meta Ads API Service
 *
 * Mirrors the metaAdsApi.ts but uses the SaaS user's OAuth token
 * to fetch data from /saas/meta/* endpoints instead of system credentials.
 */
import { saasApi } from './saasApi'
import { API_URL } from '../config'

import type {
  MetaKPIResponse,
  MetaKPIData,
  ConversionFunnel,
  MetaCampaign,
  MetaAd,
  DemographicPerformance,
  AgeGenderHeatmap,
  DayOfWeekHeatmapRow,
  CTAPerformance,
  QualityRanking,
  ProblemAd,
  TimeSeriesPoint,
  ImagePerformance,
  MediaGalleryResponse,
  StatePerformance,
  CityPerformance,
  MetaAccount,
  MetaApiOptions,
  RadiusBandPerformance,
  DMAPerformance,
  CampaignPacingData
} from './metaAdsApi'
import { apiFetch } from './apiFetch'

// Re-export types from metaAdsApi for compatibility
export type {
  MetaKPIResponse,
  MetaKPIData,
  ConversionFunnel,
  MetaCampaign,
  MetaAd,
  DemographicPerformance,
  AgeGenderHeatmap,
  DayOfWeekHeatmapRow,
  CTAPerformance,
  QualityRanking,
  ProblemAd,
  TimeSeriesPoint,
  MediaGalleryImage,
  ImagePerformance,
  MediaGalleryResponse,
  StatePerformance,
  CityPerformance,
  MetaAccount,
  MetaApiOptions,
  RadiusBandPerformance,
  DMAPerformance,
  CampaignPacingData
} from './metaAdsApi'

// Video creative analysis response from /ai/analyze-video/{account_id}/{video_id}
export interface VideoPerformance {
  status: string
  video_id: string
  analyzed_at: string | null
  video_engagement: {
    hook_rate: number
    midpoint_rate: number
    completion_rate: number
    thruplay_rate: number
    avg_watch_seconds: number
    total_impressions: number
  }
  thumbnail_effectiveness: {
    stop_scroll_power: number
    curiosity_gap: number
    emotional_resonance: number
    clarity_of_promise: number
    overall_hook_score: number
    thumbnail_strengths: string[]
    thumbnail_weaknesses: string[]
    hook_rate_assessment: string
    recommendations: string[]
  }
  performance: {
    avg_cpl: number | null
    avg_ctr: number | null
    total_spend: number | null
    total_leads: number | null
    ads_using_video: number | null
  }
}

const SAAS_BASE_URL = `${API_URL}/saas/meta`

// ============================================================================
// Request Cache for Performance Optimization
// ============================================================================

interface CacheEntry<T> {
  data: T
  timestamp: number
}

const CACHE_TTL = 2 * 60 * 1000  // 2 minutes
const requestCache = new Map<string, CacheEntry<unknown>>()

function getCacheKey(endpoint: string, options: Record<string, unknown>): string {
  return `saas:${endpoint}:${JSON.stringify(options)}`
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
// SaaS Meta Ads API Service
// ============================================================================

class SaaSMetaAdsApiService {
  private getAuthHeader(): string {
    const token = saasApi.getToken()
    if (!token) {
      throw new Error('Not authenticated')
    }
    return `Bearer ${token}`
  }

  private buildParams(options: MetaApiOptions): URLSearchParams {
    const params = new URLSearchParams()
    if (options.days) params.append('days', options.days.toString())
    if (options.start_date) params.append('start_date', options.start_date)
    if (options.end_date) params.append('end_date', options.end_date)
    if (options.account_id) params.append('account_id', options.account_id)
    if (options.campaign_id) params.append('campaign_id', options.campaign_id)
    if (options.min_spend) params.append('min_spend', options.min_spend.toString())
    if (options.min_leads) params.append('min_leads', options.min_leads.toString())
    if (options.status) params.append('status', options.status)
    return params
  }

  private async fetch<T>(endpoint: string, options: MetaApiOptions = {}, useCache: boolean = true): Promise<T> {
    const params = this.buildParams(options)
    const url = `${SAAS_BASE_URL}${endpoint}${params.toString() ? '?' + params.toString() : ''}`

    // Check cache first
    const cacheKey = getCacheKey(endpoint, options as Record<string, unknown>)
    if (useCache) {
      const cached = getFromCache<T>(cacheKey)
      if (cached) {
        return cached
      }
    }

    const response = await apiFetch(url, {
      method: 'GET',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: `Failed to fetch ${endpoint}` }))
      throw new Error(error.detail || `Failed to fetch ${endpoint}: ${response.statusText}`)
    }

    const data = await response.json()

    // Cache the response
    if (useCache) {
      setInCache(cacheKey, data)
      pruneCache()
    }

    return data
  }

  // ============================================================================
  // Account Endpoints
  // ============================================================================

  /**
   * Get all available Meta ad accounts for the SaaS user
   * Note: SaaS users only see their own connected account(s)
   */
  async getAccounts(): Promise<MetaAccount[]> {
    // For SaaS users, they typically have one selected account
    // Return it in MetaAccount format
    try {
      const status = await saasApi.getMetaConnectionStatus()
      if (!status.connected || !status.account_selected || !status.account_id) {
        return []
      }

      return [{
        account_id: status.account_id,
        name: status.account_name || 'My Ad Account',
        campaign_count: 0,
        total_spend: 0,
        total_leads: 0
      }]
    } catch {
      return []
    }
  }

  // ============================================================================
  // Executive Summary Endpoints
  // ============================================================================

  async getKPIs(options: MetaApiOptions = {}): Promise<MetaKPIResponse> {
    const data = await this.fetch<{
      spend: number
      impressions: number
      clicks: number
      leads: number
      cpl: number
      ctr: number
      reach: number
      frequency: number
      prev_spend: number
      prev_impressions: number
      prev_clicks: number
      prev_leads: number
      prev_cpl: number
      prev_ctr: number
    }>('/kpis', options)

    const calcDelta = (curr: number, prev: number): number => {
      if (!prev) return 0
      return (curr - prev) / prev
    }

    const makeKPIData = (value: number, prev: number): MetaKPIData => ({
      value,
      delta: calcDelta(value, prev),
      trend: []
    })

    return {
      spend: makeKPIData(data.spend, data.prev_spend),
      leads: makeKPIData(data.leads, data.prev_leads),
      cpl: makeKPIData(data.cpl, data.prev_cpl),
      impressions: makeKPIData(data.impressions, data.prev_impressions),
      clicks: makeKPIData(data.clicks, data.prev_clicks),
      ctr: makeKPIData(data.ctr, data.prev_ctr),
      reach: makeKPIData(data.reach, 0),
      frequency: makeKPIData(data.frequency, 0),
    }
  }

  async getConversionFunnel(options: MetaApiOptions = {}): Promise<ConversionFunnel> {
    // Get from KPIs and construct funnel
    const kpis = await this.fetch<{
      spend: number
      impressions: number
      clicks: number
      leads: number
    }>('/kpis', options)

    return {
      impressions: kpis.impressions,
      clicks: kpis.clicks,
      landing_page_views: Math.round(kpis.clicks * 0.8),  // Estimate - needs backend support
      leads: kpis.leads,
      vob_verified: 0,  // Not available for SaaS
      admitted: 0  // Not available for SaaS
    }
  }

  async getTimeSeries(options: MetaApiOptions = {}): Promise<TimeSeriesPoint[]> {
    const data = await this.fetch<{ data: Array<{
      date: string
      spend: number
      leads: number
      cpl: number
    }> }>('/daily-breakdown', options)

    return data.data.map(d => ({
      date: d.date,
      leads: d.leads,
      cpl: d.cpl,
      spend: d.spend
    }))
  }

  async getTopCampaigns(options: MetaApiOptions = {}, limit: number = 5): Promise<MetaCampaign[]> {
    const campaigns = await this.getCampaigns(options)
    // Sort by leads and take top N
    return campaigns
      .sort((a, b) => b.leads - a.leads)
      .slice(0, limit)
  }

  // ============================================================================
  // Campaign & Ad Performance Endpoints
  // ============================================================================

  async getCampaigns(options: MetaApiOptions = {}): Promise<MetaCampaign[]> {
    const data = await this.fetch<Array<{
      campaign_id: string
      campaign_name: string
      status: string
      objective?: string
      spend: number
      impressions: number
      clicks: number
      leads: number
      cpl: number
      ctr: number
    }>>('/campaigns', options)

    return data.map(c => ({
      campaign_id: c.campaign_id,
      campaign_name: c.campaign_name,
      status: c.status,
      spend: c.spend,
      leads: c.leads,
      cpl: c.cpl,
      ctr: c.ctr,
      impressions: c.impressions,
      clicks: c.clicks
    }))
  }

  async getPacingData(accountId?: string): Promise<CampaignPacingData[]> {
    const params = new URLSearchParams()
    if (accountId) params.append('account_id', accountId)
    const url = `${SAAS_BASE_URL}/campaigns/pacing?${params.toString()}`
    const token = saasApi.getToken()
    const response = await apiFetch(url, {
      method: 'GET',
      headers: { 'Authorization': `Bearer ${token}`, 'Content-Type': 'application/json' },
    })
    if (!response.ok) throw new Error(`Failed to fetch pacing data: ${response.statusText}`)
    return await response.json()
  }

  async getTopAdsByLeads(options: MetaApiOptions = {}, _limit: number = 10): Promise<MetaAd[]> {
    const data = await this.fetch<Array<{
      ad_id: string
      ad_name: string
      campaign_name?: string
      spend: number
      leads: number
      cpl: number
      impressions: number
      clicks: number
      ctr: number
    }>>('/ads/top-by-leads', options)
    return data.map(d => ({
      ad_id: d.ad_id,
      ad_name: d.ad_name,
      campaign_name: d.campaign_name ?? '',
      spend: d.spend,
      leads: d.leads,
      cpl: d.cpl,
      ctr: d.ctr,
    }))
  }

  async getTopAdsByEfficiency(options: MetaApiOptions = {}, _limit: number = 10): Promise<MetaAd[]> {
    const data = await this.fetch<Array<{
      ad_id: string
      ad_name: string
      campaign_name?: string
      spend: number
      leads: number
      cpl: number
      impressions: number
      clicks: number
      ctr: number
    }>>('/ads/top-by-efficiency', options)
    return data.map(d => ({
      ad_id: d.ad_id,
      ad_name: d.ad_name,
      campaign_name: d.campaign_name ?? '',
      spend: d.spend,
      leads: d.leads,
      cpl: d.cpl,
      ctr: d.ctr,
    }))
  }

  async getProblemAds(_options: MetaApiOptions = {}): Promise<ProblemAd[]> {
    // Not yet implemented for SaaS
    return []
  }

  // ============================================================================
  // Audience Analysis Endpoints
  // ============================================================================

  async getPerformanceByAge(options: MetaApiOptions = {}): Promise<DemographicPerformance[]> {
    const data = await this.fetch<Array<{
      age: string; spend: number; leads: number; cpl: number; pct_total: number
    }>>('/demographics/age', options)
    return data.map(d => ({ segment: d.age, leads: d.leads, cpl: d.cpl, spend: d.spend, percentage: d.pct_total }))
  }

  async getPerformanceByGender(options: MetaApiOptions = {}): Promise<DemographicPerformance[]> {
    const data = await this.fetch<Array<{
      gender: string; spend: number; leads: number; cpl: number; pct_total: number
    }>>('/demographics/gender', options)
    return data.map(d => ({ segment: d.gender, leads: d.leads, cpl: d.cpl, spend: d.spend, percentage: d.pct_total }))
  }

  async getAgeGenderHeatmap(options: MetaApiOptions = {}): Promise<AgeGenderHeatmap[]> {
    const data = await this.fetch<Array<{
      age: string; gender: string; spend: number; leads: number; cpl: number
    }>>('/demographics/age-gender-heatmap', options)

    // Pivot flat age+gender rows into the {age_group, male_cpl, female_cpl} shape
    const byAge: Record<string, { male_cpl: number; female_cpl: number }> = {}
    for (const d of data) {
      if (!byAge[d.age]) byAge[d.age] = { male_cpl: 0, female_cpl: 0 }
      if (d.gender === 'male') byAge[d.age].male_cpl = d.cpl
      else if (d.gender === 'female') byAge[d.age].female_cpl = d.cpl
    }
    return Object.entries(byAge).map(([age_group, v]) => ({
      age_group,
      male_cpl: v.male_cpl,
      female_cpl: v.female_cpl,
    }))
  }

  async getDayOfWeekHeatmap(options: MetaApiOptions = {}): Promise<DayOfWeekHeatmapRow[]> {
    return this.fetch<DayOfWeekHeatmapRow[]>('/creative/day-of-week-heatmap', options)
  }

  async getPerformanceByInterest(_options: MetaApiOptions = {}): Promise<DemographicPerformance[]> {
    // Not available — Meta Pipeline does not sync interest breakdowns
    return []
  }

  async getPerformanceByLocation(_options: MetaApiOptions = {}): Promise<DemographicPerformance[]> {
    // Not available — no location breakdown table synced
    return []
  }

  async getStatePerformance(options: MetaApiOptions = {}): Promise<StatePerformance[]> {
    return this.fetch<StatePerformance[]>('/demographics/states', options)
  }

  async getCityPerformance(options: MetaApiOptions = {}): Promise<CityPerformance[]> {
    return this.fetch<CityPerformance[]>('/demographics/cities', options)
  }

  // ============================================================================
  // Creative Analysis Endpoints
  // ============================================================================

  async getPerformanceByCTA(_options: MetaApiOptions = {}): Promise<CTAPerformance[]> {
    // Not yet implemented for SaaS
    return []
  }

  async getQualityRankings(_options: MetaApiOptions = {}): Promise<QualityRanking[]> {
    // Not yet implemented for SaaS
    return []
  }

  async getMediaGallery(accountId: string, limit: number = 50): Promise<MediaGalleryResponse> {
    const data = await this.fetch<{
      account_id: string
      total_images: number
      images: Array<{
        image_hash: string | null
        video_id: string | null
        media_type: 'image' | 'video'
        account_id: string
        url: string
        name: string
        width: number | null
        height: number | null
        created_time: string | null
      }>
    }>(`/media/gallery/${accountId}?limit=${limit}`, {})
    return {
      account_id: data.account_id,
      total_images: data.total_images,
      images: data.images.map(img => ({
        image_hash: img.image_hash ?? '',
        video_id: img.video_id ?? undefined,
        media_type: img.media_type ?? 'image',
        url: img.url,
        size: 0,
        last_modified: img.created_time ?? '',
      })),
    }
  }

  async getImagePerformance(accountId: string, imageHash: string, days: number = 30): Promise<ImagePerformance> {
    const url = `${API_URL}/meta/image/performance/${accountId}/${imageHash}?days=${days}`
    const response = await apiFetch(url, {
      method: 'GET',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: `Failed to fetch image performance` }))
      throw new Error(error.detail || `Failed to fetch image performance: ${response.statusText}`)
    }
    return response.json()
  }

  async getVideoCreativeAnalysis(accountId: string, videoId: string, days: number = 90): Promise<VideoPerformance> {
    const url = `${API_URL}/ai/analyze-video/${accountId}/${videoId}?days=${days}`
    const response = await apiFetch(url, {
      method: 'GET',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: `Failed to fetch video analysis` }))
      throw new Error(error.detail || `Failed to fetch video analysis: ${response.statusText}`)
    }
    return response.json()
  }

  async getRadiusBandPerformance(options: MetaApiOptions = {}): Promise<RadiusBandPerformance[]> {
    return this.fetch<RadiusBandPerformance[]>('/demographics/cities-by-radius', options)
  }

  async getDMAPerformance(options: MetaApiOptions = {}): Promise<DMAPerformance[]> {
    return this.fetch<DMAPerformance[]>('/demographics/dma', options)
  }

  async getPerformanceByPlatform(options: MetaApiOptions = {}): Promise<DemographicPerformance[]> {
    const data = await this.fetch<Array<{
      platform: string; spend: number; leads: number; cpl: number; pct_total: number
    }>>('/demographics/platform', options)
    return data.map(d => ({ segment: d.platform, leads: d.leads, cpl: d.cpl, spend: d.spend, percentage: d.pct_total }))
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
}

export const saasMetaAdsApi = new SaaSMetaAdsApiService()
