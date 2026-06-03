/**
 * SaaS Platform API Service
 *
 * Handles authentication and OAuth for the multi-tenant marketing platform.
 * Uses separate token storage from main app auth.
 */
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'

const SAAS_BASE_URL = `${API_URL}/saas`

/**
 * Thrown when a write hits a `require_access` gate and the org is below the
 * required tier (read_only or locked). Carries the structured 402 body so
 * UI can surface the upgrade CTA + tier-specific copy instead of a generic
 * "request failed" toast.
 *
 * Also fires `saas:subscription-inactive` on `window` so any global handler
 * (toast, modal) can react without each call site needing its own branch.
 */
export class SubscriptionInactiveError extends Error {
  status = 402
  tier: string
  required: string
  upgradeUrl: string

  constructor(detail: { tier?: string; required?: string; upgrade_url?: string; message?: string }) {
    super(detail.message || 'Your subscription is inactive. Add billing to continue.')
    this.name = 'SubscriptionInactiveError'
    this.tier = detail.tier || 'locked'
    this.required = detail.required || 'banner_only'
    this.upgradeUrl = detail.upgrade_url || '/saas/settings?tab=billing'
  }
}

// =============================================================================
// Types
// =============================================================================

/** Org-membership snapshot returned by `/saas/profile`. Drives the capability
 *  gate. `role` here is the org-membership role
 *  (`owner|admin|manager|rep|biller`); the legacy `User.role` on the SaaS
 *  user shape is preserved separately for backwards-compat. */
export interface SaaSUserMembership {
  organization_id: string
  role: string
  status: string
}

// Canonical role enum used at both the org level and per-facility scope
// (Epic 12 Phase 8b unified-role refactor). Mirror of OrganizationMember.role
// and UserFacilityAssignment.role on the backend.
export type OrgRole = 'rep' | 'manager' | 'admin' | 'biller' | 'owner'

// Response shape from GET /saas/members. Carries the per-user facility
// scope so the Team UI can show "All facilities" or the specific list
// next to each member.
export interface OrgMember {
  id: string
  user_id: number
  email: string
  name: string | null
  role: OrgRole
  status: string
  joined_at: string | null
  last_login: string | null
  // Empty list = org-wide (sees every facility); non-empty = scoped to
  // those facility ids only.
  facility_ids: string[]
  facility_names: string[]
  scope: 'all' | 'specific'
}

export interface SaaSUser {
  user_id: string
  email: string
  company_name: string
  first_name?: string
  last_name?: string
  full_name?: string
  role?: 'owner' | 'admin' | 'manager' | 'member' | 'viewer' | 'rep' | 'biller'
  /** Active org-membership for this user. Populated by `/saas/profile` from
   *  the join on `organization_members`. Same shape as the internal user's
   *  `membership`. Frontend RBAC gates should read `membership.role`. */
  membership?: SaaSUserMembership | null
  is_email_verified?: boolean
  timezone?: string
  /** Server-persisted UI theme preference. ``null`` (or absent) means the
   *  user has not picked one and the client should fall back to localStorage
   *  / its default. */
  theme?: 'light' | 'dark' | null
  deletion_status?: 'pending' | 'cancelled' | 'completed' | 'anonymized' | null
  deletion_scheduled_for?: string | null
  subscription_tier: 'free' | 'standard' | 'internal'
  subscription_status:
    | 'trialing'
    | 'active'
    | 'grace_period'
    | 'canceled'
    | 'past_due'
    | 'trial_expired'
  trial_ends_at?: string
  /** Set while the org is in the post-trial grace window. */
  grace_ends_at?: string | null
  trial_days_remaining?: number | null
  is_trial_expired?: boolean
  /** Resolved subscription access tier — drives `SubscriptionStatusBanner`
   *  and matches the gate the API enforces via `require_access`. */
  access_level?: 'full' | 'banner_only' | 'read_only' | 'locked'
  /** Days until the next state transition (trial end or grace end). */
  days_until_next_deadline?: number | null
  next_deadline_at?: string | null
  created_at: string
}

export interface SaaSTokenResponse {
  access_token: string
  token_type: string
  user_id: string
  expires_in: number
  refresh_token?: string
  /** Populated when this response was synthesized from the legacy
   *  `/auth/login` endpoint (via the saasApi.login fallback). Lets the
   *  caller decide where to navigate (e.g. `/home` vs `/saas/dashboard`)
   *  without having to fetch the profile first. */
  user_type?: 'internal' | 'saas'
}

export interface ServiceConnection {
  connected: boolean
  healthy: boolean
  connected_at?: string
  /**
   * OAuth token refresh timestamp. Updates every ~60 days for Meta and as
   * needed for Google. Don't surface as "Last sync" — use `last_data_sync_at`.
   */
  last_refresh?: string
  /**
   * Latest successful data-sync completion for this service, sourced from the
   * shared `data_sync_jobs` table. CPTS Backend (Google/GA4/SF/CTM) and the
   * Meta Ads Pipeline write completions here. This is the value users mean
   * when they ask "when was my data last pulled?".
   */
  last_data_sync_at?: string
  error_message?: string
}

export interface DiscoveredAccount {
  id: string
  name?: string
  is_active: boolean
  access_level?: string | null
  parent_id?: string | null
  parent_name?: string | null
}

export interface ServiceConnectionDetail {
  id: string
  service: string
  label?: string
  account_id?: string
  account_name?: string
  connected: boolean
  healthy: boolean
  connected_at?: string
  last_refresh?: string
  error_message?: string
  discovered_accounts_count: number
  discovered_accounts: DiscoveredAccount[]
}

export interface ConnectionStatus {
  google_ads: ServiceConnection
  ga4: ServiceConnection
  meta_ads: ServiceConnection
  ctm: ServiceConnection
  salesforce: ServiceConnection
  connections: ServiceConnectionDetail[]
}

export interface SaaSRegisterRequest {
  email: string
  password: string
  company_name: string
  first_name: string
  last_name: string
  invitation_token?: string
}

export interface CTMConnectionRequest {
  api_key: string
  api_secret: string
  account_id?: string
  connection_id?: string
}

export interface MetaTokenConnectionRequest {
  access_token: string
  connection_id?: string
}

export interface MetaTokenConnectionResponse {
  message: string
  service: string
  connected: boolean
  connection_id: string
  accounts: Array<{
    id: string
    name: string
    business_name?: string
    currency?: string
    status: 'active' | 'inactive'
  }>
  expires: string
}

// Meta Ads Account types
export interface MetaAdAccount {
  id: string
  name: string
  business_name?: string
  business_id?: string | null
  currency?: string
  status: 'active' | 'inactive'
  is_selected: boolean
}

export interface MetaBusiness {
  id: string
  name: string
  accounts_count: number
}

export interface MetaAccountsResponse {
  accounts: MetaAdAccount[]
  businesses: MetaBusiness[]
  selected_account_id: string | null
}

// Meta Leads types
export interface MetaLead {
  id: number
  organization_id: string
  meta_lead_id: string
  form_id: string | null
  page_id: string | null
  ad_id: string | null
  ad_name: string | null
  adset_id: string | null
  adset_name: string | null
  campaign_id: string | null
  campaign_name: string | null
  form_name: string | null
  full_name: string | null
  first_name: string | null
  last_name: string | null
  email: string | null
  phone_number: string | null
  city: string | null
  state: string | null
  zip_code: string | null
  country: string | null
  form_responses: Record<string, unknown> | null
  platform: string | null
  is_organic: boolean
  created_time: string | null
  status: 'new' | 'contacted' | 'qualified' | 'promoted' | 'archived'
  promoted_to_dialer_at: string | null
  promoted_lead_id: number | null
  created_at: string | null
  updated_at: string | null
}

// SaaS Meta Dashboard types
export interface SaaSMetaConnectionStatus {
  connected: boolean
  account_selected: boolean
  account_id?: string
  account_name?: string
  token_expires_at?: string
  is_healthy: boolean
}

export interface SaaSMetaKPIs {
  spend: number
  impressions: number
  clicks: number
  leads: number
  cpl: number
  ctr: number
  reach: number
  frequency: number
}

export interface SaaSMetaCampaign {
  campaign_id: string
  campaign_name: string
  status: string
  objective?: string
  spend: number
  impressions: number
  clicks: number
  leads: number
  cpl: number
  ctr: number
}

export interface SaaSMetaDailyData {
  date: string
  spend: number
  impressions: number
  clicks: number
  reach: number
  leads: number
  cpl: number
  ctr: number
}

// Billing types
export interface CheckoutSessionResponse {
  session_id: string
  checkout_url: string
}

export interface PortalSessionResponse {
  portal_url: string
}

/** Period-scoped usage snapshot returned alongside the subscription status.
 *  `used` is the count since the current billing period started; `included`
 *  mirrors the tier's bundled cap; `overage` is the chargeable difference
 *  (zero while the org is within their bundle). */
export interface UsageSnapshot {
  used: number
  included: number
  overage: number
}

export interface SubscriptionStatus {
  subscription_tier: string
  subscription_status: 'trialing' | 'active' | 'canceled' | 'past_due' | 'incomplete'
  current_period_end?: string
  cancel_at_period_end: boolean
  stripe_customer_id?: string
  stripe_subscription_id?: string
  /** Grandfathered customer. Backfilled by migration 198. Frontend renders a
   *  "Founding customer" badge instead of the upgrade prompt for these orgs. */
  is_legacy: boolean
  /** Display name for the tier (Pro / Business / Operator / Enterprise). */
  tier_name: string
  /** Monthly price in cents (0 for Enterprise / Contact sales). */
  tier_monthly_price_cents: number
  /** Annual price in cents — applied at the annual billing cadence; ~17% off. */
  tier_annual_price_cents: number
  /** VOB checks used this billing period vs included cap. */
  vob_usage: UsageSnapshot
  /** Analyst tokens used this billing period vs included cap. */
  token_usage: UsageSnapshot
  /** Active facilities vs the tier's free allotment (Epic 12 Phase 6).
   *  `included` is the tier default; `overage` counts the chargeable
   *  facilities beyond it. Enterprise / unlimited orgs report
   *  `included = Number.MAX_SAFE_INTEGER` and `overage = 0`. */
  facility_usage: UsageSnapshot
  /** Monthly overage in cents for extra facilities. Zero when the org is
   *  within their bundle, or when an admin override is in effect. */
  tier_extra_monthly_cents: number
  /** Effective hard cap. `null` = unlimited. May exceed `facility_usage.included`
   *  when a sales override has been applied. */
  facility_cap: number | null
  /** True when the cap above came from `facility_cap_override`, not the tier. */
  facility_cap_override_active: boolean
}

/** Plan in the public catalog returned by /saas/billing/plans. */
export interface BillingPlan {
  key: 'pro' | 'business' | 'operator' | 'enterprise'
  name: string
  tagline: string
  monthly_price_cents: number
  annual_price_cents: number
  vob_checks_included: number
  analyst_tokens_included: number
  /** Free facility allotment included with the tier (Epic 12 Phase 6).
   *  Enterprise returns `Number.MAX_SAFE_INTEGER` (the JSON form of Python's
   *  `sys.maxsize`) — render as "Unlimited". */
  facilities_included: number
  /** Monthly charge per facility above the free allotment, in cents. */
  per_extra_facility_cents: number
  is_self_serve: boolean
  features: string[]
}

export interface BillingEvent {
  id: string
  event_type: string
  amount_cents?: number
  currency?: string
  status?: string
  created_at: string
}

export interface AuditLogItem {
  id: number
  user_id: number | null
  user_email: string | null
  user_name: string | null
  action: string
  resource_type: string
  resource_id: string | null
  ip_address: string | null
  changes: Record<string, unknown> | null
  created_at: string
}

export interface AuditLogListResponse {
  items: AuditLogItem[]
  total: number
  page: number
  page_size: number
}

export interface TransferOwnershipResponse {
  new_owner_id: number
  new_owner_email: string
  previous_owner_id: number
  previous_owner_email: string
}

// ---------------------------------------------------------------------------
// Tenant-tier Facility (Epic 12 Phase 2b)
//
// Mirrors `FacilityOut` from `app/routes/saas_facilities_api.py`. Distinct
// from the legacy `facility` JSON-blob shape carried by `getFacilities()`.
// ---------------------------------------------------------------------------
export interface TenantFacility {
  id: string
  organization_id: string
  name: string
  slug: string
  is_active: boolean
  archived_at: string | null
  created_at: string
  user_count: number
  google_account_count: number
  meta_account_count: number
}

export interface TenantFacilityCreate {
  name: string
  slug?: string | null
}

export interface TenantFacilityUpdate {
  name?: string
  slug?: string
  is_active?: boolean
}

export interface FacilityCampaignOverride {
  id: string
  facility_id: string
  platform: 'google' | 'meta'
  account_id: string
  campaign_id: string
  campaign_name: string | null
}

export interface FacilityCampaignOverrideCreate {
  facility_id: string
  platform: 'google' | 'meta'
  account_id: string
  campaign_id: string
  campaign_name?: string | null
}

export interface AccountCampaignRow {
  campaign_id: string
  campaign_name: string | null
  status: string | null
  override_id: string | null
  facility_id: string | null
}

