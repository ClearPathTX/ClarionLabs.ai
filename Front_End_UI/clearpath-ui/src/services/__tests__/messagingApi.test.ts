import { describe, it, expect, vi, beforeEach } from 'vitest'
import { messagingApi } from '../messagingApi'
import { mockFetchResponse } from '../../test/mocks'

const TOKEN = 'test-messaging-token'

describe('MessagingApiService', () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('auth_token', TOKEN)
    vi.restoreAllMocks()
  })

  // -------------------------------------------------------------------------
  // getDMConversations
  // -------------------------------------------------------------------------
  describe('getDMConversations', () => {
    it('calls GET /messaging/dm/conversations', async () => {
      const mockConvos = [
        { other_user: { id: 2, full_name: 'Jane', email: 'jane@test.com' }, last_message: null, unread_count: 0 }
      ]
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse(mockConvos)
      )

      const result = await messagingApi.getDMConversations()

      expect(fetchSpy.mock.calls[0][0]).toContain('/messaging/dm/conversations')
      expect(result).toHaveLength(1)
      expect(result[0].other_user.email).toBe('jane@test.com')
    })

    it('includes auth header', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse([])
      )

      await messagingApi.getDMConversations()

      const headers = fetchSpy.mock.calls[0][1]?.headers as Record<string, string>
      expect(headers?.['Authorization']).toBe(`Bearer ${TOKEN}`)
    })
  })

  // -------------------------------------------------------------------------
  // sendDM
  // -------------------------------------------------------------------------
  describe('sendDM', () => {
    it('sends POST to /messaging/dm/:userId with content', async () => {
      const mockMessage = {
        id: 1, sender_id: 1, recipient_id: 2,
        content: 'Hello!', created_at: new Date().toISOString(),
        read_at: null, is_mine: true,
      }
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse(mockMessage, 201)
      )

      const result = await messagingApi.sendDM(2, 'Hello!')

      expect(fetchSpy.mock.calls[0][0]).toContain('/messaging/dm/2')
      expect(fetchSpy.mock.calls[0][1]?.method).toBe('POST')
      const body = JSON.parse(fetchSpy.mock.calls[0][1]?.body as string)
      expect(body.content).toBe('Hello!')
      expect(result.content).toBe('Hello!')
    })
  })

  // -------------------------------------------------------------------------
  // markAllDMsRead
  // -------------------------------------------------------------------------
  describe('markAllDMsRead', () => {
    it('sends POST to mark all DMs read for a user', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({ count: 3 })
      )

      const result = await messagingApi.markAllDMsRead(5)

      expect(fetchSpy.mock.calls[0][0]).toContain('/messaging/dm/5/read-all')
      expect(fetchSpy.mock.calls[0][1]?.method).toBe('POST')
      expect(result.count).toBe(3)
    })
  })

  // -------------------------------------------------------------------------
  // getRooms
  // -------------------------------------------------------------------------
  describe('getRooms', () => {
    it('calls GET /messaging/rooms', async () => {
      const mockRooms = [
        { id: 1, name: 'General', description: '', created_by_user_id: 1, is_private: false, member_count: 5, unread_count: 2 }
      ]
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse(mockRooms)
      )

      const result = await messagingApi.getRooms()

      expect(fetchSpy.mock.calls[0][0]).toContain('/messaging/rooms')
      expect(result).toHaveLength(1)
      expect(result[0].name).toBe('General')
    })
  })

  // -------------------------------------------------------------------------
  // createRoom
  // -------------------------------------------------------------------------
  describe('createRoom', () => {
    it('sends POST with room data', async () => {
      const mockRoom = { id: 10, name: 'Sales Team', is_private: false, member_count: 1, unread_count: 0 }
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse(mockRoom, 201)
      )

      await messagingApi.createRoom({ name: 'Sales Team', is_private: false })

      expect(fetchSpy.mock.calls[0][1]?.method).toBe('POST')
      const body = JSON.parse(fetchSpy.mock.calls[0][1]?.body as string)
      expect(body.name).toBe('Sales Team')
    })
  })

  // -------------------------------------------------------------------------
  // sendRoomMessage
  // -------------------------------------------------------------------------
  describe('sendRoomMessage', () => {
    it('sends POST to /messaging/rooms/:id/messages', async () => {
      const mockMsg = {
        id: 99, room_id: 1, sender_id: 1,
        content: 'Team update', created_at: new Date().toISOString(),
        edited_at: null, is_deleted: false,
      }
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse(mockMsg, 201)
      )

      const result = await messagingApi.sendRoomMessage(1, 'Team update')

      expect(fetchSpy.mock.calls[0][0]).toContain('/messaging/rooms/1/messages')
      expect(fetchSpy.mock.calls[0][1]?.method).toBe('POST')
      expect(result.content).toBe('Team update')
    })
  })

  // -------------------------------------------------------------------------
  // getUnreadCounts
  // -------------------------------------------------------------------------
  describe('getUnreadCounts', () => {
    it('returns unread count totals', async () => {
      const mockCounts = {
        direct_messages: 2, shared_conversations: 1, room_messages: 5, total: 8
      }
      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse(mockCounts)
      )

      const result = await messagingApi.getUnreadCounts()

      expect(result.total).toBe(8)
      expect(result.direct_messages).toBe(2)
    })
  })

  // -------------------------------------------------------------------------
  // searchUsers
  // -------------------------------------------------------------------------
  describe('searchUsers', () => {
    it('passes query in URL', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse([{ id: 3, full_name: 'Alice', email: 'alice@test.com' }])
      )

      const result = await messagingApi.searchUsers('alice')

      const url = fetchSpy.mock.calls[0][0] as string
      expect(url).toContain('q=alice')
      expect(result[0].full_name).toBe('Alice')
    })
  })

  // -------------------------------------------------------------------------
  // deleteRoom
  // -------------------------------------------------------------------------
  describe('deleteRoom', () => {
    it('sends DELETE to /messaging/rooms/:id', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({})
      )

      await messagingApi.deleteRoom(7)

      expect(fetchSpy.mock.calls[0][1]?.method).toBe('DELETE')
      expect(fetchSpy.mock.calls[0][0]).toContain('/messaging/rooms/7')
    })
  })
})
