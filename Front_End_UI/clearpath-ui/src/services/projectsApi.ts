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

/** Auto-detected recurring topic for a project. Populated by the Track B
 *  nightly project_memory worker; the right-rail surfaces these so users can
 *  click into a topic they've revisited multiple times. */
export interface RecurringTopic {
  topic: string
  last_seen?: string | null
  mention_count: number
  thread_ids: number[]
}

/** One bucket per data source. Mirrors the backend's
 *  `_compute_data_source_health` rubric. */
export type DataSourceHealthStatus = 'connected' | 'stale' | 'disconnected'

/** The knowledge-panel composite payload — one fetch backs all three sections
 *  in the right rail. */
export interface KnowledgePanelData {
  pinned_artifacts: PinnedArtifact[]
  recurring_topics: RecurringTopic[]
  data_source_health: Record<string, DataSourceHealthStatus>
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

  // ---------- Knowledge panel composite ----------

  /** Single round-trip that backs the Analyst V3 right-rail KnowledgePanel:
   *  pinned artifacts, recurring topics from project_memory, and per-source
   *  connection health. The endpoint is defensive — recurring_topics is []
   *  when Track B's project_memory hasn't been generated yet. */
  getKnowledgePanel(projectId: number): Promise<KnowledgePanelData> {
    return this.request<KnowledgePanelData>(`/${projectId}/knowledge-panel`)
  }

  // ---------- Recurring-topic deep-link (Phase 5 Track C2) ----------

  /** Resolve the prior conversation in this project that's most
   *  semantically related to ``topic``. Used by the right-rail
   *  RecurringTopicsSection's "Open new thread" affordance — the
   *  returned ``thread_id`` then rides into a new thread URL as
   *  ``?context_thread_id=N&q=topic`` so the backend grounds the new
   *  conversation in what was already discussed. Returns
   *  ``{thread_id: null}`` when nothing clears the similarity floor;
   *  the caller falls back to the existing seed-composer behavior. */
  getBestThreadForTopic(
    projectId: number,
    topic: string
  ): Promise<{ thread_id: number | null }> {
    const encoded = encodeURIComponent(topic)
    return this.request<{ thread_id: number | null }>(
      `/${projectId}/recurring-topics/${encoded}/best-thread`
    )
  }
}

export const projectsApi = new ProjectsApiService()
export default ProjectsApiService
