import { API_URL } from '../config'

// =============================================================================
// Types
// =============================================================================

export interface MetaAdAccount {
  ad_account_id: string
  account_name: string | null
}

export interface AccountInfo {
  ad_account_id: string
  account_name: string | null
  pages: { page_id: string; page_name: string }[]
}

export interface VerifyResult {
  user: Record<string, unknown>
  ad_account: {
    name?: string
    account_status?: number
    currency?: string
    timezone_name?: string
    special_ad_categories?: string[]
    [key: string]: unknown
  }
  page?: { name?: string; category?: string; id?: string } | null
  status: string
}

export interface GeoLocation {
  key: string
  name: string
  type: string
  country_code?: string
  country_name?: string
  region?: string
  supports_city?: boolean
  supports_region?: boolean
}

export interface CreatedObject {
  id: string
  name?: string
}

// Copy generation types
export interface CopyVariation {
  angle: string
  primary_text: string
  headline: string
  description: string
}

export interface ImageConcept {
  concept: string
  reasoning: string
}

export interface ComplianceIssue {
  field: string
  issue: string
  original: string
  suggested_fix: string
  severity: 'error' | 'warning'
}

export interface GenerateCopyResponse {
  variations: CopyVariation[]
  image_concepts: ImageConcept[]
  compliance_issues: ComplianceIssue[]
  angles_used: string[]
}

export interface ComplianceCheckResponse {
  is_compliant: boolean
  issues: ComplianceIssue[]
  overall_risk: 'low' | 'medium' | 'high'
}

export interface GenerateCopyRequest {
  facility_name: string
  facility_description?: string
  offer_angle: string
  target_audience?: string
  landing_page_url?: string
  substance_focus?: string
  tone_guardrails?: string
  cta_type?: string
  selected_angles?: string[]
}

export interface ExistingCampaign {
  id: string
  name: string
  objective: string
  status: string
  effective_status?: string
  special_ad_categories?: string[]
  daily_budget?: string
  lifetime_budget?: string
  created_time?: string
}

export interface ExistingAdSet {
  id: string
  name: string
  status: string
  daily_budget?: string
  optimization_goal?: string
}

export interface AdAngle {
  name: string
  description: string
  hook_example: string
}

export interface CreateCampaignRequest {
  name: string
  objective?: string
  special_ad_categories?: string[]
  buying_type?: string
  ad_account_id?: string
}

export interface CreateAdSetRequest {
  name: string
  campaign_id: string
  daily_budget: number
  optimization_goal?: string
  bid_strategy?: string
  destination_type?: string
  page_id?: string
  targeting: Record<string, unknown>
  start_time?: string
  ad_account_id?: string
}

export interface CreateFormRequest {
  name: string
  page_id: string
  headline: string
  questions: Record<string, unknown>[]
  privacy_policy_url: string
  thank_you_page?: Record<string, unknown>
  follow_up_url?: string
}

export interface CarouselCard {
  image_hash: string
  name?: string
  description?: string
  link?: string
}

export interface CreateAdRequest {
  name: string
  adset_id: string
  page_id: string
  primary_text: string
  headline: string
  description?: string
  link_url: string
  cta_type?: string
  lead_gen_form_id?: string
  image_hash?: string
  carousel_cards?: CarouselCard[]
  ad_account_id?: string
}

// =============================================================================
// Helpers
// =============================================================================

const getAuthHeaders = () => {
  const token = localStorage.getItem('auth_token')
  return {
    'Content-Type': 'application/json',
    'X-Requested-With': 'XMLHttpRequest',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  }
}

async function jsonOrThrow<T>(response: Response, fallbackMsg: string): Promise<T> {
  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: fallbackMsg }))
    throw new Error(error.detail || fallbackMsg)
  }
  return response.json()
}

// =============================================================================
// API
// =============================================================================