export interface AccountCampaignsResponse {
  platform: 'google' | 'meta'
  account_id: string
  account_facility_id: string | null
  campaigns: AccountCampaignRow[]
}

// ============================================================================
// Facilities Mapping Workbench (Epic 12 Phase 8a)
// ============================================================================

export type UFARole = 'viewer' | 'editor' | 'admin'

export interface UserFacilityAssignment {
  id: string
  user_id: number
  facility_id: string
  role: UFARole
  user_email: string | null
  user_full_name: string | null
  created_at: string
}

export interface UserFacilityAssignmentCreate {
  user_id: number
  role: UFARole
}

export interface UserFacilityAssignmentUpdate {
  role: UFARole
}

export interface LeadSourceOverride {
  id: string
  organization_id: string
  facility_id: string
  source_value: string
  filter_field: string | null
  filter_value: string | null
  is_active: boolean
  created_at: string
}

export interface LeadSourceOverrideCreate {
  facility_id: string
  source_value: string
  filter_field?: string | null
  filter_value?: string | null
}

export interface LeadSourceOverrideUpdate {
  facility_id?: string
  is_active?: boolean
}

export type AccountSplitStatus = 'none' | 'partial' | 'full'

export interface GoogleAccountInventory {
  customer_id: string
  customer_name: string | null
  facility_id: string | null
  is_active: boolean
  derived_facility_ids: string[]
  split_status: AccountSplitStatus
}

export interface MetaAccountInventory {
  account_id: string
  account_name: string | null
  facility_id: string | null
  is_active: boolean
  derived_facility_ids: string[]
  split_status: AccountSplitStatus
}

export interface MetaPageInventory {
  page_id: string
  page_name: string | null
  facility_id: string | null
  is_active: boolean
}

export interface GA4PropertyInventory {
  property_id: string
  property_name: string | null
  facility_id: string | null
  is_active: boolean
}

export interface CTMTrackingNumberInventory {
  tracking_source: string
  sample_phone: string | null
  call_count: number
  last_call_at: string | null  // ISO datetime
  mapping_id: string | null
  facility_id: string | null
}

export interface SFLeadSourceInventory {
  source_value: string
  lead_count: number
  opportunity_count: number
  in_leads: boolean
  in_opportunities: boolean
  override_id: string | null
  facility_id: string | null
}

export interface FacilityInventory {
  google_accounts: GoogleAccountInventory[]
  meta_accounts: MetaAccountInventory[]
  meta_pages: MetaPageInventory[]
  ga4_properties: GA4PropertyInventory[]
  ctm_tracking_numbers: CTMTrackingNumberInventory[]
  salesforce_lead_sources: SFLeadSourceInventory[]
}

// 'meta_page' is the new pages-driven signal; 'meta' (ad-account-driven)
// is kept for backwards compatibility with already-dismissed entries.
export type RecommendationPlatform = 'google' | 'meta' | 'meta_page'

export interface FacilityRecommendationExisting {
  platform: RecommendationPlatform
  account_id: string
  account_name: string
  facility_id: string
  facility_name: string
  score: number
}

export interface FacilityRecommendationProposal {
  proposed_name: string
  evidence: Array<{ platform: RecommendationPlatform; account_id: string; account_name: string }>
}

export interface FacilityRecommendations {
  existing_matches: FacilityRecommendationExisting[]
  new_facility_proposals: FacilityRecommendationProposal[]
}

export interface DismissExistingMatchInput {
  platform: RecommendationPlatform
  account_id: string
  facility_id: string
}

export interface DismissNewProposalInput {
  proposed_name: string
  // Pass platform + account_id to drop one evidence row; omit both to
  // dismiss the entire proposed_name.
  platform?: RecommendationPlatform
  account_id?: string
}

export interface AcceptProposalEvidenceInput {
  platform: RecommendationPlatform
  account_id: string
}

export interface AcceptNewProposalInput {
  proposed_name: string
  evidence: AcceptProposalEvidenceInput[]
}

export interface AcceptNewProposalResult {
  facility: TenantFacility
  assigned: AcceptProposalEvidenceInput[]
  skipped: Array<{ platform: RecommendationPlatform; account_id: string; reason: string }>
  derived_meta_account_assignments?: number
}

// Per-facility goals (Epic 12 Phase 5.5)
export type FacilityGoalMetric =
  | 'cpl'
  | 'spend_cap'
  | 'leads_target'
  | 'admit_rate'
  | 'conversion_rate'

export type FacilityGoalPeriod = 'weekly' | 'monthly' | 'quarterly'

export interface FacilityGoal {
  id: string
  organization_id: string
  facility_id: string
  metric: FacilityGoalMetric
  target_value: number | string  // Decimal serializes as string in some paths
  period: FacilityGoalPeriod
  effective_from: string  // ISO date
  effective_to: string | null
  is_active: boolean
  created_at: string
  created_by_user_id: number | null
}

export interface FacilityGoalCreate {
  metric: FacilityGoalMetric
  target_value: number
  period: FacilityGoalPeriod
  effective_from?: string  // ISO date — defaults to today server-side
}

export interface FacilityGoalUpdate {
  target_value?: number
  period?: FacilityGoalPeriod
}

export interface FacilityGoalSummary {
  goal_id: string
  target_value: number
  period: FacilityGoalPeriod
  effective_from: string
}

export interface CapabilityCatalogItem {
  key: string
  category: string
  label: string
  description: string | null
}

export interface CapabilityMatrixResponse {
  capabilities: CapabilityCatalogItem[]
  roles: string[]
  editable_roles: string[]
  matrix: Record<string, Record<string, boolean>>
  group_overrides: Record<string, Array<{ capability_key: string; allowed: boolean }>>
}

export interface MemberCapabilityItem {
  key: string
  category: string
  label: string
  description: string | null
  /** What the user gets from their role + group memberships (no per-user override). */
  baseline: boolean
  /** Per-user override: null = none, true = granted, false = denied. */
  override: boolean | null
  /** Net result (override if set, else baseline). */
  effective: boolean
}

export interface MemberCapabilitiesResponse {
  user_id: number
  role: string
  is_owner: boolean
  capabilities: MemberCapabilityItem[]
}

export interface MyCapabilitiesResponse {
  role: string
  is_owner: boolean
  /** Capability keys the current user is allowed (fully resolved). */
  allowed: string[]
}

export interface BAAPostureItem {
  label: string
  value: string
  icon: string
}

export interface BAADocumentResponse {
  version?: string
  issued_at?: string
  effective_at?: string
  next_review_at?: string
  download_url?: string
  has_document: boolean
}

export interface BAASignatoryItem {
  id: string
  signer_name: string
  signer_email: string
  signer_role: string | null
  signed_at: string
  kind: string
}

export interface SubProcessorItem {
  id: string
  name: string
  purpose: string
  region: string | null
  baa_signed: boolean
  last_reviewed_at: string | null
}

export interface BAATemplateSection {
  heading: string
  body_markdown: string
}

export interface BAATemplate {
  version: string
  effective_date_label: string
  counsel_review_notice: string
  checkbox_text: string
  sections: BAATemplateSection[]
}

export interface BAAAcceptRequest {
  title: string
  checkbox_text: string
}

export interface BAAAcceptResponse {
  has_document: boolean
  version: string
  effective_at: string | null
  next_review_at: string | null
}

// Sync Dashboard types
export interface SyncJobSummary {
  id: string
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
  created_at: string
  updated_at: string | null
}

export interface ConnectedAccountStatus {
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

export interface SyncStatusResponse {
  connected_accounts: ConnectedAccountStatus[]
  recent_jobs: SyncJobSummary[]
  active_jobs_count: number
}

export interface TriggerSyncRequest {
  platform: string
  account_id: string
  job_type?: string
  date_start?: string
  date_end?: string
}

export interface PlatformMetrics {
  success_rate: number | null
  avg_duration_seconds: number | null
  items_synced_24h: number
}

export interface SyncMetricsResponse {
  sync_success_rate_7d: number | null
  avg_sync_duration_seconds: number | null
  total_items_synced_24h: number
  total_items_synced_7d: number
  jobs_completed_24h: number
  jobs_failed_24h: number
  oldest_pending_job_minutes: number | null
  platform_breakdown: Record<string, PlatformMetrics>
}

export interface AccountHealthSummary {
  account_id: string
  account_name: string | null
  platform: string
  status: string
  consecutive_failures: number
  last_sync_at: string | null
  last_sync_error: string | null
  hours_since_sync: number | null
}

export interface TenantConnectionHealthResponse {
  total_accounts: number
  healthy: number
  warning: number
  stale: number
  failing: number
  accounts: AccountHealthSummary[]
}

export interface DiscoveryPlatformStatus {
  status: 'idle' | 'discovering' | 'completed' | 'failed' | 'pending_selection'
  platform: string
  accounts_found?: number
  error?: string
  updated_at?: string
  connection_id?: string
}

export interface DiscoveredGoogleAdsAccount {
  id: string
  customer_id: number
  customer_name: string | null
  is_active: boolean
  sync_enabled: boolean
  is_manager_account: boolean
  access_level: string | null  // "standalone", "mcc", or "mcc_child:<mcc_id>"
  historical_sync_status: string | null
}

export interface DiscoveredGA4Property {
  id: string | null
  property_id: string
  property_name: string | null
  account_id: string | null
  account_name: string | null
  is_active: boolean
  sync_enabled: boolean
}

export interface DiscoveryStatusResponse {
  discovery: Record<string, DiscoveryPlatformStatus>
}

export interface OnboardingChecklistItem {
  id: string
  title: string
  description: string
  completed: boolean
  completed_at: string | null
  action_url: string | null
  action_label: string | null
}

export interface IntegrationHealthSummary {
  total_accounts: number
  healthy: number
  warning: number
  stale: number
  failing: number
}

export interface OnboardingDashboardStatus {
  checklist: OnboardingChecklistItem[]
  progress_percent: number
  all_complete: boolean
  integration_health: IntegrationHealthSummary
  show_onboarding: boolean
  dismissed: boolean
}

export interface UserGroup {
  id: string
  name: string
  description: string | null
  member_count: number
  created_by_user_id: number | null
  created_at: string | null
  updated_at: string | null
}

export interface UserGroupMember {
  id: string
  user_id: number
  email: string | null
  full_name: string | null
  added_at: string | null
}

export interface MyUserGroup {
  id: string
  name: string
  description: string | null
  added_at: string | null
  members: UserGroupMember[]
}

// =============================================================================
// SaaS API Service
// =============================================================================

class SaaSApiService {
  private tokenKey = 'saas_token'
  private refreshTokenKey = 'saas_refresh_token'
  private userKey = 'saas_user'

  // ===========================================================================
  // Authentication
  // ===========================================================================

