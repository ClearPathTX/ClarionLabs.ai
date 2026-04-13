/**
 * CRM API service
 */
import { API_URL } from '../config'
import { authApi } from './authApi'
import { apiFetch } from './apiFetch'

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
  notes: string | null
  // New fields (Feature 1.7)
  contact_name: string | null
  contact_phone: string | null
  lead_score: number
  assigned_to_user_id: number | null
  next_follow_up_at: string | null
  is_manual_entry: boolean
  // Salesforce-like fields
  lead_status_flag: string | null  // none, red, yellow, green
  disposition: string | null
  facility_name: string | null
  is_hotlist: boolean
  last_activity_at: string | null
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
  // New filters (Feature 1.7)
  assigned_to?: number
  include_deleted?: boolean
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
  created_at: string | null
  updated_at: string | null
  vob_status: string | null
  // Contact Information (Feature 1.7)
  contact_name: string | null
  contact_phone: string | null
  contact_email: string | null
  contact_address: string | null
  contact_city: string | null
  contact_state: string | null
  contact_zip: string | null
  // Assignment & Follow-up (Feature 1.7)
  assigned_to_user_id: number | null
  next_follow_up_at: string | null
  follow_up_notes: string | null
  // Custom Fields (Feature 1.7)
  custom_fields: Record<string, unknown> | null
  // Manual Entry (Feature 1.1)
  is_manual_entry: boolean
  created_by_user_id: number | null
  // Soft Delete (Feature 1.3)
  is_deleted: boolean
  deleted_at: string | null
  // Lead Scoring (Feature 1.5)
  lead_score: number
  score_breakdown: Record<string, number> | null
  // Salesforce-like Fields
  closer_user_id: number | null
  lead_owner_user_id: number | null
  call_note: string | null
  chat_id: string | null
  last_activity_at: string | null
  lead_status_flag: string | null  // none, red, yellow, green
  disposition: string | null
  facility_id: number | null
  facility_name: string | null
  referred_by: string | null
  referral_source: string | null
  hotlist_note: string | null
  is_hotlist: boolean
  alumni_followup_stage: string | null
  is_form: boolean
  form_name: string | null
  email_opt_in: boolean

  // =========================================================================
  // PHASE 2: Full Salesforce Parity Fields
  // =========================================================================

  // Patient Information (Extended)
  caller_is_patient: boolean
  patient_gender: string | null
  patient_dob: string | null
  patient_age: number | null
  patient_email_opt_in: boolean
  patient_name: string | null

  // Emergency Contacts
  ec1_name: string | null
  ec1_phone: string | null
  ec1_email: string | null
  ec1_relationship: string | null
  ec2_name: string | null
  ec2_phone: string | null
  ec2_email: string | null
  ec2_relationship: string | null

  // Insurance Information
  verify_tx_link: string | null
  insurance_name: string | null
  insurance_picklist: string | null
  policy_number: string | null
  group_id: string | null
  primary_subscriber: string | null
  subscriber_dob: string | null
  subscriber_employer: string | null

  // VOB Per Facility
  live_vob_maple_moon: boolean
  live_vob_momentous: boolean
  live_vob_quest2recovery: boolean
  live_vob_spark_to_recovery: boolean
  live_vob_simonds: boolean
  live_vob_quest_bh: boolean
  live_vob_forward_recovery: boolean
  live_vob_new_beginnings: boolean
  live_vob_bright_mission: boolean
  live_vob_golden_road: boolean
  live_vob_nectar: boolean
  live_vob_pathways: boolean
  live_vob_wellness_haven: boolean
  live_vob_flagler: boolean
  live_vob_prism: boolean
  // Multi-org facility VOB flags (JSONB — replaces hardcoded live_vob_* booleans)
  facility_vob_flags?: Record<string, boolean> | null
  assessment_status: string | null

  // Financials
  deductible: number | null
  deductible_met: number | null
  deductible_remaining: number | null
  coinsurance_percent: number | null
  copay: number | null
  out_of_pocket_max: number | null
  oop_met: number | null
  oop_remaining: number | null
  funds_collected: number | null
  financial_notes: string | null

  // Travel Information
  travel_type: string | null
  airport_location: string | null
  departure_datetime: string | null
  arrival_datetime: string | null
  airline_flight: string | null
  flight_route: string | null
  appearance_description: string | null
  travel_notes: string | null
  flight_cost: number | null
  airline_name: string | null
  flight_number: string | null
  flight_confirmation: string | null
  arrival_city_state: string | null
  departure_city_state: string | null

  // Admit Alert
  first_name_last_initial: string | null
  projected_admit_datetime: string | null
  projected_discharge_plan: string | null
  discussed_treatment_plan: string | null
  how_pt_remaining_insured: string | null
  needs_fmla_cobra: string | null
  special_notes: string | null

  // Clinical Info
  substance_usage: string | null
  prior_treatment: string | null
  medical_issues: string | null
  psych_issues: string | null
  current_medications: string | null
  current_legal_issues: string | null

  // Admit Alert Per Facility
  admit_alert_maple_moon: boolean
  admit_alert_momentous: boolean
  admit_alert_quest2recovery: boolean
  admit_alert_spark_to_recovery: boolean
  admit_alert_simonds: boolean
  admit_alert_quest_bh: boolean
  admit_alert_forward_recovery: boolean
  admit_alert_new_beginnings: boolean
  admit_alert_nectar: boolean
  admit_alert_pathways: boolean
  admit_alert_wellness_haven: boolean
  admit_alert_flagler: boolean
  admit_alert_prism: boolean
  admit_alert_golden_road: boolean
  admit_alert_west_hollywood: boolean
  admit_alert_mindfree: boolean
  admit_alert_bright_mission: boolean
  // Multi-org facility admit alert flags (JSONB — replaces hardcoded admit_alert_* booleans)
  facility_admit_alerts?: Record<string, boolean> | null

  // Data completeness indicators
  data_completeness?: {
    has_gclid: boolean
    has_campaign_match: boolean
    has_sf_lead_match: boolean
    has_call_data: boolean
    has_contact_info: boolean
    completeness_score: number
  } | null

  // Business Development
  reason_for_refer_out: string | null
  referred_to: string | null
  facility_buckets: string | null
  did_pt_admit: boolean | null

  // Marketing Data / UTM Tracking
  marketing_phone: string | null
  conversion_time: string | null
  utm_source: string | null
  utm_medium: string | null
  utm_campaign: string | null
  campid: string | null
  adgid: string | null
  utm_term: string | null
  utm_content: string | null

  // Click IDs
  gbraid: string | null
  wbraid: string | null
  facebook_lead_id: string | null
  facebook_click_id: string | null

  // Call Tracking
  missed_call: boolean
  last_missed_call_datetime: string | null
  landing_url_ctm: string | null
  meta_chat_url: string | null

  // Additional Information
  ctm_call_id: string | null

  // System Information
  company: string | null
  lead_record_type: string | null
  ad_campaign_name: string | null
  ad_group_assignment: string | null
  last_modified_by_user_id: number | null
  last_modified_at: string | null

  // Salesforce Integration
  salesforce_lead_id: string | null
  salesforce_last_sync_at: string | null  // Note: using existing column name from production
  salesforce_sync_status: string | null
  salesforce_sync_error: string | null
  salesforce_instance_url: string | null
  salesforce_link_source: string | null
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

