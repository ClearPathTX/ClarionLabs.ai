/**
 * Command Center API service.
 *
 * Three read-only endpoints powering the v2.3 Clarion-led dashboard hero:
 *   - state-of-business → ribbon chips + connections + console starters
 *                          + supplemental module_metrics
 *   - ads-insights      → latest Clarion ads insights + recommended actions
 *   - module-briefs     → today's per-module briefs (Meta/Google/CTM)
 *                          driving the launcher-card status dot + inline metric
 *
 * Removed in v2.2: `overnightBrief()` — the right-rail panel was dropped.
 * Removed in v2.1: `sinceLastLogin()` — the per-user delta strip was dropped.
 */

import { API_URL } from '../config'
import { apiFetch } from './apiFetch'
import { authApi } from './authApi'

const BASE_URL = `${API_URL}/command-center`

/** apiFetch doesn't attach the Bearer token automatically — every authed
 *  endpoint in this codebase pulls the token from authApi and adds the
 *  header itself. Mirror that pattern for command-center calls. */
function authedHeaders(): HeadersInit {
  const token = authApi.getToken()
  return token ? { Authorization: `Bearer ${token}` } : {}
}

/** Auth headers + an explicit X-Facility-Id when the caller wants to scope a
 *  single request to a specific facility (e.g. the in-Pulse facility filter)
 *  WITHOUT changing the global session selection. apiFetch only auto-attaches
 *  X-Facility-Id when the caller hasn't set it, so an explicit value wins.
 *  Pass null/undefined to fall back to the global selection. */
function _facilityHeaders(facilityOverride?: string | null): HeadersInit {
  const base = authedHeaders()
  if (!facilityOverride) return base
  return { ...base, 'X-Facility-Id': facilityOverride }
}

// ---------------------------------------------------------------------------
// Types — State of Business ribbon
// ---------------------------------------------------------------------------

export type ChipDeltaDir = 'up' | 'down' | 'flat'
export type ChipKind = 'currency' | 'count'
export type ChipState = 'ready' | 'disconnected'

/** Ready chip carries a value + delta. */
export interface ReadyChip {
  key: string
  label: string
  state: 'ready'
  kind: ChipKind
  unit: string
  value: number
  prior: number | null
  delta_pct: number | null
  delta_dir: ChipDeltaDir
  seed_question: string
}

/** Disconnected chip is a Connect prompt — no value, just a CTA. */
export interface DisconnectedChip {
  key: string
  label: string
  state: 'disconnected'
  source: string
  connect_prompt: string
  connect_path: string
}

export type Chip = ReadyChip | DisconnectedChip

export interface ConnectionMap {
  meta: boolean
  googleads: boolean
  salesforce: boolean
  ctm: boolean
}

/** Source attribution for a Console starter — small badge inside the chip
 *  telling the user *why* Clarion picked this question. Nullable when the
 *  starter row was generated before v2.2 added the column. */
export type ConsoleStarterSource =
  | 'META'
  | 'GOOGLE'
  | 'BRIEF'
  | 'PIPELINE'
  | 'OPS'

export interface ConsoleStarter {
  label: string
  prompt: string
  icon: string
  source?: ConsoleStarterSource | null
}

/** Headline metric shown inline on a launcher card (bottom-right, above
 *  the "Open →" footer). Same shape whether the metric comes from a
 *  module brief or from the supplemental state-of-business rollups. */
export interface HeadlineMetric {
  value: number
  prefix?: string | null   // "$", "%", or null
  suffix?: string | null   // unit suffix or null
  label: string            // short caption under the value, e.g. "CPM"
}

/** Active facility for a Command Center response (Epic 12 Phase 3.4).
 *  `null` means org-admin "all facilities" mode — the response is
 *  org-aggregate. When set, the frontend can display the facility's
 *  name in the hero greeting and other surfaces. */
export interface FacilityScope {
  id: string
  name: string
}

export interface StateOfBusinessResponse {
  computed_at: string
  window_days: number
  connections: ConnectionMap
  chips: Chip[]
  starters: ConsoleStarter[]
  /** Payload state. 'ready'/'warming' as before; 'scope_unsupported' means the
   *  active scope (e.g. "All my facilities") can't show aggregate metrics —
   *  render `scope_message` + the facility picker instead of chips. v2.4+. */
  state?: 'ready' | 'warming' | 'scope_unsupported'
  /** Human message to show when state === 'scope_unsupported'. */
  scope_message?: string
  /** Per-module supplemental metrics for launcher cards that don't get
   *  a daily Clarion brief (B.E.N., Sync Monitor, CRM). Keyed by module
   *  slug. v2.3+. Older API responses may omit this field. */
  module_metrics?: Record<string, HeadlineMetric>
  /** Active facility scope. Null in "all facilities" mode. Older API
   *  responses (pre-3.4) may omit this field — treat as null then. */
  facility_scope?: FacilityScope | null
}

