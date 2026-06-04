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
  // Nullable: CTM- and Meta-created prospects don't carry a Google Ads lead_id.
  lead_id: string | null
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
  // Patient-Inquiry fields (migration 115)
  qualifying_factors?: string[] | null
  labels?: string[] | null
  activity_bucket?: string | null  // My Leads dashboard derived field
  lead_owner_user_id?: number | null
  // Soft-delete metadata (populated by /leads/deleted endpoint only)
  is_deleted?: boolean
  deleted_at?: string | null
  deleted_by_user_id?: number | null
}

export interface CRMListView {
  id: number
  name: string
  filter_json: Record<string, any>
  column_config?: string[] | null
  sort_by?: string | null
  sort_order?: string | null
  is_default: boolean
  is_shared: boolean
  // NULL/undefined for ordinary user views; 'hotlist' for the org's editable
  // Hotlist system view. Only admins may edit/delete a 'hotlist' view.
  view_kind?: string | null
  user_id: number
  created_at?: string | null
  updated_at?: string | null
}

/**
 * Advanced filter criteria for the Leads list. This single shape is used for
 * BOTH the filter-panel state AND the saved-View `filter_json` payload, so
 * "apply a view" is just an assignment. Persisted views carry `_v` for future
 * migration; unknown keys are ignored on load. Mirrors the backend
 * LeadFilterSpec query params (plural names).
 */
export interface LeadsAdvancedFilters {
  _v?: number
  stage_names?: string[]
  lead_sources?: string[]
  // numeric user ids, plus the literal 'unassigned' sentinel
  owner_user_ids?: (number | 'unassigned')[]
  created_from?: string
  created_to?: string
  last_activity_from?: string
  last_activity_to?: string
  next_follow_up_from?: string
  next_follow_up_to?: string
  vob_verified?: boolean   // tri-state: undefined = any
  admitted?: boolean       // tri-state: undefined = any
  overdue?: boolean
  is_hotlist?: boolean
  is_manual_entry?: boolean
}

export interface LeadsFilterOptions {
  sources: string[]
  states: string[]
}