// B.E.N. Eligibility Integration
export interface BenEligibilityData {
  has_eligibility: boolean
  patient_id: string | null
  patient_name: string | null
  latest_check_id: string | null
  latest_check_date: string | null
  is_active: boolean | null
  coverage_status: string | null
  payer_name: string | null
  plan_name: string | null
  plan_type: string | null
  member_id: string | null
  group_number: string | null
  // Deductibles
  ind_deductible_total: number | null
  ind_deductible_remaining: number | null
  // Out of Pocket
  ind_oop_max: number | null
  ind_oop_remaining: number | null
  // Cost sharing
  copay_amount: number | null
  coinsurance_percent: number | null
  // Mental Health / Substance Abuse specifics
  mh_copay: number | null
  mh_coinsurance_percent: number | null
  mh_inpatient_days_remaining: number | null
  sa_copay: number | null
  sa_coinsurance_percent: number | null
  sa_detox_days_remaining: number | null
  residential_days_remaining: number | null
  // Auth requirements
  prior_auth_required: boolean | null
  prior_auth_phone: string | null
  // Additional info
  payer_contact_info: string | null
  payer_notes: string | null
  // Checks history count
  total_checks: number
}

// Run VOB Check from CRM Lead
export interface RunVobCheckRequest {
  // Patient info
  first_name: string
  last_name: string
  date_of_birth: string  // YYYY-MM-DD
  gender?: string  // M, F, U
  // Insurance info
  payer_id: string
  payer_name: string
  member_id: string
  group_number?: string
  // Subscriber info (if different from patient)
  subscriber_first_name?: string
  subscriber_last_name?: string
  subscriber_dob?: string
  subscriber_relationship?: string  // self, spouse, child, other
}

