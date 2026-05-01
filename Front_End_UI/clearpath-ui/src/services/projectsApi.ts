/**
 * API client for Analyst V3 projects (folders) and pinned artifacts.
 *
 * Mirrors the endpoints in app/routes/projects_api.py.
 */
import { API_URL } from '../config'
import { authApi } from './authApi'
import { apiFetch } from './apiFetch'
import type { AnalystBlock } from '../types/analystBlocks'

export interface Project {
  id: number
  name: string
  color?: string | null
  icon?: string | null
  context_instructions?: string | null
  is_archived: boolean
  sort_order: number
  created_at: string
  updated_at?: string | null
  thread_count: number
  artifact_count: number
}

export interface ProjectCreate {
  name: string
  color?: string
  icon?: string
  context_instructions?: string
}

export interface ProjectUpdate {
  name?: string
  color?: string
  icon?: string
  context_instructions?: string
  is_archived?: boolean
  sort_order?: number
}

export interface PinnedArtifact {
  id: number
  project_id: number
  artifact_type: AnalystBlock['block_type']
  title: string
  subtitle?: string | null
  payload: unknown
  provenance?: unknown
  source_message_id?: number | null
  source_conversation_id?: number | null
  pinned_by_user_id?: number | null
  created_at: string
  updated_at?: string | null
}

export interface PinnedArtifactCreate {
  artifact_type: AnalystBlock['block_type']
  title: string
  subtitle?: string
  payload: unknown
  provenance?: unknown
  source_message_id?: number
  source_conversation_id?: number
}

class ProjectsApiService {
  private baseUrl: string

  constructor() {
    this.baseUrl = `${API_URL}/projects`
  }

  private authHeaders(): HeadersInit {
    const token = authApi.getToken()
    if (!token) throw new Error('Not authenticated.')
    return {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
    }
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const res = await apiFetch(`${this.baseUrl}${path}`, {
      ...init,
      headers: {
        ...this.authHeaders(),
        ...(init.headers || {}),
      },
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }))
      throw new Error(err.detail || `Request failed: ${res.status}`)
    }
    // DELETE endpoints return {"message": "..."}; keep generic and let caller cast.
    return (await res.json()) as T
  }

  // ---------- Projects ----------

  list(params?: { include_archived?: boolean }): Promise<Project[]> {
    const qs = params?.include_archived ? '?include_archived=true' : ''
    return this.request<Project[]>(`/${qs}`)
  }

  get(id: number): Promise<Project> {
    return this.request<Project>(`/${id}`)
  }

  create(body: ProjectCreate): Promise<Project> {
    return this.request<Project>('/', {
      method: 'POST',
      body: JSON.stringify(body),
    })
  }

  update(id: number, body: ProjectUpdate): Promise<Project> {
    return this.request<Project>(`/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    })
  }

  archive(id: number): Promise<{ message: string }> {
    return this.request<{ message: string }>(`/${id}`, { method: 'DELETE' })
  }

  // ---------- Pinned artifacts ----------

  listArtifacts(
    projectId: number,
    params?: { artifact_type?: AnalystBlock['block_type']; limit?: number }
  ): Promise<PinnedArtifact[]> {
    const search = new URLSearchParams()
    if (params?.artifact_type) search.set('artifact_type', params.artifact_type)
    if (params?.limit) search.set('limit', String(params.limit))
    const qs = search.toString() ? `?${search.toString()}` : ''
    return this.request<PinnedArtifact[]>(`/${projectId}/artifacts${qs}`)
  }

  pinArtifact(
    projectId: number,
    body: PinnedArtifactCreate
  ): Promise<PinnedArtifact> {
    return this.request<PinnedArtifact>(`/${projectId}/artifacts`, {
      method: 'POST',
      body: JSON.stringify(body),
    })
  }

  unpinArtifact(
    projectId: number,
    artifactId: number
  ): Promise<{ message: string }> {
    return this.request<{ message: string }>(`/${projectId}/artifacts/${artifactId}`, {
      method: 'DELETE',
    })
  }

  /** Re-run the tool that produced this artifact and update its payload.
   * Returns the updated artifact, or surfaces the backend's 409 detail if the
   * underlying tool no longer produces a matching block. */
  refreshArtifact(
    projectId: number,
    artifactId: number
  ): Promise<PinnedArtifact> {
    return this.request<PinnedArtifact>(
      `/${projectId}/artifacts/${artifactId}/refresh`,
      { method: 'POST' }
    )
  }
}

export const projectsApi = new ProjectsApiService()
export default ProjectsApiService
