/**
 * CRM API service
 */
import { API_URL } from '../config'
import { authApi } from './authApi'

const API_BASE_URL = API_URL

// Types
export interface LeadListItem {
  id: number
  lead_id: string
  gclid: string | null
  campaign_id: number | null
  campaign_name: string | null
  ad_group_name: string | null
  status: string | null
  lead_source: string | null
  vob_verified: boolean
  admitted: boolean
  lead_created_at: string | null
  last_contacted_at: string | null
}

export interface LeadsListResponse {
  leads: LeadListItem[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export interface LeadsFilters {
  page?: number
  page_size?: number
  search?: string
  status?: string
  vob_verified?: boolean
  admitted?: boolean
  lead_source?: string
  campaign_id?: number
  sort_by?: string
  sort_order?: 'asc' | 'desc'
  date_from?: string
  date_to?: string
}

export interface LeadDetail {
  id: number
  lead_id: string
  gclid: string | null
  campaign_id: number | null
  campaign_name: string | null
  ad_group_id: number | null
  ad_group_name: string | null
  status: string | null
  lead_source: string | null
  vob_verified: boolean
  vob_verified_at: string | null
  admitted: boolean
  admitted_at: string | null
  admission_date: string | null
  rate: number | null
  lead_created_at: string | null
  last_contacted_at: string | null
  notes: string | null
}

export interface CallRecord {
  call_id: number
  gclid: string | null
  caller_phone: string | null
  call_datetime: string | null
  call_duration_seconds: number | null
  transcript: string | null
  call_outcome: string | null
  caller_age: number | null
  caller_gender: string | null
  city: string | null
  state: string | null
  zip_code: string | null
  campaign_id: number | null
  ad_group_id: number | null
  keyword: string | null
  landing_page_url: string | null
}

export interface CallsFilters {
  page?: number
  page_size?: number
  call_outcome?: string
  caller_state?: string
  sort_by?: string
  sort_order?: 'asc' | 'desc'
}

export interface CallsListResponse {
  calls: CallRecord[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export interface CRMAnalytics {
  total_leads: number
  vob_verified_count: number
  admitted_count: number
  vob_rate: number
  admission_rate: number
  conversion_rate: number
  recent_activity_count: number
  leads_by_status: Record<string, number>
  leads_by_source: Record<string, number>
}

export interface ConversionFunnel {
  stage: string
  count: number
  conversion_rate: number
}

export interface CampaignROI {
  campaign_id: number
  campaign_name: string
  total_leads: number
  vob_verified: number
  admitted: number
  vob_rate: number
  admission_rate: number
}

export interface CallDurationByCampaign {
  campaign_id: number
  campaign_name: string
  avg_duration_seconds: number
  total_calls: number
}

export interface CallAnswerRateByHour {
  hour: number
  total_calls: number
  answered_calls: number
  answer_rate: number
}

export interface CallDurationAdmissionCorrelation {
  duration_bucket: string
  total_calls: number
  admitted_count: number
  admission_rate: number
  avg_duration_seconds: number
}

export interface CallAnalytics {
  duration_by_campaign: CallDurationByCampaign[]
  answer_rate_by_hour: CallAnswerRateByHour[]
  duration_admission_correlation: CallDurationAdmissionCorrelation[]
}

export interface StateAnalytics {
  state: string
  state_name: string
  total_calls: number
  answered_calls: number
  answer_rate: number
  avg_duration_seconds: number
  total_leads: number
  admitted_count: number
  admission_rate: number
}

export interface CityAnalytics {
  state: string
  city: string
  total_calls: number
  answered_calls: number
  avg_duration_seconds: number
}

export interface GeographicAnalytics {
  states: StateAnalytics[]
  top_cities: CityAnalytics[]
  total_states: number
  total_cities: number
}

export interface LeadUpdateRequest {
  status?: string
  vob_verified?: boolean
  admitted?: boolean
  vob_status?: string
  rate?: number
  notes?: string
}

class CRMApiService {
  private baseUrl: string

  constructor() {
    this.baseUrl = `${API_BASE_URL}/crm`
  }

  private getHeaders(): HeadersInit {
    const token = authApi.getToken()
    return {
      'Content-Type': 'application/json',
      'Authorization': token ? `Bearer ${token}` : '',
    }
  }

  /**
   * Get paginated list of leads with filters
   */
  async getLeads(filters: LeadsFilters = {}): Promise<LeadsListResponse> {
    const params = new URLSearchParams()

    if (filters.page) params.append('page', filters.page.toString())
    if (filters.page_size) params.append('page_size', filters.page_size.toString())
    if (filters.search) params.append('search', filters.search)
    if (filters.status) params.append('status', filters.status)
    if (filters.vob_verified !== undefined) params.append('vob_verified', filters.vob_verified.toString())
    if (filters.admitted !== undefined) params.append('admitted', filters.admitted.toString())
    if (filters.lead_source) params.append('lead_source', filters.lead_source)
    if (filters.campaign_id) params.append('campaign_id', filters.campaign_id.toString())
    if (filters.sort_by) params.append('sort_by', filters.sort_by)
    if (filters.sort_order) params.append('sort_order', filters.sort_order)
    if (filters.date_from) params.append('date_from', filters.date_from)
    if (filters.date_to) params.append('date_to', filters.date_to)

    const response = await fetch(`${this.baseUrl}/leads?${params.toString()}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch leads')
    }

    return response.json()
  }

  /**
   * Get lead by ID
   */
  async getLeadById(leadId: number): Promise<LeadDetail> {
    const response = await fetch(`${this.baseUrl}/leads/${leadId}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch lead details')
    }

    return response.json()
  }

  /**
   * Update lead status and details
   */
  async updateLeadStatus(leadId: number, updateData: LeadUpdateRequest): Promise<LeadDetail> {
    const response = await fetch(`${this.baseUrl}/leads/${leadId}/status`, {
      method: 'PATCH',
      headers: this.getHeaders(),
      body: JSON.stringify(updateData),
    })

    if (!response.ok) {
      throw new Error('Failed to update lead')
    }

    return response.json()
  }

  /**
   * Get call history for a specific lead
   */
  async getLeadCalls(leadId: number): Promise<CallRecord[]> {
    const response = await fetch(`${this.baseUrl}/leads/${leadId}/calls`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch lead calls')
    }

    return response.json()
  }

  /**
   * Get paginated list of calls with filters
   */
  async getCalls(filters: CallsFilters = {}): Promise<CallsListResponse> {
    const params = new URLSearchParams()

    if (filters.page) params.append('page', filters.page.toString())
    if (filters.page_size) params.append('page_size', filters.page_size.toString())
    if (filters.call_outcome) params.append('call_outcome', filters.call_outcome)
    if (filters.caller_state) params.append('caller_state', filters.caller_state)
    if (filters.sort_by) params.append('sort_by', filters.sort_by)
    if (filters.sort_order) params.append('sort_order', filters.sort_order)

    const response = await fetch(`${this.baseUrl}/calls?${params.toString()}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch calls')
    }

    return response.json()
  }

  /**
   * Get call by ID with transcript
   */
  async getCallById(callId: number): Promise<CallRecord> {
    const response = await fetch(`${this.baseUrl}/calls/${callId}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch call details')
    }

    return response.json()
  }

  /**
   * Get CRM analytics overview
   */
  async getAnalytics(dateFrom?: string, dateTo?: string): Promise<CRMAnalytics> {
    const params = new URLSearchParams()
    if (dateFrom) params.append('date_from', dateFrom)
    if (dateTo) params.append('date_to', dateTo)

    const response = await fetch(`${this.baseUrl}/analytics/overview?${params.toString()}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch analytics')
    }

    return response.json()
  }

  /**
   * Get conversion funnel data
   */
  async getConversionFunnel(dateFrom?: string, dateTo?: string): Promise<ConversionFunnel[]> {
    const params = new URLSearchParams()
    if (dateFrom) params.append('date_from', dateFrom)
    if (dateTo) params.append('date_to', dateTo)

    const response = await fetch(`${this.baseUrl}/analytics/funnel?${params.toString()}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch conversion funnel')
    }

    return response.json()
  }

  /**
   * Get campaign ROI data
   */
  async getCampaignROI(dateFrom?: string, dateTo?: string): Promise<CampaignROI[]> {
    const params = new URLSearchParams()
    if (dateFrom) params.append('date_from', dateFrom)
    if (dateTo) params.append('date_to', dateTo)

    const response = await fetch(`${this.baseUrl}/analytics/campaigns?${params.toString()}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch campaign ROI')
    }

    return response.json()
  }

  /**
   * Get available lead statuses for filtering
   */
  async getLeadStatuses(): Promise<string[]> {
    const response = await fetch(`${this.baseUrl}/filters/statuses`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch lead statuses')
    }

    return response.json()
  }

  /**
   * Get available lead sources for filtering
   */
  async getLeadSources(): Promise<string[]> {
    const response = await fetch(`${this.baseUrl}/filters/sources`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch lead sources')
    }

    return response.json()
  }

  /**
   * Get available call outcomes for filtering
   */
  async getCallOutcomes(): Promise<string[]> {
    const response = await fetch(`${this.baseUrl}/filters/call-outcomes`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch call outcomes')
    }

    return response.json()
  }

  /**
   * Get call analytics (duration, answer rate, correlation)
   */
  async getCallAnalytics(dateFrom?: string, dateTo?: string): Promise<CallAnalytics> {
    const params = new URLSearchParams()
    if (dateFrom) params.append('date_from', dateFrom)
    if (dateTo) params.append('date_to', dateTo)

    const response = await fetch(`${this.baseUrl}/analytics/call-analytics?${params.toString()}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch call analytics')
    }

    return response.json()
  }

  /**
   * Get geographic analytics (state and city data)
   */
  async getGeographicAnalytics(dateFrom?: string, dateTo?: string): Promise<GeographicAnalytics> {
    const params = new URLSearchParams()
    if (dateFrom) params.append('date_from', dateFrom)
    if (dateTo) params.append('date_to', dateTo)

    const response = await fetch(`${this.baseUrl}/analytics/geographic?${params.toString()}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch geographic analytics')
    }

    return response.json()
  }
}

// Export singleton instance
export const crmApi = new CRMApiService()
