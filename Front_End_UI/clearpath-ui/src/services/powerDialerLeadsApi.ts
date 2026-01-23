/**
 * Power Dialer Leads API service
 * Handles Meta Ads leads from Zapier webhook integration
 */
import { API_URL } from '../config'
import { authApi } from './authApi'

const API_BASE_URL = API_URL

// Types
export interface MetaLead {
  id: number
  meta_lead_id: string | null
  form_id: string | null
  ad_id: string | null
  adset_id: string | null
  campaign_id: string | null
  ad_name: string | null
  adset_name: string | null
  campaign_name: string | null
  form_name: string | null
  full_name: string | null
  phone_number: string
  state: string | null
  created_time: string | null
  platform: string | null
  facility_name: string | null
  dialer_status: string
  form_responses: Record<string, unknown> | null
  created_at: string
  updated_at: string
}

export interface MetaLeadsListResponse {
  leads: MetaLead[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export interface MetaLeadsFilters {
  page?: number
  page_size?: number
  search?: string
  dialer_status?: string
  state?: string
  campaign_id?: string
  date_from?: string
  date_to?: string
}

export interface MetaLeadsStats {
  total_leads: number
  leads_by_status: Record<string, number>
  leads_by_state: Record<string, number>
  leads_by_campaign: Record<string, number>
  recent_leads_count: number
}

class PowerDialerLeadsApiService {
  private baseUrl: string

  constructor() {
    this.baseUrl = `${API_BASE_URL}/power-dialer-leads`
  }

  private getHeaders(): HeadersInit {
    const token = authApi.getToken()
    return {
      'Content-Type': 'application/json',
      'Authorization': token ? `Bearer ${token}` : '',
    }
  }

  /**
   * Get paginated list of Meta Ads leads with filters
   */
  async getLeads(filters: MetaLeadsFilters = {}): Promise<MetaLeadsListResponse> {
    const params = new URLSearchParams()

    if (filters.page) params.append('page', filters.page.toString())
    if (filters.page_size) params.append('page_size', filters.page_size.toString())
    if (filters.search) params.append('search', filters.search)
    if (filters.dialer_status) params.append('dialer_status', filters.dialer_status)
    if (filters.state) params.append('state', filters.state)
    if (filters.campaign_id) params.append('campaign_id', filters.campaign_id)
    if (filters.date_from) params.append('date_from', filters.date_from)
    if (filters.date_to) params.append('date_to', filters.date_to)

    const response = await fetch(`${this.baseUrl}/?${params.toString()}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch Meta Ads leads')
    }

    const data = await response.json()

    // Handle both array and paginated response formats
    if (Array.isArray(data)) {
      return {
        leads: data,
        total: data.length,
        page: filters.page || 1,
        page_size: filters.page_size || 50,
        total_pages: 1
      }
    }

    return data
  }

  /**
   * Get Meta lead by ID
   */
  async getLeadById(leadId: number): Promise<MetaLead> {
    const response = await fetch(`${this.baseUrl}/${leadId}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch Meta lead details')
    }

    return response.json()
  }

  /**
   * Update Meta lead dialer status
   */
  async updateLeadStatus(leadId: number, dialerStatus: string): Promise<MetaLead> {
    const response = await fetch(`${this.baseUrl}/${leadId}/status`, {
      method: 'PATCH',
      headers: this.getHeaders(),
      body: JSON.stringify({ dialer_status: dialerStatus }),
    })

    if (!response.ok) {
      throw new Error('Failed to update Meta lead status')
    }

    return response.json()
  }

  /**
   * Get Meta leads statistics
   */
  async getStats(): Promise<MetaLeadsStats> {
    const response = await fetch(`${this.baseUrl}/stats`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch Meta leads stats')
    }

    return response.json()
  }

  /**
   * Get unique dialer statuses for filtering
   */
  getDialerStatuses(): string[] {
    return ['new', 'in_progress', 'attempted', 'connected', 'qualified', 'not_qualified', 'callback', 'do_not_call']
  }
}

// Export singleton instance
export const powerDialerLeadsApi = new PowerDialerLeadsApiService()
