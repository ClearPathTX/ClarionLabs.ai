/**
 * LLM API Service
 *
 * Handles all communication with the Claude-powered marketing analyst backend
 */
import { API_URL } from '../config'
import { authApi } from './authApi'
import { apiFetch } from './apiFetch'

const API_BASE_URL = API_URL

export interface Message {
  role: 'user' | 'assistant'
  content: string
  timestamp?: string
}

export interface InsightRequest {
  message: string
  conversation_history?: Message[]
  campaign_ids?: number[]
  keyword_ids?: number[]
  days?: number
  include_recommendations?: boolean
}

export interface DataFreshness {
  latest_data_date: string | null
  last_synced_at: string | null
  data_age_hours: number | null
  freshness_status: 'fresh' | 'stale' | 'very_stale' | 'unknown'
  freshness_warning: string | null
}

export interface ConfidenceScore {
  score: number          // 0.0–1.0
  level: 'Low' | 'Medium' | 'High'
  label: string          // e.g. "High Confidence"
  factors: string[]      // e.g. ["30-day window", "5 campaigns analyzed"]
}

export interface InsightResponse {
  response: string
  data_summary: {
    facilities_requested?: string[]
    matched_campaigns?: Array<{
      campaign_id: number
      campaign_name: string
      confidence: number
      match_type: string
    }>
    date_range?: string
    start_date?: string
    end_date?: string
    days_analyzed?: number
    report_type?: string
    metrics_included?: string[]
    data_sources_used?: string[]
    campaigns_analyzed?: number
    total_calls?: number
    total_leads?: number
    keywords_analyzed?: number
    data_freshness?: DataFreshness
    metrics?: {
      total_impressions?: number
      total_clicks?: number
      total_cost?: number
      total_conversions?: number
      overall_roas?: number
      overall_cpa?: number
      overall_ctr?: number
      admission_rate?: number
      avg_quality_score?: number
    }
    confidence_score?: ConfidenceScore
    anomaly_detection_available?: boolean
    anomaly_detection_warning?: string | null
  }
  timestamp: string
}

export interface HealthCheckResponse {
  status: 'healthy' | 'degraded' | 'unhealthy'
  claude_api_connected: boolean
  model: string
  timestamp: string
  error_category?: 'timeout' | 'rate_limited' | 'auth_error' | 'connection_error' | 'unknown' | null
}

// =============================================================================
// Smart Insights with Clarification Support
// =============================================================================

export interface SmartInsightRequest {
  message: string
  customer_ids?: string[]
  campaign_ids?: number[]
  days?: number
  include_keywords?: boolean
  include_search_terms?: boolean
  include_calls?: boolean
  conversation_history?: Message[]
  clarification_response?: Record<string, unknown>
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
  allow_custom: boolean
  partial_understanding?: ParsedQueryResponse
}

export interface ParsedQueryResponse {
  raw_query: string
  facilities: string[]
  account_ids: string[]
  metrics: string[]
  date_range?: {
    type: string
    value: string | null
    start_date: string | null
    end_date: string | null
  }
  intent: string
  confidence: number
  parse_method: string
}

export interface SmartInsightResponse {
  response: string | null
  data_summary: InsightResponse['data_summary'] | null
  timestamp: string
  needs_clarification: boolean
  clarification: ClarificationRequest | null
  parsed_query: ParsedQueryResponse | null
}

class LLMApiService {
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

  /**
   * Check if the LLM service is healthy and connected
   */
  async checkHealth(): Promise<HealthCheckResponse> {
    const response = await apiFetch(`${this.baseUrl}/llm/health`, {
      method: 'GET',
      headers: this.getAuthHeaders(),
    })

    if (!response.ok) {
      throw new Error(`Health check failed: ${response.statusText}`)
    }

    return response.json()
  }

