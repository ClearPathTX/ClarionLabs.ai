/**
 * Token Usage API Service
 * Handles LLM token usage analytics and cost tracking
 */
import axios from 'axios';
import { API_URL } from '../config';

// Get auth token from localStorage
const getAuthHeaders = () => {
  const token = localStorage.getItem('auth_token');
  return {
    headers: {
      Authorization: `Bearer ${token}`,
    },
  };
};

// =============================================================================
// Types
// =============================================================================

export interface TokenUsageSummary {
  total_input_tokens: number;
  total_output_tokens: number;
  total_tokens: number;
  total_cost_cents: number;
  total_cost_usd: string;
  total_api_calls: number;
  avg_tokens_per_call: number;
  avg_cost_per_call_cents: number;
  date_range: {
    start: string;
    end: string;
  };
}

export interface EndpointUsage {
  endpoint: string;
  total_calls: number;
  total_tokens: number;
  total_cost_cents: number;
  total_cost_usd: string;
  avg_tokens_per_call: number;
}

export interface ModelUsage {
  model: string;
  total_calls: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_cost_cents: number;
  total_cost_usd: string;
}

export interface DailyUsage {
  date: string;
  total_calls: number;
  total_tokens: number;
  total_cost_cents: number;
  input_tokens: number;
  output_tokens: number;
}

export interface UserUsage {
  user_id: number;
  email: string | null;
  total_calls: number;
  total_tokens: number;
  total_cost_cents: number;
  total_cost_usd: string;
}

export interface RequestTypeUsage {
  request_type: string;
  total_calls: number;
  total_tokens: number;
  total_cost_cents: number;
  total_cost_usd: string;
}

// =============================================================================
// User-Level Endpoints
// =============================================================================

/**
 * Get token usage summary for current user
 */
export const getUsageSummary = async (days: number = 30): Promise<TokenUsageSummary> => {
  const response = await axios.get<TokenUsageSummary>(
    `${API_URL}/token-usage/summary`,
    {
      ...getAuthHeaders(),
      params: { days },
    }
  );
  return response.data;
};

/**
 * Get usage breakdown by endpoint/feature
 */
export const getUsageByEndpoint = async (days: number = 30): Promise<EndpointUsage[]> => {
  const response = await axios.get<EndpointUsage[]>(
    `${API_URL}/token-usage/by-endpoint`,
    {
      ...getAuthHeaders(),
      params: { days },
    }
  );
  return response.data;
};

/**
 * Get usage breakdown by Claude model
 */
export const getUsageByModel = async (days: number = 30): Promise<ModelUsage[]> => {
  const response = await axios.get<ModelUsage[]>(
    `${API_URL}/token-usage/by-model`,
    {
      ...getAuthHeaders(),
      params: { days },
    }
  );
  return response.data;
};

/**
 * Get daily usage trend for charts
 */
export const getDailyTrend = async (days: number = 30): Promise<DailyUsage[]> => {
  const response = await axios.get<DailyUsage[]>(
    `${API_URL}/token-usage/daily-trend`,
    {
      ...getAuthHeaders(),
      params: { days },
    }
  );
  return response.data;
};

/**
 * Get token usage for a specific conversation
 */
export const getConversationUsage = async (conversationId: number): Promise<TokenUsageSummary> => {
  const response = await axios.get<TokenUsageSummary>(
    `${API_URL}/token-usage/conversation/${conversationId}`,
    getAuthHeaders()
  );
  return response.data;
};

// =============================================================================
// Admin-Level Endpoints
// =============================================================================

/**
 * Get platform-wide usage summary (Admin only)
 */
export const getAdminSummary = async (days: number = 30): Promise<TokenUsageSummary> => {
  const response = await axios.get<TokenUsageSummary>(
    `${API_URL}/token-usage/admin/summary`,
    {
      ...getAuthHeaders(),
      params: { days },
    }
  );
  return response.data;
};

/**
 * Get usage breakdown by user (Admin only)
 */
export const getAdminUsageByUser = async (
  days: number = 30,
  limit: number = 20
): Promise<UserUsage[]> => {
  const response = await axios.get<UserUsage[]>(
    `${API_URL}/token-usage/admin/by-user`,
    {
      ...getAuthHeaders(),
      params: { days, limit },
    }
  );
  return response.data;
};

/**
 * Get usage breakdown by request type (Admin only)
 */
export const getAdminUsageByRequestType = async (days: number = 30): Promise<RequestTypeUsage[]> => {
  const response = await axios.get<RequestTypeUsage[]>(
    `${API_URL}/token-usage/admin/request-types`,
    {
      ...getAuthHeaders(),
      params: { days },
    }
  );
  return response.data;
};

// =============================================================================
// Utility Functions
// =============================================================================

/**
 * Format cents to USD string
 */
export const formatCost = (cents: number): string => {
  return `$${(cents / 100).toFixed(2)}`;
};

/**
 * Format large numbers with K/M suffixes
 */
export const formatTokens = (tokens: number): string => {
  if (tokens >= 1_000_000) {
    return `${(tokens / 1_000_000).toFixed(1)}M`;
  }
  if (tokens >= 1_000) {
    return `${(tokens / 1_000).toFixed(1)}K`;
  }
  return tokens.toString();
};

/**
 * Get friendly name for endpoint
 */
export const getEndpointName = (endpoint: string): string => {
  const names: Record<string, string> = {
    '/meta-analyst/insights': 'Meta Insights',
    '/meta-analyst/insights/smart': 'Meta Smart Insights',
    '/meta-analyst/insights/stream': 'Meta Streaming',
    '/meta-analyst/creatives/analyze': 'Creative Analysis',
    '/llm/insights/smart': 'Google Smart Insights',
    '/llm/insights/google/smart': 'Google Smart Insights',
    '/llm/insights/general': 'General Insights',
    '/llm/insights/search-terms': 'Search Term Analysis',
    '/llm/insights/cross-platform': 'Cross-Platform Comparison',
    '/llm/unknown': 'Other API Calls',
  };
  return names[endpoint] || endpoint;
};
