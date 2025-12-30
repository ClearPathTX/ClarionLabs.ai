/**
 * LLM API Service
 *
 * Handles all communication with the Claude-powered marketing analyst backend
 */
import { API_URL } from '../config'
import { authApi } from './authApi'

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
  }
  timestamp: string
}

export interface HealthCheckResponse {
  status: string
  claude_api_connected: boolean
  model: string
  timestamp: string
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
    const response = await fetch(`${this.baseUrl}/llm/health`, {
      method: 'GET',
      headers: this.getAuthHeaders(),
    })

    if (!response.ok) {
      throw new Error(`Health check failed: ${response.statusText}`)
    }

    return response.json()
  }

  /**
   * Generate insights from a user question
   * This is the main method - it automatically parses queries and fetches all relevant data
   */
  async generateInsight(request: InsightRequest, signal?: AbortSignal): Promise<InsightResponse> {
    const response = await fetch(`${this.baseUrl}/llm/insights`, {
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
   * Stream insights in real-time (for better UX with long responses)
   */
  async streamInsight(
    request: InsightRequest,
    onChunk: (text: string) => void
  ): Promise<void> {
    const response = await fetch(`${this.baseUrl}/llm/insights/stream`, {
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
    const response = await fetch(`${this.baseUrl}/llm/analyze/campaign`, {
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
    const response = await fetch(`${this.baseUrl}/llm/analyze/keywords`, {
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
