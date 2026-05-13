import { useMemo } from 'react'
import { Search, Building2, User, ShieldCheck, Clock, ArrowUpRight } from 'lucide-react'
import type { BillerVOBQueueItem } from '../../../services/billerApi'

interface BillerVOBListProps {
  items: BillerVOBQueueItem[]
  loading: boolean
  search: string
  onSearchChange: (v: string) => void
  statusFilter: string[]
  onStatusFilterChange: (statuses: string[]) => void
  sort: SortKey
  onSortChange: (s: SortKey) => void
  onOpen: (vobId: string) => void
  currentUserId?: number | null
}

export type SortKey = 'newest' | 'oldest' | 'priority'

const STATUS_PILLS: { key: string; label: string; tone: string }[] = [
  { key: 'sent',                 label: 'Sent',                tone: 'border-sky-500/40 text-sky-300' },
  { key: 'in_progress',          label: 'In Progress',         tone: 'border-amber-500/40 text-amber-300' },
  { key: 'pending_approval',     label: 'Pending Approval',    tone: 'border-orange-500/40 text-orange-300' },
  { key: 'approved',             label: 'Approved',            tone: 'border-emerald-500/40 text-emerald-300' },
  { key: 'approved_with_funds',  label: 'Approved w/ Funds',   tone: 'border-emerald-500/40 text-emerald-300' },
  { key: 'denied',               label: 'Denied',              tone: 'border-rose-500/40 text-rose-300' },
]

const STATUS_LABEL: Record<string, string> =
  Object.fromEntries(STATUS_PILLS.map((p) => [p.key, p.label]))

function statusTone(s: string): string {
  return STATUS_PILLS.find((p) => p.key === s)?.tone ?? 'border-slate-600 text-slate-300'
}

function relativeTime(iso: string | null): string {
  if (!iso) return '—'
  const t = new Date(iso).getTime()
  if (isNaN(t)) return '—'
  const diff = Date.now() - t
  const mins = Math.floor(diff / 60_000)
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins}m ago`
  const hrs = Math.floor(mins / 60)
  if (hrs < 24) return `${hrs}h ago`
  const days = Math.floor(hrs / 24)
  return `${days}d ago`
}

export const BillerVOBList = ({
  items,
  loading,
  search,
  onSearchChange,
  statusFilter,
  onStatusFilterChange,
  sort,
  onSortChange,
  onOpen,
  currentUserId,
}: BillerVOBListProps) => {
  const toggleStatus = (key: string) => {
    if (statusFilter.includes(key)) {
      onStatusFilterChange(statusFilter.filter((s) => s !== key))
    } else {
      onStatusFilterChange([...statusFilter, key])
    }
  }

  // Client-side search across patient + insurance + member ID. Backend
  // filtering by status is what billers do most; cheap text search on the
  // already-fetched page is plenty for the typical queue size.
  const visible = useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return items
    return items.filter((v) =>
      [v.lead_name, v.insurance_provider, v.member_id]
        .filter(Boolean)
        .some((field) => String(field).toLowerCase().includes(q))
    )
  }, [items, search])

  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900/60">
      <div className="flex flex-wrap items-center gap-2 border-b border-slate-800 p-3">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
          <input
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search patient, insurance, member ID…"
            className="w-full rounded-md border border-slate-800 bg-slate-950 py-1.5 pl-9 pr-3 text-sm text-slate-200 placeholder-slate-500 focus:border-teal-500/50 focus:outline-none focus:ring-1 focus:ring-teal-500/40"
          />
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {STATUS_PILLS.map(({ key, label, tone }) => {
            const active = statusFilter.includes(key)
            return (
              <button
                key={key}
                type="button"
                onClick={() => toggleStatus(key)}
                className={`rounded-full border px-2.5 py-0.5 text-xs font-medium transition ${
                  active
                    ? `${tone} bg-slate-950/60`
                    : 'border-slate-700 text-slate-400 hover:border-slate-600 hover:text-slate-200'
                }`}
                aria-pressed={active}
              >
                {label}
              </button>
            )
          })}
        </div>
        <select
          value={sort}
          onChange={(e) => onSortChange(e.target.value as SortKey)}
          className="rounded-md border border-slate-800 bg-slate-950 px-2 py-1 text-xs text-slate-300 focus:border-teal-500/50 focus:outline-none"
        >
          <option value="newest">Newest first</option>
          <option value="oldest">Oldest first</option>
          <option value="priority">Priority (high → low)</option>
        </select>
      </div>

      {loading ? (
        <div className="p-8 text-center text-sm text-slate-500">Loading queue…</div>
      ) : visible.length === 0 ? (
        <div className="p-8 text-center text-sm text-slate-500">
          {items.length === 0
            ? 'All caught up. Check back later or claim an unassigned VOB.'
            : 'No VOBs match the current filters.'}
        </div>
      ) : (
        <ul className="divide-y divide-slate-800">
          {visible.map((v) => {
            const claimedByMe = v.pulled_by_user_id != null && v.pulled_by_user_id === currentUserId
            const unclaimed = v.pulled_by_user_id == null
            return (
              <li
                key={v.id}
                className={`flex items-center gap-4 px-4 py-3 hover:bg-slate-900 ${
                  claimedByMe ? 'border-l-2 border-teal-500/60' : ''
                }`}
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <User className="h-4 w-4 text-slate-500" />
                    <span className="truncate text-sm font-medium text-slate-100">
                      {v.lead_name || `Lead #${v.lead_id}`}
                    </span>
                    <span
                      className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${statusTone(
                        v.status,
                      )}`}
                    >
                      {STATUS_LABEL[v.status] ?? v.status}
                    </span>
                    {v.file_priority === 'high' && (
                      <span className="rounded border border-rose-500/40 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-rose-300">
                        High
                      </span>
                    )}
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-0.5 text-xs text-slate-500">
                    <span className="flex items-center gap-1">
                      <ShieldCheck className="h-3 w-3" />
                      {v.insurance_provider || '—'}
                      {v.member_id ? ` · ${v.member_id}` : ''}
                    </span>
                    {v.facility_name && (
                      <span className="flex items-center gap-1">
                        <Building2 className="h-3 w-3" />
                        {v.facility_name}
                      </span>
                    )}
                    <span className="flex items-center gap-1">
                      <Clock className="h-3 w-3" />
                      Created {relativeTime(v.created_at)}
                      {v.pulled_at ? ` · pulled ${relativeTime(v.pulled_at)}` : ''}
                    </span>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => onOpen(v.id)}
                  className="inline-flex items-center gap-1 rounded-md border border-teal-500/40 bg-teal-500/10 px-3 py-1.5 text-xs font-medium text-teal-200 hover:bg-teal-500/15"
                >
                  {unclaimed ? 'Claim' : 'Open'}
                  <ArrowUpRight className="h-3 w-3" />
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
