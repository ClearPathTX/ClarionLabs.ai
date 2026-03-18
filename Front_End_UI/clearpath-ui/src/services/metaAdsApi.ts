import { authApi } from './authApi'
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'

// API key must be provided via environment variable - no fallback to prevent accidental exposure
const API_KEY = import.meta.env.VITE_API_KEY
if (!API_KEY && import.meta.env.MODE === 'production') {
  console.error('VITE_API_KEY environment variable is not set in production!')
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

function getCacheKey(endpoint: string, options: Record<string, unknown>): string {
  return `${endpoint}:${JSON.stringify(options)}`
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
  campaign_name: string
  leads: number
  cpl: number
  spend: number
  ctr: number
  // Visual assets stored in S3
  thumbnail_url?: string
  preview_url?: string
  media_type?: 'image' | 'video' | 'carousel'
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

export interface MetaApiOptions {
  days?: number
  start_date?: string
  end_date?: string
  account_id?: string
  campaign_id?: string
  min_spend?: number
  min_leads?: number
  status?: 'active' | 'all'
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
    if (options.account_id) params.append('account_id', options.account_id)
    if (options.campaign_id) params.append('campaign_id', options.campaign_id)
    if (options.min_spend) params.append('min_spend', options.min_spend.toString())
    if (options.min_leads) params.append('min_leads', options.min_leads.toString())
    if (options.status) params.append('status', options.status)
    return params
  }

  private async fetch<T>(endpoint: string, options: MetaApiOptions = {}, useCache: boolean = true): Promise<T> {
    const params = this.buildParams(options)
    const url = `${this.baseUrl}/meta${endpoint}${params.toString() ? '?' + params.toString() : ''}`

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
      throw new Error(`Failed to fetch ${endpoint}: ${response.statusText}`)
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

  async getPacingData(accountId?: string): Promise<CampaignPacingData[]> {
    const params = new URLSearchParams()
    if (accountId) params.append('account_id', accountId)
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

  // Get ads with visual previews (images/videos from S3)
  async getAdsWithVisuals(options: MetaApiOptions = {}, limit: number = 20): Promise<MetaAd[]> {
    const params = this.buildParams(options)
    params.append('limit', limit.toString())
    params.append('include_visuals', 'true')
    const url = `${this.baseUrl}/meta/ads?${params.toString()}`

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
    const url = `${this.baseUrl}/meta/media/gallery/${accountId}?limit=${limit}`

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

export const metaAdsApi = new MetaAdsApiService()