export interface RunVobCheckResponse {
  success: boolean
  patient_id: string
  check_id: string
  is_active?: boolean
  coverage_status?: string
  payer_name?: string
  plan_name?: string
  ind_deductible_remaining?: number
  ind_oop_remaining?: number
  copay_amount?: number
  coinsurance_percent?: number
  prior_auth_required?: boolean
  error_message?: string
}

export interface LeadUpdateRequest {
  // Original fields
  status?: string
  vob_verified?: boolean
  admitted?: boolean
  vob_status?: string
  rate?: number
  notes?: string
  // Contact Information (Feature 1.7)
  contact_name?: string
  contact_phone?: string
  contact_email?: string
  contact_address?: string
  contact_city?: string
  contact_state?: string
  contact_zip?: string
  // Assignment & Follow-up (Feature 1.7)
  assigned_to_user_id?: number
  next_follow_up_at?: string
  follow_up_notes?: string
  // Custom Fields (Feature 1.7)
  custom_fields?: Record<string, unknown>
  // Salesforce-like fields
  closer_user_id?: number
  lead_owner_user_id?: number
  call_note?: string
  chat_id?: string
  lead_status_flag?: string
  disposition?: string
  facility_id?: number
  facility_name?: string
  referred_by?: string
  referral_source?: string
  hotlist_note?: string
  is_hotlist?: boolean
  alumni_followup_stage?: string
  is_form?: boolean
  form_name?: string
  email_opt_in?: boolean

  // =========================================================================
  // PHASE 2: Full Salesforce Parity Fields
  // =========================================================================

  // Patient Information
  caller_is_patient?: boolean
  patient_gender?: string
  patient_dob?: string
  patient_age?: number
  patient_email_opt_in?: boolean
  patient_name?: string

  // Emergency Contacts
  ec1_name?: string
  ec1_phone?: string
  ec1_email?: string
  ec1_relationship?: string
  ec2_name?: string
  ec2_phone?: string
  ec2_email?: string
  ec2_relationship?: string

  // Insurance Information
  verify_tx_link?: string
  insurance_name?: string
  insurance_picklist?: string
  policy_number?: string
  group_id?: string
  primary_subscriber?: string
  subscriber_dob?: string
  subscriber_employer?: string

  // VOB Per Facility
  live_vob_maple_moon?: boolean
  live_vob_momentous?: boolean
  live_vob_quest2recovery?: boolean
  live_vob_spark_to_recovery?: boolean
  live_vob_simonds?: boolean
  live_vob_quest_bh?: boolean
  live_vob_forward_recovery?: boolean
  live_vob_new_beginnings?: boolean
  live_vob_bright_mission?: boolean
  live_vob_golden_road?: boolean
  live_vob_nectar?: boolean
  live_vob_pathways?: boolean
  live_vob_wellness_haven?: boolean
  live_vob_flagler?: boolean
  live_vob_prism?: boolean
  assessment_status?: string

  // Financials
  deductible?: number
  deductible_met?: number
  deductible_remaining?: number
  coinsurance_percent?: number
  copay?: number
  out_of_pocket_max?: number
  oop_met?: number
  oop_remaining?: number
  funds_collected?: number
  financial_notes?: string

  // Travel Information
  travel_type?: string
  airport_location?: string
  departure_datetime?: string
  arrival_datetime?: string
  airline_flight?: string
  flight_route?: string
  appearance_description?: string
  travel_notes?: string
  flight_cost?: number
  airline_name?: string
  flight_number?: string
  flight_confirmation?: string
  arrival_city_state?: string
  departure_city_state?: string

  // Admit Alert
  first_name_last_initial?: string
  projected_admit_datetime?: string
  projected_discharge_plan?: string
  discussed_treatment_plan?: string
  how_pt_remaining_insured?: string
  needs_fmla_cobra?: string
  special_notes?: string

