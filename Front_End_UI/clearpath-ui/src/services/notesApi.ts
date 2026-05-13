/**
 * Phase 7 Track A2 — inline notes API service.
 *
 * Mirrors `app/routes/notes_api.py`. Per-user-per-message — the server
 * derives the author from the JWT and rejects cross-user reads with 404.
 */
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'
import { authApi } from './authApi'

const API_BASE = API_URL


// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface MessageNote {
  id: number
  message_id: number
  author_user_id: number
  note_text: string
  created_at: string
  updated_at: string
}


export interface NoteSearchHit {
  id: number
  message_id: number
  conversation_id: number
  note_text: string
  rank: number
  created_at: string
  /** Postgres ts_headline-rendered snippet with `<mark>...</mark>` highlights. */
  snippet: string | null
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

const notesApi = {
  async listNotesForMessage(messageId: number): Promise<MessageNote[]> {
    const res = await apiFetch(
      `${API_BASE}/api/messages/${messageId}/notes`,
      { headers: getAuthHeaders() }
    )
    return _json<MessageNote[]>(res)
  },

  async createNote(messageId: number, noteText: string): Promise<MessageNote> {
    const res = await apiFetch(
      `${API_BASE}/api/messages/${messageId}/notes`,
      {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({ note_text: noteText }),
      }
    )
    return _json<MessageNote>(res)
  },

  async updateNote(noteId: number, noteText: string): Promise<MessageNote> {
    const res = await apiFetch(`${API_BASE}/api/notes/${noteId}`, {
      method: 'PATCH',
      headers: getAuthHeaders(),
      body: JSON.stringify({ note_text: noteText }),
    })
    return _json<MessageNote>(res)
  },

  async deleteNote(noteId: number): Promise<void> {
    const res = await apiFetch(`${API_BASE}/api/notes/${noteId}`, {
      method: 'DELETE',
      headers: getAuthHeaders(),
    })
    if (!res.ok && res.status !== 204) {
      throw new Error(`Failed to delete note: ${res.statusText}`)
    }
  },

  async searchNotes(opts: {
    q: string
    projectId?: number
    limit?: number
  }): Promise<NoteSearchHit[]> {
    const params = new URLSearchParams({ q: opts.q })
    if (opts.projectId != null) params.set('project_id', String(opts.projectId))
    if (opts.limit != null) params.set('limit', String(opts.limit))
    const res = await apiFetch(
      `${API_BASE}/api/notes/search?${params.toString()}`,
      { headers: getAuthHeaders() }
    )
    return _json<NoteSearchHit[]>(res)
  },
}

export default notesApi
