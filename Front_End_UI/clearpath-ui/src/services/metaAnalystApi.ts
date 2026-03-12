/**
 * Meta Ads AI Analyst API Service
 *
 * Handles communication with the Meta (Facebook/Instagram) Ads analyst backend
 */
import { API_URL } from '../config'
import { authApi } from './authApi'
import type { ClarificationRequest } from './llmApi'
import { apiFetch } from './apiFetch'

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
  conversation_history?: Message[]
  clarification_response?: Record<string, unknown>
}

export interface SmartMetaInsightResponse {
  response: string | null
  needs_clarification: boolean
  clarification: ClarificationRequest | null
  data_summary: MetaDataSummary | null
  parsed_query?: Record<string, unknown>
  timestamp: string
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

export interface MetaInsightResponse {
  response: string
  data_summary: MetaDataSummary
  timestamp: string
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
  attribution_disclaimer: {
    google: string
    meta: string
    note: string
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

// Use word-boundary regex for short keywords that could match inside other words
// e.g. 'ig' must not match 'campaign', 'fb' must not match 'feedback', 'vs' must not match 'canvas'
const META_PATTERNS: RegExp[] = [
  /\bmeta\b/, /\bfacebook\b/, /\bfb\b/, /\binstagram\b/, /\big\b/,
  /\blead ads?\b/, /\breels\b/, /\bstories\b/, /\bcpl\b/, /\bcost per lead\b/,
  /\bfacebook ad\b/, /\binstagram ad\b/, /\bmeta ad\b/,
  /\bsocial media ads?\b/, /\bsocial ads?\b/,
]

const GOOGLE_PATTERNS: RegExp[] = [
  /\bgoogle\b/, /\bgoogle ads\b/, /\badwords\b/, /\bsearch ads?\b/,
  /\bkeywords\b/, /\bquality score\b/, /\bgclid\b/, /\bppc\b/, /\bsearch campaign\b/,
]

const COMPARISON_PATTERNS: RegExp[] = [
  /\bcompare\b/, /\bvs\b/, /\bversus\b/, /\bcomparison\b/, /\bboth platforms\b/,
  /\bcross[- ]platform\b/, /\bmeta and google\b/, /\bgoogle and meta\b/,
  /\bfacebook and google\b/, /\bgoogle and facebook\b/,
]

export function detectPlatform(query: string): Platform {
  const lowerQuery = query.toLowerCase()

  const matchesAny = (patterns: RegExp[]) => patterns.some(p => p.test(lowerQuery))

  // Check for comparison keywords first
  const hasComparison = matchesAny(COMPARISON_PATTERNS)
  const hasMeta = matchesAny(META_PATTERNS)
  const hasGoogle = matchesAny(GOOGLE_PATTERNS)

  if (hasComparison || (hasMeta && hasGoogle)) {
    return 'both'
  }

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
   * Generate AI insights for Meta Ads data
   */
  async generateInsight(
    request: MetaInsightRequest,
    signal?: AbortSignal
  ): Promise<MetaInsightResponse> {
    const response = await apiFetch(`${this.baseUrl}/meta-analyst/insights`, {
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
   * Generate smart insight with RAG (Retrieval-Augmented Generation)
   * Detects query type (call notes, Meta ads, comparison) and routes accordingly
   */
  async generateSmartInsight(
    request: MetaInsightRequest,
    signal?: AbortSignal
  ): Promise<SmartMetaInsightResponse> {
    const response = await apiFetch(`${this.baseUrl}/meta-analyst/insights/smart`, {
      method: 'POST',
      headers: this.getAuthHeaders(),
      body: JSON.stringify(request),
      signal,
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }))
      throw new Error(error.detail || 'Failed to generate smart insight')
    }

    return response.json()
  }

  /**
   * Stream smart Meta Ads insights with SSE.
   *
   * Calls /meta-analyst/insights/smart/stream and invokes callbacks as events arrive:
   *   onDataSummary  — fired once when metadata is ready (before text starts)
   *   onChunk        — fired for each Claude text chunk
   *   onDone         — fired when stream completes
   *   onEarlyReturn  — fired for clarification / cross-org block / search responses
   *   onError        — fired on unexpected failure
   */
  async streamSmartInsight(
    request: MetaInsightRequest,
    callbacks: {
      onDataSummary?: (data: SmartMetaInsightResponse['data_summary']) => void
      onChunk: (text: string) => void
      onEarlyReturn: (data: SmartMetaInsightResponse) => void
      onDone: () => void
      onError?: (message: string) => void
    },
    signal?: AbortSignal
  ): Promise<void> {
    const response = await apiFetch(`${this.baseUrl}/meta-analyst/insights/smart/stream`, {
      method: 'POST',
      headers: this.getAuthHeaders(),
      body: JSON.stringify(request),
      signal,
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }))
      throw new Error(error.detail || 'Failed to stream Meta smart insight')
    }

    const reader = response.body?.getReader()
    const decoder = new TextDecoder()
    if (!reader) throw new Error('Response body is not readable')

    let buffer = ''
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })

      // SSE lines arrive as "data: {...}\n\n"
      const lines = buffer.split('\n')
      buffer = lines.pop() ?? ''  // keep incomplete last line

      for (const line of lines) {
        const trimmed = line.trim()
        if (!trimmed.startsWith('data:')) continue
        const jsonStr = trimmed.slice(5).trim()
        if (!jsonStr) continue

        let event: { type: string; [key: string]: unknown }
        try {
          event = JSON.parse(jsonStr)
        } catch {
          continue
        }

        if (event.type === 'data_summary') {
          callbacks.onDataSummary?.(event.data as SmartMetaInsightResponse['data_summary'])
        } else if (event.type === 'content') {
          callbacks.onChunk(event.text as string)
        } else if (event.type === 'done') {
          callbacks.onDone()
        } else if (event.type === 'early_return') {
          callbacks.onEarlyReturn(event.data as SmartMetaInsightResponse)
        } else if (event.type === 'error') {
          callbacks.onError?.(event.message as string)
        }
      }
    }
  }

  /**
   * List available Meta ad accounts
   */
  async listAccounts(): Promise<MetaAccount[]> {
    const response = await apiFetch(`${this.baseUrl}/meta-analyst/accounts`, {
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
    const response = await apiFetch(`${this.baseUrl}/meta-analyst/compare`, {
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

    const response = await apiFetch(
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

    const response = await apiFetch(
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
    const response = await apiFetch(`${this.baseUrl}/meta-analyst/creatives/analyze`, {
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