  // Clinical Info
  substance_usage?: string
  prior_treatment?: string
  medical_issues?: string
  psych_issues?: string
  current_medications?: string
  current_legal_issues?: string

  // Admit Alert Per Facility
  admit_alert_maple_moon?: boolean
  admit_alert_momentous?: boolean
  admit_alert_quest2recovery?: boolean
  admit_alert_spark_to_recovery?: boolean
  admit_alert_simonds?: boolean
  admit_alert_quest_bh?: boolean
  admit_alert_forward_recovery?: boolean
  admit_alert_new_beginnings?: boolean
  admit_alert_nectar?: boolean
  admit_alert_pathways?: boolean
  admit_alert_wellness_haven?: boolean
  admit_alert_flagler?: boolean
  admit_alert_prism?: boolean
  admit_alert_golden_road?: boolean
  admit_alert_west_hollywood?: boolean
  admit_alert_mindfree?: boolean
  admit_alert_bright_mission?: boolean

  // Business Development
  reason_for_refer_out?: string
  referred_to?: string
  facility_buckets?: string
  did_pt_admit?: boolean

  // Marketing Data
  marketing_phone?: string
  conversion_time?: string
  utm_source?: string
  utm_medium?: string
  utm_campaign?: string
  campid?: string
  adgid?: string
  utm_term?: string
  utm_content?: string

  // Click IDs
  gbraid?: string
  wbraid?: string
  facebook_lead_id?: string
  facebook_click_id?: string

  // Call Tracking
  missed_call?: boolean
  last_missed_call_datetime?: string
  landing_url_ctm?: string
  meta_chat_url?: string

  // Additional / System
  ctm_call_id?: string
  company?: string
  lead_record_type?: string
  ad_campaign_name?: string
  ad_group_assignment?: string
}

// Request to create a new lead manually (Feature 1.1)
export interface LeadCreateRequest {
  lead_source: string
  campaign_id?: number
  campaign_name?: string
  status?: string
  contact_name?: string
  contact_phone?: string
  contact_email?: string
  contact_address?: string
  contact_city?: string
  contact_state?: string
  contact_zip?: string
  notes?: string
  // Salesforce-like fields
  closer_user_id?: number
  lead_owner_user_id?: number
  call_note?: string
  chat_id?: string
  lead_status_flag?: string  // none, red, yellow, green
  disposition?: string
  facility_id?: number
  facility_name?: string
  referred_by?: string
  referral_source?: string
  hotlist_note?: string
  is_hotlist?: boolean
  alumni_followup_stage?: string
  is_form?: boolean
  form_name?: string
  email_opt_in?: boolean
}

// Bulk update request (Feature 1.2)
export interface BulkUpdateRequest {
  lead_ids: number[]
  updates: {
    status?: string
    vob_verified?: boolean
    admitted?: boolean
    rate?: number
    assigned_to_user_id?: number
    add_note?: string
  }
}

// Bulk update response (Feature 1.2)
export interface BulkUpdateResponse {
  updated_count: number
  failed_ids: number[]
  errors: string[]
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
    // New filters (Feature 1.7)
    if (filters.assigned_to) params.append('assigned_to', filters.assigned_to.toString())
    if (filters.include_deleted) params.append('include_deleted', filters.include_deleted.toString())

    const response = await apiFetch(`${this.baseUrl}/leads?${params.toString()}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch leads')
    }

    return response.json()
  }

  /**
   * Create a new lead manually (Feature 1.1)
   */
  async createLead(data: LeadCreateRequest): Promise<LeadDetail> {
    const response = await apiFetch(`${this.baseUrl}/leads`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to create lead' }))
      throw new Error(error.detail || 'Failed to create lead')
    }

    return response.json()
  }

  /**
   * Bulk update multiple leads (Feature 1.2)
   */
  async bulkUpdate(data: BulkUpdateRequest): Promise<BulkUpdateResponse> {
    const response = await apiFetch(`${this.baseUrl}/leads/bulk-update`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to bulk update leads' }))
      throw new Error(error.detail || 'Failed to bulk update leads')
    }

    return response.json()
  }

  /**
   * Soft delete a lead (Feature 1.3)
   */
  async deleteLead(leadId: number): Promise<void> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to delete lead')
    }
  }

  /**
   * Bulk delete multiple leads (Feature 1.3)
   */
  async bulkDelete(leadIds: number[]): Promise<BulkUpdateResponse> {
    const response = await apiFetch(`${this.baseUrl}/leads/bulk`, {
      method: 'DELETE',
      headers: this.getHeaders(),
      body: JSON.stringify({ lead_ids: leadIds }),
    })

    if (!response.ok) {
      throw new Error('Failed to bulk delete leads')
    }

    return response.json()
  }

  /**
   * Restore a soft-deleted lead (Feature 1.3)
   */
  async restoreLead(leadId: number): Promise<LeadDetail> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/restore`, {
      method: 'POST',
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to restore lead')
    }

    return response.json()
  }

