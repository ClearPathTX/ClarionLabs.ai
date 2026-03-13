/**
 * Call Analysis API Service
 *
 * Handles communication with ML-powered call analysis backend
 */
import { API_URL } from '../config'
import { authApi } from './authApi'
import { apiFetch } from './apiFetch'

const API_BASE_URL = API_URL

export interface CallAnalysisRequest {
  campaign_id: number
  lookback_days?: number
}

export interface ComparisonRequest {
  campaign_id: number
  period_days: number
}

export interface RecommendationRequest {
  campaign_id: number
  top_n?: number
}

export interface ChatRequest {
  question: string
  campaign_id?: number
  lookback_days?: number
}

export interface KeywordPerformance {
  formatted_keyword: string
  calls: number
  leads: number
  vobs: number
  admits: number
  total_conversions: number
  calls_per_click: number
  avg_cpc: number
  total_cost: number
  total_clicks?: number
  total_impressions?: number
}

export interface CallAnalysisResponse {
  status: string
  campaign_id: number
  analysis: {
    status: string
    period: string
    total_keywords: number
    keywords_with_calls: number
    total_calls: number
    total_cost: number
    avg_cost_per_call: number
    top_performers: KeywordPerformance[]
    underperformers: KeywordPerformance[]
    high_efficiency_keywords: KeywordPerformance[]
  }
}

export interface ChatResponse {
  status: string
  question: string
  answer: string
  data_sources: string[]
  campaign_id?: number
}

export interface ModelInfoResponse {
  status: string
  model_dir: string
  num_features: number
  features: string[]
}

class CallAnalysisApiService {
  private baseUrl: string

  constructor() {
    this.baseUrl = API_BASE_URL
  }

  /**
   * Get authorization headers with JWT token or API key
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
   * Get model information
   */
  async getModelInfo(): Promise<ModelInfoResponse> {
    const response = await apiFetch(`${this.baseUrl}/call-analysis/model-info`, {
      method: 'GET',
      headers: this.getAuthHeaders(),
    })

    if (!response.ok) {
      throw new Error(`Failed to get model info: ${response.statusText}`)
    }

    return response.json()
  }

  /**
   * Analyze campaign performance for call generation
   */
  async analyzeCampaign(request: CallAnalysisRequest): Promise<CallAnalysisResponse> {
    const response = await apiFetch(`${this.baseUrl}/call-analysis/analyze`, {
      method: 'POST',
      headers: this.getAuthHeaders(),
      body: JSON.stringify(request),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }))
      throw new Error(error.detail || 'Failed to analyze campaign')
    }

    return response.json()
  }

  /**
   * Chat with AI Analyst about campaign performance
   */
  async chat(request: ChatRequest, signal?: AbortSignal): Promise<ChatResponse> {
    const response = await apiFetch(`${this.baseUrl}/call-analysis/chat`, {
      method: 'POST',
      headers: this.getAuthHeaders(),
      body: JSON.stringify(request),
      signal,
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }))
      throw new Error(error.detail || 'Failed to get chat response')
    }

    return response.json()
  }

  /**
   * Compare two time periods
   */
  async comparePeriods(request: ComparisonRequest): Promise<any> {
    const response = await apiFetch(`${this.baseUrl}/call-analysis/compare`, {
      method: 'POST',
      headers: this.getAuthHeaders(),
      body: JSON.stringify(request),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }))
      throw new Error(error.detail || 'Failed to compare periods')
    }

    return response.json()
  }

  /**
   * Get ML-powered recommendations
   */
  async getRecommendations(request: RecommendationRequest): Promise<any> {
    const response = await apiFetch(`${this.baseUrl}/call-analysis/recommendations`, {
      method: 'POST',
      headers: this.getAuthHeaders(),
      body: JSON.stringify(request),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }))
      throw new Error(error.detail || 'Failed to get recommendations')
    }

    return response.json()
  }
}

// Export singleton instance
export const callAnalysisApi = new CallAnalysisApiService()

// Export class for testing
export default CallAnalysisApiService