// ---------------------------------------------------------------------------
// Types — Ads Insights & Recommendations
// ---------------------------------------------------------------------------

/** Severity bucket shared between insight cards (Ads Insights) and any
 *  future single-finding panels. Was previously co-located with the
 *  removed OvernightBriefResponse. */
export type BriefSeverity = 'info' | 'watch' | 'urgent'

/** Mirrors the synth_report_takeaways.insights JSONB shape. */
export interface AdsInsight {
  category: string             // e.g. "META · SPEND" or "Cost efficiency"
  title: string
  body: string
  severity: BriefSeverity      // shares the brief palette: info | watch | urgent
  /** Facility this insight is for (Today's Signal preview), or null. */
  facility?: FacilityScope | null
}

/** Mirrors the synth_report_takeaways.recommended_actions JSONB shape.
 *  Note: priority is stored as either an integer (1..N) or a string
 *  ("HIGH"/"MEDIUM"/"LOW") depending on the synth task's prompt cycle.
 *  The component normalizes both shapes. */
export interface AdsRecommendedAction {
  priority: number | string    // 1 = highest, OR "HIGH" | "MEDIUM" | "LOW"
  action: string               // verb-led action sentence
  impact: string               // expected impact
  timeline: string             // e.g. "This week", "Today"
  /** Facility this action is for (Today's Signal preview), or null. */
  facility?: FacilityScope | null
}

/** Hero report-type label. `merged` is used when we couldn't find a
 *  `combined` row and instead concatenated google_ads + meta_ads. */
export type AdsInsightsReportType =
  | 'combined'
  | 'merged'
  | 'google_ads'
  | 'meta_ads'
  | 'signal'    // top-N per-facility Pulse preview (items carry `facility`)

export interface AdsInsightsResponse {
  state: 'ready' | 'empty'
  report_type: AdsInsightsReportType | null
  generated_at: string | null
  period_start: string | null
  period_end: string | null
  model_used: string | null
  insights: AdsInsight[]
  recommended_actions: AdsRecommendedAction[]
  /** Row id of the underlying synth_report_takeaways record. Frontend
   *  passes this back to the analyst as `context_takeaway_id` so Clarion
   *  expands on the original takeaway instead of re-deriving. For merged
   *  reports this is the freshest source's id; per-platform ids live in
   *  `takeaway_ids`. Null in the empty state. */
  takeaway_id: number | null
  takeaway_ids: { google: number | null; meta: number | null }
  /** Active facility scope. synth_report_takeaways has no facility
   *  column today, so this is informational — the takeaway content is
   *  org-aggregate even when a facility is selected. The frontend uses
   *  it to render a "viewing facility: X" affordance, not to filter. */
  facility_scope?: FacilityScope | null
  /** The org's active facilities [{id,name}] for the facility filter
   *  (empty = org-level-only org → no pills). */
  facilities?: FacilityScope[]
}

// ---------------------------------------------------------------------------
// Types — Module Briefs (v2.3)
// ---------------------------------------------------------------------------

/** Module slugs that the daily brief task generates rows for. Drives the
 *  launcher-card status dot and inline metric on those cards. */
export type ModuleBriefSlug = 'meta' | 'googleads' | 'ctm'

/** One brief row, scoped to a module. `null` when no fresh brief exists
 *  for that module today (launcher card defaults to a green dot). */
export interface ModuleBrief {
  /** Row id of the underlying clarion_briefs record. Frontend passes this
   *  to the analyst as `context_brief_id` so Clarion can expand on the
   *  original brief instead of re-deriving from raw data. */
  id: number
  severity: BriefSeverity
  headline: string
  body: string
  seed_question: string
  related_module_path: string | null
  headline_metric: HeadlineMetric | null
  generated_at: string | null
  /** Module slug this brief is for (present on items in the `briefs[]`
   *  array; the per-module map keys already encode it). */
  module?: ModuleBriefSlug
  /** Facility this brief belongs to, or null for org-level/unattributed.
   *  Drives the per-item facility pill in the Pulse breakdown. */
  facility?: FacilityScope | null
}