  /**
   * Register a new SaaS user account
   */
  async register(data: SaaSRegisterRequest): Promise<SaaSTokenResponse> {
    const response = await apiFetch(`${SAAS_BASE_URL}/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data)
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Registration failed' }))
      throw new Error(error.detail || 'Registration failed')
    }

    const result: SaaSTokenResponse = await response.json()
    this.setToken(result.access_token)
    if (result.refresh_token) {
      this.setRefreshToken(result.refresh_token)
    }

    // Fetch and cache user profile (including role) immediately after registration
    await this.getProfile().catch(() => {})

    return result
  }

  /**
   * Canonical login entry point for the entire app.
   *
   * Hits `/saas/login` first (the SaaS endpoint, which returns the
   * refresh-token pair). On 401/403 falls back to `/auth/login` for
   * internal/staff users — that endpoint returns the same shape but
   * without a refresh token (internal users use the long-expiry
   * single-token pattern).
   *
   * After this lands, no app code should call `authApi.login` directly.
   * The two paths are funneled through this single method so callers
   * (Login.tsx, ClientLogin.tsx, SaaSLogin.tsx) don't have to know which
   * backend their user belongs to.
   */
  async login(email: string, password: string): Promise<SaaSTokenResponse> {
    // Try the SaaS endpoint first.
    let response = await apiFetch(`${SAAS_BASE_URL}/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password })
    })

    if (response.ok) {
      const result: SaaSTokenResponse = await response.json()
      this.setToken(result.access_token)
      if (result.refresh_token) this.setRefreshToken(result.refresh_token)
      await this.getProfile().catch(() => {})
      return { ...result, user_type: 'saas' }
    }

    // Fall back to the staff/internal endpoint for users who don't have
    // a SaaS record. We only fall through on 401/403/404 since those mean
    // "wrong endpoint or no user here"; other errors (rate-limit, lockout)
    // should surface as-is.
    if (![401, 403, 404].includes(response.status)) {
      const error = await response.json().catch(() => ({ detail: 'Login failed' }))
      throw new Error(error.detail || 'Invalid email or password')
    }

    response = await apiFetch(`${API_URL}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Login failed' }))
      throw new Error(error.detail || 'Invalid email or password')
    }

    // Internal-endpoint response shape: { access_token, user_type, user{...} }.
    // Coerce into the SaaSTokenResponse shape this method's contract returns.
    const internal = await response.json()
    const isSaaS = internal.user_type === 'saas'
    if (isSaaS) {
      // Defensive — /auth/login shouldn't return saas users in the fall-through,
      // but just in case, store under the saas keys.
      this.setToken(internal.access_token)
      await this.getProfile().catch(() => {})
    } else {
      // Internal user — store under the staff keys to preserve existing
      // routing (ProtectedRoute reads auth_token).
      localStorage.setItem('auth_token', internal.access_token)
      localStorage.setItem('auth_user', JSON.stringify(internal.user))
      localStorage.removeItem('is_saas_user')
      localStorage.removeItem('saas_token')
      localStorage.removeItem('saas_user')
    }

    return {
      access_token: internal.access_token,
      token_type: 'bearer',
      user_id: String(internal.user?.id ?? ''),
      expires_in: 0,
      user_type: isSaaS ? 'saas' : 'internal',
    } as SaaSTokenResponse
  }

  /**
   * Get current user profile
   */
  async getProfile(): Promise<SaaSUser> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/profile`)

    if (!response.ok) {
      throw new Error('Failed to fetch profile')
    }

    const user = await response.json()
    this.setUser(user)
    return user
  }

  /**
   * Partial-update current SaaS user profile.
   *
   * Currently supports ``theme`` (light/dark/null). Pass ``null`` to clear
   * the server-side preference back to "not set" (client falls back to
   * localStorage / its default).
   */
  async updateProfile(updates: {
    theme?: 'light' | 'dark' | null
    full_name?: string | null
    timezone?: string | null
  }): Promise<SaaSUser> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/profile`, {
      method: 'PATCH',
      body: JSON.stringify(updates),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to update profile' }))
      throw new Error(error.detail || 'Failed to update profile')
    }

    const user = await response.json()
    this.setUser(user)
    return user
  }

  /**
   * Verify email address using token from verification email.
   */
  async verifyEmail(token: string): Promise<{ message: string; verified: boolean }> {
    const response = await apiFetch(`${SAAS_BASE_URL}/verify-email`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token })
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Verification failed' }))
      throw new Error(error.detail || 'Verification failed')
    }

    return response.json()
  }

  /**
   * Change current user's password.
   * Returns a new access token to keep the session alive.
   */
  async changePassword(currentPassword: string, newPassword: string): Promise<{ message: string }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/profile/password`, {
      method: 'PUT',
      body: JSON.stringify({
        current_password: currentPassword,
        new_password: newPassword,
      }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to change password' }))
      throw new Error(error.detail || 'Failed to change password')
    }

    const result = await response.json()

    // Store the new access token (old ones were revoked)
    if (result.access_token) {
      this.setToken(result.access_token)
    }

    return result
  }

  /**
   * Refresh the access token
   */
  async refreshToken(): Promise<SaaSTokenResponse | null> {
    const refreshToken = this.getRefreshToken()
    if (!refreshToken) {
      return null
    }

    try {
      const response = await apiFetch(`${SAAS_BASE_URL}/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: refreshToken })
      })

      if (!response.ok) {
        // Refresh token invalid, logout
        this.logout()
        return null
      }

      const result: SaaSTokenResponse = await response.json()
      this.setToken(result.access_token)
      if (result.refresh_token) {
        this.setRefreshToken(result.refresh_token)
      }

      return result
    } catch {
      this.logout()
      return null
    }
  }

  /**
   * Logout and revoke tokens
   */
  async logout(): Promise<void> {
    try {
      const refreshToken = this.getRefreshToken()
      await this.authenticatedFetch(`${SAAS_BASE_URL}/logout`, {
        method: 'POST',
        body: JSON.stringify({ refresh_token: refreshToken || undefined })
      })
    } catch {
      // Ignore errors - clear local storage anyway
    }

    // Clear SaaS tokens
    localStorage.removeItem(this.tokenKey)
    localStorage.removeItem(this.refreshTokenKey)
    localStorage.removeItem(this.userKey)

    // Clear bridged auth data
    localStorage.removeItem('auth_token')
    localStorage.removeItem('auth_user')
    localStorage.removeItem('is_saas_user')
    localStorage.removeItem('is_demo_user')
  }

  // ===========================================================================
  // OAuth
  // ===========================================================================

  /**
   * Get OAuth authorization URL for a service.
   * Pass connectionId to reconnect an existing connection instead of creating a new one.
   */
  async getOAuthUrl(
    service: 'google-ads' | 'ga4' | 'meta-ads' | 'salesforce',
    redirectAfter?: string,
    connectionId?: string,
  ): Promise<string> {
    const params = new URLSearchParams()
    if (redirectAfter) params.set('redirect_after', redirectAfter)
    if (connectionId) params.set('connection_id', connectionId)
    const qs = params.toString() ? `?${params.toString()}` : ''
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/oauth/${service}/authorize${qs}`
    )

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to get OAuth URL' }))
      throw new Error(error.detail || 'OAuth not configured')
    }

    const data = await response.json()
    return data.auth_url
  }

  // ===========================================================================
  // Connection Management
  // ===========================================================================

  /**
   * Get status of all service connections
   */
  async getConnectionStatus(): Promise<ConnectionStatus> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/connections/status`)

    if (!response.ok) {
      throw new Error('Failed to fetch connection status')
    }

    return response.json()
  }

  /**
   * Test a service connection.
   * Pass connectionId to test a specific connection.
   */
  async testConnection(service: string, connectionId?: string): Promise<{ service: string; healthy: boolean; connection_id?: string }> {
    const params = connectionId ? `?connection_id=${connectionId}` : ''
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/connections/${service}/test${params}`,
      { method: 'POST' }
    )

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Connection test failed' }))
      throw new Error(error.detail || 'Connection test failed')
    }

    return response.json()
  }

  /**
   * Disconnect a service (all connections) or a specific connection.
   */
  async disconnectService(service: string, connectionId?: string): Promise<void> {
    const params = connectionId ? `?connection_id=${connectionId}` : ''
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/connections/${service}${params}`,
      { method: 'DELETE' }
    )

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to disconnect' }))
      throw new Error(error.detail || 'Failed to disconnect service')
    }
  }

  /**
   * Deactivate a single account (cancels sync jobs, removes account row)
   */
  async deactivateAccount(service: string, accountId: string): Promise<{ jobs_cancelled: number }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/accounts/deactivate`, {
      method: 'POST',
      body: JSON.stringify({ service, account_id: accountId })
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to deactivate account' }))
      throw new Error(error.detail || 'Failed to deactivate account')
    }

    return response.json()
  }

  /**
   * Reactivate a previously deactivated account
   */
  async reactivateAccount(service: string, accountId: string): Promise<void> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/accounts/reactivate`, {
      method: 'POST',
      body: JSON.stringify({ service, account_id: accountId })
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to reactivate account' }))
      throw new Error(error.detail || 'Failed to reactivate account')
    }
  }

  /**
   * Connect CTM using API credentials
   */
  async connectCTM(credentials: CTMConnectionRequest): Promise<void> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/connections/ctm`, {
      method: 'POST',
      body: JSON.stringify(credentials)
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to connect CTM' }))
      throw new Error(error.detail || 'Failed to connect CTM')
    }
  }

  /**
   * Connect Meta Ads using a System User token (never expires)
   */
  async connectMetaWithToken(credentials: MetaTokenConnectionRequest): Promise<MetaTokenConnectionResponse> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/connections/meta-ads/token`, {
      method: 'POST',
      body: JSON.stringify(credentials)
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to connect Meta Ads' }))
      throw new Error(error.detail || 'Failed to connect Meta Ads')
    }

    return response.json()
  }

  // ===========================================================================
  // Meta Ads Account Management
  // ===========================================================================

  /**
   * Get all available Meta ad accounts for the connected user
   */
  async getMetaAdAccounts(connectionId?: string): Promise<MetaAccountsResponse> {
    const params = connectionId ? `?connection_id=${connectionId}` : ''
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/oauth/meta-ads/accounts${params}`)

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to fetch Meta ad accounts' }))
      throw new Error(error.detail || 'Failed to fetch ad accounts')
    }

    return response.json()
  }

  /**
   * Select which Meta ad account(s) to connect and sync
   */
  async selectMetaAdAccounts(accountIds: string[], connectionId?: string): Promise<{
    message: string
    accounts: Array<{ account_id: string; account_name: string; backfill_triggered: boolean }>
  }> {
    const params = connectionId ? `?connection_id=${connectionId}` : ''
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/oauth/meta-ads/select-account${params}`, {
      method: 'POST',
      body: JSON.stringify({ account_ids: accountIds })
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to select ad accounts' }))
      throw new Error(error.detail || 'Failed to select ad accounts')
    }

    return response.json()
  }

  // ===========================================================================
  // Meta Pages — Lead Retrieval
  // ===========================================================================

  /**
   * Get available Facebook Pages for lead form connection
   */
  async getMetaPages(connectionId?: string): Promise<{
    pages: Array<{
      id: string
      name: string
      has_leadgen_forms: boolean
      is_selected: boolean
      is_subscribed: boolean
      leads_count: number
    }>
    connection_id: string
  }> {
    const params = connectionId ? `?connection_id=${connectionId}` : ''
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/oauth/meta-ads/pages${params}`)
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to fetch pages' }))
      throw new Error(error.detail || 'Failed to fetch pages')
    }
    return response.json()
  }

  /**
   * Connect selected Facebook Pages for lead retrieval via webhooks
   */
  async selectMetaPages(pageIds: string[], connectionId?: string): Promise<{
    message: string
    pages: Array<{
      page_id: string
      page_name: string
      is_subscribed: boolean
      subscription_error: string | null
    }>
  }> {
    const params = connectionId ? `?connection_id=${connectionId}` : ''
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/oauth/meta-ads/select-pages${params}`, {
      method: 'POST',
      body: JSON.stringify({ page_ids: pageIds })
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to connect pages' }))
      throw new Error(error.detail || 'Failed to connect pages')
    }
    return response.json()
  }

  // ===========================================================================
  // Meta Leads Access Health (Business Manager assignment status)
  // ===========================================================================

  /**
   * Returns Meta Pages whose Leads Access assignment is missing/revoked/stale.
   * Banner uses this to decide whether to render.
   */
  async getMetaLeadsAccessStatus(): Promise<{
    needs_attention: boolean
    pages: Array<{
      page_id: string
      page_name: string | null
      status: 'revoked' | 'stale'
      last_checked_at: string | null
      last_lead_received_at: string | null
    }>
  }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/meta/leads-access-status`)
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to fetch status' }))
      throw new Error(error.detail || 'Failed to fetch status')
    }
    return response.json()
  }

  /**
   * Dispatches an on-demand probe for the current org. The banner polls
   * getMetaLeadsAccessStatus afterward to pick up updated state.
   */
  async recheckMetaLeadsAccess(): Promise<{ status: string; org_id: string }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/meta/leads-access-status/recheck`, {
      method: 'POST',
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to dispatch recheck' }))
      throw new Error(error.detail || 'Failed to dispatch recheck')
    }
    return response.json()
  }

  // ===========================================================================
  // Meta Leads — Organization Lead Management
  // ===========================================================================

  /**
   * List meta leads for current org
   */
  async getMetaLeads(params?: {
    status?: string
    page_id?: string
    campaign_id?: string
    search?: string
    sort?: string
    order?: string
    page?: number
    per_page?: number
  }): Promise<{
    leads: MetaLead[]
    total: number
    page: number
    per_page: number
    pages: number
  }> {
    const searchParams = new URLSearchParams()
    if (params?.status) searchParams.set('status', params.status)
    if (params?.page_id) searchParams.set('page_id', params.page_id)
    if (params?.campaign_id) searchParams.set('campaign_id', params.campaign_id)
    if (params?.search) searchParams.set('search', params.search)
    if (params?.sort) searchParams.set('sort', params.sort)
    if (params?.order) searchParams.set('order', params.order)
    if (params?.page) searchParams.set('page', String(params.page))
    if (params?.per_page) searchParams.set('per_page', String(params.per_page))

    const qs = searchParams.toString() ? `?${searchParams.toString()}` : ''
    const response = await this.authenticatedFetch(`${API_URL}/meta-leads-webhook/leads/${qs}`)
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to fetch leads' }))
      throw new Error(error.detail || 'Failed to fetch leads')
    }
    return response.json()
  }

  /**
   * Get a single meta lead by ID
   */
  async getMetaLead(leadId: number): Promise<MetaLead> {
    const response = await this.authenticatedFetch(`${API_URL}/meta-leads-webhook/leads/${leadId}`)
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Lead not found' }))
      throw new Error(error.detail || 'Lead not found')
    }
    return response.json()
  }

  /**
   * Update a meta lead's status
   */
  async updateMetaLead(leadId: number, update: { status: string }): Promise<MetaLead> {
    const response = await this.authenticatedFetch(`${API_URL}/meta-leads-webhook/leads/${leadId}`, {
      method: 'PATCH',
      body: JSON.stringify(update)
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to update lead' }))
      throw new Error(error.detail || 'Failed to update lead')
    }
    return response.json()
  }

  /**
   * Promote a meta lead to the power dialer
   */
  async promoteMetaLead(leadId: number, options?: {
    facility_name?: string
    assign_rep_id?: number
  }): Promise<{ meta_lead_id: number; dialer_lead_id: number; status: string }> {
    const response = await this.authenticatedFetch(`${API_URL}/meta-leads-webhook/leads/${leadId}/promote`, {
      method: 'POST',
      body: JSON.stringify(options || {})
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to promote lead' }))
      throw new Error(error.detail || 'Failed to promote lead')
    }
    return response.json()
  }

  /**
   * Get meta leads stats
   */
  async getMetaLeadStats(): Promise<{
    total: number
    by_status: Record<string, number>
    by_page: Array<{ page_id: string; count: number }>
    today: number
    this_week: number
  }> {
    const response = await this.authenticatedFetch(`${API_URL}/meta-leads-webhook/leads/stats/`)
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to fetch stats' }))
      throw new Error(error.detail || 'Failed to fetch stats')
    }
    return response.json()
  }

  /**
   * Get connected pages for current org
   */
  async getConnectedPages(): Promise<Array<{
    id: string
    page_id: string
    page_name: string | null
    is_active: boolean
    is_subscribed: boolean
    subscription_error: string | null
    connected_at: string | null
    last_lead_received_at: string | null
    leads_count: number
  }>> {
    const response = await this.authenticatedFetch(`${API_URL}/meta-leads-webhook/pages/`)
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to fetch pages' }))
      throw new Error(error.detail || 'Failed to fetch pages')
    }
    return response.json()
  }

  /**
   * Trigger a historical backfill of leads for a connected page
   */
  async backfillMetaLeads(pageId: string, sinceDate?: string, untilDate?: string): Promise<{
    task_id: string
    page_id: string
    page_name: string | null
    since_date: string | null
    until_date: string | null
    status: string
  }> {
    const body: Record<string, string> = {}
    if (sinceDate) body.since_date = sinceDate
    if (untilDate) body.until_date = untilDate

    const response = await this.authenticatedFetch(
      `${API_URL}/meta-leads-webhook/pages/${pageId}/backfill`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to start backfill' }))
      throw new Error(error.detail || 'Failed to start backfill')
    }
    return response.json()
  }

  /**
   * Disconnect a Facebook Page from lead retrieval
   */
  async disconnectMetaPage(pageId: string): Promise<{ status: string; page_id: string }> {
    const response = await this.authenticatedFetch(
      `${API_URL}/meta-leads-webhook/pages/${pageId}`,
      { method: 'DELETE' }
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to disconnect page' }))
      throw new Error(error.detail || 'Failed to disconnect page')
    }
    return response.json()
  }

  // ===========================================================================
  // SaaS Meta Dashboard (Live Data)
  // ===========================================================================

  /**
   * Get Meta Ads connection status for current user
   */
  async getMetaConnectionStatus(): Promise<SaaSMetaConnectionStatus> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/meta/status`)

    if (!response.ok) {
      throw new Error('Failed to fetch Meta connection status')
    }

    return response.json()
  }

  /**
   * Get Meta Ads KPIs for selected account
   */
  async getMetaKPIs(days: number = 30): Promise<SaaSMetaKPIs> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/meta/kpis?days=${days}`)

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to fetch KPIs' }))
      throw new Error(error.detail || 'Failed to fetch Meta KPIs')
    }

    return response.json()
  }

  /**
   * Get Meta Ads campaigns for selected account
   */
  async getMetaCampaigns(days: number = 30, statusFilter?: string): Promise<SaaSMetaCampaign[]> {
    const params = new URLSearchParams({ days: days.toString() })
    if (statusFilter) {
      params.append('status_filter', statusFilter)
    }

    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/meta/campaigns?${params}`)

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to fetch campaigns' }))
      throw new Error(error.detail || 'Failed to fetch campaigns')
    }

    return response.json()
  }

  /**
   * Get daily performance breakdown
   */
  async getMetaDailyBreakdown(days: number = 30): Promise<{ data: SaaSMetaDailyData[] }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/meta/daily-breakdown?days=${days}`)

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to fetch daily data' }))
      throw new Error(error.detail || 'Failed to fetch daily data')
    }

    return response.json()
  }

  // ===========================================================================
  // Billing
  // ===========================================================================

  /**
   * Create Stripe customer for current user
   */
  async createStripeCustomer(): Promise<{ stripe_customer_id: string }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/billing/create-customer`, {
      method: 'POST'
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to create billing account' }))
      throw new Error(error.detail || 'Failed to create billing account')
    }

    return response.json()
  }

  /**
   * Create a Stripe subscription and return client_secret for embedded payment
   */
  async createSubscription(): Promise<{ subscription_id: string; client_secret: string }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/billing/create-subscription`, {
      method: 'POST'
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to create subscription' }))
      throw new Error(error.detail || 'Failed to create subscription')
    }
    return response.json()
  }

  /**
   * Create a checkout session and get redirect URL
   */
  async createCheckoutSession(successUrl?: string, cancelUrl?: string): Promise<CheckoutSessionResponse> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/billing/create-checkout-session`, {
      method: 'POST',
      body: JSON.stringify({
        success_url: successUrl,
        cancel_url: cancelUrl
      })
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to create checkout session' }))
      throw new Error(error.detail || 'Failed to start checkout')
    }

    return response.json()
  }

  /**
   * Get current subscription status
   */
  async getSubscriptionStatus(): Promise<SubscriptionStatus> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/billing/subscription`)

    if (!response.ok) {
      throw new Error('Failed to fetch subscription status')
    }

    return response.json()
  }

  /**
   * Create customer portal session for subscription management
   */
  async createPortalSession(returnUrl: string): Promise<PortalSessionResponse> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/billing/customer-portal`, {
      method: 'POST',
      body: JSON.stringify({ return_url: returnUrl })
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to access billing portal' }))
      throw new Error(error.detail || 'Failed to access billing portal')
    }

    return response.json()
  }

  /**
   * Get billing history
   */
  async getBillingHistory(limit: number = 20): Promise<BillingEvent[]> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/billing/history?limit=${limit}`)

    if (!response.ok) {
      throw new Error('Failed to fetch billing history')
    }

    return response.json()
  }

  // ===========================================================================
  // Sync Management
  // ===========================================================================

  async getSyncStatus(): Promise<SyncStatusResponse> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/sync/status`)
    if (!response.ok) {
      throw new Error('Failed to fetch sync status')
    }
    return response.json()
  }

  async getSyncJobs(platform?: string, status?: string, limit: number = 20): Promise<SyncJobSummary[]> {
    const params = new URLSearchParams()
    if (platform) params.set('platform', platform)
    if (status) params.set('status_filter', status)
    params.set('limit', String(limit))
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/sync/jobs?${params}`)
    if (!response.ok) {
      throw new Error('Failed to fetch sync jobs')
    }
    return response.json()
  }

  async getSyncJobDetail(jobId: string): Promise<SyncJobSummary> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/sync/jobs/${jobId}`)
    if (!response.ok) {
      throw new Error('Failed to fetch sync job detail')
    }
    return response.json()
  }

  async triggerSync(request: TriggerSyncRequest): Promise<SyncJobSummary> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/sync/trigger`, {
      method: 'POST',
      body: JSON.stringify(request)
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to trigger sync' }))
      throw new Error(error.detail || 'Failed to trigger sync')
    }
    return response.json()
  }

  async getConnectedAccounts(): Promise<ConnectedAccountStatus[]> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/sync/accounts`)
    if (!response.ok) {
      throw new Error('Failed to fetch connected accounts')
    }
    return response.json()
  }

  async getSyncMetrics(): Promise<SyncMetricsResponse> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/sync/metrics`)
    if (!response.ok) {
      throw new Error('Failed to fetch sync metrics')
    }
    return response.json()
  }

  async getAccountSyncHistory(accountId: string, limit: number = 20): Promise<SyncJobSummary[]> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/sync/accounts/${accountId}/history?limit=${limit}`)
    if (!response.ok) {
      throw new Error('Failed to fetch account sync history')
    }
    return response.json()
  }

  async getConnectionHealth(): Promise<TenantConnectionHealthResponse> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/sync/health`)
    if (!response.ok) {
      throw new Error('Failed to fetch connection health')
    }
    return response.json()
  }

  async getDiscoveryStatus(platform?: string): Promise<DiscoveryStatusResponse> {
    const params = platform ? `?platform=${platform}` : ''
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/sync/discovery-status${params}`)
    if (!response.ok) {
      throw new Error('Failed to fetch discovery status')
    }
    return response.json()
  }

  // ===========================================================================
  // Google Ads Account Selection
  // ===========================================================================

  /**
   * Get all discovered Google Ads accounts for the org (after OAuth discovery).
   */
  async getDiscoveredGoogleAdsAccounts(connectionId?: string): Promise<DiscoveredGoogleAdsAccount[]> {
    const params = connectionId ? `?connection_id=${connectionId}` : ''
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/google-ads/accounts/discovered${params}`)
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to fetch discovered accounts' }))
      throw new Error(error.detail || 'Failed to fetch discovered accounts')
    }
    return response.json()
  }

  /**
   * Activate selected Google Ads accounts for syncing.
   */
  async activateGoogleAdsAccounts(
    accountIds: number[],
    connectionId?: string,
  ): Promise<{ message: string; activated: number; accounts: Array<{ customer_id: number; customer_name: string }> }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/google-ads/accounts/activate`, {
      method: 'POST',
      body: JSON.stringify({
        account_ids: accountIds,
        connection_id: connectionId,
      }),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to activate accounts' }))
      throw new Error(error.detail || 'Failed to activate accounts')
    }
    return response.json()
  }

  // ===========================================================================
  // GA4 Property Selection
  // ===========================================================================

  /**
   * Get all discovered GA4 properties for the org (after OAuth discovery).
   */
  async getDiscoveredGA4Properties(connectionId?: string): Promise<DiscoveredGA4Property[]> {
    const params = connectionId ? `?connection_id=${connectionId}` : ''
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/ga4/accounts/discovered${params}`)
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to fetch discovered properties' }))
      throw new Error(error.detail || 'Failed to fetch discovered properties')
    }
    return response.json()
  }

  /**
   * Activate selected GA4 properties for syncing.
   */
  async activateGA4Properties(
    propertyIds: string[],
    connectionId?: string,
  ): Promise<{ message: string; activated: number; properties: Array<{ property_id: string; property_name: string }> }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/ga4/accounts/activate`, {
      method: 'POST',
      body: JSON.stringify({
        property_ids: propertyIds,
        connection_id: connectionId,
      }),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to activate properties' }))
      throw new Error(error.detail || 'Failed to activate properties')
    }
    return response.json()
  }

  // ===========================================================================
  // Team / Invitations
  // ===========================================================================
  //
  // The org-level role enum (rep | manager | admin | biller) is the same
  // enum used per-facility. A member with `scope='all'` (empty
  // facility_ids) sees every facility in the org; `scope='specific'`
  // means they only see the listed facilities.

  async getMembers(): Promise<OrgMember[]> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/members`)
    if (!response.ok) throw new Error('Failed to fetch members')
    return response.json()
  }

  async getInvitations(statusFilter?: string): Promise<any[]> {
    const params = statusFilter ? `?status_filter=${statusFilter}` : ''
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/invitations${params}`)
    if (!response.ok) throw new Error('Failed to fetch invitations')
    return response.json()
  }

  async createInvitation(
    email: string,
    role: OrgRole | string = 'rep',
    facilityIds: string[] = [],
  ): Promise<any> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/invitations`, {
      method: 'POST',
      body: JSON.stringify({ email, role, facility_ids: facilityIds })
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to send invitation' }))
      throw new Error(error.detail || 'Failed to send invitation')
    }
    return response.json()
  }

  async revokeInvitation(invitationId: string): Promise<any> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/invitations/${invitationId}`, {
      method: 'DELETE'
    })
    if (!response.ok) throw new Error('Failed to revoke invitation')
    return response.json()
  }

  async resendInvitation(invitationId: string): Promise<any> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/invitations/${invitationId}/resend`,
      { method: 'POST' },
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to resend invitation' }))
      throw new Error(error.detail || 'Failed to resend invitation')
    }
    return response.json()
  }

  async acceptInvitation(token: string): Promise<any> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/invitations/accept`, {
      method: 'POST',
      body: JSON.stringify({ token })
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to accept invitation' }))
      throw new Error(error.detail || 'Failed to accept invitation')
    }
    return response.json()
  }

  async previewInvitation(token: string): Promise<{
    org_name: string
    role: string
    inviter_name: string | null
    email: string
    expires_at: string
    status: string
  }> {
    // Public, unauthenticated GET — the token itself is the capability.
    const response = await fetch(
      `${SAAS_BASE_URL}/invitations/preview?token=${encodeURIComponent(token)}`,
      { method: 'GET' }
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Invalid invitation' }))
      const err = new Error(error.detail || 'Invalid invitation') as Error & { status?: number }
      err.status = response.status
      throw err
    }
    return response.json()
  }

  async updateMemberRole(
    memberId: string,
    role: OrgRole | string,
    facilityIds?: string[],
  ): Promise<any> {
    const body: { role: OrgRole | string; facility_ids?: string[] } = { role }
    if (facilityIds !== undefined) {
      body.facility_ids = facilityIds
    }
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/members/${memberId}/role`, {
      method: 'PUT',
      body: JSON.stringify(body),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to update role' }))
      throw new Error(error.detail || 'Failed to update role')
    }
    return response.json()
  }

  async removeMember(memberId: string): Promise<any> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/members/${memberId}`, {
      method: 'DELETE'
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to remove member' }))
      throw new Error(error.detail || 'Failed to remove member')
    }
    return response.json()
  }

  // ===========================================================================
  // User Groups
  // ===========================================================================

  async getUserGroups(): Promise<{ groups: UserGroup[] }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/user-groups/`)
    if (!response.ok) throw new Error('Failed to fetch user groups')
    return response.json()
  }

  async createUserGroup(name: string, description?: string | null): Promise<UserGroup> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/user-groups/`, {
      method: 'POST',
      body: JSON.stringify({ name, description: description ?? null }),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to create group' }))
      throw new Error(error.detail || 'Failed to create group')
    }
    return response.json()
  }

  async updateUserGroup(
    groupId: string,
    updates: { name?: string; description?: string | null },
  ): Promise<UserGroup> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/user-groups/${groupId}`, {
      method: 'PUT',
      body: JSON.stringify(updates),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to update group' }))
      throw new Error(error.detail || 'Failed to update group')
    }
    return response.json()
  }

  async deleteUserGroup(groupId: string): Promise<void> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/user-groups/${groupId}`, {
      method: 'DELETE',
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to delete group' }))
      throw new Error(error.detail || 'Failed to delete group')
    }
  }

  async getUserGroupMembers(groupId: string): Promise<{ members: UserGroupMember[] }> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/user-groups/${groupId}/members`,
    )
    if (!response.ok) throw new Error('Failed to fetch group members')
    return response.json()
  }

  async addUserGroupMember(groupId: string, userId: number): Promise<UserGroupMember> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/user-groups/${groupId}/members`,
      {
        method: 'POST',
        body: JSON.stringify({ user_id: userId }),
      },
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to add member' }))
      throw new Error(error.detail || 'Failed to add member')
    }
    return response.json()
  }

  async removeUserGroupMember(groupId: string, userId: number): Promise<void> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/user-groups/${groupId}/members/${userId}`,
      { method: 'DELETE' },
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to remove member' }))
      throw new Error(error.detail || 'Failed to remove member')
    }
  }

  async getMyUserGroups(): Promise<{ groups: MyUserGroup[] }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/user-groups/me`)
    if (!response.ok) throw new Error('Failed to fetch your groups')
    return response.json()
  }

  // ===========================================================================
  // Usage Metering
  // ===========================================================================

  async getUsage(): Promise<any> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/usage/`)
    if (!response.ok) throw new Error('Failed to fetch usage')
    return response.json()
  }

  async getUsageHistory(metricType: string = 'ai_queries', period: string = 'daily', days: number = 30): Promise<any[]> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/usage/history?metric_type=${metricType}&period=${period}&days=${days}`
    )
    if (!response.ok) throw new Error('Failed to fetch usage history')
    return response.json()
  }

  // ===========================================================================
  // Admin Console
  // ===========================================================================

  async getAdminOverview(): Promise<any> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/admin/overview`)
    if (!response.ok) throw new Error('Failed to fetch admin overview')
    return response.json()
  }

  async getFacilities(): Promise<any> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/admin/facilities`)
    if (!response.ok) throw new Error('Failed to fetch facilities')
    return response.json()
  }

  async addFacility(facility: any): Promise<any> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/admin/facilities`, {
      method: 'POST',
      body: JSON.stringify(facility)
    })
    if (!response.ok) throw new Error('Failed to add facility')
    return response.json()
  }

  async updateFacility(index: number, facility: any): Promise<any> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/admin/facilities/${index}`, {
      method: 'PUT',
      body: JSON.stringify(facility)
    })
    if (!response.ok) throw new Error('Failed to update facility')
    return response.json()
  }

  async removeFacility(index: number): Promise<any> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/admin/facilities/${index}`, {
      method: 'DELETE'
    })
    if (!response.ok) throw new Error('Failed to remove facility')
    return response.json()
  }

  // ===========================================================================
  // Tenant-tier Facilities (Epic 12 Phase 2b)
  //
  // Operates on the new `facilities` TABLE (the multi-tenant facility
  // model). Distinct from the legacy JSON-blob helpers above —
  // `getFacilities()` reads `org.settings["facilities"]`, while
  // `listTenantFacilities()` reads the dedicated table.
  // ===========================================================================

  async listTenantFacilities(): Promise<TenantFacility[]> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/facilities/`)
    if (!response.ok) throw new Error('Failed to load facilities')
    return response.json()
  }

  async createTenantFacility(input: TenantFacilityCreate): Promise<TenantFacility> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/facilities/`, {
      method: 'POST',
      body: JSON.stringify(input),
    })
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to create facility' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to create facility')
    }
    return response.json()
  }

  async updateTenantFacility(
    facilityId: string,
    input: TenantFacilityUpdate,
  ): Promise<TenantFacility> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/${facilityId}`,
      { method: 'PATCH', body: JSON.stringify(input) },
    )
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to update facility' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to update facility')
    }
    return response.json()
  }

  async archiveTenantFacility(
    facilityId: string,
    options?: { reassignTo?: string },
  ): Promise<{
    status: string
    facility_id: string
    reassigned_to: string | null
    moved_counts: Record<string, number>
  }> {
    const qs = options?.reassignTo
      ? `?reassign_to=${encodeURIComponent(options.reassignTo)}`
      : ''
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/${facilityId}${qs}`,
      { method: 'DELETE' },
    )
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to archive facility' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to archive facility')
    }
    return response.json()
  }

  async reassignAdAccountFacility(
    platform: 'google' | 'meta' | 'meta_page' | 'ga4' | 'ctm',
    accountId: string,
    facilityId: string | null,
  ): Promise<{ platform: string; account_id: string; facility_id: string | null }> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/accounts/${platform}/${encodeURIComponent(accountId)}`,
      { method: 'PATCH', body: JSON.stringify({ facility_id: facilityId }) },
    )
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to reassign ad account' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to reassign ad account')
    }
    return response.json()
  }

  async createFacilityCampaignOverride(
    input: FacilityCampaignOverrideCreate,
  ): Promise<FacilityCampaignOverride> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/campaign-overrides`,
      { method: 'POST', body: JSON.stringify(input) },
    )
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to create override' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to create override')
    }
    return response.json()
  }

  async deleteFacilityCampaignOverride(overrideId: string): Promise<{ status: string; id: string }> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/campaign-overrides/${overrideId}`,
      { method: 'DELETE' },
    )
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to delete override' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to delete override')
    }
    return response.json()
  }

  async setCtmSourceFacility(
    trackingSource: string,
    facilityId: string | null,
  ): Promise<{ status: string; tracking_source: string; facility_id?: string | null }> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/ctm-sources/${encodeURIComponent(trackingSource)}/facility`,
      { method: 'PUT', body: JSON.stringify({ facility_id: facilityId }) },
    )
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to map CTM source' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to map CTM source')
    }
    return response.json()
  }

  async listAccountCampaigns(
    platform: 'google' | 'meta',
    accountId: string,
  ): Promise<AccountCampaignsResponse> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/accounts/${platform}/${encodeURIComponent(accountId)}/campaigns`,
    )
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to load campaigns' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to load campaigns')
    }
    return response.json()
  }

  // ===========================================================================
  // Facilities Mapping Workbench (Epic 12 Phase 8a)
  // ===========================================================================

  async getFacilityInventory(): Promise<FacilityInventory> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/facilities/inventory`)
    if (!response.ok) throw new Error('Failed to load facility inventory')
    return response.json()
  }

  async getFacilityRecommendations(): Promise<FacilityRecommendations> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/facilities/recommendations`)
    if (!response.ok) throw new Error('Failed to load recommendations')
    return response.json()
  }

  async dismissExistingMatchRecommendation(
    input: DismissExistingMatchInput,
  ): Promise<void> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/recommendations/dismiss/existing-match`,
      { method: 'POST', body: JSON.stringify(input) },
    )
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to dismiss recommendation' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to dismiss recommendation')
    }
  }

  async dismissNewProposalRecommendation(
    input: DismissNewProposalInput,
  ): Promise<void> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/recommendations/dismiss/new-proposal`,
      { method: 'POST', body: JSON.stringify(input) },
    )
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to dismiss proposal' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to dismiss proposal')
    }
  }

  async acceptNewFacilityProposal(
    input: AcceptNewProposalInput,
  ): Promise<AcceptNewProposalResult> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/recommendations/accept`,
      { method: 'POST', body: JSON.stringify(input) },
    )
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to create facility from proposal' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to create facility from proposal')
    }
    return response.json()
  }

  async listFacilityUserAssignments(facilityId: string): Promise<UserFacilityAssignment[]> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/facilities/${facilityId}/users`)
    if (!response.ok) throw new Error('Failed to load facility users')
    return response.json()
  }

  async createFacilityUserAssignment(
    facilityId: string,
    input: UserFacilityAssignmentCreate,
  ): Promise<UserFacilityAssignment> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/${facilityId}/users`,
      { method: 'POST', body: JSON.stringify(input) },
    )
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to add user to facility' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to add user to facility')
    }
    return response.json()
  }

  async updateFacilityUserAssignment(
    facilityId: string,
    assignmentId: string,
    input: UserFacilityAssignmentUpdate,
  ): Promise<UserFacilityAssignment> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/${facilityId}/users/${assignmentId}`,
      { method: 'PATCH', body: JSON.stringify(input) },
    )
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to update facility user' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to update facility user')
    }
    return response.json()
  }

  async deleteFacilityUserAssignment(
    facilityId: string,
    assignmentId: string,
  ): Promise<{ status: string; id: string }> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/${facilityId}/users/${assignmentId}`,
      { method: 'DELETE' },
    )
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to remove facility user' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to remove facility user')
    }
    return response.json()
  }

  async listLeadSourceOverrides(): Promise<LeadSourceOverride[]> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/lead-source-overrides`,
    )
    if (!response.ok) throw new Error('Failed to load lead source overrides')
    return response.json()
  }

  async createLeadSourceOverride(input: LeadSourceOverrideCreate): Promise<LeadSourceOverride> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/lead-source-overrides`,
      { method: 'POST', body: JSON.stringify(input) },
    )
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to create lead source override' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to create lead source override')
    }
    return response.json()
  }

  async updateLeadSourceOverride(
    overrideId: string,
    input: LeadSourceOverrideUpdate,
  ): Promise<LeadSourceOverride> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/lead-source-overrides/${overrideId}`,
      { method: 'PATCH', body: JSON.stringify(input) },
    )
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to update lead source override' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to update lead source override')
    }
    return response.json()
  }

  async deleteLeadSourceOverride(overrideId: string): Promise<{ status: string; id: string }> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/lead-source-overrides/${overrideId}`,
      { method: 'DELETE' },
    )
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to delete lead source override' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to delete lead source override')
    }
    return response.json()
  }

  // ===========================================================================
  // Per-facility goals (Epic 12 Phase 5.5)
  // ===========================================================================

  async listFacilityGoals(facilityId: string, activeOnly = false): Promise<FacilityGoal[]> {
    const qs = activeOnly ? '?active_only=true' : ''
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/${facilityId}/goals${qs}`,
    )
    if (!response.ok) throw new Error('Failed to load facility goals')
    return response.json()
  }

  async createFacilityGoal(
    facilityId: string,
    input: FacilityGoalCreate,
  ): Promise<FacilityGoal> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/${facilityId}/goals`,
      { method: 'POST', body: JSON.stringify(input) },
    )
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to create goal' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to create goal')
    }
    return response.json()
  }

  async updateFacilityGoal(
    facilityId: string,
    goalId: string,
    input: FacilityGoalUpdate,
  ): Promise<FacilityGoal> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/${facilityId}/goals/${goalId}`,
      { method: 'PATCH', body: JSON.stringify(input) },
    )
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to update goal' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to update goal')
    }
    return response.json()
  }

  async deleteFacilityGoal(facilityId: string, goalId: string): Promise<void> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/facilities/${facilityId}/goals/${goalId}`,
      { method: 'DELETE' },
    )
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to delete goal' }))
      throw new Error(typeof err.detail === 'string' ? err.detail : 'Failed to delete goal')
    }
  }

  async getCurrentFacilityGoals(): Promise<Record<string, Record<string, FacilityGoalSummary>>> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/facilities/goals/current`)
    if (!response.ok) throw new Error('Failed to load current facility goals')
    return response.json()
  }

  // ===========================================================================
  // BAA — document, signatories, posture, sub-processors
  // ===========================================================================

  async getBaaDocument(): Promise<BAADocumentResponse> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/baa/document`)
    if (!response.ok) throw new Error('Failed to load BAA document')
    return response.json()
  }

  async getBaaSignatories(): Promise<BAASignatoryItem[]> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/baa/signatories`)
    if (!response.ok) throw new Error('Failed to load BAA signatories')
    return response.json()
  }

  async getBaaPosture(): Promise<BAAPostureItem[]> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/baa/posture`)
    if (!response.ok) throw new Error('Failed to load BAA posture')
    return response.json()
  }

  async getBaaSubProcessors(): Promise<SubProcessorItem[]> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/baa/sub-processors`)
    if (!response.ok) throw new Error('Failed to load sub-processors')
    return response.json()
  }

  async getBaaTemplate(): Promise<BAATemplate> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/baa/template`)
    if (!response.ok) throw new Error('Failed to load BAA template')
    return response.json()
  }

  async acceptBaaClickthrough(body: BAAAcceptRequest): Promise<BAAAcceptResponse> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/baa/clickthrough`, {
      method: 'POST',
      body: JSON.stringify(body),
    })
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: 'Failed to accept BAA' }))
      const detail = typeof err?.detail === 'string'
        ? err.detail
        : (err?.detail?.error ?? 'Failed to accept BAA')
      const e = new Error(detail) as Error & { status?: number; raw?: unknown }
      e.status = response.status
      e.raw = err
      throw e
    }
    return response.json()
  }

  // ===========================================================================
  // RBAC — capability matrix
  // ===========================================================================

  async getCapabilityMatrix(): Promise<CapabilityMatrixResponse> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/user-groups/capabilities/matrix`)
    if (!response.ok) {
      throw new Error('Failed to load capability matrix')
    }
    return response.json()
  }

  /**
   * The current user's fully-resolved effective capability set (owner →
   * per-user override → per-group override → role override → default).
   * Readable by any member — used by the frontend capability gate so it
   * matches what the backend enforces, including per-user/group grants.
   */
  async getMyCapabilities(): Promise<MyCapabilitiesResponse> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/user-groups/capabilities/me`)
    if (!response.ok) {
      throw new Error('Failed to load capabilities')
    }
    return response.json()
  }

  // ===========================================================================
  // RBAC — per-user capability overrides
  // ===========================================================================

  async getMemberCapabilities(userId: number): Promise<MemberCapabilitiesResponse> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/user-groups/members/${userId}/capabilities`,
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to load member permissions' }))
      throw new Error(error.detail || 'Failed to load member permissions')
    }
    return response.json()
  }

  /** Upsert (allowed=true/false) or clear (allowed=null) a per-user override. */
  async setMemberCapability(
    userId: number,
    capabilityKey: string,
    allowed: boolean | null,
  ): Promise<{ user_id: number; capability_key: string; allowed: boolean | null }> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/user-groups/members/${userId}/capabilities/${encodeURIComponent(capabilityKey)}`,
      { method: 'PUT', body: JSON.stringify({ allowed }) },
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to update permission' }))
      throw new Error(error.detail || 'Failed to update permission')
    }
    return response.json()
  }

  async toggleRoleCapability(
    role: string,
    capabilityKey: string,
    allowed: boolean,
  ): Promise<{ role: string; capability_key: string; allowed: boolean }> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/user-groups/capabilities/role/${encodeURIComponent(role)}/${encodeURIComponent(capabilityKey)}`,
      { method: 'PUT', body: JSON.stringify({ allowed }) },
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to update role capability' }))
      throw new Error(error.detail || 'Failed to update role capability')
    }
    return response.json()
  }

  async setGroupCapabilityOverride(
    groupId: string,
    capabilityKey: string,
    allowed: boolean | null,
  ): Promise<{ group_id: string; capability_key: string; allowed: boolean | null }> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/user-groups/${encodeURIComponent(groupId)}/capabilities/${encodeURIComponent(capabilityKey)}`,
      { method: 'PUT', body: JSON.stringify({ allowed }) },
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to set group override' }))
      throw new Error(error.detail || 'Failed to set group override')
    }
    return response.json()
  }

  // ===========================================================================
  // Organization ownership transfer (O.4 Danger Zone)
  // ===========================================================================

  async transferOrganizationOwnership(
    newOwnerEmail: string,
    confirmEmail: string,
  ): Promise<TransferOwnershipResponse> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/org/transfer-ownership`, {
      method: 'POST',
      body: JSON.stringify({
        new_owner_email: newOwnerEmail,
        confirm_email: confirmEmail,
      }),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to transfer ownership' }))
      throw new Error(error.detail || 'Failed to transfer ownership')
    }
    return response.json()
  }

  // ===========================================================================
  // Audit Trail (HIPAA)
  // ===========================================================================

  async getAuditLogs(params: {
    date_from: string; date_to: string;
    action?: string; resource_type?: string; user_id?: number;
    page?: number; page_size?: number;
  }): Promise<AuditLogListResponse> {
    const qs = new URLSearchParams()
    qs.set('date_from', params.date_from)
    qs.set('date_to', params.date_to)
    if (params.action) qs.set('action', params.action)
    if (params.resource_type) qs.set('resource_type', params.resource_type)
    if (params.user_id) qs.set('user_id', String(params.user_id))
    qs.set('page', String(params.page || 1))
    qs.set('page_size', String(params.page_size || 50))
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/admin/audit/logs?${qs}`)
    if (!response.ok) throw new Error('Failed to fetch audit logs')
    return response.json()
  }

  async getAuditSummary(params: { date_from: string; date_to: string }): Promise<any> {
    const qs = new URLSearchParams({ date_from: params.date_from, date_to: params.date_to })
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/admin/audit/logs/summary?${qs}`)
    if (!response.ok) throw new Error('Failed to fetch audit summary')
    return response.json()
  }

  async downloadAuditExport(params: { date_from: string; date_to: string; format?: string }): Promise<void> {
    const fmt = params.format || 'csv'
    const qs = new URLSearchParams({ date_from: params.date_from, date_to: params.date_to, format: fmt })
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/admin/audit/logs/export?${qs}`)
    if (!response.ok) throw new Error('Failed to export audit logs')
    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    const fromDate = params.date_from.slice(0, 10).replace(/-/g, '')
    const toDate = params.date_to.slice(0, 10).replace(/-/g, '')
    a.download = `audit_log_${fromDate}_${toDate}.${fmt}`
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
  }

  // ===========================================================================
  // Settings & BAA
  // ===========================================================================

  async getOrgSettings(): Promise<any> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/settings`)
    if (!response.ok) throw new Error('Failed to fetch settings')
    return response.json()
  }

  async updateOrgSettings(settings: any): Promise<any> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/settings`, {
      method: 'PUT',
      body: JSON.stringify(settings)
    })
    if (!response.ok) throw new Error('Failed to update settings')
    return response.json()
  }

  async getBAAStatus(): Promise<any> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/baa/status`)
    if (!response.ok) throw new Error('Failed to fetch BAA status')
    return response.json()
  }

  async acceptBAA(): Promise<any> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/baa/accept`, {
      method: 'POST'
    })
    if (!response.ok) throw new Error('Failed to accept BAA')
    return response.json()
  }

  // ===========================================================================
  // Features
  // ===========================================================================

  async getFeatures(): Promise<any> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/features`)
    if (!response.ok) throw new Error('Failed to fetch features')
    return response.json()
  }

  async getPlans(): Promise<{
    current_tier: string
    current_status: string
    is_legacy: boolean
    plans: BillingPlan[]
    trial: { duration_days: number; ends_at: string | null }
    add_ons: Array<{ key: string; display_name: string; feature: string; active: boolean }>
  }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/billing/plans`)
    if (!response.ok) throw new Error('Failed to fetch plans')
    return response.json()
  }

  // ===========================================================================
  // Onboarding
  // ===========================================================================

  async getOnboardingStatus(): Promise<any> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/onboarding/status`)
    if (!response.ok) throw new Error('Failed to fetch onboarding status')
    return response.json()
  }

  async completeOnboardingStep(stepId: string): Promise<any> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/onboarding/complete-step`, {
      method: 'POST',
      body: JSON.stringify({ step_id: stepId })
    })
    if (!response.ok) throw new Error('Failed to complete step')
    return response.json()
  }

  async skipOnboardingStep(stepId: string): Promise<any> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/onboarding/skip-step`, {
      method: 'POST',
      body: JSON.stringify({ step_id: stepId })
    })
    if (!response.ok) throw new Error('Failed to skip step')
    return response.json()
  }

  async dismissOnboarding(): Promise<any> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/onboarding/dismiss`, {
      method: 'POST'
    })
    if (!response.ok) throw new Error('Failed to dismiss onboarding')
    return response.json()
  }

  async getOnboardingDashboardStatus(): Promise<OnboardingDashboardStatus> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/onboarding/dashboard-status`)
    if (!response.ok) throw new Error('Failed to fetch onboarding dashboard status')
    return response.json()
  }

  async dismissOnboardingDashboard(): Promise<void> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/onboarding/dismiss-dashboard`, {
      method: 'POST'
    })
    if (!response.ok) throw new Error('Failed to dismiss onboarding dashboard')
  }

  // ===========================================================================
  // Product Tour
  // ===========================================================================

  async markTourCompleted(tourId: string): Promise<void> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/onboarding/tour-completed`, {
      method: 'POST',
      body: JSON.stringify({ tour_id: tourId })
    })
    if (!response.ok) throw new Error('Failed to mark tour completed')
  }

  async getTourStatus(): Promise<{ tours_completed: Record<string, string> }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/onboarding/tour-status`)
    if (!response.ok) throw new Error('Failed to fetch tour status')
    return response.json()
  }

  // ===========================================================================
  // Demo / Sandbox Mode
  // ===========================================================================

  /**
   * Instant demo login — no credentials required.
   * Returns a read-only JWT scoped to the demo organization.
   */
  async demoLogin(): Promise<SaaSTokenResponse & { is_demo: boolean }> {
    const response = await apiFetch(`${SAAS_BASE_URL}/demo-login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Demo login failed' }))
      throw new Error(error.detail || 'Demo environment unavailable')
    }

    const result = await response.json()
    this.setToken(result.access_token)
    localStorage.setItem('is_demo_user', 'true')
    return result
  }

  /**
   * Reset demo data to baseline.
   */
  async resetDemoData(): Promise<{ message: string; status: string }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/demo-reset`, {
      method: 'POST',
    })
    if (!response.ok) {
      throw new Error('Failed to reset demo data')
    }
    return response.json()
  }

  /**
   * Check if the current session is a demo session.
   */
  isDemoUser(): boolean {
    return localStorage.getItem('is_demo_user') === 'true'
  }

  // ===========================================================================
  // Support & Help
  // ===========================================================================

  async submitContactForm(data: {
    subject: string
    category: string
    description: string
    screenshot_url?: string
  }): Promise<{ message: string }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/support/contact`, {
      method: 'POST',
      body: JSON.stringify(data)
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to submit' }))
      throw new Error(error.detail || 'Failed to submit support request')
    }
    return response.json()
  }

  async submitFeatureRequest(data: {
    title: string
    description: string
    impact: string
  }): Promise<{ message: string }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/support/feature-request`, {
      method: 'POST',
      body: JSON.stringify(data)
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to submit' }))
      throw new Error(error.detail || 'Failed to submit feature request')
    }
    return response.json()
  }

  // ===========================================================================
  // Token Management
  // ===========================================================================

  getToken(): string | null {
    // Primary: SaaS token (set during /saas/login flow).
    // Fallback: internal auth_token (set during the legacy /auth/login flow).
    // Backend's /saas/* endpoints use get_tenant_context, which validates
    // either token via the unified get_current_user. Internal admins on the
    // /settings page need this fallback so saasApi-backed panels (TeamPanel,
    // MyGroupsPanel) work without requiring a separate /saas/login.
    return localStorage.getItem(this.tokenKey) || localStorage.getItem('auth_token')
  }

  setToken(token: string): void {
    localStorage.setItem(this.tokenKey, token)
  }

  getRefreshToken(): string | null {
    return localStorage.getItem(this.refreshTokenKey)
  }

  setRefreshToken(token: string): void {
    localStorage.setItem(this.refreshTokenKey, token)
  }

  getUser(): SaaSUser | null {
    const userStr = localStorage.getItem(this.userKey)
    if (!userStr) return null
    try {
      const user = JSON.parse(userStr)
      // Auto-refresh profile if role is missing (stale cache from pre-role deploy)
      if (user && !user.role && this.getToken() && !this._refreshingProfile) {
        this._refreshingProfile = true
        this.getProfile()
          .then(() => { this._refreshingProfile = false })
          .catch(() => { this._refreshingProfile = false })
      }
      return user
    } catch {
      return null
    }
  }

  private _refreshingProfile = false

  setUser(user: SaaSUser): void {
    localStorage.setItem(this.userKey, JSON.stringify(user))
  }

  isAuthenticated(): boolean {
    return !!this.getToken()
  }

  // ===========================================================================
  // Helpers
  // ===========================================================================

  /**
   * Make an authenticated fetch request
   */
  private async authenticatedFetch(url: string, options: RequestInit = {}): Promise<Response> {
    const token = this.getToken()
    if (!token) {
      throw new Error('Not authenticated')
    }

    const response = await apiFetch(url, {
      ...options,
      headers: {
        ...options.headers,
        'Authorization': `Bearer ${token}`,
        'Content-Type': 'application/json'
      }
    })

    // Handle token expiry
    if (response.status === 401) {
      // Try to refresh token
      const refreshed = await this.refreshToken()
      if (refreshed) {
        // Retry the request with new token
        return apiFetch(url, {
          ...options,
          headers: {
            ...options.headers,
            'Authorization': `Bearer ${refreshed.access_token}`,
            'Content-Type': 'application/json'
          }
        })
      }

      // Refresh failed, redirect to login
      window.location.href = '/saas/login'
      throw new Error('Session expired')
    }

    // Subscription tier gate (read_only / locked). Backend's `require_access`
    // dependency returns a structured 402 with `{error, tier, required,
    // upgrade_url, message}`. Surface it as a typed error so callers can
    // branch instead of the generic "request failed" path, and fire a global
    // event so a listener can show an upgrade toast / modal without each
    // call site wiring its own UI.
    if (response.status === 402) {
      const body = await response.clone().json().catch(() => null)
      const detail = body && typeof body === 'object' && 'detail' in body
        ? (body as { detail: unknown }).detail
        : body
      if (detail && typeof detail === 'object' && (detail as { error?: string }).error === 'subscription_inactive') {
        const err = new SubscriptionInactiveError(detail as { tier?: string; required?: string; upgrade_url?: string; message?: string })
        try {
          window.dispatchEvent(new CustomEvent('saas:subscription-inactive', { detail: err }))
        } catch { /* SSR / non-DOM env */ }
        throw err
      }
    }

    // Sliding window: pick up renewed token from server
    const newToken = response.headers.get('X-New-Access-Token')
    if (newToken) {
      this.setToken(newToken)
    }

    return response
  }

  // ===========================================================================
  // SSO / SAML / OIDC
  // ===========================================================================

  async checkSSODomain(email: string): Promise<{
    sso_enabled: boolean
    provider_type: string | null
    org_slug: string | null
  }> {
    const response = await fetch(
      `${API_URL}/sso/check-domain?email=${encodeURIComponent(email)}`
    )
    if (!response.ok) {
      return { sso_enabled: false, provider_type: null, org_slug: null }
    }
    return response.json()
  }

  getSSOLoginUrl(orgSlug: string, providerType: string): string {
    const base = providerType === 'oidc' ? 'oidc' : 'saml'
    return `${API_URL}/sso/${base}/login/${orgSlug}`
  }

  async getSSOConfig(): Promise<SSOConfigResponse> {
    const response = await this.authenticatedFetch(`${API_URL}/sso/admin/config`)
    if (!response.ok) throw new Error('Failed to fetch SSO config')
    return response.json()
  }

  async updateSSOConfig(config: SSOConfigUpdate): Promise<SSOConfigResponse> {
    const response = await this.authenticatedFetch(`${API_URL}/sso/admin/config`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(config),
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      const detail = error?.detail
      const errorMsg = Array.isArray(detail?.errors)
        ? detail.errors.join(', ')
        : typeof detail === 'string' ? detail : 'Failed to update SSO config'
      throw new Error(errorMsg)
    }
    return response.json()
  }

  async testSSOConfig(): Promise<{ success: boolean; error?: string }> {
    const response = await this.authenticatedFetch(`${API_URL}/sso/admin/test`, {
      method: 'POST',
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error?.detail || 'Failed to test SSO config')
    }
    return response.json()
  }

  async deleteSSOConfig(): Promise<void> {
    const response = await this.authenticatedFetch(`${API_URL}/sso/admin/config`, {
      method: 'DELETE',
    })
    if (!response.ok) throw new Error('Failed to delete SSO config')
  }

  // ===========================================================================
  // Salesforce Field & Stage Mapping
  // ===========================================================================

  async getSalesforceFields(objectName: string = 'Lead'): Promise<SalesforceFieldsResponse> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/salesforce-mapping/fields?object_name=${encodeURIComponent(objectName)}`
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to fetch Salesforce fields' }))
      throw new Error(error.detail || 'Failed to fetch fields')
    }
    return response.json()
  }

  async saveSalesforceFieldMappings(
    mappings: Array<{ field_id: number; mapped_to_standard: string }>,
  ): Promise<void> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/salesforce-mapping/field-mappings`,
      {
        method: 'PUT',
        body: JSON.stringify({ mappings }),
      }
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to save field mappings' }))
      throw new Error(error.detail || 'Failed to save mappings')
    }
  }

  async getSalesforcePicklistValues(fieldId: number): Promise<PicklistValuesResponse> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/salesforce-mapping/picklist-values?field_id=${fieldId}`
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to fetch picklist values' }))
      throw new Error(error.detail || 'Failed to fetch picklist values')
    }
    return response.json()
  }

  async saveSalesforceStageMappings(
    sourceFieldId: number,
    mappings: Array<{ source_value: string; standard_stage: string }>,
  ): Promise<void> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/salesforce-mapping/stage-mappings`,
      {
        method: 'PUT',
        body: JSON.stringify({ source_field_id: sourceFieldId, mappings }),
      }
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to save stage mappings' }))
      throw new Error(error.detail || 'Failed to save stage mappings')
    }
  }

  async getSalesforceMappingStatus(): Promise<SalesforceMappingStatusResponse> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/salesforce-mapping/status`
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to fetch mapping status' }))
      throw new Error(error.detail || 'Failed to fetch status')
    }
    return response.json()
  }

  async completeSalesforceMapping(): Promise<{ status: string; completed_at: string; message: string }> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/salesforce-mapping/complete`,
      { method: 'POST' }
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to complete mapping' }))
      throw new Error(error.detail || 'Failed to complete mapping')
    }
    return response.json()
  }

  async getLeadSourceGroups(): Promise<LeadSourceGroup[]> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/salesforce-mapping/lead-source-groups`
    )
    if (!response.ok) throw new Error('Failed to fetch lead source groups')
    return response.json()
  }

  async getLeadSourceValues(
    concept?: 'lead_source' | 'opp_lead_source',
  ): Promise<{ values: LeadSourceValue[]; source_field_id?: number | null }> {
    const url = concept
      ? `${SAAS_BASE_URL}/salesforce-mapping/lead-source-values?concept=${concept}`
      : `${SAAS_BASE_URL}/salesforce-mapping/lead-source-values`
    const response = await this.authenticatedFetch(url)
    if (!response.ok) throw new Error('Failed to fetch lead source values')
    return response.json()
  }

  async saveLeadSourceMappings(
    sourceFieldId: number,
    mappings: Array<{ source_value: string; group_name: string; group_label: string }>
  ): Promise<void> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/salesforce-mapping/lead-source-mappings`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ source_field_id: sourceFieldId, mappings }),
      }
    )
    if (!response.ok) throw new Error('Failed to save lead source mappings')
  }

  async createLeadSourceGroup(
    groupName: string,
    groupLabel: string
  ): Promise<{ status: string; group: LeadSourceGroup }> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/salesforce-mapping/lead-source-groups`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ group_name: groupName, group_label: groupLabel }),
      }
    )
    if (!response.ok) throw new Error('Failed to create lead source group')
    return response.json()
  }

  async deleteLeadSourceGroup(groupName: string): Promise<{ status: string; deleted_mappings: number }> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/salesforce-mapping/lead-source-groups/${encodeURIComponent(groupName)}`,
      { method: 'DELETE' }
    )
    if (!response.ok) throw new Error('Failed to delete lead source group')
    return response.json()
  }

  // ----- Pipeline stages (custom funnel buckets) -----

  async getPipelineStages(scope: PipelineStageScope): Promise<PipelineStage[]> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/salesforce-mapping/pipeline-stages?object_scope=${scope}`
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to fetch pipeline stages' }))
      throw new Error(error.detail || 'Failed to fetch pipeline stages')
    }
    return response.json()
  }

  async createPipelineStage(input: CreatePipelineStageInput): Promise<PipelineStage> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/salesforce-mapping/pipeline-stages`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(input),
      }
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to create pipeline stage' }))
      throw new Error(error.detail || 'Failed to create pipeline stage')
    }
    return response.json()
  }

  async updatePipelineStage(stageId: number, input: UpdatePipelineStageInput): Promise<PipelineStage> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/salesforce-mapping/pipeline-stages/${stageId}`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(input),
      }
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to update pipeline stage' }))
      throw new Error(error.detail || 'Failed to update pipeline stage')
    }
    return response.json()
  }

  async reorderPipelineStages(
    scope: PipelineStageScope,
    items: ReorderPipelineStagesItem[],
  ): Promise<PipelineStage[]> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/salesforce-mapping/pipeline-stages-reorder`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ object_scope: scope, items }),
      }
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to reorder pipeline stages' }))
      throw new Error(error.detail || 'Failed to reorder pipeline stages')
    }
    return response.json()
  }

  async deletePipelineStage(stageId: number): Promise<{ status: string; deleted_id: number; children_reparented: number }> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/salesforce-mapping/pipeline-stages/${stageId}`,
      { method: 'DELETE' }
    )
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to delete pipeline stage' }))
      throw new Error(error.detail || 'Failed to delete pipeline stage')
    }
    return response.json()
  }

  // Campaign mappings
  async getCampaignMappings(): Promise<{ mappings: Array<{ id: number; source_value: string; platform: string; campaign_id: string; campaign_name: string }> }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/salesforce-mapping/campaign-mappings`)
    if (!response.ok) throw new Error('Failed to fetch campaign mappings')
    return response.json()
  }

  async saveCampaignMappings(
    mappings: Array<{ source_value: string; platform: string; campaign_id: string; campaign_name: string }>
  ): Promise<{ status: string; count: number }> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/salesforce-mapping/campaign-mappings`,
      { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mappings }) }
    )
    if (!response.ok) throw new Error('Failed to save campaign mappings')
    return response.json()
  }

  async getAvailableCampaigns(): Promise<{ campaigns: Array<{ campaign_id: string; campaign_name: string; platform: string; status: string | null; spend_30d?: number }> }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/salesforce-mapping/available-campaigns`)
    if (!response.ok) throw new Error('Failed to fetch available campaigns')
    return response.json()
  }

  // ===========================================================================
  // CTM Webhook Integration
  // ===========================================================================

  async getCTMWebhookConfig(): Promise<CTMWebhookConfig> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/ctm/webhook-config`)
    if (!response.ok) throw new Error('Failed to fetch CTM webhook config')
    return response.json()
  }

  async enableCTMWebhook(ctmAccountId: string): Promise<CTMEnableWebhookResponse> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/ctm/webhook-config/enable`, {
      method: 'POST',
      body: JSON.stringify({ ctm_account_id: ctmAccountId })
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to enable webhook' }))
      throw new Error(error.detail || 'Failed to enable CTM webhook')
    }
    return response.json()
  }

  async regenerateCTMSecret(): Promise<CTMEnableWebhookResponse> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/ctm/webhook-config/regenerate-secret`, {
      method: 'POST'
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to regenerate secret' }))
      throw new Error(error.detail || 'Failed to regenerate secret')
    }
    return response.json()
  }

  async testCTMWebhook(): Promise<{ status: string; response_code?: number; message?: string }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/ctm/webhook-config/test`, {
      method: 'POST'
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Test failed' }))
      throw new Error(error.detail || 'Webhook test failed')
    }
    return response.json()
  }

  async disableCTMWebhook(): Promise<void> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/ctm/webhook-config`, {
      method: 'DELETE'
    })
    if (!response.ok) throw new Error('Failed to disable webhook')
  }

  async getCTMTrackingNumbers(): Promise<CTMTrackingNumber[]> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/ctm/tracking-numbers`)
    if (!response.ok) throw new Error('Failed to fetch tracking numbers')
    return response.json()
  }

  async saveCTMTrackingNumber(data: CTMTrackingNumberInput): Promise<CTMTrackingNumber> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/ctm/tracking-numbers`, {
      method: 'POST',
      body: JSON.stringify(data)
    })
    if (!response.ok) throw new Error('Failed to save tracking number')
    return response.json()
  }

  async updateCTMTrackingNumber(id: string, data: CTMTrackingNumberInput): Promise<CTMTrackingNumber> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/ctm/tracking-numbers/${id}`, {
      method: 'PUT',
      body: JSON.stringify(data)
    })
    if (!response.ok) throw new Error('Failed to update tracking number')
    return response.json()
  }

  async deleteCTMTrackingNumber(id: string): Promise<void> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/ctm/tracking-numbers/${id}`, {
      method: 'DELETE'
    })
    if (!response.ok) throw new Error('Failed to delete tracking number')
  }

  async discoverCTMTrackingNumbers(): Promise<CTMDiscoveredNumber[]> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/ctm/tracking-numbers/discover`, {
      method: 'POST'
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Discovery failed' }))
      throw new Error(error.detail || 'Failed to discover tracking numbers')
    }
    return response.json()
  }

  async getCTMRoutingRules(): Promise<CTMRoutingRule[]> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/ctm/routing-rules`)
    if (!response.ok) throw new Error('Failed to fetch routing rules')
    return response.json()
  }

  async createCTMRoutingRule(data: CTMRoutingRuleInput): Promise<CTMRoutingRule> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/ctm/routing-rules`, {
      method: 'POST',
      body: JSON.stringify(data)
    })
    if (!response.ok) throw new Error('Failed to create routing rule')
    return response.json()
  }

  async updateCTMRoutingRule(id: string, data: CTMRoutingRuleInput): Promise<CTMRoutingRule> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/ctm/routing-rules/${id}`, {
      method: 'PUT',
      body: JSON.stringify(data)
    })
    if (!response.ok) throw new Error('Failed to update routing rule')
    return response.json()
  }

  async deleteCTMRoutingRule(id: string): Promise<void> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/ctm/routing-rules/${id}`, {
      method: 'DELETE'
    })
    if (!response.ok) throw new Error('Failed to delete routing rule')
  }

  async reorderCTMRoutingRules(ruleIds: string[]): Promise<void> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/ctm/routing-rules/reorder`, {
      method: 'PUT',
      body: JSON.stringify(ruleIds)
    })
    if (!response.ok) throw new Error('Failed to reorder routing rules')
  }

  async testCTMRoutingRule(data: { tracking_number_id?: string; source_label?: string; facility_id?: string }): Promise<{ matched_rule: string | null; assigned_to: string | null }> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/ctm/routing-rules/test`, {
      method: 'POST',
      body: JSON.stringify(data)
    })
    if (!response.ok) throw new Error('Failed to test routing rule')
    return response.json()
  }

  // =========================================================================
  // Admin — cross-org overrides (Epic 12 Phase 6, platform admin only)
  // =========================================================================

  /** Set or clear the per-org facility-cap override. Pass `cap=null` to clear. */
  async setFacilityCapOverride(
    orgId: string,
    cap: number | null,
    reason: string,
  ): Promise<{ org_id: string; facility_cap_override: number | null }> {
    const response = await this.authenticatedFetch(
      `${API_URL}/admin/orgs/${orgId}/facility-cap-override`,
      {
        method: 'POST',
        body: JSON.stringify({ cap, reason }),
      },
    )
    if (!response.ok) throw new Error('Failed to update facility cap override')
    return response.json()
  }

  // =========================================================================
  // Custom Benchmarks (Epic 12 — KPI threshold overrides)
  // =========================================================================

  /** Global YAML defaults per platform/metric — the editable baseline the UI ghosts. */
  async getKpiThresholdDefaults(): Promise<KpiThresholdDefaults> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/kpi-thresholds/defaults`)
    if (!response.ok) throw new Error('Failed to load benchmark defaults')
    return response.json()
  }

  /** All active overrides for the org — org-level + per-facility. */
  async getKpiThresholds(): Promise<KpiThresholdsResponse> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/kpi-thresholds`)
    if (!response.ok) throw new Error('Failed to load benchmarks')
    return response.json()
  }

  /** Upsert an org-wide (facilityId=null) or facility-specific override. */
  async upsertKpiThreshold(
    scope: { facilityId: string | null },
    platform: string,
    metric: string,
    payload: KpiThresholdPayload,
  ): Promise<KpiThresholdOut> {
    const path = scope.facilityId
      ? `${SAAS_BASE_URL}/kpi-thresholds/facility/${scope.facilityId}/${platform}/${metric}`
      : `${SAAS_BASE_URL}/kpi-thresholds/org/${platform}/${metric}`
    const response = await this.authenticatedFetch(path, {
      method: 'PUT',
      body: JSON.stringify(payload),
    })
    if (!response.ok) {
      const body = await response.json().catch(() => null)
      throw new Error(body?.detail || 'Failed to save benchmark')
    }
    return response.json()
  }

  /** Delete an override — reverts to the org default (facility) or global (org). */
  async deleteKpiThreshold(
    scope: { facilityId: string | null },
    platform: string,
    metric: string,
  ): Promise<void> {
    const path = scope.facilityId
      ? `${SAAS_BASE_URL}/kpi-thresholds/facility/${scope.facilityId}/${platform}/${metric}`
      : `${SAAS_BASE_URL}/kpi-thresholds/org/${platform}/${metric}`
    const response = await this.authenticatedFetch(path, { method: 'DELETE' })
    if (!response.ok && response.status !== 404) {
      throw new Error('Failed to remove benchmark')
    }
  }

  // --- Org economics (Epic 12 — benchmarks economics) ---

  /** Active economic anchors + the ceilings Clarion back-calculates from them. */
  async getOrgEconomics(): Promise<OrgEconomicsResponse> {
    const response = await this.authenticatedFetch(`${SAAS_BASE_URL}/org-economics`)
    if (!response.ok) throw new Error('Failed to load economics')
    return response.json()
  }

  /** Set an org economic anchor (target_cost_per_admit, monthly_admit_goal, …). */
  async upsertOrgEconomic(metric: string, targetValue: number): Promise<void> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/org-economics/${metric}`,
      { method: 'PUT', body: JSON.stringify({ target_value: targetValue }) },
    )
    if (!response.ok) {
      const body = await response.json().catch(() => null)
      throw new Error(body?.detail || 'Failed to save economic target')
    }
  }

  /** Clear an org economic anchor. */
  async deleteOrgEconomic(metric: string): Promise<void> {
    const response = await this.authenticatedFetch(
      `${SAAS_BASE_URL}/org-economics/${metric}`,
      { method: 'DELETE' },
    )
    if (!response.ok && response.status !== 404) {
      throw new Error('Failed to clear economic target')
    }
  }
}

// SSO Types
export interface SSOConfigResponse {
  enabled: boolean
  enforce_sso: boolean
  provider_type: string | null
  allowed_domains: string[]
  saml?: {
    idp_entity_id: string
    idp_sso_url: string
    idp_certificate: string
    idp_metadata_url: string
    attribute_mapping: Record<string, string>
    role_mapping: Record<string, unknown>
  } | null
  oidc?: {
    client_id: string
    client_secret_encrypted: string
    discovery_url: string
    scopes: string[]
  } | null
  sp_metadata_url?: string | null
}

export interface SSOConfigUpdate {
  enabled: boolean
  enforce_sso: boolean
  provider_type: 'saml' | 'oidc'
  allowed_domains: string[]
  saml?: {
    idp_entity_id?: string
    idp_sso_url?: string
    idp_certificate?: string
    idp_metadata_url?: string
    attribute_mapping?: Record<string, string>
    role_mapping?: Record<string, unknown>
  }
  oidc?: {
    client_id?: string
    client_secret?: string
    discovery_url?: string
    scopes?: string[]
  }
}

// ---------------------------------------------------------------------------
// Custom Benchmarks (KPI threshold overrides) Types
// ---------------------------------------------------------------------------

export type KpiBandTier = 'excellent' | 'good' | 'review' | 'action'

export interface KpiBand {
  tier: KpiBandTier
  min?: number | null
  max?: number | null
  label?: string | null
}

export interface KpiThresholdPayload {
  bands: KpiBand[]
  direction?: string | null
  rationale?: string | null
}

export interface KpiThresholdOut {
  id: string
  organization_id: string
  facility_id: string | null
  platform: string
  metric: string
  bands: KpiBand[]
  direction: string | null
  rationale: string | null
  is_active: boolean
}

export interface KpiThresholdsResponse {
  org: KpiThresholdOut[]
  facilities: Record<string, KpiThresholdOut[]>
}

export interface KpiMetricDefault {
  unit: string | null
  direction: string | null
  rationale: string | null
  bands: KpiBand[]
}

/** platform → metric → default band block. */
export type KpiThresholdDefaults = Record<string, Record<string, KpiMetricDefault>>

// ---------------------------------------------------------------------------
// Org Economics (Epic 12 — benchmarks economics) Types
// ---------------------------------------------------------------------------

export type OrgEconomicMetric =
  | 'target_cost_per_admit'
  | 'monthly_admit_goal'
  | 'target_admit_rate'
  | 'spend_cap'

export interface OrgEconomicsMeasuredRates {
  lookback_days: number
  clicks: number
  spend: number
  leads: number
  admits: number
  click_to_lead: number | null  // fraction 0..1
  lead_to_admit: number | null
}

export interface OrgEconomicsDerived {
  lead_to_admit_rate_used: number | null  // percent
  lead_to_admit_source: 'target' | 'measured' | null
  acceptable_cost_per_lead: number | null
  acceptable_cost_per_click: number | null
  required_leads_per_month: number | null
  suggested_monthly_budget: number | null
}

export interface OrgEconomicsResponse {
  metrics: Record<string, { target_value: number; unit: string }>
  supported: Record<string, string>  // metric → unit
  measured_rates: OrgEconomicsMeasuredRates
  derived: OrgEconomicsDerived
}

// ---------------------------------------------------------------------------
// Salesforce Mapping Types
// ---------------------------------------------------------------------------

export interface SalesforceFieldOut {
  id: number
  field_api_name: string
  field_label: string | null
  field_type: string | null
  field_length: number | null
  is_custom: boolean
  is_required: boolean
  picklist_values: Array<{ value: string; label?: string; active?: boolean }> | null
  mapped_to_standard: string | null
  is_auto_mapped: boolean
  mapping_confidence: number | null
  object_api_name: string | null
}

export interface StandardConcept {
  key: string
  label: string
  description: string
  required: boolean
  expected_field_types: string[]
  category: string
  object_scope: string | null
}

export interface CurrentMapping {
  concept: string
  field_id: number
  field_api_name: string
  field_label: string | null
  is_auto_mapped: boolean
  mapping_confidence: number | null
}

export interface SalesforceFieldsResponse {
  object_name: string
  fields: SalesforceFieldOut[]
  standard_concepts: StandardConcept[]
  current_mappings: CurrentMapping[]
  mapping_complete: boolean
  missing_required: string[]
}

export interface PicklistValueOut {
  value: string
  label: string | null
  is_active: boolean
  mapped_to: string | null
}

export interface StandardStageInfo {
  label: string
  color: string
  order: number
}

export interface PicklistValuesResponse {
  field_id: number
  field_api_name: string
  field_label: string | null
  values: PicklistValueOut[]
  standard_stages: Record<string, StandardStageInfo>
}

export interface SalesforceMappingStatusResponse {
  field_mapping_complete: boolean
  stage_mapping_complete: boolean
  completed_at: string | null
  missing_required_fields: string[]
  total_picklist_values: number
  mapped_picklist_values: number
  has_opportunity_object: boolean
  opp_stage_field_id: number | null
  opp_stage_mapping_complete: boolean
  opp_total_picklist_values: number
  opp_mapped_picklist_values: number
  lead_source_mapping_complete: boolean
  lead_source_total_values: number
  lead_source_mapped_values: number
}

export interface LeadSourceGroup {
  group_name: string
  group_label: string
  is_default: boolean
  display_order: number
}

export interface LeadSourceValue {
  value: string
  mapped_to: { group_name: string; group_label: string } | null
}

export type PipelineStageScope = 'Lead' | 'Opportunity'

export interface PipelineStage {
  id: number
  object_scope: PipelineStageScope
  stage_key: string
  label: string
  color: string
  description: string | null
  is_predefined: boolean
  is_enabled: boolean
  display_order: number
  is_funnel_stage: boolean
  parent_stage_key: string | null
}

export interface CreatePipelineStageInput {
  object_scope: PipelineStageScope
  label: string
  color?: string
  description?: string | null
  is_funnel_stage?: boolean
  parent_stage_key?: string | null
  // When true and parent_stage_key has existing children, server re-parents
  // those children to the new stage (linear insert). When false, the new
  // stage joins as a sibling branch.
  repoint_existing_children?: boolean
}

export interface UpdatePipelineStageInput {
  label?: string
  color?: string
  description?: string | null
  is_enabled?: boolean
  is_funnel_stage?: boolean
  parent_stage_key?: string | null
  // Set true to explicitly clear parent_stage_key (distinguishes from "field omitted")
  clear_parent?: boolean
}

export interface ReorderPipelineStagesItem {
  id: number
  display_order: number
  parent_stage_key?: string | null
  clear_parent?: boolean
}

// ===========================================================================
// CTM Webhook Integration Types
// ===========================================================================

export interface CTMWebhookConfig {
  enabled: boolean
  ctm_account_id: string | null
  last_webhook_at: string | null
  last_webhook_status: string | null
  last_error_message: string | null
  webhooks_received_today: number
  webhook_url: string
  created_at: string | null
}

export interface CTMEnableWebhookResponse {
  signing_secret: string
  webhook_url: string
  enabled: boolean
}

export interface CTMTrackingNumber {
  id: string
  ctm_tracking_number_id: string
  phone_number: string
  source_label: string
  campaign_label: string | null
  facility_id: string | null
  is_active: boolean
}

export interface CTMTrackingNumberInput {
  ctm_tracking_number_id: string
  phone_number: string
  source_label: string
  campaign_label?: string | null
  facility_id?: string | null
  is_active?: boolean
}

export interface CTMDiscoveredNumber {
  ctm_tracking_number_id: string
  phone_number: string
  name: string
  source: string
  already_mapped: boolean
}

export interface CTMRoutingRule {
  id: string
  priority: number
  name: string
  match_type: string
  match_value: string | null
  assignment_type: string
  assignment_target: string | null
  is_active: boolean
}

export interface CTMRoutingRuleInput {
  name: string
  match_type: string
  match_value?: string | null
  assignment_type: string
  assignment_target?: string | null
  is_active?: boolean
}

// Export singleton instance
export const saasApi = new SaaSApiService()