export interface LeadsListResponse {
  leads: LeadListItem[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

// ---------------------------------------------------------------------------
// Opportunity types
// ---------------------------------------------------------------------------

export interface OpportunityItem {
  id: string
  organization_id: string
  lead_id: number | null
  contact_id: string | null
  account_id: string | null
  name: string
  stage_name: string | null
  /**
   * Raw lead_status picklist VALUE (e.g. "pending_vob", "referred_out") —
   * NOT the human label. Source is crm_enhancement.status promoted to the
   * top of the list/detail response by _lead_to_prospect_dict /
   * _lead_to_opp_dict on the backend. Render via <LeadStatusBadge> which
   * resolves the label + color from the lead_status picklist.
   */
  status: string | null
  amount: number | null
  probability: number | null
  expected_revenue: number | null
  close_date: string | null
  is_closed: boolean
  is_won: boolean
  opportunity_type: string | null
  lead_source: string | null
  next_step: string | null
  description: string | null
  contact_name: string | null
  contact_phone: string | null
  contact_email: string | null
  facility_name: string | null
  gclid: string | null
  utm_source: string | null
  utm_medium: string | null
  utm_campaign: string | null
  salesforce_id: string | null
  source_crm: string | null
  custom_fields: Record<string, unknown>
  lead_data?: Record<string, unknown>
  owner_user_id: number | null
  created_by_user_id: number | null
  is_deleted: boolean
  deleted_at: string | null
  created_at: string | null
  updated_at: string | null
}

export interface OpportunitiesListResponse {
  opportunities: OpportunityItem[]
  total: number
  page: number
  page_size: number
  total_pages: number
  // 2026-05-28 — server-side dedup. When dedup is on, `total` is the
  // unique-person count and `raw_total` is the pre-dedup row count.
  // `duplicates_hidden = raw_total - total` when dedup is on, else 0.
  raw_total?: number
  duplicates_hidden?: number
}

export interface ContactRoleItem {
  id: string
  opportunity_id: string
  contact_id: string
  relationship_type: string
  is_primary: boolean
  notes: string | null
  contact_name: string | null
  contact_phone: string | null
  contact_email: string | null
  created_at: string
}

// Prospects (same shape as opportunities but no pipeline stages)
export interface ProspectsListResponse {
  prospects: OpportunityItem[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export interface ProspectsFilters {
  page?: number
  page_size?: number
  search?: string
  lead_source?: string
  owner_user_id?: number
  sort_by?: string
  sort_order?: 'asc' | 'desc'
  // Hotlist pill: when true, the backend widens the status filter from
  // the default intake queue (prospect/new) to HOTLIST_STAGES (Needs F/U,
  // Needs Assessment, Pending VOB, Approved for Admission, Rebook,
  // Pending Admit). Server-side so total count + pagination reflect the
  // org-wide working set.
  hotlist?: boolean
}

export interface OpportunitiesFilters {
  page?: number
  page_size?: number
  search?: string
  stage_name?: string
  is_closed?: boolean
  is_won?: boolean
  lead_source?: string
  owner_user_id?: number
  sort_by?: string
  sort_order?: 'asc' | 'desc'
  // 2026-05-28 — when true (default), the backend collapses duplicate Lead
  // records by (phone_hash → email_hash → name_hash) and keeps the most-
  // recently-touched row per unique person. Toggled off to see the raw list.
  dedup?: boolean
  // 2026-05-28 — Flagler feedback. When true, the backend restricts results
  // to active-pipeline stages (Needs F/U, Needs Assessment, Pending VOB,
  // Approved for Admission, Rebook, Pending Admit). Drives the Hotlist
  // QuickFilter pill on Opportunities.tsx. Server-side so the total count
  // is accurate at 1.4M-row scale.
  hotlist?: boolean
  // 2026-06-01 — advanced filter panel. Plural arrays serialize to comma-
  // joined query params; tri-states send `false` distinctly from omitted.
  stage_names?: string[]
  lead_sources?: string[]
  owner_user_ids?: (number | 'unassigned')[]
  created_from?: string
  created_to?: string
  last_activity_from?: string
  last_activity_to?: string
  next_follow_up_from?: string
  next_follow_up_to?: string
  vob_verified?: boolean
  admitted?: boolean
  overdue?: boolean
  is_hotlist?: boolean
  is_manual_entry?: boolean
}

export interface OpportunityCreate {
  name: string
  stage_name?: string
  amount?: number
  probability?: number
  expected_revenue?: number
  close_date?: string
  is_closed?: boolean
  is_won?: boolean
  opportunity_type?: string
  lead_source?: string
  next_step?: string
  description?: string
  contact_name?: string
  contact_phone?: string
  contact_email?: string
  facility_name?: string
  owner_user_id?: number
}

export interface OpportunityUpdate extends Partial<OpportunityCreate> {
  custom_fields?: Record<string, unknown>
}

export interface OppStageStats {
  stage_name: string
  count: number
  total_amount: number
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
  // Nullable: CTM- and Meta-created prospects don't carry a Google Ads lead_id.
  lead_id: string | null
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
  probability: number | null
  // Salesforce-like Fields
  closer_user_id: number | null
  lead_owner_user_id: number | null
  // Issue 7 (Flagler 2026-05-28) — Lead Information section.
  insurance_obtained_by_user_id: number | null
  pa_completed_by_user_id: number | null
  closer_assist_user_id: number | null
  finances_disclosed_by_user_id: number | null
  pitch_1: string | null
  pitch_2: string | null
  pitch_1_by_user_id: number | null
  pitch_2_by_user_id: number | null
  inbound_referral_org: string | null
  comments: string | null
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

  // Patient-Inquiry fields (migration 115)
  qualifying_factors?: string[] | null
  how_did_you_hear?: string | null
  labels?: string[] | null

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
  // Issue 8 (Flagler 2026-05-28) — Patient Details parity fields.
  preferred_name: string | null
  is_transgender: boolean | null
  guest_email: string | null
  time_zone: string | null
  patient_ssn_encrypted: string | null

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
  plan_type: string | null  // F6 — primary plan type (HMO/PPO/etc)
  insurance_phone: string | null  // F6 — primary insurance provider phone
  policy_number: string | null
  group_id: string | null
  // Issue 10 (Flagler 2026-05-28): primary_subscriber semantically stored the
  // subscriber-relationship dropdown, not a name. Split into subscriber_name
  // (encrypted) + subscriber_relationship. primary_subscriber stays as a
  // read-through shim for one release.
  primary_subscriber: string | null
  subscriber_name: string | null
  subscriber_relationship: string | null
  member_id: string | null
  funding_type: string | null
  subscriber_dob: string | null
  subscriber_employer: string | null

  // Secondary Insurance
  sec_insurance_provider: string | null
  sec_subscriber_name: string | null
  sec_member_id: string | null
  sec_subscriber_relationship: string | null
  sec_group_number: string | null
  sec_subscriber_employer: string | null
  sec_subscriber_dob: string | null
  sec_plan_type: string | null
  sec_provider_phone: string | null
  // Issue 11 (Flagler 2026-05-28): mirror primary funding_type + verify_tx_link.
  sec_funding_type: string | null
  sec_verify_tx_link: string | null

  // VOB flags — JSONB keyed by facility slug
  facility_vob_flags?: Record<string, boolean> | null
  assessment_status: string | null

  // VOB workflow fields
  rx_bin: string | null
  rx_pcn: string | null
  rx_group: string | null
  vob_pulled_by_user_id: number | null
  vob_priority: string | null
  vob_working: boolean | null
  vob_pulled_date: string | null

  // Manager section — F10 (2026-05-27). Backing columns added in migration 220.
  vob_approval: string | null
  vob_approved_denied_by_user_id: number | null
  vob_denial_reason: string | null
  vob_approved: boolean | null
  vob_approval_notes: string | null
  minimum_amount_needed: number | null
  submit_to_google: boolean | null
  pa_approval_status: string | null
  pa_reviewed_by_user_id: number | null
  pa_approval_notes: string | null
  program: string | null
  file_priority: string | null
  loss_qa: boolean | null
  loss_review_by_user_id: number | null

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

  // Travel (Phase 2 — migration 162)
  guest_phone: string | null
  travel_description: string | null
  website_booked_on: string | null
  travel_close_date: string | null
  confirmation_number: string | null
  ct_paid_for_travel: boolean | null
  booked_date: string | null
  travel_cost: number | null
  promissory_note: string | null
  travel_admit_alert: boolean | null

  // Admit Alert
  first_name_last_initial: string | null
  admit_alert_facility: string | null
  date_of_commitment: string | null
  projected_admit_datetime: string | null
  projected_loc: string | null
  committed_length_of_stay: string | null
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

  // Admit alert flags — JSONB keyed by facility slug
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

  // HFA / Finance
  total_amount_collected: number | null
  billing_account_number: string | null
  amount_collected: number | null
  date_processed: string | null
  type_of_payment: string | null
  processed_by_user_id: number | null
  additional_funds_collected: number | null
  hfa_discussed_for_travel: boolean | null
  additional_funds_date: string | null
  additional_funds_by_user_id: number | null
  cost_hfa_travel: number | null

  // Refer Out / INN Transfer
  refer_out_insurance_type: string | null
  willing_to_travel: string | null
  sa_or_mh: string | null
  desired_loc: string | null
  transferred_to: string | null
  refer_out_note: string | null
  is_refer_out: boolean | null

  // Outbound Referral Detail
  outbound_referral_org: string | null
  outbound_representative: string | null
  outbound_referral_contact: string | null
  step_down_referral_status: string | null
  discharge_date: string | null
  discharge_location: string | null
  discharge_type: string | null
  alumni_discharge_notes: string | null

  // Business Development (legacy)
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
  vob_by_status?: Record<string, number>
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

// Dashboard & Activity Insights (CRM-native analytics)
export interface ConversionTimeseriesPoint {
  period: string
  total_leads: number
  contacted: number
  vob_verified: number
  admitted: number
  contact_rate: number
  vob_rate: number
  admit_rate: number
}
export interface ConversionTimeseries {
  interval: string
  series: ConversionTimeseriesPoint[]
}

export interface LeadGeographicState {
  state: string
  state_name: string
  total_leads: number
  vob_count: number
  admitted_count: number
  vob_rate: number
  admission_rate: number
}
export interface LeadGeographicAnalytics {
  states: LeadGeographicState[]
  total_states: number
  total_leads_with_state: number
}

export interface ActivitySummary {
  total_notes: number
  notes_by_type: Record<string, number>
  total_tasks_created: number
  tasks_by_status: Record<string, number>
  tasks_completed: number
}

export interface ActivityTimeseriesPoint {
  period: string
  notes_count: number
  call_notes_count: number
  status_changes_count: number
  comments_count: number
  tasks_completed: number
}
export interface ActivityTimeseries {
  interval: string
  series: ActivityTimeseriesPoint[]
}

export interface TeamMemberPerformance {
  user_id: number
  user_name: string | null
  notes_created: number
  tasks_completed: number
  leads_touched: number
}
export interface TeamPerformance {
  members: TeamMemberPerformance[]
}

export interface StageTransitionSummary {
  from_stage: string | null
  to_stage: string
  count: number
}
export interface StageTransitions {
  transitions: StageTransitionSummary[]
  total_transitions: number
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
  // Additional info — parsed 271 contact object, not a string (matches the
  // standalone B.E.N. tool). Was `string | null`, which 500'd the panel.
  payer_contact_info: { phone?: string; fax?: string; email?: string; url?: string } | null
  payer_notes: string | null
  // Latest-check status + AAA rejection details. has_eligibility=false plus
  // a non-null payer_error_code (or latest_check_status !== 'success') means
  // the latest check failed — render an error banner instead of the empty state.
  latest_check_status?: string | null
  payer_error_code?: string | null
  payer_error_description?: string | null
  payer_error_resolution?: string | null
  payer_error_user_message?: string | null
  // Checks history count
  total_checks: number
}

export interface VobRecord {
  id: string
  lead_id: number
  ben_eligibility_check_id: string | null
  pulled_by_user_id: number | null
  pulled_at: string | null
  insurance_provider: string | null
  member_id: string | null
  plan_type: string | null
  status: string
  priority: string | null
  deductible: number | null
  out_of_pocket_max: number | null
  copay: number | null
  coinsurance_percent: number | null
  facility_name: string | null
  approved_at: string | null
  pa_approval_status: string | null
  program: string | null
  notes: string | null
  created_at: string
  updated_at: string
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
  group_number: string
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
  plan_type?: string
  subscriber_name?: string
  ind_deductible_remaining?: number
  ind_oop_remaining?: number
  copay_amount?: number
  coinsurance_percent?: number
  ind_deductible_oon_remaining?: number
  ind_oop_oon_remaining?: number
  fam_deductible_oon_remaining?: number
  fam_oop_oon_remaining?: number
  copay_oon_amount?: number
  coinsurance_oon_percent?: number
  prior_auth_required?: boolean
  error_message?: string
  // Payer AAA rejection (set when coverage_status === 'Payer Rejected'). The
  // user_message is a short agent-facing string derived from the AAA code.
  payer_error_code?: string | null
  payer_error_description?: string | null
  payer_error_resolution?: string | null
  payer_error_location?: string | null
  payer_error_user_message?: string | null
  vob_record_id?: string
}

export interface LeadUpdateRequest {
  // Original fields
  status?: string
  vob_verified?: boolean
  admitted?: boolean
  vob_status?: string
  rate?: number
  notes?: string
  probability?: number
  lead_source?: string
  how_did_you_hear?: string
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
  // Issue 7 (Flagler 2026-05-28) — Lead Information section.
  insurance_obtained_by_user_id?: number
  pa_completed_by_user_id?: number
  closer_assist_user_id?: number
  finances_disclosed_by_user_id?: number
  pitch_1?: string
  pitch_2?: string
  pitch_1_by_user_id?: number
  pitch_2_by_user_id?: number
  inbound_referral_org?: string
  comments?: string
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
  // Issue 8 (Flagler 2026-05-28) — Patient Details parity fields.
  preferred_name?: string
  is_transgender?: boolean
  guest_email?: string
  time_zone?: string
  patient_ssn_encrypted?: string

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
  plan_type?: string  // F6
  insurance_phone?: string  // F6
  policy_number?: string
  group_id?: string
  // Issue 10 (Flagler 2026-05-28): see LeadDetail interface above for split details.
  primary_subscriber?: string
  subscriber_name?: string
  subscriber_relationship?: string
  member_id?: string
  funding_type?: string
  subscriber_dob?: string
  subscriber_employer?: string

  // Secondary Insurance
  sec_insurance_provider?: string
  sec_subscriber_name?: string
  sec_member_id?: string
  sec_subscriber_relationship?: string
  sec_group_number?: string
  sec_subscriber_employer?: string
  sec_subscriber_dob?: string
  sec_plan_type?: string
  sec_provider_phone?: string
  // Issue 11 — mirror primary funding_type + verify_tx_link.
  sec_funding_type?: string
  sec_verify_tx_link?: string

  assessment_status?: string

  // Manager section — F10
  vob_approval?: string
  vob_approved_denied_by_user_id?: number
  vob_denial_reason?: string
  vob_approved?: boolean
  vob_approval_notes?: string
  minimum_amount_needed?: number
  submit_to_google?: boolean
  pa_approval_status?: string
  pa_reviewed_by_user_id?: number
  pa_approval_notes?: string
  program?: string
  file_priority?: string
  loss_qa?: boolean
  loss_review_by_user_id?: number

  // VOB workflow fields
  rx_bin?: string
  rx_pcn?: string
  rx_group?: string
  vob_pulled_by_user_id?: number
  vob_priority?: string
  vob_working?: boolean
  vob_pulled_date?: string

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
  admit_alert_facility?: string
  date_of_commitment?: string
  projected_admit_datetime?: string
  projected_loc?: string
  committed_length_of_stay?: string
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

  // Admit alert and VOB flags — JSONB keyed by facility slug
  facility_vob_flags?: Record<string, boolean>
  facility_admit_alerts?: Record<string, boolean>

  // HFA / Finance
  total_amount_collected?: number
  billing_account_number?: string
  amount_collected?: number
  date_processed?: string
  type_of_payment?: string
  processed_by_user_id?: number
  additional_funds_collected?: number
  hfa_discussed_for_travel?: boolean
  additional_funds_date?: string
  additional_funds_by_user_id?: number
  cost_hfa_travel?: number

  // Refer Out / INN Transfer
  refer_out_insurance_type?: string
  willing_to_travel?: string
  sa_or_mh?: string
  desired_loc?: string
  transferred_to?: string
  refer_out_note?: string
  is_refer_out?: boolean

  // Outbound Referral Detail
  outbound_referral_org?: string
  outbound_representative?: string
  outbound_referral_contact?: string
  step_down_referral_status?: string
  discharge_date?: string
  discharge_location?: string
  discharge_type?: string
  alumni_discharge_notes?: string

  // Business Development (legacy)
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
  // Issue 7 (Flagler 2026-05-28) — Lead Information section.
  insurance_obtained_by_user_id?: number
  pa_completed_by_user_id?: number
  closer_assist_user_id?: number
  finances_disclosed_by_user_id?: number
  pitch_1?: string
  pitch_2?: string
  pitch_1_by_user_id?: number
  pitch_2_by_user_id?: number
  inbound_referral_org?: string
  comments?: string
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
  // Patient-Inquiry fields (migration 115)
  qualifying_factors?: string[]
  how_did_you_hear?: string
  labels?: string[]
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

// Org-configurable picklist value (migration 125_crm_picklist_values)
export interface PicklistValue {
  id: string
  picklist_name: string
  value: string
  label: string
  display_order: number
  color: string | null
  is_default: boolean
  is_active: boolean
  is_system: boolean
  metadata_json: Record<string, any> | null
}

export interface PicklistBulkResponse {
  picklists: Record<string, PicklistValue[]>
}

// Bundle 4 — facility-options have a slimmer shape than the generic
// picklist values because they're sourced from the `facilities` table
// (org-scoped, first-class entities) rather than crm_picklist_values.
export interface FacilityOption {
  value: string
  label: string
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

  // Multipart uploads: omit Content-Type so the browser can set the
  // boundary. Throw early when no token — sending a multipart body with no
  // Authorization just wastes a network round-trip on a 401 the server will
  // surface as a cryptic "API-key auth is not allowed" message.
  private getFormDataHeaders(): HeadersInit {
    const token = authApi.getToken()
    if (!token) {
      throw new Error('Authentication required — please sign in again')
    }
    return { 'Authorization': `Bearer ${token}` }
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
      throw new Error('Failed to fetch prospects')
    }

    return response.json()
  }

  /**
   * Get "My Leads" dashboard: leads owned/assigned to current user with activity-bucket counts.
   * Matches the Salesforce My Leads page.
   */
  async getMyLeads(params: {
    bucket?: string
    created?: 'week' | 'month' | 'quarter' | 'year' | 'all'
    owner?: 'me' | 'all'
    page?: number
    page_size?: number
  } = {}): Promise<{
    leads: LeadListItem[]
    buckets: {
      total: number
      no_activity: number
      idle: number
      no_upcoming: number
      overdue: number
      due_today: number
      upcoming: number
    }
    total: number
    page: number
    page_size: number
    total_pages: number
  }> {
    const qs = new URLSearchParams()
    if (params.bucket) qs.set('bucket', params.bucket)
    if (params.created) qs.set('created', params.created)
    if (params.owner) qs.set('owner', params.owner)
    if (params.page) qs.set('page', String(params.page))
    if (params.page_size) qs.set('page_size', String(params.page_size))

    const response = await apiFetch(`${this.baseUrl}/leads/my?${qs.toString()}`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to load My Prospects' }))
      throw new Error(error.detail || 'Failed to load My Prospects')
    }
    return response.json()
  }

  /** Bulk "Assign Label" — add a tag to many leads at once. */
  async bulkAssignLeadLabel(lead_ids: number[], tag: string): Promise<{ updated_count: number }> {
    const response = await apiFetch(`${this.baseUrl}/leads/bulk/assign-label`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({ lead_ids, tag }),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to assign label' }))
      throw new Error(error.detail || 'Failed to assign label')
    }
    return response.json()
  }

  /** Bulk "Send Email" — dispatches branded SES email to selected leads. */
  async bulkSendLeadEmail(
    lead_ids: number[],
    subject: string,
    body: string,
  ): Promise<{ sent_count: number; failed_count: number; skipped_no_email: number }> {
    const response = await apiFetch(`${this.baseUrl}/leads/bulk/send-email`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({ lead_ids, subject, body }),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to send email' }))
      throw new Error(error.detail || 'Failed to send email')
    }
    return response.json()
  }

  // ===========================================================================
  // SAVED LIST VIEWS (Salesforce "Recently Viewed" dropdown)
  // ===========================================================================

  async getListViews(): Promise<CRMListView[]> {
    const response = await apiFetch(`${this.baseUrl}/list-views`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to load list views')
    return response.json()
  }

  async createListView(data: {
    name: string
    filter_json: Record<string, any>
    column_config?: string[]
    sort_by?: string
    sort_order?: string
    is_default?: boolean
    is_shared?: boolean
  }): Promise<CRMListView> {
    const response = await apiFetch(`${this.baseUrl}/list-views`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to create view' }))
      throw new Error(err.detail || 'Failed to create view')
    }
    return response.json()
  }

  async updateListView(
    viewId: number,
    data: Partial<{
      name: string
      filter_json: Record<string, any>
      column_config: string[]
      sort_by: string
      sort_order: string
      is_default: boolean
      is_shared: boolean
    }>,
  ): Promise<CRMListView> {
    const response = await apiFetch(`${this.baseUrl}/list-views/${viewId}`, {
      method: 'PATCH',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to update view' }))
      throw new Error(err.detail || 'Failed to update view')
    }
    return response.json()
  }

  async deleteListView(viewId: number): Promise<void> {
    const response = await apiFetch(`${this.baseUrl}/list-views/${viewId}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    })
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to delete view' }))
      throw new Error(err.detail || 'Failed to delete view')
    }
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
      const error = await response.json().catch(() => ({ detail: 'Failed to create prospect' }))
      throw new Error(error.detail || 'Failed to create prospect')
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
      const error = await response.json().catch(() => ({ detail: 'Failed to bulk update prospects' }))
      throw new Error(error.detail || 'Failed to bulk update prospects')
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
      throw new Error('Failed to delete prospect')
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
      throw new Error('Failed to bulk delete prospects')
    }

    return response.json()
  }

  /**
   * Get soft-deleted leads (admin-only). Backs the Recycle Bin page.
   */
  async getDeletedLeads(params: { page?: number; page_size?: number } = {}): Promise<LeadsListResponse> {
    const qs = new URLSearchParams()
    if (params.page) qs.append('page', params.page.toString())
    if (params.page_size) qs.append('page_size', params.page_size.toString())

    const response = await apiFetch(`${this.baseUrl}/leads/deleted?${qs.toString()}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch deleted prospects')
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
      throw new Error('Failed to restore prospect')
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
      // Surface the status + body so debug logs from real users tell us
      // 401 vs 403 vs 404 vs 422 vs 500 instead of all collapsing into
      // "Failed to fetch prospect details" — we burned hours guessing.
      let detail = ''
      try {
        const body = await response.json()
        detail = body?.detail ? ` — ${typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)}` : ''
      } catch {
        detail = ''
      }
      throw new Error(`Failed to fetch prospect details (HTTP ${response.status})${detail}`)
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
      throw new Error('Failed to update prospect')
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
      throw new Error('Failed to fetch prospect calls')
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
      throw new Error('Failed to fetch prospect statuses')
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
      throw new Error('Failed to fetch prospect sources')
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

  // =========================================================================
  // OPPORTUNITIES
  // =========================================================================

  // Pipeline-leads list — what the "Leads" page renders. (Endpoint path stays
  // /opportunities/ — leads ARE opportunities server-side; only the client-
  // facing name was unified to "leads". Distinct from getLeads() above, which
  // hits the legacy /leads intake-table endpoint.)
  async getPipelineLeads(
    filters: OpportunitiesFilters = {},
    signal?: AbortSignal,
  ): Promise<OpportunitiesListResponse> {
    const params = new URLSearchParams()
    if (filters.page) params.append('page', String(filters.page))
    if (filters.page_size) params.append('page_size', String(filters.page_size))
    if (filters.search) params.append('search', filters.search)
    if (filters.stage_name) params.append('stage_name', filters.stage_name)
    if (filters.is_closed !== undefined) params.append('is_closed', String(filters.is_closed))
    if (filters.is_won !== undefined) params.append('is_won', String(filters.is_won))
    if (filters.lead_source) params.append('lead_source', filters.lead_source)
    if (filters.owner_user_id) params.append('owner_user_id', String(filters.owner_user_id))
    if (filters.sort_by) params.append('sort_by', filters.sort_by)
    if (filters.sort_order) params.append('sort_order', filters.sort_order)
    // dedup is a boolean — pass it explicitly so undefined doesn't fall
    // through to the backend default. Frontend default = true.
    params.append('dedup', String(filters.dedup ?? true))
    // hotlist is opt-in (backend default = false). Only send when the
    // caller explicitly requests it so the query string stays clean.
    if (filters.hotlist) params.append('hotlist', 'true')
    // --- advanced filters (2026-06-01) ---
    // Plural arrays → comma-joined, only when non-empty.
    if (filters.stage_names?.length) params.append('stage_names', filters.stage_names.join(','))
    if (filters.lead_sources?.length) params.append('lead_sources', filters.lead_sources.join(','))
    if (filters.owner_user_ids?.length) params.append('owner_user_ids', filters.owner_user_ids.map(String).join(','))
    if (filters.created_from) params.append('created_from', filters.created_from)
    if (filters.created_to) params.append('created_to', filters.created_to)
    if (filters.last_activity_from) params.append('last_activity_from', filters.last_activity_from)
    if (filters.last_activity_to) params.append('last_activity_to', filters.last_activity_to)
    if (filters.next_follow_up_from) params.append('next_follow_up_from', filters.next_follow_up_from)
    if (filters.next_follow_up_to) params.append('next_follow_up_to', filters.next_follow_up_to)
    // Tri-states: send when defined so `false` ("not verified") is distinct
    // from omitted ("any"). The backend keys its count cache on the 3-valued
    // token, so this distinction must survive the wire.
    if (filters.vob_verified !== undefined) params.append('vob_verified', String(filters.vob_verified))
    if (filters.admitted !== undefined) params.append('admitted', String(filters.admitted))
    if (filters.overdue) params.append('overdue', 'true')
    if (filters.is_hotlist !== undefined) params.append('is_hotlist', String(filters.is_hotlist))
    if (filters.is_manual_entry !== undefined) params.append('is_manual_entry', String(filters.is_manual_entry))
    // 2026-05-29: signal supports AbortController cancellation so the
    // Leads page can drop in-flight 3-4s queries when the user keeps
    // typing or switches filters. Without this, every keystroke after
    // the 300ms debounce queues another full query and React waits for
    // them all to resolve in order — feels like the page freezes.
    const response = await apiFetch(`${this.baseUrl}/opportunities/?${params}`, {
      headers: this.getHeaders(),
      signal,
    })
    if (!response.ok) throw new Error(`Failed to fetch leads: ${response.status}`)
    return response.json()
  }

  /** @deprecated Use getPipelineLeads. Thin alias kept for lingering callers. */
  async getOpportunities(
    filters: OpportunitiesFilters = {},
    signal?: AbortSignal,
  ): Promise<OpportunitiesListResponse> {
    return this.getPipelineLeads(filters, signal)
  }

  /** Distinct sources/states for the Leads advanced-filter dropdowns. */
  async getLeadsFilterOptions(): Promise<LeadsFilterOptions> {
    const response = await apiFetch(`${this.baseUrl}/opportunities/filter-options`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error(`Failed to fetch filter options: ${response.status}`)
    return response.json()
  }

  async createOpportunity(body: OpportunityCreate): Promise<OpportunityItem> {
    const response = await apiFetch(`${this.baseUrl}/opportunities/`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(body),
    })
    if (!response.ok) {
      const err = await response.json().catch(() => ({}))
      throw new Error(err?.detail || `Failed to create opportunity: ${response.status}`)
    }
    return response.json()
  }

  async getOpportunity(id: string): Promise<OpportunityItem> {
    const response = await apiFetch(`${this.baseUrl}/opportunities/${id}`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) {
      const err = await response.json().catch(() => ({}))
      throw new Error(err?.detail || `Failed to load opportunity: ${response.status}`)
    }
    return response.json()
  }

  async updateOpportunity(id: string, body: OpportunityUpdate): Promise<OpportunityItem> {
    const response = await apiFetch(`${this.baseUrl}/opportunities/${id}`, {
      method: 'PATCH',
      headers: this.getHeaders(),
      body: JSON.stringify(body),
    })
    if (!response.ok) throw new Error(`Failed to update opportunity: ${response.status}`)
    return response.json()
  }

  async deleteOpportunity(id: string): Promise<void> {
    const response = await apiFetch(`${this.baseUrl}/opportunities/${id}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error(`Failed to delete opportunity: ${response.status}`)
  }

  async restoreOpportunity(id: string): Promise<OpportunityItem> {
    const response = await apiFetch(`${this.baseUrl}/opportunities/${id}/restore`, {
      method: 'POST',
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error(`Failed to restore opportunity: ${response.status}`)
    return response.json()
  }

  // 2026-05-28 — rep self-assigns an unassigned lead. Returns the updated
  // opportunity (now with owner_user_id = current user). 409 means another
  // rep claimed it first — the detail includes who owns it.
  async claimOpportunity(id: string): Promise<OpportunityItem> {
    const response = await apiFetch(`${this.baseUrl}/opportunities/${id}/claim`, {
      method: 'POST',
      headers: this.getHeaders(),
    })
    if (!response.ok) {
      let detail: unknown = null
      try { detail = (await response.json())?.detail } catch { /* ignore */ }
      const err = new Error(
        typeof detail === 'string' ? detail :
        (detail as { message?: string })?.message ||
        `Failed to claim opportunity: ${response.status}`
      ) as Error & { status?: number; detail?: unknown }
      err.status = response.status
      err.detail = detail
      throw err
    }
    return response.json()
  }

  // =========================================================================
  // OPPORTUNITY CONTACT ROLES
  // =========================================================================

  async getContactRoles(oppId: string): Promise<ContactRoleItem[]> {
    const response = await apiFetch(`${this.baseUrl}/opportunities/${oppId}/contact-roles`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) return []
    const data = await response.json()
    return data.contact_roles || []
  }

  async addContactRole(oppId: string, body: { contact_id: string; relationship_type: string; is_primary?: boolean; notes?: string }): Promise<ContactRoleItem> {
    const response = await apiFetch(`${this.baseUrl}/opportunities/${oppId}/contact-roles`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(body),
    })
    if (!response.ok) {
      const err = await response.json().catch(() => ({}))
      throw new Error(err.detail || `Failed to add contact role: ${response.status}`)
    }
    return response.json()
  }

  async updateContactRole(oppId: string, roleId: string, body: { relationship_type?: string; is_primary?: boolean; notes?: string }): Promise<ContactRoleItem> {
    const response = await apiFetch(`${this.baseUrl}/opportunities/${oppId}/contact-roles/${roleId}`, {
      method: 'PATCH',
      headers: this.getHeaders(),
      body: JSON.stringify(body),
    })
    if (!response.ok) throw new Error(`Failed to update contact role: ${response.status}`)
    return response.json()
  }

  async removeContactRole(oppId: string, roleId: string): Promise<void> {
    const response = await apiFetch(`${this.baseUrl}/opportunities/${oppId}/contact-roles/${roleId}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error(`Failed to remove contact role: ${response.status}`)
  }

  async getOpportunitiesByStage(): Promise<OppStageStats[]> {
    const response = await apiFetch(`${this.baseUrl}/opportunities/stats/by-stage`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) return []
    return response.json()
  }

  // =========================================================================
  // PROSPECTS
  // =========================================================================

  async getProspects(filters: ProspectsFilters = {}): Promise<ProspectsListResponse> {
    const params = new URLSearchParams()
    if (filters.page) params.set('page', String(filters.page))
    if (filters.page_size) params.set('page_size', String(filters.page_size))
    if (filters.search) params.set('search', filters.search)
    if (filters.lead_source) params.set('lead_source', filters.lead_source)
    if (filters.owner_user_id) params.set('owner_user_id', String(filters.owner_user_id))
    if (filters.sort_by) params.set('sort_by', filters.sort_by)
    if (filters.sort_order) params.set('sort_order', filters.sort_order)
    // Hotlist is opt-in (backend default = false). Mirrors the
    // getOpportunities pattern.
    if (filters.hotlist) params.set('hotlist', 'true')
    const response = await apiFetch(`${this.baseUrl}/prospects/?${params}`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error(`Failed to fetch prospects: ${response.status}`)
    return response.json()
  }

  async createProspect(body: Record<string, unknown>): Promise<OpportunityItem> {
    const response = await apiFetch(`${this.baseUrl}/prospects/`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(body),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.detail || 'Failed to create prospect')
    }
    return response.json()
  }

  async getProspect(id: string): Promise<OpportunityItem> {
    const response = await apiFetch(`${this.baseUrl}/prospects/${id}`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error(`Failed to fetch prospect: ${response.status}`)
    return response.json()
  }

  async updateProspect(id: string, body: OpportunityUpdate): Promise<OpportunityItem> {
    const response = await apiFetch(`${this.baseUrl}/prospects/${id}`, {
      method: 'PATCH',
      headers: this.getHeaders(),
      body: JSON.stringify(body),
    })
    if (!response.ok) throw new Error(`Failed to update prospect: ${response.status}`)
    return response.json()
  }

  async deleteProspect(id: string): Promise<void> {
    const response = await apiFetch(`${this.baseUrl}/prospects/${id}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error(`Failed to delete prospect: ${response.status}`)
  }

  async restoreProspect(id: string): Promise<OpportunityItem> {
    const response = await apiFetch(`${this.baseUrl}/prospects/${id}/restore`, {
      method: 'POST',
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error(`Failed to restore prospect: ${response.status}`)
    return response.json()
  }

  async convertProspectToOpportunity(id: string): Promise<OpportunityItem> {
    const response = await apiFetch(`${this.baseUrl}/prospects/${id}/convert`, {
      method: 'POST',
      headers: this.getHeaders(),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.detail || 'Failed to convert prospect')
    }
    return response.json()
  }

  // ── Facility Access ────────────────────────────────────────────────────

  async getMyFacilities(): Promise<string[]> {
    const response = await apiFetch(`${this.baseUrl}/my-facilities`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) return []
    return response.json()
  }

  /**
   * Fetch all org-configurable picklists in one call.
   * Response keyed by picklist_name (e.g. 'lead_status', 'pipeline_stage').
   */
  async getPicklists(): Promise<PicklistBulkResponse> {
    const response = await apiFetch(`${this.baseUrl}/picklists`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch picklists')
    }

    return response.json()
  }

  /**
   * Fetch the calling org's facilities, formatted as picklist options.
   * Distinct from getPicklists() because facilities are entities, not
   * picklist values — see backend list_facility_options docstring.
   */
  async getFacilityOptions(): Promise<FacilityOption[]> {
    const response = await apiFetch(`${this.baseUrl}/picklists/facility-options`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) return []
    return response.json()
  }

  // Workflow Rules CRUD
  async getWorkflowRules(): Promise<WorkflowRule[]> {
    const r = await apiFetch(`${this.baseUrl}/workflows`, { headers: this.getHeaders() })
    if (!r.ok) return []
    return r.json()
  }

  async createWorkflowRule(data: Omit<WorkflowRule, 'id' | 'execution_count' | 'last_executed_at' | 'created_at'>): Promise<WorkflowRule> {
    const r = await apiFetch(`${this.baseUrl}/workflows`, { method: 'POST', headers: this.getHeaders(), body: JSON.stringify(data) })
    if (!r.ok) { const e = await r.json().catch(() => ({})); throw new Error(e.detail || 'Failed') }
    return r.json()
  }

  async updateWorkflowRule(id: string, data: Partial<WorkflowRule>): Promise<WorkflowRule> {
    const r = await apiFetch(`${this.baseUrl}/workflows/${id}`, { method: 'PATCH', headers: this.getHeaders(), body: JSON.stringify(data) })
    if (!r.ok) throw new Error('Failed to update rule')
    return r.json()
  }

  async deleteWorkflowRule(id: string): Promise<void> {
    await apiFetch(`${this.baseUrl}/workflows/${id}`, { method: 'DELETE', headers: this.getHeaders() })
  }

  // Picklist CRUD
  async createPicklistValue(data: { name: string; value: string; label: string; display_order?: number; color?: string; is_default?: boolean }): Promise<PicklistValue> {
    const r = await apiFetch(`${this.baseUrl}/picklists`, { method: 'POST', headers: this.getHeaders(), body: JSON.stringify(data) })
    if (!r.ok) throw new Error('Failed to create picklist value')
    return r.json()
  }

  async updatePicklistValue(id: string, data: Partial<{ value: string; label: string; display_order: number; color: string; is_default: boolean; is_active: boolean; metadata_json: Record<string, any> }>): Promise<PicklistValue> {
    const r = await apiFetch(`${this.baseUrl}/picklists/${id}`, { method: 'PATCH', headers: this.getHeaders(), body: JSON.stringify(data) })
    if (!r.ok) throw new Error('Failed to update picklist value')
    return r.json()
  }

  async deletePicklistValue(id: string): Promise<void> {
    await apiFetch(`${this.baseUrl}/picklists/${id}`, { method: 'DELETE', headers: this.getHeaders() })
  }

  async getPicklistNames(): Promise<string[]> {
    const r = await apiFetch(`${this.baseUrl}/picklists/names`, { headers: this.getHeaders() })
    if (!r.ok) return []
    return r.json()
  }

  // Custom Field Definition CRUD
  async getCustomFieldDefs(objectType?: string): Promise<CustomFieldDef[]> {
    const params = objectType ? `?object_type=${objectType}` : ''
    const r = await apiFetch(`${this.baseUrl}/custom-fields${params}`, { headers: this.getHeaders() })
    if (!r.ok) return []
    return r.json()
  }

  async createCustomFieldDef(data: { object_type: string; field_name: string; field_type: string; field_label: string; options?: string[]; section_name?: string; display_order?: number; is_required?: boolean }): Promise<CustomFieldDef> {
    const r = await apiFetch(`${this.baseUrl}/custom-fields`, { method: 'POST', headers: this.getHeaders(), body: JSON.stringify(data) })
    if (!r.ok) { const e = await r.json().catch(() => ({})); throw new Error(e.detail || 'Failed') }
    return r.json()
  }

  async deleteCustomFieldDef(id: string): Promise<void> {
    await apiFetch(`${this.baseUrl}/custom-fields/${id}`, { method: 'DELETE', headers: this.getHeaders() })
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

  // ── CRM-native dashboard & activity analytics ──────────────────

  async getConversionTimeseries(dateFrom: string, dateTo: string, interval: string = 'week'): Promise<ConversionTimeseries> {
    const params = new URLSearchParams({ date_from: dateFrom, date_to: dateTo, interval })
    const response = await apiFetch(`${this.baseUrl}/analytics/conversion-timeseries?${params}`, { headers: this.getHeaders() })
    if (!response.ok) throw new Error('Failed to fetch conversion timeseries')
    return response.json()
  }

  async getLeadGeographic(dateFrom: string, dateTo: string): Promise<LeadGeographicAnalytics> {
    const params = new URLSearchParams({ date_from: dateFrom, date_to: dateTo })
    const response = await apiFetch(`${this.baseUrl}/analytics/lead-geographic?${params}`, { headers: this.getHeaders() })
    if (!response.ok) throw new Error('Failed to fetch prospect geographic analytics')
    return response.json()
  }

  async getActivitySummary(dateFrom: string, dateTo: string): Promise<ActivitySummary> {
    const params = new URLSearchParams({ date_from: dateFrom, date_to: dateTo })
    const response = await apiFetch(`${this.baseUrl}/analytics/activity-summary?${params}`, { headers: this.getHeaders() })
    if (!response.ok) throw new Error('Failed to fetch activity summary')
    return response.json()
  }

  async getActivityTimeseries(dateFrom: string, dateTo: string, interval: string = 'week'): Promise<ActivityTimeseries> {
    const params = new URLSearchParams({ date_from: dateFrom, date_to: dateTo, interval })
    const response = await apiFetch(`${this.baseUrl}/analytics/activity-timeseries?${params}`, { headers: this.getHeaders() })
    if (!response.ok) throw new Error('Failed to fetch activity timeseries')
    return response.json()
  }

  async getTeamPerformance(dateFrom: string, dateTo: string): Promise<TeamPerformance> {
    const params = new URLSearchParams({ date_from: dateFrom, date_to: dateTo })
    const response = await apiFetch(`${this.baseUrl}/analytics/team-performance?${params}`, { headers: this.getHeaders() })
    if (!response.ok) throw new Error('Failed to fetch team performance')
    return response.json()
  }

  async getStageTransitions(dateFrom: string, dateTo: string): Promise<StageTransitions> {
    const params = new URLSearchParams({ date_from: dateFrom, date_to: dateTo })
    const response = await apiFetch(`${this.baseUrl}/analytics/stage-transitions?${params}`, { headers: this.getHeaders() })
    if (!response.ok) throw new Error('Failed to fetch stage transitions')
    return response.json()
  }

  async getPipelineForecast(): Promise<PipelineForecast> {
    const r = await apiFetch(`${this.baseUrl}/analytics/pipeline-forecast`, { headers: this.getHeaders() })
    if (!r.ok) throw new Error('Failed to fetch forecast')
    return r.json()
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
   * Promote a saved eligibility check into a CRMVOBRecord in the biller queue.
   * Called from the Run VOB modal's "Add to VOB Queue" button.
   */
  async addCheckToVobQueue(leadId: number, checkId: string): Promise<VobRecord> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/vobs/from-check/${checkId}`, {
      method: 'POST',
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to add VOB to queue' }))
      throw new Error(error.detail || 'Failed to add VOB to queue')
    }

    return response.json()
  }

  /**
   * List CRMVOBRecord rows for a lead (queue items associated with this prospect).
   */
  async listLeadVobs(leadId: number): Promise<{ vobs: VobRecord[]; total: number }> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/vobs?page=1&page_size=50`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to load VOB records')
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
  // ORG CRM CONFIG
  // =========================================================================

  async getCrmConfig(): Promise<CrmOrgConfig> {
    try {
      const response = await apiFetch(`${this.baseUrl}/config`, {
        headers: this.getHeaders(),
      })
      if (!response.ok) return { skip_prospect_stage: false, disable_lead_delete: false, quarterly_admit_target: 18, user_role: 'member' }
      return response.json()
    } catch {
      return { skip_prospect_stage: false, disable_lead_delete: false, quarterly_admit_target: 18, user_role: 'member' }
    }
  }

  // =========================================================================
  // CRM Home bundle (perf Win 4)
  // =========================================================================
  // Single round-trip replacement for the 8 parallel calls CRMHome used to
  // fire on mount. Each sub-result mirrors the shape of the original
  // endpoint, with null when that sub-call errored. Caller handles null
  // the same way the old `.catch(() => null)` chain did.
  async getHomeBundle(params: {
    quarter_start?: string
    today?: string
    spark_from?: string
    spark_interval?: 'day' | 'week' | 'month'
    my_tasks_page_size?: number
    my_leads_page_size?: number
  } = {}): Promise<{
    analytics_overall: CRMAnalytics | null
    analytics_quarter: CRMAnalytics | null
    my_tasks: { tasks: CRMTask[]; total?: number; has_more?: boolean } | null
    task_stats: TaskStats | null
    contact_stats: ContactStats | null
    my_leads: any | null
    conversion_spark7: { interval: string; series: Array<{ period: string; total_leads: number; contacted: number; vob_verified: number; admitted: number; contact_rate: number; vob_rate: number; admit_rate: number }> } | null
    opps_by_stage: Array<{ stage_name: string; count: number; total_amount: number }> | null
  }> {
    const qs = new URLSearchParams()
    if (params.quarter_start) qs.append('quarter_start', params.quarter_start)
    if (params.today) qs.append('today', params.today)
    if (params.spark_from) qs.append('spark_from', params.spark_from)
    if (params.spark_interval) qs.append('spark_interval', params.spark_interval)
    if (params.my_tasks_page_size) qs.append('my_tasks_page_size', String(params.my_tasks_page_size))
    if (params.my_leads_page_size) qs.append('my_leads_page_size', String(params.my_leads_page_size))
    const url = qs.toString()
      ? `${this.baseUrl}/home/bundle?${qs}`
      : `${this.baseUrl}/home/bundle`
    const response = await apiFetch(url, { headers: this.getHeaders() })
    if (!response.ok) {
      // Bundle failure means the whole page would be blank if we threw —
      // return all-nulls and let the existing per-widget null handling
      // in CRMHome render its empty states. Less catastrophic than a
      // top-level uncaught exception.
      return {
        analytics_overall: null,
        analytics_quarter: null,
        my_tasks: null,
        task_stats: null,
        contact_stats: null,
        my_leads: null,
        conversion_spark7: null,
        opps_by_stage: null,
      }
    }
    return response.json()
  }

  // =========================================================================
  // SELLER HUB — Signals, Quota, Narration
  // =========================================================================

  async getSignals(): Promise<SignalsResponse> {
    try {
      const response = await apiFetch(`${this.baseUrl}/signals`, { headers: this.getHeaders() })
      if (!response.ok) return { signals: [] }
      return response.json()
    } catch {
      return { signals: [] }
    }
  }

  async getQuota(): Promise<QuotaResponse> {
    const qMonth = Math.floor(new Date().getMonth() / 3) * 3
    const qStart = new Date(new Date().getFullYear(), qMonth, 1)
    const qEnd = new Date(new Date().getFullYear(), qMonth + 3, 1)
    const defaultQLen = Math.round((qEnd.getTime() - qStart.getTime()) / 86400000)
    const defaultQ = `Q${Math.floor(new Date().getMonth() / 3) + 1}`
    const fallback: QuotaResponse = { target: 18, current: 0, days_left: 0, quarter_length: defaultQLen, quarter: defaultQ, progress_pct: 0, pace_delta: 0, weekly: [] }
    try {
      const response = await apiFetch(`${this.baseUrl}/quota`, { headers: this.getHeaders() })
      if (!response.ok) return fallback
      return response.json()
    } catch {
      return fallback
    }
  }

  async getNarration(): Promise<NarrationResponse> {
    try {
      const response = await apiFetch(`${this.baseUrl}/narration`, { headers: this.getHeaders() })
      if (!response.ok) return { narration: '', source: 'error' }
      return response.json()
    } catch {
      return { narration: '', source: 'error' }
    }
  }

  /** Fetch the org's CRM config (settings + role). Mirrors GET /crm/config.
   *  Modals that need to surface org-level email/contact defaults (e.g.
   *  ReferOutModal's "BD will be notified at X" hint) call this on mount.
   *  Returns an empty object on error so callers can use safe defaults. */
  async getConfig(): Promise<{
    skip_prospect_stage?: boolean
    disable_lead_delete?: boolean
    facility_contact_email?: string
    business_development_email?: string
    quarterly_admit_target?: number
    user_role?: string
  }> {
    try {
      const response = await apiFetch(`${this.baseUrl}/config`, { headers: this.getHeaders() })
      if (!response.ok) return {}
      return response.json()
    } catch {
      return {}
    }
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
  // VOB RECORDS (child records per lead, Salesforce-parity VOBs related list)
  // =========================================================================

  async getLeadVOBs(leadId: number): Promise<VOBListResponse> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/vobs`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to fetch VOB records')
    return response.json()
  }

  async createLeadVOB(leadId: number, data: VOBCreateRequest): Promise<VOBRecord> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/vobs`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.detail || 'Failed to create VOB')
    }
    return response.json()
  }

  async updateLeadVOB(
    leadId: number,
    vobId: string,
    data: VOBUpdateRequest,
  ): Promise<VOBRecord> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/vobs/${vobId}`, {
      method: 'PATCH',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.detail || 'Failed to update VOB')
    }
    return response.json()
  }

  async deleteLeadVOB(leadId: number, vobId: string): Promise<void> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/vobs/${vobId}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to delete VOB')
  }

  // =========================================================================
  // PRE-SCREEN RECORDS
  // =========================================================================

  async getLeadPreScreens(leadId: number): Promise<PreScreenRecord[]> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/pre-screens`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to fetch pre-screens')
    return response.json()
  }

  async createLeadPreScreen(leadId: number, data: PreScreenCreateRequest): Promise<PreScreenRecord> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/pre-screens`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.detail || 'Failed to create pre-screen')
    }
    return response.json()
  }

  async updateLeadPreScreen(leadId: number, prescreenId: string, data: PreScreenUpdateRequest): Promise<PreScreenRecord> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/pre-screens/${prescreenId}`, {
      method: 'PATCH',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.detail || 'Failed to update pre-screen')
    }
    return response.json()
  }

  async sendPreScreenToClinical(leadId: number, prescreenId: string, assignedClinicalUserId?: number | null): Promise<PreScreenRecord> {
    // assignedClinicalUserId is optional — when omitted the backend routes the
    // notification to all org admins/owners and skips task creation. Legacy
    // callers that still want to pin a specific reviewer can pass an id.
    const body: { assigned_clinical_user_id?: number } = {}
    if (assignedClinicalUserId != null) {
      body.assigned_clinical_user_id = assignedClinicalUserId
    }
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/pre-screens/${prescreenId}/send-to-clinical`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(body),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.detail || 'Failed to send to clinical')
    }
    return response.json()
  }

  async clearPreScreen(leadId: number, prescreenId: string): Promise<PreScreenRecord> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/pre-screens/${prescreenId}/clear`, {
      method: 'POST',
      headers: this.getHeaders(),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.detail || 'Failed to clear pre-screen')
    }
    return response.json()
  }

  // =========================================================================
  // LEAD FOLLOWERS (Follow / Unfollow)
  // =========================================================================

  async followLead(leadId: number): Promise<FollowStatusResponse> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/follow`, {
      method: 'POST',
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to follow prospect')
    return response.json()
  }

  async unfollowLead(leadId: number): Promise<FollowStatusResponse> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/follow`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to unfollow prospect')
    return response.json()
  }

  async getFollowStatus(leadId: number): Promise<FollowStatusResponse> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/follow/status`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to get follow status')
    return response.json()
  }

  // =========================================================================
  // INTERNAL MESSENGER (Lead-scoped chat rooms)
  // =========================================================================

  async getOrCreateLeadChatRoom(leadId: number): Promise<LeadChatRoomResponse> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/messenger/room`, {
      method: 'POST',
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to get/create chat room')
    return response.json()
  }

  async getLeadMessages(leadId: number, opts?: { limit?: number; beforeId?: number }): Promise<MessengerMessage[]> {
    const params = new URLSearchParams()
    if (opts?.limit) params.set('limit', String(opts.limit))
    if (opts?.beforeId) params.set('before_id', String(opts.beforeId))
    const qs = params.toString() ? `?${params}` : ''
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/messenger/messages${qs}`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to fetch messages')
    return response.json()
  }

