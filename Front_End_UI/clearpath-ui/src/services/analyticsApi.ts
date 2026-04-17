import type { CampaignDetailResponse } from '../types/campaign'
import { authApi } from './authApi'
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'

const API_KEY = import.meta.env.VITE_API_KEY || 'clearpath-ml-dev-key-2024'

export interface KPIData {
  value: number
  delta: number
  trend: number[]
}

export interface KPIResponse {
  conversions: KPIData
  impressions: KPIData
  clicks: KPIData
  ctr: KPIData
  cost_per_conversion: KPIData
  roas: KPIData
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

export interface LandingPageRow {
  landing_page_url: string
  display_url: string
  total_calls: number
  total_leads: number
  vob_count: number
  admissions_count: number
  call_to_lead_rate: number
  lead_to_vob_rate: number
  vob_to_admission_rate: number
  avg_talk_time_seconds: number | null
  top_search_term: string | null
  avg_lead_score: number | null
  est_cost: number | null
  est_cost_per_lead: number | null
}

// Admin Sync Monitor types
export interface OrgSyncOverview {
  organization_id: string
  organization_name: string
  meta_accounts_count: number
  google_accounts_count: number
  ga4_accounts_count: number
  salesforce_connected: boolean
  salesforce_healthy: boolean
  ctm_connected: boolean
  ctm_healthy: boolean
  active_jobs: number
  failing_accounts: number
  stale_accounts: number
  warning_accounts: number
  last_activity: string | null
  status: string
}

export interface SyncMonitorOverviewResponse {
  organizations: OrgSyncOverview[]
  total_active_jobs: number
  total_failing_accounts: number
  total_stale_accounts: number
  total_warning_accounts: number
}

export interface AccountHealthDetail {
  account_id: string
  account_name: string | null
  platform: string
  organization_id: string
  organization_name: string | null
  status: string
  consecutive_failures: number
  last_sync_at: string | null
  last_sync_error: string | null
  hours_since_sync: number | null
}

export interface ConnectionHealthResponse {
  total_accounts: number
  healthy: number
  warning: number
  stale: number
  failing: number
  inactive: number
  accounts: AccountHealthDetail[]
  checked_at: string
}

export interface AdminSyncJobSummary {
  id: string
  organization_id: string
  organization_name: string | null
  platform: string
  job_type: string
  account_id: string | null
  status: string
  started_at: string | null
  completed_at: string | null
  processed_items: number
  total_items: number | null
  failed_items: number
  error_message: string | null
  error_details: Record<string, any> | null
  progress_details: Record<string, any> | null
  date_start: string | null
  date_end: string | null
  retry_count: number
  max_retries: number
  worker_codebase: string | null
  created_at: string
  updated_at: string | null
}

export interface BeatTaskStatus {
  task_name: string
  schedule_display: string
  category: string
  last_run_at: string | null
  status: string
}

export interface WorkerStatusResponse {
  celery_workers: Record<string, { active: number; reserved: number }>
  worker_count: number
  total_active_tasks: number
  beat_tasks: BeatTaskStatus[]
  meta_sync_health: Record<string, any>
  checked_at: string
}

export interface AdminConnectedAccountStatus {
  id: string
  platform: string
  account_id: string
  account_name: string | null
  is_active: boolean
  sync_enabled: boolean
  last_sync_at: string | null
  last_sync_status: string | null
  last_sync_error: string | null
  historical_sync_status: string | null
  historical_sync_completed_at: string | null
  consecutive_failures: number
  connected_at: string | null
}

export interface AdminSyncMetrics {
  sync_success_rate_7d: number | null
  avg_sync_duration_seconds: number | null
  total_items_synced_24h: number
  total_items_synced_7d: number
  jobs_completed_24h: number
  jobs_failed_24h: number
  oldest_pending_job_minutes: number | null
  platform_breakdown: Record<string, { success_rate: number | null; avg_duration_seconds: number | null; items_synced_24h: number }>
}

export interface AdminOrgStatusResponse {
  organization_id: string
  organization_name: string
  connected_accounts: AdminConnectedAccountStatus[]
  recent_jobs: AdminSyncJobSummary[]
  active_jobs_count: number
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
    const response = await apiFetch(url, {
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
  /**
   * Get landing page performance aggregated from call tracking data
   */
  async getLandingPages(options: AnalyticsApiOptions = {}): Promise<LandingPageRow[]> {
    try {
      const params = new URLSearchParams()
      if (options.days) params.append('days', options.days.toString())
      if (options.campaign_ids && options.campaign_ids.length > 0) {
        params.append('campaign_ids', options.campaign_ids.join(','))
      }
      if (options.start_date) params.append('start_date', options.start_date)
      if (options.end_date) params.append('end_date', options.end_date)

      const url = `${this.baseUrl}/analytics/landing-pages${params.toString() ? '?' + params.toString() : ''}`
      const response = await this.fetchWithAuth(url)

      if (!response.ok) {
        throw new Error(`Failed to fetch landing pages: ${response.statusText}`)
      }

      return await response.json()
    } catch (error) {
      console.error('Error fetching landing pages:', error)
      throw error
    }
  }

  // ===========================================================================
  // Admin Sync Monitor (super admin only)
  // ===========================================================================

  async getSyncMonitorOverview(): Promise<SyncMonitorOverviewResponse> {
    const response = await apiFetch(`${this.baseUrl}/admin/sync-monitor/overview`, {
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })
    if (!response.ok) {
      throw new Error('Failed to fetch sync monitor overview')
    }
    return response.json()
  }

  async getSyncMonitorOrgStatus(orgId: string): Promise<AdminOrgStatusResponse> {
    const response = await apiFetch(`${this.baseUrl}/admin/sync-monitor/orgs/${orgId}/status`, {
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })
    if (!response.ok) {
      throw new Error('Failed to fetch org sync status')
    }
    return response.json()
  }

  async getSyncMonitorJobs(
    orgId?: string,
    platform?: string,
    status?: string,
    limit: number = 50
  ): Promise<AdminSyncJobSummary[]> {
    const params = new URLSearchParams()
    if (orgId) params.set('org_id', orgId)
    if (platform) params.set('platform', platform)
    if (status) params.set('status_filter', status)
    params.set('limit', String(limit))
    const response = await apiFetch(`${this.baseUrl}/admin/sync-monitor/jobs?${params}`, {
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })
    if (!response.ok) {
      throw new Error('Failed to fetch sync monitor jobs')
    }
    return response.json()
  }

  async getSyncMonitorMetrics(orgId?: string): Promise<AdminSyncMetrics> {
    const params = new URLSearchParams()
    if (orgId) params.set('org_id', orgId)
    const response = await apiFetch(`${this.baseUrl}/admin/sync-monitor/metrics?${params}`, {
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })
    if (!response.ok) {
      throw new Error('Failed to fetch sync monitor metrics')
    }
    return response.json()
  }

  async getSyncMonitorAccountHistory(
    orgId: string,
    accountId: string,
    limit: number = 20
  ): Promise<AdminSyncJobSummary[]> {
    const response = await apiFetch(
      `${this.baseUrl}/admin/sync-monitor/orgs/${orgId}/accounts/${accountId}/history?limit=${limit}`,
      {
        headers: {
          'Authorization': this.getAuthHeader(),
          'Content-Type': 'application/json',
        },
      }
    )
    if (!response.ok) {
      throw new Error('Failed to fetch account sync history')
    }
    return response.json()
  }

  async getConnectionHealth(): Promise<ConnectionHealthResponse> {
    const response = await apiFetch(`${this.baseUrl}/admin/sync-monitor/health`, {
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })
    if (!response.ok) {
      throw new Error('Failed to fetch connection health')
    }
    return response.json()
  }

  async getWorkerStatus(): Promise<WorkerStatusResponse> {
    const response = await apiFetch(`${this.baseUrl}/admin/sync-monitor/workers`, {
      headers: {
        'Authorization': this.getAuthHeader(),
        'Content-Type': 'application/json',
      },
    })
    if (!response.ok) {
      throw new Error('Failed to fetch worker status')
    }
    return response.json()
  }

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
