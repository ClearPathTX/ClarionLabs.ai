/**
 * API client for team messaging
 * - Direct Messages (1:1)
 * - Shared Conversations
 * - Group Chat Rooms
 * - Unread Counts
 */

import { authApi } from './authApi'
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'

const API_BASE_URL = API_URL

// =============================================================================
// TYPE DEFINITIONS
// =============================================================================

export interface UserBrief {
  id: number
  full_name: string | null
  email: string
}

// Alias for User type (used by ShareConversationModal)
export type User = UserBrief

// Direct Message types
export interface DirectMessage {
  id: number
  sender_id: number
  sender_name: string | null
  recipient_id: number
  recipient_name: string | null
  content: string
  created_at: string
  read_at: string | null
  is_mine: boolean
}

export interface DMConversation {
  other_user: UserBrief
  last_message: DirectMessage | null
  unread_count: number
}

// Shared Conversation types
export interface ConversationShare {
  id: number
  conversation_id: number
  conversation_title: string
  shared_by_user_id: number
  shared_by_name: string | null
  shared_with_user_id: number
  shared_with_name: string | null
  permission_level: 'read' | 'read_write'
  created_at: string
  read_at: string | null
}

export interface ShareConversationRequest {
  conversation_id: number
  user_ids: number[]
  permission_level: 'read' | 'read_write'
}

// Chat Room types
export interface ChatRoomMember {
  id: number
  user_id: number
  full_name: string | null
  email: string
  role: 'admin' | 'member'
  joined_at: string
  last_read_at: string | null
}

export interface ChatRoom {
  id: number
  name: string
  description: string | null
  created_by_user_id: number | null
  is_private: boolean
  created_at: string
  updated_at: string
  member_count: number
  unread_count: number
}

export interface ChatRoomDetail extends ChatRoom {
  members: ChatRoomMember[]
}

export interface ChatRoomMessage {
  id: number
  room_id: number
  sender_id: number | null
  sender_name: string | null
  content: string
  created_at: string
  edited_at: string | null
  is_deleted: boolean
}

export interface CreateRoomRequest {
  name: string
  description?: string
  is_private?: boolean
  member_ids?: number[]
}

export interface UpdateRoomRequest {
  name?: string
  description?: string
  is_private?: boolean
}

// Unread counts
export interface UnreadCounts {
  direct_messages: number
  shared_conversations: number
  room_messages: number
  total: number
}

// =============================================================================
// API SERVICE CLASS
// =============================================================================

class MessagingApiService {
  private baseUrl: string

  constructor() {
    this.baseUrl = `${API_BASE_URL}/messaging`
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

    // Handle 204 No Content
    if (response.status === 204) {
      return null as T
    }

    return response.json()
  }

  // ===========================================================================
  // DIRECT MESSAGES
  // ===========================================================================

  /**
   * Get list of all DM conversations
   */
  async getDMConversations(): Promise<DMConversation[]> {
    return this.request<DMConversation[]>('/dm/conversations')
  }

  /**
   * Get DM thread with a specific user
   */
  async getDMThread(
    userId: number,
    params?: { limit?: number; before_id?: number }
  ): Promise<DirectMessage[]> {
    const queryParams = new URLSearchParams()
    if (params?.limit) queryParams.append('limit', String(params.limit))
    if (params?.before_id) queryParams.append('before_id', String(params.before_id))

    const query = queryParams.toString() ? `?${queryParams.toString()}` : ''
    return this.request<DirectMessage[]>(`/dm/${userId}${query}`)
  }

  /**
   * Send a direct message
   */
  async sendDM(userId: number, content: string): Promise<DirectMessage> {
    return this.request<DirectMessage>(`/dm/${userId}`, {
      method: 'POST',
      body: JSON.stringify({ content }),
    })
  }

  /**
   * Mark a DM as read
   */
  async markDMRead(messageId: number): Promise<DirectMessage> {
    return this.request<DirectMessage>(`/dm/${messageId}/read`, {
      method: 'PATCH',
    })
  }

  /**
   * Mark all DMs from a user as read
   */
  async markAllDMsRead(userId: number): Promise<{ count: number }> {
    return this.request<{ count: number }>(`/dm/${userId}/read-all`, {
      method: 'POST',
    })
  }

  /**
   * Delete a DM (soft delete for current user only)
   */
  async deleteDM(messageId: number): Promise<void> {
    return this.request<void>(`/dm/${messageId}`, {
      method: 'DELETE',
    })
  }

  // ===========================================================================
  // SHARED CONVERSATIONS
  // ===========================================================================

