import { describe, it, expect, vi, beforeEach } from 'vitest'
import { crmApi } from '../crmApi'
import { mockFetchResponse } from '../../test/mocks'

const TOKEN = 'test-crm-token'

describe('CRMApiService', () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('auth_token', TOKEN)
    vi.restoreAllMocks()
  })

  // -------------------------------------------------------------------------
  // getLeads
  // -------------------------------------------------------------------------
  describe('getLeads', () => {
    it('calls GET /crm/leads with no filters', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({ leads: [], total: 0, page: 1, page_size: 25, total_pages: 0 })
      )

      const result = await crmApi.getLeads()

      expect(fetchSpy.mock.calls[0][0]).toContain('/crm/leads')
      expect(result.leads).toEqual([])
      expect(result.total).toBe(0)
    })

    it('passes filter params in query string', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({ leads: [], total: 0, page: 1, page_size: 25, total_pages: 0 })
      )

      await crmApi.getLeads({ search: 'john', status: 'active', page: 2 })

      const url = fetchSpy.mock.calls[0][0] as string
      expect(url).toContain('search=john')
      expect(url).toContain('status=active')
      expect(url).toContain('page=2')
    })

    it('includes auth header', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({ leads: [], total: 0, page: 1, page_size: 25, total_pages: 0 })
      )

      await crmApi.getLeads()

      const options = fetchSpy.mock.calls[0][1]
      expect((options?.headers as Record<string, string>)?.['Authorization']).toBe(`Bearer ${TOKEN}`)
    })
  })

  // -------------------------------------------------------------------------
  // getLeadById
  // -------------------------------------------------------------------------
  describe('getLeadById', () => {
    it('calls GET /crm/leads/:id', async () => {
      const mockLead = { id: 42, lead_id: 'abc-123', status: 'active' }
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse(mockLead)
      )

      const result = await crmApi.getLeadById(42)

      expect(fetchSpy.mock.calls[0][0]).toContain('/crm/leads/42')
      expect(result.id).toBe(42)
    })

    it('throws on 404', async () => {
      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({ detail: 'Lead not found' }, 404)
      )

      await expect(crmApi.getLeadById(999)).rejects.toThrow()
    })
  })

  // -------------------------------------------------------------------------
  // createLead
  // -------------------------------------------------------------------------
  describe('createLead', () => {
    it('sends POST with lead data', async () => {
      const newLead = { id: 1, lead_id: 'new-lead', status: 'new' }
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse(newLead, 201)
      )

      await crmApi.createLead({ contact_name: 'John Doe', contact_phone: '555-1234' } as any)

      const options = fetchSpy.mock.calls[0][1]
      expect(options?.method).toBe('POST')
      expect(fetchSpy.mock.calls[0][0]).toContain('/crm/leads')
      const body = JSON.parse(options?.body as string)
      expect(body.contact_name).toBe('John Doe')
    })

    it('throws on validation error', async () => {
      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({ detail: 'Phone number required' }, 422)
      )

      await expect(crmApi.createLead({} as any)).rejects.toThrow()
    })
  })

  // -------------------------------------------------------------------------
  // updateLeadStatus
  // -------------------------------------------------------------------------
  describe('updateLeadStatus', () => {
    it('sends PATCH with update data', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({ id: 1, status: 'closed' })
      )

      await crmApi.updateLeadStatus(1, { status: 'closed' } as any)

      const options = fetchSpy.mock.calls[0][1]
      expect(options?.method).toBe('PATCH')
      expect(fetchSpy.mock.calls[0][0]).toContain('/crm/leads/1')
    })
  })

  // -------------------------------------------------------------------------
  // deleteLead
  // -------------------------------------------------------------------------
  describe('deleteLead', () => {
    it('sends DELETE to /crm/leads/:id', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({})
      )

      await crmApi.deleteLead(5)

      expect(fetchSpy.mock.calls[0][1]?.method).toBe('DELETE')
      expect(fetchSpy.mock.calls[0][0]).toContain('/crm/leads/5')
    })
  })

  // -------------------------------------------------------------------------
  // bulkUpdate
  // -------------------------------------------------------------------------
  describe('bulkUpdate', () => {
    it('sends POST to /crm/leads/bulk-update', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({ updated_count: 3, errors: [] })
      )

      await crmApi.bulkUpdate({ lead_ids: [1, 2, 3], status: 'closed' } as any)

      expect(fetchSpy.mock.calls[0][0]).toContain('bulk-update')
      expect(fetchSpy.mock.calls[0][1]?.method).toBe('POST')
    })
  })

  // -------------------------------------------------------------------------
  // getAnalytics
  // -------------------------------------------------------------------------
  describe('getAnalytics', () => {
    it('calls GET /crm/analytics/overview', async () => {
      const mockAnalytics = {
        total_leads: 100,
        vob_rate: 0.45,
        admission_rate: 0.22,
        conversion_rate: 0.18,
      }
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse(mockAnalytics)
      )

      const result = await crmApi.getAnalytics()

      expect(fetchSpy.mock.calls[0][0]).toContain('/crm/analytics/overview')
      expect(result.total_leads).toBe(100)
    })

    it('passes date range params when provided', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({ total_leads: 50, vob_rate: 0.3, admission_rate: 0.1, conversion_rate: 0.1 })
      )

      await crmApi.getAnalytics('2026-01-01', '2026-01-31')

      const url = fetchSpy.mock.calls[0][0] as string
      expect(url).toContain('date_from=2026-01-01')
      expect(url).toContain('date_to=2026-01-31')
    })
  })

  // -------------------------------------------------------------------------
  // getLeadStatuses / getLeadSources
  // -------------------------------------------------------------------------
  describe('getLeadStatuses', () => {
    it('returns list of status strings', async () => {
      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse(['new', 'active', 'closed'])
      )

      const statuses = await crmApi.getLeadStatuses()

      expect(statuses).toEqual(['new', 'active', 'closed'])
    })
  })
})