  async sendLeadMessage(leadId: number, content: string): Promise<MessengerMessage> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/messenger/messages`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({ content }),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.detail || 'Failed to send message')
    }
    return response.json()
  }

  async addLeadMessengerMembers(leadId: number, userIds: number[]): Promise<{ added: number; member_count: number }> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/messenger/room/members`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({ user_ids: userIds }),
    })
    if (!response.ok) throw new Error('Failed to add member')
    return response.json()
  }

  // =========================================================================
  // VOB QUEUE DASHBOARD
  // =========================================================================

  async getVOBQueue(filters?: {
    status?: string
    facility_name?: string
    pulled_by_user_id?: number
    file_priority?: string
    date_from?: string
    date_to?: string
    page?: number
    page_size?: number
    sort_by?: string
    sort_order?: string
  }): Promise<VOBQueueResponse> {
    const params = new URLSearchParams()
    if (filters?.status) params.append('status', filters.status)
    if (filters?.facility_name) params.append('facility_name', filters.facility_name)
    if (filters?.pulled_by_user_id) params.append('pulled_by_user_id', String(filters.pulled_by_user_id))
    if (filters?.file_priority) params.append('file_priority', filters.file_priority)
    if (filters?.date_from) params.append('date_from', filters.date_from)
    if (filters?.date_to) params.append('date_to', filters.date_to)
    params.append('page', String(filters?.page || 1))
    params.append('page_size', String(filters?.page_size || 50))
    if (filters?.sort_by) params.append('sort_by', filters.sort_by)
    if (filters?.sort_order) params.append('sort_order', filters.sort_order)

    const response = await apiFetch(`${this.baseUrl}/vob-queue?${params.toString()}`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to fetch VOB queue')
    return response.json()
  }

  async getVOBDetail(vobId: string): Promise<VOBDetailResponse> {
    const response = await apiFetch(`${this.baseUrl}/vob-queue/${vobId}`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to fetch VOB detail')
    return response.json()
  }

  async downloadVobPdf(vobId: string): Promise<Blob> {
    const response = await apiFetch(`${this.baseUrl}/vob-queue/${vobId}/pdf`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to generate VOB PDF')
    return response.blob()
  }

  async parseVobPdf(leadId: number, vobId: string, file: File): Promise<VOBParsePDFResponse> {
    if (!vobId?.trim() || vobId === 'undefined') {
      throw new Error('VOB record not loaded yet — try again in a moment')
    }
    const formData = new FormData()
    formData.append('file', file)
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/vobs/${vobId}/parse-pdf`, {
      method: 'POST',
      headers: this.getFormDataHeaders(),
      body: formData,
      signal: AbortSignal.timeout(45_000),
    })
    if (!response.ok) {
      const ct = response.headers.get('content-type') || ''
      const body = ct.includes('application/json')
        ? await response.json().catch(() => ({}))
        : { detail: (await response.text().catch(() => '')).slice(0, 200) }
      throw new Error(body.detail || `Failed to parse VOB PDF (HTTP ${response.status})`)
    }
    return response.json()
  }

  async applyParsedVobPdf(leadId: number, vobId: string, data: ApplyParsedPDFRequest): Promise<VOBRecord> {
    if (!vobId?.trim() || vobId === 'undefined') {
      throw new Error('VOB record not loaded yet — try again in a moment')
    }
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/vobs/${vobId}/apply-parsed`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
      signal: AbortSignal.timeout(30_000),
    })
    if (!response.ok) {
      const ct = response.headers.get('content-type') || ''
      const body = ct.includes('application/json')
        ? await response.json().catch(() => ({}))
        : { detail: (await response.text().catch(() => '')).slice(0, 200) }
      throw new Error(body.detail || `Failed to apply parsed VOB data (HTTP ${response.status})`)
    }
    return response.json()
  }

  async referOutLead(leadId: number, data: {
    referral_org: string
    representative?: string
    note?: string
    reason?: string
    recipient_email?: string
  }): Promise<{ lead_id: number; is_refer_out: boolean; outbound_referral_org: string }> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/refer-out`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })
    if (!response.ok) {
      const err = await response.json().catch(() => ({}))
      throw new Error(err.detail || 'Failed to refer out lead')
    }
    return response.json()
  }

  async getRecentPitchNotes(limit = 5): Promise<{ notes: PitchNoteSummary[]; total: number }> {
    const response = await apiFetch(`${this.baseUrl}/pitch-notes/recent?limit=${limit}`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) return { notes: [], total: 0 }
    return response.json()
  }

  async getVOBQueueMetrics(): Promise<VOBQueueMetrics> {
    const response = await apiFetch(`${this.baseUrl}/vob-queue/metrics`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to fetch VOB metrics')
    return response.json()
  }

  async claimVob(vobId: string): Promise<VOBClaimResponse> {
    const response = await apiFetch(`${this.baseUrl}/vob-records/${vobId}/claim`, {
      method: 'POST',
      headers: this.getHeaders(),
    })
    if (!response.ok) {
      const body = await response.json().catch(() => ({}))
      throw new Error(body.detail || 'Failed to claim VOB')
    }
    return response.json()
  }

  async unclaimVob(vobId: string): Promise<VOBClaimResponse> {
    const response = await apiFetch(`${this.baseUrl}/vob-records/${vobId}/unclaim`, {
      method: 'POST',
      headers: this.getHeaders(),
    })
    if (!response.ok) {
      const body = await response.json().catch(() => ({}))
      throw new Error(body.detail || 'Failed to unclaim VOB')
    }
    return response.json()
  }

  async bulkClaimVobs(vobIds: string[]): Promise<VOBBulkClaimResponse> {
    const response = await apiFetch(`${this.baseUrl}/vob-records/bulk-claim`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({ vob_ids: vobIds }),
    })
    if (!response.ok) {
      const body = await response.json().catch(() => ({}))
      throw new Error(body.detail || 'Failed to bulk-claim VOBs')
    }
    return response.json()
  }

  async updateVobStatus(leadId: number, vobId: string, status: string): Promise<VOBRecord> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/vobs/${vobId}`, {
      method: 'PATCH',
      headers: this.getHeaders(),
      body: JSON.stringify({ status }),
    })
    if (!response.ok) {
      const body = await response.json().catch(() => ({}))
      throw new Error(body.detail || 'Failed to update VOB status')
    }
    return response.json()
  }

  // =========================================================================
  // VOB FILE ATTACHMENTS
  // =========================================================================

  async getVOBFiles(leadId: number, vobId: string): Promise<FileRecord[]> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/vob-records/${vobId}/files`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) return []
    return response.json()
  }

  async uploadVOBFile(leadId: number, vobId: string, file: File, description?: string): Promise<FileRecord> {
    if (!vobId?.trim() || vobId === 'undefined') {
      throw new Error('VOB record not loaded yet — try again in a moment')
    }
    const formData = new FormData()
    formData.append('file', file)
    if (description) formData.append('description', description)

    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/vob-records/${vobId}/files`, {
      method: 'POST',
      headers: this.getFormDataHeaders(),
      body: formData,
      signal: AbortSignal.timeout(60_000),
    })
    if (!response.ok) {
      const ct = response.headers.get('content-type') || ''
      const body = ct.includes('application/json')
        ? await response.json().catch(() => ({}))
        : { detail: (await response.text().catch(() => '')).slice(0, 200) }
      throw new Error(body.detail || `Failed to upload VOB file (HTTP ${response.status})`)
    }
    return response.json()
  }

  async deleteVOBFile(leadId: number, vobId: string, fileId: string): Promise<void> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/vob-records/${vobId}/files/${fileId}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to delete VOB file')
  }

  // =========================================================================
  // TEAM GROUPS (@mention groups)
  // =========================================================================

  async getTeamGroups(includeInactive = false): Promise<TeamGroup[]> {
    const params = includeInactive ? '?include_inactive=true' : ''
    const response = await apiFetch(`${this.baseUrl}/team-groups${params}`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) return []
    return response.json()
  }

  async createTeamGroup(data: { name: string; description?: string }): Promise<TeamGroup> {
    const response = await apiFetch(`${this.baseUrl}/team-groups`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })
    if (!response.ok) {
      const e = await response.json().catch(() => ({}))
      throw new Error(e.detail || 'Failed to create team group')
    }
    return response.json()
  }

  async updateTeamGroup(id: number, data: { name?: string; description?: string; is_active?: boolean }): Promise<TeamGroup> {
    const response = await apiFetch(`${this.baseUrl}/team-groups/${id}`, {
      method: 'PATCH',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })
    if (!response.ok) throw new Error('Failed to update team group')
    return response.json()
  }

  async deleteTeamGroup(id: number): Promise<void> {
    await apiFetch(`${this.baseUrl}/team-groups/${id}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    })
  }

  async getTeamGroupMembers(groupId: number): Promise<TeamGroupMember[]> {
    const response = await apiFetch(`${this.baseUrl}/team-groups/${groupId}/members`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) return []
    return response.json()
  }

  async addTeamGroupMembers(groupId: number, userIds: number[]): Promise<{ added: number; skipped_invalid: number; skipped_duplicate: number }> {
    const response = await apiFetch(`${this.baseUrl}/team-groups/${groupId}/members`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({ user_ids: userIds }),
    })
    if (!response.ok) throw new Error('Failed to add members')
    return response.json()
  }

  async removeTeamGroupMember(groupId: number, userId: number): Promise<void> {
    await apiFetch(`${this.baseUrl}/team-groups/${groupId}/members/${userId}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    })
  }

  // =========================================================================
  // ADMIT READINESS
  // =========================================================================

  async getAdmitReadiness(leadId: number): Promise<AdmitReadiness> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/admit-readiness`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to fetch admit readiness')
    return response.json()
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

  async sendLeadEmail(leadId: number, data: { subject: string; body: string }): Promise<{ success: boolean; note_id?: string; error?: string }> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/email`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.detail || 'Failed to send email')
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

  // =========================================================================
  // FILE ATTACHMENTS
  // =========================================================================

  async getLeadFiles(leadId: number): Promise<LeadFile[]> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/files`, { headers: this.getHeaders() })
    if (!response.ok) return []
    return response.json()
  }

  async uploadLeadFile(leadId: number, file: File, description?: string): Promise<LeadFile> {
    const formData = new FormData()
    formData.append('file', file)
    if (description) formData.append('description', description)
    const headers = { ...this.getHeaders() }
    delete (headers as any)['Content-Type'] // Let browser set multipart boundary
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/files`, {
      method: 'POST',
      headers,
      body: formData,
    })
    if (!response.ok) {
      const err = await response.json().catch(() => ({}))
      throw new Error(err.detail || 'Failed to upload file')
    }
    return response.json()
  }

  async deleteLeadFile(leadId: number, fileId: string): Promise<void> {
    await apiFetch(`${this.baseUrl}/leads/${leadId}/files/${fileId}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    })
  }

  // =========================================================================
  // TIMELINE & FIELD HISTORY
  // =========================================================================

  async getLeadTimeline(leadId: number, page = 1, pageSize = 50): Promise<TimelineResponse> {
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/timeline?page=${page}&page_size=${pageSize}`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to fetch timeline')
    return response.json()
  }

  async getLeadFieldHistory(leadId: number, field?: string, page = 1, pageSize = 50): Promise<FieldHistoryResponse> {
    const params = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
    if (field) params.append('field', field)
    const response = await apiFetch(`${this.baseUrl}/leads/${leadId}/field-history?${params}`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to fetch field history')
    return response.json()
  }

  // =========================================================================
  // CSV EXPORT
  // =========================================================================

  async exportLeadsCsv(filters: {
    status?: string
    vob_verified?: boolean
    admitted?: boolean
    lead_source?: string
    campaign_id?: number
    assigned_to?: number
    search?: string
    date_from?: string
    date_to?: string
  } = {}): Promise<void> {
    const params = new URLSearchParams()
    if (filters.status) params.append('status', filters.status)
    if (filters.vob_verified != null) params.append('vob_verified', String(filters.vob_verified))
    if (filters.admitted != null) params.append('admitted', String(filters.admitted))
    if (filters.lead_source) params.append('lead_source', filters.lead_source)
    if (filters.campaign_id) params.append('campaign_id', String(filters.campaign_id))
    if (filters.assigned_to) params.append('assigned_to', String(filters.assigned_to))
    if (filters.search) params.append('search', filters.search)
    if (filters.date_from) params.append('date_from', filters.date_from)
    if (filters.date_to) params.append('date_to', filters.date_to)

    const response = await apiFetch(`${this.baseUrl}/leads/export/csv?${params.toString()}`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to export prospects')

    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `prospects_export_${new Date().toISOString().slice(0, 10)}.csv`
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
  }

  // =========================================================================
  // CALL NOTES ANALYTICS
  // =========================================================================

  async getCallNotesAnalytics(days: number = 180, includeTrends: boolean = true): Promise<CallNotesAnalyticsData> {
    const params = new URLSearchParams()
    params.append('days', String(days))
    if (includeTrends) params.append('include_trends', 'true')
    const response = await apiFetch(`${this.baseUrl}/call-notes/analytics?${params.toString()}`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to fetch call notes analytics')
    return response.json()
  }

  async getCallNotesTimeseries(days: number = 180, interval: 'week' | 'month' = 'week'): Promise<CallNotesTimeseriesData> {
    const params = new URLSearchParams()
    params.append('days', String(days))
    params.append('interval', interval)
    const response = await apiFetch(`${this.baseUrl}/call-notes/timeseries?${params.toString()}`, {
      headers: this.getHeaders(),
    })
    if (!response.ok) throw new Error('Failed to fetch call notes timeseries')
    return response.json()
  }

  // =========================================================================
  // SETTINGS — Notification Prefs, Org Config, Email Templates
  // =========================================================================

  async getNotificationPrefs(): Promise<NotificationPrefItem[]> {
    const r = await apiFetch(`${this.baseUrl}/settings/notification-prefs`, { headers: this.getHeaders() })
    if (!r.ok) return []
    return r.json()
  }

  async updateNotificationPrefs(prefs: { event_type: string; in_app_enabled?: boolean; email_enabled?: boolean }[]): Promise<NotificationPrefItem[]> {
    const r = await apiFetch(`${this.baseUrl}/settings/notification-prefs`, {
      method: 'PATCH', headers: this.getHeaders(), body: JSON.stringify({ prefs }),
    })
    if (!r.ok) throw new Error('Failed to update notification preferences')
    return r.json()
  }

  async updateOrgConfig(config: {
    skip_prospect_stage?: boolean
    disable_lead_delete?: boolean
    facility_contact_email?: string | null
    business_development_email?: string | null
    quarterly_admit_target?: number
  }): Promise<Record<string, unknown>> {
    const r = await apiFetch(`${this.baseUrl}/settings/org-config`, {
      method: 'PATCH', headers: this.getHeaders(), body: JSON.stringify(config),
    })
    if (!r.ok) throw new Error('Failed to update org config')
    return r.json()
  }

  async getEmailTemplates(type?: string): Promise<EmailTemplateItem[]> {
    const params = type ? `?type=${type}` : ''
    const r = await apiFetch(`${this.baseUrl}/settings/email-templates${params}`, { headers: this.getHeaders() })
    if (!r.ok) return []
    return r.json()
  }

  async createEmailTemplate(data: { template_type: string; facility_name?: string; subject: string; body_html: string }): Promise<EmailTemplateItem> {
    const r = await apiFetch(`${this.baseUrl}/settings/email-templates`, {
      method: 'POST', headers: this.getHeaders(), body: JSON.stringify(data),
    })
    if (!r.ok) { const e = await r.json().catch(() => ({})); throw new Error(e.detail || 'Failed to create template') }
    return r.json()
  }

  async updateEmailTemplate(id: number, data: { subject?: string; body_html?: string; facility_name?: string | null; is_active?: boolean }): Promise<EmailTemplateItem> {
    const r = await apiFetch(`${this.baseUrl}/settings/email-templates/${id}`, {
      method: 'PATCH', headers: this.getHeaders(), body: JSON.stringify(data),
    })
    if (!r.ok) throw new Error('Failed to update template')
    return r.json()
  }

  async deleteEmailTemplate(id: number): Promise<void> {
    await apiFetch(`${this.baseUrl}/settings/email-templates/${id}`, { method: 'DELETE', headers: this.getHeaders() })
  }

  async seedEmailTemplates(): Promise<{ seeded: number }> {
    const r = await apiFetch(`${this.baseUrl}/settings/email-templates/seed`, { method: 'POST', headers: this.getHeaders() })
    if (!r.ok) throw new Error('Failed to seed templates')
    return r.json()
  }

  async previewEmailTemplate(templateId: number, leadId: number): Promise<{ subject: string; body_html: string }> {
    const r = await apiFetch(`${this.baseUrl}/settings/email-templates/${templateId}/preview`, {
      method: 'POST', headers: this.getHeaders(), body: JSON.stringify({ lead_id: leadId }),
    })
    if (!r.ok) throw new Error('Failed to preview template')
    return r.json()
  }
}

// Types for CRM Org Config
export interface CrmOrgConfig {
  skip_prospect_stage: boolean
  disable_lead_delete: boolean
  quarterly_admit_target: number
  user_role: string  // owner | admin | member | biller | viewer
}

// Seller Hub — Signals
export interface Signal {
  kind: 'alert' | 'heads-up' | 'win'
  text: string
  action: string | null
  action_path: string | null
  priority: number
}

export interface SignalsResponse {
  signals: Signal[]
}

// Seller Hub — Quota
export interface QuotaWeek {
  week: string
  count: number
}

export interface QuotaResponse {
  target: number
  current: number
  days_left: number
  quarter_length: number
  quarter: string
  progress_pct: number
  pace_delta: number
  weekly: QuotaWeek[]
}

// Seller Hub — Narration
export interface NarrationResponse {
  narration: string
  source: 'claude' | 'template' | 'error'
}

// Pitch Notes
export interface PitchNoteSummary {
  id: string
  lead_id: number | null
  lead_name: string | null
  pitcher_name: string | null
  pitch_outcome: string | null
  content: string
  created_at: string
  user_name: string | null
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

// Workflow Rules
export interface WorkflowRule {
  id: string
  name: string
  description: string | null
  is_active: boolean
  trigger_field: string
  trigger_operator: string  // equals, not_equals, changed, any_change
  trigger_value: string | null
  action_type: string       // create_task, send_notification, change_field
  action_config: Record<string, unknown>
  execution_count: number
  last_executed_at: string | null
  created_at: string
}

// Pipeline Forecast
export interface ForecastStage {
  stage: string
  count: number
  probability: number
  weighted_count: number
}

export interface ForecastByOwner {
  user_id: number | null
  user_name: string
  stages: ForecastStage[]
}

export interface PipelineForecast {
  total_leads: number
  total_weighted: number
  by_stage: ForecastStage[]
  by_owner: ForecastByOwner[]
}

// Custom Field Definitions
export interface CustomFieldDef {
  id: string
  organization_id: string
  object_type: string  // lead, contact, account
  field_name: string
  field_type: string   // text, number, date, dropdown, multi_select, checkbox, currency
  field_label: string
  options: string[] | null
  section_name: string | null
  display_order: number
  is_required: boolean
  is_active: boolean
  created_at: string
}

// File Attachments
export interface LeadFile {
  id: string
  lead_id: number
  file_name: string
  file_size: number | null
  content_type: string | null
  description: string | null
  uploaded_by_user_id: number | null
  uploaded_by_name: string | null
  download_url: string | null
  created_at: string
}

// Timeline & Field History
export interface TimelineEntry {
  id: string
  entry_type: string  // "note", "task", "vob", "stage_change", "audit", "sms"
  timestamp: string
  summary: string
  user_id: number | null
  user_name: string | null
  metadata: Record<string, unknown> | null
}

export interface TimelineResponse {
  entries: TimelineEntry[]
  total: number
  has_more: boolean
}

export interface FieldChangeEntry {
  timestamp: string
  user_id: number | null
  user_name: string | null
  field: string
  old_value: string | null
  new_value: string | null
  action: string
}

export interface FieldHistoryResponse {
  field: string
  resource_type: string
  resource_id: string
  changes: FieldChangeEntry[]
  total: number
}

// Types for Tasks
export interface VOBRecord {
  id: string
  lead_id: number
  ben_eligibility_check_id: string | null
  pulled_by_user_id: number | null
  pulled_at: string | null
  insurance_provider: string | null
  member_id: string | null
  plan_type: string | null
  status: 'sent' | 'in_progress' | 'pending_approval' | 'approved' | 'approved_with_funds' | 'denied' | 'expired'
  priority: string | null
  deductible: number | null
  deductible_met: number | null
  out_of_pocket_max: number | null
  oop_met: number | null
  coinsurance_percent: number | null
  copay: number | null
  approved_by_user_id: number | null
  approved_at: string | null
  denial_reason: string | null
  approval_notes: string | null
  notes: string | null
  submit_to_google: boolean
  facility_name: string | null
  // Manager / Approval Chain
  pa_approval_status: string | null
  pa_reviewed_by_user_id: number | null
  pa_approval_notes: string | null
  program: string | null
  minimum_amount_needed: number | null
  file_priority: string | null
  loss_qa: boolean | null
  loss_review_by_user_id: number | null
  // ── Expanded policy + coverage fields (migration 193) ─────────────
  // Populated by the VOB PDF parser when a billing-company Salesforce
  // PDF is uploaded. Editable from the drawer; nullable on legacy rows.
  group_number: string | null
  payer_id: string | null
  funding_type: string | null
  insurance_phone: string | null
  claims_address: string | null
  effective_date: string | null
  term_date: string | null
  policy_comments: string | null
  remaining_deductible: number | null
  remaining_oop: number | null
  total_remaining_pr: number | null
  pr_comments: string | null
  auth_required: string | null
  auth_phone_number: string | null
  authorization_dept: string | null
  day_limits: string | null
  pre_cert_penalty: string | null
  coverage_detox: string | null
  coverage_detox_details: string | null
  coverage_residential: string | null
  coverage_residential_details: string | null
  coverage_php: string | null
  coverage_php_details: string | null
  coverage_iop: string | null
  coverage_iop_details: string | null
  coverage_op: string | null
  coverage_op_details: string | null
  coverage_comments: string | null
  insurance_rep: string | null
  reference_number: string | null
  verified_by: string | null
  verified_date_time: string | null
  // ── Remaining parser fields (migration 195) ───────────────────────
  // Populated by the VOB PDF parser; promoted to columns so the drawer
  // can render and edit them like any other VOB field instead of
  // requiring a parsed_pdf_data JSONB lookup.
  subscriber_ssn: string | null
  subscriber_relationship: string | null
  subscriber_address: string | null
  pharmacy_vendor: string | null
  pharmacy_vendor_phone: string | null
  date_of_last_cob: string | null
  aob_ptp: string | null
  is_primary_policy: string | null
  cobra: string | null
  plan_through_employer: string | null
  month_to_month_plan: string | null
  aca_plan: string | null
  vob_complete: string | null
  ded_applies_to_oop: string | null
  coins_apply_to_oop: string | null
  ua_covered: string | null
  freestanding_facility_covered: string | null
  plan_year_calendar_year: string | null
  individual_family_plan: string | null
  oon_fee_schedule: string | null
  preexisting_exclusions: string | null
  third_party_pricing: string | null
  dollar_limits: string | null
  ua_limits_restrictions: string | null
  ua_code_80305: string | null
  state_restrictions: string | null
  created_at: string
  updated_at: string | null
}

export interface VOBListResponse {
  vobs: VOBRecord[]
  total: number
}

export interface VOBCreateRequest {
  insurance_provider?: string
  member_id?: string
  plan_type?: string
  status?: 'draft' | 'sent' | 'in_progress' | 'pending_approval' | 'approved' | 'approved_with_funds' | 'denied' | 'expired'
  priority?: string
  deductible?: number
  deductible_met?: number
  out_of_pocket_max?: number
  oop_met?: number
  coinsurance_percent?: number
  copay?: number
  notes?: string
  facility_name?: string
  // Manager / Approval Chain
  pa_approval_status?: string
  pa_approval_notes?: string
  program?: string
  minimum_amount_needed?: number
  file_priority?: string
}

export interface VOBUpdateRequest extends Partial<VOBCreateRequest> {
  denial_reason?: string
  approval_notes?: string
  submit_to_google?: boolean
  approved?: boolean  // convenience flag — backend sets approved_by + approved_at
  // Manager / Approval Chain (additional update-only fields)
  pa_reviewed_by_user_id?: number
  loss_qa?: boolean
  loss_review_by_user_id?: number
  // ── Expanded policy + coverage fields (migration 193) ─────────────
  // Backend VOBUpdate schema accepts these; the drawer can PATCH any of
  // them inline. Keep optional/nullable since billers edit one field
  // at a time and the row may have legacy data.
  group_number?: string | null
  payer_id?: string | null
  funding_type?: string | null
  insurance_phone?: string | null
  claims_address?: string | null
  effective_date?: string | null
  term_date?: string | null
  policy_comments?: string | null
  remaining_deductible?: number | null
  remaining_oop?: number | null
  total_remaining_pr?: number | null
  pr_comments?: string | null
  auth_required?: string | null
  auth_phone_number?: string | null
  authorization_dept?: string | null
  day_limits?: string | null
  pre_cert_penalty?: string | null
  coverage_detox?: string | null
  coverage_detox_details?: string | null
  coverage_residential?: string | null
  coverage_residential_details?: string | null
  coverage_php?: string | null
  coverage_php_details?: string | null
  coverage_iop?: string | null
  coverage_iop_details?: string | null
  coverage_op?: string | null
  coverage_op_details?: string | null
  coverage_comments?: string | null
  insurance_rep?: string | null
  reference_number?: string | null
  verified_by?: string | null
  verified_date_time?: string | null
  // ── Remaining parser fields (migration 195) ───────────────────────
  subscriber_ssn?: string | null
  subscriber_relationship?: string | null
  subscriber_address?: string | null
  pharmacy_vendor?: string | null
  pharmacy_vendor_phone?: string | null
  date_of_last_cob?: string | null
  aob_ptp?: string | null
  is_primary_policy?: string | null
  cobra?: string | null
  plan_through_employer?: string | null
  month_to_month_plan?: string | null
  aca_plan?: string | null
  vob_complete?: string | null
  ded_applies_to_oop?: string | null
  coins_apply_to_oop?: string | null
  ua_covered?: string | null
  freestanding_facility_covered?: string | null
  plan_year_calendar_year?: string | null
  individual_family_plan?: string | null
  oon_fee_schedule?: string | null
  preexisting_exclusions?: string | null
  third_party_pricing?: string | null
  dollar_limits?: string | null
  ua_limits_restrictions?: string | null
  ua_code_80305?: string | null
  state_restrictions?: string | null
}

// VOB Queue Dashboard types
export interface VOBQueueItem {
  id: string
  lead_id: number
  ben_eligibility_check_id: string | null
  lead_name: string | null  // legacy: contact_name; prefer display_name
  lead_phone: string | null
  lead_status: string | null
  insurance_provider: string | null  // legacy raw value; prefer insurance_display_name
  member_id: string | null
  status: string
  priority: string | null
  facility_name: string | null
  pulled_by_user_id: number | null
  pulled_at: string | null
  approved_at: string | null
  file_priority: string | null
  pa_approval_status: string | null
  program: string | null
  notes: string | null
  deductible: number | null  // plan total
  out_of_pocket_max: number | null  // plan total
  is_active: boolean | null  // now bound to THIS VOB's linked eligibility check
  created_at: string
  updated_at: string | null
  // Server-resolved display fields
  display_name: string | null
  patient_name: string | null
  subscriber_name: string | null
  insurance_display_name: string | null
  deductible_met: number | null
  deductible_remaining: number | null
  oop_met: number | null
  oop_remaining: number | null
  ben_check_at: string | null
  data_source: 'ben' | 'pdf' | 'manual' | null
  matched_plan_status: string | null
}

export interface VOBQueueMetrics {
  total: number
  by_status: Record<string, number>
  by_facility: Record<string, number>
  by_priority: Record<string, number>
  stale_count: number
  avg_completion_hours: number | null
}

export interface VOBQueueResponse {
  vobs: VOBQueueItem[]
  total: number
  page: number
  page_size: number
  metrics: VOBQueueMetrics
}

export interface VOBClaimResponse {
  id: string
  pulled_by_user_id: number | null
  pulled_at: string | null
}

export interface VOBBulkClaimResponse {
  claimed: string[]
  skipped: Record<string, string>
}

// VOB Detail Drawer types
export interface BenEligibilitySummary {
  check_id: string
  check_date: string | null
  is_active: boolean | null
  coverage_status: string | null
  payer_name: string | null
  plan_name: string | null
  plan_type: string | null
  ind_deductible_total: number | null
  ind_deductible_met: number | null
  ind_deductible_remaining: number | null
  ind_oop_max: number | null
  ind_oop_met: number | null
  ind_oop_remaining: number | null
  copay_amount: number | null
  coinsurance_percent: number | null
  ind_deductible_oon_remaining: number | null
  ind_oop_oon_remaining: number | null
  fam_deductible_oon_remaining: number | null
  fam_oop_oon_remaining: number | null
  copay_oon_amount: number | null
  coinsurance_oon_percent: number | null
  mh_copay: number | null
  mh_coinsurance_percent: number | null
  mh_inpatient_days_remaining: number | null
  sa_copay: number | null
  sa_coinsurance_percent: number | null
  sa_detox_days_remaining: number | null
  residential_days_remaining: number | null
  prior_auth_required: boolean | null
  prior_auth_phone: string | null
  payer_notes: string | null
  subscriber_name: string | null
}

export interface LeadInsuranceContext {
  contact_name: string | null
  contact_phone: string | null
  contact_email: string | null
  patient_dob: string | null
  patient_gender: string | null
  patient_name: string | null
  insurance_name: string | null
  insurance_picklist: string | null
  policy_number: string | null
  group_id: string | null
  // Issue 10 (Flagler 2026-05-28): primary_subscriber semantically stored the
  // subscriber-relationship dropdown, not a name. Split into subscriber_name
  // (encrypted) + subscriber_relationship. primary_subscriber stays as a
  // read-through shim for one release.
  primary_subscriber: string | null
  subscriber_name: string | null
  subscriber_relationship: string | null
  member_id: string | null
  funding_type: string | null
  subscriber_dob: string | null
  subscriber_employer: string | null
  sec_insurance_provider: string | null
  sec_member_id: string | null
  sec_group_number: string | null
  facility_name: string | null
}

export interface VOBDetailResponse extends VOBRecord {
  lead_name: string | null
  lead_phone: string | null
  lead_status: string | null
  lead_context: LeadInsuranceContext | null
  ben_eligibility: BenEligibilitySummary | null
}

// VOB PDF Auto-Parse types
export interface VOBParsePDFResponse {
  parse_quality: 'full' | 'partial' | 'low' | 'error'
  fields_extracted: number
  fields_total: number
  sections: Record<string, Record<string, string>>
  field_map: Record<string, string>
  coverage_services: Record<string, { covered: string; hcpcs_code: string }>
  accreditations: Record<string, string>
  vob_updates: Record<string, any>
  lead_updates: Record<string, any>
  error?: string
}

export interface ApplyParsedPDFRequest {
  vob_updates: Record<string, any>
  lead_updates: Record<string, any>
  save_full_parsed?: boolean
  // Full parser output forwarded so the server can persist everything to
  // parsed_pdf_data JSONB — including fields that have no DB column today.
  field_map?: Record<string, string>
  sections?: Record<string, Record<string, string>>
  coverage_services?: Record<string, { covered: string; hcpcs_code: string }>
  accreditations?: Record<string, string>
  parse_quality?: string
}

// Pre-Screen types
export interface PreScreenRecord {
  id: string
  organization_id: string
  lead_id: number
  submitted_by_user_id: number | null
  submitted_by_name: string | null
  assigned_clinical_user_id: number | null
  assigned_clinical_name: string | null
  status: 'draft' | 'submitted' | 'in_review' | 'cleared' | 'rejected'
  // Original 7
  substance_history: string | null
  mental_health_history: string | null
  current_medications: string | null
  medical_conditions: string | null
  prior_treatment: string | null
  suicide_risk_level: string | null
  clinical_notes: string | null
  // Section 1: Identity
  pre_screen_name: string | null
  first_name_last_initial: string | null
  age: number | null
  bmi: number | null
  ps_insurance_provider: string | null
  created_date_custom: string | null
  // Section 2: Consequences
  consequences_contributing_factors: string | null
  // Section 3: Alcohol
  alcohol_use: boolean | null
  alcohol_last_use: string | null
  alcohol_amount: string | null
  alcohol_frequency: string | null
  alcohol_length_of_use: string | null
  // Section 4: Substances
  substance_1_name: string | null
  substance_1_dolu: string | null
  substance_1_amount: string | null
  substance_1_frequency: string | null
  substance_1_length_of_use: string | null
  substance_2_name: string | null
  substance_2_dolu: string | null
  substance_2_amount: string | null
  substance_2_frequency: string | null
  substance_2_length_of_use: string | null
  substance_3_name: string | null
  substance_3_dolu: string | null
  substance_3_amount: string | null
  substance_3_frequency: string | null
  substance_3_length_of_use: string | null
  other_substances: string | null
  // Section 5: Overdose / Withdrawal
  ever_overdosed: string | null
  seizures_blackouts_dts: string | null
  current_past_withdrawal: string | null
  other_addictions: string | null
  withdrawal_symptoms_checklist: Record<string, boolean> | null
  // Section 6: Treatment History
  been_to_treatment: string | null
  treatment_times: number | null
  last_3_treatment_centers: string | null
  loc_length_of_stay: string | null
  twelve_step_involvement: string | null
  longest_sobriety: string | null
  // Section 7: Mental Health
  mh_conditions_checklist: Record<string, boolean> | null
  // Section 8: Risk Assessment
  suicide_risk_assessment: string | null
  helplessness_hopelessness: string | null
  abuse_history: string | null
  paranoia_hallucinations: string | null
  traumatic_events: string | null
  self_harm_history: string | null
  eating_disorder: string | null
  sex_offender_registry: string | null
  fire_history: string | null
  // Section 9: ADLs / Social
  adl_impact: string | null
  marital_problems: string | null
  currently_employed: string | null
  occupation_jeopardy: string | null
  short_term_disability_fmla: string | null
  living_situation: string | null
  children: string | null
  family_support: string | null
  family_addiction_mh_history: string | null
  // Section 10: Legal
  legal_history: string | null
  pending_court_cases: string | null
  // Section 11: Pregnancy / Hospitalization
  is_pregnant: string | null
  recent_hospitalizations: string | null
  nicotine_use: string | null
  when_why_hospitalized: string | null
  // Section 12: Physical
  pt_height: string | null
  pt_weight: string | null
  physical_conditions_checklist: Record<string, boolean> | null
  physical_other_details: string | null
  prescription_medications_detail: string | null
  known_allergies: string | null
  prescribed_medication_history: string | null
  dietary_restrictions: string | null
  willing_to_change_medications: string | null
  // Section 13: Completion / Approval
  pre_screen_complete: boolean | null
  ps_program: string | null
  ps_approval_status: string | null
  clinical_info_needed: string | null
  pa_reviewed_by_name: string | null
  medical_info_needed: string | null
  // Workflow
  cleared_at: string | null
  cleared_by_user_id: number | null
  cleared_by_name: string | null
  created_at: string
  updated_at: string | null
}

export interface PreScreenCreateRequest {
  // Original 7
  substance_history?: string
  mental_health_history?: string
  current_medications?: string
  medical_conditions?: string
  prior_treatment?: string
  suicide_risk_level?: string
  clinical_notes?: string
  // Section 1: Identity
  pre_screen_name?: string
  first_name_last_initial?: string
  age?: number
  bmi?: number
  ps_insurance_provider?: string
  created_date_custom?: string
  // Section 2
  consequences_contributing_factors?: string
  // Section 3: Alcohol
  alcohol_use?: boolean
  alcohol_last_use?: string
  alcohol_amount?: string
  alcohol_frequency?: string
  alcohol_length_of_use?: string
  // Section 4: Substances
  substance_1_name?: string
  substance_1_dolu?: string
  substance_1_amount?: string
  substance_1_frequency?: string
  substance_1_length_of_use?: string
  substance_2_name?: string
  substance_2_dolu?: string
  substance_2_amount?: string
  substance_2_frequency?: string
  substance_2_length_of_use?: string
  substance_3_name?: string
  substance_3_dolu?: string
  substance_3_amount?: string
  substance_3_frequency?: string
  substance_3_length_of_use?: string
  other_substances?: string
  // Section 5: Overdose / Withdrawal
  ever_overdosed?: string
  seizures_blackouts_dts?: string
  current_past_withdrawal?: string
  other_addictions?: string
  withdrawal_symptoms_checklist?: Record<string, boolean>
  // Section 6: Treatment History
  been_to_treatment?: string
  treatment_times?: number
  last_3_treatment_centers?: string
  loc_length_of_stay?: string
  twelve_step_involvement?: string
  longest_sobriety?: string
  // Section 7: Mental Health
  mh_conditions_checklist?: Record<string, boolean>
  // Section 8: Risk Assessment
  suicide_risk_assessment?: string
  helplessness_hopelessness?: string
  abuse_history?: string
  paranoia_hallucinations?: string
  traumatic_events?: string
  self_harm_history?: string
  eating_disorder?: string
  sex_offender_registry?: string
  fire_history?: string
  // Section 9: ADLs / Social
  adl_impact?: string
  marital_problems?: string
  currently_employed?: string
  occupation_jeopardy?: string
  short_term_disability_fmla?: string
  living_situation?: string
  children?: string
  family_support?: string
  family_addiction_mh_history?: string
  // Section 10: Legal
  legal_history?: string
  pending_court_cases?: string
  // Section 11: Pregnancy / Hospitalization
  is_pregnant?: string
  recent_hospitalizations?: string
  nicotine_use?: string
  when_why_hospitalized?: string
  // Section 12: Physical
  pt_height?: string
  pt_weight?: string
  physical_conditions_checklist?: Record<string, boolean>
  physical_other_details?: string
  prescription_medications_detail?: string
  known_allergies?: string
  prescribed_medication_history?: string
  dietary_restrictions?: string
  willing_to_change_medications?: string
  // Section 13: Completion / Approval
  pre_screen_complete?: boolean
  ps_program?: string
  ps_approval_status?: string
  clinical_info_needed?: string
  pa_reviewed_by_name?: string
  medical_info_needed?: string
}

export interface PreScreenUpdateRequest extends PreScreenCreateRequest {
  status?: string
}

// Internal Messenger
export interface LeadChatRoomResponse {
  room_id: number
  room_name: string
  lead_id: number
  member_count: number
  created_at: string
}

export interface MessengerMessage {
  id: number
  room_id: number
  sender_id: number | null
  sender_name: string | null
  content: string
  created_at: string
  edited_at: string | null
  is_deleted: boolean
}

// Follow status
export interface FollowStatusResponse {
  is_following: boolean
  follower_count: number
}

// File attachment types
export interface FileRecord {
  id: string
  lead_id: number
  file_name: string
  file_size: number | null
  content_type: string | null
  description: string | null
  uploaded_by_user_id: number | null
  uploaded_by_name: string | null
  download_url: string | null
  created_at: string
}

// Admit Readiness
export interface AdmitReadinessItem {
  label: string
  met: boolean
}

export interface AdmitReadiness {
  vob_complete: boolean
  assessment_done: boolean
  required_docs: AdmitReadinessItem[]
  all_met: boolean
}

// Team Group types (@mention groups)
export interface TeamGroup {
  id: number
  name: string
  description: string | null
  is_active: boolean
  member_count: number
  created_by_user_id: number | null
  created_at: string
  updated_at: string | null
}

export interface TeamGroupMember {
  user_id: number
  user_name: string | null
  user_email: string | null
  added_at: string
}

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
  completed_this_week?: number
}

// =============================================================================
// CALL NOTES ANALYTICS TYPES
// =============================================================================

export interface CallNotesBarrier {
  pattern: string
  count: number
  admitted: number
  admission_rate: number
  severity: 'CRITICAL' | 'HIGH' | 'MEDIUM'
}

export interface CallNotesTrendData {
  pattern: string
  current_rate: number
  previous_rate: number
  delta: number
  delta_pct: number
}

export interface CallNotesTrends {
  improving: CallNotesTrendData[]
  worsening: CallNotesTrendData[]
  new: Array<{ pattern: string; current_rate: number; count?: number }>
  resolved: Array<{ pattern: string; previous_rate: number }>
}

export interface CallNotesAnalyticsData {
  total_notes: number
  total_admitted: number
  overall_admission_rate: number
  barriers: CallNotesBarrier[]
  patterns: Record<string, number>
  trends?: CallNotesTrends
}

export interface CallNotesTimeseriesPoint {
  date: string
  total_notes: number
  total_admitted: number
  admission_rate: number
  barriers: CallNotesBarrier[]
}

export interface CallNotesTimeseriesData {
  interval: 'week' | 'month'
  timeseries: CallNotesTimeseriesPoint[]
  summary: {
    total_periods: number
    date_range: { start: string | null; end: string | null }
  }
}

// =============================================================================
// NURTURE PROSPECTS — Contacts + Accounts
// =============================================================================

export type NurtureStage = 'cold' | 'warm' | 'engaged' | 're_engagement' | 'do_not_contact'

export type ContactActivityFilter =
  | 'no_activity'
  | 'idle'
  | 'no_upcoming'
  | 'overdue'
  | 'due_today'
  | 'upcoming'

export interface ContactListItem {
  id: string
  full_name: string
  email: string | null
  phone: string | null
  mobile: string | null
  title: string | null
  account_id: string | null
  account_name: string | null
  nurture_stage: NurtureStage
  source: string | null
  tags: string[] | null
  last_activity_at: string | null
  next_activity_at: string | null
  activity_count: number
  owner_user_id: number | null
  converted_to_lead_id: number | null
  created_at: string
}

export interface ContactsListResponse {
  contacts: ContactListItem[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export interface ContactDetail {
  id: string
  organization_id: string
  account_id: string | null
  account_name: string | null
  salutation: string | null
  first_name: string | null
  middle_name: string | null
  last_name: string
  suffix: string | null
  full_name: string
  title: string | null
  department: string | null
  email: string | null
  phone: string | null
  mobile: string | null
  fax: string | null
  gclid: string | null
  reports_to_contact_id: string | null
  mailing_street: string | null
  mailing_city: string | null
  mailing_state: string | null
  mailing_zip: string | null
  mailing_country: string | null
  nurture_stage: NurtureStage
  source: string | null
  tags: string[]
  description: string | null
  last_activity_at: string | null
  next_activity_at: string | null
  activity_count: number
  converted_to_lead_id: number | null
  converted_at: string | null
  owner_user_id: number | null
  is_deleted: boolean
  created_at: string
  updated_at: string | null
}

export interface ContactsFilters {
  page?: number
  page_size?: number
  search?: string
  nurture_stage?: NurtureStage
  source?: string
  activity_filter?: ContactActivityFilter
  owner_user_id?: number
  account_id?: string
  tag?: string
  date_from?: string
  date_to?: string
  include_deleted?: boolean
  sort_by?: 'created_at' | 'last_name' | 'last_activity_at' | 'next_activity_at'
  sort_order?: 'asc' | 'desc'
}

export type ImportMode = 'insert' | 'update' | 'upsert'

export interface ContactCreateRequest {
  salutation?: string
  first_name?: string
  middle_name?: string
  last_name: string
  suffix?: string
  title?: string
  department?: string
  email?: string
  phone?: string
  mobile?: string
  fax?: string
  gclid?: string
  account_id?: string
  reports_to_contact_id?: string
  mailing_street?: string
  mailing_city?: string
  mailing_state?: string
  mailing_zip?: string
  mailing_country?: string
  nurture_stage?: NurtureStage
  source?: string
  tags?: string[]
  description?: string
  next_activity_at?: string
  owner_user_id?: number
}

export type ContactUpdateRequest = Partial<ContactCreateRequest>

export interface ContactStats {
  total: number
  no_activity: number
  idle: number
  no_upcoming: number
  overdue: number
  due_today: number
  upcoming: number
}

export interface ReferralLeadItem {
  lead_id: number
  lead_name: string | null
  direction: 'out' | 'in'
  referral_org: string | null
  date: string | null
}

export interface ReferralActivityResponse {
  referred_out_count: number
  referred_in_count: number
  leads: ReferralLeadItem[]
}

export interface LinkedProspectItem {
  role_id: string
  lead_id: number
  lead_name: string | null
  relationship_type: string
  is_primary: boolean
  notes: string | null
  lead_status: string | null
  lead_facility: string | null
}

export interface LinkedProspectsResponse {
  linked_prospects: LinkedProspectItem[]
  total: number
}

export interface ConvertToLeadResponse {
  lead_id: number
  contact_id: string
  converted_at: string
}

export interface ImportSummary {
  created: number
  updated: number
  skipped_duplicates: number
  errors: string[]
}

export interface CRMAccount {
  id: string
  name: string
  account_type: string | null
  industry: string | null
  website: string | null
  phone: string | null
  billing_address: string | null
  billing_city: string | null
  billing_state: string | null
  billing_zip: string | null
  description: string | null
  contact_count: number
  created_at: string
}

export interface AccountCreateRequest {
  name: string
  account_type?: string
  industry?: string
  website?: string
  phone?: string
  billing_address?: string
  billing_city?: string
  billing_state?: string
  billing_zip?: string
  description?: string
}

// contactApi — a stand-alone service object for nurture contacts + accounts.
// Mirrors the auth/header pattern from CRMApiService without subclassing it.
const _contactBase = `${API_BASE_URL}/crm`

const _authHeaders = (): HeadersInit => {
  const token = authApi.getToken()
  return {
    'Content-Type': 'application/json',
    Authorization: token ? `Bearer ${token}` : '',
    'X-Requested-With': 'XMLHttpRequest',
  }
}

export const contactApi = {
  async list(filters: ContactsFilters = {}): Promise<ContactsListResponse> {
    const params = new URLSearchParams()
    if (filters.page) params.append('page', String(filters.page))
    if (filters.page_size) params.append('page_size', String(filters.page_size))
    if (filters.search) params.append('search', filters.search)
    if (filters.nurture_stage) params.append('nurture_stage', filters.nurture_stage)
    if (filters.source) params.append('source', filters.source)
    if (filters.activity_filter) params.append('activity_filter', filters.activity_filter)
    if (filters.owner_user_id != null) params.append('owner_user_id', String(filters.owner_user_id))
    if (filters.account_id) params.append('account_id', filters.account_id)
    if (filters.tag) params.append('tag', filters.tag)
    if (filters.date_from) params.append('date_from', filters.date_from)
    if (filters.date_to) params.append('date_to', filters.date_to)
    if (filters.include_deleted) params.append('include_deleted', 'true')
    if (filters.sort_by) params.append('sort_by', filters.sort_by)
    if (filters.sort_order) params.append('sort_order', filters.sort_order)

    const r = await apiFetch(`${_contactBase}/contacts?${params.toString()}`, { headers: _authHeaders() })
    if (!r.ok) throw new Error('Failed to fetch contacts')
    return r.json()
  },

  async get(id: string): Promise<ContactDetail> {
    const r = await apiFetch(`${_contactBase}/contacts/${id}`, { headers: _authHeaders() })
    if (!r.ok) throw new Error('Failed to fetch contact')
    return r.json()
  },

  async create(data: ContactCreateRequest): Promise<ContactDetail> {
    const r = await apiFetch(`${_contactBase}/contacts`, {
      method: 'POST',
      headers: _authHeaders(),
      body: JSON.stringify(data),
    })
    if (!r.ok) {
      const err = await r.json().catch(() => ({}))
      throw new Error(err.detail || 'Failed to create contact')
    }
    return r.json()
  },

  async update(id: string, data: ContactUpdateRequest): Promise<ContactDetail> {
    const r = await apiFetch(`${_contactBase}/contacts/${id}`, {
      method: 'PATCH',
      headers: _authHeaders(),
      body: JSON.stringify(data),
    })
    if (!r.ok) {
      const err = await r.json().catch(() => ({}))
      throw new Error(err.detail || 'Failed to update contact')
    }
    return r.json()
  },

  async delete(id: string): Promise<void> {
    const r = await apiFetch(`${_contactBase}/contacts/${id}`, {
      method: 'DELETE',
      headers: _authHeaders(),
    })
    if (!r.ok && r.status !== 204) throw new Error('Failed to delete contact')
  },

  async restore(id: string): Promise<ContactDetail> {
    const r = await apiFetch(`${_contactBase}/contacts/${id}/restore`, {
      method: 'POST',
      headers: _authHeaders(),
    })
    if (!r.ok) throw new Error('Failed to restore contact')
    return r.json()
  },

  async convertToLead(id: string, lead_source?: string, notes?: string): Promise<ConvertToLeadResponse> {
    const r = await apiFetch(`${_contactBase}/contacts/${id}/convert-to-lead`, {
      method: 'POST',
      headers: _authHeaders(),
      body: JSON.stringify({ lead_source, notes }),
    })
    if (!r.ok) {
      const err = await r.json().catch(() => ({}))
      throw new Error(err.detail || 'Failed to convert contact')
    }
    return r.json()
  },

  async getStats(): Promise<ContactStats> {
    const r = await apiFetch(`${_contactBase}/contacts/stats`, { headers: _authHeaders() })
    if (!r.ok) throw new Error('Failed to fetch contact stats')
    return r.json()
  },

  async getReferralActivity(contactId: string): Promise<ReferralActivityResponse> {
    const r = await apiFetch(`${_contactBase}/contacts/${contactId}/referral-activity`, { headers: _authHeaders() })
    if (!r.ok) return { referred_out_count: 0, referred_in_count: 0, leads: [] }
    return r.json()
  },

  async getLinkedProspects(contactId: string): Promise<LinkedProspectsResponse> {
    const r = await apiFetch(`${_contactBase}/contacts/${contactId}/linked-prospects`, { headers: _authHeaders() })
    if (!r.ok) return { linked_prospects: [], total: 0 }
    return r.json()
  },

  async bulkAssignLabel(contact_ids: string[], tag: string): Promise<{ updated_count: number }> {
    const r = await apiFetch(`${_contactBase}/contacts/bulk/assign-label`, {
      method: 'POST',
      headers: _authHeaders(),
      body: JSON.stringify({ contact_ids, tag }),
    })
    if (!r.ok) throw new Error('Failed to assign label')
    return r.json()
  },

  async bulkSendEmail(
    contact_ids: string[],
    subject: string,
    body: string,
  ): Promise<{ sent_count: number; failed_count: number; skipped_no_email: number }> {
    const r = await apiFetch(`${_contactBase}/contacts/bulk/send-email`, {
      method: 'POST',
      headers: _authHeaders(),
      body: JSON.stringify({ contact_ids, subject, body }),
    })
    if (!r.ok) throw new Error('Failed to send email')
    return r.json()
  },

  async import(
    file: File,
    source: string = 'import',
    nurture_stage: NurtureStage = 'cold',
    mode: ImportMode = 'insert',
  ): Promise<ImportSummary> {
    const form = new FormData()
    form.append('file', file)
    const token = authApi.getToken()
    const params = new URLSearchParams({
      source,
      nurture_stage,
      mode,
    })
    const r = await apiFetch(`${_contactBase}/contacts/import?${params.toString()}`, {
      method: 'POST',
      headers: { Authorization: token ? `Bearer ${token}` : '' },
      body: form,
    })
    if (!r.ok) {
      const err = await r.json().catch(() => ({}))
      throw new Error(err.detail || 'Import failed')
    }
    return r.json()
  },

  async listAccounts(search?: string, accountType?: string): Promise<CRMAccount[]> {
    const params = new URLSearchParams()
    if (search) params.append('search', search)
    if (accountType) params.append('account_type', accountType)
    const r = await apiFetch(`${_contactBase}/accounts?${params.toString()}`, { headers: _authHeaders() })
    if (!r.ok) throw new Error('Failed to fetch accounts')
    return r.json()
  },

  async createAccount(data: AccountCreateRequest): Promise<CRMAccount> {
    const r = await apiFetch(`${_contactBase}/accounts`, {
      method: 'POST',
      headers: _authHeaders(),
      body: JSON.stringify(data),
    })
    if (!r.ok) {
      const err = await r.json().catch(() => ({}))
      throw new Error(err.detail || 'Failed to create account')
    }
    return r.json()
  },
}

// Types for settings
export interface NotificationPrefItem {
  event_type: string
  in_app_enabled: boolean
  email_enabled: boolean
  is_default: boolean
}

export interface EmailTemplateItem {
  id: number
  template_type: string
  facility_name: string | null
  subject: string
  body_html: string
  is_active: boolean
  created_at: string | null
  updated_at: string | null
}

// Export singleton instance
export const crmApi = new CRMApiService()
