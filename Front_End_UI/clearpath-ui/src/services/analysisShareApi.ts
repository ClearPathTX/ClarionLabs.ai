/**
 * Phase 10 Track A2 — analysis share-link API service.
 *
 * Mirrors `app/routes/analysis_share_api.py`. Two surfaces:
 *
 *   1. Authenticated CRUD on share links the current user owns
 *      (ShareAnalysisModal in Track B2 hits these).
 *   2. The public route `/api/shared/analysis/{token}` which the public
 *      `/shared/analysis/:token` page hits without an auth header — used
 *      by the SharedAnalysis page in Track B2.
 */
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'
import { authApi } from './authApi'

const API_BASE = API_URL


// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface AnalysisShareLink {
  id: number
  message_id: number
  conversation_id: number
  share_token: string
  created_by_user_id: number | null
  created_at: string
  expires_at: string | null
  revoked_at: string | null
  view_count: number
  last_viewed_at: string | null
}


export interface ShareLinkCreatePayload {
  /** Optional ISO 8601 expiry; null/omitted = never expires. */
  expires_at?: string | null
}


/** Public-route payload — the slice of `Message` the read-only renderer
 *  needs. Mirrors SharedAnalysisResponse in analysis_share_api.py. */
export interface SharedAnalysis {
  message_id: number
  role: string
  content: string
  data_summary: Record<string, unknown> | null
  recommendations: unknown[] | null
  methodology_callouts: unknown[] | null
  confidence_reasoning: Record<string, unknown> | null
  time_window: Record<string, unknown> | null
  created_at: string
  conversation_title: string
  project_name: string | null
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


/** Public-route helper — DOES NOT add an Authorization header. The route
 *  must be reachable from an incognito browser by definition. */
function getPublicHeaders(): HeadersInit {
  return { 'Content-Type': 'application/json' }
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

const analysisShareApi = {
  // ----- Authenticated CRUD -----

  async listShareLinksForMessage(messageId: number): Promise<AnalysisShareLink[]> {
    const res = await apiFetch(
      `${API_BASE}/api/messages/${messageId}/share-links`,
      { headers: getAuthHeaders() }
    )
    return _json<AnalysisShareLink[]>(res)
  },

  async createShareLink(
    messageId: number,
    body?: ShareLinkCreatePayload
  ): Promise<AnalysisShareLink> {
    const res = await apiFetch(
      `${API_BASE}/api/messages/${messageId}/share-links`,
      {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify(body ?? {}),
      }
    )
    return _json<AnalysisShareLink>(res)
  },

  async revokeShareLink(linkId: number): Promise<AnalysisShareLink> {
    const res = await apiFetch(
      `${API_BASE}/api/shared-links/${linkId}/revoke`,
      { method: 'PATCH', headers: getAuthHeaders() }
    )
    return _json<AnalysisShareLink>(res)
  },

  // ----- Public route — no auth -----

  /** Hits the public share-token endpoint. Throws on 404 (revoked /
   *  expired / not found / non-assistant). The SharedAnalysis page
   *  catches the throw and renders an "expired or revoked" empty state. */
  async getSharedAnalysis(token: string): Promise<SharedAnalysis> {
    const res = await apiFetch(
      `${API_BASE}/api/shared/analysis/${encodeURIComponent(token)}`,
      { headers: getPublicHeaders() }
    )
    return _json<SharedAnalysis>(res)
  },
}

export default analysisShareApi
