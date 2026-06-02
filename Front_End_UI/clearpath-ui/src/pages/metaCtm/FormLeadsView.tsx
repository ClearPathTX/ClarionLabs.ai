import { useEffect, useMemo, useState } from 'react'
import {
  ArrowLeft,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  HelpCircle,
  Loader2,
  MinusCircle,
  RefreshCw,
  RotateCw,
  Search,
  X,
} from 'lucide-react'
import { Button } from '../../components/ui/Button'
import {
  metaFormsApi,
  type CtmForwardStatus,
  type FormLead,
  type FormLeadsPage,
  type FormSyncStats,
  type LeadCtmPresence,
  type MetaForm,
} from '../../services/metaFormsApi'
import { CtmStatusBadge } from './CtmStatusBadge'
import { LeadDetailDrawer } from './LeadDetailDrawer'

interface Props {
  form: MetaForm
  allForms: MetaForm[]
  onBack: () => void
  onOpenManualSync: (formId: string) => void
  onSelectForm: (formId: string) => void
  refreshSignal?: number
  // Which connected CTM account this view is scoped to (undefined = default).
  ctmAccountId?: string
}

type StatusFilter = 'all' | 'success' | 'failed' | 'queued' | 'skipped' | 'unknown'

const PAGE_SIZE = 50

const formatDateTimeCompact = (value: string | null | undefined): string => {
  if (!value) return '—'
  try {
    const d = new Date(value)
    const mm = String(d.getMonth() + 1).padStart(2, '0')
    const dd = String(d.getDate()).padStart(2, '0')
    const hh = String(d.getHours()).padStart(2, '0')
    const mn = String(d.getMinutes()).padStart(2, '0')
    return `${mm}/${dd} ${hh}:${mn}`
  } catch {
    return value
  }
}

const formatDateTime = (value: string | null | undefined): string => {
  if (!value) return '—'
  try {
    return new Date(value).toLocaleString()
  } catch {
    return value
  }
}

const CtmPresenceCell = ({
  presence,
  loading,
}: {
  presence: LeadCtmPresence | undefined
  loading: boolean
}) => {
  // Three visual states: present (✓), not present (—), and unknown/loading
  // (spinner or "?"). The "not present" state is the load-bearing one — it
  // tells the user "we didn't forward this and CTM doesn't have it either."
  if (presence === undefined) {
    if (loading) {
      return (
        <span className="inline-flex items-center gap-1 text-(--ink-mute) text-xs">
          <Loader2 className="w-3.5 h-3.5 animate-spin" />
          Checking…
        </span>
      )
    }
    return (
      <span
        className="inline-flex items-center gap-1 text-(--ink-mute) text-xs"
        title="Presence not yet checked"
      >
        <HelpCircle className="w-3.5 h-3.5" />
        Unknown
      </span>
    )
  }
  if (presence.in_ctm) {
    const tooltip = presence.last_activity_at
      ? `${presence.activity_count} activit${presence.activity_count === 1 ? 'y' : 'ies'} in CTM; most recent ${new Date(presence.last_activity_at).toLocaleString()}`
      : `${presence.activity_count} activit${presence.activity_count === 1 ? 'y' : 'ies'} in CTM`
    return (
      <span
        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] bg-(--ok-soft) text-(--ok) border border-(--ok-line)"
        title={tooltip}
      >
        <CheckCircle2 className="w-3 h-3" />
        In CTM
        {presence.activity_count > 1 && (
          <span className="text-[10px] opacity-70">×{presence.activity_count}</span>
        )}
      </span>
    )
  }
  return (
    <span
      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] bg-(--surface-3) text-(--ink-mute) border border-(--hairline)"
      title="Not found in CTM by caller phone"
    >
      <MinusCircle className="w-3 h-3" />
      Not in CTM
    </span>
  )
}

const STATUS_TABS: { id: StatusFilter; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'success', label: 'Synced' },
  { id: 'failed', label: 'Failed' },
  { id: 'queued', label: 'Pending' },
  { id: 'skipped', label: 'Skipped' },
  { id: 'unknown', label: 'Not tracked' },
]

