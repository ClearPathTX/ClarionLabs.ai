/**
 * Schedule page.
 *
 * Role-aware:
 *  - org admins / managers see all shifts with publish/cancel actions
 *    and the "+ New shift" button (opens ShiftBuilderModal)
 *  - reps see their week (own assignments + open claimable slots)
 *
 * Matches the canonical page chrome: hexagon-bg + <GlobalNav> + max-w-6xl.
 * Phase 3 will add the inline claim button on open slots; Phase 4 wires
 * email reminders.
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Activity,
  Calendar as CalendarIcon,
  CalendarRange,
  Check,
  ChevronLeft,
  ChevronRight,
  Inbox,
  LayoutList,
  ListTree,
  LogIn,
  LogOut,
  Plus,
  Send,
  Undo2,
  XCircle,
} from 'lucide-react'

import { GlobalNav } from '../components/navigation/GlobalNav'
import { AssignSlotPicker } from '../components/schedule/AssignSlotPicker'
import { DropRequestsDrawer } from '../components/schedule/DropRequestsDrawer'
import { RequestDropModal } from '../components/schedule/RequestDropModal'
import { ShiftActivityDrawer } from '../components/schedule/ShiftActivityDrawer'
import { ShiftBuilderModal } from '../components/schedule/ShiftBuilderModal'
import { WeekGrid } from '../components/schedule/WeekGrid'
import { useToast } from '../components/ui/Toast'
import { authApi } from '../services/authApi'
import { scheduleApi } from '../services/scheduleApi'
import type { RepWeekUsage, ShiftRead, SlotRead } from '../types/schedule'

function getWeekRange(anchor: Date): { start: string; end: string } {
  const day = anchor.getDay()
  const monday = new Date(anchor)
  monday.setDate(anchor.getDate() - ((day + 6) % 7))
  const sunday = new Date(monday)
  sunday.setDate(monday.getDate() + 6)
  const fmt = (d: Date) => d.toISOString().slice(0, 10)
  return { start: fmt(monday), end: fmt(sunday) }
}

function formatTimeRange(start: string, end: string): string {
  const fmt = (t: string) => {
    const [hh, mm] = t.split(':')
    const h = parseInt(hh, 10)
    const suffix = h >= 12 ? 'PM' : 'AM'
    const h12 = ((h + 11) % 12) + 1
    return `${h12}:${mm} ${suffix}`
  }
  return `${fmt(start)} – ${fmt(end)}`
}

function statusTone(status: string): string {
  switch (status) {
    case 'published':
      return 'bg-(--accent-soft) border-(--accent-line) text-(--accent)'
    case 'cancelled':
      return 'bg-(--surface-3) border-(--hairline-2) text-(--text-3)'
    default:
      return 'bg-(--surface-1) border-(--hairline) text-(--text-2)'
  }
}

export function Schedule() {
  const navigate = useNavigate()
  const toast = useToast()
  const isAdmin = authApi.isRepAdmin() || authApi.isAdmin()
  // Derive the prefix from the user's account type, not the URL. A SaaS user
  // who lands on /schedule via a stale bookmark would otherwise hit the
  // internal /schedule/templates route on click and get bounced to
  // /saas/dashboard by ProtectedRoute.
  const isSaas = authApi.isSaaS()
  const currentUserId = useMemo(() => {
    const user = authApi.getUser()
    if (!user) return null
    return typeof user.id === 'string' ? parseInt(user.id, 10) : user.id
  }, [])

  const [anchor, setAnchor] = useState(() => new Date())
  const range = useMemo(() => getWeekRange(anchor), [anchor])

  const [view, setView] = useState<'calendar' | 'list'>(() => {
    const saved = localStorage.getItem('schedule:view')
    return saved === 'list' ? 'list' : 'calendar'
  })

  const [shifts, setShifts] = useState<ShiftRead[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [builderOpen, setBuilderOpen] = useState(false)
  const [activityShift, setActivityShift] = useState<ShiftRead | null>(null)

  // Phase 5 state — rep cap usage + drop request flow + admin inbox.
  const [weekUsage, setWeekUsage] = useState<RepWeekUsage | null>(null)
  const [dropTarget, setDropTarget] = useState<{ shift: ShiftRead; slot: SlotRead } | null>(null)
  const [dropInboxOpen, setDropInboxOpen] = useState(false)
  const [pendingDropCount, setPendingDropCount] = useState(0)

  function shiftWeek(direction: -1 | 0 | 1) {
    if (direction === 0) {
      setAnchor(new Date())
      return
    }
    setAnchor((prev) => {
      const next = new Date(prev)
      next.setDate(prev.getDate() + direction * 7)
      return next
    })
  }

  function selectView(next: 'calendar' | 'list') {
    setView(next)
    try {
      localStorage.setItem('schedule:view', next)
    } catch {
      // localStorage unavailable — preference resets on refresh, no-op.
    }
  }

  const loadShifts = useCallback(async () => {
    setLoading(true)
    try {
      const res = isAdmin
        ? await scheduleApi.listAdminShifts(range.start, range.end)
        : await scheduleApi.getMyWeek(range.start, range.end)
      setShifts(res.shifts ?? [])
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load schedule')
      setShifts([])
    } finally {
      setLoading(false)
    }
  }, [isAdmin, range.start, range.end])

  const loadWeekUsage = useCallback(async () => {
    if (isAdmin) return
    try {
      const usage = await scheduleApi.getMyWeekUsage(range.start)
      setWeekUsage(usage)
    } catch {
      setWeekUsage(null)
    }
  }, [isAdmin, range.start])

  const loadPendingDropCount = useCallback(async () => {
    if (!isAdmin) return
    try {
      const res = await scheduleApi.listDropRequests('pending')
      setPendingDropCount(res.pending_count)
    } catch {
      setPendingDropCount(0)
    }
  }, [isAdmin])

  useEffect(() => {
    let cancelled = false
    loadShifts().finally(() => {
      if (cancelled) return
    })
    loadWeekUsage()
    loadPendingDropCount()
    return () => {
      cancelled = true
    }
  }, [loadShifts, loadWeekUsage, loadPendingDropCount])

  async function handlePublish(shift: ShiftRead) {
    try {
      const updated = await scheduleApi.publishShift(shift.id)
      setShifts((prev) => prev.map((s) => (s.id === shift.id ? updated : s)))
      toast.success(`Published "${updated.name}"`)
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to publish')
    }
  }

  async function handleCancel(shift: ShiftRead) {
    if (!window.confirm(`Cancel "${shift.name}"? This will notify any assigned reps.`)) {
      return
    }
    try {
      const updated = await scheduleApi.cancelShift(shift.id)
      setShifts((prev) => prev.map((s) => (s.id === shift.id ? updated : s)))
      toast.warning(`Cancelled "${updated.name}"`)
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to cancel')
    }
  }

  function handleCreated(shift: ShiftRead) {
    // New shift might fall in current week — refetch is safest.
    loadShifts()
    toast.success(
      shift.status === 'published' ? `Published "${shift.name}"` : `Saved "${shift.name}"`,
    )
  }

  function handleSlotChanged(shiftId: string, updated: SlotRead) {
    setShifts((prev) =>
      prev.map((s) =>
        s.id === shiftId
          ? { ...s, slots: s.slots.map((slot) => (slot.id === updated.id ? updated : slot)) }
          : s,
      ),
    )
  }

  async function handleClaim(shiftId: string, slot: SlotRead) {
    try {
      const updated = await scheduleApi.claimSlot(slot.id)
      handleSlotChanged(shiftId, updated)
      // Refresh the weekly cap counter so the UI re-renders disabled state.
      loadWeekUsage()
      toast.success(`Claimed: ${slot.task_name}`)
    } catch (err) {
      const status = (err as { status?: number }).status
      const message = err instanceof Error ? err.message : 'Failed to claim'
      if (status === 409 && /weekly_cap_reached/.test(message)) {
        toast.warning(`You've hit your weekly cap of ${weekUsage?.max_per_week ?? 5} shifts.`)
        loadWeekUsage()
      } else if (status === 409) {
        toast.warning('Someone else grabbed that slot — reloading')
        loadShifts()
      } else {
        toast.error(message)
      }
    }
  }

  /** Phase 5 — opens the drop-request modal instead of self-releasing. */
  function handleRequestDrop(shiftId: string, slot: SlotRead) {
    const shift = shifts.find((s) => s.id === shiftId)
    if (!shift) return
    setDropTarget({ shift, slot })
  }

  function handleDropSubmitted() {
    loadWeekUsage()
    toast.success('Drop request submitted · awaiting admin review')
  }

  /** Phase 6 — rep clock in / clock out on today's slots. */
  async function handleClockIn(shiftId: string, slot: SlotRead) {
    try {
      const updated = await scheduleApi.clockIn(slot.id)
      handleSlotChanged(shiftId, updated)
      toast.success(`Clocked in · ${slot.task_name}`)
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to clock in')
    }
  }

  async function handleClockOut(shiftId: string, slot: SlotRead) {
    if (!window.confirm(`Clock out of "${slot.task_name}"?`)) return
    try {
      const updated = await scheduleApi.clockOut(slot.id)
      handleSlotChanged(shiftId, updated)
      toast.success('Clocked out · shift complete')
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to clock out')
    }
  }

  return (
    <div className="min-h-screen hexagon-bg">
      <GlobalNav
        actions={
          isAdmin ? (
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setDropInboxOpen(true)}
                className="relative flex items-center gap-2 px-3 py-2 text-sm rounded-lg border border-(--hairline-2) text-(--text-2) hover:bg-(--surface-3) transition-colors"
                title="Pending drop requests"
              >
                <Inbox className="w-4 h-4" />
                Requests
                {pendingDropCount > 0 && (
                  <span className="absolute -top-1.5 -right-1.5 min-w-[18px] h-[18px] px-1 rounded-full bg-amber-500 text-white text-[10px] font-bold flex items-center justify-center">
                    {pendingDropCount}
                  </span>
                )}
              </button>
              {/* Full-page navigation (not react-router) — bypasses any
                  in-memory router state that was causing the Templates link
                  to land on /home for some sessions. ProtectedRoute still
                  gates the destination route. */}
              <a
                href={isSaas ? '/saas/schedule/templates' : '/schedule/templates'}
                className="flex items-center gap-2 px-3 py-2 text-sm rounded-lg border border-(--hairline-2) text-(--text-2) hover:bg-(--surface-3) transition-colors no-underline"
              >
                <ListTree className="w-4 h-4" />
                Templates
              </a>
              <button
                type="button"
                onClick={() => setBuilderOpen(true)}
                className="flex items-center gap-2 px-3 py-2 bg-(--accent-soft) text-(--accent) text-sm rounded-lg border border-(--accent-line) hover:bg-(--accent-soft)"
              >
                <Plus className="w-4 h-4" />
                New shift
              </button>
            </div>
          ) : undefined
        }
      />

      <main className="mx-auto px-6 py-8 max-w-7xl">
        <header className="flex flex-wrap items-center justify-between gap-3 mb-6">
          <div className="flex items-center gap-3">
            <CalendarIcon className="w-6 h-6 text-(--accent)" />
            <div>
              <h1 className="text-2xl font-semibold text-(--text-1)">Schedule</h1>
              <p className="text-sm text-(--text-2) mt-0.5">
                {isAdmin ? 'Shifts you manage' : 'Your shifts and open slots'}
              </p>
            </div>
            {!isAdmin && weekUsage && (
              <div
                className={`ml-2 px-2.5 py-1 rounded-md border text-xs font-medium ${
                  weekUsage.claims_used >= weekUsage.max_per_week
                    ? 'bg-(--accent-soft) border-(--accent-line) text-(--accent)'
                    : 'bg-(--surface-2) border-(--hairline-2) text-(--text-2)'
                }`}
                title="Your claims this week"
              >
                {weekUsage.claims_used} / {weekUsage.max_per_week} this week
                {weekUsage.claims_used >= weekUsage.max_per_week && ' · locked in'}
              </div>
            )}
          </div>

          <div className="flex items-center gap-3">
            {/* Week navigation */}
            <div className="inline-flex items-center gap-1 rounded-lg border border-(--hairline-2) bg-(--surface-2) p-0.5">
              <button
                type="button"
                onClick={() => shiftWeek(-1)}
                className="p-1.5 rounded text-(--text-2) hover:bg-(--surface-3)"
                aria-label="Previous week"
                title="Previous week"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={() => shiftWeek(0)}
                className="px-2 py-1 text-xs font-medium text-(--text-2) hover:bg-(--surface-3) rounded"
              >
                This week
              </button>
              <button
                type="button"
                onClick={() => shiftWeek(1)}
                className="p-1.5 rounded text-(--text-2) hover:bg-(--surface-3)"
                aria-label="Next week"
                title="Next week"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>

            <div className="text-xs text-(--text-3) hidden sm:block">
              {range.start} → {range.end}
            </div>

            {/* View toggle */}
            <div className="inline-flex rounded-lg border border-(--hairline-2) bg-(--surface-2) p-0.5">
              <button
                type="button"
                onClick={() => selectView('calendar')}
                className={`flex items-center gap-1 px-2.5 py-1 rounded text-xs font-medium ${
                  view === 'calendar'
                    ? 'bg-(--accent-soft) text-(--accent)'
                    : 'text-(--text-2) hover:bg-(--surface-3)'
                }`}
                title="Week calendar"
              >
                <CalendarRange className="w-3.5 h-3.5" />
                Calendar
              </button>
              <button
                type="button"
                onClick={() => selectView('list')}
                className={`flex items-center gap-1 px-2.5 py-1 rounded text-xs font-medium ${
                  view === 'list'
                    ? 'bg-(--accent-soft) text-(--accent)'
                    : 'text-(--text-2) hover:bg-(--surface-3)'
                }`}
                title="List view"
              >
                <LayoutList className="w-3.5 h-3.5" />
                List
              </button>
            </div>
          </div>
        </header>

        {loading && (
          <div className="rounded-lg border border-(--hairline) bg-(--surface-2) p-8 text-center text-(--text-2)">
            Loading shifts…
          </div>
        )}

        {!loading && error && (
          <div className="rounded-lg border border-red-300 bg-red-50 text-red-800 p-4">
            {error}
          </div>
        )}

        {!loading && !error && shifts.length === 0 && (
          <div className="rounded-lg border border-(--hairline) bg-(--surface-2) p-12 text-center">
            <CalendarIcon className="w-10 h-10 mx-auto text-(--text-3) mb-3" />
            <h3 className="text-base font-semibold text-(--text-1)">
              {isAdmin ? 'No shifts this week yet' : 'Nothing on your schedule this week'}
            </h3>
            <p className="text-sm text-(--text-2) mt-1">
              {isAdmin
                ? 'Click "New shift" to create one, or use a template.'
                : 'When your admin publishes shifts, claimable slots will show up here.'}
            </p>
          </div>
        )}

        {!loading && !error && shifts.length > 0 && view === 'calendar' && (
          <WeekGrid
            weekStart={range.start}
            shifts={shifts}
            isAdmin={isAdmin}
            currentUserId={currentUserId}
            capReached={
              !isAdmin && weekUsage !== null &&
              weekUsage.claims_used >= weekUsage.max_per_week
            }
            onClaim={handleClaim}
            onRequestDrop={handleRequestDrop}
            onClockIn={handleClockIn}
            onClockOut={handleClockOut}
            onPublish={handlePublish}
            onCancel={handleCancel}
            onActivity={(shift) => setActivityShift(shift)}
            onSlotChanged={handleSlotChanged}
            onError={(msg) => toast.error(msg)}
          />
        )}

        {!loading && !error && shifts.length > 0 && view === 'list' && (
          <ul className="space-y-3">
            {shifts.map((shift) => (
              <li
                key={shift.id}
                className="rounded-lg border border-(--hairline) bg-(--surface-2) p-4"
              >
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <h3 className="text-base font-semibold text-(--text-1)">{shift.name}</h3>
                    <p className="text-sm text-(--text-2) mt-0.5">
                      {shift.shift_date} · {formatTimeRange(shift.start_time, shift.end_time)}
                    </p>
                    {shift.description && (
                      <p className="text-sm text-(--text-2) mt-2">{shift.description}</p>
                    )}
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <span
                      className={`px-2 py-0.5 rounded-full text-xs font-medium uppercase tracking-wide border ${statusTone(shift.status)}`}
                    >
                      {shift.status}
                    </span>
                    {isAdmin && shift.status === 'draft' && (
                      <button
                        type="button"
                        onClick={() => handlePublish(shift)}
                        className="flex items-center gap-1 px-2 py-1 text-xs font-medium bg-(--accent-soft) text-(--accent) border border-(--accent-line) rounded-md hover:bg-(--accent-soft)"
                      >
                        <Send className="w-3 h-3" />
                        Publish
                      </button>
                    )}
                    {isAdmin && shift.status !== 'cancelled' && (
                      <button
                        type="button"
                        onClick={() => handleCancel(shift)}
                        className="flex items-center gap-1 px-2 py-1 text-xs font-medium text-(--text-3) border border-(--hairline-2) rounded-md hover:bg-(--surface-3)"
                      >
                        <XCircle className="w-3 h-3" />
                        Cancel
                      </button>
                    )}
                    {isAdmin && (
                      <button
                        type="button"
                        onClick={() => setActivityShift(shift)}
                        className="flex items-center gap-1 px-2 py-1 text-xs font-medium text-(--text-3) border border-(--hairline-2) rounded-md hover:bg-(--surface-3)"
                        title="View activity log"
                      >
                        <Activity className="w-3 h-3" />
                        Activity
                      </button>
                    )}
                  </div>
                </div>
                <ul className="mt-3 flex flex-wrap gap-2">
                  {shift.slots.map((slot) => {
                    const tone =
                      slot.status === 'open'
                        ? 'bg-(--accent-soft) border-(--accent-line) text-(--accent)'
                        : slot.status === 'claimed' || slot.status === 'assigned'
                          ? 'bg-(--surface-1) border-(--hairline) text-(--text-1)'
                          : 'bg-(--surface-1) border-(--hairline) text-(--text-3)'
                    const showPicker =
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
                    const isMine =
                      !isAdmin && currentUserId !== null && slot.assigned_user_id === currentUserId
                    const todayISOStr = new Date().toISOString().slice(0, 10)
                    const canClockIn =
                      isMine &&
                      shift.status === 'published' &&
                      shift.shift_date === todayISOStr &&
                      (slot.status === 'claimed' || slot.status === 'assigned') &&
                      !slot.clocked_in_at
                    const canClockOut =
                      isMine && slot.clocked_in_at !== null && !slot.clocked_out_at
                    const isCompleted =
                      slot.clocked_in_at !== null && slot.clocked_out_at !== null
                    return (
                      <li
                        key={slot.id}
                        className={`px-2 py-1 rounded-md text-xs font-medium border flex items-center gap-1.5 ${tone}`}
                      >
                        <span>{slot.task_name}</span>
                        {showPicker ? (
                          <AssignSlotPicker
                            slot={slot}
                            onChanged={(updated) => handleSlotChanged(shift.id, updated)}
                            onError={(msg) => toast.error(msg)}
                          />
                        ) : (
                          <>
                            {slot.assigned_user_name && (
                              <span className="opacity-80">· {slot.assigned_user_name}</span>
                            )}
                            <span className="opacity-60">({slot.status})</span>
                            {canClaim && (
                              <button
                                type="button"
                                onClick={() => handleClaim(shift.id, slot)}
                                disabled={
                                  weekUsage !== null &&
                                  weekUsage.claims_used >= weekUsage.max_per_week
                                }
                                title={
                                  weekUsage && weekUsage.claims_used >= weekUsage.max_per_week
                                    ? 'Weekly cap reached'
                                    : 'Claim this slot'
                                }
                                className="ml-1 inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-(--accent) text-white text-[10px] font-semibold uppercase tracking-wide hover:opacity-90 disabled:opacity-40 disabled:cursor-not-allowed"
                              >
                                <Check className="w-3 h-3" />
                                Claim
                              </button>
                            )}
                            {canRelease && (
                              <button
                                type="button"
                                onClick={() => handleRequestDrop(shift.id, slot)}
                                className="ml-1 inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-amber-300 bg-amber-50 text-amber-800 text-[10px] font-semibold uppercase tracking-wide hover:bg-amber-100"
                                title="Request a drop · admin will review"
                              >
                                <Undo2 className="w-3 h-3" />
                                Drop
                              </button>
                            )}
                            {canClockIn && (
                              <button
                                type="button"
                                onClick={() => handleClockIn(shift.id, slot)}
                                className="ml-1 inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-600 text-white text-[10px] font-semibold uppercase tracking-wide hover:bg-emerald-700"
                                title="Clock in"
                              >
                                <LogIn className="w-3 h-3" />
                                Clock in
                              </button>
                            )}
                            {canClockOut && (
                              <button
                                type="button"
                                onClick={() => handleClockOut(shift.id, slot)}
                                className="ml-1 inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-(--hairline-2) text-(--text-1) text-[10px] font-semibold uppercase tracking-wide hover:bg-(--surface-3)"
                                title="Clock out"
                              >
                                <LogOut className="w-3 h-3" />
                                Clock out
                              </button>
                            )}
                            {slot.clocked_in_at && !slot.clocked_out_at && (
                              <span className="ml-2 inline-flex items-center gap-1 text-[10px] font-semibold text-emerald-700">
                                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                                on the clock
                              </span>
                            )}
                            {isCompleted && (
                              <span className="ml-2 text-[10px] text-(--text-2)">
                                ✓ shift complete
                              </span>
                            )}
                          </>
                        )}
                      </li>
                    )
                  })}
                </ul>
              </li>
            ))}
          </ul>
        )}
      </main>

      <ShiftBuilderModal
        isOpen={builderOpen}
        onClose={() => setBuilderOpen(false)}
        onCreated={handleCreated}
        defaultDate={range.start}
      />

      <ShiftActivityDrawer
        shiftId={activityShift?.id ?? null}
        shiftName={activityShift?.name}
        onClose={() => setActivityShift(null)}
      />

      <RequestDropModal
        isOpen={dropTarget !== null}
        onClose={() => setDropTarget(null)}
        onSubmitted={handleDropSubmitted}
        shift={dropTarget?.shift ?? null}
        slot={dropTarget?.slot ?? null}
      />

      <DropRequestsDrawer
        isOpen={dropInboxOpen}
        onClose={() => setDropInboxOpen(false)}
        onResolved={() => {
          loadShifts()
          loadPendingDropCount()
        }}
      />
    </div>
  )
}

export default Schedule