  /**
   * Get lead by ID
   */
  async getLeadById(leadId: number): Promise<LeadDetail> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}`, {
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
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/status`, {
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
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/calls`, {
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

    const response = await apiFetch(`${this.baseUrl}/calls?${params.toString()}`, {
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
    const response = await apiFetch(`${this.baseUrl}/calls/${callId}`, {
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

    const response = await apiFetch(`${this.baseUrl}/analytics/overview?${params.toString()}`, {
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

    const response = await apiFetch(`${this.baseUrl}/analytics/funnel?${params.toString()}`, {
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

    const response = await apiFetch(`${this.baseUrl}/analytics/campaigns?${params.toString()}`, {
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
    const response = await apiFetch(`${this.baseUrl}/filters/statuses`, {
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
    const response = await apiFetch(`${this.baseUrl}/filters/sources`, {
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
    const response = await apiFetch(`${this.baseUrl}/filters/call-outcomes`, {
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

    const response = await apiFetch(`${this.baseUrl}/analytics/call-analytics?${params.toString()}`, {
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

    const response = await apiFetch(`${this.baseUrl}/analytics/geographic?${params.toString()}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch geographic analytics')
    }

    return response.json()
  }

  /**
   * Get B.E.N. eligibility data for a lead
   */
  async getLeadBenEligibility(leadId: number): Promise<BenEligibilityData> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/ben-eligibility`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch B.E.N. eligibility data')
    }

    return response.json()
  }

  /**
   * Run VOB check directly from a CRM lead
   */
  async runVobCheck(leadId: number, request: RunVobCheckRequest): Promise<RunVobCheckResponse> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/run-vob-check`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(request),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to run VOB check' }))
      throw new Error(error.detail || 'Failed to run VOB check')
    }

    return response.json()
  }

  /**
   * Get CTM first-call response metrics (accurate first-call times)
   */
  async getCtmFirstCallMetrics(days: number = 7): Promise<any> {
    const params = new URLSearchParams()
    params.append('days', days.toString())

    const response = await apiFetch(`${this.baseUrl}/response-metrics/ctm-first-calls?${params.toString()}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch CTM first-call metrics')
    }

    return response.json()
  }
  // =========================================================================
  // TEAM MEMBERS
  // =========================================================================

  async getTeamMembers(): Promise<TeamMember[]> {
    const response = await apiFetch(`${this.baseUrl}/team`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) return []
    return response.json()
  }

  // =========================================================================
  // NOTES / ACTIVITY TIMELINE
  // =========================================================================

  async getLeadNotes(leadId: number, options?: {
    noteType?: string
    pinnedOnly?: boolean
    page?: number
    pageSize?: number
  }): Promise<NotesListResponse> {
    const params = new URLSearchParams()
    if (options?.noteType) params.append('note_type', options.noteType)
    if (options?.pinnedOnly) params.append('pinned_only', 'true')
    params.append('page', String(options?.page || 1))
    params.append('page_size', String(options?.pageSize || 50))

    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/notes?${params.toString()}`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to fetch notes')
    return response.json()
  }

  async createLeadNote(leadId: number, data: {
    content: string
    note_type?: string
    is_pinned?: boolean
    parent_note_id?: string
    metadata_json?: Record<string, unknown>
  }): Promise<LeadNote> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/notes`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.detail || 'Failed to create note')
    }
    return response.json()
  }

  async updateLeadNote(leadId: number, noteId: string, data: {
    content?: string
    is_pinned?: boolean
  }): Promise<LeadNote> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/notes/${noteId}`, {
      method: 'PATCH',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.detail || 'Failed to update note')
    }
    return response.json()
  }

  async deleteLeadNote(leadId: number, noteId: string): Promise<void> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/notes/${noteId}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to delete note')
  }

  // =========================================================================
  // TASKS
  // =========================================================================

  async getLeadTasks(leadId: number, options?: {
    status?: string
    includeDone?: boolean
    page?: number
    pageSize?: number
  }): Promise<TasksListResponse> {
    const params = new URLSearchParams()
    if (options?.status) params.append('status', options.status)
    if (options?.includeDone) params.append('include_done', 'true')
    params.append('page', String(options?.page || 1))
    params.append('page_size', String(options?.pageSize || 50))

    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/tasks?${params.toString()}`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to fetch tasks')
    return response.json()
  }

  async createLeadTask(leadId: number, data: TaskCreateRequest): Promise<CRMTask> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/tasks`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.detail || 'Failed to create task')
    }
    return response.json()
  }

  async updateLeadTask(leadId: number, taskId: number, data: TaskUpdateRequest): Promise<CRMTask> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/tasks/${taskId}`, {
      method: 'PATCH',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.detail || 'Failed to update task')
    }
    return response.json()
  }

  async deleteLeadTask(leadId: number, taskId: number): Promise<void> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/tasks/${taskId}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to delete task')
  }

  async getMyTasks(options?: {
    status?: string
    bucket?: string
    includeDone?: boolean
    overdueOnly?: boolean
    page?: number
    pageSize?: number
  }): Promise<TasksListResponse> {
    const params = new URLSearchParams()
    if (options?.status) params.append('status', options.status)
    if (options?.bucket) params.append('bucket', options.bucket)
    if (options?.includeDone) params.append('include_done', 'true')
    if (options?.overdueOnly) params.append('overdue_only', 'true')
    params.append('page', String(options?.page || 1))
    params.append('page_size', String(options?.pageSize || 50))

    const response = await apiFetch(`${this.baseUrl}/tasks/my?${params.toString()}`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to fetch my tasks')
    return response.json()
  }

  // =========================================================================
  // SMS
  // =========================================================================

  async sendSMS(leadId: number, data: { message: string; to_phone?: string }): Promise<SMSSendResponse> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/sms`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.detail || 'Failed to send SMS')
    }
    return response.json()
  }

  async getTaskStats(): Promise<TaskStats> {
    const response = await apiFetch(`${this.baseUrl}/tasks/stats`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to fetch task stats')
    return response.json()
  }
}

