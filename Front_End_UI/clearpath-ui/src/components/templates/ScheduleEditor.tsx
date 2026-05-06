/**
 * ScheduleEditor — Phase 7 Track B2.
 *
 * Inline (non-modal) editor for a single TemplateSchedule. Used in two
 * contexts via ScheduleList:
 *
 *   - "+ New schedule" — `mode='create'`, posts to
 *     `templatesApi.createSchedule(templateId, body)`.
 *   - Edit existing — `mode='edit'`, patches via
 *     `templatesApi.updateSchedule(scheduleId, patch)`.
 *
 * Cadence-specific fields show/hide reactively. The HTML <input type="time">
 * yields "HH:MM" — the API expects "HH:MM:SS", so we append ":00" on
 * submit. The user's TZ label is rendered next to the time picker so
 * the user is never staring at an opaque UTC offset.
 *
 * "App" delivery is mandatory in v1 (the worker writes a Notification row
 * regardless). "Email" is shown as a disabled checkbox with the helper
 * "Coming soon" so the surface signals intent without being a no-op.
 */
import { useEffect, useMemo, useState } from 'react'
import templatesApi, {
  type Cadence,
  type ScheduleCreatePayload,
  type ScheduleUpdatePayload,
  type TemplateSchedule,
} from '../../services/templatesApi'
import { authApi as authService } from '../../services/authApi'

const WEEKDAYS = [
  { value: 0, label: 'Monday' },
  { value: 1, label: 'Tuesday' },
  { value: 2, label: 'Wednesday' },
  { value: 3, label: 'Thursday' },
  { value: 4, label: 'Friday' },
  { value: 5, label: 'Saturday' },
  { value: 6, label: 'Sunday' },
]

interface BaseProps {
  templateId: number
  onCancel: () => void
  onSaved: (schedule: TemplateSchedule) => void
}

interface CreateProps extends BaseProps {
  mode: 'create'
  initial?: never
}

interface EditProps extends BaseProps {
  mode: 'edit'
  initial: TemplateSchedule
}

export type ScheduleEditorProps = CreateProps | EditProps


/**
 * Read the user's timezone from the cached auth user. Falls back to
 * America/New_York — never UTC, since the user has explicitly told us
 * (via the brief) they want to think in their local time.
 */
function resolveUserTz(): string {
  try {
    const user = authService.getUser()
    return user?.timezone || 'America/New_York'
  } catch {
    return 'America/New_York'
  }
}


/**
 * Slice "HH:MM:SS" -> "HH:MM" for the <input type="time"> value field.
 * Returns "" on garbage so the field renders empty rather than NaN.
 */
function toInputTime(value: string | null | undefined): string {
  if (!value) return ''
  const m = /^(\d{2}):(\d{2})/.exec(value)
  if (!m) return ''
  return `${m[1]}:${m[2]}`
}