export const campaignBuilderApi = {
  async listAccounts(): Promise<MetaAdAccount[]> {
    const res = await fetch(`${API_URL}/meta-builder/accounts`, { headers: getAuthHeaders() })
    return jsonOrThrow(res, 'Failed to list ad accounts')
  },

  async getAccountInfo(adAccountId?: string): Promise<AccountInfo> {
    const params = new URLSearchParams()
    if (adAccountId) params.set('ad_account_id', adAccountId)
    const res = await fetch(`${API_URL}/meta-builder/account-info?${params}`, { headers: getAuthHeaders() })
    return jsonOrThrow(res, 'Failed to get account info')
  },

  async verify(pageId?: string, adAccountId?: string): Promise<VerifyResult> {
    const params = new URLSearchParams()
    if (pageId) params.set('page_id', pageId)
    if (adAccountId) params.set('ad_account_id', adAccountId)
    const res = await fetch(`${API_URL}/meta-builder/verify?${params}`, { method: 'POST', headers: getAuthHeaders() })
    return jsonOrThrow(res, 'Credential verification failed')
  },

  async geoSearch(q: string, locationType: string = 'region', adAccountId?: string): Promise<GeoLocation[]> {
    const params = new URLSearchParams({ q, location_type: locationType })
    if (adAccountId) params.set('ad_account_id', adAccountId)
    const res = await fetch(`${API_URL}/meta-builder/geo-search?${params}`, { headers: getAuthHeaders() })
    return jsonOrThrow(res, 'Geo search failed')
  },

  async createCampaign(data: CreateCampaignRequest): Promise<CreatedObject> {
    const res = await fetch(`${API_URL}/meta-builder/campaign`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(data),
    })
    return jsonOrThrow(res, 'Failed to create campaign')
  },

  async createAdSet(data: CreateAdSetRequest): Promise<CreatedObject> {
    const res = await fetch(`${API_URL}/meta-builder/adset`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(data),
    })
    return jsonOrThrow(res, 'Failed to create ad set')
  },

  async createForm(data: CreateFormRequest): Promise<CreatedObject> {
    const res = await fetch(`${API_URL}/meta-builder/form`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(data),
    })
    return jsonOrThrow(res, 'Failed to create instant form')
  },

  async createAd(data: CreateAdRequest): Promise<CreatedObject> {
    const res = await fetch(`${API_URL}/meta-builder/ad`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(data),
    })
    return jsonOrThrow(res, 'Failed to create ad')
  },

  async uploadImage(imageUrl: string, adAccountId?: string): Promise<{ image_hash: string; status: string }> {
    const res = await fetch(`${API_URL}/meta-builder/upload-image`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify({ image_url: imageUrl, ad_account_id: adAccountId }),
    })
    return jsonOrThrow(res, 'Failed to upload image to Meta')
  },

  // ---- List existing campaigns / ad sets ----

  async listCampaigns(includeArchived = false, adAccountId?: string): Promise<ExistingCampaign[]> {
    const params = new URLSearchParams()
    if (includeArchived) params.set('include_archived', 'true')
    if (adAccountId) params.set('ad_account_id', adAccountId)
    const res = await fetch(`${API_URL}/meta-builder/campaigns?${params}`, { headers: getAuthHeaders() })
    return jsonOrThrow(res, 'Failed to list campaigns')
  },

  async listCampaignAdSets(campaignId: string, adAccountId?: string): Promise<ExistingAdSet[]> {
    const params = new URLSearchParams()
    if (adAccountId) params.set('ad_account_id', adAccountId)
    const res = await fetch(`${API_URL}/meta-builder/campaigns/${campaignId}/adsets?${params}`, { headers: getAuthHeaders() })
    return jsonOrThrow(res, 'Failed to list ad sets')
  },

  // ---- AI Copy Generation & Compliance ----

  async generateCopy(data: GenerateCopyRequest): Promise<GenerateCopyResponse> {
    const res = await fetch(`${API_URL}/meta-builder/generate-copy`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(data),
    })
    return jsonOrThrow(res, 'Failed to generate ad copy')
  },

  async checkCompliance(primaryText: string, headline: string, description: string): Promise<ComplianceCheckResponse> {
    const res = await fetch(`${API_URL}/meta-builder/check-compliance`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify({ primary_text: primaryText, headline, description }),
    })
    return jsonOrThrow(res, 'Compliance check failed')
  },

  async getAngles(): Promise<Record<string, AdAngle>> {
    const res = await fetch(`${API_URL}/meta-builder/angles`, { headers: getAuthHeaders() })
    return jsonOrThrow(res, 'Failed to get angles')
  },
}
