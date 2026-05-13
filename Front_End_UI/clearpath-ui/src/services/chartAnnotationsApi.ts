/**
 * Phase 8 Track A2 — chart annotations API service.
 *
 * Mirrors `app/routes/chart_annotations_api.py`. Org-scoped — the server
 * derives the org from the JWT. Read is open to anyone in the org;
 * edit/delete are author-only.
 */
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'
import { authApi } from './authApi'

const API_BASE = API_URL


// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

/** The closed enum of annotation categories. Mirror of
 *  CHART_ANNOTATION_CATEGORIES in app/models/sqlalchemy_models.py. */
export type AnnotationCategory =
  | 'campaign_launch'
  | 'budget_change'
  | 'pause'
  | 'site_event'
  | 'client_change'
  | 'other'


export interface ChartAnnotation {
  id: number
  author_user_id: number
  /** Display name resolved server-side from User.full_name → first+last
   *  → email local-part → "User #<id>" fallback. Rendered directly in
   *  AnnotationPopover so the UI never shows the raw author id. */
  author_name: string
  label: string
  description: string | null
  /** ISO 8601 timestamp. */
  starts_at: string
  /** ISO 8601 timestamp; null = single-point annotation. */
  ends_at: string | null
  /** 'meta' | 'google' | 'ctm' | null (= cross-platform). */
  platform: string | null
  /** 'campaign' | 'account' | 'org' | null (= cross-entity). */
  entity_type: string | null
  entity_id: string | null
  category: AnnotationCategory
  created_at: string
  updated_at: string
}


export interface AnnotationCreatePayload {
  label: string
  description?: string | null
  starts_at: string
  ends_at?: string | null
  platform?: string | null
  entity_type?: string | null
  entity_id?: string | null
  category?: AnnotationCategory
}


export interface AnnotationUpdatePayload {
  label?: string
  description?: string | null
  starts_at?: string
  ends_at?: string | null
  platform?: string | null
  entity_type?: string | null
  entity_id?: string | null
  category?: AnnotationCategory
}


export interface AnnotationWindowQuery {
  /** ISO 8601 — chart's left edge. */
  start: string
  /** ISO 8601 — chart's right edge. */
  end: string
  /** Filter to one platform; null/undefined = all. */
  platform?: string | null
  /** Optional entity scope. When set, the server returns annotations
   *  matching that entity OR cross-entity (NULL entity_id), so org-wide
   *  events still surface on per-entity charts. */
  entity_type?: string | null
  entity_id?: string | null
}


// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function getAuthHeaders(): HeadersInit {
  // Use authApi.getToken() so SaaS users (whose JWT lives under
  // `'saas_token'`) also authenticate correctly. Reading `'auth_token'`
  // directly silently 401s for SaaS users.
  const token = authApi.getToken()
  return {
    'Content-Type': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  }
}


async function _json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = await res.json()
      detail = body?.detail || detail
    } catch {
      // body wasn't JSON; keep statusText
    }
    throw new Error(detail)
  }
  return (await res.json()) as T
}


// ---------------------------------------------------------------------------
// Routes
// ---------------------------------------------------------------------------

const chartAnnotationsApi = {
  async list(limit = 50): Promise<ChartAnnotation[]> {
    const params = new URLSearchParams({ limit: String(limit) })
    const res = await apiFetch(
      `${API_BASE}/api/chart-annotations?${params.toString()}`,
      { headers: getAuthHeaders() }
    )
    return _json<ChartAnnotation[]>(res)
  },

  /** Bulk fetch annotations whose [starts_at, ends_at] overlaps the
   *  chart's [start, end] window. Optionally further filtered by
   *  platform / entity. Used by ChartBlockView on render to populate
   *  the annotation overlay layer. */
  async listForWindow(query: AnnotationWindowQuery): Promise<ChartAnnotation[]> {
    const params = new URLSearchParams({
      start: query.start,
      end: query.end,
    })
    if (query.platform != null) params.set('platform', query.platform)
    if (query.entity_type != null) params.set('entity_type', query.entity_type)
    if (query.entity_id != null) params.set('entity_id', query.entity_id)
    const res = await apiFetch(
      `${API_BASE}/api/chart-annotations/for-window?${params.toString()}`,
      { headers: getAuthHeaders() }
    )
    return _json<ChartAnnotation[]>(res)
  },

  async get(id: number): Promise<ChartAnnotation> {
    const res = await apiFetch(`${API_BASE}/api/chart-annotations/${id}`, {
      headers: getAuthHeaders(),
    })
    return _json<ChartAnnotation>(res)
  },

  async create(body: AnnotationCreatePayload): Promise<ChartAnnotation> {
    const res = await apiFetch(`${API_BASE}/api/chart-annotations`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(body),
    })
    return _json<ChartAnnotation>(res)
  },

  async update(id: number, patch: AnnotationUpdatePayload): Promise<ChartAnnotation> {
    const res = await apiFetch(`${API_BASE}/api/chart-annotations/${id}`, {
      method: 'PATCH',
      headers: getAuthHeaders(),
      body: JSON.stringify(patch),
    })
    return _json<ChartAnnotation>(res)
  },

  async delete(id: number): Promise<void> {
    const res = await apiFetch(`${API_BASE}/api/chart-annotations/${id}`, {
      method: 'DELETE',
      headers: getAuthHeaders(),
    })
    if (!res.ok && res.status !== 204) {
      throw new Error(`Failed to delete annotation: ${res.statusText}`)
    }
  },
}

export default chartAnnotationsApi