export const FormLeadsView = ({ form, allForms, onBack, onOpenManualSync, onSelectForm, refreshSignal, ctmAccountId }: Props) => {
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all')
  const [start, setStart] = useState<string>('')
  const [end, setEnd] = useState<string>('')
  const [page, setPage] = useState<FormLeadsPage | null>(null)
  const [stats, setStats] = useState<FormSyncStats | null>(null)
  const [offset, setOffset] = useState(0)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [retryingLeadId, setRetryingLeadId] = useState<number | null>(null)
  const [search, setSearch] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [formPickerOpen, setFormPickerOpen] = useState(false)
  const [formPickerQuery, setFormPickerQuery] = useState('')
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [bulkRetrying, setBulkRetrying] = useState(false)
  const [openLeadId, setOpenLeadId] = useState<number | null>(null)
  // Per-lead "is this in CTM independent of our forwarding" map. Populated
  // asynchronously after each page load via /leads/check-ctm-presence.
  // Backend caches by phone in Redis, so the cost is small on repeat views.
  const [ctmPresence, setCtmPresence] = useState<Record<number, LeadCtmPresence>>({})
  const [presenceLoading, setPresenceLoading] = useState(false)

  // Debounce the free-text search by 350ms so we don't fire a query on every keystroke.
  useEffect(() => {
    const t = setTimeout(() => setDebouncedSearch(search), 350)
    return () => clearTimeout(t)
  }, [search])

  const load = async (newOffset = offset) => {
    setLoading(true)
    setError(null)
    try {
      const [leadsPage, statsResp] = await Promise.all([
        metaFormsApi.listFormLeads(form.form_id, {
          status: statusFilter,
          start: start ? new Date(`${start}T00:00:00`).toISOString() : undefined,
          end: end ? new Date(`${end}T23:59:59`).toISOString() : undefined,
          limit: PAGE_SIZE,
          offset: newOffset,
          q: debouncedSearch || undefined,
        }),
        metaFormsApi.getFormSyncStats(form.form_id),
      ])
      setPage(leadsPage)
      setStats(statsResp)
      setOffset(newOffset)
    } catch (e: any) {
      setError(e?.message || 'Failed to load leads')
    } finally {
      setLoading(false)
    }
  }

  // Reset offset + selection whenever the form, status, date range, or search changes.
  useEffect(() => {
    setOffset(0)
    setSelected(new Set())
    load(0)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [form.form_id, statusFilter, start, end, debouncedSearch])

  // External refresh signal — bumped by parent when a manual sync queues, so
  // we pick up the freshly-marked 'queued' rows without waiting for user action.
  useEffect(() => {
    if (refreshSignal === undefined || refreshSignal === 0) return
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshSignal])

  // Whenever a new page of leads loads, ask the backend which of these leads
  // already exist in CTM (independent of our forwarding state). Cancels via
  // abandoned-effect pattern if the user pages away mid-flight.
  useEffect(() => {
    if (!page || page.items.length === 0) return
    let cancelled = false
    const ids = page.items.map((l) => l.lead_id)
    setPresenceLoading(true)
    metaFormsApi
      .checkCtmPresence(ids, ctmAccountId)
      .then((resp) => {
        if (cancelled) return
        setCtmPresence((prev) => {
          const next = { ...prev }
          for (const r of resp.results) next[r.lead_id] = r
          return next
        })
      })
      .catch(() => {
        // Soft-fail — the column just shows "unknown" if presence lookup fails.
      })
      .finally(() => {
        if (!cancelled) setPresenceLoading(false)
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, ctmAccountId])

  const handleRetry = async (lead: FormLead, force = false) => {
    setRetryingLeadId(lead.lead_id)
    try {
      await metaFormsApi.resyncSingleLead(lead.lead_id, { force })
      // Optimistically update the row
      if (page) {
        setPage({
          ...page,
          items: page.items.map((l) =>
            l.lead_id === lead.lead_id
              ? { ...l, ctm_forward_status: 'queued' as CtmForwardStatus }
              : l,
          ),
        })
      }
      // Refetch shortly after to pick up the real outcome.
      setTimeout(() => load(), 3000)
    } catch (e: any) {
      setError(e?.message || 'Retry failed')
    } finally {
      setRetryingLeadId(null)
    }
  }

  const total = page?.total ?? 0
  const totalPages = Math.ceil(total / PAGE_SIZE)
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1

  const pageStats = page?.page_stats

  const tabBadgeCount = useMemo(() => {
    if (!pageStats) return null
    return pageStats
  }, [pageStats])

  // Phone-style queries (≥7 digits) are filtered server-side via phone_number_hash.
  // Non-digit queries fall back to a client-side name filter on the loaded page —
  // full_name is encrypted so server-side ILIKE isn't viable without decrypt-all.
  const searchHasEnoughDigits = useMemo(() => {
    return debouncedSearch.replace(/\D/g, '').length >= 7
  }, [debouncedSearch])

  const filteredItems = useMemo(() => {
    if (!page) return []
    const q = debouncedSearch.trim().toLowerCase()
    if (!q || searchHasEnoughDigits) return page.items
    return page.items.filter((lead) => (lead.name || '').toLowerCase().includes(q))
  }, [page, debouncedSearch, searchHasEnoughDigits])

  // Bulk-retry the currently selected lead ids. Optimistically flip rows to
  // 'queued' so the table updates immediately.
  const handleBulkRetry = async (force: boolean) => {
    if (selected.size === 0) return
    const ids = Array.from(selected)
    setBulkRetrying(true)
    try {
      const result = await metaFormsApi.bulkResyncLeads(ids, { force })
      if (page) {
        const idSet = new Set(ids)
        setPage({
          ...page,
          items: page.items.map((l) =>
            idSet.has(l.lead_id)
              ? { ...l, ctm_forward_status: 'queued' as CtmForwardStatus }
              : l,
          ),
        })
      }
      setSelected(new Set())
      // Refetch to capture real outcomes after Celery runs them.
      setTimeout(() => load(), 3500)
      // Surface any skipped/missing in the error banner so the operator sees it.
      const notes: string[] = []
      if (result.skipped_already_synced) notes.push(`${result.skipped_already_synced} already synced (use Force re-send)`)
      if (result.missing) notes.push(`${result.missing} missing`)
      if (notes.length) setError(`Queued ${result.queued}. Skipped: ${notes.join(', ')}.`)
    } catch (e: any) {
      setError(e?.message || 'Bulk retry failed')
    } finally {
      setBulkRetrying(false)
    }
  }

  const toggleSelect = (leadId: number) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(leadId)) next.delete(leadId)
      else next.add(leadId)
      return next
    })
  }

  const toggleSelectAllOnPage = () => {
    if (!page) return
    const visibleIds = filteredItems.map((l) => l.lead_id)
    const allSelected = visibleIds.every((id) => selected.has(id))
    setSelected((prev) => {
      const next = new Set(prev)
      if (allSelected) {
        for (const id of visibleIds) next.delete(id)
      } else {
        for (const id of visibleIds) next.add(id)
      }
      return next
    })
  }

  // Form picker filtered list (search by name/page/form_id). Sorted by name asc.
  const pickerForms = useMemo(() => {
    const q = formPickerQuery.trim().toLowerCase()
    const filtered = !q
      ? allForms
      : allForms.filter((f) =>
          (f.form_name || '').toLowerCase().includes(q) ||
          (f.page_name || '').toLowerCase().includes(q) ||
          f.form_id.toLowerCase().includes(q),
        )
    return [...filtered].sort((a, b) =>
      (a.form_name || a.form_id).localeCompare(b.form_name || b.form_id),
    )
  }, [allForms, formPickerQuery])

  return (
    <div className="space-y-4">
      {/* Header row — back + form picker + actions */}
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-2 min-w-0 flex-1">
          <button
            onClick={onBack}
            className="p-2 rounded-lg hover:bg-(--surface-2) text-(--ink-mute) hover:text-(--ink) shrink-0"
            aria-label="Back to monitoring"
            title="Back to monitoring"
          >
            <ArrowLeft className="w-4 h-4" />
          </button>

          {/* Form picker — combobox replaces the static title so users can
              switch forms without leaving the Leads tab. */}
          <div className="relative min-w-0 flex-1 max-w-xl">
            <button
              type="button"
              onClick={() => setFormPickerOpen((v) => !v)}
              className="w-full flex items-center justify-between gap-2 px-3 py-2 bg-(--surface) border border-(--hairline) hover:border-(--accent) rounded-xl text-left"
            >
              <div className="min-w-0">
                <div className="text-sm font-semibold text-(--ink) truncate">
                  {form.form_name || form.form_id}
                </div>
                <div className="text-[11px] text-(--ink-mute) flex items-center gap-2 truncate">
                  {form.page_name && <span className="truncate">{form.page_name}</span>}
                  <span className="font-mono truncate">id: {form.form_id}</span>
                </div>
              </div>
              <ChevronRight
                className={`w-4 h-4 text-(--ink-mute) shrink-0 transition-transform ${formPickerOpen ? 'rotate-90' : ''}`}
              />
            </button>

            {formPickerOpen && (
              <>
                <button
                  className="fixed inset-0 z-10 cursor-default"
                  onClick={() => setFormPickerOpen(false)}
                  aria-label="Close form picker"
                />
                <div className="absolute z-20 mt-1 w-full bg-(--surface) border border-(--hairline-2) rounded-xl shadow-2xl overflow-hidden">
                  <div className="p-2 border-b border-(--hairline)">
                    <div className="relative">
                      <Search className="w-3.5 h-3.5 text-(--ink-mute) absolute left-2.5 top-1/2 -translate-y-1/2" />
                      <input
                        autoFocus
                        type="text"
                        value={formPickerQuery}
                        onChange={(e) => setFormPickerQuery(e.target.value)}
                        placeholder="Search forms by name, page, or id…"
                        className="w-full pl-8 pr-2 py-1.5 bg-(--surface-2) border border-(--hairline) rounded-lg text-xs text-(--ink) placeholder:text-(--ink-mute) focus:outline-none focus:border-(--accent)"
                      />
                    </div>
                  </div>
                  <div className="max-h-80 overflow-y-auto">
                    {pickerForms.length === 0 && (
                      <div className="px-3 py-4 text-xs text-(--ink-mute) text-center">
                        No forms match "{formPickerQuery}"
                      </div>
                    )}
                    {pickerForms.map((f) => {
                      const isCurrent = f.form_id === form.form_id
                      return (
                        <button
                          key={f.form_id}
                          onClick={() => {
                            onSelectForm(f.form_id)
                            setFormPickerOpen(false)
                            setFormPickerQuery('')
                          }}
                          className={`w-full text-left px-3 py-2 hover:bg-(--surface-2) flex items-center justify-between gap-2 ${isCurrent ? 'bg-(--accent-soft)' : ''}`}
                        >
                          <div className="min-w-0">
                            <div className={`text-sm truncate ${isCurrent ? 'text-(--accent)' : 'text-(--ink)'}`}>
                              {f.form_name || f.form_id}
                            </div>
                            <div className="text-[11px] text-(--ink-mute) flex items-center gap-2 truncate">
                              {f.page_name && <span className="truncate">{f.page_name}</span>}
                              <span className="font-mono truncate">{f.form_id}</span>
                            </div>
                          </div>
                          <div className="flex items-center gap-1 shrink-0">
                            {f.forwarding_enabled ? (
                              <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-(--ok-soft) text-(--ok)">
                                on
                              </span>
                            ) : (
                              <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-(--surface-3) text-(--ink-mute)">
                                off
                              </span>
                            )}
                            {(f.forward_error_count || 0) > 0 && (
                              <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-(--crit-soft) text-(--crit)">
                                {f.forward_error_count}
                              </span>
                            )}
                          </div>
                        </button>
                      )
                    })}
                  </div>
                </div>
              </>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <Button variant="secondary" size="sm" onClick={() => load()} disabled={loading}>
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </Button>
          <Button variant="primary" size="sm" onClick={() => onOpenManualSync(form.form_id)}>
            Manual sync
          </Button>
        </div>
      </div>

      {/* Stats summary */}
      {stats && (
        <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
          <div className="bg-(--surface) border border-(--hairline) rounded-xl p-3">
            <div className="text-[11px] text-(--ink-mute)">Total leads</div>
            <div className="text-lg font-semibold text-(--ink)">{stats.total_leads}</div>
          </div>
          <div className="bg-(--surface) border border-(--hairline) rounded-xl p-3">
            <div className="text-[11px] text-(--ink-mute)">Synced</div>
            <div className="text-lg font-semibold text-(--ok)">{stats.success_count}</div>
          </div>
          <div className="bg-(--surface) border border-(--hairline) rounded-xl p-3">
            <div className="text-[11px] text-(--ink-mute)">Failed</div>
            <div className="text-lg font-semibold text-(--crit)">{stats.failed_count}</div>
          </div>
          <div className="bg-(--surface) border border-(--hairline) rounded-xl p-3">
            <div className="text-[11px] text-(--ink-mute)">Pending</div>
            <div className="text-lg font-semibold text-(--warn)">{stats.queued_count}</div>
          </div>
          <div className="bg-(--surface) border border-(--hairline) rounded-xl p-3">
            <div className="text-[11px] text-(--ink-mute)">Not tracked</div>
            <div className="text-lg font-semibold text-(--ink-mute)">{stats.unknown_count}</div>
          </div>
        </div>
      )}

      {/* Filters */}
      <div className="bg-(--surface) border border-(--hairline) rounded-2xl p-3 space-y-3">
        <div className="flex items-center gap-2 flex-wrap">
          {STATUS_TABS.map((tab) => {
            const count = tabBadgeCount && tab.id !== 'all' ? tabBadgeCount[tab.id] ?? 0 : null
            const allCount = tabBadgeCount
              ? tabBadgeCount.success + tabBadgeCount.failed + tabBadgeCount.queued + tabBadgeCount.skipped + tabBadgeCount.unknown
              : null
            return (
              <button
                key={tab.id}
                onClick={() => setStatusFilter(tab.id)}
                className={`px-3 py-1 rounded-full text-xs ${
                  statusFilter === tab.id
                    ? 'bg-(--accent-soft) text-(--accent) border border-(--accent-line)'
                    : 'text-(--ink-mute) hover:text-(--ink) border border-transparent hover:bg-(--surface-2)'
                }`}
              >
                {tab.label}
                {count !== null && (
                  <span className="ml-1.5 text-[10px] opacity-70">{count}</span>
                )}
                {tab.id === 'all' && allCount !== null && (
                  <span className="ml-1.5 text-[10px] opacity-70">{allCount}</span>
                )}
              </button>
            )
          })}
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <label className="text-xs text-(--ink-mute) flex items-center gap-2">
            From
            <input
              type="date"
              value={start}
              onChange={(e) => setStart(e.target.value)}
              className="px-2 py-1 bg-(--surface-2) border border-(--hairline) rounded-lg text-xs text-(--ink) focus:outline-none focus:border-(--accent)"
            />
          </label>
          <label className="text-xs text-(--ink-mute) flex items-center gap-2">
            To
            <input
              type="date"
              value={end}
              onChange={(e) => setEnd(e.target.value)}
              className="px-2 py-1 bg-(--surface-2) border border-(--hairline) rounded-lg text-xs text-(--ink) focus:outline-none focus:border-(--accent)"
            />
          </label>
          {(start || end) && (
            <button
              onClick={() => {
                setStart('')
                setEnd('')
              }}
              className="text-xs text-(--ink-mute) hover:text-(--ink)"
            >
              Clear
            </button>
          )}

          {/* Search: digits → server-side phone hash (full corpus), text →
              client-side name filter on the loaded page. */}
          <div className="relative ml-auto">
            <Search className="w-3.5 h-3.5 text-(--ink-mute) absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search by phone (any) or name (this page)…"
              className="pl-8 pr-7 py-1 bg-(--surface-2) border border-(--hairline) rounded-lg text-xs text-(--ink) placeholder:text-(--ink-mute) focus:outline-none focus:border-(--accent) w-72"
            />
            {search && (
              <button
                onClick={() => setSearch('')}
                className="absolute right-1.5 top-1/2 -translate-y-1/2 p-0.5 rounded text-(--ink-mute) hover:text-(--ink) hover:bg-(--surface-3)"
                title="Clear search"
              >
                <X className="w-3 h-3" />
              </button>
            )}
          </div>
        </div>
        {searchHasEnoughDigits && (
          <div className="text-[11px] text-(--ink-mute) flex items-center gap-1">
            <Search className="w-3 h-3" />
            Phone-hash search — finds matches across all pages, not just this one.
          </div>
        )}
      </div>

      {error && (
        <div className="p-3 bg-(--crit-soft) border border-(--crit-line) rounded-xl text-(--crit) text-sm">
          {error}
        </div>
      )}

      {/* Bulk action bar — appears when leads are selected. */}
      {selected.size > 0 && (
        <div className="bg-(--accent-soft) border border-(--accent-line) rounded-xl px-4 py-2 flex items-center justify-between gap-3">
          <div className="text-sm text-(--accent) flex items-center gap-2">
            <span className="font-semibold">{selected.size} selected</span>
            <button
              onClick={() => setSelected(new Set())}
              className="text-xs text-(--ink-mute) hover:text-(--ink)"
            >
              Clear
            </button>
          </div>
          <div className="flex items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => handleBulkRetry(false)}
              disabled={bulkRetrying}
              title="Retry forwarding for the selected leads (skips already-synced)"
            >
              <RotateCw className={`w-3.5 h-3.5 ${bulkRetrying ? 'animate-spin' : ''}`} />
              Retry selected
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={() => handleBulkRetry(true)}
              disabled={bulkRetrying}
              title="Force re-send even already-synced leads (creates duplicates in CTM)"
            >
              Force re-send
            </Button>
          </div>
        </div>
      )}

      {/* Lead table */}
      <div className="bg-(--surface) border border-(--hairline) rounded-2xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead className="bg-(--surface-2) text-(--ink-mute) text-[11px] uppercase tracking-wide">
              <tr>
                <th className="px-4 py-3 w-10">
                  <input
                    type="checkbox"
                    aria-label="Select all on this page"
                    checked={
                      filteredItems.length > 0 &&
                      filteredItems.every((l) => selected.has(l.lead_id))
                    }
                    onChange={toggleSelectAllOnPage}
                    className="accent-(--accent) cursor-pointer"
                  />
                </th>
                <th className="text-left px-4 py-3 font-medium">Created</th>
                <th className="text-left px-4 py-3 font-medium">Name</th>
                <th className="text-left px-4 py-3 font-medium">Phone</th>
                <th className="text-left px-4 py-3 font-medium">CTM status</th>
                <th className="text-left px-4 py-3 font-medium" title="Whether this lead exists in CTM by phone, independent of whether we forwarded it">
                  In CTM
                  {presenceLoading && (
                    <Loader2 className="inline w-3 h-3 ml-1 animate-spin text-(--ink-mute)" />
                  )}
                </th>
                <th className="text-left px-4 py-3 font-medium">Forwarded at</th>
                <th className="text-left px-4 py-3 font-medium">Attempts</th>
                <th className="text-left px-4 py-3 font-medium">Last error</th>
                <th className="text-right px-4 py-3 font-medium">Actions</th>
              </tr>
            </thead>
            <tbody>
              {loading && !page && (
                <tr>
                  <td colSpan={10} className="text-center py-8 text-(--ink-mute) text-sm">
                    Loading…
                  </td>
                </tr>
              )}
              {page && filteredItems.length === 0 && (
                <tr>
                  <td colSpan={10} className="text-center py-8 text-(--ink-mute) text-sm">
                    {page.items.length === 0
                      ? (statusFilter !== 'all' || start || end || debouncedSearch)
                        ? 'No leads match these filters. Try clearing the date range, status, or search.'
                        : 'No leads on this form yet.'
                      : `No leads on this page match "${search}". Try a different page or clear the search.`}
                  </td>
                </tr>
              )}
              {filteredItems.map((lead) => {
                const isRetrying = retryingLeadId === lead.lead_id
                const isSelected = selected.has(lead.lead_id)
                return (
                  <tr
                    key={lead.lead_id}
                    onClick={() => setOpenLeadId(lead.lead_id)}
                    className={`border-t border-(--hairline) cursor-pointer transition-colors ${
                      isSelected ? 'bg-(--accent-soft)/40' : 'hover:bg-(--surface-2)/40'
                    }`}
                  >
                    <td className="px-4 py-3" onClick={(e) => e.stopPropagation()}>
                      <input
                        type="checkbox"
                        checked={isSelected}
                        onChange={() => toggleSelect(lead.lead_id)}
                        aria-label={`Select lead ${lead.lead_id}`}
                        className="accent-(--accent) cursor-pointer"
                      />
                    </td>
                    <td className="px-4 py-3 text-(--ink-soft) whitespace-nowrap" title={formatDateTime(lead.created_at)}>
                      {formatDateTimeCompact(lead.created_at)}
                    </td>
                    <td className="px-4 py-3 text-(--ink) max-w-[220px] truncate">
                      {lead.name || '—'}
                    </td>
                    <td className="px-4 py-3 text-(--ink-soft) font-mono text-xs whitespace-nowrap">
                      {lead.phone || '—'}
                    </td>
                    <td className="px-4 py-3">
                      <CtmStatusBadge status={lead.ctm_forward_status} />
                    </td>
                    <td className="px-4 py-3">
                      <CtmPresenceCell presence={ctmPresence[lead.lead_id]} loading={presenceLoading} />
                    </td>
                    <td className="px-4 py-3 text-(--ink-soft) text-xs whitespace-nowrap" title={formatDateTime(lead.ctm_forwarded_at)}>
                      {formatDateTimeCompact(lead.ctm_forwarded_at)}
                    </td>
                    <td className="px-4 py-3 text-(--ink-soft) text-xs">{lead.ctm_attempt_count}</td>
                    <td className="px-4 py-3 text-(--crit) text-xs max-w-[320px] truncate" title={lead.ctm_last_error || ''}>
                      {lead.ctm_last_error || '—'}
                    </td>
                    <td className="px-4 py-3 text-right" onClick={(e) => e.stopPropagation()}>
                      <button
                        onClick={() => handleRetry(lead, lead.ctm_forward_status === 'success')}
                        disabled={isRetrying || lead.ctm_forward_status === 'queued'}
                        className="inline-flex items-center gap-1 px-2 py-1 text-xs rounded-lg border border-(--hairline) hover:border-(--accent) hover:text-(--accent) disabled:opacity-50 disabled:cursor-not-allowed"
                        title={
                          lead.ctm_forward_status === 'success'
                            ? 'Force re-send this synced lead'
                            : 'Retry forwarding this lead'
                        }
                      >
                        <RotateCw className={`w-3 h-3 ${isRetrying ? 'animate-spin' : ''}`} />
                        {lead.ctm_forward_status === 'success' ? 'Re-send' : 'Retry'}
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        {page && total > PAGE_SIZE && (
          <div className="flex items-center justify-between border-t border-(--hairline) px-3 py-2 text-xs text-(--ink-mute)">
            <div>
              Page {currentPage} of {totalPages} • {total.toLocaleString()} leads
            </div>
            <div className="flex items-center gap-1">
              <button
                onClick={() => load(Math.max(0, offset - PAGE_SIZE))}
                disabled={offset === 0 || loading}
                className="p-1.5 rounded-lg hover:bg-(--surface-2) disabled:opacity-30"
                aria-label="Previous page"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <button
                onClick={() => load(offset + PAGE_SIZE)}
                disabled={offset + PAGE_SIZE >= total || loading}
                className="p-1.5 rounded-lg hover:bg-(--surface-2) disabled:opacity-30"
                aria-label="Next page"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Lead detail drawer — opens when a row is clicked. */}
      {openLeadId !== null && (
        <LeadDetailDrawer
          leadId={openLeadId}
          onClose={() => setOpenLeadId(null)}
          onRetried={() => {
            // The drawer already refetches its own data; we refresh the table
            // to pick up the queued/success state too.
            setTimeout(() => load(), 1500)
          }}
        />
      )}
    </div>
  )
}

export default FormLeadsView
