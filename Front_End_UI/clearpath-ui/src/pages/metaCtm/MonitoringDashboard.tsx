import { useEffect, useMemo, useState } from 'react'
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  Clock,
  ExternalLink,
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
} from '../../services/metaFormsApi'

interface Props {
  onOpenLeads: (formId: string) => void
  onOpenManualSync: (formId: string) => void
  refreshSignal?: number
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

const FormCard = ({
  card,
  onOpenLeads,
  onOpenManualSync,
}: {
  card: FormHealthCard
  onOpenLeads: (formId: string) => void
  onOpenManualSync: (formId: string) => void
}) => {
  // Whole card is a click target into the leads view; the inner buttons use
  // stopPropagation so they don't double-fire.
  return (
    <div
      onClick={() => onOpenLeads(card.form_id)}
      className="bg-(--surface) border border-(--hairline) hover:border-(--accent) hover:shadow-md rounded-2xl p-4 cursor-pointer transition-all group"
    >
      <div className="flex items-start justify-between gap-3 mb-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="font-semibold text-(--ink) group-hover:text-(--accent) truncate max-w-md transition-colors">
              {card.form_name || card.form_id}
            </span>
            <HealthBadge health={card.health} />
          </div>
          <div className="text-[11px] text-(--ink-mute) mt-0.5 flex items-center gap-2 flex-wrap">
            {card.page_name && <span>{card.page_name}</span>}
            <span className="font-mono">id: {card.form_id}</span>
            {!card.forwarding_enabled && (
              <span className="text-(--warn)">forwarding off</span>
            )}
            {card.forwarding_enabled && !card.ctm_receiver_url_set && (
              <span className="text-(--warn)">no URL set</span>
            )}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-4 gap-3 mb-3">
        <StatCell label="Synced 24h" value={card.success_24h} tone={card.success_24h > 0 ? 'ok' : 'default'} />
        <StatCell label="Failed 24h" value={card.failed_24h} tone={card.failed_24h > 0 ? 'crit' : 'default'} />
        <StatCell label="Pending" value={card.queued} tone={card.queued > 0 ? 'warn' : 'default'} />
        <StatCell
          label="Last sync"
          value={formatRelative(card.last_forwarded_at)}
        />
      </div>

      {card.latest_error && (
        <div className="mb-3 p-2 bg-(--crit-soft) border border-(--crit-line) rounded-lg text-(--crit) text-[11px] flex items-start gap-1.5">
          <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
          <span className="line-clamp-2">{card.latest_error}</span>
        </div>
      )}

      <div className="flex items-center justify-between gap-2">
        <span className="text-xs text-(--accent) group-hover:underline flex items-center gap-1">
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

const HEALTH_FILTERS: { id: HealthFilter; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'failing', label: 'Failing' },
  { id: 'degraded', label: 'Degraded' },
  { id: 'healthy', label: 'Healthy' },
  { id: 'inactive', label: 'Inactive' },
]

export const MonitoringDashboard = ({ onOpenLeads, onOpenManualSync, refreshSignal }: Props) => {
  const [overview, setOverview] = useState<MonitoringOverview | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [healthFilter, setHealthFilter] = useState<HealthFilter>('all')

  const filteredForms = useMemo(() => {
    if (!overview) return []
    const q = search.trim().toLowerCase()
    return overview.forms.filter((f) => {
      if (healthFilter !== 'all' && f.health !== healthFilter) return false
      if (!q) return true
      return (
        (f.form_name || '').toLowerCase().includes(q) ||
        (f.page_name || '').toLowerCase().includes(q) ||
        f.form_id.toLowerCase().includes(q)
      )
    })
  }, [overview, search, healthFilter])

  const healthCounts = useMemo(() => {
    const counts: Record<HealthFilter, number> = {
      all: 0, failing: 0, degraded: 0, healthy: 0, inactive: 0,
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
      const data = await metaFormsApi.getMonitoringOverview()
      setOverview(data)
    } catch (e: any) {
      setError(e?.message || 'Failed to load monitoring overview')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
    // Poll every 30s so the dashboard stays roughly fresh without aggressive load.
    const t = setInterval(load, 30000)
    return () => clearInterval(t)
  }, [])

  // External refresh signal — bumped by parent when manual sync queues, etc.
  useEffect(() => {
    if (refreshSignal === undefined || refreshSignal === 0) return
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshSignal])

  return (
    <div className="space-y-4">
      {/* Top stats strip */}
      <div className="grid grid-cols-3 gap-3">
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
            <TriangleAlert className="w-4 h-4" /> Forms failing
          </div>
          <div className="text-2xl font-semibold text-(--warn) mt-1">
            {overview?.totals.forms_failing ?? '—'}
          </div>
        </div>
      </div>

      {/* Refresh button */}
      <div className="flex items-center justify-between">
        <div className="text-xs text-(--ink-mute) flex items-center gap-1.5">
          <Clock className="w-3.5 h-3.5" />
          Auto-refreshing every 30 seconds
        </div>
        <Button variant="secondary" size="sm" onClick={load} disabled={loading}>
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </Button>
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

      {/* Filter row: health chips + search */}
      {overview && overview.forms.length > 0 && (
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
              placeholder="Search forms by name, page, or id…"
              className="pl-8 pr-2 py-1.5 bg-(--surface-2) border border-(--hairline) rounded-lg text-xs text-(--ink) placeholder:text-(--ink-mute) focus:outline-none focus:border-(--accent) w-72"
            />
          </div>
        </div>
      )}

      {/* Form cards */}
      {overview && overview.forms.length === 0 && (
        <div className="text-sm text-(--ink-mute) p-6 text-center bg-(--surface) border border-(--hairline) rounded-2xl">
          No Meta lead forms configured yet. Configure forms in the Configuration tab.
        </div>
      )}
      {overview && overview.forms.length > 0 && filteredForms.length === 0 && (
        <div className="text-sm text-(--ink-mute) p-6 text-center bg-(--surface) border border-(--hairline) rounded-2xl">
          No forms match these filters.{' '}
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
      {overview && filteredForms.length > 0 && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
          {filteredForms.map((card) => (
            <FormCard
              key={card.form_id}
              card={card}
              onOpenLeads={onOpenLeads}
              onOpenManualSync={onOpenManualSync}
            />
          ))}
        </div>
      )}
    </div>
  )
}

export default MonitoringDashboard