export function ScheduleEditor(props: ScheduleEditorProps) {
  const { mode, templateId, onCancel, onSaved } = props
  const initial = mode === 'edit' ? props.initial : undefined

  const [cadence, setCadence] = useState<Cadence>(initial?.cadence ?? 'daily')
  const [atTime, setAtTime] = useState<string>(toInputTime(initial?.at_local_time) || '08:00')
  const [weekday, setWeekday] = useState<number>(initial?.weekday ?? 0)
  const [dayOfMonth, setDayOfMonth] = useState<number>(initial?.day_of_month ?? 1)
  const [cronExpr, setCronExpr] = useState<string>(initial?.cron_expr ?? '0 8 * * 1-5')
  const [enabled, setEnabled] = useState<boolean>(initial?.enabled ?? true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Reset cadence-specific fields when cadence changes — keeps the form
  // honest about which fields are part of the submitted payload.
  useEffect(() => {
    setError(null)
  }, [cadence])

  const userTz = useMemo(() => resolveUserTz(), [])

  const buildPayload = (): ScheduleCreatePayload => {
    const body: ScheduleCreatePayload = {
      cadence,
      at_local_time: atTime ? `${atTime}:00` : '08:00:00',
      delivery_channels: ['app'],
      enabled,
    }
    if (cadence === 'weekly') {
      body.weekday = weekday
    } else if (cadence === 'monthly') {
      body.day_of_month = dayOfMonth
    } else if (cadence === 'custom') {
      body.cron_expr = cronExpr
    }
    return body
  }

  const validate = (): string | null => {
    if (!atTime) return 'Pick a time of day.'
    if (cadence === 'monthly') {
      if (dayOfMonth < 1 || dayOfMonth > 31) return 'Day of month must be between 1 and 31.'
    }
    if (cadence === 'custom') {
      if (!cronExpr.trim()) return 'Enter a cron expression.'
      const parts = cronExpr.trim().split(/\s+/)
      if (parts.length !== 5) return 'Cron expression must have exactly 5 fields.'
    }
    return null
  }

  const handleSubmit = async () => {
    const v = validate()
    if (v) {
      setError(v)
      return
    }
    setSaving(true)
    setError(null)
    try {
      let saved: TemplateSchedule
      if (mode === 'create') {
        saved = await templatesApi.createSchedule(templateId, buildPayload())
      } else {
        const patch: ScheduleUpdatePayload = buildPayload()
        saved = await templatesApi.updateSchedule(props.initial.id, patch)
      }
      onSaved(saved)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save schedule.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div
      className="cla-schedule-editor"
      data-testid="schedule-editor"
      data-mode={mode}
    >
      <div className="cla-schedule-editor-row">
        <div className="cla-schedule-editor-label">Cadence</div>
        <div
          className="cla-schedule-editor-cadence"
          role="radiogroup"
          aria-label="Cadence"
        >
          {([
            { value: 'daily' as const, label: 'Daily' },
            { value: 'weekly' as const, label: 'Weekly' },
            { value: 'monthly' as const, label: 'Monthly' },
            { value: 'custom' as const, label: 'Custom' },
          ]).map((c) => (
            <label key={c.value} className="cla-schedule-editor-radio">
              <input
                type="radio"
                name="cadence"
                value={c.value}
                checked={cadence === c.value}
                onChange={() => setCadence(c.value)}
              />
              <span>{c.label}</span>
            </label>
          ))}
        </div>
      </div>

      {cadence === 'weekly' ? (
        <div className="cla-schedule-editor-row">
          <label
            htmlFor="schedule-weekday"
            className="cla-schedule-editor-label"
          >
            Day of week
          </label>
          <select
            id="schedule-weekday"
            value={weekday}
            onChange={(e) => setWeekday(Number(e.target.value))}
            data-testid="schedule-weekday"
          >
            {WEEKDAYS.map((d) => (
              <option key={d.value} value={d.value}>
                {d.label}
              </option>
            ))}
          </select>
        </div>
      ) : null}

      {cadence === 'monthly' ? (
        <div className="cla-schedule-editor-row">
          <label
            htmlFor="schedule-day-of-month"
            className="cla-schedule-editor-label"
          >
            Day of month
          </label>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <input
              id="schedule-day-of-month"
              type="number"
              min={1}
              max={31}
              value={dayOfMonth}
              onChange={(e) => setDayOfMonth(Number(e.target.value))}
              data-testid="schedule-day-of-month"
            />
            <span className="cla-schedule-editor-helper">
              29-31 collapse to the last day of short months.
            </span>
          </div>
        </div>
      ) : null}

      {cadence === 'custom' ? (
        <div className="cla-schedule-editor-row">
          <label
            htmlFor="schedule-cron"
            className="cla-schedule-editor-label"
          >
            Cron expression
          </label>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <input
              id="schedule-cron"
              type="text"
              value={cronExpr}
              onChange={(e) => setCronExpr(e.target.value)}
              placeholder="0 8 * * 1-5"
              data-testid="schedule-cron"
              spellCheck={false}
              autoCapitalize="off"
              autoCorrect="off"
            />
            <span className="cla-schedule-editor-helper">
              5-field cron (m h dom mon dow). Time-of-day below is still
              required — the worker uses it as the dispatch anchor.
            </span>
          </div>
        </div>
      ) : null}

      <div className="cla-schedule-editor-row">
        <label
          htmlFor="schedule-time"
          className="cla-schedule-editor-label"
        >
          Time of day
        </label>
        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
          <input
            id="schedule-time"
            type="time"
            value={atTime}
            onChange={(e) => setAtTime(e.target.value)}
            data-testid="schedule-time"
          />
          <span
            className="cla-schedule-editor-tz"
            data-testid="schedule-tz"
          >
            ({userTz})
          </span>
        </div>
      </div>

      <div className="cla-schedule-editor-row">
        <div className="cla-schedule-editor-label">Delivery</div>
        <div
          className="cla-schedule-editor-channels"
          role="group"
          aria-label="Delivery channels"
        >
          <label className="cla-schedule-editor-channel">
            <input
              type="checkbox"
              checked
              disabled
              data-testid="schedule-channel-app"
            />
            <span>App</span>
          </label>
          <label className="cla-schedule-editor-channel cla-schedule-editor-channel--disabled">
            <input
              type="checkbox"
              checked={false}
              disabled
              data-testid="schedule-channel-email"
            />
            <span>
              Email <em>— Coming soon</em>
            </span>
          </label>
        </div>
      </div>

      <div className="cla-schedule-editor-row">
        <label className="cla-schedule-editor-label">Enabled</label>
        <label className="cla-schedule-editor-channel">
          <input
            type="checkbox"
            checked={enabled}
            onChange={(e) => setEnabled(e.target.checked)}
            data-testid="schedule-enabled"
          />
          <span>{enabled ? 'On' : 'Off'}</span>
        </label>
      </div>

      {error ? (
        <div
          role="alert"
          data-testid="schedule-error"
          className="cla-schedule-editor-error"
        >
          {error}
        </div>
      ) : null}

      <div className="cla-schedule-editor-actions">
        <button
          type="button"
          className="cla-actbtn"
          onClick={onCancel}
          disabled={saving}
        >
          Cancel
        </button>
        <button
          type="button"
          className="cla-actbtn cla-actbtn-primary"
          onClick={handleSubmit}
          disabled={saving}
          data-testid="schedule-save"
        >
          {saving ? 'Saving…' : mode === 'create' ? 'Create schedule' : 'Save changes'}
        </button>
      </div>
    </div>
  )
}

export default ScheduleEditor
