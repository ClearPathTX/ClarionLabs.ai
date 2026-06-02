import { useEffect, useMemo, useState, useCallback, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Search,
  Plus,
  Tag,
  RefreshCw,
  Trophy,
  ChevronDown,
  ChevronRight,
  Filter,
  LayoutGrid,
  List,
  Phone,
  UserPlus,
  Globe,
  MessageSquare,
  Megaphone,
  Users,
  Zap,
  Clock,
  Flame,
  Moon,
  Activity,
  X,
} from 'lucide-react'
import { DndContext, DragOverlay, closestCenter, PointerSensor, useSensor, useSensors, useDroppable, type DragStartEvent, type DragEndEvent } from '@dnd-kit/core'
import { useDraggable } from '@dnd-kit/core'
import { CRMLayout, getCrmBase } from '../components/crm'
import CreateLeadModal from '../components/crm/CreateLeadModal'
import LeadsFilterDrawer, {
  countActiveLeadFilters,
  buildLeadFilterChips,
  type OwnerOption,
} from '../components/crm/LeadsFilterDrawer'
import LeadsViewSwitcher from '../components/crm/LeadsViewSwitcher'
import { crmApi } from '../services/crmApi'
import type {
  OpportunityItem, TeamMember, PicklistValue,
  LeadsAdvancedFilters, CRMListView,
} from '../services/crmApi'
import { authApi } from '../services/authApi'
import { usePicklists } from '../hooks/usePicklists'
import { useDebouncedValue } from '../hooks/useDebouncedValue'

/** Strip empty/undefined keys + sort arrays so filter_json + the SWR cache key
 *  stay stable (set-equal filters don't fork the cache). */
function compactFilters(f: LeadsAdvancedFilters): LeadsAdvancedFilters {
  const out: LeadsAdvancedFilters = {}
  ;(Object.keys(f) as (keyof LeadsAdvancedFilters)[]).forEach(k => {
    const v = f[k]
    if (v === undefined || v === null || v === '') return
    if (Array.isArray(v) && v.length === 0) return
    // @ts-expect-error index assignment across the union
    out[k] = Array.isArray(v) ? [...v].sort() : v
  })
  return out
}

// ---------------------------------------------------------------------------
// Pipeline stage helpers — derived from org picklists at render time.
// Opportunities use stage_name directly (no status mapping needed).
// ---------------------------------------------------------------------------

const FALLBACK_STAGES = ['Pending VOB', 'Needs Assessment', 'Approved to Admit', 'Rebook', 'Pending Admit', 'Admitted', 'Long Term Follow Up']

