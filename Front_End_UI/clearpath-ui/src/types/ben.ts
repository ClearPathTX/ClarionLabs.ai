/** B.E.N. widget types — mirrors SmartVerifyResponse from the backend */

export interface SmartVerifyResponse {
  status: 'verified' | 'payer_identified' | 'not_found' | 'error'
  identification_method: string
  payer_name?: string
  payer_stedi_id?: string
  confidence: number

  check_id?: string
  is_active?: boolean
  coverage_status?: string
  plan_name?: string
  plan_type?: string
  plan_begin_date?: string
  plan_end_date?: string
  group_number?: string
  group_name?: string
  subscriber_name?: string
  subscriber_member_id?: string

  // Financial
  ind_deductible_total?: number
  ind_deductible_met?: number
  ind_deductible_remaining?: number
  ind_oop_max?: number
  ind_oop_met?: number
  ind_oop_remaining?: number
  copay_amount?: number
  coinsurance_percent?: number

  // Behavioral health
  mh_copay?: number
  mh_coinsurance_percent?: number
  mh_inpatient_days_remaining?: number
  mh_outpatient_visits_remaining?: number
  sa_copay?: number
  sa_coinsurance_percent?: number
  sa_inpatient_days_remaining?: number
  sa_detox_days_remaining?: number

  // Payer contact
  payer_phone?: string
  prior_auth_required?: boolean

  error_message?: string
}

export interface EligibilityCheck {
  id: string
  status: string
  is_active?: boolean
  coverage_status?: string
  is_aso?: boolean | null
  plan_name?: string
  plan_type?: string
  payer_name_from_response?: string
  created_at: string
  patient_first_name?: string
  patient_last_name?: string
  ind_deductible_remaining?: number
  ind_oop_remaining?: number
  mh_copay?: number
  sa_copay?: number
  prior_auth_required?: boolean
  payer_phone?: string
  mh_coinsurance_percent?: number
  mh_inpatient_days_remaining?: number
  mh_outpatient_visits_remaining?: number
  sa_coinsurance_percent?: number
  sa_inpatient_days_remaining?: number
  sa_detox_days_remaining?: number
  ind_deductible_total?: number
  ind_deductible_met?: number
  ind_oop_max?: number
  ind_oop_met?: number
  copay_amount?: number
  coinsurance_percent?: number
  group_number?: string
  subscriber_name?: string
  plan_begin_date?: string
  plan_end_date?: string
}

export interface Payer {
  id: string
  name: string
  eligibility_supported?: boolean
  confidence_score?: number
}
