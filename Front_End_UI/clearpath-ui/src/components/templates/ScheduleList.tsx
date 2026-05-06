/**
 * ScheduleList — Phase 7 Track B2.
 *
 * Self-contained component imported by B1's TemplateDetail.tsx as
 * `<ScheduleList templateId={id} />`. Owns its own load + edit lifecycle:
 *
 *   - On mount and after every save/delete, reloads the template's
 *     schedules via templatesApi.listSchedules.
 *   - Renders one row per schedule with cadence label, next-fire time
 *     (formatted in the user's TZ — never UTC), enabled badge, last-run
 *     status pill, and edit + delete buttons.
 *   - "+ New schedule" toggles an inline ScheduleEditor below the list.
 *   - Edit on a row replaces that row with an inline ScheduleEditor.
 *   - Delete confirms via window.confirm; on accept calls
 *     templatesApi.deleteSchedule.
 *
 * Empty state: "No schedules yet — add one to run this template on a cadence."
 */
import { useCallback, useEffect, useState } from 'react'
import { Pencil, Plus, Trash2 } from 'lucide-react'
import templatesApi, {
  type Cadence,
  type TemplateRunStatus,
  type TemplateSchedule,
} from '../../services/templatesApi'
import { authApi as authService } from '../../services/authApi'
import { ScheduleEditor } from './ScheduleEditor'


interface ScheduleListProps {
  templateId: number
}

const WEEKDAY_LABELS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']


function resolveUserTz(): string {
  try {
    const user = authService.getUser()
    return user?.timezone || 'America/New_York'
  } catch {
    return 'America/New_York'
  }
}


/**
 * "Mon 8:00 AM (America/New_York)" — Intl-formatted in the user's TZ so
 * the user is never confused about UTC. Falls back to the raw ISO if
 * the browser can't parse it.
 */
function formatNextFire(iso: string, tz: string): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (!Number.isFinite(d.getTime())) return iso
  try {
    const fmt = new Intl.DateTimeFormat('en-US', {
      weekday: 'short',
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
      timeZone: tz,
    })
    return `${fmt.format(d)} (${tz})`
  } catch {
    return `${d.toLocaleString()} (${tz})`
  }
}


function cadenceLabel(s: TemplateSchedule): string {
  switch (s.cadence) {
    case 'daily':
      return 'Daily'
    case 'weekly': {
      const wd =
        s.weekday != null && s.weekday >= 0 && s.weekday < 7
          ? WEEKDAY_LABELS[s.weekday]
          : '?'
      return `Weekly · ${wd}`
    }
    case 'monthly':
      return `Monthly · day ${s.day_of_month ?? '?'}`
    case 'custom':
      return `Custom · ${s.cron_expr ?? ''}`
    default: {
      // Future-proof — TS exhaustiveness guard
      const _exhaustive: never = s.cadence as never
      return _exhaustive
    }
  }
}

function statusLabel(status: TemplateRunStatus | null): {
  text: string
  tone: 'good' | 'warn' | 'crit' | 'info' | 'mute'
} | null {
  if (!status) return null
  switch (status) {
    case 'succeeded':
      return { text: 'Succeeded', tone: 'good' }
    case 'failed':
      return { text: 'Failed', tone: 'crit' }
    case 'running':
      return { text: 'Running', tone: 'info' }
    case 'queued':
      return { text: 'Queued', tone: 'info' }
    case 'empty':
      return { text: 'Empty', tone: 'mute' }
    default:
      return null
  }
}

