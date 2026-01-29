/**
 * Meta Ads AI Analyst API Service
 *
 * Handles communication with the Meta (Facebook/Instagram) Ads analyst backend
 */
import { API_URL } from '../config'
import { authApi } from './authApi'

const API_BASE_URL = API_URL

export interface Message {
  role: 'user' | 'assistant'
  content: string
}

// =============================================================================
// REQUEST TYPES
// =============================================================================

export interface MetaInsightRequest {
  message: string
  account_ids?: string[]
  campaign_ids?: string[]
  days?: number
  include_demographics?: boolean
  include_creatives?: boolean
  compare_with_google?: boolean
  conversation_history?: Message[]
  // For responding to clarification requests
  clarification_response?: Record<string, any>
}

export interface CrossPlatformCompareRequest {
  message: string
  facility_names?: string[]
  meta_account_ids?: string[]
  google_campaign_ids?: number[]
  days?: number
  include_demographics?: boolean
  conversation_history?: Message[]
}

export interface CreativeAnalyzeRequest {
  ad_id: string
  account_id?: string
  include_performance?: boolean
}

// =============================================================================
// RESPONSE TYPES
// =============================================================================

export interface MetaAccount {
  account_id: string
  name: string
  status?: string
}

export interface MetaDataSummary {
  time_period_days: number
  date_range: {
    start: string
    end: string
  }
  accounts_analyzed?: number
  campaigns_analyzed?: number
  total_spend?: number
  total_leads?: number
  total_impressions?: number
  total_clicks?: number
  total_reach?: number
  overall_cpl?: number | null
  overall_ctr?: number
  overall_cpm?: number
  overall_frequency?: number
  top_performing_campaigns?: Array<{
    campaign_id: string
    campaign_name: string
    spend: number
    leads: number
    cpl: number | null
  }>
  demographics_summary?: {
    age_groups: Record<string, number>
    genders: Record<string, number>
  }
}

export interface ClarificationOption {
  value: string
  label: string
  description?: string
}

export interface ClarificationRequest {
  type: 'facility' | 'date' | 'metric' | 'intent'
  question: string
  options: ClarificationOption[]
  allow_custom?: boolean
}

export interface ParsedQueryInfo {
  facilities: string[]
  account_ids: string[]
  date_range?: {
    type: string
    value?: string
    start_date?: string
    end_date?: string
  }
  intent: string
  confidence: number
}

export interface MetaInsightResponse {
  response: string | null
  data_summary: MetaDataSummary | null
  timestamp: string
  // Smart endpoint clarification support
  needs_clarification?: boolean
  clarification?: ClarificationRequest
  parsed_query?: ParsedQueryInfo
  search_results?: Array<Record<string, any>>
}

export interface CrossPlatformSummary {
  facility: string
  date_range: {
    start: string
    end: string
    days: number
  }
  meta: {
    accounts_matched: number
    campaigns: number
    spend: number
    leads: number
    cpl: number | null
    ctr: number
    attribution: string
  } | null
  google: {
    campaigns_matched: number
    spend: number
    conversions: number
    cpa: number | null
    ctr: number
    attribution: string
  } | null
  comparison: {
    total_combined_spend: number
    spend_allocation: {
      meta_percent: number
      google_percent: number
    }
    cpl_vs_cpa: {
      meta_cpl: number | null
      google_cpa: number | null
      note: string
    }
  } | null
  message?: string
}

export interface CrossPlatformCompareResponse {
  response: string
  data_summary: {
    time_period_days: number
    date_range: {
      start: string
      end: string
    }
    platforms_compared: {
      meta: {
        available: boolean
        accounts: number
        campaigns: number
        total_spend: number
        total_leads: number
      }
      google: {
        available: boolean
        campaigns: number
        total_spend: number
        total_conversions: number
      }
    }
    comparison_summary: {
      platforms_available: string[]
      unified_metrics: {
        total_combined_spend: number
        total_combined_actions: number
        spend_allocation: {
          meta_percent: number
          google_percent: number
        }
      }
      meta_summary: Record<string, any> | null
      google_summary: Record<string, any> | null
    }
    facilities_analyzed: string[]
  }
  timestamp: string
}

export interface CreativeInfo {
  ad_id: string
  ad_name: string
  campaign_id: string
  campaign_name: string
  adset_id: string
  creative_id: string | null
  status: string
  media_urls: {
    images: string[]
    videos: string[]
    thumbnails: string[]
  }
  creative_details: {
    headline?: string
    body?: string
    cta_type?: string
    link_url?: string
    image_hash?: string
  } | null
  performance: {
    spend: number
    impressions: number
    clicks: number
    reach: number
    leads: number
    ctr: number
    cpc: number
    cpl: number | null
  } | null
}

export interface CreativeAnalysisResponse {
  analysis: string
  image_size_kb: number
  s3_path: string
  model: string
  ad_context: {
    headline: string | null
    body: string | null
    cta: string | null
    performance: Record<string, number> | null
  }
}

// =============================================================================
// PLATFORM DETECTION
// =============================================================================

export type Platform = 'google' | 'meta' | 'both'

const META_KEYWORDS = [
  'meta', 'facebook', 'fb', 'instagram', 'ig', 'lead ad', 'lead ads',
  'reels', 'stories', 'cpl', 'cost per lead', 'facebook ad', 'instagram ad',
  'meta ad', 'social media ad', 'social ad'
]

const GOOGLE_KEYWORDS = [
  'google', 'google ads', 'adwords', 'search ads', 'search ad',
  'keywords', 'quality score', 'gclid', 'ppc', 'search campaign'
]

