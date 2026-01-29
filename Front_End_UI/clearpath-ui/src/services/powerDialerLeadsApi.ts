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

  // CRM Enhancement Fields
  status?: string | null
  lead_source?: string | null
  disposition?: string | null

  // Contact Information
  contact_name?: string | null
  contact_phone?: string | null
  contact_email?: string | null
  contact_address?: string | null
  contact_city?: string | null
  contact_state?: string | null
  contact_zip?: string | null

  // Patient Information
  patient_name?: string | null
  patient_dob?: string | null
  patient_gender?: string | null
  patient_age?: number | null
  caller_is_patient?: boolean | null

  // Emergency Contacts
  ec1_name?: string | null
  ec1_phone?: string | null
  ec1_email?: string | null
  ec1_relationship?: string | null
  ec2_name?: string | null
  ec2_phone?: string | null
  ec2_email?: string | null
  ec2_relationship?: string | null

  // Insurance Information
  insurance_name?: string | null
  policy_number?: string | null
  group_id?: string | null
  primary_subscriber?: string | null
  subscriber_dob?: string | null
  verify_tx_link?: string | null

  // VOB Per-Facility Checkboxes
  live_vob_maple_moon?: boolean | null
  live_vob_momentous?: boolean | null
  live_vob_quest2recovery?: boolean | null
  live_vob_spark_to_recovery?: boolean | null
  live_vob_simonds?: boolean | null
  live_vob_quest_bh?: boolean | null
  live_vob_forward_recovery?: boolean | null
  live_vob_new_beginnings?: boolean | null
  live_vob_bright_mission?: boolean | null
  live_vob_golden_road?: boolean | null
  live_vob_nectar?: boolean | null
  live_vob_pathways?: boolean | null
  live_vob_wellness_haven?: boolean | null
  live_vob_flagler?: boolean | null
  live_vob_prism?: boolean | null

  // VOB Status
  vob_verified?: boolean | null
  vob_status?: string | null
  assessment_status?: string | null

  // B.E.N. Integration
  ben_patient_id?: string | null
  ben_eligibility_check_id?: string | null
  ben_payer_name?: string | null
  ben_plan_name?: string | null
  ben_coverage_status?: string | null
  ben_is_active?: boolean | null
  ben_deductible_remaining?: number | null
  ben_oop_remaining?: number | null
  ben_copay_amount?: number | null
  ben_coinsurance_percent?: number | null
  ben_prior_auth_required?: boolean | null
  vob_checked_at?: string | null

  // Financials
  rate?: number | null
  deductible?: number | null
  deductible_met?: number | null
  deductible_remaining?: number | null
  coinsurance_percent?: number | null
  copay?: number | null
  out_of_pocket_max?: number | null
  oop_met?: number | null
  oop_remaining?: number | null
  funds_collected?: number | null
  financial_notes?: string | null

  // Admit Alert
  admitted?: boolean | null
  projected_admit_datetime?: string | null
  projected_discharge_plan?: string | null
  special_notes?: string | null

  // Admit Alert Per-Facility Checkboxes
  admit_alert_maple_moon?: boolean | null
  admit_alert_momentous?: boolean | null
  admit_alert_quest2recovery?: boolean | null
  admit_alert_spark_to_recovery?: boolean | null
  admit_alert_simonds?: boolean | null
  admit_alert_quest_bh?: boolean | null
  admit_alert_forward_recovery?: boolean | null
  admit_alert_new_beginnings?: boolean | null
  admit_alert_nectar?: boolean | null
  admit_alert_pathways?: boolean | null
  admit_alert_wellness_haven?: boolean | null
  admit_alert_flagler?: boolean | null
  admit_alert_prism?: boolean | null
  admit_alert_golden_road?: boolean | null
  admit_alert_west_hollywood?: boolean | null
  admit_alert_mindfree?: boolean | null
  admit_alert_bright_mission?: boolean | null

  // Notes
  notes?: string | null
  call_note?: string | null
  hotlist_note?: string | null
  is_hotlist?: boolean | null
}

// Type for partial updates
export type MetaLeadUpdate = Partial<Omit<MetaLead, 'id' | 'created_at' | 'phone_number' | 'meta_lead_id' | 'form_id'>>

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
  total: number
  by_status: Record<string, number>
  by_facility: Record<string, number>
  today: number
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
      body: JSON.stringify({ status: dialerStatus }),
    })

    if (!response.ok) {
      throw new Error('Failed to update Meta lead status')
    }

    return response.json()
  }

  /**
   * Update Meta lead with CRM enhancement fields
   * Only provided fields will be updated
   */
  async updateLead(leadId: number, updates: MetaLeadUpdate): Promise<MetaLead> {
    const response = await fetch(`${this.baseUrl}/${leadId}`, {
      method: 'PATCH',
      headers: this.getHeaders(),
      body: JSON.stringify(updates),
    })

    if (!response.ok) {
      throw new Error('Failed to update Meta lead')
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

  /**
   * Get the ad creative image URL for a lead
   * Returns presigned S3 URL if available
   */
  async getAdImageUrl(leadId: number): Promise<{ image_url: string | null; message?: string }> {
    const response = await fetch(`${this.baseUrl}/${leadId}/ad-image`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch ad image URL')
    }

    return response.json()
  }
}

// Export singleton instance
export const powerDialerLeadsApi = new PowerDialerLeadsApiService()
