/**
 * Admin modal — create a recurring shift template.
 *
 * Recurrence is exposed as a preset selector (Daily / Weekdays / Weekly /
 * Monthly) that serializes to an iCal RRULE string. The backend accepts
 * raw RRULE so the preset can grow later without an API change.
 *
 * Polished version: each section has an icon + supporting copy, the
 * recurrence panel surfaces a human-readable summary + the next five
 * occurrences, the slots section shows a weekly coverage tally, and
 * each slot row exposes an optional notes field (collapses by default).
 */
import { useMemo, useState, type FormEvent } from 'react'
import {
  CalendarDays,
  ChevronDown,
  Clock,
  FileText,
  Info,
  ListChecks,
  Plus,
  Repeat,
  StickyNote,
  Trash2,
  UserCircle2,
  Users,
  X,
} from 'lucide-react'

import { useOrgMembers } from '../../hooks/useOrgMembers'
import { scheduleApi } from '../../services/scheduleApi'
import type {
  PickMode,
  TemplateCreateRequest,
  TemplateRead,
  TemplateSlotInput,
} from '../../types/schedule'

interface TemplateBuilderModalProps {
  isOpen: boolean
  onClose: () => void
  onCreated: (template: TemplateRead) => void
}

type Preset = 'daily' | 'weekdays' | 'weekly' | 'monthly'
type Weekday = 'MO' | 'TU' | 'WE' | 'TH' | 'FR' | 'SA' | 'SU'

const WEEKDAYS: { code: Weekday; short: string; full: string; jsDay: number }[] = [
  { code: 'MO', short: 'Mon', full: 'Monday', jsDay: 1 },
  { code: 'TU', short: 'Tue', full: 'Tuesday', jsDay: 2 },
  { code: 'WE', short: 'Wed', full: 'Wednesday', jsDay: 3 },
  { code: 'TH', short: 'Thu', full: 'Thursday', jsDay: 4 },
  { code: 'FR', short: 'Fri', full: 'Friday', jsDay: 5 },
  { code: 'SA', short: 'Sat', full: 'Saturday', jsDay: 6 },
  { code: 'SU', short: 'Sun', full: 'Sunday', jsDay: 0 },
]

const EMPTY_SLOT: TemplateSlotInput = {
  task_name: '',
  count: 1,
  notes: null,
  assigned_user_id: null,
}

const PRESET_META: Record<Preset, { label: string; subtitle: string }> = {
  daily: { label: 'Daily', subtitle: 'Every single day' },
  weekdays: { label: 'Weekdays', subtitle: 'Monday through Friday' },
  weekly: { label: 'Weekly', subtitle: 'Specific days of the week' },
  monthly: { label: 'Monthly', subtitle: 'A fixed day each month' },
}

function buildRRule(preset: Preset, days: Weekday[], monthDay: number): string {
  switch (preset) {
    case 'daily':
      return 'FREQ=DAILY'
    case 'weekdays':
      return 'FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR'
    case 'weekly':
      return `FREQ=WEEKLY;BYDAY=${days.length ? days.join(',') : 'MO'}`
    case 'monthly':
      return `FREQ=MONTHLY;BYMONTHDAY=${monthDay}`
  }
}

function describeRecurrence(preset: Preset, days: Weekday[], monthDay: number): string {
  switch (preset) {
    case 'daily':
      return 'Repeats every day'
    case 'weekdays':
      return 'Repeats every weekday (Mon–Fri)'
    case 'weekly': {
      if (days.length === 0) return 'Pick at least one weekday to start'
      const names = WEEKDAYS.filter((w) => days.includes(w.code)).map((w) => w.short)
      if (names.length === 7) return 'Repeats every day'
      if (names.length === 1) return `Repeats every ${names[0]}`
      const last = names.pop()!
      return `Repeats every ${names.join(', ')} and ${last}`
    }
    case 'monthly': {
      const suffix = monthDayOrdinal(monthDay)
      return `Repeats on the ${monthDay}${suffix} of each month`
    }
  }
}

function monthDayOrdinal(n: number): string {
  if (n >= 11 && n <= 13) return 'th'
  const last = n % 10
  return last === 1 ? 'st' : last === 2 ? 'nd' : last === 3 ? 'rd' : 'th'
}

/** Compute the first ``count`` occurrences of the rule. Pure client-side
 *  echo of what the backend's RRULE expansion will generate — useful so
 *  the admin can sanity-check the pattern before saving. */