// Types for Team
export interface TeamMember {
  user_id: number
  email: string
  first_name: string | null
  last_name: string | null
  role: string
}

// Types for Notes
export interface LeadNote {
  id: string
  lead_id: number
  user_id: number | null
  user_name: string | null
  user_email: string | null
  content: string
  note_type: string
  is_pinned: boolean
  parent_note_id: string | null
  metadata_json: Record<string, unknown> | null
  created_at: string
  updated_at: string | null
  replies: LeadNote[]
}

export interface NotesListResponse {
  notes: LeadNote[]
  total: number
  has_more: boolean
}

// Types for SMS
export interface SMSSendResponse {
  success: boolean
  message_sid: string | null
  error: string | null
  note_id: string | null
}

// Types for Tasks
export interface CRMTask {
  id: number
  lead_id: number | null
  lead_name: string | null
  task_text: string
  description: string | null
  status: string
  bucket: string
  priority: string | null
  due_date: string | null
  created_at: string
  updated_at: string | null
  completed_at: string | null
  user_id: number
  user_name: string | null
  assignee_id: number | null
  assignee_name: string | null
  is_overdue: boolean
}

export interface TasksListResponse {
  tasks: CRMTask[]
  total: number
  has_more: boolean
}

export interface TaskCreateRequest {
  task_text: string
  description?: string
  due_date?: string
  priority?: 'low' | 'medium' | 'high'
  assignee_id?: number
  bucket?: 'today' | 'upcoming' | 'someday'
}

export interface TaskUpdateRequest {
  task_text?: string
  description?: string
  status?: 'inbox' | 'active' | 'done'
  bucket?: 'today' | 'upcoming' | 'someday'
  due_date?: string
  priority?: 'low' | 'medium' | 'high' | ''
  assignee_id?: number
}

export interface TaskStats {
  total_open: number
  overdue: number
  due_today: number
  due_this_week: number
  by_priority: Record<string, number>
}

// Export singleton instance
export const crmApi = new CRMApiService()
