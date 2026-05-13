/**
 * Phase 7 Track A2 — Templates / Schedules / Runs API service.
 *
 * Mirrors the routes in `app/routes/templates_api.py`. Owner-scoped on the
 * server; the client never passes a user id — auth is via the JWT.
 */
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'
import { authApi } from './authApi'

const API_BASE = API_URL


// ---------------------------------------------------------------------------
// Types — keep in lockstep with the Pydantic models in templates_api.py
// ---------------------------------------------------------------------------

export type Cadence = 'daily' | 'weekly' | 'monthly' | 'custom'

export type TemplateRunStatus =
  | 'queued'
  | 'running'
  | 'succeeded'
  | 'failed'
  | 'empty'

export type DateRangePreset =
  | 'last_7_days'
  | 'last_14_days'
  | 'last_30_days'
  | 'this_month'
  | 'last_month'
  | 'this_quarter'
  | 'custom'


export interface TemplateParams {
  /** Whitelist of substitution-driving fields. Other keys ride along but
   *  are not interpreted by the worker. */
  date_range?: DateRangePreset
  [key: string]: unknown
}


export interface Template {
  id: number
  name: string
  description: string | null
  seed_message: string
  system_prompt_addendum: string | null
  default_params: TemplateParams
  frozen_block_kinds: string[] | null
  project_id: number | null
  source_conversation_id: number | null
  source_message_id: number | null
  created_at: string
  updated_at: string
  archived_at: string | null
}


export interface TemplateCreatePayload {
  name: string
  description?: string | null
  seed_message: string
  system_prompt_addendum?: string | null
  default_params?: TemplateParams
  frozen_block_kinds?: string[] | null
  project_id?: number | null
  source_conversation_id?: number | null
  source_message_id?: number | null
}


export interface TemplateUpdatePayload {
  name?: string
  description?: string | null
  seed_message?: string
  system_prompt_addendum?: string | null
  default_params?: TemplateParams
  frozen_block_kinds?: string[] | null
  project_id?: number | null
}


export interface TemplateSchedule {
  id: number
  template_id: number
  cadence: Cadence
  /** HH:MM:SS in the user's local TZ. Display via `<time>` elements with
   *  a `User.timezone` label so users never see UTC. */
  at_local_time: string
  weekday: number | null         // 0=Monday..6=Sunday
  day_of_month: number | null
  cron_expr: string | null
  delivery_channels: string[]
  enabled: boolean
  next_run_at: string
  last_run_at: string | null
  last_run_status: TemplateRunStatus | null
  created_at: string
  updated_at: string
}


export interface ScheduleCreatePayload {
  cadence: Cadence
  at_local_time: string
  weekday?: number | null
  day_of_month?: number | null
  cron_expr?: string | null
  delivery_channels?: string[]
  enabled?: boolean
}


export interface ScheduleUpdatePayload {
  cadence?: Cadence
  at_local_time?: string
  weekday?: number | null
  day_of_month?: number | null
  cron_expr?: string | null
  delivery_channels?: string[]
  enabled?: boolean
}


export interface TemplateRun {
  id: number
  template_id: number
  schedule_id: number | null
  scheduled_at: string
  started_at: string | null
  finished_at: string | null
  seed_question: string
  result_blocks: unknown[] | null
  result_text: string | null
  tool_call_log: unknown[] | null
  error_message: string | null
  status: TemplateRunStatus
  created_at: string
}


export interface SaveAsTemplateDraft {
  name: string
  seed_message: string
  detected_date_range: string | null
  source_conversation_id: number
  source_message_id: number
}


export interface RunNowResponse {
  run_id: number
  status: TemplateRunStatus
}


/** Per-template aggregate returned by `GET /api/templates/summary`. Powers
 *  the templates dashboard's stat chips without N round-trips. */
export interface TemplateSummary {
  template_id: number
  name: string
  description: string | null
  project_id: number | null
  schedule_count: number
  enabled_schedule_count: number
  next_run_at: string | null
  last_run: {
    id: number
    status: TemplateRunStatus
    scheduled_at: string
    finished_at: string | null
  } | null
  in_flight_count: number
  /** Newest-first, capped at 5. */
  last_5_statuses: TemplateRunStatus[]
}


// ---------------------------------------------------------------------------
// Auth header helper — same shape every other service in this folder uses
// ---------------------------------------------------------------------------