  /**
   * Get conversations shared with me
   */
  async getSharedWithMe(): Promise<ConversationShare[]> {
    return this.request<ConversationShare[]>('/shared')
  }

  /**
   * Get conversations I've shared with others
   */
  async getSharedByMe(): Promise<ConversationShare[]> {
    return this.request<ConversationShare[]>('/shared/by-me')
  }

  /**
   * Share a conversation with users
   */
  async shareConversation(data: ShareConversationRequest): Promise<ConversationShare[]> {
    return this.request<ConversationShare[]>('/share', {
      method: 'POST',
      body: JSON.stringify(data),
    })
  }

  /**
   * Revoke a share
   */
  async revokeShare(shareId: number): Promise<void> {
    return this.request<void>(`/share/${shareId}`, {
      method: 'DELETE',
    })
  }

  /**
   * Mark a shared conversation as read
   */
  async markSharedRead(shareId: number): Promise<ConversationShare> {
    return this.request<ConversationShare>(`/shared/${shareId}/read`, {
      method: 'PATCH',
    })
  }

  // ===========================================================================
  // CHAT ROOMS
  // ===========================================================================

  /**
   * Get all rooms the user is a member of
   */
  async getRooms(): Promise<ChatRoom[]> {
    return this.request<ChatRoom[]>('/rooms')
  }

  /**
   * Create a new chat room
   */
  async createRoom(data: CreateRoomRequest): Promise<ChatRoomDetail> {
    return this.request<ChatRoomDetail>('/rooms', {
      method: 'POST',
      body: JSON.stringify(data),
    })
  }

  /**
   * Get room details including members
   */
  async getRoom(roomId: number): Promise<ChatRoomDetail> {
    return this.request<ChatRoomDetail>(`/rooms/${roomId}`)
  }

  /**
   * Update room settings (admin only)
   */
  async updateRoom(roomId: number, data: UpdateRoomRequest): Promise<ChatRoom> {
    return this.request<ChatRoom>(`/rooms/${roomId}`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    })
  }

  /**
   * Delete a room (admin only)
   */
  async deleteRoom(roomId: number): Promise<void> {
    return this.request<void>(`/rooms/${roomId}`, {
      method: 'DELETE',
    })
  }

  /**
   * Add members to a room (admin only)
   */
  async addRoomMembers(roomId: number, userIds: number[]): Promise<ChatRoomMember[]> {
    return this.request<ChatRoomMember[]>(`/rooms/${roomId}/members`, {
      method: 'POST',
      body: JSON.stringify({ user_ids: userIds }),
    })
  }

  /**
   * Remove a member from a room (admin only, or self)
   */
  async removeRoomMember(roomId: number, userId: number): Promise<void> {
    return this.request<void>(`/rooms/${roomId}/members/${userId}`, {
      method: 'DELETE',
    })
  }

  /**
   * Get messages in a room
   */
  async getRoomMessages(
    roomId: number,
    params?: { limit?: number; before_id?: number }
  ): Promise<ChatRoomMessage[]> {
    const queryParams = new URLSearchParams()
    if (params?.limit) queryParams.append('limit', String(params.limit))
    if (params?.before_id) queryParams.append('before_id', String(params.before_id))

    const query = queryParams.toString() ? `?${queryParams.toString()}` : ''
    return this.request<ChatRoomMessage[]>(`/rooms/${roomId}/messages${query}`)
  }

  /**
   * Send a message to a room
   */
  async sendRoomMessage(roomId: number, content: string): Promise<ChatRoomMessage> {
    return this.request<ChatRoomMessage>(`/rooms/${roomId}/messages`, {
      method: 'POST',
      body: JSON.stringify({ content }),
    })
  }

  /**
   * Mark room as read (update last_read_at)
   */
  async markRoomRead(roomId: number): Promise<{ success: boolean }> {
    return this.request<{ success: boolean }>(`/rooms/${roomId}/read`, {
      method: 'PATCH',
    })
  }

  // ===========================================================================
  // UNREAD COUNTS
  // ===========================================================================

  /**
   * Get all unread counts in one call
   */
  async getUnreadCounts(): Promise<UnreadCounts> {
    return this.request<UnreadCounts>('/unread')
  }

  // ===========================================================================
  // USER SEARCH
  // ===========================================================================

  /**
   * Search users by name or email
   */
  async searchUsers(query: string, limit: number = 10): Promise<UserBrief[]> {
    const queryParams = new URLSearchParams()
    queryParams.append('q', query)
    queryParams.append('limit', String(limit))

    return this.request<UserBrief[]>(`/users/search?${queryParams.toString()}`)
  }
}

// Export singleton instance
export const messagingApi = new MessagingApiService()
