/**
 * 7-day calendar view for the Schedule module.
 *
 * Renders a Mon–Sun grid with each shift placed under its day. Each shift
 * card shows time window, name, status, and a stack of slot pills with
 * the assigned rep name (or "open"). Admin actions (publish / cancel /
 * activity) hang off each card; rep claim/release buttons appear on
 * eligible slots.
 *
 * This is the higher-information view of the same data the list shows —
 * the Schedule page exposes a List | Calendar toggle, so this component
 * stays presentation-only and takes everything as props.
 */
import {
  Activity as ActivityIcon,
  Check,
  LogIn,
  LogOut,
  Send,
  Undo2,
  XCircle,
} from 'lucide-react'

import { AssignSlotPicker } from './AssignSlotPicker'
import type { ShiftRead, SlotRead } from '../../types/schedule'

interface WeekGridProps {
  weekStart: string // YYYY-MM-DD (Monday)
  shifts: ShiftRead[]
  isAdmin: boolean
  currentUserId: number | null
  /** When true, the rep has hit their weekly cap — claim buttons are disabled. */
  capReached?: boolean
  onClaim: (shiftId: string, slot: SlotRead) => void
  /** Rep "drop my shift" — Phase 5 swapped self-release for request-drop. */
  onRequestDrop: (shiftId: string, slot: SlotRead) => void
  onClockIn: (shiftId: string, slot: SlotRead) => void
  onClockOut: (shiftId: string, slot: SlotRead) => void
  onPublish: (shift: ShiftRead) => void
  onCancel: (shift: ShiftRead) => void
  onActivity: (shift: ShiftRead) => void
  onSlotChanged: (shiftId: string, slot: SlotRead) => void
  onError: (message: string) => void
}

const DAY_LABELS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

function isoToDate(iso: string): Date {
  // Parse "YYYY-MM-DD" as local midnight (no TZ shift like new Date("YYYY-MM-DD") gives UTC).
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(y, m - 1, d)
}

function isoForDay(weekStart: string, dayIndex: number): string {
  const d = isoToDate(weekStart)
  d.setDate(d.getDate() + dayIndex)
  return d.toISOString().slice(0, 10)
}

function fmtTimeShort(t: string): string {
  const [hh, mm] = t.split(':')
  const h = parseInt(hh, 10)
  const minute = mm.padStart(2, '0')
  if (minute === '00') {
    return h === 0 ? '12a' : h < 12 ? `${h}a` : h === 12 ? '12p' : `${h - 12}p`
  }
  return h === 0
    ? `12:${minute}a`
    : h < 12
      ? `${h}:${minute}a`
      : h === 12
        ? `12:${minute}p`
        : `${h - 12}:${minute}p`
}

function statusTone(status: string): string {
  switch (status) {
    case 'published':
      return 'bg-(--accent-soft) border-(--accent-line) text-(--accent)'
    case 'cancelled':
      return 'bg-(--surface-3) border-(--hairline-2) text-(--text-3) line-through'
    default:
      return 'bg-(--surface-1) border-(--hairline) text-(--text-2)'
  }
}

function isToday(iso: string): boolean {
  const today = new Date()
  return iso === today.toISOString().slice(0, 10)
}

export function WeekGrid({
  weekStart,
  shifts,
  isAdmin,
  currentUserId,
  capReached = false,
  onClaim,
  onRequestDrop,
  onClockIn,
  onClockOut,
  onPublish,
  onCancel,
  onActivity,
  onSlotChanged,
  onError,
}: WeekGridProps) {
  // Bucket shifts by their date.
  const byDay: Record<string, ShiftRead[]> = {}
  for (const shift of shifts) {
    ;(byDay[shift.shift_date] ||= []).push(shift)
  }
  // Sort each day's bucket by start_time so the column reads top-to-bottom.
  for (const date in byDay) {
    byDay[date].sort((a, b) => a.start_time.localeCompare(b.start_time))
  }

  return (
    <div className="grid grid-cols-7 gap-2">
      {DAY_LABELS.map((label, i) => {
        const dayISO = isoForDay(weekStart, i)
        const today = isToday(dayISO)
        const dayShifts = byDay[dayISO] || []
        const dateNum = isoToDate(dayISO).getDate()
        return (
          <div key={i} className="flex flex-col min-w-0">
            <div
              className={`px-2 py-1.5 mb-2 rounded-md border text-center ${
                today
                  ? 'bg-(--accent-soft) border-(--accent-line)'
                  : 'bg-(--surface-2) border-(--hairline-2)'
              }`}
            >
              <div className="text-[10px] uppercase tracking-wide text-(--text-2) font-semibold">
                {label}
              </div>
              <div
                className={`text-base font-semibold ${
                  today ? 'text-(--accent)' : 'text-(--ink)'
                }`}
              >
                {dateNum}
              </div>
            </div>

            <div className="flex-1 min-h-[80px] space-y-1.5">
              {dayShifts.length === 0 && (
                <div className="text-[10px] text-(--text-3) italic text-center py-2">
                  —
                </div>
              )}
              {dayShifts.map((shift) => (
                <ShiftCard
                  key={shift.id}
                  shift={shift}
                  isAdmin={isAdmin}
                  currentUserId={currentUserId}
                  capReached={capReached}
                  onClaim={onClaim}
                  onRequestDrop={onRequestDrop}
                  onClockIn={onClockIn}
                  onClockOut={onClockOut}
                  onPublish={onPublish}
                  onCancel={onCancel}
                  onActivity={onActivity}
                  onSlotChanged={onSlotChanged}
                  onError={onError}
                />
              ))}
            </div>
          </div>
        )
      })}
    </div>
  )
}

