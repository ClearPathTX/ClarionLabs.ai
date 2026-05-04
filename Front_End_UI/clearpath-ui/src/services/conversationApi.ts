/**
 * API client for conversation history management
 */

import { authApi } from './authApi'
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'

const API_BASE_URL = API_URL

export interface Message {
  id?: number
  role: 'user' | 'assistant'
  content: string
  data_summary?: any
  /** Phase 1 Track C — resolved date range echoed by the analyst this
   *  turn. Persisted so the TimeWindowChip survives page refresh. */
  time_window?: { start: string; end: string }
  /** Phase 1 Track C — per-block reasoning strings keyed by block_id.
   *  Persisted so ConfidenceChips survive page refresh. */
  confidence_reasoning?: Record<string, string>
  error?: boolean
  created_at?: string
}

export interface Conversation {
  id: number
  title: string
  user_id?: number
  project_id?: number | null
  is_pinned: boolean
  is_archived: boolean
  tags: string[]
  created_at: string
  updated_at: string
  message_count: number
}

export interface ConversationDetail extends Conversation {
  messages: Message[]
}

export interface ConversationCreate {
  title: string
  project_id?: number
  messages?: Message[]
}

export interface ConversationUpdate {
  title?: string
  is_pinned?: boolean
  is_archived?: boolean
  tags?: string[]
  /** Pass a project id to move the thread. Pass 0 to move to "Unsorted". */
  project_id?: number
}

class ConversationApiService {
  private baseUrl: string

  constructor() {
    this.baseUrl = `${API_BASE_URL}/conversations`
  }

  private async request<T>(
    endpoint: string,
    options: RequestInit = {}
  ): Promise<T> {
    const url = `${this.baseUrl}${endpoint}`
    const token = authApi.getToken()

    if (!token) {
      throw new Error('Not authenticated. Please log in.')
    }

    const headers = {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`,
      ...options.headers,
    }

    const response = await apiFetch(url, {
      ...options,
      headers,
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Unknown error' }))
      throw new Error(error.detail || `HTTP ${response.status}`)
    }

    return response.json()
  }

  /**
   * Get list of conversations
   */
  async getConversations(params?: {
    include_archived?: boolean
    search?: string
    /** Pass a project id to filter, or 0 to only see "uncategorized" threads. */
    project_id?: number
    limit?: number
    offset?: number
  }): Promise<Conversation[]> {
    const queryParams = new URLSearchParams()
    if (params?.include_archived !== undefined) {
      queryParams.append('include_archived', String(params.include_archived))
    }
    if (params?.search) queryParams.append('search', params.search)
    if (params?.project_id !== undefined) queryParams.append('project_id', String(params.project_id))
    if (params?.limit) queryParams.append('limit', String(params.limit))
    if (params?.offset) queryParams.append('offset', String(params.offset))

    const endpoint = queryParams.toString() ? `/?${queryParams.toString()}` : '/'
    return this.request<Conversation[]>(endpoint)
  }

  /**
   * Get a specific conversation with all messages
   */
  async getConversation(conversationId: number): Promise<ConversationDetail> {
    return this.request<ConversationDetail>(`/${conversationId}`)
  }

  /**
   * Create a new conversation
   */
  async createConversation(
    data: ConversationCreate
  ): Promise<ConversationDetail> {
    return this.request<ConversationDetail>('/', {
      method: 'POST',
      body: JSON.stringify(data),
    })
  }

  /**
   * Update conversation metadata
   */
  async updateConversation(
    conversationId: number,
    data: ConversationUpdate
  ): Promise<Conversation> {
    return this.request<Conversation>(`/${conversationId}`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    })
  }

  /**
   * Delete a conversation
   */
  async deleteConversation(conversationId: number): Promise<{ message: string }> {
    return this.request<{ message: string }>(`/${conversationId}`, {
      method: 'DELETE',
    })
  }

  /**
   * Add a message to an existing conversation
   */
  async addMessage(conversationId: number, message: Message): Promise<Message> {
    return this.request<Message>(`/${conversationId}/messages`, {
      method: 'POST',
      body: JSON.stringify(message),
    })
  }

  /**
   * Search for messages across conversations.
   *
   * Backend response (Phase 3) includes an HTML-marked `snippet` (with
   * `<mark>` wrappers around match terms) and a `rank` score. Both are
   * optional in the type so the FE keeps working against an older backend
   * that hasn't been deployed yet — the implementation just forwards the
   * raw JSON either way.
   */
  async searchMessages(params: {
    query: string
    limit?: number
  }): Promise<
    Array<{
      message: Message
      conversation: { id: number; title: string }
      snippet?: string
      rank?: number
    }>
  > {
    const queryParams = new URLSearchParams()
    queryParams.append('query', params.query)
    if (params.limit) queryParams.append('limit', String(params.limit))

    return this.request<
      Array<{
        message: Message
        conversation: { id: number; title: string }
        snippet?: string
        rank?: number
      }>
    >(`/search/messages?${queryParams.toString()}`)
  }

  /**
   * Pin/unpin a conversation
   */
  async togglePin(conversationId: number, isPinned: boolean): Promise<Conversation> {
    return this.updateConversation(conversationId, { is_pinned: isPinned })
  }

  /**
   * Archive/unarchive a conversation
   */
  async toggleArchive(conversationId: number, isArchived: boolean): Promise<Conversation> {
    return this.updateConversation(conversationId, { is_archived: isArchived })
  }

  /**
   * Rename a conversation
   */
  async renameConversation(conversationId: number, title: string): Promise<Conversation> {
    return this.updateConversation(conversationId, { title })
  }

  /**
   * Update conversation tags
   */
  async updateTags(conversationId: number, tags: string[]): Promise<Conversation> {
    return this.updateConversation(conversationId, { tags })
  }
}

// Export singleton instance
export const conversationApi = new ConversationApiService()
