import { useState, useEffect, useCallback, useMemo, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  ClipboardCheck, Clock, CheckCircle2, XCircle, AlertTriangle, Send, DollarSign,
  RefreshCw, Filter, Building2, FileText, Shield, Flame, User as UserIcon,
  UserPlus, UserMinus, X, CheckSquare, Square,
} from 'lucide-react'
import {
  DndContext, DragOverlay, PointerSensor, useSensor, useSensors,
  useDraggable, useDroppable, type DragEndEvent, type DragStartEvent,
} from '@dnd-kit/core'
import { CRMLayout, VOBDetailDrawer } from '../components/crm'
import { crmApi } from '../services/crmApi'
import { authApi } from '../services/authApi'
import type { VOBQueueItem, VOBQueueMetrics } from '../services/crmApi'

const STATUS_CONFIG: Record<string, { label: string; color: string; bg: string; icon: typeof ClipboardCheck }> = {
  sent:                { label: 'Sent',                color: 'text-blue-400',    bg: 'bg-blue-500/10 border-blue-500/20',    icon: Send },
  in_progress:         { label: 'In Progress',         color: 'text-(--warn)',    bg: 'bg-(--warn-soft) border-(--warn-line)', icon: Clock },
  pending_approval:    { label: 'Pending Approval',    color: 'text-orange-400',  bg: 'bg-orange-500/10 border-orange-500/20', icon: AlertTriangle },
  approved:            { label: 'Approved',             color: 'text-(--ok)',      bg: 'bg-(--ok-soft) border-(--ok-line)',     icon: CheckCircle2 },
  approved_with_funds: { label: 'Approved w/ Funds',   color: 'text-emerald-400', bg: 'bg-emerald-500/10 border-emerald-500/20', icon: DollarSign },
  denied:              { label: 'Denied',               color: 'text-(--crit)',    bg: 'bg-(--crit-soft) border-(--crit-line)', icon: XCircle },
  expired:             { label: 'Expired',              color: 'text-(--ink-soft)', bg: 'bg-(--surface-2)/10 border-(--hairline-2)', icon: XCircle },
}

const KANBAN_STATUSES = ['sent', 'in_progress', 'pending_approval', 'approved', 'approved_with_funds', 'denied', 'expired']
const PRIORITY_OPTIONS = ['urgent', 'high', 'medium', 'low']
const PRIORITY_COLORS: Record<string, string> = {
  urgent: 'bg-(--crit-soft) text-(--crit) border-(--crit-line)',
  high: 'bg-(--warn-soft) text-(--warn) border-(--warn-line)',
  medium: 'bg-(--warn-soft) text-(--warn) border-(--warn-line)',
  low: 'bg-(--surface-2)/20 text-(--ink-soft) border-(--hairline-2)',
}

const STALE_THRESHOLD_HOURS = 48
const POLL_INTERVAL_MS = 30_000
// Bumped from 100 → 200 so the kanban shows more per column on the active
// page. Server caps page_size at 200 (Query(le=200)). Bigger pages without
// server-side per-column streaming buys little: the column-overflow link
// already drills into a single status when there's more to see.
const PAGE_SIZE = 200
const OPEN_STATUSES = new Set(['sent', 'in_progress'])

function hoursSince(dateStr: string | null): number | null {
  if (!dateStr) return null
  const diff = Date.now() - new Date(dateStr).getTime()
  return diff / 3_600_000
}

function timeAgo(dateStr: string | null): string {
  const h = hoursSince(dateStr)
  if (h == null) return '-'
  if (h < 1) return 'Just now'
  if (h < 24) return `${Math.floor(h)}h ago`
  return `${Math.floor(h / 24)}d ago`
}

function fmtMoney(n: number | null | undefined): string {
  if (n == null) return '-'
  return `$${Math.round(n).toLocaleString()}`
}

function fmtRemaining(remaining: number | null, total: number | null): string | null {
  // Card-friendly "X left of Y" string. Returns null when we have nothing
  // meaningful to render — caller hides the row.
  if (remaining == null && total == null) return null
  if (remaining == null) return `${fmtMoney(total)} plan max`
  if (total == null) return `${fmtMoney(remaining)} left`
  return `${fmtMoney(remaining)} of ${fmtMoney(total)} left`
}

function ageColor(hours: number | null, isOpen: boolean): string {
  if (hours == null) return 'text-(--ink-mute)'
  if (isOpen && hours >= STALE_THRESHOLD_HOURS) return 'text-(--crit) font-medium'
  if (hours >= 24) return 'text-(--warn)'
  return 'text-(--ink-mute)'
}

function isStale(vob: VOBQueueItem): boolean {
  if (!OPEN_STATUSES.has(vob.status) || !vob.pulled_at) return false
  const h = hoursSince(vob.pulled_at)
  return h != null && h >= STALE_THRESHOLD_HOURS
}

