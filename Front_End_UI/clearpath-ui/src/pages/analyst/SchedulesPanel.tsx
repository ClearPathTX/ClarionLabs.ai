/**
 * SchedulesPanel — Phase 7 Track B2.
 *
 * Per-template schedule manager. Lists existing schedules, lets the
 * user create/edit/delete them, and previews the next 3 fire times for
 * the custom-cron variant so they can sanity-check the expression
 * before saving.
 *
 * Cadence shapes:
 *   - daily   → at_local_time
 *   - weekly  → weekday + at_local_time
 *   - monthly → day_of_month + at_local_time
 *   - custom  → cron_expr (standard 5-field "M H DoM Mon DoW")
 *
 * Timezone:
 *   `at_local_time` is stored in the user's IANA tz (read from
 *   authApi.getUser().timezone). We send raw HH:MM strings; the
 *   backend pairs them with the tz to compute next_run_at in UTC.
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Clock,
  Plus,
  Trash2,
  Pause,
  Play,
  AlertCircle,
  Loader2,
} from 'lucide-react'
import templatesApi, {
  type Cadence,
  type TemplateSchedule,
  type ScheduleCreatePayload,
} from '../../services/templatesApi'
import { authApi } from '../../services/authApi'

export interface SchedulesPanelProps {
  templateId: number
}

const CADENCE_OPTIONS: ReadonlyArray<{ value: Cadence; label: string }> = [
  { value: 'daily',   label: 'Daily' },
  { value: 'weekly',  label: 'Weekly' },
  { value: 'monthly', label: 'Monthly' },
  { value: 'custom',  label: 'Custom (cron)' },
]

const WEEKDAY_LABELS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

/** Format an ISO timestamp using the user's timezone for display. */
function formatLocalDateTime(iso: string | null, tz: string): string {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString('en-US', {
      timeZone: tz,
      month: 'short',
      day:   'numeric',
      hour:   'numeric',
      minute: '2-digit',
    })
  } catch {
    return iso
  }
}

/** Format a HH:MM:SS at_local_time string as 12h with am/pm. */
function formatTime(hhmmss: string): string {
  const [hStr, mStr] = hhmmss.split(':')
  const h = Number(hStr)
  const m = Number(mStr)
  if (!Number.isFinite(h) || !Number.isFinite(m)) return hhmmss
  const period = h >= 12 ? 'pm' : 'am'
  const display = h % 12 === 0 ? 12 : h % 12
  const minStr = m === 0 ? '' : `:${String(m).padStart(2, '0')}`
  return `${display}${minStr}${period}`
}

/** Convert HH:MM (from a <input type="time">) to HH:MM:00 for the API. */
function toApiTime(hhmm: string): string {
  if (!hhmm) return '09:00:00'
  return hhmm.length === 5 ? `${hhmm}:00` : hhmm
}

/** Strip the seconds from HH:MM:SS so the <input type="time"> accepts it. */
function toInputTime(hhmmss: string): string {
  return hhmmss.slice(0, 5)
}

// ---------------------------------------------------------------------------
// Tiny 5-field cron next-N-runs calculator. Supports * | N | N,N | N-N | */N
// on minute / hour / day-of-month / month / day-of-week. No nicknames, no
// step ranges on day-of-week. Good enough to preview "next 3 runs" of any
// reasonable expression the user enters.
// ---------------------------------------------------------------------------

function parseCronField(
  field: string,
  min: number,
  max: number,
): number[] | null {
  if (field === '*') {
    const out: number[] = []
    for (let i = min; i <= max; i++) out.push(i)
    return out
  }
  const values = new Set<number>()
  for (const part of field.split(',')) {
    const stepMatch = part.match(/^(.+)\/(\d+)$/)
    let range = part
    let step = 1
    if (stepMatch) {
      range = stepMatch[1]
      step = Number(stepMatch[2])
      if (!Number.isFinite(step) || step < 1) return null
    }
    let lo: number
    let hi: number
    if (range === '*') {
      lo = min
      hi = max
    } else if (range.includes('-')) {
      const [aStr, bStr] = range.split('-')
      lo = Number(aStr)
      hi = Number(bStr)
    } else {
      lo = Number(range)
      hi = lo
    }
    if (!Number.isFinite(lo) || !Number.isFinite(hi)) return null
    if (lo < min || hi > max || lo > hi) return null
    for (let v = lo; v <= hi; v += step) values.add(v)
  }
  return Array.from(values).sort((a, b) => a - b)
}

