/**
 * Admin modal — create one or more shifts in a single week.
 *
 * Pick the "Week of" anchor + which days of the week the shift runs on,
 * then the modal resolves each selected day to its actual date in that
 * week and creates one shift per resolved date. Single-day creation is
 * the default (today's weekday checked, one shift created); multi-day
 * (e.g. Wed/Thu/Fri) is one click per chip.
 */
import { useState, type FormEvent } from 'react'
import { Plus, Trash2, UserCircle2, X } from 'lucide-react'

import { useOrgMembers } from '../../hooks/useOrgMembers'
import { scheduleApi } from '../../services/scheduleApi'
import type {
  PickMode,
  ShiftCreateRequest,
  ShiftRead,
  SlotInput,
} from '../../types/schedule'

interface ShiftBuilderModalProps {
  isOpen: boolean
  onClose: () => void
  onCreated: (shift: ShiftRead) => void
  /** Default date for the new shift (typically today). */
  defaultDate?: string
}

/** Local extension of SlotInput that tracks who the admin chose for this row.
 *  Only relevant when pickMode === 'assigned'; in open_claim mode it's ignored. */
interface SlotBuilderRow extends SlotInput {
  assigned_user_id?: number | null
}

function toLocalISO(d: Date): string {
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

function todayISO(): string {
  return toLocalISO(new Date())
}

/** Monday of the week containing `iso` (YYYY-MM-DD), in local time. */
function mondayOfWeek(iso: string): string {
  const d = new Date(iso + 'T00:00:00')
  const dayIdx = d.getDay() // 0=Sun … 6=Sat
  const offset = (dayIdx + 6) % 7
  d.setDate(d.getDate() - offset)
  return toLocalISO(d)
}

function addDays(iso: string, n: number): string {
  const d = new Date(iso + 'T00:00:00')
  d.setDate(d.getDate() + n)
  return toLocalISO(d)
}

type Weekday = 0 | 1 | 2 | 3 | 4 | 5 | 6
const WEEKDAY_CHIPS: { idx: Weekday; short: string; full: string }[] = [
  { idx: 1, short: 'Mon', full: 'Monday' },
  { idx: 2, short: 'Tue', full: 'Tuesday' },
  { idx: 3, short: 'Wed', full: 'Wednesday' },
  { idx: 4, short: 'Thu', full: 'Thursday' },
  { idx: 5, short: 'Fri', full: 'Friday' },
  { idx: 6, short: 'Sat', full: 'Saturday' },
  { idx: 0, short: 'Sun', full: 'Sunday' },
]

const EMPTY_SLOT: SlotBuilderRow = { task_name: '', count: 1, notes: null, assigned_user_id: null }

export function ShiftBuilderModal({
  isOpen,
  onClose,
  onCreated,
  defaultDate,
}: ShiftBuilderModalProps) {
  const initialAnchor = defaultDate ?? todayISO()
  const initialWeekday = new Date(initialAnchor + 'T00:00:00').getDay() as Weekday

  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [weekAnchor, setWeekAnchor] = useState(initialAnchor)
  const [selectedWeekdays, setSelectedWeekdays] = useState<Set<Weekday>>(
    () => new Set([initialWeekday]),
  )
  // Number of consecutive weeks to repeat the selected weekdays across.
  // 1 = just this week (the historical behavior). Capped at 26 (half a
  // year) so a typo doesn't generate 10,000 shifts.
  const [repeatWeeks, setRepeatWeeks] = useState(1)
  const [startTime, setStartTime] = useState('08:00')
  const [endTime, setEndTime] = useState('12:00')
  const [pickMode, setPickMode] = useState<PickMode>('open_claim')
  const [slots, setSlots] = useState<SlotBuilderRow[]>([{ ...EMPTY_SLOT }])
  const [publishNow, setPublishNow] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Org members for the inline assign picker (only used when pickMode='assigned').
  const { members, loading: membersLoading, error: membersError } = useOrgMembers()

  if (!isOpen) return null

  /** Resolve selected weekdays to actual dates across the anchor's week
   *  and the next ``repeatWeeks - 1`` weeks. One date per (week, weekday). */
  function resolvedDates(): string[] {
    const firstMonday = mondayOfWeek(weekAnchor)
    const offsetForDay = (day: Weekday): number => (day === 0 ? 6 : day - 1)
    const weeks = Math.max(1, Math.min(26, Math.floor(repeatWeeks) || 1))
    const out: string[] = []
    for (let w = 0; w < weeks; w += 1) {
      for (const day of selectedWeekdays) {
        out.push(addDays(firstMonday, w * 7 + offsetForDay(day)))
      }
    }
    return Array.from(new Set(out)).sort()
  }

  function resetAndClose() {
    const anchor = defaultDate ?? todayISO()
    setName('')
    setDescription('')
    setWeekAnchor(anchor)
    setSelectedWeekdays(new Set([new Date(anchor + 'T00:00:00').getDay() as Weekday]))
    setRepeatWeeks(1)
    setStartTime('08:00')
    setEndTime('12:00')
    setPickMode('open_claim')
    setSlots([{ ...EMPTY_SLOT }])
    setPublishNow(false)
    setError(null)
    setSubmitting(false)
    onClose()
  }

  function toggleWeekday(day: Weekday) {
    setSelectedWeekdays((prev) => {
      const next = new Set(prev)
      if (next.has(day)) next.delete(day)
      else next.add(day)
      return next
    })
  }

  function updateSlot(index: number, patch: Partial<SlotBuilderRow>) {
    setSlots((prev) => prev.map((s, i) => (i === index ? { ...s, ...patch } : s)))
  }

  function addSlot() {
    setSlots((prev) => [...prev, { ...EMPTY_SLOT }])
  }

  function removeSlot(index: number) {
    setSlots((prev) => (prev.length > 1 ? prev.filter((_, i) => i !== index) : prev))
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    if (!name.trim()) {
      setError('Shift name is required')
      return
    }
    if (endTime <= startTime) {
      setError('End time must be after start time')
      return
    }
    if (selectedWeekdays.size === 0) {
      setError('Pick at least one day of the week')
      return
    }
    const cleaned = slots
      .map((s) => ({ ...s, task_name: s.task_name.trim() }))
      .filter((s) => s.task_name)
    if (cleaned.length === 0) {
      setError('Add at least one slot with a task name')
      return
    }

    if (pickMode === 'assigned') {
      const unassigned = cleaned.filter((s) => !s.assigned_user_id)
      if (unassigned.length > 0) {
        setError(
          `Pick a rep for every slot in admin-assigned mode (${unassigned.length} still unassigned).`,
        )
        return
      }
    }

    const dates = resolvedDates()
    if (dates.length === 0) {
      setError('Could not resolve any dates from the selected days')
      return
    }

    // The backend only accepts the public SlotInput shape — strip our local
    // assigned_user_id before sending. We'll apply assignments in a second
    // pass below using the slot IDs returned from the create call.
    const slotPayload = cleaned.map(({ task_name, count, notes }) => ({
      task_name,
      count,
      notes,
    }))

    try {
      setSubmitting(true)
      let lastShift: ShiftRead | null = null
      for (const date of dates) {
        const payload: ShiftCreateRequest = {
          name: name.trim(),
          description: description.trim() || null,
          shift_date: date,
          start_time: `${startTime}:00`,
          end_time: `${endTime}:00`,
          pick_mode: pickMode,
          slots: slotPayload,
        }
        let shift = await scheduleApi.createShift(payload)

        // In assigned mode, walk the materialized slots and assign each one
        // to the rep the admin picked. The backend creates `count` rows per
        // input row, all sharing the same task_name — we hand them out in
        // order so a single input row with count=3 hits 3 different reps
        // *iff* the admin added 3 separate input rows; otherwise the same
        // rep fills the N copies (count > 1 + one rep = bulk assignment).
        if (pickMode === 'assigned') {
          const byTask: Record<string, string[]> = {}
          for (const slot of shift.slots) {
            ;(byTask[slot.task_name] ||= []).push(slot.id)
          }
          for (const input of cleaned) {
            if (!input.assigned_user_id) continue
            const queue = byTask[input.task_name] || []
            for (let i = 0; i < input.count && queue.length > 0; i += 1) {
              const slotId = queue.shift()!
              await scheduleApi.assignSlot(slotId, { user_id: input.assigned_user_id })
            }
          }
        }

        if (publishNow) {
          shift = await scheduleApi.publishShift(shift.id)
        }
        lastShift = shift
      }
      if (lastShift) onCreated(lastShift)
      resetAndClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create shift')
      setSubmitting(false)
    }
  }

  const dates = resolvedDates()
  const hasPastDate = dates.some((d) => d < todayISO())
  const dateCount = dates.length

  return (
    <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
      <div className="bg-(--surface) rounded-lg border border-(--accent-line) shadow-2xl shadow-(--shadow-md) w-[90vw] max-w-2xl max-h-[90vh] flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between p-5 border-b border-(--hairline-2) bg-(--surface) shrink-0">
          <h2 className="text-lg font-semibold text-(--ink)">New shift</h2>
          <button
            type="button"
            onClick={resetAndClose}
            className="p-2 hover:bg-(--surface-3) rounded-lg transition-colors"
            aria-label="Close"
          >
            <X className="w-4 h-4 text-(--text-2)" />
          </button>
        </div>

        {/* Body */}
        <form onSubmit={handleSubmit} className="flex flex-col flex-1 overflow-hidden">
          <div className="p-5 space-y-5 overflow-y-auto">
            {error && (
              <div className="rounded-lg border border-red-300 bg-red-50 text-red-800 px-3 py-2 text-sm">
                {error}
              </div>
            )}

            <section className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline-2) space-y-3">
              <div>
                <label className="block text-xs font-medium text-(--text-2) mb-1">
                  Name *
                </label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Morning Intake"
                  className="w-full bg-(--surface) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50"
                  required
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-(--text-2) mb-1">
                  Description (optional)
                </label>
                <textarea
                  rows={2}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Front-desk coverage, special instructions, etc."
                  className="w-full bg-(--surface) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50 resize-none"
                />
              </div>
            </section>

            <section className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline-2)">
              <div className="flex items-center justify-between mb-3">
                <h3 className="text-sm font-semibold text-(--ink)">When</h3>
                {dateCount > 1 && (
                  <span className="text-[11px] text-(--text-3)">
                    {dateCount} shifts will be created
                  </span>
                )}
              </div>

              <div className="space-y-3">
                <div>
                  <label className="block text-xs font-medium text-(--text-2) mb-1">
                    Days of the week
                  </label>
                  <div className="flex flex-wrap gap-1.5">
                    {WEEKDAY_CHIPS.map(({ idx, short, full }) => {
                      const on = selectedWeekdays.has(idx)
                      return (
                        <button
                          key={idx}
                          type="button"
                          onClick={() => toggleWeekday(idx)}
                          title={full}
                          className={`px-2.5 py-1 text-xs font-semibold rounded-md border transition-colors ${
                            on
                              ? 'bg-(--accent-soft) text-(--accent) border-(--accent-line)'
                              : 'bg-(--surface) text-(--text-2) border-(--hairline-2) hover:bg-(--surface-3)'
                          }`}
                        >
                          {short}
                        </button>
                      )
                    })}
                  </div>
                </div>

                <div className="grid grid-cols-4 gap-3">
                  <div className="col-span-2">
                    <label className="block text-xs font-medium text-(--text-2) mb-1">
                      Week of
                    </label>
                    <input
                      type="date"
                      value={weekAnchor}
                      onChange={(e) => setWeekAnchor(e.target.value)}
                      className={`w-full bg-(--surface) border rounded-lg px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50 ${
                        hasPastDate ? 'border-amber-400' : 'border-(--hairline-2)'
                      }`}
                      required
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-(--text-2) mb-1">
                      Repeat for
                    </label>
                    <div className="flex items-center gap-1.5">
                      <input
                        type="number"
                        min={1}
                        max={26}
                        value={repeatWeeks}
                        onChange={(e) =>
                          setRepeatWeeks(
                            Math.max(1, Math.min(26, parseInt(e.target.value, 10) || 1)),
                          )
                        }
                        className="w-16 bg-(--surface) border border-(--hairline-2) rounded-lg px-2 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50"
                        required
                      />
                      <span className="text-xs text-(--text-2)">
                        wk{repeatWeeks === 1 ? '' : 's'}
                      </span>
                    </div>
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-(--text-2) mb-1">Start</label>
                    <input
                      type="time"
                      value={startTime}
                      onChange={(e) => setStartTime(e.target.value)}
                      className="w-full bg-(--surface) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50"
                      required
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-medium text-(--text-2) mb-1">End</label>
                  <input
                    type="time"
                    value={endTime}
                    onChange={(e) => setEndTime(e.target.value)}
                    className="w-32 bg-(--surface) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50"
                    required
                  />
                </div>

                {dateCount > 0 && (() => {
                  // Truncate long preview lists so a Mon-Fri × 26-week run
                  // (130 shifts) doesn't blow out the modal.
                  const fmt = (iso: string) =>
                    new Date(iso + 'T00:00:00').toLocaleDateString(undefined, {
                      weekday: 'short',
                      month: 'short',
                      day: 'numeric',
                    })
                  const PREVIEW_LIMIT = 6
                  const preview = dates.slice(0, PREVIEW_LIMIT).map(fmt).join(' · ')
                  const overflow = dates.length - PREVIEW_LIMIT
                  return (
                    <p className="text-[11px] text-(--text-3)">
                      Creates {dateCount} shift{dateCount === 1 ? '' : 's'}: {preview}
                      {overflow > 0 ? ` · +${overflow} more` : ''}
                    </p>
                  )
                })()}
                {hasPastDate && (
                  <p className="text-[11px] text-amber-600">
                    One or more dates land in the past — double-check the &ldquo;Week of&rdquo; date.
                  </p>
                )}
              </div>
            </section>

            <section className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline-2)">
              <h3 className="text-sm font-semibold text-(--ink) mb-3">How reps get on it</h3>
              <div className="flex gap-2">
                {(['open_claim', 'assigned'] as PickMode[]).map((mode) => (
                  <button
                    type="button"
                    key={mode}
                    onClick={() => setPickMode(mode)}
                    className={`flex-1 px-3 py-2 rounded-lg text-sm font-medium border transition-colors ${
                      pickMode === mode
                        ? 'bg-(--accent-soft) text-(--accent) border-(--accent-line)'
                        : 'bg-(--surface) text-(--text-2) border-(--hairline-2) hover:bg-(--surface-3)'
                    }`}
                  >
                    {mode === 'open_claim' ? 'Open claim' : 'Admin-assigned'}
                  </button>
                ))}
              </div>
              <p className="mt-2 text-xs text-(--text-3)">
                {pickMode === 'open_claim'
                  ? 'Any rep can claim an open slot until full.'
                  : 'You assign each slot to a specific rep.'}
              </p>
            </section>

            <section className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline-2)">
              <div className="flex items-center justify-between mb-3">
                <h3 className="text-sm font-semibold text-(--ink)">Slots</h3>
                <button
                  type="button"
                  onClick={addSlot}
                  className="flex items-center gap-1 px-2 py-1 text-xs font-medium text-(--accent) hover:bg-(--accent-soft) rounded-md"
                >
                  <Plus className="w-3 h-3" />
                  Add slot
                </button>
              </div>
              {pickMode === 'assigned' && membersError && (
                <div className="mb-2 rounded-md border border-yellow-300 bg-yellow-50 text-yellow-800 px-3 py-2 text-xs">
                  Couldn't load org members: {membersError}
                </div>
              )}
              <ul className="space-y-2">
                {slots.map((slot, i) => (
                  <li
                    key={i}
                    className="rounded-md border border-(--hairline-2) bg-(--surface) p-2"
                  >
                    <div className="flex items-end gap-2">
                      <div className="flex-1">
                        <label className="block text-xs font-medium text-(--text-2) mb-1">
                          Task
                        </label>
                        <input
                          type="text"
                          value={slot.task_name}
                          onChange={(e) => updateSlot(i, { task_name: e.target.value })}
                          placeholder="e.g. Intake desk"
                          className="w-full bg-(--surface-2) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50"
                        />
                      </div>
                      <div className="w-20">
                        <label className="block text-xs font-medium text-(--text-2) mb-1">
                          Count
                        </label>
                        <input
                          type="number"
                          min={1}
                          max={50}
                          value={slot.count}
                          onChange={(e) =>
                            updateSlot(i, { count: Math.max(1, parseInt(e.target.value, 10) || 1) })
                          }
                          className="w-full bg-(--surface-2) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50"
                        />
                      </div>
                      <button
                        type="button"
                        onClick={() => removeSlot(i)}
                        disabled={slots.length === 1}
                        className="p-2 text-(--text-3) hover:bg-(--surface-3) rounded-lg disabled:opacity-30 disabled:cursor-not-allowed"
                        aria-label="Remove slot"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                    {pickMode === 'assigned' && (
                      <div className="mt-2 flex items-center gap-2">
                        <UserCircle2 className="w-4 h-4 text-(--text-3)" />
                        <label className="text-xs font-medium text-(--text-2) shrink-0">
                          Assign to
                        </label>
                        <select
                          value={slot.assigned_user_id ?? ''}
                          onChange={(e) =>
                            updateSlot(i, {
                              assigned_user_id: e.target.value ? parseInt(e.target.value, 10) : null,
                            })
                          }
                          disabled={membersLoading}
                          className="flex-1 bg-(--surface-2) border border-(--hairline-2) rounded-md px-2 py-1.5 text-(--ink) text-xs focus:outline-none focus:ring-2 focus:ring-(--accent)/50 disabled:opacity-50"
                        >
                          <option value="">
                            {membersLoading ? 'Loading reps…' : '— pick a rep —'}
                          </option>
                          {members.map((m) => (
                            <option key={m.user_id} value={m.user_id}>
                              {m.name || m.email} · {m.role}
                            </option>
                          ))}
                        </select>
                        {slot.count > 1 && slot.assigned_user_id && (
                          <span className="text-[10px] text-(--text-3) italic">
                            ×{slot.count} same rep
                          </span>
                        )}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
              {pickMode === 'assigned' && (
                <p className="mt-2 text-[11px] text-(--text-3)">
                  Need different reps for the same task? Add another slot row instead of bumping the count.
                </p>
              )}
            </section>

            <label className="flex items-center gap-2 text-sm text-(--text-2)">
              <input
                type="checkbox"
                checked={publishNow}
                onChange={(e) => setPublishNow(e.target.checked)}
                className="rounded border-(--hairline-2) text-(--accent) focus:ring-(--accent)/50"
              />
              Publish immediately (notify reps now)
            </label>
          </div>

          {/* Footer */}
          <div className="flex justify-end gap-3 p-4 border-t border-(--hairline-2) bg-(--surface)">
            <button
              type="button"
              onClick={resetAndClose}
              disabled={submitting}
              className="px-4 py-2 text-sm font-medium text-(--text-2) hover:bg-(--surface-3) rounded-lg disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-2 text-sm font-medium bg-(--accent-soft) text-(--accent) border border-(--accent-line) rounded-lg hover:bg-(--accent-soft) disabled:opacity-50"
            >
              {submitting
                ? 'Saving…'
                : `${publishNow ? 'Save & publish' : 'Save draft'}${
                    dateCount > 1 ? ` (${dateCount})` : ''
                  }`}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

export default ShiftBuilderModal
