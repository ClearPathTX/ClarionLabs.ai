import { useEffect, useMemo, useState, useCallback, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Search,
  Plus,
  RefreshCw,
  UserSearch,
  ChevronRight,
  List,
  Phone,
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
import { CRMLayout, getCrmBase } from '../components/crm'
import CreateLeadModal from '../components/crm/CreateLeadModal'
import LeadStatusBadge from '../components/crm/LeadStatusBadge'
import { crmApi } from '../services/crmApi'
import type { OpportunityItem, TeamMember } from '../services/crmApi'
import { authApi } from '../services/authApi'
import { useDebouncedValue } from '../hooks/useDebouncedValue'

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

// 2026-05-28 — F3 (CRM_CLIENT_FEEDBACK): strip " Lead Conversion" suffix
// the Salesforce sync appends to names. Display-only; underlying DB value
// stays as-is so a re-sync from Salesforce doesn't fight us.
const stripLeadConversionSuffix = (s: string): string =>
  s.replace(/\s*-\s*Lead Conversion\s*$/i, '')
   .replace(/\s+Lead Conversion\s*$/i, '')
   .trim()

const prospectName = (opp: OpportunityItem) => {
  const raw = opp.name || opp.contact_name || `Lead ${opp.id.slice(0, 8)}`
  return stripLeadConversionSuffix(raw)
}

const closeDate = (opp: OpportunityItem) => {
  if (opp.close_date) return new Date(opp.close_date).toLocaleDateString()
  if (!opp.created_at) return '\u2014'
  const d = new Date(opp.created_at)
  d.setDate(d.getDate() + 90)
  return d.toLocaleDateString()
}

const formatAmount = (amount: number | null) => {
  if (!amount) return null
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(amount)
}

/** Compute days since a timestamp (e.g. days since last activity). */
const daysSince = (dateStr: string | null | undefined): number | null => {
  if (!dateStr) return null
  const then = new Date(dateStr).getTime()
  if (isNaN(then)) return null
  const now = Date.now()
  return Math.max(0, Math.floor((now - then) / 86_400_000))
}

/** Lead source icon. Returns null when source is unknown so the row shows
 *  the "—" em-dash text fallback (rendered by the sibling <span>) rather
 *  than a misleading Plus glyph that reads as an "add source" affordance. */
const LeadSourceIcon = ({ source }: { source: string | null }) => {
  const cls = 'w-3 h-3'
  const s = (source || '').toLowerCase()
  if (!s) return null
  if (s.startsWith('google ads')) return <Globe className={`${cls} text-(--accent)`} />
  if (s === 'meta ads') return <Megaphone className={`${cls} text-(--accent-2)`} />
  if (s === 'ctm inbound call') return <Phone className={`${cls} text-(--ok)`} />
  if (s === 'referral') return <Users className={`${cls} text-(--warn)`} />
  if (s === 'inbound call') return <Phone className={`${cls} text-(--ok)`} />
  if (s === 'website' || s === 'web form') return <Zap className={`${cls} text-(--accent)`} />
  if (s === 'sms' || s === 'text') return <MessageSquare className={`${cls} text-(--accent-2)`} />
  return null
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
// Main Component
// ---------------------------------------------------------------------------

export const Prospects = () => {
  const navigate = useNavigate()
  const crmBase = getCrmBase()
  const searchInputRef = useRef<HTMLInputElement>(null)

  const [prospects, setProspects] = useState<OpportunityItem[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [pageSize] = useState(50)
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  // Debounce so typing doesn't fire one fetch per keystroke. 300ms is the
  // sweet spot between perceived snappiness and not flooding the API.
  const debouncedSearch = useDebouncedValue(search, 300)
  // True while the user is typing but the debounced value hasn't caught up
  // yet — drives the inline spinner so the input doesn't feel frozen during
  // the 300ms window.
  const isSearchPending = search.trim() !== debouncedSearch.trim()
  // The list is actually fetched with sort_by=created_at,desc and no view
  // filtering — calling it "Recently Viewed" was misleading users into
  // thinking it was a curated personal list and missing brand-new CTM /
  // Meta intake. Label matches what we actually return: newest-first all.
  const [viewName] = useState('All Prospects · Newest First')
  const [showCreate, setShowCreate] = useState(false)
  // Track when the table was last refreshed and how many new rows arrived
  // on the most recent auto-refresh — surfaced in the header so reps
  // notice fresh intake without having to read the row IDs.
  const [lastRefreshedAt, setLastRefreshedAt] = useState<Date | null>(null)
  const [newSinceLastRefresh, setNewSinceLastRefresh] = useState(0)
  const [teamMembers, setTeamMembers] = useState<TeamMember[]>([])
  const [quickFilter, setQuickFilter] = useState<QuickFilter>('all')
  const [hoveredRow, setHoveredRow] = useState<string | null>(null)
  const [assignDropdown, setAssignDropdown] = useState<{ oppId: string; x: number; y: number } | null>(null)

  const currentUser = useMemo(() => authApi.getUser(), [])
  const currentUserId = currentUser ? Number(currentUser.id) : null

  const totalPages = Math.max(1, Math.ceil(total / pageSize))

  // Remember the page we were on when search began so we can restore it
  // on clear. Without this, the rep is dumped back to page 1 after closing
  // a search, which is jarring when they were mid-scan on page 7.
  const pageBeforeSearchRef = useRef<number | null>(null)

  // `silent=true` skips the loading spinner and the row-count diff: used by
  // the 30s auto-refresh so reps don't see the list flash every poll.
  const hotlistActive = quickFilter === 'hotlist'
  const fetchData = useCallback(
    async (opts: { silent?: boolean } = {}) => {
      const { silent = false } = opts
      if (!silent) setLoading(true)
      try {
        const previousTopId = prospects[0]?.id
        const previousTotal = total
        const [res, team] = await Promise.all([
          crmApi.getProspects({
            page,
            page_size: pageSize,
            search: debouncedSearch.trim() || undefined,
            // `lead_created_at` (lead origination time) instead of
            // `created_at` (row insertion time). For orgs with a big
            // historical import, created_at clusters around the import
            // window and buries genuinely new CTM/Meta intake under
            // imported rows. Backed by ix_crm_org_lead_created.
            sort_by: 'lead_created_at',
            sort_order: 'desc',
            // Hotlist is enforced server-side so the total + pagination
            // reflect the org-wide active-pipeline cohort (Needs F/U,
            // Needs Assessment, Pending VOB, Approved for Admission,
            // Rebook, Pending Admit) rather than narrowing the loaded
            // 50 rows. See HOTLIST_STAGES in app/routes/crm/opportunities.py.
            hotlist: hotlistActive,
          }),
          crmApi.getTeamMembers().catch(() => [] as TeamMember[]),
        ])
        setProspects(res.prospects)
        setTotal(res.total)
        setTeamMembers(team)
        // For the silent (polling) refresh, surface a small "+N new" badge so
        // reps notice fresh CTM/Meta intake without having to scan IDs. We
        // diff on the top-of-list ID + the total count — both have to change
        // for it to count as "new arrivals", which excludes ordinary edits.
        if (silent && previousTopId && previousTopId !== res.prospects[0]?.id) {
          setNewSinceLastRefresh(Math.max(0, res.total - previousTotal))
        }
        setLastRefreshedAt(new Date())
      } finally {
        if (!silent) setLoading(false)
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [page, pageSize, debouncedSearch, hotlistActive],
  )

  // When a non-empty search starts, jump to page 1 (so reps see the first
  // slice of matches) AND remember the page they were on so we can restore
  // it on clear. Also drop a non-default QuickFilter: the server returns
  // matching rows but the client-side QuickFilter would silently strip
  // most of them, making it look like search broke. Mirrors
  // Opportunities.tsx:499-505.
  useEffect(() => {
    const trimmed = debouncedSearch.trim()
    if (trimmed) {
      // Search just started or changed. Stash page on the first transition
      // (don't overwrite if we're already in a search).
      if (pageBeforeSearchRef.current === null) {
        pageBeforeSearchRef.current = page
      }
      setPage(1)
      if (quickFilter !== 'all') setQuickFilter('all')
    } else if (pageBeforeSearchRef.current !== null) {
      // Search just cleared — restore the prior page.
      setPage(pageBeforeSearchRef.current)
      pageBeforeSearchRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debouncedSearch])

  useEffect(() => {
    fetchData()
    // Scroll back to the top of the list so users see the new page's rows
    // instead of staying anchored at the previous page's footer.
    if (typeof window !== 'undefined') {
      window.scrollTo({ top: 0, behavior: 'smooth' })
    }
    // Clear the "+N new since last refresh" indicator on any manual nav
    // (page change or new search) since the diff baseline just moved.
    setNewSinceLastRefresh(0)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, debouncedSearch])

  // Auto-refresh every 30s while the user is on page 1 with no active search.
  // We deliberately skip polling while paginating or searching so the user
  // never has the rug pulled out from under them mid-task. The interval is
  // long enough to avoid hammering the API (org has 380k+ prospects, the
  // list query is the heaviest hit on /crm/prospects) and short enough that
  // new CTM/Meta intake feels live rather than batched.
  // Global Cmd/Ctrl+K focuses the search input from anywhere on the page.
  // Esc inside the input clears it.
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
        e.preventDefault()
        searchInputRef.current?.focus()
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [])

  useEffect(() => {
    if (page !== 1) return
    if (debouncedSearch.trim()) return
    const id = window.setInterval(() => {
      fetchData({ silent: true })
    }, 30_000)
    return () => window.clearInterval(id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, debouncedSearch])

  // Quick-filter logic
  const quickFiltered = useMemo(() => {
    switch (quickFilter) {
      case 'mine':
        if (!currentUserId) return prospects
        return prospects.filter(o => o.owner_user_id === currentUserId)
      case 'overdue': {
        const now = Date.now()
        return prospects.filter(o => o.close_date && new Date(o.close_date).getTime() < now && !o.is_closed)
      }
      case 'hotlist':
        // Server-side filter (passed via crmApi.getProspects.hotlist).
        // The server has already narrowed to HOTLIST_STAGES, so we just
        // pass the rows through here untouched.
        return prospects
      case 'no_activity':
        return prospects.filter(o => {
          const days = daysSince(o.updated_at)
          return days === null || days >= 7
        })
      default:
        return prospects
    }
  }, [prospects, quickFilter, currentUserId])

  // Search is now server-side via `search` -> `getProspects()`. The QuickFilter
  // pass below is the only client-side narrowing left (no_activity / overdue /
  // hotlist all need fields the API doesn't filter on directly). What we
  // render = quickFiltered.
  const filtered = quickFiltered

  const ownerNameFn = useCallback((opp: OpportunityItem) => {
    if (!opp.owner_user_id) return '\u2014'
    const member = teamMembers.find((m) => m.user_id === opp.owner_user_id)
    if (!member) return `User #${opp.owner_user_id}`
    return [member.first_name, member.last_name].filter(Boolean).join(' ') || member.email
  }, [teamMembers])

  const handleAssignOwner = async (oppId: string, userId: number) => {
    setAssignDropdown(null)
    const opp = prospects.find(o => o.id === oppId)
    if (!opp) return

    setProspects((prev) => prev.map((o) => o.id === oppId ? { ...o, owner_user_id: userId } : o))
    try {
      await crmApi.updateProspect(oppId, { owner_user_id: userId })
    } catch (err) {
      console.error('Failed to assign owner', err)
      setProspects((prev) => prev.map((o) => o.id === oppId ? { ...o, owner_user_id: opp.owner_user_id } : o))
    }
  }

  // Quick filter counts. NOTE: the QuickFilter narrowing itself is still
  // client-side (only the loaded page is filtered), so per-pill counts
  // would be misleading — they'd say "Mine: 3" when the user actually has
  // 200 across all pages. `all` mirrors the full server total; the other
  // pills are suppressed to 0 (the {count > 0} guard blanks them) until
  // QuickFilters move server-side in Phase 2.
  // `total` is the server-side total for the current filter. When the
  // Hotlist pill is active the total IS the Hotlist count (the only
  // pill that's server-side); when it's not, total is the All count.
  // Showing it on both pills keeps the UI honest at scale.
  const filterCounts = useMemo(() => ({
    all: hotlistActive ? 0 : total,
    mine: 0,
    overdue: 0,
    hotlist: hotlistActive ? total : 0,
    no_activity: 0,
  }), [total, hotlistActive])

  return (
    <CRMLayout>
      <div className="p-6">
        {/* List-view header card */}
        <div className="rounded-t-lg border border-b-0 border-(--hairline) bg-(--surface-2)">
          <div className="px-5 py-3.5 flex items-center justify-between border-b border-(--hairline)">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-lg bg-(--accent-2-soft) flex items-center justify-center">
                <UserSearch className="w-4.5 h-4.5 text-(--accent-2)" />
              </div>
              <div>
                <p className="text-xs text-violet-300 font-medium uppercase tracking-wider">Leads</p>
                {/* Bundle 7.15 — was a dropdown-styled button with a chevron
                    but no menu opens on click. Demoted to plain text until
                    the saved-view selector is actually wired. */}
                <p className="text-(--ink) font-medium text-sm">{viewName}</p>
              </div>
              {/* Bundle 7.15 — removed unwired "Pin list" Tag icon. */}
            </div>

            <div className="flex items-center gap-2">
              <button
                onClick={() => setShowCreate(true)}
                className="px-3.5 py-1.5 rounded-full bg-(--accent-soft) border border-(--accent-line) text-(--accent) hover:bg-(--accent)/25 text-xs font-medium flex items-center gap-1.5 transition-colors"
              >
                <Plus className="w-3.5 h-3.5" /> New
              </button>
              {/* Actions button removed along with the row checkboxes —
                  selection without a bulk action behind it was just teasing
                  reps. Restore both together when bulk operations land. */}
            </div>
          </div>

          {/* Quick filter pills */}
          <div className="px-5 py-2 flex items-center gap-2 border-b border-(--hairline) overflow-x-auto">
            <span className="text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium mr-1">Quick Filters</span>
            {([
              { key: 'all' as QuickFilter, label: 'All', icon: List, count: filterCounts.all },
              { key: 'mine' as QuickFilter, label: 'My Prospects', icon: Users, count: filterCounts.mine },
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

          {/* Toolbar: total count + search + controls */}
          <div className="px-5 py-2.5 flex items-center justify-between text-xs text-(--ink-soft) border-b border-(--hairline)">
            <span>
              {total.toLocaleString()} item{total === 1 ? '' : 's'} {'\u00b7'} Page {page} of {totalPages}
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
                  on the page — position is still shown in the toolbar
                  count ("N items · Page X of Y"). */}
              <div className="relative">
                {isSearchPending ? (
                  <RefreshCw className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-(--accent) animate-spin" />
                ) : (
                  <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-(--ink-mute)" />
                )}
                <input
                  ref={searchInputRef}
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Escape' && search) {
                      e.preventDefault()
                      setSearch('')
                    }
                  }}
                  placeholder="Search name, phone, email, lead ID (⌘K)"
                  className="pl-8 pr-8 py-1.5 w-72 rounded-full bg-(--surface) border border-(--hairline) text-(--ink) text-xs placeholder-gray-500 focus:outline-none focus:border-(--accent-line) focus:ring-1 focus:ring-(--accent-soft) transition-all"
                />
                {search && (
                  <button
                    onClick={() => { setSearch(''); searchInputRef.current?.focus() }}
                    className="absolute right-2 top-1/2 -translate-y-1/2 p-0.5 rounded hover:bg-(--surface-3) text-(--ink-mute) hover:text-(--ink) transition-colors"
                    aria-label="Clear search"
                    title="Clear (Esc)"
                  >
                    <X className="w-3 h-3" />
                  </button>
                )}
              </div>
              {/* Bundle 7.15 — removed unwired Filter icon. Wire it back
                  once a filter panel is built (quick-filter pills handle
                  the common cases in the meantime). */}
              <button onClick={() => fetchData()} className="p-1.5 rounded-lg hover:bg-(--surface-3) text-(--ink-soft) hover:text-(--ink) transition-colors" title="Refresh">
                <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
              </button>
            </div>
          </div>
        </div>

        {/* List View */}
        <div className="rounded-b-lg border border-t-0 border-(--hairline) bg-(--surface) overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="bg-(--surface-2) border-b border-(--hairline) text-[10px] uppercase tracking-wider text-(--ink-mute)">
                  <th className="px-3 py-2.5 w-12 text-left font-medium">#</th>
                  <th className="px-4 py-2.5 text-left font-medium">Lead Name</th>
                  <th className="px-4 py-2.5 text-left font-medium">Account</th>
                  <th className="px-4 py-2.5 text-left font-medium">Amount</th>
                  <th className="px-4 py-2.5 text-left font-medium">Close Date</th>
                  <th className="px-4 py-2.5 text-left font-medium">Owner</th>
                  <th className="px-4 py-2.5 text-left font-medium">Source</th>
                  <th className="px-3 py-2.5 w-10"></th>
                </tr>
              </thead>
              <tbody>
                {loading && (
                  <tr>
                    <td colSpan={8} className="px-4 py-12 text-center text-(--accent) animate-pulse">
                      Loading leads...
                    </td>
                  </tr>
                )}
                {!loading && filtered.length === 0 && (
                  <tr>
                    <td colSpan={8} className="px-4 py-12 text-center text-(--ink-mute)">
                      {debouncedSearch.trim() ? (
                        <>
                          <div className="text-sm">No prospects found for &ldquo;{debouncedSearch.trim()}&rdquo;.</div>
                          <div className="text-[11px] mt-1 text-(--ink-mute)/70">
                            Searches name, phone, email, lead ID, GCLID, and facility name.
                          </div>
                        </>
                      ) : (
                        'No prospects to display.'
                      )}
                    </td>
                  </tr>
                )}
                {!loading &&
                  filtered.map((opp, i) => {
                    const isHovered = hoveredRow === opp.id
                    const lastActDays = daysSince(opp.updated_at)
                    const amount = formatAmount(opp.amount)
                    const ownerName = ownerNameFn(opp)

                    return (
                      <tr
                        key={opp.id}
                        className={`border-b border-(--hairline) transition-colors ${
                          i % 2 === 0
                            ? 'bg-transparent'
                            : 'bg-(--surface-2)/15'
                        } hover:bg-(--surface-3)`}
                        onMouseEnter={() => setHoveredRow(opp.id)}
                        onMouseLeave={() => setHoveredRow(null)}
                      >
                        <td className="px-3 py-2.5 text-(--ink-mute) text-xs">{i + 1}</td>
                        <td className="px-4 py-2.5">
                          <div className="flex items-center gap-2">
                            <div className={`w-2 h-2 rounded-full shrink-0 ${opp.is_won ? 'bg-(--ok)' : opp.is_closed ? 'bg-gray-500' : 'bg-(--accent)'}`} />
                            <button
                              onClick={() => navigate(`${crmBase}/prospects/${opp.id}`)}
                              className="text-(--accent) hover:text-(--accent) hover:underline font-medium text-left truncate"
                            >
                              {prospectName(opp)}
                            </button>
                            {/* Status pill next to name — picks up label + color
                                from the org's lead_status picklist via
                                usePicklists (cached, 5min TTL). Hidden when
                                status is null so legacy rows don't get a
                                visual hole. */}
                            <LeadStatusBadge status={opp.status} size="sm" className="shrink-0" />
                            {opp.is_won && <UserSearch className="w-3 h-3 text-(--ok) shrink-0" />}
                          </div>
                          {/* Hover detail preview strip */}
                          {isHovered && (
                            <div className="flex items-center gap-3 mt-1 text-[10px] text-(--ink-mute) animate-in fade-in">
                              {opp.contact_phone && (
                                <span className="flex items-center gap-1">
                                  <Phone className="w-2.5 h-2.5" />
                                  {opp.contact_phone}
                                </span>
                              )}
                              {opp.description && (
                                <span className="italic truncate max-w-[120px]">{opp.description}</span>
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
                        <td className="px-4 py-2.5 text-(--ink-soft) truncate max-w-[160px]">
                          {opp.facility_name || '\u2014'}
                        </td>
                        <td className="px-4 py-2.5 text-(--ok) font-medium text-xs">
                          {amount || '\u2014'}
                        </td>
                        <td className="px-4 py-2.5 text-(--ink-soft)">{closeDate(opp)}</td>
                        <td className="px-4 py-2.5">
                          <div className="flex items-center gap-1.5">
                            {ownerName !== '\u2014' && <MiniAvatar name={ownerName} />}
                            <span className="text-(--accent) text-xs">{ownerName}</span>
                          </div>
                        </td>
                        <td className="px-4 py-2.5">
                          <div className="flex items-center gap-1.5">
                            <LeadSourceIcon source={opp.lead_source} />
                            <span className="text-[10px] text-(--ink-soft) truncate max-w-[100px]">{opp.lead_source || '\u2014'}</span>
                            {opp.is_won && <span className="text-[9px] px-1.5 py-0.5 rounded-full bg-(--ok-soft) text-(--ok)">Won</span>}
                          </div>
                        </td>
                        <td className="px-3 py-2.5 text-center">
                          {/* Bundle 7.15 — swapped misleading ChevronDown
                              (looked like an expand-row affordance but
                              actually navigates) for ChevronRight, which
                              correctly reads as "open detail page." */}
                          <button
                            onClick={() => navigate(`${crmBase}/prospects/${opp.id}`)}
                            className="text-(--ink-soft) hover:text-(--ink)"
                            aria-label="Open prospect detail"
                          >
                            <ChevronRight className="w-4 h-4" />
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

      {/* New Prospect modal */}
      <CreateLeadModal
        isOpen={showCreate}
        onClose={() => setShowCreate(false)}
        onSuccess={(lead) => {
          setShowCreate(false)
          navigate(`${crmBase}/prospects/${lead.id}`)
        }}
        defaultStatus="prospect"
      />
    </CRMLayout>
  )
}