function parseSet(raw: string | null): Set<string> {
  return new Set((raw ?? '').split(',').map(s => s.trim()).filter(Boolean))
}

function toCsv(set: Set<string>): string | undefined {
  return set.size ? [...set].join(',') : undefined
}

interface CardProps {
  vob: VOBQueueItem
  selected: boolean
  ownedByMe: boolean
  onOpen: () => void
  onToggleSelect: () => void
  onClaim: (e: React.MouseEvent) => void
  onUnclaim: (e: React.MouseEvent) => void
  isOverlay?: boolean  // rendered inside the DragOverlay — skip draggable wiring
}

function VOBCardBody({ vob, selected, ownedByMe, onOpen, onToggleSelect, onClaim, onUnclaim }: Omit<CardProps, 'isOverlay'>) {
  const stale = isStale(vob)
  const ageH = hoursSince(vob.pulled_at || vob.created_at)
  const isOpen = OPEN_STATUSES.has(vob.status)
  const claimable = vob.pulled_by_user_id == null

  // Display-resolved values (server falls back to legacy fields, but we
  // still defend against an older API response shape during deploy windows).
  const displayName = vob.display_name || vob.patient_name || vob.lead_name || `Lead #${vob.lead_id}`
  const payer = vob.insurance_display_name || vob.insurance_provider
  const dedText = fmtRemaining(vob.deductible_remaining, vob.deductible)
  const oopText = fmtRemaining(vob.oop_remaining, vob.out_of_pocket_max)
  // Coverage badge: prefer the B.E.N. matched-plan outcome (handles Mixed /
  // Unknown explicitly) and fall back to the boolean is_active. Both are now
  // bound to THIS VOB's linked check, not the lead-level roll-up.
  const planStatus = vob.matched_plan_status
  const showCoverage = vob.is_active != null || planStatus
  const checkAgeDays = vob.ben_check_at ? Math.floor((Date.now() - new Date(vob.ben_check_at).getTime()) / 86_400_000) : null

  return (
    <div
      onClick={onOpen}
      className={`group bg-(--surface-2)/80 border rounded-lg p-3 cursor-pointer hover:border-(--accent-line) transition-colors ${stale ? 'border-(--crit-line)' : 'border-(--hairline)'} ${selected ? 'ring-1 ring-(--accent-line)' : ''}`}
    >
      <div className="flex items-start justify-between mb-1.5">
        <div className="flex items-center gap-1.5 min-w-0">
          <button
            onClick={(e) => { e.stopPropagation(); onToggleSelect() }}
            className="text-(--ink-mute) hover:text-(--accent) opacity-0 group-hover:opacity-100 data-[selected=true]:opacity-100"
            data-selected={selected}
            title={selected ? 'Deselect' : 'Select'}
          >
            {selected ? <CheckSquare className="w-3.5 h-3.5 text-(--accent)" /> : <Square className="w-3.5 h-3.5" />}
          </button>
          <p className="text-sm font-medium text-(--ink) truncate max-w-[140px]" title={displayName}>
            {displayName}
          </p>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {stale && <Flame className="w-3 h-3 text-(--crit)" />}
          {showCoverage && (
            <span
              className={`text-[10px] px-1.5 py-0.5 rounded ${
                vob.is_active === true ? 'bg-(--ok-soft) text-(--ok)' :
                vob.is_active === false ? 'bg-(--crit-soft) text-(--crit)' :
                'bg-(--warn-soft) text-(--warn)'
              }`}
              title={planStatus ? `Plan status: ${planStatus}` : undefined}
            >
              {planStatus || (vob.is_active ? 'Active' : 'Inactive')}
            </span>
          )}
          {vob.file_priority && (
            <span className={`text-[10px] px-1.5 py-0.5 rounded border ${PRIORITY_COLORS[vob.file_priority] || PRIORITY_COLORS.low}`}>
              {vob.file_priority}
            </span>
          )}
        </div>
      </div>

      {payer && (
        <div className="flex items-center gap-1 text-xs text-(--ink-soft) mb-1">
          <FileText className="w-3 h-3" />
          <span className="truncate" title={vob.member_id ? `${payer} — Member ${vob.member_id}` : payer}>
            {payer}{vob.member_id ? ` · ${vob.member_id}` : ''}
          </span>
        </div>
      )}

      {vob.facility_name && (
        <div className="flex items-center gap-1 text-xs text-(--ink-soft) mb-1">
          <Building2 className="w-3 h-3" />
          <span className="truncate">{vob.facility_name}</span>
        </div>
      )}

      {(dedText || oopText) && (
        <div className="flex flex-col gap-0.5 text-[10px] text-(--ink-mute) mt-1">
          {dedText && <span title="Individual in-network deductible">Ded: {dedText}</span>}
          {oopText && <span title="Individual in-network out-of-pocket max">OOP: {oopText}</span>}
        </div>
      )}

      <div className="flex items-center justify-between mt-2 text-[10px]">
        <div className="flex items-center gap-2">
          <span className={ageColor(ageH, isOpen)}>
            {timeAgo(vob.pulled_at || vob.created_at)}
          </span>
          {vob.data_source === 'ben' && (
            <span className="text-(--ok) flex items-center gap-0.5" title={checkAgeDays != null ? `B.E.N. check ran ${checkAgeDays}d ago` : 'B.E.N. eligibility check'}>
              <Shield className="w-2.5 h-2.5" />
              B.E.N.{checkAgeDays != null && checkAgeDays > 30 ? ` ${checkAgeDays}d` : ''}
            </span>
          )}
          {vob.data_source === 'pdf' && (
            <span className="text-(--ink-mute) flex items-center gap-0.5" title="Data from uploaded VOB PDF">
              <FileText className="w-2.5 h-2.5" /> PDF
            </span>
          )}
        </div>
        {claimable ? (
          <button
            onClick={onClaim}
            className="flex items-center gap-0.5 text-(--accent) hover:underline opacity-0 group-hover:opacity-100"
            title="Claim this VOB"
          >
            <UserPlus className="w-3 h-3" /> Claim
          </button>
        ) : ownedByMe ? (
          <button
            onClick={onUnclaim}
            className="flex items-center gap-0.5 text-(--ink-mute) hover:text-(--crit) opacity-0 group-hover:opacity-100"
            title="Release this VOB"
          >
            <UserMinus className="w-3 h-3" /> Release
          </button>
        ) : (
          <span className="text-(--ink-mute) truncate max-w-[80px]" title={`Claimed by user #${vob.pulled_by_user_id}`}>
            <UserIcon className="w-2.5 h-2.5 inline mr-0.5" />#{vob.pulled_by_user_id}
          </span>
        )}
      </div>
    </div>
  )
}

