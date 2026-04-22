// Salesforce-parity enums for the CRM "Patient Inquiry" new-lead modal.
// Values are canonical (snake_case) — labels are display only.
//
// NOTE: These are now FALLBACKS only. The source of truth is the API-driven
// picklist system (usePicklists hook → GET /crm/picklists). These constants
// are used while picklists are loading or when the org has no custom values.
// Keep in sync with backend DEFAULT_PICKLISTS in app/routes/crm/picklists.py.

// Canonical picklist names — use these with usePicklists().getOptions()
export const PICKLIST_NAMES = {
  LEAD_STATUS: 'lead_status',
  DISPOSITION: 'disposition',
  LEAD_SOURCE: 'lead_source',
  QUALIFYING_FACTOR: 'qualifying_factor',
  NURTURE_STAGE: 'nurture_stage',
  PIPELINE_STAGE: 'pipeline_stage',
  REFERRAL_SOURCE: 'referral_source',
  ALUMNI_STAGE: 'alumni_stage',
} as const

export interface EnumOption {
  value: string
  label: string
}

export const QUALIFYING_FACTORS: EnumOption[] = [
  { value: 'calling_for_self', label: 'Calling for Self' },
  { value: 'calling_for_loved_one', label: 'Calling for Loved One' },
  { value: 'wants_inpatient', label: 'Wants Inpatient' },
  { value: 'wants_outpatient', label: 'Wants Outpatient' },
  { value: 'wants_local', label: 'Wants Local' },
  { value: 'insurance_through_employer', label: 'Insurance through Employer' },
  { value: 'insurance_through_marketplace', label: 'Insurance through Marketplace' },
  { value: 'insurance_through_medicaid', label: 'Insurance through Medicaid' },
  { value: 'insurance_through_medicare', label: 'Insurance through Medicare' },
  { value: 'self_pay', label: 'Self-Pay' },
  { value: 'needs_detox', label: 'Needs Detox' },
  { value: 'needs_mental_health', label: 'Needs Mental Health' },
  { value: 'needs_dual_diagnosis', label: 'Needs Dual Diagnosis' },
]

export const LEAD_SOURCES: EnumOption[] = [
  { value: 'manual', label: 'Manual Entry' },
  { value: 'referral', label: 'Referral' },
  { value: 'phone_call', label: 'Phone Call' },
  { value: 'walk_in', label: 'Walk-In' },
  { value: 'website', label: 'Website Form' },
  { value: 'social_media', label: 'Social Media' },
  { value: 'google_ads', label: 'Google Ads' },
  { value: 'meta_ads', label: 'Meta/Facebook Ads' },
  { value: 'other', label: 'Other' },
]

export const LEAD_STATUSES: EnumOption[] = [
  { value: 'new', label: 'New' },
  { value: 'open', label: 'Open' },
  { value: 'contacted', label: 'Contacted' },
  { value: 'needs_follow_up', label: 'Needs Follow Up' },
  { value: 'ltfu_potential', label: 'LTFU Potential' },
  { value: 'long_term_sober', label: 'Long Term Sober' },
  { value: 'qualified', label: 'Qualified' },
  { value: 'vob', label: 'VOB' },
  { value: 'admitted', label: 'Admitted' },
  { value: 'lost', label: 'Lost' },
]

export const ACTIVITY_BUCKETS: EnumOption[] = [
  { value: 'no_activity', label: 'No Activity' },
  { value: 'idle', label: 'Idle' },
  { value: 'no_upcoming', label: 'No Upcoming' },
  { value: 'overdue', label: 'Overdue' },
  { value: 'due_today', label: 'Due Today' },
  { value: 'upcoming', label: 'Upcoming' },
]

export const CREATED_RANGES: EnumOption[] = [
  { value: 'week', label: 'This Week' },
  { value: 'month', label: 'This Month' },
  { value: 'quarter', label: 'This Quarter' },
  { value: 'year', label: 'This Year' },
  { value: 'all', label: 'All Time' },
]
