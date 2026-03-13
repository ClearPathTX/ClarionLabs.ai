import { describe, it, expect, vi, beforeEach } from 'vitest'
import notificationApi from '../notificationApi'
import { mockFetchResponse } from '../../test/mocks'

const TOKEN = 'test-notification-token'

describe('notificationApi', () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('auth_token', TOKEN)
    vi.restoreAllMocks()
  })

  // -------------------------------------------------------------------------
  // getNotifications
  // -------------------------------------------------------------------------
  describe('getNotifications', () => {
    it('calls GET /notifications/', async () => {
      const mockNotifs = [
        { id: 1, title: 'Alert', message: 'Something happened', notification_type: 'info',
          severity: 'low', is_read: false, created_at: new Date().toISOString() }
      ]
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse(mockNotifs)
      )

      const result = await notificationApi.getNotifications()

      expect(fetchSpy.mock.calls[0][0]).toContain('/notifications/')
      expect(result).toHaveLength(1)
      expect(result[0].title).toBe('Alert')
    })

    it('passes unread_only param when set', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse([])
      )

      await notificationApi.getNotifications(20, true)

      const url = fetchSpy.mock.calls[0][0] as string
      expect(url).toContain('unread_only=true')
    })

    it('includes auth header', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse([])
      )

      await notificationApi.getNotifications()

      const headers = fetchSpy.mock.calls[0][1]?.headers as Record<string, string>
      expect(headers?.['Authorization']).toBe(`Bearer ${TOKEN}`)
    })
  })

  // -------------------------------------------------------------------------
  // getNotificationStats
  // -------------------------------------------------------------------------
  describe('getNotificationStats', () => {
    it('returns stats with unread count', async () => {
      const mockStats = { total: 10, unread: 4, by_type: { info: 6, warning: 4 } }
      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse(mockStats)
      )

      const result = await notificationApi.getNotificationStats()

      expect(result.total).toBe(10)
      expect(result.unread).toBe(4)
      expect(result.by_type).toEqual({ info: 6, warning: 4 })
    })
  })

  // -------------------------------------------------------------------------
  // markNotificationRead
  // -------------------------------------------------------------------------
  describe('markNotificationRead', () => {
    it('sends PATCH to /notifications/:id/read', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({ id: 5, is_read: true, title: 'Alert', message: '', notification_type: '', severity: '', created_at: '' })
      )

      const result = await notificationApi.markNotificationRead(5)

      expect(fetchSpy.mock.calls[0][0]).toContain('/notifications/5/read')
      expect(fetchSpy.mock.calls[0][1]?.method).toBe('PATCH')
      expect(result.is_read).toBe(true)
    })
  })

  // -------------------------------------------------------------------------
  // markAllNotificationsRead
  // -------------------------------------------------------------------------
  describe('markAllNotificationsRead', () => {
    it('sends POST to /notifications/mark-all-read', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({ message: 'All notifications marked as read' })
      )

      const result = await notificationApi.markAllNotificationsRead()

      expect(fetchSpy.mock.calls[0][0]).toContain('/notifications/mark-all-read')
      expect(fetchSpy.mock.calls[0][1]?.method).toBe('POST')
      expect(result.message).toContain('read')
    })
  })

  // -------------------------------------------------------------------------
  // deleteNotification
  // -------------------------------------------------------------------------
  describe('deleteNotification', () => {
    it('sends DELETE to /notifications/:id', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({})
      )

      await notificationApi.deleteNotification(3)

      expect(fetchSpy.mock.calls[0][1]?.method).toBe('DELETE')
      expect(fetchSpy.mock.calls[0][0]).toContain('/notifications/3')
    })
  })

  // -------------------------------------------------------------------------
  // getEmailPreferences
  // -------------------------------------------------------------------------
  describe('getEmailPreferences', () => {
    it('calls GET /notifications/emails', async () => {
      const mockPrefs = [
        { id: 1, user_id: 1, email: 'test@test.com', is_primary: true,
          is_verified: true, email_notifications_enabled: true,
          campaign_alerts_enabled: true, weekly_digest_enabled: false, created_at: '' }
      ]
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse(mockPrefs)
      )

      const result = await notificationApi.getEmailPreferences()

      expect(fetchSpy.mock.calls[0][0]).toContain('/notifications/emails')
      expect(result[0].email).toBe('test@test.com')
    })
  })

  // -------------------------------------------------------------------------
  // getCampaignAlerts
  // -------------------------------------------------------------------------
  describe('getCampaignAlerts', () => {
    it('calls GET /notifications/alerts', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse([])
      )

      await notificationApi.getCampaignAlerts()

      expect(fetchSpy.mock.calls[0][0]).toContain('/notifications/alerts')
    })

    it('passes active_only param', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse([])
      )

      await notificationApi.getCampaignAlerts(true)

      expect(fetchSpy.mock.calls[0][0]).toContain('active_only=true')
    })
  })

  // -------------------------------------------------------------------------
  // deleteCampaignAlert
  // -------------------------------------------------------------------------
  describe('deleteCampaignAlert', () => {
    it('sends DELETE to /notifications/alerts/:id', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({})
      )

      await notificationApi.deleteCampaignAlert(7)

      expect(fetchSpy.mock.calls[0][1]?.method).toBe('DELETE')
      expect(fetchSpy.mock.calls[0][0]).toContain('/notifications/alerts/7')
    })
  })
})
