/**
 * B Notes — floating user notepad API.
 *
 * Mirrors `app/routes/b_notes_api.py`. Per-user; the server derives
 * the author from the JWT and rejects cross-user reads with 404.
 */
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'
import { authApi } from './authApi'

const API_BASE = API_URL


export interface BNote {
  id: number
  title: string
  body: string
  created_at: string
  updated_at: string
}


function getAuthHeaders(): HeadersInit {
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


const bNotesApi = {
  async list(): Promise<BNote[]> {
    const res = await apiFetch(`${API_BASE}/api/b-notes`, {
      headers: getAuthHeaders(),
    })
    return _json<BNote[]>(res)
  },

  async create(input: { title?: string; body?: string }): Promise<BNote> {
    const res = await apiFetch(`${API_BASE}/api/b-notes`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(input),
    })
    return _json<BNote>(res)
  },

  async update(noteId: number, input: { title?: string; body?: string }): Promise<BNote> {
    const res = await apiFetch(`${API_BASE}/api/b-notes/${noteId}`, {
      method: 'PATCH',
      headers: getAuthHeaders(),
      body: JSON.stringify(input),
    })
    return _json<BNote>(res)
  },

  async remove(noteId: number): Promise<void> {
    const res = await apiFetch(`${API_BASE}/api/b-notes/${noteId}`, {
      method: 'DELETE',
      headers: getAuthHeaders(),
    })
    if (!res.ok && res.status !== 204) {
      throw new Error(`Failed to delete note: ${res.statusText}`)
    }
  },
}

export default bNotesApi
