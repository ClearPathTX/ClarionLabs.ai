export type SortField =
  | 'organization_name'
  | 'accounts'
  | 'active_jobs'
  | 'failing_accounts'
  | 'last_activity'
  | 'status'

export type SortOrder = 'asc' | 'desc'
export type JobStatusFilter = 'all' | 'pending' | 'running' | 'completed' | 'failed'
export type PlatformFilter = 'all' | 'meta_ads' | 'google_ads' | 'ga4' | 'salesforce' | 'ctm'