export function ScheduleList({ templateId }: ScheduleListProps) {
  const [schedules, setSchedules] = useState<TemplateSchedule[]>([])
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const userTz = resolveUserTz()

  const reload = useCallback(async () => {
    try {
      const rows = await templatesApi.listSchedules(templateId)
      setSchedules(rows)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load schedules.')
    } finally {
      setLoaded(true)
    }
  }, [templateId])

  useEffect(() => {
    void reload()
  }, [reload])

  const handleDelete = async (s: TemplateSchedule) => {
    const ok = window.confirm(
      `Delete this ${s.cadence} schedule? This cannot be undone.`,
    )
    if (!ok) return
    try {
      await templatesApi.deleteSchedule(s.id)
      setSchedules((prev) => prev.filter((row) => row.id !== s.id))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete schedule.')
    }
  }

  const handleSavedNew = (created: TemplateSchedule) => {
    setSchedules((prev) => [...prev, created])
    setCreating(false)
  }

  const handleSavedEdit = (updated: TemplateSchedule) => {
    setSchedules((prev) =>
      prev.map((row) => (row.id === updated.id ? updated : row)),
    )
    setEditingId(null)
  }

  return (
    <div className="cla-schedule-list" data-testid="schedule-list">
      <div className="cla-schedule-list-header">
        <span>Schedules</span>
        {!creating && editingId == null ? (
          <button
            type="button"
            className="cla-actbtn cla-actbtn-primary"
            onClick={() => setCreating(true)}
            data-testid="schedule-new"
          >
            <Plus size={12} /> New schedule
          </button>
        ) : null}
      </div>

      {error ? (
        <div
          role="alert"
          data-testid="schedule-list-error"
          className="cla-schedule-editor-error"
        >
          {error}
        </div>
      ) : null}

      {loaded && schedules.length === 0 && !creating ? (
        <div
          className="cla-anomalies-empty"
          data-testid="schedule-list-empty"
        >
          No schedules yet — add one to run this template on a cadence.
        </div>
      ) : null}

      <ul className="cla-schedule-list-rows" role="list">
        {schedules.map((s) =>
          editingId === s.id ? (
            <li
              key={s.id}
              className="cla-schedule-row"
              data-testid={`schedule-row-${s.id}`}
            >
              <ScheduleEditor
                mode="edit"
                templateId={templateId}
                initial={s}
                onCancel={() => setEditingId(null)}
                onSaved={handleSavedEdit}
              />
            </li>
          ) : (
            <li
              key={s.id}
              className="cla-schedule-row"
              data-testid={`schedule-row-${s.id}`}
            >
              <div className="cla-schedule-row-body">
                <div className="cla-schedule-row-cadence">
                  {cadenceLabel(s)}
                  {!s.enabled ? (
                    <span
                      className="cla-pill-status"
                      data-tone="mute"
                      style={{ marginLeft: 6 }}
                    >
                      Paused
                    </span>
                  ) : null}
                </div>
                <div className="cla-schedule-row-next">
                  Next: {formatNextFire(s.next_run_at, userTz)}
                </div>
                {statusLabel(s.last_run_status) ? (
                  <div className="cla-schedule-row-status">
                    <span
                      className="cla-pill-status"
                      data-tone={statusLabel(s.last_run_status)!.tone}
                    >
                      {statusLabel(s.last_run_status)!.text}
                    </span>
                  </div>
                ) : null}
              </div>
              <div className="cla-schedule-row-actions">
                <button
                  type="button"
                  className="cla-iconbtn"
                  onClick={() => setEditingId(s.id)}
                  aria-label={`Edit ${s.cadence} schedule`}
                  title="Edit"
                  data-testid={`schedule-edit-${s.id}`}
                >
                  <Pencil size={12} />
                </button>
                <button
                  type="button"
                  className="cla-iconbtn"
                  onClick={() => handleDelete(s)}
                  aria-label={`Delete ${s.cadence} schedule`}
                  title="Delete"
                  data-testid={`schedule-delete-${s.id}`}
                >
                  <Trash2 size={12} />
                </button>
              </div>
            </li>
          ),
        )}
      </ul>

      {creating ? (
        <ScheduleEditor
          mode="create"
          templateId={templateId}
          onCancel={() => setCreating(false)}
          onSaved={handleSavedNew}
        />
      ) : null}
    </div>
  )
}

export default ScheduleList

// Re-export `Cadence` so that callers in TemplateDetail don't need to
// import from two paths. Keeps the public surface tight.
export type { Cadence }
