import { useEffect, useMemo, useState } from 'react'
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  ExternalLink,
  Link2,
  Moon,
  Pause,
  RefreshCw,
  Search,
  TriangleAlert,
} from 'lucide-react'
import { Button } from '../../components/ui/Button'
import {
  metaFormsApi,
  type FormHealth,
  type FormHealthCard,
  type MonitoringOverview,
  type ReactorHealthCard,
} from '../../services/metaFormsApi'

interface Props {
  onOpenLeads: (formId: string) => void
  onOpenManualSync: (formId: string) => void
  refreshSignal?: number
  // Which connected CTM account the dashboard is scoped to (undefined = default).
  ctmAccountId?: string
}

type HealthFilter = 'all' | FormHealth

const HEALTH_META: Record<FormHealth, { label: string; tone: string; Icon: typeof CheckCircle2 }> = {
  healthy: {
    label: 'Healthy',
    tone: 'bg-(--ok-soft) text-(--ok) border border-(--ok-line)',
    Icon: CheckCircle2,
  },
  degraded: {
    label: 'Degraded',
    tone: 'bg-(--warn-soft) text-(--warn) border border-(--warn-line)',
    Icon: TriangleAlert,
  },
  failing: {
    label: 'Failing',
    tone: 'bg-(--crit-soft) text-(--crit) border border-(--crit-line)',
    Icon: AlertCircle,
  },
  // "idle" = correctly configured, just no activity in the last 24h. Distinct
  // from "inactive" (truly off) so users can tell a quiet form from a broken one.
  idle: {
    label: 'Idle',
    tone: 'bg-(--surface-2) text-(--ink-mute) border border-(--hairline)',
    Icon: Moon,
  },
  inactive: {
    label: 'Inactive',
    tone: 'bg-(--surface-3) text-(--ink-mute) border border-(--hairline)',
    Icon: Pause,
  },
}