/** Map keyed by module slug. Every key is always present; null = no brief.
 *  Phase 3.5 adds an optional `facility_scope` field that lives alongside
 *  the module keys — TypeScript's exact-record check tolerates the extra
 *  property because `Record<K, V>` allows wider types in practice. The
 *  caller reads it via type assertion or via the wider helper alias
 *  `ModuleBriefsPayload` below. */
export type ModuleBriefsResponse = Record<ModuleBriefSlug, ModuleBrief | null>

/** Wider alias that carries the response-level facility_scope. The runtime
 *  shape is the same dict the backend returns; this alias just exposes the
 *  extra field to TypeScript without breaking the existing
 *  `Record<ModuleBriefSlug, ModuleBrief | null>` consumers. */
export type ModuleBriefsPayload = ModuleBriefsResponse & {
  facility_scope?: FacilityScope | null
  /** Flat list of EVERY fresh brief, each tagged with its `facility`. The
   *  per-module map keys above keep the freshest-per-module brief for the
   *  launcher cards; this array drives the per-facility Pulse breakdown. */
  briefs?: ModuleBrief[]
  /** The org's active facilities [{id,name}] — populates the facility filter
   *  and signals whether the org is faceted (empty = org-level-only). */
  facilities?: FacilityScope[]
}

// ---------------------------------------------------------------------------
// Types — Live Anomalies (Pulse band)
// ---------------------------------------------------------------------------

/** Severity ladder shared with the bell-icon notifications row. */
export type AnomalySeverity = 'critical' | 'warning' | 'info'

/** One deduped anomaly row. Maps to `notifications.extra_data` written by
 *  app/workers/anomaly_detection_tasks.py. */
export interface LiveAnomaly {
  id: number
  severity: AnomalySeverity
  title: string
  message: string
  created_at: string | null
  platform: string | null
  metric: string | null
  metric_label: string | null
  entity: { type?: string; id?: string; name?: string | null } | null
  current_value: number | null
  baseline_mean: number | null
  z_score: number | null
  delta_pct: number | null
  band_before: string | null
  band_after: string | null
  confidence: number | null
  suggested_investigation: string | null
  seed_prompt: string | null
  /** Facility this anomaly fired for, or null for org-level/unattributed. */
  facility?: FacilityScope | null
}

export interface LiveAnomaliesResponse {
  anomalies: LiveAnomaly[]
  /** Active facility scope. Null in "all facilities" mode. When set,
   *  the anomalies list has been narrowed to entities (campaigns /
   *  accounts) inside the facility's scope. */
  facility_scope?: FacilityScope | null
  /** The org's active facilities [{id,name}] for the facility filter
   *  (empty = org-level-only org → no pills/filter). */
  facilities?: FacilityScope[]
}

// ---------------------------------------------------------------------------
// Service
// ---------------------------------------------------------------------------

class CommandCenterApiService {
  async stateOfBusiness(signal?: AbortSignal): Promise<StateOfBusinessResponse> {
    const res = await apiFetch(`${BASE_URL}/state-of-business`, {
      signal,
      headers: authedHeaders(),
    })
    if (!res.ok) {
      throw new Error(`state-of-business failed: ${res.status}`)
    }
    return res.json()
  }

  async adsInsights(signal?: AbortSignal): Promise<AdsInsightsResponse> {
    const res = await apiFetch(`${BASE_URL}/ads-insights`, {
      signal,
      headers: authedHeaders(),
    })
    if (!res.ok) {
      throw new Error(`ads-insights failed: ${res.status}`)
    }
    return res.json()
  }

  async moduleBriefs(
    signal?: AbortSignal,
    facilityOverride?: string | null,
  ): Promise<ModuleBriefsPayload> {
    const res = await apiFetch(`${BASE_URL}/module-briefs`, {
      signal,
      headers: _facilityHeaders(facilityOverride),
    })
    if (!res.ok) {
      throw new Error(`module-briefs failed: ${res.status}`)
    }
    return res.json()
  }

  async liveAnomalies(
    signal?: AbortSignal,
    facilityOverride?: string | null,
  ): Promise<LiveAnomaliesResponse> {
    const res = await apiFetch(`${BASE_URL}/anomalies`, {
      signal,
      headers: _facilityHeaders(facilityOverride),
    })
    if (!res.ok) {
      throw new Error(`anomalies failed: ${res.status}`)
    }
    return res.json()
  }
}

export const commandCenterApi = new CommandCenterApiService()
export default commandCenterApi