  /**
   * Generate insights from a user question (legacy endpoint)
   * @deprecated Use generateSmartInsight for better accuracy and clarification support
   */
  async generateInsight(request: InsightRequest, signal?: AbortSignal): Promise<InsightResponse> {
    const response = await apiFetch(`${this.baseUrl}/llm/insights`, {
      method: 'POST',
      headers: this.getAuthHeaders(),
      body: JSON.stringify(request),
      signal,
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }))
      throw new Error(error.detail || 'Failed to generate insight')
    }

    return response.json()
  }

  /**
   * Generate smart insights with clarification support
   *
   * This enhanced endpoint provides:
   * - 100% query parsing accuracy using Claude (vs ~85% with regex)
   * - Automatic clarification when queries are ambiguous
   * - Follow-up query support ("what about last month?", "how about Flagler?")
   * - Typo and slang tolerance
   *
   * Response Types:
   * 1. needs_clarification=false → response contains insight
   * 2. needs_clarification=true → clarification contains question to ask user
   */
  async generateSmartInsight(request: SmartInsightRequest, signal?: AbortSignal): Promise<SmartInsightResponse> {
    const response = await apiFetch(`${this.baseUrl}/llm/insights/smart`, {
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
   * Stream smart Google Ads insights with SSE.
   *
   * Calls /llm/insights/smart/stream and invokes callbacks as events arrive:
   *   onDataSummary  — fired once when metadata is ready (before text starts)
   *   onChunk        — fired for each Claude text chunk
   *   onDone         — fired when stream completes
   *   onEarlyReturn  — fired for clarification / error / stale responses
   */
  async streamSmartInsight(
    request: SmartInsightRequest,
    callbacks: {
      onDataSummary?: (data: SmartInsightResponse['data_summary']) => void
      onChunk: (text: string) => void
      onEarlyReturn: (data: SmartInsightResponse) => void
      onDone: () => void
      onError?: (message: string) => void
    },
    signal?: AbortSignal
  ): Promise<void> {
    const response = await apiFetch(`${this.baseUrl}/llm/insights/smart/stream`, {
      method: 'POST',
      headers: this.getAuthHeaders(),
      body: JSON.stringify(request),
      signal,
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }))
      throw new Error(error.detail || 'Failed to stream smart insight')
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
          callbacks.onDataSummary?.(event.data as SmartInsightResponse['data_summary'])
        } else if (event.type === 'content') {
          callbacks.onChunk(event.text as string)
        } else if (event.type === 'done') {
          callbacks.onDone()
        } else if (event.type === 'early_return') {
          callbacks.onEarlyReturn(event.data as SmartInsightResponse)
        } else if (event.type === 'error') {
          callbacks.onError?.(event.message as string)
        }
      }
    }
  }

  /**
   * Stream insights in real-time (for better UX with long responses)
   */
  async streamInsight(
    request: InsightRequest,
    onChunk: (text: string) => void
  ): Promise<void> {
    const response = await apiFetch(`${this.baseUrl}/llm/insights/stream`, {
      method: 'POST',
      headers: this.getAuthHeaders(),
      body: JSON.stringify(request),
    })

    if (!response.ok) {
      throw new Error(`Streaming failed: ${response.statusText}`)
    }

    const reader = response.body?.getReader()
    const decoder = new TextDecoder()

    if (!reader) {
      throw new Error('Response body is not readable')
    }

    while (true) {
      const { value, done } = await reader.read()
      if (done) break

      const chunk = decoder.decode(value, { stream: true })
      onChunk(chunk)
    }
  }

  /**
   * Analyze a specific campaign
   */
  async analyzeCampaign(
    campaignId: number,
    question: string = 'Analyze this campaign\'s performance',
    days: number = 30
  ): Promise<InsightResponse> {
    const response = await apiFetch(`${this.baseUrl}/llm/analyze/campaign`, {
      method: 'POST',
      headers: this.getAuthHeaders(),
      body: JSON.stringify({
        campaign_id: campaignId,
        question,
        days,
      }),
    })

    if (!response.ok) {
      throw new Error(`Campaign analysis failed: ${response.statusText}`)
    }

    return response.json()
  }

  /**
   * Analyze keywords
   */
  async analyzeKeywords(
    campaignId?: number,
    question: string = 'Analyze keyword performance',
    days: number = 30,
    limit: number = 100
  ): Promise<InsightResponse> {
    const response = await apiFetch(`${this.baseUrl}/llm/analyze/keywords`, {
      method: 'POST',
      headers: this.getAuthHeaders(),
      body: JSON.stringify({
        campaign_id: campaignId,
        question,
        days,
        limit,
      }),
    })

    if (!response.ok) {
      throw new Error(`Keyword analysis failed: ${response.statusText}`)
    }

    return response.json()
  }
}

// Export singleton instance
export const llmApi = new LLMApiService()

// Export class for testing
export default LLMApiService
