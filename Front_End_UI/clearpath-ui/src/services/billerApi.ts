/**
 * Biller Portal API client.
 *
 * Wraps the subset of CRM endpoints that the biller portal uses. Keeping
 * these calls separate from `crmApi` makes the biller surface area explicit
 * and easier to audit when reasoning about what an external billing-company
 * staff member can actually hit.
 */
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'
import { authApi } from './authApi'

const BASE = `${API_URL}/crm`

// Backend uses HTTPBearer — apiFetch only ships cookies, so we have to
// attach the SaaS token explicitly. authApi.getToken() returns saas_token
// when is_saas_user='true', which the biller login sets.
function billerHeaders(): HeadersInit {
  const token = authApi.getToken()
  return token ? { Authorization: `Bearer ${token}` } : {}
}

export interface BillerStats {
  assigned_to_me: number
  available_to_claim: number
  awaiting_manager: number
  approved_this_week: number
  denied_this_week: number
}

export interface BillerVOBQueueItem {
  id: string
  lead_id: number
  lead_name: string | null
  lead_phone: string | null
  insurance_provider: string | null
  member_id: string | null
  status: string
  priority: string | null
  facility_name: string | null
  pulled_by_user_id: number | null
  pulled_at: string | null
  approved_at: string | null
  file_priority: string | null
  created_at: string
}

export interface BillerVOBQueueResponse {
  vobs: BillerVOBQueueItem[]
  total: number
  page: number
  page_size: number
}

export interface BillerQueueFilters {
  status?: string // comma-separated
  page?: number
  page_size?: number
  sort_by?: string
  sort_order?: 'asc' | 'desc'
}

export const billerApi = {
  /** Tile counts for the queue header. */
  async getStats(): Promise<BillerStats> {
    const res = await apiFetch(`${BASE}/vob-records/biller-stats`, { headers: billerHeaders() })
    if (!res.ok) throw new Error(`biller-stats failed: ${res.status}`)
    return res.json()
  },

  /**
   * VOB queue scoped to the biller (backend filters by
   * pulled_by_user_id = me OR pulled_by_user_id IS NULL).
   */
  async getQueue(filters: BillerQueueFilters = {}): Promise<BillerVOBQueueResponse> {
    const qs = new URLSearchParams()
    if (filters.status) qs.set('status', filters.status)
    if (filters.page) qs.set('page', String(filters.page))
    if (filters.page_size) qs.set('page_size', String(filters.page_size))
    if (filters.sort_by) qs.set('sort_by', filters.sort_by)
    if (filters.sort_order) qs.set('sort_order', filters.sort_order)
    const res = await apiFetch(`${BASE}/vob-queue?${qs.toString()}`, { headers: billerHeaders() })
    if (!res.ok) throw new Error(`vob-queue failed: ${res.status}`)
    return res.json()
  },
}