function DraggableVOBCard(props: CardProps) {
  // The DragOverlay renders a stripped, non-draggable copy so the visual
  // moves with the cursor without re-running the source card's effects.
  if (props.isOverlay) return <VOBCardBody {...props} />
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id: props.vob.id })
  return (
    <div
      ref={setNodeRef}
      {...attributes}
      {...listeners}
      className={isDragging ? 'opacity-30' : ''}
    >
      <VOBCardBody {...props} />
    </div>
  )
}

function KanbanColumn({ status, children }: { status: string; children: React.ReactNode }) {
  const { setNodeRef, isOver } = useDroppable({ id: status })
  return (
    <div
      ref={setNodeRef}
      className={`bg-(--surface) border border-t-0 border-(--hairline) rounded-b-xl p-2 space-y-2 min-h-[200px] transition-colors ${isOver ? 'bg-(--accent-soft)/30 border-(--accent-line)' : ''}`}
    >
      {children}
    </div>
  )
}

export const VOBDashboard = () => {
  const [searchParams, setSearchParams] = useSearchParams()

  // ── URL-backed filter state ────────────────────────────────────────
  const statusSet = useMemo(() => parseSet(searchParams.get('status')), [searchParams])
  const prioritySet = useMemo(() => parseSet(searchParams.get('priority')), [searchParams])
  const facilityFilter = searchParams.get('facility') ?? ''
  const mineOnly = searchParams.get('mine') === '1'
  const viewMode = (searchParams.get('view') === 'table' ? 'table' : 'kanban') as 'kanban' | 'table'
  const page = Math.max(1, parseInt(searchParams.get('page') ?? '1', 10) || 1)

  const updateParams = useCallback((mutate: (p: URLSearchParams) => void) => {
    setSearchParams(prev => {
      const next = new URLSearchParams(prev)
      mutate(next)
      return next
    }, { replace: true })
  }, [setSearchParams])

  const toggleStatus = (status: string) => updateParams(p => {
    const set = parseSet(p.get('status'))
    set.has(status) ? set.delete(status) : set.add(status)
    set.size ? p.set('status', [...set].join(',')) : p.delete('status')
    p.set('page', '1')
  })

  const togglePriority = (pri: string) => updateParams(p => {
    const set = parseSet(p.get('priority'))
    set.has(pri) ? set.delete(pri) : set.add(pri)
    set.size ? p.set('priority', [...set].join(',')) : p.delete('priority')
    p.set('page', '1')
  })

  const setFacility = (v: string) => updateParams(p => {
    v ? p.set('facility', v) : p.delete('facility')
    p.set('page', '1')
  })

  const toggleMine = () => updateParams(p => {
    p.get('mine') === '1' ? p.delete('mine') : p.set('mine', '1')
    p.set('page', '1')
  })

  const setView = (v: 'kanban' | 'table') => updateParams(p => {
    v === 'table' ? p.set('view', 'table') : p.delete('view')
  })

  const setPage = (n: number) => updateParams(p => { p.set('page', String(n)) })

  const clearAllFilters = () => updateParams(p => {
    p.delete('status'); p.delete('priority'); p.delete('facility'); p.delete('mine'); p.set('page', '1')
  })

  // ── Data ───────────────────────────────────────────────────────────
  const [vobs, setVobs] = useState<VOBQueueItem[]>([])
  const [metrics, setMetrics] = useState<VOBQueueMetrics | null>(null)
  const [total, setTotal] = useState(0)
  const [isLoading, setIsLoading] = useState(true)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [lastRefreshedAt, setLastRefreshedAt] = useState<Date | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [selectedVob, setSelectedVob] = useState<VOBQueueItem | null>(null)
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [draggingVob, setDraggingVob] = useState<VOBQueueItem | null>(null)
  const drawerOpenRef = useRef(false)
  drawerOpenRef.current = !!selectedVob

  const dndSensors = useSensors(
    // 8px activation distance so a card click that opens the drawer doesn't
    // also trigger a drag. Pointer drag past 8px → dnd; under 8px → click.
    useSensor(PointerSensor, { activationConstraint: { distance: 8 } }),
  )

  const toggleSelected = useCallback((vobId: string) => {
    setSelectedIds(prev => {
      const next = new Set(prev)
      next.has(vobId) ? next.delete(vobId) : next.add(vobId)
      return next
    })
  }, [])

  const clearSelection = useCallback(() => setSelectedIds(new Set()), [])

  const currentUserId = useMemo(() => {
    const u = authApi.getUser()
    if (!u) return null
    const id = (u as { id?: number | string }).id
    if (id == null) return null
    return typeof id === 'string' ? parseInt(id, 10) || null : id
  }, [])

  // Sequence-token guard for stale fetches. QA reported tab clicks
  // returning inconsistent results (clicking Pending Approval → Denied →
  // back to Pending Approval would show the Denied rows because that
  // request resolved last). Same pattern as Bundle 2 Contacts.tsx —
  // increment a monotonic counter at fetch start, drop responses whose
  // token doesn't match the latest at resolve time.
  const fetchSeqRef = useRef(0)

  const fetchData = useCallback(async (opts: { silent?: boolean } = {}) => {
    const seq = ++fetchSeqRef.current
    if (opts.silent) setIsRefreshing(true); else setIsLoading(true)
    setError(null)
    try {
      const data = await crmApi.getVOBQueue({
        status: toCsv(statusSet),
        facility_name: facilityFilter || undefined,
        file_priority: toCsv(prioritySet),
        pulled_by_user_id: (mineOnly && currentUserId) ? currentUserId : undefined,
        page,
        page_size: PAGE_SIZE,
      })
      // Drop stale responses — a newer fetch started while we awaited.
      if (seq !== fetchSeqRef.current) return
      setVobs(data.vobs)
      setTotal(data.total)
      setMetrics(data.metrics)
      setLastRefreshedAt(new Date())
    } catch (err: any) {
      if (seq !== fetchSeqRef.current) return
      console.error('Failed to fetch VOB queue:', err)
      setError(err?.message || 'Failed to load VOB queue')
    } finally {
      if (seq === fetchSeqRef.current) {
        setIsLoading(false)
        setIsRefreshing(false)
      }
    }
  }, [statusSet, prioritySet, facilityFilter, mineOnly, page, currentUserId])

  useEffect(() => { fetchData() }, [fetchData])

  const handleClaim = useCallback(async (vob: VOBQueueItem, e?: React.MouseEvent) => {
    e?.stopPropagation()
    setActionError(null)
    try {
      await crmApi.claimVob(vob.id)
      // Optimistic local update — avoid a full refetch round-trip on a
      // single-card action. Polling + drawer-close refetch keep state honest.
      setVobs(prev => prev.map(v => v.id === vob.id
        ? { ...v, pulled_by_user_id: currentUserId, pulled_at: v.pulled_at ?? new Date().toISOString() }
        : v
      ))
    } catch (err: any) {
      setActionError(err?.message || 'Failed to claim VOB')
    }
  }, [currentUserId])

  const handleUnclaim = useCallback(async (vob: VOBQueueItem, e?: React.MouseEvent) => {
    e?.stopPropagation()
    setActionError(null)
    try {
      await crmApi.unclaimVob(vob.id)
      setVobs(prev => prev.map(v => v.id === vob.id
        ? { ...v, pulled_by_user_id: null }
        : v
      ))
    } catch (err: any) {
      setActionError(err?.message || 'Failed to unclaim VOB')
    }
  }, [])

  const handleBulkClaim = useCallback(async () => {
    if (selectedIds.size === 0) return
    setActionError(null)
    try {
      const result = await crmApi.bulkClaimVobs([...selectedIds])
      const skippedCount = Object.keys(result.skipped).length
      if (skippedCount > 0) {
        setActionError(`Claimed ${result.claimed.length} — skipped ${skippedCount} (already claimed or out of scope)`)
      }
      clearSelection()
      fetchData({ silent: true })
    } catch (err: any) {
      setActionError(err?.message || 'Failed to bulk-claim VOBs')
    }
  }, [selectedIds, clearSelection, fetchData])

  const handleDragStart = useCallback((event: DragStartEvent) => {
    const vobId = String(event.active.id)
    const vob = vobs.find(v => v.id === vobId) ?? null
    setDraggingVob(vob)
  }, [vobs])

  const handleDragEnd = useCallback(async (event: DragEndEvent) => {
    const vob = draggingVob
    setDraggingVob(null)
    if (!vob || !event.over) return
    const newStatus = String(event.over.id)
    if (!KANBAN_STATUSES.includes(newStatus) || newStatus === vob.status) return

    setActionError(null)
    const prevStatus = vob.status
    // Optimistic move — flip the card immediately so the drop feels live.
    setVobs(prev => prev.map(v => v.id === vob.id ? { ...v, status: newStatus } : v))
    try {
      await crmApi.updateVobStatus(vob.lead_id, vob.id, newStatus)
      // Status-side-effects (lead sync, notifications) run server-side;
      // refetch silently to pick up any derived state.
      fetchData({ silent: true })
    } catch (err: any) {
      // Roll back the optimistic move on failure.
      setVobs(prev => prev.map(v => v.id === vob.id ? { ...v, status: prevStatus } : v))
      setActionError(err?.message || 'Failed to update VOB status')
    }
  }, [draggingVob, fetchData])

  // 30s background poll. Pauses when tab is hidden or the detail drawer
  // is open (don't yank the underlying card list out from under the user
  // while they're editing).
  useEffect(() => {
    const id = setInterval(() => {
      if (document.visibilityState !== 'visible') return
      if (drawerOpenRef.current) return
      if (draggingVob) return
      fetchData({ silent: true })
    }, POLL_INTERVAL_MS)
    return () => clearInterval(id)
  }, [fetchData, draggingVob])

  const activeFilterCount =
    statusSet.size + prioritySet.size + (facilityFilter ? 1 : 0) + (mineOnly ? 1 : 0)

  return (
    <CRMLayout title="VOB Queue" subtitle="Verification of Benefits pipeline">
      {/* ── Metrics Bar ───────────────────────────────────────── */}
      <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-8 gap-3 mb-4">
        <div className="bg-(--surface-2) border border-(--hairline-2) rounded-xl p-4 text-center">
          <p className="text-2xl font-bold text-(--ink)">{metrics?.total ?? '-'}</p>
          <p className="text-xs text-(--ink-soft) mt-1">Total VOBs</p>
        </div>
        {KANBAN_STATUSES.map(s => {
          const cfg = STATUS_CONFIG[s]
          return (
            <button
              key={s}
              onClick={() => toggleStatus(s)}
              className={`bg-(--surface-2) border rounded-xl p-4 text-center transition-colors hover:border-(--accent-line) cursor-pointer ${statusSet.has(s) ? 'border-(--accent-line) ring-1 ring-(--accent-line)' : 'border-(--hairline-2)'}`}
              title={`Filter by ${cfg?.label || s}`}
            >
              <p className={`text-2xl font-bold ${cfg?.color || 'text-(--ink)'}`}>
                {metrics?.by_status?.[s] ?? 0}
              </p>
              <p className="text-xs text-(--ink-soft) mt-1">{cfg?.label || s}</p>
            </button>
          )
        })}
      </div>

      {/* ── Stale banner ─────────────────────────────────────── */}
      {(metrics?.stale_count ?? 0) > 0 && (
        <div className="mb-4 px-4 py-2 bg-(--crit-soft) border border-(--crit-line) rounded-lg flex items-center justify-between text-sm">
          <div className="flex items-center gap-2 text-(--crit)">
            <Flame className="w-4 h-4" />
            <span>
              <strong>{metrics?.stale_count}</strong> open VOB{metrics?.stale_count === 1 ? '' : 's'} pulled more than {STALE_THRESHOLD_HOURS}h ago
            </span>
          </div>
          <button
            onClick={() => updateParams(p => {
              p.set('status', 'sent,in_progress'); p.set('page', '1')
            })}
            className="text-xs text-(--crit) underline hover:text-(--crit)/80"
          >
            Show open
          </button>
        </div>
      )}

      {/* ── Filters Row ───────────────────────────────────────── */}
      <div className="flex items-center gap-3 mb-3 flex-wrap">
        <div className="flex items-center gap-2 text-xs text-(--ink-soft)">
          <Filter className="w-4 h-4" />
          <span>{activeFilterCount > 0 ? `${activeFilterCount} filter${activeFilterCount === 1 ? '' : 's'}` : 'No filters'}</span>
        </div>

        <input
          type="text"
          placeholder="Filter by facility..."
          value={facilityFilter}
          onChange={e => setFacility(e.target.value)}
          className="bg-(--surface-2) border border-(--hairline-2) rounded-lg px-3 py-1.5 text-sm text-(--ink) placeholder-slate-500 w-48"
        />

        {/* Priority chips */}
        <div className="flex items-center gap-1.5">
          {PRIORITY_OPTIONS.map(pri => {
            const count = metrics?.by_priority?.[pri] ?? 0
            const active = prioritySet.has(pri)
            return (
              <button
                key={pri}
                onClick={() => togglePriority(pri)}
                className={`text-xs px-2.5 py-1 rounded-full border transition-colors ${active ? PRIORITY_COLORS[pri] : 'border-(--hairline-2) text-(--ink-soft) hover:text-(--ink)'}`}
              >
                {pri}{count > 0 && <span className="ml-1 opacity-60">{count}</span>}
              </button>
            )
          })}
        </div>

        {currentUserId != null && (
          <button
            onClick={toggleMine}
            className={`text-xs px-3 py-1.5 rounded-full border transition-colors flex items-center gap-1.5 ${mineOnly ? 'border-(--accent-line) text-(--accent) bg-(--accent-soft)' : 'border-(--hairline-2) text-(--ink-soft) hover:text-(--ink)'}`}
            title="Show only VOBs assigned to me"
          >
            <UserIcon className="w-3 h-3" />
            Mine
          </button>
        )}

        {activeFilterCount > 0 && (
          <button
            onClick={clearAllFilters}
            className="text-xs text-(--ink-soft) hover:text-(--ink) underline"
          >
            Clear all
          </button>
        )}

        <div className="ml-auto flex items-center gap-2">
          {lastRefreshedAt && (
            <span className="text-[10px] text-(--ink-mute)">
              Updated {timeAgo(lastRefreshedAt.toISOString())}
            </span>
          )}
          <button
            onClick={() => setView(viewMode === 'kanban' ? 'table' : 'kanban')}
            className="text-xs text-(--accent) hover:text-(--accent) px-3 py-1.5 border border-(--accent-line) rounded-lg"
          >
            {viewMode === 'kanban' ? 'Table View' : 'Kanban View'}
          </button>
          <button
            onClick={() => fetchData()}
            className="text-(--accent) hover:text-(--accent) p-1.5"
            title="Refresh"
          >
            <RefreshCw className={`w-4 h-4 ${isLoading || isRefreshing ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* ── Avg Completion Time ────────────────────────────────── */}
      {metrics?.avg_completion_hours != null && (
        <div className="mb-4 text-xs text-(--ink-soft)">
          Avg completion time: <span className="text-(--accent) font-medium">{metrics.avg_completion_hours}h</span>
        </div>
      )}

      {/* ── Error Banner ─────────────────────────────────────── */}
      {error && (
        <div className="mb-4 px-4 py-3 bg-(--crit-soft) border border-(--crit-line) rounded-lg text-sm text-(--crit)">
          {error}
        </div>
      )}
      {actionError && (
        <div className="mb-4 px-4 py-3 bg-(--warn-soft) border border-(--warn-line) rounded-lg text-sm text-(--warn) flex items-center justify-between">
          <span>{actionError}</span>
          <button onClick={() => setActionError(null)} className="text-(--warn) hover:text-(--ink)">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* ── Content ───────────────────────────────────────────── */}
      {isLoading ? (
        <div className="flex items-center justify-center py-20">
          <RefreshCw className="w-6 h-6 text-(--accent) animate-spin" />
        </div>
      ) : viewMode === 'kanban' ? (
        /* ── Kanban View (drag-to-change-status) ──────────────── */
        <DndContext sensors={dndSensors} onDragStart={handleDragStart} onDragEnd={handleDragEnd}>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 xl:grid-cols-7 gap-4">
            {KANBAN_STATUSES.map(status => {
              const cfg = STATUS_CONFIG[status]
              const StatusIcon = cfg?.icon || ClipboardCheck
              const columnVobs = vobs.filter(v => v.status === status)
              // True org-wide count for this status (under current filters).
              // Differs from columnVobs.length when there are more matches
              // than fit on the current page.
              const totalForStatus = metrics?.by_status?.[status] ?? 0
              const overflow = Math.max(0, totalForStatus - columnVobs.length)

              return (
                <div key={status} className="flex flex-col">
                  <button
                    onClick={() => toggleStatus(status)}
                    className={`flex items-center gap-2 px-3 py-2 rounded-t-xl border text-left w-full ${cfg?.bg || 'bg-(--surface-2) border-(--hairline-2)'} ${statusSet.has(status) ? 'ring-1 ring-(--accent-line)' : ''}`}
                  >
                    <StatusIcon className={`w-4 h-4 ${cfg?.color || 'text-(--ink)'}`} />
                    <span className={`text-sm font-medium ${cfg?.color || 'text-(--ink)'}`}>{cfg?.label || status}</span>
                    <span className="text-xs text-(--ink-mute) ml-auto">{totalForStatus}</span>
                  </button>
                  <KanbanColumn status={status}>
                    {columnVobs.length === 0 ? (
                      <p className="text-xs text-(--ink-mute) text-center py-8">Drop here</p>
                    ) : (
                      <>
                        {columnVobs.map(vob => (
                          <DraggableVOBCard
                            key={vob.id}
                            vob={vob}
                            selected={selectedIds.has(vob.id)}
                            ownedByMe={currentUserId != null && vob.pulled_by_user_id === currentUserId}
                            onOpen={() => setSelectedVob(vob)}
                            onToggleSelect={() => toggleSelected(vob.id)}
                            onClaim={(e) => handleClaim(vob, e)}
                            onUnclaim={(e) => handleUnclaim(vob, e)}
                          />
                        ))}
                        {overflow > 0 && (
                          <button
                            onClick={() => updateParams(p => { p.set('status', status); p.set('page', '1') })}
                            className="w-full text-center text-[11px] text-(--accent) hover:underline py-1.5"
                          >
                            +{overflow} more — filter to view
                          </button>
                        )}
                      </>
                    )}
                  </KanbanColumn>
                </div>
              )
            })}
          </div>
          <DragOverlay>
            {draggingVob ? (
              <DraggableVOBCard
                vob={draggingVob}
                selected={false}
                ownedByMe={currentUserId != null && draggingVob.pulled_by_user_id === currentUserId}
                onOpen={() => {}}
                onToggleSelect={() => {}}
                onClaim={() => {}}
                onUnclaim={() => {}}
                isOverlay
              />
            ) : null}
          </DragOverlay>
        </DndContext>
      ) : (
        /* ── Table View ───────────────────────────────────────── */
        <div className="bg-(--surface-2) border border-(--hairline) rounded-xl overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-(--hairline) text-left">
                <th className="px-3 py-3 w-8">
                  <button
                    onClick={() => {
                      const allSelected = vobs.length > 0 && vobs.every(v => selectedIds.has(v.id))
                      setSelectedIds(allSelected ? new Set() : new Set(vobs.map(v => v.id)))
                    }}
                    className="text-(--ink-mute) hover:text-(--accent)"
                    title="Select all on this page"
                  >
                    {vobs.length > 0 && vobs.every(v => selectedIds.has(v.id))
                      ? <CheckSquare className="w-3.5 h-3.5 text-(--accent)" />
                      : <Square className="w-3.5 h-3.5" />}
                  </button>
                </th>
                <th className="px-4 py-3 text-xs font-medium text-(--ink-soft)">Lead</th>
                <th className="px-4 py-3 text-xs font-medium text-(--ink-soft)">Insurance</th>
                <th className="px-4 py-3 text-xs font-medium text-(--ink-soft)">Facility</th>
                <th className="px-4 py-3 text-xs font-medium text-(--ink-soft)">Coverage</th>
                <th className="px-4 py-3 text-xs font-medium text-(--ink-soft)">Deductible</th>
                <th className="px-4 py-3 text-xs font-medium text-(--ink-soft)">OOP</th>
                <th className="px-4 py-3 text-xs font-medium text-(--ink-soft)">Status</th>
                <th className="px-4 py-3 text-xs font-medium text-(--ink-soft)">Priority</th>
                <th className="px-4 py-3 text-xs font-medium text-(--ink-soft)">Pulled</th>
              </tr>
            </thead>
            <tbody>
              {vobs.length === 0 ? (
                <tr>
                  <td colSpan={10} className="px-4 py-12 text-center text-(--ink-mute)">No VOB records found</td>
                </tr>
              ) : (
                vobs.map(vob => {
                  const cfg = STATUS_CONFIG[vob.status]
                  const stale = isStale(vob)
                  const ageH = hoursSince(vob.pulled_at)
                  const selected = selectedIds.has(vob.id)
                  return (
                    <tr
                      key={vob.id}
                      onClick={() => setSelectedVob(vob)}
                      className={`border-b border-(--hairline-2)/20 hover:bg-(--surface-3)/20 cursor-pointer ${stale ? 'bg-(--crit-soft)/10' : ''} ${selected ? 'bg-(--accent-soft)/10' : ''}`}
                    >
                      <td className="px-3 py-3 w-8" onClick={(e) => e.stopPropagation()}>
                        <button
                          onClick={() => toggleSelected(vob.id)}
                          className="text-(--ink-mute) hover:text-(--accent)"
                        >
                          {selected
                            ? <CheckSquare className="w-3.5 h-3.5 text-(--accent)" />
                            : <Square className="w-3.5 h-3.5" />}
                        </button>
                      </td>
                      <td className="px-4 py-3">
                        <p className="text-(--ink) font-medium flex items-center gap-1.5">
                          {vob.display_name || vob.patient_name || vob.lead_name || `Lead #${vob.lead_id}`}
                          {stale && <Flame className="w-3 h-3 text-(--crit)" />}
                        </p>
                        {vob.lead_phone && <p className="text-xs text-(--ink-mute)">{vob.lead_phone}</p>}
                      </td>
                      <td className="px-4 py-3 text-(--ink-soft)">{vob.insurance_display_name || vob.insurance_provider || '-'}</td>
                      <td className="px-4 py-3 text-(--ink-soft)">{vob.facility_name || '-'}</td>
                      <td className="px-4 py-3">
                        {(vob.matched_plan_status || vob.is_active != null) ? (
                          <span
                            className={`text-xs px-2 py-0.5 rounded ${
                              vob.is_active === true ? 'bg-(--ok-soft) text-(--ok)' :
                              vob.is_active === false ? 'bg-(--crit-soft) text-(--crit)' :
                              'bg-(--warn-soft) text-(--warn)'
                            }`}
                            title={vob.matched_plan_status ? `Plan status: ${vob.matched_plan_status}` : undefined}
                          >
                            {vob.matched_plan_status || (vob.is_active ? 'Active' : 'Inactive')}
                          </span>
                        ) : '-'}
                      </td>
                      <td className="px-4 py-3 text-xs text-(--ink-soft)" title="Remaining of plan total">
                        {fmtRemaining(vob.deductible_remaining, vob.deductible) || '-'}
                      </td>
                      <td className="px-4 py-3 text-xs text-(--ink-soft)" title="Remaining of plan total">
                        {fmtRemaining(vob.oop_remaining, vob.out_of_pocket_max) || '-'}
                      </td>
                      <td className="px-4 py-3">
                        <span className={`text-xs px-2 py-1 rounded border ${cfg?.bg || ''} ${cfg?.color || 'text-(--ink)'}`}>
                          {cfg?.label || vob.status}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        {vob.file_priority ? (
                          <span className={`text-xs px-2 py-0.5 rounded border ${PRIORITY_COLORS[vob.file_priority] || ''}`}>
                            {vob.file_priority}
                          </span>
                        ) : '-'}
                      </td>
                      <td className={`px-4 py-3 text-xs ${ageColor(ageH, OPEN_STATUSES.has(vob.status))}`}>
                        {timeAgo(vob.pulled_at)}
                      </td>
                    </tr>
                  )
                })
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* ── Pagination ────────────────────────────────────────── */}
      {total > PAGE_SIZE && (
        <div className="flex justify-center items-center gap-3 mt-4">
          <button
            disabled={page <= 1}
            onClick={() => setPage(page - 1)}
            className="px-3 py-1 text-sm text-(--ink-soft) hover:text-(--ink) disabled:opacity-30"
          >
            Previous
          </button>
          <span className="text-sm text-(--ink-soft) py-1">
            Page {page} of {Math.ceil(total / PAGE_SIZE)}
          </span>
          <button
            disabled={page * PAGE_SIZE >= total}
            onClick={() => setPage(page + 1)}
            className="px-3 py-1 text-sm text-(--ink-soft) hover:text-(--ink) disabled:opacity-30"
          >
            Next
          </button>
        </div>
      )}
      {/* ── Bulk-action Toolbar ──────────────────────────────── */}
      {selectedIds.size > 0 && (
        <div className="fixed bottom-6 left-1/2 transform -translate-x-1/2 z-50">
          <div className="bg-(--surface) border border-(--hairline-2)/60 rounded-full shadow-2xl shadow-black/30 px-6 py-3 flex items-center gap-4">
            <div className="flex items-center gap-2 pr-4 border-r border-(--hairline-2)">
              <CheckSquare className="h-5 w-5 text-(--accent)" />
              <span className="text-(--ink) font-medium">
                {selectedIds.size} VOB{selectedIds.size !== 1 ? 's' : ''} selected
              </span>
            </div>
            <button
              onClick={handleBulkClaim}
              className="flex items-center gap-2 px-4 py-2 bg-(--accent-soft) hover:bg-(--accent-soft)/70 text-(--accent) rounded-full transition-colors"
            >
              <UserPlus className="h-4 w-4" />
              <span>Claim {selectedIds.size}</span>
            </button>
            <button
              onClick={clearSelection}
              className="p-2 hover:bg-(--surface-3) rounded-full transition-colors"
              title="Clear selection"
            >
              <X className="h-5 w-5 text-(--ink-soft) hover:text-(--ink)" />
            </button>
          </div>
        </div>
      )}

      {/* ── VOB Detail Drawer ─────────────────────────────────── */}
      <VOBDetailDrawer
        open={!!selectedVob}
        onClose={() => setSelectedVob(null)}
        vobId={selectedVob?.id ?? null}
        leadId={selectedVob?.lead_id ?? null}
        onUpdate={() => { fetchData(); setSelectedVob(null) }}
      />
    </CRMLayout>
  )
}
