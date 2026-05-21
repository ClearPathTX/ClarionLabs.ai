/**
 * API client for the Schedule module.
 * Pattern matches src/services/crmApi.ts: thin class wrapper that uses
 * `apiFetch` for token injection and CSRF headers.
 */
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'
import type {
  AssignSlotRequest,
  DropRequestCreate,
  DropRequestListResponse,
  DropRequestRead,
  RepWeekResponse,
  RepWeekUsage,
  ShiftCreateRequest,
  ShiftEventLogResponse,
  ShiftListResponse,
  ShiftRead,
  SlotRead,
  TemplateCreateRequest,
  TemplateExpandRequest,
  TemplateExpandResponse,
  TemplateRead,
  TemplateUpdateRequest,
} from '../types/schedule'

class ScheduleApi {
  private baseUrl: string

  constructor() {
    this.baseUrl = `${API_URL}/schedule`
  }

  // -------------------------------------------------------------------------
  // Admin
  // -------------------------------------------------------------------------

  async createShift(payload: ShiftCreateRequest): Promise<ShiftRead> {
    const res = await apiFetch(`${this.baseUrl}/shifts`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    if (!res.ok) throw new Error(`Failed to create shift (${res.status})`)
    return res.json()
  }

  async listAdminShifts(start: string, end: string): Promise<ShiftListResponse> {
    const qs = new URLSearchParams({ start, end })
    const res = await apiFetch(`${this.baseUrl}/admin/shifts?${qs}`)
    if (!res.ok) throw new Error(`Failed to load admin shifts (${res.status})`)
    return res.json()
  }

  // -------------------------------------------------------------------------
  // Rep
  // -------------------------------------------------------------------------

  async getMyWeek(start: string, end: string): Promise<RepWeekResponse> {
    const qs = new URLSearchParams({ start, end })
    const res = await apiFetch(`${this.baseUrl}/me/week?${qs}`)
    if (!res.ok) throw new Error(`Failed to load week (${res.status})`)
    return res.json()
  }

  /**
   * Rep self-claims an open slot. Returns the updated slot on success.
   * Throws `Error` with a `.status` property set to the HTTP status, so
   * UI can distinguish 409 (already taken) from other failures.
   */
  async claimSlot(slotId: string): Promise<SlotRead> {
    const res = await apiFetch(`${this.baseUrl}/slots/${slotId}/claim`, {
      method: 'POST',
    })
    if (!res.ok) {
      const err = await this._extractError(res, 'Failed to claim slot')
      throw err
    }
    return res.json()
  }

  /**
   * Submit a drop request for a slot the rep currently owns. The slot
   * stays claimed until an admin approves the request. Phase 5 replaced
   * the old self-release path with this flow.
   */
  async requestDrop(slotId: string, payload: DropRequestCreate): Promise<DropRequestRead> {
    const res = await apiFetch(`${this.baseUrl}/slots/${slotId}/request-drop`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    if (!res.ok) {
      const err = await this._extractError(res, 'Failed to submit drop request')
      throw err
    }
    return res.json()
  }

  /** Rep clocks in on their slot. Backend enforces same-day + ownership. */
  async clockIn(slotId: string): Promise<SlotRead> {
    const res = await apiFetch(`${this.baseUrl}/slots/${slotId}/clock-in`, {
      method: 'POST',
    })
    if (!res.ok) {
      const err = await this._extractError(res, 'Failed to clock in')
      throw err
    }
    return res.json()
  }

  async clockOut(slotId: string): Promise<SlotRead> {
    const res = await apiFetch(`${this.baseUrl}/slots/${slotId}/clock-out`, {
      method: 'POST',
    })
    if (!res.ok) {
      const err = await this._extractError(res, 'Failed to clock out')
      throw err
    }
    return res.json()
  }

  async getMyWeekUsage(anchor: string): Promise<RepWeekUsage> {
    const qs = new URLSearchParams({ anchor })
    const res = await apiFetch(`${this.baseUrl}/me/week-usage?${qs}`)
    if (!res.ok) throw new Error(`Failed to load week usage (${res.status})`)
    return res.json()
  }

  // Admin-side drop request management
  async listDropRequests(status?: string): Promise<DropRequestListResponse> {
    const qs = status ? `?status=${encodeURIComponent(status)}` : ''
    const res = await apiFetch(`${this.baseUrl}/admin/drop-requests${qs}`)
    if (!res.ok) throw new Error(`Failed to load drop requests (${res.status})`)
    return res.json()
  }

  async approveDropRequest(requestId: string): Promise<DropRequestRead> {
    const res = await apiFetch(`${this.baseUrl}/admin/drop-requests/${requestId}/approve`, {
      method: 'POST',
    })
    if (!res.ok) throw new Error(`Failed to approve drop request (${res.status})`)
    return res.json()
  }

  async denyDropRequest(requestId: string): Promise<DropRequestRead> {
    const res = await apiFetch(`${this.baseUrl}/admin/drop-requests/${requestId}/deny`, {
      method: 'POST',
    })
    if (!res.ok) throw new Error(`Failed to deny drop request (${res.status})`)
    return res.json()
  }

  /** Build an Error with the HTTP status + a server-provided message. */
  private async _extractError(res: Response, fallback: string): Promise<Error & { status: number }> {
    let detail = ''
    try {
      const body = await res.json()
      detail = typeof body?.detail === 'string' ? body.detail : ''
    } catch {
      // body not JSON — fall back to the status line
    }
    const message = detail ? `${fallback}: ${detail}` : `${fallback} (${res.status})`
    const err = new Error(message) as Error & { status: number }
    err.status = res.status
    return err
  }

  // -------------------------------------------------------------------------
  // Publish / cancel
  // -------------------------------------------------------------------------

  async publishShift(shiftId: string): Promise<ShiftRead> {
    const res = await apiFetch(`${this.baseUrl}/shifts/${shiftId}/publish`, {
      method: 'POST',
    })
    if (!res.ok) throw new Error(`Failed to publish shift (${res.status})`)
    return res.json()
  }

  async cancelShift(shiftId: string): Promise<ShiftRead> {
    const res = await apiFetch(`${this.baseUrl}/shifts/${shiftId}/cancel`, {
      method: 'POST',
    })
    if (!res.ok) throw new Error(`Failed to cancel shift (${res.status})`)
    return res.json()
  }

  async getShiftEvents(shiftId: string): Promise<ShiftEventLogResponse> {
    const res = await apiFetch(`${this.baseUrl}/shifts/${shiftId}/events`)
    if (!res.ok) throw new Error(`Failed to load shift events (${res.status})`)
    return res.json()
  }

  // -------------------------------------------------------------------------
  // Slot assignment
  // -------------------------------------------------------------------------

  async assignSlot(slotId: string, payload: AssignSlotRequest): Promise<SlotRead> {
    const res = await apiFetch(`${this.baseUrl}/slots/${slotId}/assign`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    if (!res.ok) throw new Error(`Failed to assign slot (${res.status})`)
    return res.json()
  }

  async unassignSlot(slotId: string): Promise<SlotRead> {
    const res = await apiFetch(`${this.baseUrl}/slots/${slotId}/assign`, {
      method: 'DELETE',
    })
    if (!res.ok) throw new Error(`Failed to unassign slot (${res.status})`)
    return res.json()
  }

  // -------------------------------------------------------------------------
  // Templates
  // -------------------------------------------------------------------------

  async createTemplate(payload: TemplateCreateRequest): Promise<TemplateRead> {
    const res = await apiFetch(`${this.baseUrl}/templates`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    if (!res.ok) throw new Error(`Failed to create template (${res.status})`)
    return res.json()
  }

  async listTemplates(): Promise<TemplateRead[]> {
    const res = await apiFetch(`${this.baseUrl}/templates`)
    if (!res.ok) throw new Error(`Failed to load templates (${res.status})`)
    return res.json()
  }

  async getTemplate(templateId: string): Promise<TemplateRead> {
    const res = await apiFetch(`${this.baseUrl}/templates/${templateId}`)
    if (!res.ok) throw new Error(`Failed to load template (${res.status})`)
    return res.json()
  }

  async updateTemplate(
    templateId: string,
    payload: TemplateUpdateRequest,
  ): Promise<TemplateRead> {
    const res = await apiFetch(`${this.baseUrl}/templates/${templateId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    if (!res.ok) throw new Error(`Failed to update template (${res.status})`)
    return res.json()
  }

  async archiveTemplate(templateId: string): Promise<TemplateRead> {
    const res = await apiFetch(`${this.baseUrl}/templates/${templateId}/archive`, {
      method: 'POST',
    })
    if (!res.ok) throw new Error(`Failed to archive template (${res.status})`)
    return res.json()
  }

  async expandTemplate(
    templateId: string,
    payload: TemplateExpandRequest,
  ): Promise<TemplateExpandResponse> {
    const res = await apiFetch(`${this.baseUrl}/templates/${templateId}/expand`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    if (!res.ok) throw new Error(`Failed to expand template (${res.status})`)
    return res.json()
  }
}

export const scheduleApi = new ScheduleApi()