function previewOccurrences(
  preset: Preset,
  days: Weekday[],
  monthDay: number,
  startDate: string,
  endDate: string,
  count: number,
): Date[] {
  if (!startDate) return []
  const start = new Date(startDate + 'T00:00:00')
  const end = endDate ? new Date(endDate + 'T23:59:59') : null
  const out: Date[] = []
  // Cap the scan so a sparse pattern (e.g. monthly on the 31st) doesn't
  // loop forever — 18 months covers the slowest realistic pattern.
  const horizon = new Date(start)
  horizon.setDate(horizon.getDate() + 18 * 31)

  const targetDays = preset === 'weekdays'
    ? new Set([1, 2, 3, 4, 5])
    : preset === 'weekly'
      ? new Set(WEEKDAYS.filter((w) => days.includes(w.code)).map((w) => w.jsDay))
      : null

  for (let d = new Date(start); d <= horizon && out.length < count; d.setDate(d.getDate() + 1)) {
    if (end && d > end) break
    let match = false
    if (preset === 'daily') match = true
    else if (preset === 'weekdays' || preset === 'weekly') match = targetDays!.has(d.getDay())
    else if (preset === 'monthly') match = d.getDate() === monthDay
    if (match) out.push(new Date(d))
  }
  return out
}

function todayISO(): string {
  return new Date().toISOString().slice(0, 10)
}

function fmtPreviewDate(d: Date): string {
  return d.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })
}

function hoursBetween(startTime: string, endTime: string): number {
  const [sh, sm] = startTime.split(':').map(Number)
  const [eh, em] = endTime.split(':').map(Number)
  return Math.max(0, (eh + em / 60) - (sh + sm / 60))
}