/** Return the next N matching dates after `from`, or null if the cron
 *  expression is invalid. Stops after scanning 4 years (failsafe). */
function nextCronRuns(expr: string, from: Date, n: number): Date[] | null {
  const parts = expr.trim().split(/\s+/)
  if (parts.length !== 5) return null
  const minute = parseCronField(parts[0], 0, 59)
  const hour   = parseCronField(parts[1], 0, 23)
  const dom    = parseCronField(parts[2], 1, 31)
  const month  = parseCronField(parts[3], 1, 12)
  // Cron DoW is 0=Sun..6=Sat; we'll normalize at match time.
  const dow    = parseCronField(parts[4], 0, 6)
  if (!minute || !hour || !dom || !month || !dow) return null

  const results: Date[] = []
  const cursor = new Date(from.getTime() + 60_000) // start one minute after `from`
  cursor.setSeconds(0, 0)
  const stopAt = from.getTime() + 4 * 365 * 24 * 60 * 60 * 1000

  while (results.length < n && cursor.getTime() < stopAt) {
    const M = cursor.getMonth() + 1
    if (!month.includes(M)) {
      cursor.setMonth(cursor.getMonth() + 1)
      cursor.setDate(1)
      cursor.setHours(0, 0, 0, 0)
      continue
    }
    const D = cursor.getDate()
    const W = cursor.getDay() // 0=Sun..6=Sat — matches cron field
    const domStar = parts[2] === '*'
    const dowStar = parts[4] === '*'
    const domMatch = dom.includes(D)
    const dowMatch = dow.includes(W)
    // Standard cron semantics: when both DoM and DoW are constrained, a
    // match on EITHER counts. When one is `*`, only the other gates.
    const dayOk = domStar
      ? dowMatch
      : dowStar
        ? domMatch
        : (domMatch || dowMatch)
    if (!dayOk) {
      cursor.setDate(D + 1)
      cursor.setHours(0, 0, 0, 0)
      continue
    }
    const H = cursor.getHours()
    if (!hour.includes(H)) {
      cursor.setHours(H + 1, 0, 0, 0)
      continue
    }
    const Min = cursor.getMinutes()
    if (!minute.includes(Min)) {
      cursor.setMinutes(Min + 1, 0, 0)
      continue
    }
    results.push(new Date(cursor))
    cursor.setMinutes(cursor.getMinutes() + 1, 0, 0)
  }
  return results
}

// ---------------------------------------------------------------------------
// Form (inline; not a modal). Used for both create and edit modes.
// ---------------------------------------------------------------------------

interface ScheduleFormProps {
  initial?: TemplateSchedule
  onCancel: () => void
  onSubmit: (payload: ScheduleCreatePayload) => Promise<void>
  userTz: string
}