// Keywords that ALWAYS mean cross-platform comparison (Meta vs Google)
const CROSS_PLATFORM_KEYWORDS = [
  'both platforms', 'cross-platform', 'cross platform',
  'meta and google', 'google and meta', 'facebook and google', 'google and facebook',
  'meta vs google', 'google vs meta', 'facebook vs google', 'google vs facebook'
]

export function detectPlatform(query: string): Platform {
  const lowerQuery = query.toLowerCase()

  // Check for explicit cross-platform keywords first
  const hasCrossPlatform = CROSS_PLATFORM_KEYWORDS.some(kw => lowerQuery.includes(kw))
  const hasMeta = META_KEYWORDS.some(kw => lowerQuery.includes(kw))
  const hasGoogle = GOOGLE_KEYWORDS.some(kw => lowerQuery.includes(kw))

  // Only return 'both' if:
  // 1. Explicit cross-platform keywords are used, OR
  // 2. Both platforms are mentioned (regardless of comparison keywords)
  if (hasCrossPlatform || (hasMeta && hasGoogle)) {
    return 'both'
  }

  // If comparing within a single platform (e.g., "compare Golden Road vs LA Wellness on Meta"),
  // route to that platform's endpoint which uses smart parsing
  if (hasMeta) {
    return 'meta'
  }

  // Default to Google for non-specific queries (existing behavior)
  return 'google'
}

// =============================================================================
// API SERVICE CLASS
// =============================================================================

class MetaAnalystApiService {
  private baseUrl: string

  constructor() {
    this.baseUrl = API_BASE_URL
  }

  /**
   * Get authorization headers with JWT token
   */
  private getAuthHeaders(): HeadersInit {
    const token = authApi.getToken()
    if (!token) {
      throw new Error('Not authenticated. Please log in.')
    }
    return {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`,
    }
  }

  // ===========================================================================
  // META-ONLY ENDPOINTS
  // ===========================================================================

  /**
   * Generate AI insights for Meta Ads data using smart parsing
   *
   * Uses Claude-powered query parsing for 95%+ accuracy on:
   * - Facility name recognition (including typos/abbreviations)
   * - Date range parsing ("December 2025", "last month", etc.)
   * - Intent detection (comparison, troubleshooting, etc.)
   */
  async generateInsight(
    request: MetaInsightRequest,
    signal?: AbortSignal
  ): Promise<MetaInsightResponse> {
    const response = await fetch(`${this.baseUrl}/meta-analyst/insights/smart`, {
      method: 'POST',
      headers: this.getAuthHeaders(),
      body: JSON.stringify(request),
      signal,
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }))
      throw new Error(error.detail || 'Failed to generate Meta insight')
    }

    return response.json()
  }

  /**
   * List available Meta ad accounts
   */
  async listAccounts(): Promise<MetaAccount[]> {
    const response = await fetch(`${this.baseUrl}/meta-analyst/accounts`, {
      method: 'GET',
      headers: this.getAuthHeaders(),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }))
      throw new Error(error.detail || 'Failed to list Meta accounts')
    }

    return response.json()
  }

  // ===========================================================================
  // CROSS-PLATFORM COMPARISON ENDPOINTS
  // ===========================================================================

  /**
   * Compare Google Ads and Meta Ads with AI-powered analysis
   */
  async comparePlatforms(
    request: CrossPlatformCompareRequest,
    signal?: AbortSignal
  ): Promise<CrossPlatformCompareResponse> {
    const response = await fetch(`${this.baseUrl}/meta-analyst/compare`, {
      method: 'POST',
      headers: this.getAuthHeaders(),
      body: JSON.stringify(request),
      signal,
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }))
      throw new Error(error.detail || 'Failed to compare platforms')
    }

    return response.json()
  }

  /**
   * Get quick cross-platform metrics summary (no AI)
   */
  async getCrossPlatformSummary(
    facilityName?: string,
    days: number = 30
  ): Promise<CrossPlatformSummary> {
    const params = new URLSearchParams()
    if (facilityName) params.append('facility_name', facilityName)
    params.append('days', days.toString())

    const response = await fetch(
      `${this.baseUrl}/meta-analyst/compare/summary?${params.toString()}`,
      {
        method: 'GET',
        headers: this.getAuthHeaders(),
      }
    )

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }))
      throw new Error(error.detail || 'Failed to get cross-platform summary')
    }

    return response.json()
  }

  // ===========================================================================
  // CREATIVE ANALYSIS ENDPOINTS
  // ===========================================================================

  /**
   * Get creative info with S3 media URLs
   */
  async getCreativeInfo(
    adId: string,
    accountId?: string,
    includePerformance: boolean = true
  ): Promise<CreativeInfo> {
    const params = new URLSearchParams()
    if (accountId) params.append('account_id', accountId)
    params.append('include_performance', includePerformance.toString())

    const response = await fetch(
      `${this.baseUrl}/meta-analyst/creatives/${adId}?${params.toString()}`,
      {
        method: 'GET',
        headers: this.getAuthHeaders(),
      }
    )

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }))
      throw new Error(error.detail || 'Failed to get creative info')
    }

    return response.json()
  }

  /**
   * Analyze creative with Claude Vision
   */
  async analyzeCreative(
    request: CreativeAnalyzeRequest
  ): Promise<CreativeAnalysisResponse> {
    const response = await fetch(`${this.baseUrl}/meta-analyst/creatives/analyze`, {
      method: 'POST',
      headers: this.getAuthHeaders(),
      body: JSON.stringify(request),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }))
      throw new Error(error.detail || 'Failed to analyze creative')
    }

    return response.json()
  }
}

// Export singleton instance
export const metaAnalystApi = new MetaAnalystApiService()

// Export class for testing
export default MetaAnalystApiService