interface ShiftCardProps {
  shift: ShiftRead
  isAdmin: boolean
  currentUserId: number | null
  capReached: boolean
  onClaim: (shiftId: string, slot: SlotRead) => void
  onRequestDrop: (shiftId: string, slot: SlotRead) => void
  onClockIn: (shiftId: string, slot: SlotRead) => void
  onClockOut: (shiftId: string, slot: SlotRead) => void
  onPublish: (shift: ShiftRead) => void
  onCancel: (shift: ShiftRead) => void
  onActivity: (shift: ShiftRead) => void
  onSlotChanged: (shiftId: string, slot: SlotRead) => void
  onError: (message: string) => void
}

function todayISO(): string {
  return new Date().toISOString().slice(0, 10)
}

function fmtClockTime(iso: string): string {
  const d = new Date(iso)
  return d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
}

function fmtDuration(startISO: string, endISO: string): string {
  const ms = new Date(endISO).getTime() - new Date(startISO).getTime()
  const totalMin = Math.max(0, Math.floor(ms / 60000))
  const h = Math.floor(totalMin / 60)
  const m = totalMin % 60
  return h > 0 ? `${h}h ${m}m` : `${m}m`
}

function ShiftCard({
  shift,
  isAdmin,
  currentUserId,
  capReached,
  onClaim,
  onRequestDrop,
  onClockIn,
  onClockOut,
  onPublish,
  onCancel,
  onActivity,
  onSlotChanged,
  onError,
}: ShiftCardProps) {
  return (
    <article
      className={`rounded-md border p-2 text-[11px] ${
        shift.status === 'cancelled'
          ? 'bg-(--surface-3) border-(--hairline-2) opacity-60'
          : 'bg-(--surface-2) border-(--hairline)'
      }`}
    >
      <header className="flex items-center justify-between gap-1 mb-1">
        <span className="font-mono text-(--text-2)">
          {fmtTimeShort(shift.start_time)}–{fmtTimeShort(shift.end_time)}
        </span>
        <span
          className={`px-1.5 py-px rounded-full text-[9px] font-semibold uppercase tracking-wide border ${statusTone(
            shift.status,
          )}`}
        >
          {shift.status === 'draft' ? 'draft' : shift.status === 'cancelled' ? 'cancl' : 'live'}
        </span>
      </header>

      <h4
        className="font-semibold text-(--ink) leading-tight mb-1.5 truncate"
        title={shift.name}
      >
        {shift.name}
      </h4>

      <ul className="space-y-1">
        {shift.slots.map((slot) => {
          const showAssignPicker =
            isAdmin && shift.pick_mode === 'assigned' && shift.status !== 'cancelled'
          const canClaim =
            !isAdmin &&
            shift.status === 'published' &&
            shift.pick_mode === 'open_claim' &&
            slot.status === 'open'
          const canRelease =
            !isAdmin &&
            shift.status === 'published' &&
            currentUserId !== null &&
            slot.assigned_user_id === currentUserId &&
            (slot.status === 'claimed' || slot.status === 'assigned')

          // Clock controls: only the owning rep, only on today's published shifts.
          const isMine =
            !isAdmin && currentUserId !== null && slot.assigned_user_id === currentUserId
          const isToday = shift.shift_date === todayISO()
          const canClockIn =
            isMine &&
            shift.status === 'published' &&
            isToday &&
            (slot.status === 'claimed' || slot.status === 'assigned') &&
            !slot.clocked_in_at
          const canClockOut =
            isMine && slot.clocked_in_at !== null && !slot.clocked_out_at
          const isCompleted = slot.clocked_in_at !== null && slot.clocked_out_at !== null

          const tone =
            slot.status === 'open'
              ? 'bg-(--accent-soft) border-(--accent-line) text-(--accent)'
              : slot.status === 'claimed' || slot.status === 'assigned'
                ? 'bg-(--surface-1) border-(--hairline) text-(--ink)'
                : 'bg-(--surface-1) border-(--hairline) text-(--text-3)'

          return (
            <li
              key={slot.id}
              className={`rounded px-1.5 py-1 border ${tone}`}
            >
              <div className="flex items-center justify-between gap-1 leading-tight">
                <span className="truncate" title={slot.task_name}>
                  {slot.task_name}
                </span>
                {!showAssignPicker && slot.assigned_user_name && (
                  <span className="text-[10px] opacity-80 truncate ml-1" title={slot.assigned_user_name}>
                    {slot.assigned_user_name}
                  </span>
                )}
              </div>
              {showAssignPicker && (
                <div className="mt-1">
                  <AssignSlotPicker
                    slot={slot}
                    onChanged={(updated) => onSlotChanged(shift.id, updated)}
                    onError={onError}
                  />
                </div>
              )}
              {/* Clock-in / Clock-out status + actions (rep, own slot, today only) */}
              {isMine && (canClockIn || canClockOut || isCompleted) && (
                <div className="mt-1 flex flex-wrap items-center justify-between gap-1">
                  {/* Status line */}
                  {slot.clocked_in_at && !slot.clocked_out_at && (
                    <span
                      className="inline-flex items-center gap-0.5 text-[9px] font-semibold text-emerald-700"
                      title={`Clocked in at ${fmtClockTime(slot.clocked_in_at)}`}
                    >
                      <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                      On the clock · {fmtClockTime(slot.clocked_in_at)}
                    </span>
                  )}
                  {isCompleted && (
                    <span
                      className="text-[9px] font-medium text-(--text-2)"
                      title={`In ${fmtClockTime(slot.clocked_in_at!)} · Out ${fmtClockTime(slot.clocked_out_at!)}`}
                    >
                      ✓ {fmtDuration(slot.clocked_in_at!, slot.clocked_out_at!)} worked
                    </span>
                  )}
                  {/* Action button */}
                  {canClockIn && (
                    <button
                      type="button"
                      onClick={() => onClockIn(shift.id, slot)}
                      className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-emerald-600 text-white text-[9px] font-bold uppercase tracking-wide hover:bg-emerald-700"
                      title="Clock in"
                    >
                      <LogIn className="w-2.5 h-2.5" />
                      Clock in
                    </button>
                  )}
                  {canClockOut && (
                    <button
                      type="button"
                      onClick={() => onClockOut(shift.id, slot)}
                      className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded border border-(--hairline-2) bg-(--surface) text-(--text-1) text-[9px] font-bold uppercase tracking-wide hover:bg-(--surface-3)"
                      title="Clock out"
                    >
                      <LogOut className="w-2.5 h-2.5" />
                      Clock out
                    </button>
                  )}
                </div>
              )}

              {(canClaim || canRelease) && (
                <div className="mt-1 flex justify-end">
                  {canClaim && (
                    <button
                      type="button"
                      onClick={() => onClaim(shift.id, slot)}
                      disabled={capReached}
                      title={capReached ? 'Weekly cap reached' : 'Claim this slot'}
                      className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-(--accent) text-white text-[9px] font-bold uppercase tracking-wide hover:opacity-90 disabled:opacity-40 disabled:cursor-not-allowed"
                    >
                      <Check className="w-2.5 h-2.5" />
                      Claim
                    </button>
                  )}
                  {canRelease && (
                    <button
                      type="button"
                      onClick={() => onRequestDrop(shift.id, slot)}
                      className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded border border-amber-300 bg-amber-50 text-amber-800 text-[9px] font-bold uppercase tracking-wide hover:bg-amber-100"
                      title="Request a drop · admin will review"
                    >
                      <Undo2 className="w-2.5 h-2.5" />
                      Drop
                    </button>
                  )}
                </div>
              )}
            </li>
          )
        })}
      </ul>

      {isAdmin && (
        <footer className="mt-2 flex flex-wrap gap-1 pt-1.5 border-t border-(--hairline-2)">
          {shift.status === 'draft' && (
            <button
              type="button"
              onClick={() => onPublish(shift)}
              className="flex items-center gap-0.5 px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wide bg-(--accent-soft) text-(--accent) border border-(--accent-line) rounded"
            >
              <Send className="w-2.5 h-2.5" />
              Publish
            </button>
          )}
          {shift.status !== 'cancelled' && (
            <button
              type="button"
              onClick={() => onCancel(shift)}
              className="flex items-center gap-0.5 px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wide text-(--text-3) border border-(--hairline-2) rounded hover:bg-(--surface-3)"
            >
              <XCircle className="w-2.5 h-2.5" />
              Cancel
            </button>
          )}
          <button
            type="button"
            onClick={() => onActivity(shift)}
            className="flex items-center gap-0.5 px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wide text-(--text-3) border border-(--hairline-2) rounded hover:bg-(--surface-3)"
            title="View activity log"
          >
            <ActivityIcon className="w-2.5 h-2.5" />
            Activity
          </button>
        </footer>
      )}
    </article>
  )
}

export default WeekGrid