function ScheduleForm({ initial, onCancel, onSubmit, userTz }: ScheduleFormProps) {
  const [cadence, setCadence] = useState<Cadence>(initial?.cadence ?? 'weekly')
  const [time, setTime] = useState(
    initial ? toInputTime(initial.at_local_time) : '09:00',
  )
  const [weekday, setWeekday] = useState<number>(initial?.weekday ?? 0)
  const [dayOfMonth, setDayOfMonth] = useState<number>(
    initial?.day_of_month ?? 1,
  )
  const [cronExpr, setCronExpr] = useState<string>(
    initial?.cron_expr ?? '0 9 * * 1',
  )
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const previewRuns = useMemo(() => {
    if (cadence !== 'custom') return null
    const runs = nextCronRuns(cronExpr, new Date(), 3)
    return runs
  }, [cadence, cronExpr])

  const handleSubmit = async () => {
    setSubmitting(true)
    setError(null)
    try {
      const payload: ScheduleCreatePayload = {
        cadence,
        at_local_time: toApiTime(time),
        weekday: cadence === 'weekly' ? weekday : null,
        day_of_month: cadence === 'monthly' ? dayOfMonth : null,
        cron_expr: cadence === 'custom' ? cronExpr.trim() : null,
        enabled: true,
      }
      await onSubmit(payload)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save schedule.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="cla-tpl-sched-form">
      <div className="cla-tpl-sched-row">
        <label className="cla-tpl-sched-label">Cadence</label>
        <div className="cla-tpl-sched-cadence">
          {CADENCE_OPTIONS.map((opt) => (
            <button
              key={opt.value}
              type="button"
              className={
                'cla-tpl-sched-cadence-btn' +
                (cadence === opt.value ? ' is-active' : '')
              }
              onClick={() => setCadence(opt.value)}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {cadence !== 'custom' ? (
        <>
          <div className="cla-tpl-sched-row">
            <label className="cla-tpl-sched-label">At</label>
            <input
              type="time"
              value={time}
              onChange={(e) => setTime(e.target.value)}
              className="cla-tpl-sched-time"
            />
            <span className="cla-tpl-sched-tz">{userTz}</span>
          </div>

          {cadence === 'weekly' ? (
            <div className="cla-tpl-sched-row">
              <label className="cla-tpl-sched-label">Day</label>
              <div className="cla-tpl-sched-weekday">
                {WEEKDAY_LABELS.map((label, i) => (
                  <button
                    key={label}
                    type="button"
                    className={
                      'cla-tpl-sched-weekday-btn' +
                      (weekday === i ? ' is-active' : '')
                    }
                    onClick={() => setWeekday(i)}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>
          ) : null}

          {cadence === 'monthly' ? (
            <div className="cla-tpl-sched-row">
              <label className="cla-tpl-sched-label">Day of month</label>
              <input
                type="number"
                min={1}
                max={28}
                value={dayOfMonth}
                onChange={(e) => setDayOfMonth(Number(e.target.value))}
                className="cla-tpl-sched-dom"
              />
              <span className="cla-tpl-sched-hint">
                1–28 only, so it fires every month.
              </span>
            </div>
          ) : null}
        </>
      ) : (
        <>
          <div className="cla-tpl-sched-row">
            <label className="cla-tpl-sched-label">Cron expression</label>
            <input
              type="text"
              value={cronExpr}
              onChange={(e) => setCronExpr(e.target.value)}
              className="cla-tpl-sched-cron"
              placeholder="0 9 * * 1"
              spellCheck={false}
            />
            <span className="cla-tpl-sched-tz">{userTz}</span>
          </div>
          <div className="cla-tpl-sched-row">
            <label className="cla-tpl-sched-label">Next 3 runs</label>
            <div className="cla-tpl-sched-preview">
              {previewRuns == null ? (
                <span className="cla-tpl-sched-preview-err">
                  Invalid expression. Format: <code>M H DoM Mon DoW</code>
                </span>
              ) : previewRuns.length === 0 ? (
                <span className="cla-tpl-sched-preview-err">
                  Expression matches no upcoming times.
                </span>
              ) : (
                <ul className="cla-tpl-sched-preview-list">
                  {previewRuns.map((d, i) => (
                    <li key={i}>
                      {d.toLocaleString('en-US', {
                        timeZone: userTz,
                        weekday: 'short',
                        month: 'short',
                        day: 'numeric',
                        hour: 'numeric',
                        minute: '2-digit',
                      })}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </>
      )}

      {error ? (
        <div className="cla-tpl-sched-error" role="alert">
          <AlertCircle size={12} aria-hidden />
          <span>{error}</span>
        </div>
      ) : null}

      <div className="cla-tpl-sched-form-foot">
        <button
          type="button"
          className="cla-actbtn"
          onClick={onCancel}
          disabled={submitting}
        >
          Cancel
        </button>
        <button
          type="button"
          className="cla-actbtn cla-actbtn-primary"
          onClick={handleSubmit}
          disabled={
            submitting ||
            (cadence === 'custom' &&
              (previewRuns == null || previewRuns.length === 0))
          }
        >
          {submitting ? 'Saving…' : initial ? 'Save changes' : 'Create schedule'}
        </button>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Main panel
// ---------------------------------------------------------------------------

export function SchedulesPanel({ templateId }: SchedulesPanelProps) {
  const [schedules, setSchedules] = useState<TemplateSchedule[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)

  const userTz = useMemo(
    () =>
      authApi.getUser()?.timezone ??
      Intl.DateTimeFormat().resolvedOptions().timeZone ??
      'UTC',
    [],
  )

  const fetchSchedules = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const list = await templatesApi.listSchedules(templateId)
      setSchedules(list)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load schedules.')
    } finally {
      setLoading(false)
    }
  }, [templateId])

  useEffect(() => {
    void fetchSchedules()
  }, [fetchSchedules])

  const handleCreate = async (payload: ScheduleCreatePayload) => {
    await templatesApi.createSchedule(templateId, payload)
    setCreating(false)
    await fetchSchedules()
  }

  const handleUpdate = async (
    id: number,
    payload: ScheduleCreatePayload,
  ) => {
    await templatesApi.updateSchedule(id, payload)
    setEditingId(null)
    await fetchSchedules()
  }

  const handleToggle = async (s: TemplateSchedule) => {
    try {
      await templatesApi.updateSchedule(s.id, { enabled: !s.enabled })
      await fetchSchedules()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to toggle.')
    }
  }

  const handleDelete = async (id: number) => {
    if (!window.confirm('Delete this schedule? Future runs will stop.')) return
    try {
      await templatesApi.deleteSchedule(id)
      await fetchSchedules()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete.')
    }
  }

  return (
    <div className="cla-tpl-sched-panel">
      <div className="cla-tpl-sched-head">
        <div className="cla-tpl-sched-eyebrow">
          <Clock size={12} aria-hidden /> SCHEDULES
        </div>
        {!creating && editingId == null ? (
          <button
            type="button"
            className="cla-actbtn"
            onClick={() => setCreating(true)}
          >
            <Plus size={12} aria-hidden /> Add schedule
          </button>
        ) : null}
      </div>

      {error ? (
        <div className="cla-tpl-sched-error" role="alert">
          <AlertCircle size={12} aria-hidden />
          <span>{error}</span>
        </div>
      ) : null}

      {creating ? (
        <ScheduleForm
          onCancel={() => setCreating(false)}
          onSubmit={handleCreate}
          userTz={userTz}
        />
      ) : null}

      {loading ? (
        <div className="cla-tpl-sched-loading">
          <Loader2 size={12} className="cla-tpl-sched-spin" /> Loading schedules…
        </div>
      ) : schedules.length === 0 && !creating ? (
        <div className="cla-tpl-sched-empty">
          No schedules yet. Add one to run this template automatically.
        </div>
      ) : (
        <ul className="cla-tpl-sched-list">
          {schedules.map((s) => (
            <li
              key={s.id}
              className={
                'cla-tpl-sched-item' + (s.enabled ? '' : ' is-paused')
              }
            >
              {editingId === s.id ? (
                <ScheduleForm
                  initial={s}
                  onCancel={() => setEditingId(null)}
                  onSubmit={(p) => handleUpdate(s.id, p)}
                  userTz={userTz}
                />
              ) : (
                <>
                  <div className="cla-tpl-sched-item-main">
                    <div className="cla-tpl-sched-item-title">
                      {describeSchedule(s)}
                    </div>
                    <div className="cla-tpl-sched-item-meta">
                      {s.enabled ? (
                        <>
                          Next run{' '}
                          <strong>{formatLocalDateTime(s.next_run_at, userTz)}</strong>
                          {s.last_run_at ? (
                            <>
                              {' '}· Last run{' '}
                              {formatLocalDateTime(s.last_run_at, userTz)}{' '}
                              ({s.last_run_status ?? 'unknown'})
                            </>
                          ) : null}
                        </>
                      ) : (
                        <span className="cla-tpl-sched-paused-label">Paused</span>
                      )}
                    </div>
                  </div>
                  <div className="cla-tpl-sched-item-actions">
                    <button
                      type="button"
                      className="cla-iconbtn"
                      onClick={() => handleToggle(s)}
                      title={s.enabled ? 'Pause schedule' : 'Resume schedule'}
                      aria-label={s.enabled ? 'Pause schedule' : 'Resume schedule'}
                    >
                      {s.enabled ? <Pause size={12} /> : <Play size={12} />}
                    </button>
                    <button
                      type="button"
                      className="cla-iconbtn"
                      onClick={() => setEditingId(s.id)}
                      title="Edit schedule"
                      aria-label="Edit schedule"
                    >
                      <Clock size={12} />
                    </button>
                    <button
                      type="button"
                      className="cla-iconbtn cla-iconbtn-danger"
                      onClick={() => handleDelete(s.id)}
                      title="Delete schedule"
                      aria-label="Delete schedule"
                    >
                      <Trash2 size={12} />
                    </button>
                  </div>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/** One-line human description of a schedule, used as the list-item title. */
export function describeSchedule(s: TemplateSchedule): string {
  const t = formatTime(s.at_local_time)
  if (s.cadence === 'daily') return `Daily at ${t}`
  if (s.cadence === 'weekly') {
    const day = s.weekday != null ? WEEKDAY_LABELS[s.weekday] : '?'
    return `Weekly on ${day} at ${t}`
  }
  if (s.cadence === 'monthly') {
    return `Monthly on day ${s.day_of_month ?? '?'} at ${t}`
  }
  return `Custom: ${s.cron_expr ?? '?'}`
}

export default SchedulesPanel
