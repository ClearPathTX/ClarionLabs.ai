/**
 * TypeScript types mirroring app/routes/schedule/schemas.py.
 * Keep field names in sync with the Pydantic models so JSON responses
 * deserialize without manual transforms.
 */

export type PickMode = 'open_claim' | 'assigned'
export type ShiftStatus = 'draft' | 'published' | 'cancelled'
export type SlotStatus = 'open' | 'claimed' | 'assigned' | 'released' | 'cancelled'

export interface SlotInput {
  task_name: string
  count: number
  notes?: string | null
}

/** Template-slot input. Mirrors `app.routes.schedule.schemas.TemplateSlotInput`.
 *  `assigned_user_id` is honored only when the parent template's pick_mode
 *  is `assigned` — expansion materializes the slot in status='assigned' with
 *  the rep pre-filled. */
export interface TemplateSlotInput extends SlotInput {
  assigned_user_id?: number | null
}

export interface SlotRead {
  id: string
  shift_id: string
  task_name: string
  assigned_user_id: number | null
  assigned_user_name: string | null
  status: SlotStatus
  claimed_at: string | null
  assigned_at: string | null
  notes: string | null
  /** Clock-in timestamp (ISO 8601) — null = not started. */
  clocked_in_at: string | null
  /** Clock-out timestamp — null = either not started or currently on the clock. */
  clocked_out_at: string | null
}

export interface ShiftCreateRequest {
  name: string
  description?: string | null
  /** YYYY-MM-DD */
  shift_date: string
  /** HH:MM:SS */
  start_time: string
  /** HH:MM:SS */
  end_time: string
  timezone?: string
  pick_mode?: PickMode
  slots: SlotInput[]
}

export interface ShiftRead {
  id: string
  template_id: string | null
  name: string
  description: string | null
  /** YYYY-MM-DD */
  shift_date: string
  /** HH:MM:SS */
  start_time: string
  /** HH:MM:SS */
  end_time: string
  timezone: string
  pick_mode: PickMode
  status: ShiftStatus
  published_at: string | null
  created_at: string
  slots: SlotRead[]
}

export interface ShiftListResponse {
  start: string
  end: string
  shifts: ShiftRead[]
}

export interface RepWeekResponse {
  start: string
  end: string
  shifts: ShiftRead[]
}

// ----------------------------------------------------------------------------
// Templates
// ----------------------------------------------------------------------------

export type TemplateStatus = 'active' | 'archived'

export interface TemplateSlotRead {
  id: string
  task_name: string
  count: number
  notes: string | null
  assigned_user_id: number | null
  assigned_user_name: string | null
}

export interface TemplateRead {
  id: string
  name: string
  description: string | null
  pick_mode: PickMode
  recurrence_rule: string
  start_date: string
  end_date: string | null
  start_time: string
  end_time: string
  timezone: string
  status: TemplateStatus
  created_at: string
  slots: TemplateSlotRead[]
}

export interface TemplateCreateRequest {
  name: string
  description?: string | null
  pick_mode?: PickMode
  recurrence_rule: string
  start_date: string
  end_date?: string | null
  start_time: string
  end_time: string
  timezone?: string
  slots: TemplateSlotInput[]
}

export type TemplateUpdateRequest = Partial<TemplateCreateRequest>

export interface TemplateExpandRequest {
  until: string
}

export interface TemplateExpandResponse {
  template_id: string
  generated_shifts: number
  skipped_existing: number
  horizon_end: string
}

export interface AssignSlotRequest {
  user_id: number
}

// ----------------------------------------------------------------------------
// Audit log
// ----------------------------------------------------------------------------

export interface ShiftEventLogEntry {
  id: string
  action: string
  actor_user_id: number | null
  actor_name: string | null
  slot_id: string | null
  payload: Record<string, unknown> | null
  created_at: string
}

export interface ShiftEventLogResponse {
  shift_id: string
  events: ShiftEventLogEntry[]
}

// ----------------------------------------------------------------------------
// Drop requests + weekly cap (Phase 5)
// ----------------------------------------------------------------------------

export type DropRequestStatus = 'pending' | 'approved' | 'denied' | 'cancelled'

export interface DropRequestRead {
  id: string
  slot_id: string
  shift_id: string
  shift_name: string
  shift_date: string
  task_name: string
  rep_user_id: number
  rep_name: string | null
  reason: string | null
  status: DropRequestStatus
  resolved_by_user_id: number | null
  resolved_at: string | null
  created_at: string
}

export interface DropRequestListResponse {
  pending_count: number
  requests: DropRequestRead[]
}

export interface DropRequestCreate {
  reason?: string | null
}

export interface RepWeekUsage {
  week_start: string
  week_end: string
  claims_used: number
  max_per_week: number
  has_pending_drop_request: boolean
}