function buildStageMaps(pipelineValues: PicklistValue[]) {
  if (!pipelineValues.length) {
    return {
      STAGES: FALLBACK_STAGES,
      STAGE_COLORS: {} as Record<string, string>,
      STAGE_BG: {} as Record<string, string>,
    }
  }

  const STAGES = pipelineValues.map(v => v.label)
  const STAGE_COLORS: Record<string, string> = {}
  const STAGE_BG: Record<string, string> = {}

  for (const v of pipelineValues) {
    if (v.color) STAGE_COLORS[v.label] = v.color
    const border = v.metadata_json?.border_color as string | undefined
    if (border) STAGE_BG[v.label] = border
  }

  return { STAGES, STAGE_COLORS, STAGE_BG }
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

// 2026-05-28 — F3 (CRM_CLIENT_FEEDBACK): the Salesforce sync imports
// many records with the literal " Lead Conversion" suffix appended to the
// name (e.g. "Jasminka Karalic Lead Conversion"). The client asked for
// that suffix to disappear from the list view. Stripped on display only —
// underlying DB value is untouched so re-sync from Salesforce doesn't
// fight us. Case-insensitive + trims trailing whitespace.
const stripLeadConversionSuffix = (s: string): string =>
  s.replace(/\s*-\s*Lead Conversion\s*$/i, '')
   .replace(/\s+Lead Conversion\s*$/i, '')
   .trim()

const prospectName = (opp: OpportunityItem) => {
  const raw = opp.name || opp.contact_name || `Lead ${opp.id.slice(0, 8)}`
  return stripLeadConversionSuffix(raw)
}

/**
 * Convert a raw lead `status` into a human-readable label.
 * Used as a fallback when `stage_name` is null (e.g. prospect-status leads
 * that aren't in the pipeline picklist). Previously the column displayed
 * STAGES[0] ("Pending VOB") regardless of the underlying status, which made
 * `prospect` and `disqualified` rows look identical to "Pending VOB" rows.
 */
const formatStatusAsLabel = (status: string | null | undefined): string => {
  if (!status) return ''
  return status
    .split('_')
    .map(w => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ')
}

/**
 * Humanize a stage label. Backend sometimes returns `stage_name` already-
 * formatted ("Needs F/U", "Pending VOB") and sometimes raw ("ltfu_potential",
 * "mhs_facility_call"). Detect the raw form (underscore or all-lowercase)
 * and run it through the snake_case → Title Case converter. Leaves already-
 * formatted labels untouched.
 */
const humanizeStage = (raw: string): string => {
  if (!raw) return raw
  if (raw.includes('_') || raw === raw.toLowerCase()) {
    return formatStatusAsLabel(raw)
  }
  return raw
}

const formatAmount = (amount: number | null) => {
  if (!amount) return null
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(amount)
}

/** Compute days since a timestamp (e.g. days in current stage or days since last activity). */
const daysSince = (dateStr: string | null | undefined): number | null => {
  if (!dateStr) return null
  const then = new Date(dateStr).getTime()
  if (isNaN(then)) return null
  const now = Date.now()
  return Math.max(0, Math.floor((now - then) / 86_400_000))
}

/**
 * Format a DB timestamp (e.g. created_at) as Eastern date + time.
 *
 * The backend serializes these columns with .isoformat() and NO timezone
 * suffix — they're UTC-naive. `new Date("2026-06-01T18:30:00")` would parse
 * that as the browser's LOCAL zone, which is wrong. So we append 'Z' (when no
 * offset is present) to force UTC, then render in America/New_York — which
 * auto-handles EST/EDT. Returns '—' for null/garbage.
 */
const EASTERN_FMT = new Intl.DateTimeFormat('en-US', {
  timeZone: 'America/New_York',
  month: 'short', day: 'numeric', year: 'numeric',
  hour: 'numeric', minute: '2-digit', hour12: true,
})
const formatEastern = (dateStr: string | null | undefined): string => {
  if (!dateStr) return '—'
  // Add 'Z' only when the string carries no timezone designator already.
  const hasTz = /[zZ]|[+-]\d{2}:?\d{2}$/.test(dateStr)
  const d = new Date(hasTz ? dateStr : `${dateStr}Z`)
  if (isNaN(d.getTime())) return '—'
  return EASTERN_FMT.format(d) + ' ET'
}


/** Lead source icon. Returns null for unknown/null sources so the cell
 *  falls back to the sibling text without a misleading Plus glyph. */
const LeadSourceIcon = ({ source }: { source: string | null }) => {
  const cls = 'w-3 h-3'
  const s = (source || '').toLowerCase()
  if (!s) return null
  switch (s) {
    case 'google ads': return <Globe className={`${cls} text-(--accent)`} />
    case 'meta ads': return <Megaphone className={`${cls} text-(--accent-2)`} />
    case 'referral': return <Users className={`${cls} text-(--warn)`} />
    case 'inbound call': return <Phone className={`${cls} text-(--ok)`} />
    case 'website': case 'web form': return <Zap className={`${cls} text-(--accent)`} />
    case 'sms': case 'text': return <MessageSquare className={`${cls} text-(--accent-2)`} />
    default: return null
  }
}

/** Tiny owner avatar (initials circle) */
const MiniAvatar = ({ name }: { name: string }) => {
  const initials = name
    .split(' ')
    .map(w => w[0])
    .filter(Boolean)
    .slice(0, 2)
    .join('')
    .toUpperCase()

  // deterministic hue from name
  let hash = 0
  for (let i = 0; i < name.length; i++) hash = name.charCodeAt(i) + ((hash << 5) - hash)
  const hue = Math.abs(hash) % 360

  return (
    <div
      className="w-5 h-5 rounded-full flex items-center justify-center text-[8px] font-bold text-(--ink) shrink-0"
      style={{ backgroundColor: `hsl(${hue}, 55%, 45%)` }}
      title={name}
    >
      {initials || '?'}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Quick filter types
// ---------------------------------------------------------------------------
type QuickFilter = 'all' | 'mine' | 'overdue' | 'hotlist' | 'no_activity'

// ---------------------------------------------------------------------------
// Stage Summary Bar
// ---------------------------------------------------------------------------
const STAGE_BAR_COLORS = [
  'bg-(--accent)', 'bg-(--warn)', 'bg-(--ok)', 'bg-violet-500',
  'bg-(--accent-2)', 'bg-(--accent)', 'bg-(--warn-soft)0',
]

const StageSummaryBar = ({ stages, oppsByStage }: { stages: string[]; oppsByStage: Record<string, OpportunityItem[]> }) => {
  const totalOpps = stages.reduce((sum, s) => sum + (oppsByStage[s]?.length || 0), 0)
  if (totalOpps === 0) return null

  return (
    <div className="mb-3 rounded-lg border border-(--hairline) bg-(--surface-2) px-4 py-3">
      <div className="flex items-center gap-3 mb-2">
        <span className="text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium">Pipeline Distribution</span>
        <span className="text-[10px] text-(--ink-mute)">{totalOpps} total</span>
      </div>
      {/* Stacked bar */}
      <div className="flex h-3 rounded-full overflow-hidden bg-(--surface)">
        {stages.map((stage, idx) => {
          const count = oppsByStage[stage]?.length || 0
          if (count === 0) return null
          const pct = (count / totalOpps) * 100
          return (
            <div
              key={stage}
              className={`${STAGE_BAR_COLORS[idx % STAGE_BAR_COLORS.length]} transition-all relative group`}
              style={{ width: `${pct}%`, minWidth: count > 0 ? '4px' : 0 }}
              title={`${stage}: ${count}`}
            >
              {/* Tooltip on hover */}
              <div className="absolute bottom-full left-1/2 -translate-x-1/2 mb-1.5 hidden group-hover:block z-50 pointer-events-none">
                <div className="bg-(--surface-2) border border-(--hairline-2) rounded-md px-2 py-1 text-[10px] text-(--ink) whitespace-nowrap shadow-lg">
                  {stage}: {count} ({pct.toFixed(0)}%)
                </div>
              </div>
            </div>
          )
        })}
      </div>
      {/* Legend */}
      <div className="flex flex-wrap gap-x-4 gap-y-1 mt-2">
        {stages.map((stage, idx) => {
          const count = oppsByStage[stage]?.length || 0
          if (count === 0) return null
          return (
            <div key={stage} className="flex items-center gap-1.5">
              <div className={`w-2 h-2 rounded-full ${STAGE_BAR_COLORS[idx % STAGE_BAR_COLORS.length]}`} />
              <span className="text-[10px] text-(--ink-soft)">{stage}</span>
              <span className="text-[10px] text-(--ink-mute) font-medium">{count}</span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Kanban Components
// ---------------------------------------------------------------------------

const KanbanColumn = ({
  stage,
  color,
  border,
  children,
  count,
  totalValue,
}: {
  stage: string
  color: string
  border: string
  children: React.ReactNode
  count: number
  totalValue: string | null
}) => {
  const { setNodeRef, isOver } = useDroppable({ id: stage })
  return (
    <div
      ref={setNodeRef}
      className={`flex flex-col min-w-[240px] max-w-[290px] flex-1 rounded-lg border ${border} bg-(--surface) transition-colors ${isOver ? 'bg-(--accent-soft) border-(--accent-line)' : ''}`}
    >
      <div className="px-3 py-2.5 border-b border-(--hairline)">
        <div className="flex items-center justify-between">
          <span className={`text-[10px] font-medium px-2 py-0.5 rounded-md border ${color}`}>{stage}</span>
          <span className="text-[10px] text-(--ink-mute) font-medium">{count}</span>
        </div>
        {totalValue && (
          <div className="mt-1 text-[10px] text-(--ink-mute)">
            {totalValue}
          </div>
        )}
      </div>
      <div className="flex-1 p-2 space-y-1.5 overflow-y-auto min-h-0">
        {children}
      </div>
    </div>
  )
}

const KanbanCard = ({
  opp,
  onClick,
  ownerName,
  daysInStage,
  onCall,
  onAdvance,
  onAssign,
  nextStageName,
}: {
  opp: OpportunityItem
  onClick: () => void
  ownerName: string
  daysInStage: number | null
  onCall: () => void
  onAdvance: () => void
  onAssign: () => void
  nextStageName: string | null
}) => {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id: opp.id })
  const name = prospectName(opp)
  const amount = formatAmount(opp.amount)

  return (
    <div
      ref={setNodeRef}
      {...listeners}
      {...attributes}
      className={`group rounded-md border border-(--hairline) bg-(--surface-2) p-2.5 cursor-grab active:cursor-grabbing hover:border-(--accent-line) transition-all relative ${isDragging ? 'opacity-40' : ''}`}
    >
      {/* Inline quick actions */}
      <div className="absolute top-1.5 right-1.5 flex sm:hidden sm:group-hover:flex items-center gap-0.5 bg-(--surface)/90 rounded-md border border-(--hairline) px-1 py-0.5 shadow-lg z-10">
        {opp.contact_phone && (
          <button
            onClick={(e) => { e.stopPropagation(); onCall() }}
            onPointerDown={(e) => e.stopPropagation()}
            className="p-1 rounded hover:bg-(--accent-soft) text-(--ink-soft) hover:text-(--accent) transition-colors"
            title="Call"
          >
            <Phone className="w-3 h-3" />
          </button>
        )}
        {nextStageName && (
          <button
            onClick={(e) => { e.stopPropagation(); onAdvance() }}
            onPointerDown={(e) => e.stopPropagation()}
            className="p-1 rounded hover:bg-(--warn-soft) text-(--ink-soft) hover:text-(--warn) transition-colors"
            title={`Advance to ${nextStageName}`}
          >
            <ChevronRight className="w-3 h-3" />
          </button>
        )}
        <button
          onClick={(e) => { e.stopPropagation(); onAssign() }}
          onPointerDown={(e) => e.stopPropagation()}
          className="p-1 rounded hover:bg-(--accent-2-soft) text-(--ink-soft) hover:text-(--accent-2) transition-colors"
          title="Assign Owner"
        >
          <UserPlus className="w-3 h-3" />
        </button>
      </div>

      {/* Card content */}
      <div className="flex items-start gap-2" onClick={onClick}>
        <div className={`w-2 h-2 rounded-full mt-1 shrink-0 ${opp.is_won ? 'bg-(--ok)' : opp.is_closed ? 'bg-gray-500' : 'bg-(--accent)'}`} />
        <div className="flex-1 min-w-0">
          <p className="text-xs font-medium text-(--accent) truncate" title={name}>{name}</p>
          {opp.facility_name && <p className="text-[10px] text-(--ink-soft) truncate mt-0.5" title={opp.facility_name}>{opp.facility_name}</p>}

          {amount && (
            <p className="text-[10px] text-(--ok) font-medium mt-0.5">{amount}</p>
          )}

          <div className="flex items-center gap-1.5 mt-1.5 flex-wrap">
            <LeadSourceIcon source={opp.lead_source} />
            {opp.contact_phone && <span className="text-[9px] text-(--ink-mute) truncate" title={opp.contact_phone}>{opp.contact_phone}</span>}
            {opp.is_won && <span className="text-[9px] px-1.5 py-0.5 rounded-full bg-(--ok-soft) text-(--ok)">Won</span>}
            {opp.probability != null && !opp.is_closed && (
              <span className="text-[9px] text-(--ink-mute)">{opp.probability}%</span>
            )}
          </div>

          <div className="flex items-center justify-between mt-1.5">
            {daysInStage !== null && (
              <span className={`text-[9px] flex items-center gap-0.5 ${daysInStage > 14 ? 'text-(--accent-2)' : daysInStage > 7 ? 'text-(--warn)' : 'text-(--ink-mute)'}`}>
                <Clock className="w-2.5 h-2.5" />
                {daysInStage}d
              </span>
            )}
            {ownerName !== '\u2014' && <MiniAvatar name={ownerName} />}
          </div>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Assign Owner Dropdown (inline)
// ---------------------------------------------------------------------------
const AssignOwnerDropdown = ({
  teamMembers,
  onSelect,
  onClose,
  position,
}: {
  teamMembers: TeamMember[]
  onSelect: (userId: number) => void
  onClose: () => void
  position: { x: number; y: number }
}) => {
  return (
    <div
      className="fixed inset-0 z-[90]"
      onClick={onClose}
    >
      <div
        className="absolute z-[91] w-56 rounded-lg border border-(--hairline-2) bg-(--surface-2) shadow-xl shadow-black/40 py-1 max-h-60 overflow-y-auto"
        style={{ top: position.y, left: position.x }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-3 py-1.5 text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium border-b border-(--hairline)">
          Assign Owner
        </div>
        {teamMembers.length === 0 && (
          <div className="px-3 py-2 text-xs text-(--ink-mute)">No team members found</div>
        )}
        {teamMembers.map((m) => {
          const name = [m.first_name, m.last_name].filter(Boolean).join(' ') || m.email
          return (
            <button
              key={m.user_id}
              onClick={() => onSelect(m.user_id)}
              className="w-full px-3 py-1.5 text-left text-xs text-(--ink-soft) hover:bg-(--surface-3) hover:text-(--ink) flex items-center gap-2 transition-colors"
            >
              <MiniAvatar name={name} />
              <span className="truncate">{name}</span>
            </button>
          )
        })}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Stale-While-Revalidate cache for the leads list
// ---------------------------------------------------------------------------
// Module-scoped so it survives tab-switch unmount/remount. Each unique
// filter signature gets its own entry; entries expire after 60s. On tab
// return, the cached payload renders instantly while a fresh fetch goes
// out in background and replaces it when it lands. This is the React Query
// model in ~25 lines without adding a dep.
//
// Importantly: cache only stores the LIST itself (rows + total). The
// AbortController stays untouched — fresh fetches still cancel each other.

type LeadsListCacheEntry = {
  data: import('../services/crmApi').OpportunitiesListResponse
  cachedAt: number
}
const LEADS_LIST_CACHE = new Map<string, LeadsListCacheEntry>()
const LEADS_LIST_CACHE_TTL_MS = 60_000

function buildLeadsCacheKey(filters: import('../services/crmApi').OpportunitiesFilters): string {
  // Order keys deterministically so the same filter set always hits the
  // same key regardless of how the object was constructed.
  const keys = Object.keys(filters).sort() as Array<keyof typeof filters>
  return keys.map(k => `${k}=${filters[k] ?? ''}`).join('|')
}

function readLeadsCache(key: string): LeadsListCacheEntry | null {
  const entry = LEADS_LIST_CACHE.get(key)
  if (!entry) return null
  if (Date.now() - entry.cachedAt > LEADS_LIST_CACHE_TTL_MS) {
    LEADS_LIST_CACHE.delete(key)
    return null
  }
  return entry
}

function writeLeadsCache(key: string, data: LeadsListCacheEntry['data']): void {
  LEADS_LIST_CACHE.set(key, { data, cachedAt: Date.now() })
  // Cap the map at 20 entries so a heavy-typing rep doesn't bloat memory.
  if (LEADS_LIST_CACHE.size > 20) {
    const oldestKey = LEADS_LIST_CACHE.keys().next().value
    if (oldestKey) LEADS_LIST_CACHE.delete(oldestKey)
  }
}

// Invalidate every cached page after a mutation. Called from the
// claim/stage-change/assign handlers below so the next tab-switch
// fetches fresh data instead of showing the pre-mutation snapshot.
function invalidateLeadsCache(): void {
  LEADS_LIST_CACHE.clear()
}

// ---------------------------------------------------------------------------
// Main Component
// ---------------------------------------------------------------------------

export const Leads = () => {
  const navigate = useNavigate()
  const crmBase = getCrmBase()
  const { getOptions } = usePicklists()

  const { STAGES, STAGE_COLORS, STAGE_BG } = useMemo(
    () => buildStageMaps(getOptions('pipeline_stage')),
    [getOptions],
  )

  const [opps, setOpps] = useState<OpportunityItem[]>([])
  const [total, setTotal] = useState(0)
  // 2026-05-28 — duplicates hidden count from server when dedup is on.
  // Surfaced as "X duplicates hidden" badge so reps know there are more
  // rows behind the dedup veil.
  const [duplicatesHidden, setDuplicatesHidden] = useState(0)
  // Dedup toggle. Defaults to true (most reps want unique-person view).
  // Persisted in localStorage so a rep's preference survives refresh.
  const [dedup, setDedup] = useState<boolean>(() => {
    try { return localStorage.getItem('crm.leads.dedup') !== 'false' }
    catch { return true }
  })
  const [page, setPage] = useState(1)
  const [pageSize] = useState(50)
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  // 300ms debounce so typing doesn't fire one API call per keystroke.
  // Server-side search reaches all 388k prospects, not just the 50 on
  // screen — typing 'kim burbank' returns Kim regardless of which page
  // they sit on.
  const debouncedSearch = useDebouncedValue(search, 300)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  // Tracks opp ids mid-claim so the button can disable/show a spinner and
  // a double-click can't fire two requests.
  const [claimingIds, setClaimingIds] = useState<Set<string>>(new Set())
  // The list is fetched newest-first with no view filter — calling it
  // "Recently Viewed" was misleading reps into thinking it was a curated
  // personal list and missing fresh CTM/Meta intake. Label matches what we
  // actually serve.
  // Sort label honesty (CRM_CLIENT_FEEDBACK 2026-05-28): list excludes
  // intake-stage `prospect` records (those live on the Prospects intake page),
  // so calling it "All Leads" was misleading. "Leads in Pipeline" is what
  // the endpoint actually returns.
  const [viewName] = useState('Leads in Pipeline · Newest First')
  const [showCreate, setShowCreate] = useState(false)
  // Auto-refresh state — surfaced in the toolbar so reps see freshness +
  // a "+N new" badge when polling detects fresh intake.
  const [lastRefreshedAt, setLastRefreshedAt] = useState<Date | null>(null)
  const [newSinceLastRefresh, setNewSinceLastRefresh] = useState(0)
  const [teamMembers, setTeamMembers] = useState<TeamMember[]>([])
  const [viewMode, setViewMode] = useState<'list' | 'kanban'>('list')
  const [draggedOpp, setDraggedOpp] = useState<OpportunityItem | null>(null)
  // Persist the active quick filter across navigation (e.g. click a lead in
  // Hotlist → back returns to Hotlist, not All). sessionStorage so it survives
  // remounts within the tab but resets on a fresh session.
  const [quickFilter, setQuickFilter] = useState<QuickFilter>(() => {
    try {
      const v = sessionStorage.getItem('crm.leads.quickFilter') as QuickFilter | null
      return v && ['all', 'mine', 'overdue', 'hotlist', 'no_activity'].includes(v) ? v : 'all'
    } catch { return 'all' }
  })
  useEffect(() => {
    try { sessionStorage.setItem('crm.leads.quickFilter', quickFilter) } catch { /* ignore */ }
  }, [quickFilter])
  const [hoveredRow, setHoveredRow] = useState<string | null>(null)
  const [assignDropdown, setAssignDropdown] = useState<{ oppId: string; x: number; y: number } | null>(null)
  // Server-side sort. Default = lead_created_at desc so the newest leads
  // (by source origin date) show first. We deliberately do NOT default to
  // `created_at` because that clusters around bulk-import wall time (e.g.
  // Flagler's May 17 Salesforce backfill dropped ~388k rows at the same
  // minute, burying genuine new CTM/Meta intake). `lead_created_at`
  // retains the true origin timestamp on both backfilled rows and newly
  // created intake rows. Toggling the same column flips order; switching
  // to a new column resets to desc. Column → backend key mapping at
  // SORTABLE_COLUMNS below.
  const [sortBy, setSortBy] = useState<string>('lead_created_at')
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc')
  const toggleSort = (col: string) => {
    if (sortBy === col) {
      setSortOrder(o => o === 'desc' ? 'asc' : 'desc')
    } else {
      setSortBy(col)
      setSortOrder('desc')
    }
  }
  const sortIndicator = (col: string) =>
    sortBy === col ? (sortOrder === 'desc' ? ' ↓' : ' ↑') : ''

  const currentUser = useMemo(() => authApi.getUser(), [])
  const currentUserId = currentUser ? Number(currentUser.id) : null
  // Admin = org owner/admin (membership role) or legacy admin/owner role.
  // Matches the backend is_admin_user gate that protects Hotlist edits.
  const isAdmin = useMemo(() => {
    const mRole = currentUser?.membership?.role
    if (mRole === 'owner' || mRole === 'admin') return true
    return currentUser?.role === 'admin' || currentUser?.role === 'owner'
  }, [currentUser])

  // --- Advanced filters + saved views (2026-06-01) ---
  // advFilters + activeViewId persist in sessionStorage so they survive
  // navigating into a lead and back (otherwise the list reset to unfiltered).
  const [advFilters, setAdvFilters] = useState<LeadsAdvancedFilters>(() => {
    try {
      const raw = sessionStorage.getItem('crm.leads.advFilters')
      return raw ? JSON.parse(raw) as LeadsAdvancedFilters : {}
    } catch { return {} }
  })
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [savedViews, setSavedViews] = useState<CRMListView[]>([])
  const [activeViewId, setActiveViewId] = useState<number | null>(() => {
    try {
      const raw = sessionStorage.getItem('crm.leads.activeViewId')
      return raw ? Number(raw) : null
    } catch { return null }
  })
  const [filterOptions, setFilterOptions] = useState<{ sources: string[]; states: string[] }>({ sources: [], states: [] })
  const didApplyDefaultView = useRef(false)
  useEffect(() => {
    try { sessionStorage.setItem('crm.leads.advFilters', JSON.stringify(advFilters)) } catch { /* ignore */ }
  }, [advFilters])
  useEffect(() => {
    try {
      if (activeViewId == null) sessionStorage.removeItem('crm.leads.activeViewId')
      else sessionStorage.setItem('crm.leads.activeViewId', String(activeViewId))
    } catch { /* ignore */ }
  }, [activeViewId])
  const activeFilterCount = useMemo(() => countActiveLeadFilters(advFilters), [advFilters])
  // The active view is "dirty" when current filters/sort differ from what's saved.
  const activeView = useMemo(() => savedViews.find(v => v.id === activeViewId) ?? null, [savedViews, activeViewId])
  const viewDirty = useMemo(() => {
    if (!activeView) return false
    const savedFilters = compactFilters((activeView.filter_json || {}) as LeadsAdvancedFilters)
    const curFilters = compactFilters(advFilters)
    const sameFilters = JSON.stringify(savedFilters) === JSON.stringify(curFilters)
    const sameSort = (activeView.sort_by ?? 'lead_created_at') === sortBy && (activeView.sort_order ?? 'desc') === sortOrder
    return !(sameFilters && sameSort)
  }, [activeView, advFilters, sortBy, sortOrder])

  const totalPages = Math.max(1, Math.ceil(total / pageSize))

  // Active AbortController for the in-flight list query. Each new fetch
  // cancels the previous one — without this, fast typing or filter toggles
  // queue multiple 3-4s queries that React waits for in order, making the
  // page feel frozen. Persists across renders via useRef.
  const fetchAbortRef = useRef<AbortController | null>(null)

  // `silent=true` skips the loading spinner so the 30s polling doesn't
  // flash the list every cycle.
  const fetchData = async ({ silent = false }: { silent?: boolean } = {}) => {
    // Cancel any in-flight request before starting a new one. The old
    // fetch's catch handler will see a DOMException with name='AbortError'
    // and bail out without touching state.
    fetchAbortRef.current?.abort()
    const ac = new AbortController()
    fetchAbortRef.current = ac

    const filters = {
      page,
      page_size: pageSize,
      search: debouncedSearch.trim() || undefined,
      sort_by: sortBy,
      sort_order: sortOrder,
      dedup,
      hotlist: quickFilter === 'hotlist',
      // Advanced filters from the drawer (compacted so set-equal filters share
      // a cache key). Arrays serialize comma-joined in buildLeadsCacheKey.
      ...compactFilters(advFilters),
    }
    const cacheKey = buildLeadsCacheKey(filters)

    // SWR: if we have a fresh cached payload for this exact filter
    // signature, render it immediately and DON'T show the spinner. The
    // background fetch still runs and replaces the list when it lands.
    // Saves the 3-4s blank-list-with-spinner whenever a rep returns to
    // the leads page from a detail view or another tab.
    const cached = readLeadsCache(cacheKey)
    if (cached && !silent) {
      setOpps(cached.data.opportunities)
      setTotal(cached.data.total)
      setDuplicatesHidden(cached.data.duplicates_hidden ?? 0)
      // Loading stays false — instant render. The fresh fetch below
      // updates the list in place when it arrives.
      setLoading(false)
    } else if (!silent) {
      setLoading(true)
    }

    try {
      const previousTopId = opps[0]?.id
      const previousTotal = total
      const [res, team] = await Promise.all([
        // Default sort is last_activity_at desc so repeat callers (CTM webhook
        // dedup bumps last_activity_at, not created_at) surface at the top
        // instead of getting buried under brand-new intake. User can override
        // via clickable column headers — see toggleSort + <th onClick> below.
        crmApi.getPipelineLeads(filters, ac.signal),
        crmApi.getTeamMembers().catch(() => [] as TeamMember[]),
      ])
      // Bail if our request was aborted between issuing the fetch and
      // resolving — another fetchData already kicked off, its results
      // are the authoritative ones, and updating state here would
      // overwrite them with stale data.
      if (ac.signal.aborted) return
      setOpps(res.opportunities)
      setTotal(res.total)
      setDuplicatesHidden(res.duplicates_hidden ?? 0)
      setTeamMembers(team)
      // Write the fresh payload to the SWR cache so the next visit to
      // this filter signature renders instantly. Only stores when the
      // current fetch was the active one (defensive — abort check above
      // already gates this, but cheap to double-check).
      //
      // 2026-05-29: skip caching empty results. An empty payload caches
      // the LACK of a match, which is a much worse outcome than a missing
      // cache entry — if data is later added (e.g., a hash backfill
      // populates dedup keys that previously hid a row), the next visit
      // would still see the cached empty list for up to 60s. Better to
      // re-fetch every time and pay the network cost for the rare empty-
      // search case.
      if (res.opportunities.length > 0) {
        writeLeadsCache(cacheKey, res)
      }
      // For silent (poll) refreshes, surface a "+N new" pill when the
      // top-of-list ID changed AND the total grew — both axes must move
      // before we count it as fresh arrivals, which excludes ordinary edits.
      if (silent && previousTopId && previousTopId !== res.opportunities[0]?.id) {
        setNewSinceLastRefresh(Math.max(0, res.total - previousTotal))
      }
      setLastRefreshedAt(new Date())
    } catch (err: unknown) {
      // Swallow AbortError silently — it means our own .abort() above
      // killed this request because a fresher one started. Anything else
      // bubbles up via the loading spinner clearing and a console error.
      if (err instanceof DOMException && err.name === 'AbortError') return
      console.error('[Opportunities] fetchData failed:', err)
    } finally {
      // Only clear loading if this fetch is still the active one. If a
      // newer fetch started, IT controls the spinner state — clearing
      // it here would briefly flash the empty state between cancellation
      // and the new fetch resolving.
      if (!silent && fetchAbortRef.current === ac) setLoading(false)
    }
  }

  // Reset to page 1 when search changes so users always see the first
  // slice of matches, not "page 7 of the old result set".
  //
  // 2026-05-29: only auto-clear QuickFilters that are PURELY CLIENT-SIDE
  // (mine/overdue/no_activity). Those drop loaded rows that don't satisfy
  // their predicate, so searching for a lead the rep doesn't own (under
  // "Mine") would silently produce 0 results. Hotlist is now server-side
  // (it sends ?hotlist=true so the backend ANDs the filter with search),
  // so searching inside Hotlist correctly returns matching hotlist rows
  // and DOES NOT need to reset. The previous version reset Hotlist too,
  // which surprised reps who'd narrowed to Hotlist and then searched.
  const CLIENT_SIDE_FILTERS: ReadonlyArray<QuickFilter> = ['mine', 'overdue', 'no_activity']
  useEffect(() => {
    setPage(1)
    if (
      debouncedSearch.trim()
      && (CLIENT_SIDE_FILTERS as readonly string[]).includes(quickFilter)
    ) {
      setQuickFilter('all')
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debouncedSearch])

  // Toggling dedup resets pagination + persists the preference.
  // Without the reset we'd land on page 7 of a list that's now ~40% shorter.
  useEffect(() => {
    setPage(1)
    try { localStorage.setItem('crm.leads.dedup', String(dedup)) } catch {}
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dedup])

  // Hotlist is the only QuickFilter that's enforced server-side. Toggling
  // it must (a) reset to page 1 (the filtered set is much smaller — a
  // page-7 landing position would be empty for most orgs) and (b) trigger
  // a refetch. The other pills (mine/overdue/no_activity) are pure client-
  // side narrowing, so don't refetch on those.
  const hotlistActive = quickFilter === 'hotlist'
  useEffect(() => {
    setPage(1)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hotlistActive])

  // Stable serialization of the advanced filters — drives both the page reset
  // and the refetch effect without re-firing on every render (object identity).
  const advFiltersKey = useMemo(
    () => buildLeadsCacheKey(compactFilters(advFilters) as unknown as import('../services/crmApi').OpportunitiesFilters),
    [advFilters],
  )

  // Changing advanced filters resets to page 1 (the filtered set may be much
  // smaller — landing on page 7 would show an empty table).
  useEffect(() => {
    setPage(1)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [advFiltersKey])

  // Load saved views + filter-options once on mount. Auto-apply the default
  // view the first time (didApplyDefaultView guards against re-applying after
  // the user has navigated away from it).
  useEffect(() => {
    // Only auto-apply the default view on a genuinely fresh session — if the
    // user already had a quick filter / advanced filters / a view active
    // (restored from sessionStorage on back-navigation), don't clobber it.
    const hasRestoredState =
      quickFilter !== 'all' ||
      countActiveLeadFilters(advFilters) > 0 ||
      activeViewId != null
    crmApi.getListViews()
      .then(views => {
        setSavedViews(views)
        if (!didApplyDefaultView.current) {
          didApplyDefaultView.current = true
          if (!hasRestoredState) {
            const def = views.find(v => v.is_default)
            if (def) applyView(def)
          }
        }
      })
      .catch(() => { /* views are optional — page works without them */ })
    crmApi.getLeadsFilterOptions()
      .then(setFilterOptions)
      .catch(() => { /* sources/states fall back to empty dropdowns */ })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    fetchData()
    if (typeof window !== 'undefined') {
      window.scrollTo({ top: 0, behavior: 'smooth' })
    }
    // Clear the "+N new" indicator on manual page nav — diff baseline moved.
    setNewSinceLastRefresh(0)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, debouncedSearch, sortBy, sortOrder, dedup, hotlistActive, advFiltersKey])

  // Auto-refresh every 30s on page 1 with no active search. We gate on
  // page=1+search='' so paging or typing doesn't yank the rug out from
  // under the rep mid-task. The 30s interval matches the CTM webhook
  // cadence (calls trickle in at ~1/min peak) — frequent enough to feel
  // live, infrequent enough to not hammer the API which is the heaviest
  // hit on /crm/prospects.
  useEffect(() => {
    if (page !== 1) return
    if (debouncedSearch.trim()) return
    const id = window.setInterval(() => {
      fetchData({ silent: true })
    }, 30_000)
    return () => window.clearInterval(id)
    // EVERY input that changes the result set must be a dep here, so the
    // interval re-arms with a fresh fetchData closure. Omitting advFiltersKey
    // (or sort) meant the 30s tick captured a STALE closure with the previous
    // filters and silently refetched the unfiltered list — the "it refreshes
    // and shows leads outside my filter" bug.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, debouncedSearch, hotlistActive, advFiltersKey, sortBy, sortOrder, dedup])

  // Quick-filter logic
  const quickFiltered = useMemo(() => {
    switch (quickFilter) {
      case 'mine':
        if (!currentUserId) return opps
        return opps.filter(o => o.owner_user_id === currentUserId)
      case 'overdue': {
        const now = Date.now()
        return opps.filter(o => o.close_date && new Date(o.close_date).getTime() < now && !o.is_closed)
      }
      case 'hotlist':
        // Hotlist is filtered server-side via the `hotlist` query param —
        // the loaded rows are already exactly the matching set, no further
        // narrowing needed here.
        return opps
      case 'no_activity':
        return opps.filter(o => {
          const days = daysSince(o.updated_at)
          return days === null || days >= 7
        })
      default:
        return opps
    }
  }, [opps, quickFilter, currentUserId])

  // Search is now server-side via the `search` param on getOpportunities —
  // hits all 388k prospects, not just the rendered 50. The QuickFilter
  // pass above is the only client-side narrowing left (no_activity /
  // overdue / hotlist all need fields the API doesn't filter on directly).
  const filtered = quickFiltered

  const ownerNameFn = useCallback((opp: OpportunityItem) => {
    if (!opp.owner_user_id) return '\u2014'
    const member = teamMembers.find((m) => m.user_id === opp.owner_user_id)
    if (!member) return `User #${opp.owner_user_id}`
    return [member.first_name, member.last_name].filter(Boolean).join(' ') || member.email
  }, [teamMembers])

  // Owner options for the filter drawer (+ an "Unassigned" pseudo-option).
  const ownerOptions: OwnerOption[] = useMemo(() => {
    const opts: OwnerOption[] = [{ id: 'unassigned', label: 'Unassigned' }]
    for (const m of teamMembers) {
      const name = [m.first_name, m.last_name].filter(Boolean).join(' ') || m.email
      opts.push({ id: m.user_id, label: name })
    }
    return opts
  }, [teamMembers])

  // Resolve an owner id \u2192 display label (for the active-filter chips).
  const ownerLabelById = useCallback((id: number | 'unassigned'): string => {
    if (id === 'unassigned') return 'Unassigned'
    const m = teamMembers.find(t => t.user_id === id)
    return m ? ([m.first_name, m.last_name].filter(Boolean).join(' ') || m.email) : `User #${id}`
  }, [teamMembers])

  // Stage options for the drawer come from the org pipeline picklist (STAGES).
  const filterChips = useMemo(
    () => buildLeadFilterChips(advFilters, setAdvFilters, ownerLabelById),
    [advFilters, ownerLabelById],
  )

  // The org's Hotlist system view (if seeded). Used to (a) surface its
  // predefined criteria as read-only chips when the Hotlist pill is active,
  // and (b) gate the admin "edit" affordance.
  const hotlistView = useMemo(
    () => savedViews.find(v => v.view_kind === 'hotlist') ?? null,
    [savedViews],
  )

  // Human-readable description of the Hotlist's predefined criteria, shown
  // when the Hotlist pill is active so reps understand WHY they see these
  // leads. Falls back to the default active-work stages when no view exists.
  const HOTLIST_DEFAULT_STAGES = ['Needs F/U', 'Needs Assessment', 'Pending VOB', 'Approved for Admission', 'Rebook', 'Pending Admit']
  const hotlistCriteriaLabels = useMemo((): string[] => {
    const fj = (hotlistView?.filter_json || {}) as LeadsAdvancedFilters
    const labels: string[] = []
    const stages = fj.stage_names?.length ? fj.stage_names : HOTLIST_DEFAULT_STAGES
    if (stages.length) labels.push(`Stages: ${stages.join(', ')}`)
    if (fj.lead_sources?.length) labels.push(`Source: ${fj.lead_sources.join(', ')}`)
    if (fj.owner_user_ids?.length) labels.push(`Owner: ${fj.owner_user_ids.map(ownerLabelById).join(', ')}`)
    if (fj.vob_verified !== undefined) labels.push(`VOB: ${fj.vob_verified ? 'Verified' : 'Not verified'}`)
    if (fj.admitted !== undefined) labels.push(`Admitted: ${fj.admitted ? 'Yes' : 'No'}`)
    if (fj.overdue) labels.push('Overdue follow-up')
    return labels
  }, [hotlistView, ownerLabelById])

  const toggleRow = (id: string) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }
  const toggleAll = () => {
    if (selected.size === filtered.length) setSelected(new Set())
    else setSelected(new Set(filtered.map((o) => o.id)))
  }

  // Kanban helpers
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 5 } }))

  const oppsByStage = useMemo(() => {
    const map: Record<string, OpportunityItem[]> = {}
    for (const s of STAGES) map[s] = []
    // 2026-05-28 — match the list view's fallback chain so Kanban shows the
    // same per-lead stage Michelle sees in the list. Critically: leads with
    // null stage_name AND null status no longer get dumped into STAGES[0]
    // (which made Flagler's imported leads all look like "Pending Admit" /
    // whatever their first picklist stage is). They go into a virtual
    // "Unstaged" bucket rendered as a trailing column when populated.
    for (const opp of filtered) {
      const stage = humanizeStage(opp.stage_name || formatStatusAsLabel(opp.status) || 'Unstaged')
      if (map[stage]) {
        map[stage].push(opp)
      } else {
        // Status doesn't match a picklist stage AND isn't blank — bucket
        // under "Unstaged" so reps can still see and triage the lead from
        // Kanban view instead of it silently disappearing.
        if (!map['Unstaged']) map['Unstaged'] = []
        map['Unstaged'].push(opp)
      }
    }
    return map
  }, [filtered, STAGES])

  // STAGES + a trailing "Unstaged" column when there are leads without a
  // pipeline stage. Keeps the picklist-driven column order intact and only
  // appends the virtual column when it has content (so orgs with clean
  // data never see the extra column).
  const renderedStages = useMemo(() => {
    const unstaged = oppsByStage['Unstaged']
    return unstaged && unstaged.length > 0 ? [...STAGES, 'Unstaged'] : STAGES
  }, [STAGES, oppsByStage])

  const stageMetric = useCallback((stage: string): string | null => {
    const stageOpps = oppsByStage[stage] || []
    if (stageOpps.length === 0) return null
    const totalAmt = stageOpps.reduce((sum, o) => sum + (o.amount || 0), 0)
    const wonCount = stageOpps.filter(o => o.is_won).length
    const parts: string[] = []
    if (totalAmt > 0) parts.push(formatAmount(totalAmt) || '')
    if (wonCount > 0) parts.push(`${wonCount} won`)
    return parts.length > 0 ? parts.join(' \u00b7 ') : null
  }, [oppsByStage])

  const getNextStage = useCallback((currentStage: string): string | null => {
    const idx = STAGES.indexOf(currentStage)
    if (idx < 0 || idx >= STAGES.length - 1) return null
    return STAGES[idx + 1]
  }, [STAGES])

  const handleDragStart = (e: DragStartEvent) => {
    const opp = filtered.find((o) => o.id === e.active.id)
    setDraggedOpp(opp || null)
  }

  const handleDragEnd = async (e: DragEndEvent) => {
    setDraggedOpp(null)
    const { active, over } = e
    if (!over) return
    const newStage = over.id as string
    // "Unstaged" is a virtual column for leads without a pipeline stage.
    // It's a read-only landing pad — we don't let reps drop a real lead
    // back to "no stage" since that would un-pipeline it and confuse the
    // status mapping. If they want to remove a lead, that's a separate
    // delete/disqualify action.
    if (newStage === 'Unstaged') return
    const oppId = active.id as string
    const opp = opps.find((o) => o.id === oppId)
    if (!opp || opp.stage_name === newStage) return

    setOpps((prev) => prev.map((o) => o.id === oppId ? { ...o, stage_name: newStage } : o))
    try {
      await crmApi.updateOpportunity(oppId, { stage_name: newStage })
      invalidateLeadsCache()
    } catch (err) {
      console.error('Failed to update stage', err)
      setOpps((prev) => prev.map((o) => o.id === oppId ? { ...o, stage_name: opp.stage_name } : o))
    }
  }

  const handleQuickCall = (opp: OpportunityItem) => {
    if (opp.contact_phone) window.open(`tel:${opp.contact_phone}`, '_self')
  }

  const handleAdvanceStage = async (opp: OpportunityItem) => {
    const currentStage = opp.stage_name || STAGES[0] || ''
    const nextStage = getNextStage(currentStage)
    if (!nextStage) return

    setOpps((prev) => prev.map((o) => o.id === opp.id ? { ...o, stage_name: nextStage } : o))
    try {
      await crmApi.updateOpportunity(opp.id, { stage_name: nextStage })
      invalidateLeadsCache()
    } catch (err) {
      console.error('Failed to advance stage', err)
      setOpps((prev) => prev.map((o) => o.id === opp.id ? { ...o, stage_name: opp.stage_name } : o))
    }
  }

  const handleAssignOwner = async (oppId: string, userId: number) => {
    setAssignDropdown(null)
    const opp = opps.find(o => o.id === oppId)
    if (!opp) return

    setOpps((prev) => prev.map((o) => o.id === oppId ? { ...o, owner_user_id: userId } : o))
    try {
      await crmApi.updateOpportunity(oppId, { owner_user_id: userId })
      invalidateLeadsCache()
    } catch (err) {
      console.error('Failed to assign owner', err)
      setOpps((prev) => prev.map((o) => o.id === oppId ? { ...o, owner_user_id: opp.owner_user_id } : o))
    }
  }

  // 2026-05-28 — Flagler: "stay unassigned, reps claim from the list."
  // One-click claim sets lead_owner_user_id = current user via the
  // dedicated /claim endpoint. We optimistically update the row, then
  // revert on failure. A 409 means another rep claimed it first — refresh
  // from the server response (the API returns the actual owner_user_id in
  // the error detail) so the row reflects reality instead of bouncing.
  const handleClaim = async (opp: OpportunityItem) => {
    if (!currentUserId) return
    if (opp.owner_user_id) return // already owned — guard against stale clicks
    if (claimingIds.has(opp.id)) return // request in flight

    setClaimingIds((prev) => new Set(prev).add(opp.id))
    setOpps((prev) => prev.map((o) => o.id === opp.id ? { ...o, owner_user_id: currentUserId } : o))

    try {
      const updated = await crmApi.claimOpportunity(opp.id)
      setOpps((prev) => prev.map((o) => o.id === opp.id ? updated : o))
      invalidateLeadsCache()
    } catch (err) {
      const e = err as { status?: number; detail?: { owner_user_id?: number } }
      if (e?.status === 409 && typeof e?.detail?.owner_user_id === 'number') {
        // Someone else won the race — surface the real owner instead of
        // reverting to null, so the rep sees what actually happened.
        const actualOwner = e.detail.owner_user_id
        setOpps((prev) => prev.map((o) => o.id === opp.id ? { ...o, owner_user_id: actualOwner } : o))
      } else {
        console.error('Failed to claim opportunity', err)
        setOpps((prev) => prev.map((o) => o.id === opp.id ? { ...o, owner_user_id: opp.owner_user_id } : o))
      }
    } finally {
      setClaimingIds((prev) => {
        const next = new Set(prev)
        next.delete(opp.id)
        return next
      })
    }
  }

  // --- Saved-view handlers (E) ---
  // Apply a view: load its filter_json into advFilters + its sort, mark active.
  const applyView = useCallback((view: CRMListView) => {
    const fj = compactFilters((view.filter_json || {}) as LeadsAdvancedFilters)
    setAdvFilters(fj)
    if (view.sort_by) setSortBy(view.sort_by)
    if (view.sort_order === 'asc' || view.sort_order === 'desc') setSortOrder(view.sort_order)
    setActiveViewId(view.id)
    setPage(1)
  }, [])

  const clearView = useCallback(() => {
    setActiveViewId(null)
    setAdvFilters({})
    setPage(1)
  }, [])

  const refreshViews = useCallback(async (selectId?: number) => {
    try {
      const views = await crmApi.getListViews()
      setSavedViews(views)
      if (selectId !== undefined) setActiveViewId(selectId)
    } catch { /* non-fatal */ }
  }, [])

  const saveViewAsNew = useCallback(async () => {
    const name = window.prompt('Name this view:')
    if (!name?.trim()) return
    try {
      const created = await crmApi.createListView({
        name: name.trim(),
        filter_json: compactFilters(advFilters),
        sort_by: sortBy,
        sort_order: sortOrder,
      })
      await refreshViews(created.id)
    } catch (err) {
      console.error('Failed to save view', err)
      window.alert('Could not save the view.')
    }
  }, [advFilters, sortBy, sortOrder, refreshViews])

  const saveViewChanges = useCallback(async () => {
    if (!activeView) return
    try {
      await crmApi.updateListView(activeView.id, {
        filter_json: compactFilters(advFilters),
        sort_by: sortBy,
        sort_order: sortOrder,
      })
      await refreshViews(activeView.id)
    } catch (err) {
      console.error('Failed to update view', err)
      window.alert('Could not save changes (only the owner / an admin can edit this view).')
    }
  }, [activeView, advFilters, sortBy, sortOrder, refreshViews])

  const setViewDefault = useCallback(async (view: CRMListView) => {
    try {
      await crmApi.updateListView(view.id, { is_default: true })
      await refreshViews()
    } catch (err) { console.error('Failed to set default', err) }
  }, [refreshViews])

  const toggleViewShare = useCallback(async (view: CRMListView) => {
    try {
      await crmApi.updateListView(view.id, { is_shared: !view.is_shared })
      await refreshViews()
    } catch (err) { console.error('Failed to toggle share', err) }
  }, [refreshViews])

  const deleteView = useCallback(async (view: CRMListView) => {
    if (!window.confirm(`Delete view "${view.name}"?`)) return
    try {
      await crmApi.deleteListView(view.id)
      if (activeViewId === view.id) clearView()
      await refreshViews()
    } catch (err) {
      console.error('Failed to delete view', err)
      window.alert('Could not delete this view.')
    }
  }, [activeViewId, clearView, refreshViews])

  // (G5) Admin edits the Hotlist criteria: load it into the drawer and mark it
  // active, so "Save changes" PATCHes the hotlist view. The drawer + view
  // switcher gate the affordance on isAdmin.
  const editHotlist = useCallback((view: CRMListView) => {
    applyView(view)
    setDrawerOpen(true)
  }, [applyView])

  // Quick filter counts
  const filterCounts = useMemo(() => {
    const now = Date.now()
    return {
      all: opps.length,
      mine: currentUserId ? opps.filter(o => o.owner_user_id === currentUserId).length : 0,
      overdue: opps.filter(o => o.close_date && new Date(o.close_date).getTime() < now && !o.is_closed).length,
      // When the Hotlist filter is active, the server has already narrowed
      // to matching rows, so `total` is the truthful count across the org.
      // When inactive, we don't know the count without an extra query —
      // leave it 0 so the pill renders without a misleading number (the
      // count badge is hidden when count===0; see render block below).
      hotlist: quickFilter === 'hotlist' ? total : 0,
      no_activity: opps.filter(o => { const d = daysSince(o.updated_at); return d === null || d >= 7 }).length,
    }
  }, [opps, currentUserId])

  return (
    <CRMLayout>
      <div className="p-6">
        {/* List-view header card */}
        <div className="rounded-t-lg border border-b-0 border-(--hairline) bg-(--surface-2)">
          <div className="px-5 py-3.5 flex items-center justify-between border-b border-(--hairline)">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-lg bg-(--ok-soft) flex items-center justify-center">
                <Trophy className="w-4.5 h-4.5 text-(--ok)" />
              </div>
              <div>
                <p className="text-xs text-(--ok) font-medium uppercase tracking-wider">Leads</p>
                <LeadsViewSwitcher
                  views={savedViews}
                  activeViewId={activeViewId}
                  fallbackLabel={viewName}
                  dirty={viewDirty}
                  isAdmin={isAdmin}
                  onApply={applyView}
                  onClearView={clearView}
                  onSaveAsNew={saveViewAsNew}
                  onSaveChanges={saveViewChanges}
                  onSetDefault={setViewDefault}
                  onToggleShare={toggleViewShare}
                  onDelete={deleteView}
                  onEditHotlist={editHotlist}
                />
              </div>
              <button className="ml-2 text-(--ink-soft) hover:text-(--accent) transition-colors" title="Pin list">
                <Tag className="w-4 h-4" />
              </button>
            </div>

            <div className="flex items-center gap-2">
              <button
                onClick={() => setShowCreate(true)}
                className="px-3.5 py-1.5 rounded-full bg-(--accent-soft) border border-(--accent-line) text-(--accent) hover:bg-(--accent)/25 text-xs font-medium flex items-center gap-1.5 transition-colors"
              >
                <Plus className="w-3.5 h-3.5" /> New
              </button>
              <button
                disabled={selected.size === 0}
                className="px-3.5 py-1.5 rounded-full bg-(--surface-3) border border-(--hairline) text-(--ink-soft) hover:bg-(--surface-3) hover:text-(--ink) text-xs font-medium flex items-center gap-1.5 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                title="Bulk actions coming soon"
              >
                <Tag className="w-4 h-4" /> Actions
              </button>
            </div>
          </div>

          {/* Quick filter pills */}
          <div className="px-5 py-2 flex items-center gap-2 border-b border-(--hairline) overflow-x-auto scrollbar-thin" style={{ WebkitOverflowScrolling: 'touch' }}>
            <span className="text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium mr-1">Quick Filters</span>
            {([
              { key: 'all' as QuickFilter, label: 'All', icon: LayoutGrid, count: filterCounts.all },
              { key: 'mine' as QuickFilter, label: 'Mine', icon: Users, count: filterCounts.mine },
              { key: 'overdue' as QuickFilter, label: 'Overdue', icon: Clock, count: filterCounts.overdue },
              { key: 'hotlist' as QuickFilter, label: 'Hotlist', icon: Flame, count: filterCounts.hotlist },
              { key: 'no_activity' as QuickFilter, label: 'No Activity', icon: Moon, count: filterCounts.no_activity },
            ]).map(({ key, label, icon: Icon, count }) => (
              <button
                key={key}
                onClick={() => setQuickFilter(key)}
                className={`flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-medium border transition-colors whitespace-nowrap ${
                  quickFilter === key
                    ? 'bg-(--accent-soft) border-(--accent-line) text-(--accent)'
                    : 'bg-(--surface) border-(--hairline) text-(--ink-soft) hover:text-(--ink) hover:border-(--hairline-2)/50'
                }`}
              >
                <Icon className="w-3 h-3" />
                {label}
                {count > 0 && (
                  <span className={`text-[10px] ${quickFilter === key ? 'text-(--accent)' : 'text-(--ink-mute)'}`}>
                    {count}
                  </span>
                )}
              </button>
            ))}
          </div>

          {/* Toolbar: total count + search + view controls */}
          <div className="px-5 py-2.5 flex items-center justify-between text-xs text-(--ink-soft) border-b border-(--hairline)">
            <span>
              {total.toLocaleString()} item{total === 1 ? '' : 's'} {'\u00b7'} Page {page} of {totalPages}
              {/* 2026-05-28 \u2014 dedup toggle + duplicates-hidden badge.
                  Salesforce sync creates many duplicate Lead records per real
                  person (42% of Flagler leads have a phone/email/name-hash
                  duplicate). Default is dedup=on so reps see one row per
                  unique person; toggle exposes the raw list when an admin
                  needs to audit the duplication. */}
              {dedup && duplicatesHidden > 0 && (
                <button
                  onClick={() => setDedup(false)}
                  className="ml-3 px-2 py-0.5 rounded-full bg-(--warn)/15 border border-(--warn)/30 text-(--warn) font-medium text-[10px] uppercase tracking-wider hover:bg-(--warn)/25 transition-colors"
                  title="Server collapsed duplicate Lead records by phone/email/name match \u2014 click to show raw rows"
                >
                  {duplicatesHidden.toLocaleString()} duplicates hidden
                </button>
              )}
              {!dedup && (
                <button
                  onClick={() => setDedup(true)}
                  className="ml-3 px-2 py-0.5 rounded-full bg-(--accent)/15 border border-(--accent)/30 text-(--accent) font-medium text-[10px] uppercase tracking-wider hover:bg-(--accent)/25 transition-colors"
                  title="Currently showing the raw row list \u2014 click to collapse duplicates"
                >
                  Showing raw {'\u00b7'} click to dedup
                </button>
              )}
              {selected.size > 0 && (
                <span className="ml-3 text-(--accent) font-medium">
                  {selected.size} selected
                </span>
              )}
              {newSinceLastRefresh > 0 && (
                <button
                  onClick={() => { setNewSinceLastRefresh(0); fetchData() }}
                  className="ml-3 px-2 py-0.5 rounded-full bg-(--ok)/15 border border-(--ok)/30 text-(--ok) font-medium text-[10px] uppercase tracking-wider hover:bg-(--ok)/25 transition-colors"
                  title="New prospects arrived since the last refresh — click to acknowledge"
                >
                  +{newSinceLastRefresh} new
                </button>
              )}
              {lastRefreshedAt && (
                <span className="ml-3 text-(--ink-mute) text-[10px]" title="Auto-refreshes every 30s on page 1">
                  Updated {lastRefreshedAt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}
                </span>
              )}
            </span>
            <div className="flex items-center gap-2">
              {/* Pagination lives in the table footer (Previous / Next).
                  Removed the duplicate top mini-paginator to keep one idiom
                  on the page — position is still visible in the toolbar
                  count ("N items · Page X of Y"). */}
              <div className="relative">
                <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-(--ink-mute)" />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search this list..."
                  className="pl-8 pr-3 py-1.5 w-64 rounded-full bg-(--surface) border border-(--hairline) text-(--ink) text-xs placeholder-gray-500 focus:outline-none focus:border-(--accent-line) focus:ring-1 focus:ring-(--accent-soft) transition-all"
                />
              </div>
              <div className="flex items-center rounded-full border border-(--hairline) overflow-hidden">
                <button
                  onClick={() => setViewMode('list')}
                  className={`p-1.5 transition-colors ${viewMode === 'list' ? 'bg-(--accent-soft) text-(--accent)' : 'text-(--ink-soft) hover:text-(--ink) hover:bg-(--surface-3)'}`}
                  title="List view"
                >
                  <List className="w-4 h-4" />
                </button>
                <button
                  onClick={() => setViewMode('kanban')}
                  className={`p-1.5 transition-colors ${viewMode === 'kanban' ? 'bg-(--accent-soft) text-(--accent)' : 'text-(--ink-soft) hover:text-(--ink) hover:bg-(--surface-3)'}`}
                  title="Kanban view"
                >
                  <LayoutGrid className="w-4 h-4" />
                </button>
              </div>
              <button
                onClick={() => setDrawerOpen(true)}
                className={`p-1.5 rounded-lg transition-colors flex items-center gap-1 ${
                  activeFilterCount > 0
                    ? 'bg-(--accent-soft) text-(--accent)'
                    : 'hover:bg-(--surface-3) text-(--ink-soft) hover:text-(--ink)'
                }`}
                title="Filters"
              >
                <Filter className="w-4 h-4" />
                {activeFilterCount > 0 && (
                  <span className="text-[10px] font-medium">{activeFilterCount}</span>
                )}
              </button>
              <button onClick={() => fetchData()} className="p-1.5 rounded-lg hover:bg-(--surface-3) text-(--ink-soft) hover:text-(--ink) transition-colors" title="Refresh">
                <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
              </button>
            </div>
          </div>

          {/* Hotlist predefined-criteria strip — shown when the Hotlist pill is
              active so reps see WHAT Hotlist means. Read-only; admins get an
              Edit button that opens the drawer on the Hotlist view. */}
          {quickFilter === 'hotlist' && hotlistCriteriaLabels.length > 0 && (
            <div className="px-5 py-2 flex items-center gap-2 flex-wrap border-t border-(--hairline) bg-(--warn-soft)/30">
              <span className="text-[10px] uppercase tracking-wider text-(--warn) font-medium flex items-center gap-1">
                <Flame className="w-3 h-3" /> Hotlist criteria
              </span>
              {hotlistCriteriaLabels.map((label) => (
                <span
                  key={label}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-(--warn-soft) text-(--warn) text-[11px] font-medium border border-(--warn-line)"
                >
                  {label}
                </span>
              ))}
              {isAdmin && hotlistView && (
                <button
                  onClick={() => editHotlist(hotlistView)}
                  className="text-[11px] text-(--accent) hover:text-(--ink) transition-colors ml-1 underline"
                  title="Edit the org's Hotlist criteria (admin)"
                >
                  Edit criteria
                </button>
              )}
            </div>
          )}

          {/* Active advanced-filter chips */}
          {filterChips.length > 0 && (
            <div className="px-5 py-2 flex items-center gap-2 flex-wrap border-t border-(--hairline)">
              <span className="text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium">Filters</span>
              {filterChips.map(chip => (
                <span
                  key={chip.key}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-(--accent-soft) text-(--accent) text-[11px] font-medium border border-(--accent-line)"
                >
                  {chip.label}
                  <button onClick={chip.onRemove} className="hover:text-(--crit) transition-colors" title="Remove filter">
                    <X className="w-3 h-3" />
                  </button>
                </span>
              ))}
              <button
                onClick={() => setAdvFilters({})}
                className="text-[11px] text-(--ink-soft) hover:text-(--crit) transition-colors ml-1"
              >
                Clear all
              </button>
              {/* Discoverable save-as-view right where filters are set (also
                  available in the header view switcher). */}
              <button
                onClick={saveViewAsNew}
                className="text-[11px] text-(--accent) hover:text-(--ink) transition-colors ml-1"
                title="Save these filters as a reusable view"
              >
                Save as view
              </button>
              {activeView && viewDirty && (
                <button
                  onClick={saveViewChanges}
                  className="text-[11px] text-(--accent) hover:text-(--ink) transition-colors"
                  title={`Save changes to "${activeView.name}"`}
                >
                  Update "{activeView.name}"
                </button>
              )}
            </div>
          )}
        </div>

        {/* List View */}
        {viewMode === 'list' && (
          <div className="rounded-b-lg border border-t-0 border-(--hairline) bg-(--surface) overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="bg-(--surface-2) border-b border-(--hairline) text-[10px] uppercase tracking-wider text-(--ink-mute)">
                    <th className="px-3 py-2.5 w-10 text-center">
                      <input
                        type="checkbox"
                        checked={filtered.length > 0 && selected.size === filtered.length}
                        onChange={toggleAll}
                        className="accent-cyan-500"
                      />
                    </th>
                    <th className="px-3 py-2.5 w-12 text-left font-medium">#</th>
                    {/* Column order (Issue 4 — Flagler 2026-05-28): Source moved
                        ahead of Stage / Last Activity / Owner so it's visible
                        in the default viewport. Source is a triage signal
                        (CTM call vs Meta form vs Salesforce import drives
                        different rep scripts) and should be readable without
                        horizontal scrolling. */}
                    <th
                      className="px-4 py-2.5 text-left font-medium cursor-pointer select-none hover:text-(--ink) transition-colors"
                      onClick={() => toggleSort('contact_name')}
                      title="Sort by name"
                    >
                      Lead Name{sortIndicator('contact_name')}
                    </th>
                    <th
                      className="px-4 py-2.5 text-left font-medium cursor-pointer select-none hover:text-(--ink) transition-colors"
                      onClick={() => toggleSort('lead_source')}
                      title="Sort by source"
                    >
                      Source{sortIndicator('lead_source')}
                    </th>
                    <th
                      className="px-4 py-2.5 text-left font-medium cursor-pointer select-none hover:text-(--ink) transition-colors"
                      onClick={() => toggleSort('stage_name')}
                      title="Sort by stage"
                    >
                      Stage{sortIndicator('stage_name')}
                    </th>
                    <th
                      className="px-4 py-2.5 text-left font-medium cursor-pointer select-none hover:text-(--ink) transition-colors"
                      onClick={() => toggleSort('last_activity_at')}
                      title="Sort by last activity"
                    >
                      Last Activity{sortIndicator('last_activity_at')}
                    </th>
                    <th
                      className="px-4 py-2.5 text-left font-medium cursor-pointer select-none hover:text-(--ink) transition-colors"
                      onClick={() => toggleSort('created_at')}
                      title="Sort by when the lead was created in the database"
                    >
                      Created{sortIndicator('created_at')}
                    </th>
                    <th className="px-4 py-2.5 text-left font-medium">Lead Owner</th>
                    <th className="px-3 py-2.5 w-10"></th>
                  </tr>
                </thead>
                <tbody>
                  {loading && (
                    <tr>
                      <td colSpan={9} className="px-4 py-12 text-center text-(--accent) animate-pulse">
                        Loading leads...
                      </td>
                    </tr>
                  )}
                  {!loading && filtered.length === 0 && (
                    <tr>
                      <td colSpan={9} className="px-4 py-12 text-center text-(--ink-mute)">
                        No leads match your search.
                      </td>
                    </tr>
                  )}
                  {!loading &&
                    filtered.map((opp, i) => {
                      // Stage rendering priority:
                      //   1. stage_name — canonical pipeline label set by the backend
                      //   2. status humanized — e.g. "prospect" → "Prospect"
                      //   3. "Unstaged" — null/null rows are unstaged, NOT STAGES[0].
                      // Defaulting to STAGES[0] made every imported lead with no
                      // status look like "Pending VOB" / "Pending Admit" depending
                      // on which stage the org sorted first in their picklist
                      // (Flagler 2026-05-28 feedback).
                      const stage = humanizeStage(opp.stage_name || formatStatusAsLabel(opp.status) || 'Unstaged')
                      const stageColor = STAGE_COLORS[stage] || 'bg-gray-500/15 text-(--ink-soft) border-(--hairline-2)/30'
                      const isSelected = selected.has(opp.id)
                      const isHovered = hoveredRow === opp.id
                      const lastActDays = daysSince(opp.updated_at)
                      const ownerName = ownerNameFn(opp)

                      return (
                        <tr
                          key={opp.id}
                          className={`border-b border-(--hairline) transition-colors ${
                            isSelected
                              ? 'bg-(--accent-soft)'
                              : i % 2 === 0
                              ? 'bg-transparent'
                              : 'bg-(--surface-2)/15'
                          } hover:bg-(--surface-3)`}
                          onMouseEnter={() => setHoveredRow(opp.id)}
                          onMouseLeave={() => setHoveredRow(null)}
                        >
                          <td className="px-3 py-2.5 text-center">
                            <input
                              type="checkbox"
                              checked={isSelected}
                              onChange={() => toggleRow(opp.id)}
                              className="accent-cyan-500"
                            />
                          </td>
                          <td className="px-3 py-2.5 text-(--ink-mute) text-xs">{i + 1}</td>
                          <td className="px-4 py-2.5 relative">
                            <div className="flex items-center gap-2">
                              <div className={`w-2 h-2 rounded-full shrink-0 ${opp.is_won ? 'bg-(--ok)' : opp.is_closed ? 'bg-gray-500' : 'bg-(--accent)'}`} />
                              <button
                                onClick={() => navigate(`${crmBase}/leads/${opp.id}`)}
                                className="text-(--accent) hover:text-(--accent) hover:underline font-medium text-left truncate"
                              >
                                {prospectName(opp)}
                              </button>
                              {opp.is_won && <Trophy className="w-3 h-3 text-(--ok) shrink-0" />}
                            </div>
                            {/* Hover detail preview strip — absolute so it doesn't shift rows */}
                            {isHovered && (
                              <div className="absolute left-10 right-0 mt-0.5 flex items-center gap-3 text-[10px] text-(--ink-mute) animate-in fade-in pointer-events-none z-10 bg-(--surface)/90 px-2 py-0.5 rounded">
                                {opp.contact_phone && (
                                  <span className="flex items-center gap-1">
                                    <Phone className="w-2.5 h-2.5" />
                                    {opp.contact_phone}
                                  </span>
                                )}
                                {opp.description && (
                                  <span className="italic truncate max-w-[200px]" title={opp.description}>{opp.description}</span>
                                )}
                                {lastActDays !== null && (
                                  <span className={`flex items-center gap-0.5 ${lastActDays > 7 ? 'text-(--warn)' : ''}`}>
                                    <Activity className="w-2.5 h-2.5" />
                                    {lastActDays === 0 ? 'Today' : `${lastActDays}d ago`}
                                  </span>
                                )}
                              </div>
                            )}
                          </td>
                          {/* Issue 4 (Flagler 2026-05-28) — Source cell moved
                              ahead of Stage / Last Activity / Owner so the
                              column is visible in default viewport width.
                              Header order updated to match. */}
                          <td className="px-4 py-2.5 text-(--ink-soft) text-xs">
                            <div className="flex items-center gap-1.5">
                              <LeadSourceIcon source={opp.lead_source} />
                              <span className="relative group truncate max-w-[220px]">
                                {opp.lead_source || '—'}
                                {opp.lead_source && opp.lead_source.length > 28 && (
                                  <span className="invisible group-hover:visible absolute left-0 top-full mt-1 z-20 whitespace-nowrap rounded-md bg-(--surface-4) px-2 py-1 text-xs text-(--ink) shadow-lg border border-(--hairline)">
                                    {opp.lead_source}
                                  </span>
                                )}
                              </span>
                              {opp.is_won && <span className="text-[9px] px-1.5 py-0.5 rounded-full bg-(--ok-soft) text-(--ok)">Won</span>}
                            </div>
                          </td>
                          <td className="px-4 py-2.5">
                            <span className={`inline-block px-2 py-0.5 rounded-full text-xs font-medium border ${stageColor}`}>
                              {stage}
                            </span>
                          </td>
                          <td className="px-4 py-2.5 text-(--ink-soft) text-xs whitespace-nowrap" title={opp.updated_at ? new Date(opp.updated_at).toLocaleString() : ''}>
                            {(() => {
                              const d = lastActDays
                              if (d === null) return '—'
                              if (d === 0) return 'today'
                              if (d === 1) return 'yesterday'
                              if (d < 7) return `${d}d ago`
                              if (d < 30) return `${Math.floor(d / 7)}w ago`
                              return `${Math.floor(d / 30)}mo ago`
                            })()}
                          </td>
                          {/* Created — DB row-insertion time (created_at), shown
                              in Eastern. Distinct from "Last Activity" above and
                              from the source-origin date the list sorts by. */}
                          <td className="px-4 py-2.5 text-(--ink-soft) text-xs whitespace-nowrap">
                            {formatEastern(opp.created_at)}
                          </td>
                          <td className="px-4 py-2.5">
                            {opp.owner_user_id ? (
                              <div className="flex items-center gap-1.5">
                                {ownerName !== '\u2014' && <MiniAvatar name={ownerName} />}
                                <span className="text-(--accent) text-xs">{ownerName}</span>
                              </div>
                            ) : (
                              <div className="flex items-center gap-1.5">
                                <span className="text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium">
                                  Unassigned
                                </span>
                                <button
                                  type="button"
                                  onClick={(e) => { e.stopPropagation(); handleClaim(opp) }}
                                  disabled={claimingIds.has(opp.id) || !currentUserId}
                                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium border border-(--accent-line) bg-(--accent-soft) text-(--accent) hover:bg-(--accent)/25 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                                  title={currentUserId ? 'Claim this lead \u2014 sets you as the owner' : 'Sign in to claim leads'}
                                >
                                  <UserPlus className="w-2.5 h-2.5" />
                                  {claimingIds.has(opp.id) ? 'Claiming\u2026' : 'Claim'}
                                </button>
                              </div>
                            )}
                          </td>
                          {/* Original Source cell removed here — moved to a
                              new position ahead of Stage (see Issue 4 above). */}
                          <td className="px-3 py-2.5 text-center">
                            <button
                              onClick={() => navigate(`${crmBase}/leads/${opp.id}`)}
                              className="text-(--ink-soft) hover:text-(--ink)"
                            >
                              <ChevronDown className="w-4 h-4" />
                            </button>
                          </td>
                        </tr>
                      )
                    })}
                </tbody>
              </table>
            </div>

            {/* Pagination footer */}
            {totalPages > 1 && (
              <div className="px-5 py-3 flex items-center justify-between border-t border-(--hairline) text-xs text-(--ink-soft)">
                <span>
                  Showing {Math.min((page - 1) * pageSize + 1, total).toLocaleString()}–
                  {Math.min(page * pageSize, total).toLocaleString()} of {total.toLocaleString()}
                </span>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    disabled={page <= 1 || loading}
                    className="px-3 py-1.5 rounded-lg border border-(--hairline) text-(--ink-soft) hover:bg-(--surface-3) hover:text-(--ink) disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                  >
                    Previous
                  </button>
                  <span className="px-2 text-(--ink-mute)">
                    Page {page} of {totalPages}
                  </span>
                  <button
                    onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                    disabled={page >= totalPages || loading}
                    className="px-3 py-1.5 rounded-lg border border-(--hairline) text-(--ink-soft) hover:bg-(--surface-3) hover:text-(--ink) disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                  >
                    Next
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Kanban View */}
        {viewMode === 'kanban' && (
          <div className="mt-1">
            {loading ? (
              <div className="text-center py-12 text-(--accent) animate-pulse">Loading pipeline...</div>
            ) : (
              <>
                {/* Stage summary bar */}
                <StageSummaryBar stages={renderedStages} oppsByStage={oppsByStage} />

                <DndContext sensors={sensors} collisionDetection={closestCenter} onDragStart={handleDragStart} onDragEnd={handleDragEnd}>
                  <div className="flex gap-3 overflow-x-auto pb-4 h-[calc(100vh-320px)] min-h-[300px]">
                    {renderedStages.map((stage) => {
                      const currentStageOpps = oppsByStage[stage] || []
                      return (
                        <KanbanColumn
                          key={stage}
                          stage={stage}
                          count={currentStageOpps.length}
                          totalValue={stageMetric(stage)}
                          color={STAGE_COLORS[stage] || 'bg-gray-500/15 text-(--ink-soft) border-(--hairline-2)/30'}
                          border={STAGE_BG[stage] || 'border-(--hairline-2)'}
                        >
                          {currentStageOpps.slice(0, 50).map((opp) => {
                            const daysInStage = daysSince(opp.updated_at || opp.created_at)
                            const nextStage = getNextStage(stage)
                            return (
                              <KanbanCard
                                key={opp.id}
                                opp={opp}
                                ownerName={ownerNameFn(opp)}
                                daysInStage={daysInStage}
                                nextStageName={nextStage}
                                onClick={() => navigate(`${crmBase}/leads/${opp.id}`)}
                                onCall={() => handleQuickCall(opp)}
                                onAdvance={() => handleAdvanceStage(opp)}
                                onAssign={() => {
                                  setAssignDropdown({ oppId: opp.id, x: Math.min(window.innerWidth - 240, window.innerWidth / 2 - 112), y: Math.min(window.innerHeight - 280, window.innerHeight / 2 - 100) })
                                }}
                              />
                            )
                          })}
                          {currentStageOpps.length === 0 && (
                            <p className="text-[10px] text-(--ink-mute) text-center py-4">Drop here</p>
                          )}
                        </KanbanColumn>
                      )
                    })}
                  </div>
                  <DragOverlay>
                    {draggedOpp && (
                      <div className="rounded-md border border-(--accent-line) bg-(--surface-2) p-2.5 shadow-xl shadow-cyan-500/15 w-[240px]">
                        <div className="flex items-center gap-2">
                          <div className={`w-2 h-2 rounded-full shrink-0 ${draggedOpp.is_won ? 'bg-(--ok)' : draggedOpp.is_closed ? 'bg-gray-500' : 'bg-(--accent)'}`} />
                          <p className="text-xs font-medium text-(--accent) truncate">{prospectName(draggedOpp)}</p>
                        </div>
                        {draggedOpp.facility_name && <p className="text-[10px] text-(--ink-soft) truncate mt-0.5 ml-4">{draggedOpp.facility_name}</p>}
                      </div>
                    )}
                  </DragOverlay>
                </DndContext>
              </>
            )}
          </div>
        )}
      </div>

      {/* Assign Owner Dropdown */}
      {assignDropdown && (
        <AssignOwnerDropdown
          teamMembers={teamMembers}
          position={{ x: assignDropdown.x, y: assignDropdown.y }}
          onSelect={(userId) => handleAssignOwner(assignDropdown.oppId, userId)}
          onClose={() => setAssignDropdown(null)}
        />
      )}

      {/* New Lead modal */}
      <CreateLeadModal
        isOpen={showCreate}
        onClose={() => setShowCreate(false)}
        onSuccess={(lead) => {
          setShowCreate(false)
          navigate(`${crmBase}/leads/${lead.id}`)
        }}
      />

      {/* Advanced filter drawer */}
      <LeadsFilterDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        value={advFilters}
        onChange={setAdvFilters}
        onClear={() => setAdvFilters({})}
        stageOptions={STAGES}
        sourceOptions={filterOptions.sources}
        ownerOptions={ownerOptions}
      />
    </CRMLayout>
  )
}
