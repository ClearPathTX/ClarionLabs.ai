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

// ---------------------------------------------------------------------------
// Rotation engine — types
// ---------------------------------------------------------------------------

export type ShiftType = 'M' | 'E' | 'OFF'
export type RotationStatus = 'draft' | 'active' | 'archived'
export type Tier = 'anchor' | 'closer' | 'regular' | 'trainee'
export type PreferredShift = 'M' | 'E' | 'either'
export type RotationGroup = 'A' | 'B' | 'auto'

export interface ConstraintProfileBase {
  name: string
  is_default: boolean
  target_headcount: Record<string, Record<string, number>>
  priority_tiers: Record<string, string[]>
  require_2_consecutive_off: boolean
  forbid_e_to_m_turnaround: boolean
  require_director_daily: boolean
  forbid_directors_off_same_day: boolean
  max_shifts_per_week: number
  shift_hours: number
  tier1_anchor_days: string[]
  pair_new_hires_with_tier1: boolean
  allowed_off_patterns: string[]
}

export interface ConstraintProfileCreate extends ConstraintProfileBase {}

export interface ConstraintProfileUpdate {
  name?: string
  is_default?: boolean
  target_headcount?: Record<string, Record<string, number>>
  priority_tiers?: Record<string, string[]>
  require_2_consecutive_off?: boolean
  forbid_e_to_m_turnaround?: boolean
  require_director_daily?: boolean
  forbid_directors_off_same_day?: boolean
  max_shifts_per_week?: number
  shift_hours?: number
  tier1_anchor_days?: string[]
  pair_new_hires_with_tier1?: boolean
  allowed_off_patterns?: string[]
}

export interface ConstraintProfileRead extends ConstraintProfileBase {
  id: string
  organization_id: string
  created_at: string
  updated_at: string
}

export interface RepAttributeRead {
  id: string
  user_id: number
  user_name: string | null
  user_email: string | null
  organization_id: string
  tier: Tier
  is_director: boolean
  preferred_shift: PreferredShift
  eligible_shifts: string[]
  rotation_group: RotationGroup
  notes: string | null
}

export interface RepAttributeUpdate {
  tier?: Tier
  is_director?: boolean
  preferred_shift?: PreferredShift
  eligible_shifts?: string[]
  rotation_group?: RotationGroup
  notes?: string | null
}

export interface RotationSlotInput {
  week_index: number
  weekday: number
  user_id: number
  shift_type: ShiftType
}

export interface RotationSlotRead {
  id: string
  week_index: number
  weekday: number
  user_id: number
  shift_type: ShiftType
}

export interface RotationCreate {
  name: string
  description?: string | null
  period_weeks: number
  effective_start: string
  end_date?: string | null
  constraint_profile_id?: string | null
  constraint_overrides?: Record<string, unknown>
  morning_start?: string
  morning_end?: string
  evening_start?: string
  evening_end?: string
  timezone?: string
  pick_mode?: 'assigned' | 'open_claim'
}

export interface RotationUpdate {
  name?: string
  description?: string | null
  period_weeks?: number
  effective_start?: string
  end_date?: string | null
  constraint_profile_id?: string | null
  constraint_overrides?: Record<string, unknown>
  morning_start?: string
  morning_end?: string
  evening_start?: string
  evening_end?: string
  timezone?: string
  pick_mode?: 'assigned' | 'open_claim'
}

export interface RotationRead {
  id: string
  organization_id: string
  name: string
  description: string | null
  status: RotationStatus
  period_weeks: number
  effective_start: string
  end_date: string | null
  constraint_profile_id: string | null
  constraint_overrides: Record<string, unknown>
  morning_start: string
  morning_end: string
  evening_start: string
  evening_end: string
  timezone: string
  pick_mode: string
  activated_at: string | null
  created_at: string
  updated_at: string
}

export interface RotationDetail extends RotationRead {
  slots: RotationSlotRead[]
}

export interface RotationSlotsReplaceRequest {
  slots: RotationSlotInput[]
  expected_updated_at?: string | null
}

export interface ViolationRead {
  rule: string
  severity: 'error' | 'warning'
  message: string
  rep_id: number | null
  week_index: number | null
  weekday: number | null
}

export interface RepSummaryEntry {
  shifts: number
  hours: number
  shift_type: string
}

export interface ValidationResponse {
  is_valid: boolean
  errors: ViolationRead[]
  warnings: ViolationRead[]
  coverage: Record<string, Record<string, Record<string, number>>>
  rep_summaries: Record<string, Record<string, RepSummaryEntry>>
}

export interface AutoFillRequest {
  only_unassigned: boolean
}

export interface AutoFillResponse {
  proposed_slots: RotationSlotInput[]
  validation: ValidationResponse
}

export interface ActivateRotationRequest {
  horizon_weeks: number
}

export interface TemplateConflict {
  date: string
  shift_id: string
  template_id: string | null
  name: string
  start_time: string | null
}

export interface ActivateRotationResponse {
  rotation_id: string
  shifts_created: number
  slots_created: number
  horizon_end: string
  template_conflicts: TemplateConflict[]
}
