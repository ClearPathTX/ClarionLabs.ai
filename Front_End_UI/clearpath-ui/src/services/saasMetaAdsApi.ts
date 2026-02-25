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
  DMAPerformance
} from './metaAdsApi'

// Re-export types from metaAdsApi for compatibility
export type {
  MetaKPIResponse,
  MetaKPIData,
  ConversionFunnel,
  MetaCampaign,
  MetaAd,
  DemographicPerformance,
  AgeGenderHeatmap,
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
  DMAPerformance
} from './metaAdsApi'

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

    const response = await fetch(url, {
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
    // The SaaS backend returns a simpler format, transform it
    const data = await this.fetch<{
      spend: number
      impressions: number
      clicks: number
      leads: number
      cpl: number
      ctr: number
      reach: number
      frequency: number
    }>('/kpis', options)

    // Transform to MetaKPIResponse format with delta and trend
    const makeKPIData = (value: number): MetaKPIData => ({
      value,
      delta: 0,  // No historical comparison yet
      trend: []
    })

    return {
      spend: makeKPIData(data.spend),
      leads: makeKPIData(data.leads),
      cpl: makeKPIData(data.cpl),
      impressions: makeKPIData(data.impressions),
      clicks: makeKPIData(data.clicks),
      ctr: makeKPIData(data.ctr),
      reach: makeKPIData(data.reach),
      frequency: makeKPIData(data.frequency)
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

  async getTopAdsByLeads(_options: MetaApiOptions = {}, _limit: number = 10): Promise<MetaAd[]> {
    // Not yet implemented for SaaS - needs ad-level data from Meta API
    return []
  }

  async getTopAdsByEfficiency(_options: MetaApiOptions = {}, _limit: number = 10): Promise<MetaAd[]> {
    // Not yet implemented for SaaS
    return []
  }

  async getProblemAds(_options: MetaApiOptions = {}): Promise<ProblemAd[]> {
    // Not yet implemented for SaaS
    return []
  }

  // ============================================================================
  // Audience Analysis Endpoints
  // ============================================================================

  async getPerformanceByAge(_options: MetaApiOptions = {}): Promise<DemographicPerformance[]> {
    // Not yet implemented for SaaS - needs demographic breakdowns from Meta API
    return []
  }

  async getPerformanceByGender(_options: MetaApiOptions = {}): Promise<DemographicPerformance[]> {
    // Not yet implemented for SaaS
    return []
  }

  async getAgeGenderHeatmap(_options: MetaApiOptions = {}): Promise<AgeGenderHeatmap[]> {
    // Not yet implemented for SaaS
    return []
  }

  async getPerformanceByInterest(_options: MetaApiOptions = {}): Promise<DemographicPerformance[]> {
    // Not yet implemented for SaaS
    return []
  }

  async getPerformanceByLocation(_options: MetaApiOptions = {}): Promise<DemographicPerformance[]> {
    // Not yet implemented for SaaS
    return []
  }

  async getStatePerformance(_options: MetaApiOptions = {}): Promise<StatePerformance[]> {
    // Not yet implemented for SaaS
    return []
  }

  async getCityPerformance(_options: MetaApiOptions = {}): Promise<CityPerformance[]> {
    // Not yet implemented for SaaS
    return []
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

  async getMediaGallery(_accountId: string, _limit: number = 50): Promise<MediaGalleryResponse> {
    // Not yet implemented for SaaS
    return {
      account_id: _accountId,
      total_images: 0,
      images: []
    }
  }

  async getImagePerformance(_accountId: string, _imageHash: string, _days: number = 30): Promise<ImagePerformance> {
    // Not yet implemented for SaaS
    throw new Error('Image performance not yet available for SaaS users')
  }

  async getRadiusBandPerformance(_options: MetaApiOptions = {}): Promise<RadiusBandPerformance[]> {
    return []
  }

  async getDMAPerformance(_options: MetaApiOptions = {}): Promise<DMAPerformance[]> {
    return []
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