export function TemplateBuilderModal({
  isOpen,
  onClose,
  onCreated,
}: TemplateBuilderModalProps) {
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [pickMode, setPickMode] = useState<PickMode>('open_claim')
  const [startDate, setStartDate] = useState(todayISO())
  const [endDate, setEndDate] = useState('')
  const [startTime, setStartTime] = useState('08:00')
  const [endTime, setEndTime] = useState('12:00')
  const [preset, setPreset] = useState<Preset>('weekly')
  const [days, setDays] = useState<Weekday[]>(['MO', 'WE', 'FR'])
  const [monthDay, setMonthDay] = useState(1)
  const [slots, setSlots] = useState<TemplateSlotInput[]>([{ ...EMPTY_SLOT }])
  const [openNotes, setOpenNotes] = useState<Set<number>>(new Set())
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Org members for inline assignment when pickMode === 'assigned'.
  const { members, loading: membersLoading, error: membersError } = useOrgMembers()

  const rrule = useMemo(() => buildRRule(preset, days, monthDay), [preset, days, monthDay])
  const ruleSummary = useMemo(
    () => describeRecurrence(preset, days, monthDay),
    [preset, days, monthDay],
  )
  const upcoming = useMemo(
    () => previewOccurrences(preset, days, monthDay, startDate, endDate, 5),
    [preset, days, monthDay, startDate, endDate],
  )

  const slotsPerInstance = useMemo(
    () => slots.reduce((s, slot) => s + (slot.task_name.trim() ? slot.count : 0), 0),
    [slots],
  )
  const shiftHours = useMemo(() => hoursBetween(startTime, endTime), [startTime, endTime])

  if (!isOpen) return null

  function resetAndClose() {
    setName('')
    setDescription('')
    setPickMode('open_claim')
    setStartDate(todayISO())
    setEndDate('')
    setStartTime('08:00')
    setEndTime('12:00')
    setPreset('weekly')
    setDays(['MO', 'WE', 'FR'])
    setMonthDay(1)
    setSlots([{ ...EMPTY_SLOT }])
    setOpenNotes(new Set())
    setSubmitting(false)
    setError(null)
    onClose()
  }

  function toggleDay(day: Weekday) {
    setDays((prev) => (prev.includes(day) ? prev.filter((d) => d !== day) : [...prev, day]))
  }

  function updateSlot(i: number, patch: Partial<TemplateSlotInput>) {
    setSlots((prev) => prev.map((s, idx) => (idx === i ? { ...s, ...patch } : s)))
  }

  function toggleNotes(i: number) {
    setOpenNotes((prev) => {
      const next = new Set(prev)
      if (next.has(i)) next.delete(i)
      else next.add(i)
      return next
    })
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    if (!name.trim()) {
      setError('Template name is required')
      return
    }
    if (endTime <= startTime) {
      setError('End time must be after start time')
      return
    }
    if (preset === 'weekly' && days.length === 0) {
      setError('Pick at least one weekday')
      return
    }
    const cleaned = slots
      .map((s) => ({
        ...s,
        task_name: s.task_name.trim(),
        notes: s.notes && s.notes.trim() ? s.notes.trim() : null,
        // In open_claim mode any picker selection is ignored — strip it so
        // the backend can't accidentally persist a stale value.
        assigned_user_id: pickMode === 'assigned' ? s.assigned_user_id ?? null : null,
      }))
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

    const payload: TemplateCreateRequest = {
      name: name.trim(),
      description: description.trim() || null,
      pick_mode: pickMode,
      recurrence_rule: rrule,
      start_date: startDate,
      end_date: endDate || null,
      start_time: `${startTime}:00`,
      end_time: `${endTime}:00`,
      slots: cleaned,
    }

    try {
      setSubmitting(true)
      const created = await scheduleApi.createTemplate(payload)
      onCreated(created)
      resetAndClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create template')
      setSubmitting(false)
    }
  }

  return (
    <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
      <div className="bg-(--surface) rounded-xl border border-(--accent-line) shadow-2xl shadow-(--shadow-md) w-[90vw] max-w-2xl max-h-[92vh] flex flex-col overflow-hidden">
        {/* Header */}
        <div className="flex items-start justify-between p-5 border-b border-(--hairline-2) bg-(--surface) shrink-0">
          <div className="flex items-start gap-3">
            <div className="w-10 h-10 rounded-lg bg-(--accent-soft) border border-(--accent-line) flex items-center justify-center shrink-0">
              <Repeat className="w-5 h-5 text-(--accent)" />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-(--ink)">New shift template</h2>
              <p className="text-xs text-(--text-2) mt-0.5">
                Define a pattern once — each cycle auto-generates draft shifts for review.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={resetAndClose}
            className="p-2 hover:bg-(--surface-3) rounded-lg transition-colors"
            aria-label="Close"
          >
            <X className="w-4 h-4 text-(--text-2)" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="flex flex-col flex-1 overflow-hidden">
          <div className="p-5 space-y-5 overflow-y-auto">
            {error && (
              <div className="rounded-lg border border-red-300 bg-red-50 text-red-800 px-3 py-2 text-sm">
                {error}
              </div>
            )}

            {/* Basics */}
            <section className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline-2) space-y-3">
              <div className="flex items-center gap-2">
                <FileText className="w-4 h-4 text-(--text-2)" />
                <h3 className="text-sm font-semibold text-(--ink)">Basics</h3>
              </div>
              <div>
                <label className="block text-xs font-medium text-(--text-2) mb-1">
                  Template name <span className="text-red-500">*</span>
                </label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Weekly Morning Intake"
                  className="w-full bg-(--surface) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50"
                  required
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-(--text-2) mb-1">
                  Description <span className="text-(--text-3)">(optional)</span>
                </label>
                <textarea
                  rows={2}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="What is this template for? Who runs it?"
                  className="w-full bg-(--surface) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50 resize-none"
                />
              </div>
            </section>

            {/* Recurrence */}
            <section className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline-2)">
              <div className="flex items-center gap-2 mb-3">
                <Repeat className="w-4 h-4 text-(--text-2)" />
                <h3 className="text-sm font-semibold text-(--ink)">Repeats</h3>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mb-3">
                {(Object.keys(PRESET_META) as Preset[]).map((p) => {
                  const meta = PRESET_META[p]
                  return (
                    <button
                      type="button"
                      key={p}
                      onClick={() => setPreset(p)}
                      className={`p-3 rounded-lg border text-left transition-colors ${
                        preset === p
                          ? 'bg-(--accent-soft) text-(--accent) border-(--accent-line) ring-1 ring-(--accent-line)'
                          : 'bg-(--surface) text-(--text-1) border-(--hairline-2) hover:bg-(--surface-3)'
                      }`}
                    >
                      <div className="text-sm font-semibold">{meta.label}</div>
                      <div className="text-[11px] text-(--text-3) mt-0.5 leading-tight">
                        {meta.subtitle}
                      </div>
                    </button>
                  )
                })}
              </div>

              {preset === 'weekly' && (
                <div className="space-y-2">
                  <p className="text-xs text-(--text-2)">Pick the days the shift runs on:</p>
                  <div className="flex flex-wrap gap-1.5">
                    {WEEKDAYS.map((d) => (
                      <button
                        type="button"
                        key={d.code}
                        onClick={() => toggleDay(d.code)}
                        aria-pressed={days.includes(d.code)}
                        title={d.full}
                        className={`w-10 h-10 rounded-full text-xs font-semibold border transition-colors ${
                          days.includes(d.code)
                            ? 'bg-(--accent) text-white border-(--accent)'
                            : 'bg-(--surface) text-(--text-2) border-(--hairline-2) hover:bg-(--surface-3)'
                        }`}
                      >
                        {d.short[0]}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {preset === 'monthly' && (
                <div className="flex items-center gap-2">
                  <label className="text-xs text-(--text-2)">Day of month</label>
                  <input
                    type="number"
                    min={1}
                    max={31}
                    value={monthDay}
                    onChange={(e) =>
                      setMonthDay(Math.min(31, Math.max(1, parseInt(e.target.value, 10) || 1)))
                    }
                    className="w-20 bg-(--surface) border border-(--hairline-2) rounded-lg px-3 py-1.5 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50"
                  />
                  <span className="text-xs text-(--text-3)">
                    Falls on a missing day (e.g. Feb 31)? That month is skipped.
                  </span>
                </div>
              )}

              {/* Summary + next 5 occurrences */}
              <div className="mt-4 rounded-md bg-(--surface) border border-(--hairline-2) p-3">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-(--ink) mb-1.5">
                  <Info className="w-3.5 h-3.5 text-(--accent)" />
                  {ruleSummary}
                </div>
                {upcoming.length > 0 ? (
                  <>
                    <p className="text-[11px] text-(--text-3) mb-1.5">Next occurrences:</p>
                    <div className="flex flex-wrap gap-1.5">
                      {upcoming.map((d, i) => (
                        <span
                          key={i}
                          className="px-2 py-1 rounded bg-(--accent-soft) border border-(--accent-line) text-(--accent) text-[11px] font-medium"
                        >
                          {fmtPreviewDate(d)}
                        </span>
                      ))}
                    </div>
                  </>
                ) : (
                  <p className="text-[11px] text-(--text-3) italic">
                    Set a start date and pick days to preview occurrences.
                  </p>
                )}
              </div>
            </section>

            {/* Window */}
            <section className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline-2)">
              <div className="flex items-center gap-2 mb-3">
                <CalendarDays className="w-4 h-4 text-(--text-2)" />
                <h3 className="text-sm font-semibold text-(--ink)">Date range</h3>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-(--text-2) mb-1">
                    Start date <span className="text-red-500">*</span>
                  </label>
                  <input
                    type="date"
                    value={startDate}
                    onChange={(e) => setStartDate(e.target.value)}
                    className="w-full bg-(--surface) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50"
                    required
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-(--text-2) mb-1">
                    End date <span className="text-(--text-3)">(optional)</span>
                  </label>
                  <input
                    type="date"
                    value={endDate}
                    min={startDate}
                    onChange={(e) => setEndDate(e.target.value)}
                    className="w-full bg-(--surface) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50"
                  />
                </div>
              </div>
              <p className="text-[11px] text-(--text-3) mt-2">
                Leave the end date blank to keep generating shifts indefinitely.
              </p>
            </section>

            {/* Time window */}
            <section className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline-2)">
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-2">
                  <Clock className="w-4 h-4 text-(--text-2)" />
                  <h3 className="text-sm font-semibold text-(--ink)">Time of day</h3>
                </div>
                {shiftHours > 0 && (
                  <span className="text-[11px] text-(--text-3)">
                    {shiftHours.toFixed(shiftHours % 1 === 0 ? 0 : 1)}h per shift
                  </span>
                )}
              </div>
              <div className="grid grid-cols-2 gap-3">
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
                <div>
                  <label className="block text-xs font-medium text-(--text-2) mb-1">End</label>
                  <input
                    type="time"
                    value={endTime}
                    onChange={(e) => setEndTime(e.target.value)}
                    className="w-full bg-(--surface) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50"
                    required
                  />
                </div>
              </div>
            </section>

            {/* Pick mode */}
            <section className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline-2)">
              <div className="flex items-center gap-2 mb-3">
                <Users className="w-4 h-4 text-(--text-2)" />
                <h3 className="text-sm font-semibold text-(--ink)">How reps get on it</h3>
              </div>
              <div className="grid grid-cols-2 gap-2">
                {(['open_claim', 'assigned'] as PickMode[]).map((mode) => (
                  <button
                    type="button"
                    key={mode}
                    onClick={() => setPickMode(mode)}
                    className={`p-3 rounded-lg border text-left transition-colors ${
                      pickMode === mode
                        ? 'bg-(--accent-soft) text-(--accent) border-(--accent-line) ring-1 ring-(--accent-line)'
                        : 'bg-(--surface) text-(--text-1) border-(--hairline-2) hover:bg-(--surface-3)'
                    }`}
                  >
                    <div className="text-sm font-semibold">
                      {mode === 'open_claim' ? 'Open claim' : 'Admin-assigned'}
                    </div>
                    <div className="text-[11px] text-(--text-3) mt-0.5 leading-tight">
                      {mode === 'open_claim'
                        ? 'Reps grab slots first-come, first-served.'
                        : 'You assign each slot to a specific rep.'}
                    </div>
                  </button>
                ))}
              </div>
            </section>

            {/* Slots */}
            <section className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline-2)">
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-2">
                  <ListChecks className="w-4 h-4 text-(--text-2)" />
                  <h3 className="text-sm font-semibold text-(--ink)">Slots per instance</h3>
                </div>
                <div className="flex items-center gap-3">
                  {slotsPerInstance > 0 && shiftHours > 0 && (
                    <span className="text-[11px] text-(--text-3)">
                      {slotsPerInstance} slot{slotsPerInstance === 1 ? '' : 's'} ·{' '}
                      {(slotsPerInstance * shiftHours).toFixed(
                        (slotsPerInstance * shiftHours) % 1 === 0 ? 0 : 1,
                      )}
                      h of coverage
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={() => setSlots((p) => [...p, { ...EMPTY_SLOT }])}
                    className="flex items-center gap-1 px-2 py-1 text-xs font-medium text-(--accent) hover:bg-(--accent-soft) rounded-md"
                  >
                    <Plus className="w-3 h-3" />
                    Add slot
                  </button>
                </div>
              </div>
              <ul className="space-y-2">
                {slots.map((slot, i) => {
                  const notesOpen = openNotes.has(i)
                  const hasNotes = slot.notes && slot.notes.trim().length > 0
                  return (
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
                            className="w-full bg-(--surface) border border-(--hairline-2) rounded-md px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50"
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
                              updateSlot(i, {
                                count: Math.max(1, parseInt(e.target.value, 10) || 1),
                              })
                            }
                            className="w-full bg-(--surface) border border-(--hairline-2) rounded-md px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50"
                          />
                        </div>
                        <button
                          type="button"
                          onClick={() => toggleNotes(i)}
                          aria-expanded={notesOpen}
                          className={`p-2 rounded-md transition-colors ${
                            hasNotes || notesOpen
                              ? 'bg-(--accent-soft) text-(--accent)'
                              : 'text-(--text-3) hover:bg-(--surface-3)'
                          }`}
                          title="Notes for this slot"
                        >
                          <StickyNote className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            setSlots((p) => (p.length > 1 ? p.filter((_, idx) => idx !== i) : p))
                          }
                          disabled={slots.length === 1}
                          className="p-2 text-(--text-3) hover:bg-(--surface-3) rounded-md disabled:opacity-30 disabled:cursor-not-allowed"
                          aria-label="Remove slot"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                      {pickMode === 'assigned' && (
                        <div className="mt-2 flex items-center gap-2">
                          <UserCircle2 className="w-4 h-4 text-(--text-3)" />
                          <label className="text-xs font-medium text-(--text-2) shrink-0">
                            Always assign to
                          </label>
                          <select
                            value={slot.assigned_user_id ?? ''}
                            onChange={(e) =>
                              updateSlot(i, {
                                assigned_user_id: e.target.value
                                  ? parseInt(e.target.value, 10)
                                  : null,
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
                      {notesOpen && (
                        <textarea
                          rows={2}
                          value={slot.notes || ''}
                          onChange={(e) => updateSlot(i, { notes: e.target.value })}
                          placeholder="Optional notes — instructions, prerequisites, contact info…"
                          className="mt-2 w-full bg-(--surface-2) border border-(--hairline-2) rounded-md px-3 py-2 text-(--ink) text-xs focus:outline-none focus:ring-2 focus:ring-(--accent)/50 resize-none"
                        />
                      )}
                    </li>
                  )
                })}
              </ul>
              {pickMode === 'assigned' && membersError && (
                <div className="mt-2 rounded-md border border-yellow-300 bg-yellow-50 text-yellow-800 px-3 py-2 text-xs">
                  Couldn't load org members: {membersError}
                </div>
              )}
              {pickMode === 'assigned' && (
                <p className="mt-2 text-[11px] text-(--text-3)">
                  Each generated shift will pre-fill these reps on the matching slots — no claim
                  step needed.
                </p>
              )}
            </section>
          </div>

          <div className="flex items-center justify-between gap-3 p-4 border-t border-(--hairline-2) bg-(--surface)">
            <p className="text-[11px] text-(--text-3) flex items-center gap-1">
              <ChevronDown className="w-3 h-3 rotate-[-90deg]" />
              Generated shifts start as drafts — review and publish from the schedule view.
            </p>
            <div className="flex gap-3">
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
                {submitting ? 'Saving…' : 'Save template'}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  )
}

export default TemplateBuilderModal