function getAuthHeaders(): HeadersInit {
  // Use authApi.getToken() instead of reading localStorage directly. The
  // raw `'auth_token'` key only holds the internal-user JWT; SaaS users'
  // tokens live under `'saas_token'`. authApi.getToken() picks the right
  // one based on the `is_saas_user` flag, so this works for both flows.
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
// Templates CRUD
// ---------------------------------------------------------------------------

const templatesApi = {
  async listTemplates(opts?: {
    projectId?: number
    includeArchived?: boolean
  }): Promise<Template[]> {
    const params = new URLSearchParams()
    if (opts?.projectId != null) params.set('project_id', String(opts.projectId))
    if (opts?.includeArchived) params.set('include_archived', 'true')
    const qs = params.toString()
    const url = qs ? `${API_BASE}/api/templates?${qs}` : `${API_BASE}/api/templates`
    const res = await apiFetch(url, { headers: getAuthHeaders() })
    return _json<Template[]>(res)
  },

  async getTemplate(id: number): Promise<Template> {
    const res = await apiFetch(`${API_BASE}/api/templates/${id}`, {
      headers: getAuthHeaders(),
    })
    return _json<Template>(res)
  },

  /** Dashboard aggregate. One call returns schedule counts, next-run, last
   *  run, in-flight counts, and the last 5 statuses for every non-archived
   *  template owned by the user. */
  async listTemplateSummary(opts?: { projectId?: number }): Promise<TemplateSummary[]> {
    const params = new URLSearchParams()
    if (opts?.projectId != null) params.set('project_id', String(opts.projectId))
    const qs = params.toString()
    const url = qs
      ? `${API_BASE}/api/templates/summary?${qs}`
      : `${API_BASE}/api/templates/summary`
    const res = await apiFetch(url, { headers: getAuthHeaders() })
    return _json<TemplateSummary[]>(res)
  },

  async createTemplate(body: TemplateCreatePayload): Promise<Template> {
    const res = await apiFetch(`${API_BASE}/api/templates`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(body),
    })
    return _json<Template>(res)
  },

  async updateTemplate(id: number, patch: TemplateUpdatePayload): Promise<Template> {
    const res = await apiFetch(`${API_BASE}/api/templates/${id}`, {
      method: 'PATCH',
      headers: getAuthHeaders(),
      body: JSON.stringify(patch),
    })
    return _json<Template>(res)
  },

  async archiveTemplate(id: number): Promise<void> {
    const res = await apiFetch(`${API_BASE}/api/templates/${id}`, {
      method: 'DELETE',
      headers: getAuthHeaders(),
    })
    if (!res.ok && res.status !== 204) {
      throw new Error(`Failed to archive template: ${res.statusText}`)
    }
  },

  // Run-now — returns the run id immediately; caller polls getTemplateRun.
  async runTemplateNow(id: number, overrideParams?: TemplateParams): Promise<RunNowResponse> {
    const res = await apiFetch(`${API_BASE}/api/templates/${id}/run-now`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify({ override_params: overrideParams }),
    })
    return _json<RunNowResponse>(res)
  },

  async saveConversationAsTemplate(conversationId: number): Promise<SaveAsTemplateDraft> {
    const res = await apiFetch(
      `${API_BASE}/api/conversations/${conversationId}/save-as-template`,
      { method: 'POST', headers: getAuthHeaders() }
    )
    return _json<SaveAsTemplateDraft>(res)
  },

  // Schedules
  async listSchedules(templateId: number): Promise<TemplateSchedule[]> {
    const res = await apiFetch(
      `${API_BASE}/api/templates/${templateId}/schedules`,
      { headers: getAuthHeaders() }
    )
    return _json<TemplateSchedule[]>(res)
  },

  async createSchedule(
    templateId: number,
    body: ScheduleCreatePayload
  ): Promise<TemplateSchedule> {
    const res = await apiFetch(
      `${API_BASE}/api/templates/${templateId}/schedules`,
      {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify(body),
      }
    )
    return _json<TemplateSchedule>(res)
  },

  async updateSchedule(
    scheduleId: number,
    patch: ScheduleUpdatePayload
  ): Promise<TemplateSchedule> {
    const res = await apiFetch(`${API_BASE}/api/template-schedules/${scheduleId}`, {
      method: 'PATCH',
      headers: getAuthHeaders(),
      body: JSON.stringify(patch),
    })
    return _json<TemplateSchedule>(res)
  },

  async deleteSchedule(scheduleId: number): Promise<void> {
    const res = await apiFetch(`${API_BASE}/api/template-schedules/${scheduleId}`, {
      method: 'DELETE',
      headers: getAuthHeaders(),
    })
    if (!res.ok && res.status !== 204) {
      throw new Error(`Failed to delete schedule: ${res.statusText}`)
    }
  },

  // Runs
  async listTemplateRuns(opts?: {
    templateId?: number
    limit?: number
  }): Promise<TemplateRun[]> {
    const params = new URLSearchParams()
    if (opts?.templateId != null) params.set('template_id', String(opts.templateId))
    if (opts?.limit != null) params.set('limit', String(opts.limit))
    const qs = params.toString()
    const url = qs
      ? `${API_BASE}/api/template-runs?${qs}`
      : `${API_BASE}/api/template-runs`
    const res = await apiFetch(url, { headers: getAuthHeaders() })
    return _json<TemplateRun[]>(res)
  },

  async getTemplateRun(runId: number): Promise<TemplateRun> {
    const res = await apiFetch(`${API_BASE}/api/template-runs/${runId}`, {
      headers: getAuthHeaders(),
    })
    return _json<TemplateRun>(res)
  },

  /** Phase 7 Track A3 — recurring-prompt detection. Returns prompts the
   *  user has asked >=3 times in the last 30d that aren't already
   *  covered by a template. Empty list means "no suggestions". */
  async getRecurringPrompts(): Promise<RecurringPrompt[]> {
    const res = await apiFetch(
      `${API_BASE}/analyst/recurring-prompts`,
      { headers: getAuthHeaders() },
    )
    return _json<RecurringPrompt[]>(res)
  },
}

export interface RecurringPrompt {
  representative_text: string
  occurrence_count: number
  last_asked: string
  /** Stable hash for sessionStorage dismissal tracking. */
  cluster_signature: string
}

export default templatesApi