const HealthBadge = ({ health }: { health: FormHealth }) => {
  const meta = HEALTH_META[health]
  const Icon = meta.Icon
  return (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium ${meta.tone}`}
    >
      <Icon className="w-3 h-3" />
      {meta.label}
    </span>
  )
}

const StatCell = ({
  label,
  value,
  tone = 'default',
}: {
  label: string
  value: number | string
  tone?: 'default' | 'ok' | 'crit' | 'warn'
}) => {
  const toneClass =
    tone === 'ok' ? 'text-(--ok)'
    : tone === 'crit' ? 'text-(--crit)'
    : tone === 'warn' ? 'text-(--warn)'
    : 'text-(--ink)'
  return (
    <div className="flex flex-col">
      <span className="text-[11px] text-(--ink-mute) uppercase tracking-wide">{label}</span>
      <span className={`text-lg font-semibold ${toneClass}`}>{value}</span>
    </div>
  )
}

const formatRelative = (iso: string | null): string => {
  if (!iso) return '—'
  try {
    const ms = Date.now() - new Date(iso).getTime()
    if (ms < 60_000) return 'just now'
    if (ms < 3_600_000) return `${Math.floor(ms / 60_000)}m ago`
    if (ms < 86_400_000) return `${Math.floor(ms / 3_600_000)}h ago`
    return `${Math.floor(ms / 86_400_000)}d ago`
  } catch {
    return iso
  }
}

const truncateUrl = (url: string | null, max = 60): string => {
  if (!url) return ''
  return url.length > max ? `${url.slice(0, max)}…` : url
}

const FormRow = ({
  card,
  onOpenLeads,
  onOpenManualSync,
}: {
  card: FormHealthCard
  onOpenLeads: (formId: string) => void
  onOpenManualSync: (formId: string) => void
}) => {
  return (
    <div
      onClick={() => onOpenLeads(card.form_id)}
      className="bg-(--surface-2) border border-(--hairline) hover:border-(--accent) hover:bg-(--surface) rounded-xl p-3 cursor-pointer transition-all group"
    >
      <div className="flex items-start justify-between gap-3 mb-2">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="font-medium text-(--ink) group-hover:text-(--accent) truncate max-w-md transition-colors text-sm">
              {card.form_name || card.form_id}
            </span>
            <HealthBadge health={card.health} />
            {card.forwarding_enabled && card.ctm_receiver_url_set && (
              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[10px] bg-(--ok-soft) text-(--ok) border border-(--ok-line)">
                Forwarding ON
              </span>
            )}
            {!card.forwarding_enabled && (
              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[10px] bg-(--surface-3) text-(--ink-mute) border border-(--hairline)">
                Forwarding OFF
              </span>
            )}
            {card.forwarding_enabled && !card.ctm_receiver_url_set && (
              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[10px] bg-(--warn-soft) text-(--warn) border border-(--warn-line)">
                No URL set
              </span>
            )}
          </div>
          <div className="text-[11px] text-(--ink-mute) mt-0.5 flex items-center gap-2 flex-wrap">
            {card.page_name && <span>{card.page_name}</span>}
            <span className="font-mono">id: {card.form_id}</span>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-5 gap-3 mb-2">
        <StatCell label="Synced 24h" value={card.success_24h} tone={card.success_24h > 0 ? 'ok' : 'default'} />
        <StatCell label="Failed 24h" value={card.failed_24h} tone={card.failed_24h > 0 ? 'crit' : 'default'} />
        <StatCell label="Skipped 24h" value={card.skipped_24h} tone={card.skipped_24h > 0 ? 'warn' : 'default'} />
        <StatCell label="Pending" value={card.queued} tone={card.queued > 0 ? 'warn' : 'default'} />
        <StatCell label="Last sync" value={formatRelative(card.last_forwarded_at)} />
      </div>

      {card.latest_error && (
        <div className="mb-2 p-2 bg-(--crit-soft) border border-(--crit-line) rounded-lg text-(--crit) text-[11px] flex items-start gap-1.5">
          <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
          <span className="line-clamp-2">{card.latest_error}</span>
        </div>
      )}

      <div className="flex items-center justify-between gap-2">
        <span className="text-[11px] text-(--accent) group-hover:underline flex items-center gap-1">
          View leads <ExternalLink className="w-3 h-3" />
        </span>
        <Button
          variant="secondary"
          size="sm"
          onClick={(e) => {
            e.stopPropagation()
            onOpenManualSync(card.form_id)
          }}
        >
          Manual sync
        </Button>
      </div>
    </div>
  )
}

const ReactorCard = ({
  reactor,
  expanded,
  onToggle,
  onOpenLeads,
  onOpenManualSync,
}: {
  reactor: ReactorHealthCard
  expanded: boolean
  onToggle: () => void
  onOpenLeads: (formId: string) => void
  onOpenManualSync: (formId: string) => void
}) => {
  const ChevIcon = expanded ? ChevronDown : ChevronRight
  return (
    <div className="bg-(--surface) border border-(--hairline) rounded-2xl overflow-hidden">
      <button
        type="button"
        onClick={onToggle}
        className="w-full flex items-start justify-between gap-3 p-4 hover:bg-(--surface-2) transition-colors text-left"
      >
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 flex-wrap">
            <ChevIcon className="w-4 h-4 text-(--ink-mute) shrink-0" />
            <Link2 className="w-4 h-4 text-(--accent) shrink-0" />
            <span className="font-semibold text-(--ink) truncate">{reactor.name}</span>
            <HealthBadge health={reactor.health} />
            <span className="text-[11px] text-(--ink-mute)">
              {reactor.forms.length} form{reactor.forms.length === 1 ? '' : 's'}
            </span>
            {reactor.is_unlinked && (
              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[10px] bg-(--warn-soft) text-(--warn) border border-(--warn-line)">
                Not linked to a reactor
              </span>
            )}
          </div>
          {reactor.receiver_url && (
            <div className="text-[11px] text-(--ink-mute) font-mono mt-1 ml-10 truncate">
              {truncateUrl(reactor.receiver_url, 90)}
            </div>
          )}
        </div>
        <div className="grid grid-cols-4 gap-4 text-right shrink-0">
          <div>
            <div className="text-[10px] text-(--ink-mute) uppercase tracking-wide">Synced 24h</div>
            <div className={`text-lg font-semibold ${reactor.success_24h > 0 ? 'text-(--ok)' : 'text-(--ink)'}`}>
              {reactor.success_24h}
            </div>
          </div>
          <div>
            <div className="text-[10px] text-(--ink-mute) uppercase tracking-wide">Failed</div>
            <div className={`text-lg font-semibold ${reactor.failed_24h > 0 ? 'text-(--crit)' : 'text-(--ink)'}`}>
              {reactor.failed_24h}
            </div>
          </div>
          <div>
            <div className="text-[10px] text-(--ink-mute) uppercase tracking-wide">Skipped</div>
            <div className={`text-lg font-semibold ${reactor.skipped_24h > 0 ? 'text-(--warn)' : 'text-(--ink)'}`}>
              {reactor.skipped_24h}
            </div>
          </div>
          <div>
            <div className="text-[10px] text-(--ink-mute) uppercase tracking-wide">Pending</div>
            <div className={`text-lg font-semibold ${reactor.queued > 0 ? 'text-(--warn)' : 'text-(--ink)'}`}>
              {reactor.queued}
            </div>
          </div>
        </div>
      </button>

      {expanded && (
        <div className="border-t border-(--hairline) p-3 space-y-2 bg-(--surface-1)">
          {reactor.forms.map((f) => (
            <FormRow
              key={f.form_id}
              card={f}
              onOpenLeads={onOpenLeads}
              onOpenManualSync={onOpenManualSync}
            />
          ))}
        </div>
      )}
    </div>
  )
}

const HEALTH_FILTERS: { id: HealthFilter; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'failing', label: 'Failing' },
  { id: 'degraded', label: 'Degraded' },
  { id: 'healthy', label: 'Healthy' },
  { id: 'idle', label: 'Idle' },
  { id: 'inactive', label: 'Inactive' },
]

export const MonitoringDashboard = ({ onOpenLeads, onOpenManualSync, refreshSignal, ctmAccountId }: Props) => {
  const [overview, setOverview] = useState<MonitoringOverview | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [healthFilter, setHealthFilter] = useState<HealthFilter>('all')
  const [expanded, setExpanded] = useState<Record<string, boolean>>({})

  // Filter reactors: a reactor matches if its rollup health matches the filter,
  // OR if any of its child forms matches the search. We keep the parent card
  // visible so the user can drill in.
  const filteredReactors = useMemo<ReactorHealthCard[]>(() => {
    if (!overview) return []
    const q = search.trim().toLowerCase()
    return overview.reactors
      .map((r) => {
        const matchingForms = r.forms.filter((f) => {
          if (healthFilter !== 'all' && f.health !== healthFilter && r.health !== healthFilter) {
            return false
          }
          if (!q) return true
          return (
            (f.form_name || '').toLowerCase().includes(q) ||
            (f.page_name || '').toLowerCase().includes(q) ||
            f.form_id.toLowerCase().includes(q) ||
            r.name.toLowerCase().includes(q)
          )
        })
        // Reactor itself matches the search (by name/URL) — show all its forms.
        const reactorMatches =
          !!q &&
          (r.name.toLowerCase().includes(q) ||
            (r.receiver_url || '').toLowerCase().includes(q))
        if (reactorMatches && matchingForms.length === 0 && healthFilter === 'all') {
          return { ...r, forms: r.forms }
        }
        if (matchingForms.length === 0) return null
        return { ...r, forms: matchingForms }
      })
      .filter((r): r is ReactorHealthCard => r !== null)
  }, [overview, search, healthFilter])

  // Auto-expand reactors that have failing/degraded forms so the user sees the
  // problem on first paint. Once the user manually collapses/expands, their
  // choice sticks until the reactor list changes.
  useEffect(() => {
    if (!overview) return
    setExpanded((prev) => {
      const next = { ...prev }
      for (const r of overview.reactors) {
        const key = r.id || '__unlinked__'
        if (next[key] === undefined) {
          next[key] = r.health === 'failing' || r.health === 'degraded'
        }
      }
      return next
    })
  }, [overview])

  const healthCounts = useMemo(() => {
    const counts: Record<HealthFilter, number> = {
      all: 0, failing: 0, degraded: 0, healthy: 0, idle: 0, inactive: 0,
    }
    if (!overview) return counts
    counts.all = overview.forms.length
    for (const f of overview.forms) counts[f.health]++
    return counts
  }, [overview])

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await metaFormsApi.getMonitoringOverview(ctmAccountId)
      setOverview(data)
    } catch (e: any) {
      setError(e?.message || 'Failed to load monitoring overview')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
    const t = setInterval(load, 30000)
    return () => clearInterval(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ctmAccountId])

  useEffect(() => {
    if (refreshSignal === undefined || refreshSignal === 0) return
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshSignal])

  const toggleReactor = (key: string) =>
    setExpanded((prev) => ({ ...prev, [key]: !prev[key] }))

  const expandAll = () => {
    if (!overview) return
    const next: Record<string, boolean> = {}
    for (const r of overview.reactors) next[r.id || '__unlinked__'] = true
    setExpanded(next)
  }
  const collapseAll = () => setExpanded({})

  return (
    <div className="space-y-4">
      {/* Top stats strip */}
      <div className="grid grid-cols-4 gap-3">
        <div className="bg-(--surface) border border-(--hairline) rounded-2xl p-4">
          <div className="flex items-center gap-2 text-(--ink-mute) text-xs">
            <CheckCircle2 className="w-4 h-4" /> Synced (24h)
          </div>
          <div className="text-2xl font-semibold text-(--ok) mt-1">
            {overview?.totals.success_24h ?? '—'}
          </div>
        </div>
        <div className="bg-(--surface) border border-(--hairline) rounded-2xl p-4">
          <div className="flex items-center gap-2 text-(--ink-mute) text-xs">
            <AlertCircle className="w-4 h-4" /> Failed (24h)
          </div>
          <div className="text-2xl font-semibold text-(--crit) mt-1">
            {overview?.totals.failed_24h ?? '—'}
          </div>
        </div>
        <div className="bg-(--surface) border border-(--hairline) rounded-2xl p-4">
          <div className="flex items-center gap-2 text-(--ink-mute) text-xs">
            <TriangleAlert className="w-4 h-4" /> Skipped (24h)
          </div>
          <div className="text-2xl font-semibold text-(--warn) mt-1">
            {overview?.totals.skipped_24h ?? '—'}
          </div>
        </div>
        <div className="bg-(--surface) border border-(--hairline) rounded-2xl p-4">
          <div className="flex items-center gap-2 text-(--ink-mute) text-xs">
            <Link2 className="w-4 h-4" /> Reactors failing
          </div>
          <div className="text-2xl font-semibold text-(--warn) mt-1">
            {overview?.totals.reactors_failing ?? '—'}
          </div>
        </div>
      </div>

      <div className="flex items-center justify-between">
        <div className="text-xs text-(--ink-mute) flex items-center gap-1.5">
          <Clock className="w-3.5 h-3.5" />
          Auto-refreshing every 30 seconds
        </div>
        <div className="flex items-center gap-2">
          <Button variant="secondary" size="sm" onClick={expandAll}>
            Expand all
          </Button>
          <Button variant="secondary" size="sm" onClick={collapseAll}>
            Collapse all
          </Button>
          <Button variant="secondary" size="sm" onClick={load} disabled={loading}>
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </Button>
        </div>
      </div>

      {error && (
        <div className="p-3 bg-(--crit-soft) border border-(--crit-line) rounded-xl text-(--crit) text-sm flex items-center gap-2">
          <AlertCircle className="w-4 h-4" />
          {error}
        </div>
      )}

      {loading && !overview && (
        <div className="text-sm text-(--ink-mute) flex items-center gap-2">
          <Activity className="w-4 h-4 animate-pulse" />
          Loading monitoring data…
        </div>
      )}

      {/* Filter row */}
      {overview && overview.reactors.length > 0 && (
        <div className="flex items-center gap-3 flex-wrap">
          <div className="flex items-center gap-1 flex-wrap">
            {HEALTH_FILTERS.map((f) => {
              const active = healthFilter === f.id
              const count = healthCounts[f.id]
              return (
                <button
                  key={f.id}
                  onClick={() => setHealthFilter(f.id)}
                  className={`px-3 py-1 rounded-full text-xs ${
                    active
                      ? 'bg-(--accent-soft) text-(--accent) border border-(--accent-line)'
                      : 'text-(--ink-mute) hover:text-(--ink) border border-transparent hover:bg-(--surface-2)'
                  }`}
                >
                  {f.label}
                  <span className="ml-1.5 text-[10px] opacity-70">{count}</span>
                </button>
              )
            })}
          </div>
          <div className="relative ml-auto">
            <Search className="w-3.5 h-3.5 text-(--ink-mute) absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search reactors or forms…"
              className="pl-8 pr-2 py-1.5 bg-(--surface-2) border border-(--hairline) rounded-lg text-xs text-(--ink) placeholder:text-(--ink-mute) focus:outline-none focus:border-(--accent) w-72"
            />
          </div>
        </div>
      )}

      {overview && overview.reactors.length === 0 && (
        <div className="text-sm text-(--ink-mute) p-6 text-center bg-(--surface) border border-(--hairline) rounded-2xl">
          No Meta lead forms configured yet. Configure forms in the Configuration tab.
        </div>
      )}
      {overview && overview.reactors.length > 0 && filteredReactors.length === 0 && (
        <div className="text-sm text-(--ink-mute) p-6 text-center bg-(--surface) border border-(--hairline) rounded-2xl">
          No reactors or forms match these filters.{' '}
          <button
            onClick={() => {
              setSearch('')
              setHealthFilter('all')
            }}
            className="text-(--accent) hover:underline"
          >
            Clear filters
          </button>
        </div>
      )}
      {overview && filteredReactors.length > 0 && (
        <div className="space-y-3">
          {filteredReactors.map((r) => {
            const key = r.id || '__unlinked__'
            return (
              <ReactorCard
                key={key}
                reactor={r}
                expanded={!!expanded[key]}
                onToggle={() => toggleReactor(key)}
                onOpenLeads={onOpenLeads}
                onOpenManualSync={onOpenManualSync}
              />
            )
          })}
        </div>
      )}
    </div>
  )
}

export default MonitoringDashboard
