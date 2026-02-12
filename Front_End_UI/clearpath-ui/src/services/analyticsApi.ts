import type { CampaignDetailResponse } from '../types/campaign'
import { authApi } from './authApi'
import { API_URL } from '../config'

const API_KEY = import.meta.env.VITE_API_KEY || 'clearpath-ml-dev-key-2024'

export interface KPIData {
  value: number
  delta: number
  trend: number[]
}

export interface KPIResponse {
  leads: KPIData
  vob: KPIData
  admissions: KPIData
  cost_per_conversion: KPIData
  roas: KPIData
  click_to_lead_rate: KPIData
}

export interface CampaignSummary {
  campaign_id: number
  campaign_name: string
  status: string
  impressions: number
  clicks: number
  ctr: number
  cost: number
  conversions: number
  cost_per_conversion: number
  conversion_rate: number
  roas: number
}

export interface TimeSeriesPoint {
  date: string
  clicks: number
  cost: number
  conversions: number
  impressions: number
}

export interface Facility {
  name: string
  campaign_ids: number[]
}

export interface AnalyticsApiOptions {
  days?: number
  campaign_ids?: number[]
  start_date?: string
  end_date?: string
}

class AnalyticsApiService {
  private baseUrl: string
  private apiKey: string

  constructor() {
    this.baseUrl = API_URL
    this.apiKey = API_KEY
  }

  /**
   * Get authorization header (JWT token if authenticated, otherwise API key)
   */
  private getAuthHeader(): string {
    const token = authApi.getToken()
    // Use token only if it's a real JWT (not a mock token)
    if (token && !token.startsWith('mock-')) {
      return `Bearer ${token}`
    }
    // Fall back to API key for mock tokens or when not authenticated
    return `Bearer ${this.apiKey}`
  }

  /**
   * Fetch with automatic 401 handling — clears auth and redirects to login on expired/invalid token.
   */
  private async fetchWithAuth(url: string): Promise<Response> {
    const response = await fetch(url, {
      method: 'GET',
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })

    if (response.status === 401) {
      authApi.logout()
      window.location.href = '/login'
      throw new Error('Session expired. Please log in again.')
    }

    return response
  }

  /**
   * Get list of facilities/customers
   */
  async getFacilities(): Promise<Facility[]> {
    try {
      const response = await this.fetchWithAuth(`${this.baseUrl}/analytics/facilities`)

      if (!response.ok) {
        throw new Error(`Failed to fetch facilities: ${response.statusText}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Error fetching facilities:', error)
      throw error
    }
  }

  /**
   * Get KPI metrics with trends
   */
  async getKPIs(options: AnalyticsApiOptions = {}): Promise<KPIResponse> {
    try {
      const params = new URLSearchParams()

      if (options.days) {
        params.append('days', options.days.toString())
      }

      if (options.campaign_ids && options.campaign_ids.length > 0) {
        params.append('campaign_ids', options.campaign_ids.join(','))
      }

      if (options.start_date) {
        params.append('start_date', options.start_date)
      }

      if (options.end_date) {
        params.append('end_date', options.end_date)
      }

      const url = `${this.baseUrl}/analytics/kpis${params.toString() ? '?' + params.toString() : ''}`
      const response = await this.fetchWithAuth(url)

      if (!response.ok) {
        throw new Error(`Failed to fetch KPIs: ${response.statusText}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Error fetching KPIs:', error)
      throw error
    }
  }

  /**
   * Get campaign performance summaries
   */
  async getCampaigns(options: AnalyticsApiOptions = {}): Promise<CampaignSummary[]> {
    try {
      const params = new URLSearchParams()

      if (options.days) {
        params.append('days', options.days.toString())
      }

      if (options.campaign_ids && options.campaign_ids.length > 0) {
        params.append('campaign_ids', options.campaign_ids.join(','))
      }

      if (options.start_date) {
        params.append('start_date', options.start_date)
      }

      if (options.end_date) {
        params.append('end_date', options.end_date)
      }

      const url = `${this.baseUrl}/analytics/campaigns${params.toString() ? '?' + params.toString() : ''}`
      const response = await this.fetchWithAuth(url)

      if (!response.ok) {
        throw new Error(`Failed to fetch campaigns: ${response.statusText}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Error fetching campaigns:', error)
      throw error
    }
  }

  /**
   * Get time series data for charts
   */
  async getTimeSeries(options: AnalyticsApiOptions = {}): Promise<TimeSeriesPoint[]> {
    try {
      const params = new URLSearchParams()

      if (options.days) {
        params.append('days', options.days.toString())
      }

      if (options.campaign_ids && options.campaign_ids.length > 0) {
        params.append('campaign_ids', options.campaign_ids.join(','))
      }

      if (options.start_date) {
        params.append('start_date', options.start_date)
      }

      if (options.end_date) {
        params.append('end_date', options.end_date)
      }

      const url = `${this.baseUrl}/analytics/timeseries${params.toString() ? '?' + params.toString() : ''}`
      const response = await this.fetchWithAuth(url)

      if (!response.ok) {
        throw new Error(`Failed to fetch time series: ${response.statusText}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Error fetching time series:', error)
      throw error
    }
  }

  /**
   * Get detailed campaign analysis
   */
  async getCampaignDetails(
    campaignId: number,
    days: number = 30
  ): Promise<CampaignDetailResponse> {
    try {
      const params = new URLSearchParams()
      params.append('days', days.toString())

      const url = `${this.baseUrl}/analytics/campaigns/${campaignId}/details?${params.toString()}`
      const response = await this.fetchWithAuth(url)

      if (!response.ok) {
        if (response.status === 404) {
          throw new Error(`Campaign ${campaignId} not found`)
        }
        throw new Error(`Failed to fetch campaign details: ${response.statusText}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Error fetching campaign details:', error)
      throw error
    }
  }

  /**
   * Export campaigns to CSV
   */
  exportCampaignsToCSV(campaigns: CampaignSummary[], filename: string = 'campaigns'): void {
    if (!campaigns || campaigns.length === 0) {
      console.warn('No campaigns to export')
      return
    }

    const headers = [
      'Campaign ID',
      'Campaign Name',
      'Status',
      'Impressions',
      'Clicks',
      'CTR',
      'Cost',
      'Conversions',
      'Cost/Conversion',
      'Conversion Rate',
      'ROAS'
    ]

    const csvRows = [
      headers.join(','),
      ...campaigns.map(campaign =>
        [
          campaign.campaign_id,
          `"${campaign.campaign_name}"`,
          campaign.status,
          campaign.impressions,
          campaign.clicks,
          campaign.ctr.toFixed(4),
          campaign.cost.toFixed(2),
          campaign.conversions.toFixed(2),
          campaign.cost_per_conversion.toFixed(2),
          campaign.conversion_rate.toFixed(4),
          campaign.roas.toFixed(2)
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

export const analyticsApi = new AnalyticsApiService()
