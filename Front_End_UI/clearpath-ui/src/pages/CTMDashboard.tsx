import { useState, useEffect, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Phone,
  PhoneCall,
  PhoneIncoming,
  PhoneOff,
  Clock,
  Users,
  TrendingUp,
  TrendingDown,
  MapPin,
  BarChart3,
  Activity,
  Target,
  Zap,
  RefreshCw,
  ChevronLeft,
  ChevronRight,
  Play,
  Star,
  Radio,
  Hash,
} from 'lucide-react'
import {
  AreaChart,
  Area,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
} from 'recharts'
import { GlobalNav } from '../components/navigation/GlobalNav'
import { useFacilityFilter } from '../hooks/useFacilityFilter'
import { FacilityFilterPicker } from '../components/facility-filter/FacilityFilterPicker'
import { FacilityFilterBanner } from '../components/facility-filter/FacilityFilterBanner'
import { FilterSelect } from '../components/ui/FilterSelect'
import { ctmDashboardApi } from '../services/ctmDashboardApi'
import { bandAccent } from '../utils/benchmarkBand'
import type {
  CTMKPIs,
  CTMClient,
  VolumeTrendPoint,
  CallStatusBreakdown,
  TrackingSource,
  TrackingNumber,
  TopKeyword,
  AgentPerformance,
  GeoState,
  AttributionRow,
  FirstCallAnalysis,
  CallLogEntry,
  LikelihoodBucket,
} from '../services/ctmDashboardApi'
import '../styles/clarion-tokens.css'
import '../styles/ctm-v2.css'

// ============================================================================
// Constants
// ============================================================================

const TABS = [
  { id: 'overview', label: 'Overview', icon: Activity },
  { id: 'sources', label: 'Sources & Numbers', icon: Radio },
  { id: 'keywords', label: 'Keywords', icon: Hash },
  { id: 'agents', label: 'Agents', icon: Users },
  { id: 'geo', label: 'Geography', icon: MapPin },
  { id: 'calls', label: 'Call Log', icon: Phone },
] as const

type TabId = (typeof TABS)[number]['id']

/* Status colors map to semantic Clarion tokens so they flip with theme.
 * Recharts accepts CSS var() strings directly as fill/stroke values. */
const STATUS_COLORS: Record<string, string> = {
  answered:        'var(--ok)',
  completed:       'var(--ok)',
  delivered:       'var(--mod-ctm)',
  received:        'var(--accent)',
  sent:            'var(--accent)',
  'no answer':     'var(--crit)',
  hangup:          'var(--warn)',
  busy:            'var(--warn)',
  canceled:        'var(--ink-mute)',
  failed:          'var(--crit)',
  delivery_failed: 'var(--crit)',
  undelivered:     'var(--ink-mute)',
  'in progress':   'var(--warn)',
  unknown:         'var(--ink-mute)',
}

/* For status-pill backgrounds where we need a translucent fill, we
 * pair the same status with a "soft" token. Falls back to surface-2. */
const STATUS_SOFT: Record<string, { soft: string; line: string }> = {
  answered:        { soft: 'var(--ok-soft)',     line: 'var(--ok-line)' },
  completed:       { soft: 'var(--ok-soft)',     line: 'var(--ok-line)' },
  delivered:       { soft: 'var(--accent-soft)', line: 'var(--accent-line)' },
  received:        { soft: 'var(--accent-soft)', line: 'var(--accent-line)' },
  sent:            { soft: 'var(--accent-soft)', line: 'var(--accent-line)' },
  'no answer':     { soft: 'var(--crit-soft)',   line: 'var(--crit-line)' },
  hangup:          { soft: 'var(--warn-soft)',   line: 'var(--warn-line)' },
  busy:            { soft: 'var(--warn-soft)',   line: 'var(--warn-line)' },
  canceled:        { soft: 'var(--surface-2)',   line: 'var(--hairline-2)' },
  failed:          { soft: 'var(--crit-soft)',   line: 'var(--crit-line)' },
  delivery_failed: { soft: 'var(--crit-soft)',   line: 'var(--crit-line)' },
  undelivered:     { soft: 'var(--surface-2)',   line: 'var(--hairline-2)' },
  'in progress':   { soft: 'var(--warn-soft)',   line: 'var(--warn-line)' },
  unknown:         { soft: 'var(--surface-2)',   line: 'var(--hairline-2)' },
}

const CHART_COLORS = [
  'var(--ctm-chart-1)',
  'var(--ctm-chart-2)',
  'var(--ctm-chart-3)',
  'var(--ctm-chart-4)',
  'var(--ctm-chart-5)',
  'var(--ctm-chart-6)',
  'var(--ctm-chart-7)',
  'var(--ctm-chart-8)',
]

// ============================================================================
// Helpers
// ============================================================================

function fmtDuration(secs: number | null | undefined): string {
  if (!secs) return '—'
  const m = Math.floor(secs / 60)
  const s = Math.round(secs % 60)
  return m > 0 ? `${m}m ${s}s` : `${s}s`
}

function fmtHours(secs: number | null | undefined): string {
  if (secs == null) return '—'
  if (secs === 0) return '0m'
  const h = Math.floor(secs / 3600)
  const m = Math.round((secs % 3600) / 60)
  if (h > 0) return `${h}h ${m}m`
  return `${m}m`
}

function fmtDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return d.toLocaleString('en-US', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function fmtShortDate(iso: string): string {
  const d = new Date(iso + 'T00:00:00')
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
}

function scoreClass(score: number): string {
  if (score >= 70) return 'ctm-score-high'
  if (score >= 40) return 'ctm-score-mid'
  return 'ctm-score-low'
}

// ============================================================================
// Sub-components
// ============================================================================

function KPICard({
  label,
  value,
  sub,
  icon: Icon,
  accent = 'var(--mod-ctm)',
  trend,
}: {
  label: string
  value: string | number
  sub?: string
  icon: React.ElementType
  accent?: string
  trend?: 'up' | 'down' | null
}) {
  const trendClass = trend === 'up' ? 'ctm-up' : trend === 'down' ? 'ctm-down' : 'ctm-muted'
  return (
    <div
      className="ctm-kpi"
      style={{ ['--kpi-accent' as never]: accent } as React.CSSProperties}
    >
      <div className="ctm-kpi-head">
        <div>
          <p className="ctm-kpi-label">{label}</p>
          <p className="ctm-kpi-value">{value}</p>
          {sub && <p className="ctm-kpi-sub">{sub}</p>}
        </div>
        <div
          className="ctm-kpi-icon"
          style={{
            background: 'color-mix(in srgb, ' + accent + ' 14%, transparent)',
            borderColor: 'color-mix(in srgb, ' + accent + ' 32%, transparent)',
            color: accent,
          }}
        >
          <Icon />
        </div>
      </div>
      {trend && (
        <div className={`ctm-kpi-trend ${trendClass}`}>
          {trend === 'up' ? <TrendingUp size={14} /> : <TrendingDown size={14} />}
        </div>
      )}
    </div>
  )
}

function SectionHeader({ title, sub }: { title: string; sub?: string }) {
  return (
    <div className="ctm-section-head">
      <h3>{title}</h3>
      {sub && <p>{sub}</p>}
    </div>
  )
}

const CustomTooltip = ({ active, payload, label }: any) => {
  if (!active || !payload?.length) return null
  return (
    <div className="ctm-tooltip">
      <div className="ctm-tooltip-label">{label}</div>
      {payload.map((p: any, i: number) => (
        <div key={i} className="ctm-tooltip-row">
          <span className="ctm-tooltip-dot" style={{ background: p.color }} />
          <span className="ctm-tooltip-name">{p.name}</span>
          <span className="ctm-tooltip-value">{p.value?.toLocaleString()}</span>
        </div>
      ))}
    </div>
  )
}

// ============================================================================
// Main Component
// ============================================================================

export const CTMDashboard = () => {
  const navigate = useNavigate()
  const [activeTab, setActiveTab] = useState<TabId>('overview')
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Epic 12 Phase C — per-view facility scope. The picker writes ?facility=
  // to the URL, which ctmDashboardApi (via apiFetch) sends as X-Facility-Id;
  // the backend (Phase B) filters calls to that facility's tracking numbers.
  // `facilityScope` is added to the data-load deps so a scope change refetches.
  const facilityFilter = useFacilityFilter()
  const facilityScope = facilityFilter.effective
  // True when a SPECIFIC facility is selected (not 'all'/aggregate/none) — used
  // to show the "no tracking numbers mapped" guidance instead of a bare zero.
  const isSpecificFacility =
    facilityScope !== null && facilityScope !== facilityFilter.ALL

  // Org selector
  const [clients, setClients] = useState<CTMClient[]>([])
  const [selectedClient, setSelectedClient] = useState<string>('')

  // Date range — separate input state from applied/loaded state
  const [days, setDays] = useState(30)
  const [isCustom, setIsCustom] = useState(false)
  // What the user is typing in the inputs (not yet applied)
  const [customStart, setCustomStart] = useState('')
  const [customEnd, setCustomEnd] = useState('')
  // What has actually been submitted and used for queries
  const [appliedStart, setAppliedStart] = useState('')
  const [appliedEnd, setAppliedEnd] = useState('')

  // Data
  const [kpis, setKpis] = useState<CTMKPIs | null>(null)
  const [volumeTrend, setVolumeTrend] = useState<VolumeTrendPoint[]>([])
  const [callStatus, setCallStatus] = useState<CallStatusBreakdown[]>([])
  const [trackingSources, setTrackingSources] = useState<TrackingSource[]>([])
  const [trackingNumbers, setTrackingNumbers] = useState<TrackingNumber[]>([])
  const [keywords, setKeywords] = useState<TopKeyword[]>([])
  const [agents, setAgents] = useState<AgentPerformance[]>([])
  const [geo, setGeo] = useState<GeoState[]>([])
  const [utmRows, setUtmRows] = useState<AttributionRow[]>([])
  const [_firstCall, setFirstCall] = useState<FirstCallAnalysis | null>(null)
  const [likelihood, setLikelihood] = useState<LikelihoodBucket[]>([])

  // Call log
  const [callLog, setCallLog] = useState<CallLogEntry[]>([])
  const [callTotal, setCallTotal] = useState(0)
  const [callPage, setCallPage] = useState(1)
  const [callTotalPages, setCallTotalPages] = useState(1)
  const [callLogLoading, setCallLogLoading] = useState(false)
  const [statusFilter, setStatusFilter] = useState('')

  const apiOptions = useCallback(() => {
    const base: Record<string, unknown> = selectedClient ? { client: selectedClient } : {}
    if (isCustom && appliedStart && appliedEnd) {
      return { ...base, startDate: appliedStart, endDate: appliedEnd }
    }
    return { ...base, days }
    // facilityScope isn't sent in the body (apiFetch attaches X-Facility-Id
    // from the URL), but it's a dep so a scope change rebuilds apiOptions and
    // re-triggers loadAll/loadCallLog.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isCustom, appliedStart, appliedEnd, days, selectedClient, facilityScope])

  const loadAll = useCallback(async (isRefresh = false) => {
    if (isRefresh) setRefreshing(true)
    else setLoading(true)
    setError(null)
    const opts = apiOptions()

    try {
      const data = await ctmDashboardApi.getAll(opts)
      setKpis(data.kpis)
      setVolumeTrend(data.volume_trend)
      setCallStatus(data.call_status)
      setTrackingSources(data.tracking_sources)
      setTrackingNumbers(data.tracking_numbers)
      setKeywords(data.top_keywords)
      setAgents(data.agents)
      setGeo(data.geo)
      setUtmRows(data.attribution.utm)
      setFirstCall(data.first_call)
      setLikelihood(data.likelihood)
    } catch (e: any) {
      setError(e.message || 'Failed to load CTM data')
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [apiOptions])

  const loadCallLog = useCallback(async (page = 1) => {
    setCallLogLoading(true)
    const opts: Record<string, unknown> = {
      ...apiOptions(),
      page,
      page_size: 50,
      ...(statusFilter ? { call_status: statusFilter } : {}),
    }
    try {
      const res = await ctmDashboardApi.getCalls(opts)
      setCallLog(res.calls)
      setCallTotal(res.total)
      setCallTotalPages(res.total_pages)
      setCallPage(res.page)
    } catch {
      // non-blocking
    } finally {
      setCallLogLoading(false)
    }
  }, [apiOptions, statusFilter])

  // Load client list once on mount
  useEffect(() => {
    ctmDashboardApi.getClients().then((list) => {
      setClients(list)
    }).catch(() => {})
  }, [])

  useEffect(() => {
    loadAll()
  }, [loadAll])

  useEffect(() => {
    if (activeTab === 'calls') loadCallLog(1)
  }, [activeTab, loadCallLog])

  const handleDateChange = (value: string) => {
    if (value === 'custom') {
      setIsCustom(true)
    } else {
      setIsCustom(false)
      setAppliedStart('')
      setAppliedEnd('')
      setCustomStart('')
      setCustomEnd('')
      setDays(Number(value))
    }
  }

  const fixYear = (d: string) => {
    const parts = d.split('-')
    if (parts.length === 3 && parseInt(parts[0]) < 100) {
      parts[0] = String(parseInt(parts[0]) + 2000)
    }
    return parts.join('-')
  }

  // Auto-apply when both dates are filled and end >= start
  const handleCustomStartChange = (val: string) => {
    setCustomStart(val)
    if (val && customEnd && val <= customEnd) {
      setAppliedStart(fixYear(val))
      setAppliedEnd(fixYear(customEnd))
    }
  }

  const handleCustomEndChange = (val: string) => {
    setCustomEnd(val)
    if (customStart && val && customStart <= val) {
      setAppliedStart(fixYear(customStart))
      setAppliedEnd(fixYear(val))
    }
  }

  const applyCustomRange = () => {
    if (!customStart || !customEnd) return
    setAppliedStart(fixYear(customStart))
    setAppliedEnd(fixYear(customEnd))
  }

  // ============================================================================
  // Render helpers
  // ============================================================================

  const maxKeywordCount = keywords[0]?.call_count ?? 1

  // ============================================================================
  // Tabs
  // ============================================================================

  const renderOverview = () => {
    const useBarChart = volumeTrend.length <= 7

    return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
      {/* Volume Trend */}
      <div className="ctm-panel">
        <SectionHeader title="Call Volume Over Time" sub="Daily answered vs missed calls" />
        <ResponsiveContainer width="100%" height={220}>
          {useBarChart ? (
            <BarChart data={volumeTrend} margin={{ top: 4, right: 4, left: -20, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--hairline)" />
              <XAxis dataKey="date" tickFormatter={fmtShortDate} tick={{ fill: 'var(--ink-mute)', fontSize: 10 }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fill: 'var(--ink-mute)', fontSize: 10 }} axisLine={false} tickLine={false} />
              <Tooltip content={<CustomTooltip />} cursor={{ fill: 'var(--surface-2)', opacity: 0.5 }} />
              <Bar dataKey="total" name="Total" fill="var(--mod-ctm)" radius={[4, 4, 0, 0]} />
              <Bar dataKey="answered" name="Answered" fill="var(--ok)" radius={[4, 4, 0, 0]} />
              <Bar dataKey="missed" name="Missed" fill="var(--crit)" radius={[4, 4, 0, 0]} />
            </BarChart>
          ) : (
            <AreaChart data={volumeTrend} margin={{ top: 4, right: 4, left: -20, bottom: 0 }}>
              <defs>
                <linearGradient id="totalGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="var(--mod-ctm)" stopOpacity={0.3} />
                  <stop offset="95%" stopColor="var(--mod-ctm)" stopOpacity={0} />
                </linearGradient>
                <linearGradient id="answeredGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="var(--ok)" stopOpacity={0.3} />
                  <stop offset="95%" stopColor="var(--ok)" stopOpacity={0} />
                </linearGradient>
                <linearGradient id="missedGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="var(--crit)" stopOpacity={0.3} />
                  <stop offset="95%" stopColor="var(--crit)" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--hairline)" />
              <XAxis
                dataKey="date"
                tickFormatter={fmtShortDate}
                tick={{ fill: 'var(--ink-mute)', fontSize: 10 }}
                axisLine={false}
                tickLine={false}
                interval="preserveStartEnd"
              />
              <YAxis tick={{ fill: 'var(--ink-mute)', fontSize: 10 }} axisLine={false} tickLine={false} />
              <Tooltip content={<CustomTooltip />} />
              <Area type="monotone" dataKey="total" name="Total" stroke="var(--mod-ctm)" strokeWidth={2} fill="url(#totalGrad)" />
              <Area type="monotone" dataKey="answered" name="Answered" stroke="var(--ok)" strokeWidth={2} fill="url(#answeredGrad)" />
              <Area type="monotone" dataKey="missed" name="Missed" stroke="var(--crit)" strokeWidth={2} fill="url(#missedGrad)" />
            </AreaChart>
          )}
        </ResponsiveContainer>
      </div>

      {/* Call Status */}
      <div className="ctm-panel">
        <SectionHeader title="Call Status" />
        <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
          <ResponsiveContainer width={160} height={160}>
            <PieChart>
              <Pie
                data={callStatus as any[]}
                dataKey="count"
                nameKey="status"
                cx="50%"
                cy="50%"
                innerRadius={45}
                outerRadius={70}
                strokeWidth={2}
                stroke="transparent"
              >
                {callStatus.map((s) => (
                  <Cell key={s.status} fill={STATUS_COLORS[s.status] ?? 'var(--ink-mute)'} />
                ))}
              </Pie>
              <Tooltip content={<CustomTooltip />} />
            </PieChart>
          </ResponsiveContainer>
          <div className="ctm-legend">
            {callStatus.slice(0, 6).map((s) => (
              <div key={s.status} className="ctm-legend-row">
                <span className="ctm-legend-dot" style={{ background: STATUS_COLORS[s.status] ?? 'var(--ink-mute)' }} />
                <span className="ctm-legend-name">{s.status}</span>
                <span className="ctm-legend-value">{(s.count ?? 0).toLocaleString()}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Likelihood Distribution — only shown when data exists */}
      {likelihood.some((l) => l.count > 0) && (
        <div className="ctm-panel">
          <SectionHeader title="Likelihood Score Distribution" sub="CTM call quality scores (0-100)" />
          <ResponsiveContainer width="100%" height={160}>
            <BarChart data={likelihood} margin={{ top: 4, right: 4, left: -20, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--hairline)" />
              <XAxis dataKey="range" tick={{ fill: 'var(--ink-mute)', fontSize: 9 }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fill: 'var(--ink-mute)', fontSize: 10 }} axisLine={false} tickLine={false} />
              <Tooltip content={<CustomTooltip />} cursor={{ fill: 'var(--surface-2)', opacity: 0.5 }} />
              <Bar dataKey="count" name="Calls" radius={[4, 4, 0, 0]}>
                {likelihood.map((_, i) => (
                  <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
    )
  }

  const renderSources = () => (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
      {/* Tracking Sources */}
      <div className="ctm-panel">
        <SectionHeader title="Tracking Sources" sub="Call volume by source" />
        <div style={{ overflowX: 'auto' }}>
          <table className="ctm-table">
            <thead>
              <tr>
                <th>Source</th>
                <th className="r">Calls</th>
                <th className="r">Unique Callers</th>
                <th className="r">Avg Duration</th>
                <th className="r">Volume</th>
              </tr>
            </thead>
            <tbody>
              {trackingSources.map((s, i) => {
                const maxCalls = trackingSources[0]?.total_calls ?? 1
                return (
                  <tr key={s.tracking_source}>
                    <td>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                        <span className="ctm-rank">{i + 1}</span>
                        <span style={{ fontWeight: 500, maxWidth: 220, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {s.tracking_source}
                        </span>
                      </div>
                    </td>
                    <td className="r ctm-table-num">{s.total_calls.toLocaleString()}</td>
                    <td className="r ctm-table-soft">{s.unique_callers.toLocaleString()}</td>
                    <td className="r ctm-table-soft">{fmtDuration(s.avg_duration)}</td>
                    <td className="r">
                      <div className="ctm-bar-track" style={{ width: 96, marginLeft: 'auto' }}>
                        <div
                          className="ctm-bar-fill"
                          style={{ width: `${(s.total_calls / maxCalls) * 100}%` }}
                        />
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          {trackingSources.length === 0 && (
            <p className="ctm-empty">No tracking source data in this period.</p>
          )}
        </div>
      </div>

      {/* Tracking Numbers */}
      <div className="ctm-panel">
        <SectionHeader title="Tracking Numbers" sub="Performance by individual tracking number" />
        <div style={{ overflowX: 'auto' }}>
          <table className="ctm-table">
            <thead>
              <tr>
                <th>Number</th>
                <th>Source</th>
                <th className="r">Calls</th>
                <th className="r">Unique Callers</th>
                <th className="r">Avg Duration</th>
              </tr>
            </thead>
            <tbody>
              {trackingNumbers.map((n) => (
                <tr key={n.tracking_number}>
                  <td className="ctm-mono" style={{ color: 'var(--mod-ctm)' }}>{n.tracking_number}</td>
                  <td className="ctm-table-mute">{n.tracking_source || '—'}</td>
                  <td className="r ctm-table-num-strong">{n.total_calls.toLocaleString()}</td>
                  <td className="r ctm-table-soft">{n.unique_callers.toLocaleString()}</td>
                  <td className="r ctm-table-soft">{fmtDuration(n.avg_duration)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {trackingNumbers.length === 0 && (
            <p className="ctm-empty">No tracking numbers in this period.</p>
          )}
        </div>
      </div>

      {/* UTM Attribution */}
      {utmRows.length > 0 && (
        <div className="ctm-panel">
          <SectionHeader title="UTM Attribution" sub="Traffic source / medium / campaign breakdown" />
          <div style={{ overflowX: 'auto' }}>
            <table className="ctm-table">
              <thead>
                <tr>
                  <th>Source</th>
                  <th>Medium</th>
                  <th>Campaign</th>
                  <th className="r">Calls</th>
                  <th className="r">Avg Duration</th>
                </tr>
              </thead>
              <tbody>
                {utmRows.map((r, i) => (
                  <tr key={i}>
                    <td style={{ color: 'var(--mod-ctm)' }}>{r.source || '—'}</td>
                    <td className="ctm-table-soft">{r.medium || '—'}</td>
                    <td className="ctm-table-mute" style={{ maxWidth: 220, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{r.campaign || '—'}</td>
                    <td className="r ctm-table-num-strong">{r.call_count.toLocaleString()}</td>
                    <td className="r ctm-table-soft">{fmtDuration(r.avg_duration)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )

  const renderKeywords = () => (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
      <div className="ctm-panel">
        <SectionHeader title="Top Keywords by Call Volume" sub={`${keywords.length} keywords in this period`} />
        {keywords.length > 0 ? (
          <div>
            {keywords.map((k, i) => (
              <div key={k.keyword} className="ctm-keyword-row">
                <span className="ctm-keyword-rank">{i + 1}</span>
                <div className="ctm-keyword-body">
                  <div className="ctm-keyword-head">
                    <span className="ctm-keyword-name">{k.keyword}</span>
                    <div className="ctm-keyword-meta">
                      <span className="ctm-keyword-dur">{fmtDuration(k.avg_duration)}</span>
                      <span className="ctm-keyword-count">{k.call_count.toLocaleString()}</span>
                    </div>
                  </div>
                  <div className="ctm-bar-track ctm-bar-track-thin">
                    <div
                      className="ctm-bar-fill"
                      style={{ width: `${(k.call_count / maxKeywordCount) * 100}%` }}
                    />
                  </div>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="ctm-empty">No keyword data in this period.</p>
        )}
      </div>

      {/* Keyword Bar Chart */}
      {keywords.length > 0 && (
        <div className="ctm-panel">
          <SectionHeader title="Top 10 Keywords — Visual" />
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={keywords.slice(0, 10)} layout="vertical" margin={{ top: 0, right: 16, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--hairline)" horizontal={false} />
              <XAxis type="number" tick={{ fill: 'var(--ink-mute)', fontSize: 10 }} axisLine={false} tickLine={false} />
              <YAxis
                type="category"
                dataKey="keyword"
                width={160}
                tick={{ fill: 'var(--ink-soft)', fontSize: 10 }}
                axisLine={false}
                tickLine={false}
                tickFormatter={(v) => (v.length > 22 ? v.slice(0, 22) + '…' : v)}
              />
              <Tooltip content={<CustomTooltip />} cursor={{ fill: 'var(--surface-2)', opacity: 0.5 }} />
              <Bar dataKey="call_count" name="Calls" radius={[0, 4, 4, 0]}>
                {keywords.slice(0, 10).map((_, i) => (
                  <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  )

  const renderAgents = () => (
    <div className="ctm-panel">
      <SectionHeader title="Agent Performance" sub="Calls handled, duration, and quality scores by agent" />
      {agents.length > 0 ? (
        <div style={{ overflowX: 'auto' }}>
          <table className="ctm-table">
            <thead>
              <tr>
                <th>Agent</th>
                <th className="r">Total Calls</th>
                <th className="r">Total Time</th>
                <th className="r">Wait Time</th>
                <th className="r">Avg Duration</th>
                <th className="r">Avg Talk Time</th>
                <th className="r">Avg Likelihood</th>
              </tr>
            </thead>
            <tbody>
              {agents.map((a, i) => (
                <tr
                  key={a.agent_name}
                  className="ctm-row-clickable"
                  onClick={() => {
                    const isSaas = window.location.pathname.startsWith('/saas/')
                    const base = isSaas ? '/saas/ctm-dashboard' : '/ctm-dashboard'
                    const params = new URLSearchParams()
                    if (isCustom && appliedStart && appliedEnd) {
                      params.set('start_date', appliedStart)
                      params.set('end_date', appliedEnd)
                    } else {
                      params.set('days', String(days))
                    }
                    if (selectedClient) params.set('client', selectedClient)
                    navigate(`${base}/agent/${encodeURIComponent(a.agent_name)}?${params.toString()}`)
                  }}
                >
                  <td>
                    <div className="ctm-agent-cell">
                      <div className="ctm-avatar">{a.agent_name.charAt(0).toUpperCase()}</div>
                      <span className="ctm-agent-name">{a.agent_name}</span>
                      {i === 0 && <Star className="ctm-star" />}
                    </div>
                  </td>
                  <td className="r ctm-table-num">{a.total_calls.toLocaleString()}</td>
                  <td className="r ctm-table-num-strong">{fmtHours(a.total_time)}</td>
                  <td className="r ctm-warn">{fmtHours(a.total_wait_time)}</td>
                  <td className="r ctm-table-soft">{fmtDuration(a.avg_duration)}</td>
                  <td className="r ctm-table-soft">{fmtDuration(a.avg_talk_time)}</td>
                  <td className="r">
                    {a.avg_likelihood > 0 ? (
                      <span className={scoreClass(a.avg_likelihood)}>{a.avg_likelihood.toFixed(0)}</span>
                    ) : (
                      <span className="ctm-score-none">--</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="ctm-empty">No agent data in this period.</p>
      )}

      {/* Agent Bar Chart */}
      {agents.length > 0 && (
        <div style={{ marginTop: 24 }}>
          <SectionHeader title="Calls by Agent" />
          <ResponsiveContainer width="100%" height={Math.max(agents.length * 36, 120)}>
            <BarChart data={agents} layout="vertical" margin={{ top: 0, right: 16, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--hairline)" horizontal={false} />
              <XAxis type="number" tick={{ fill: 'var(--ink-mute)', fontSize: 10 }} axisLine={false} tickLine={false} />
              <YAxis
                type="category"
                dataKey="agent_name"
                width={130}
                tick={{ fill: 'var(--ink-soft)', fontSize: 10 }}
                axisLine={false}
                tickLine={false}
              />
              <Tooltip content={<CustomTooltip />} cursor={{ fill: 'var(--surface-2)', opacity: 0.5 }} />
              <Bar dataKey="total_calls" name="Calls" radius={[0, 4, 4, 0]}>
                {agents.map((_, i) => (
                  <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  )

  const renderGeo = () => (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
      <div className="ctm-panel">
        <SectionHeader title="Geographic Distribution" sub="Call volume by state" />
        {geo.length > 0 ? (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: 24 }}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {geo.slice(0, 15).map((g) => (
                <div key={g.state} className="ctm-geo-row">
                  <span className="ctm-geo-state">{g.state}</span>
                  <div className="ctm-bar-track" style={{ flex: 1 }}>
                    <div
                      className="ctm-bar-fill"
                      style={{ width: `${Math.max(g.percentage, 2)}%` }}
                    />
                  </div>
                  <span className="ctm-geo-pct">{g.percentage}%</span>
                  <span className="ctm-geo-count">{g.call_count.toLocaleString()}</span>
                </div>
              ))}
            </div>

            <ResponsiveContainer width="100%" height={300}>
              <BarChart data={geo.slice(0, 15)} margin={{ top: 0, right: 4, left: -20, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--hairline)" />
                <XAxis dataKey="state" tick={{ fill: 'var(--ink-mute)', fontSize: 10 }} axisLine={false} tickLine={false} />
                <YAxis tick={{ fill: 'var(--ink-mute)', fontSize: 10 }} axisLine={false} tickLine={false} />
                <Tooltip content={<CustomTooltip />} cursor={{ fill: 'var(--surface-2)', opacity: 0.5 }} />
                <Bar dataKey="call_count" name="Calls" radius={[4, 4, 0, 0]}>
                  {geo.slice(0, 15).map((_, i) => (
                    <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <p className="ctm-empty">No geographic data in this period.</p>
        )}
      </div>
    </div>
  )

  const renderCallLog = () => (
    <div className="ctm-panel">
      <div className="ctm-panel-head-row" style={{ marginBottom: 16 }}>
        <SectionHeader
          title="Call Log"
          sub={`${callTotal.toLocaleString()} total calls`}
        />
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <FilterSelect
            value={statusFilter}
            onChange={(v) => { setStatusFilter(v); setCallPage(1) }}
            ariaLabel="Call status filter"
            options={[
              { value: '', label: 'All Statuses' },
              { value: 'answered', label: 'Answered' },
              { value: 'no answer', label: 'No Answer' },
              { value: 'hangup', label: 'Hangup' },
              { value: 'busy', label: 'Busy' },
              { value: 'canceled', label: 'Canceled' },
            ]}
          />
          <button
            type="button"
            onClick={() => loadCallLog(callPage)}
            className="ctm-icon-btn"
            title="Refresh"
          >
            <RefreshCw size={14} />
          </button>
        </div>
      </div>

      {callLogLoading ? (
        <div className="ctm-empty">Loading calls…</div>
      ) : (
        <>
          <div style={{ overflowX: 'auto' }}>
            <table className="ctm-table">
              <thead>
                <tr>
                  <th>Date &amp; Time</th>
                  <th>Status</th>
                  <th>Duration</th>
                  <th>Agent</th>
                  <th>Keyword</th>
                  <th>Source</th>
                  <th>State</th>
                  <th>First?</th>
                  <th>Score</th>
                  <th style={{ width: 32 }}></th>
                </tr>
              </thead>
              <tbody>
                {callLog.map((c) => {
                  const status = c.call_status ?? 'unknown'
                  const soft = STATUS_SOFT[status] ?? STATUS_SOFT.unknown
                  return (
                    <tr key={c.call_id}>
                      <td className="ctm-table-soft" style={{ whiteSpace: 'nowrap' }}>{fmtDate(c.call_datetime)}</td>
                      <td>
                        <span
                          className="ctm-status-pill"
                          style={{
                            background: soft.soft,
                            borderColor: soft.line,
                            color: STATUS_COLORS[status] ?? 'var(--ink-mute)',
                          }}
                        >
                          {c.call_status || '—'}
                        </span>
                      </td>
                      <td className="ctm-table-soft">{fmtDuration(c.call_duration_seconds)}</td>
                      <td className="ctm-table-soft" style={{ maxWidth: 110, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.agent_name || '—'}</td>
                      <td className="ctm-table-mute" style={{ maxWidth: 130, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.keyword || '—'}</td>
                      <td className="ctm-table-mute" style={{ maxWidth: 110, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.tracking_source || c.utm_source || '—'}</td>
                      <td className="ctm-table-mute">{c.state || '—'}</td>
                      <td>
                        {c.is_first_call === true ? (
                          <span className="ctm-first-yes">✓</span>
                        ) : c.is_first_call === false ? (
                          <span className="ctm-first-no">—</span>
                        ) : (
                          <span className="ctm-first-unk">?</span>
                        )}
                      </td>
                      <td>
                        {c.likelihood != null ? (
                          <span className={scoreClass(c.likelihood)}>{c.likelihood}</span>
                        ) : (
                          <span className="ctm-score-none">—</span>
                        )}
                      </td>
                      <td>
                        {c.recording_url && (
                          <a
                            href={c.recording_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="ctm-rec-link"
                            title="Play recording"
                          >
                            <Play size={12} />
                          </a>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
            {callLog.length === 0 && (
              <p className="ctm-empty">No calls found for this filter.</p>
            )}
          </div>

          {/* Pagination */}
          {callTotalPages > 1 && (
            <div className="ctm-pagination">
              <span className="ctm-pagination-info">
                Page {callPage} of {callTotalPages} · {callTotal.toLocaleString()} calls
              </span>
              <div className="ctm-pagination-controls">
                <button
                  type="button"
                  onClick={() => { const p = callPage - 1; setCallPage(p); loadCallLog(p) }}
                  disabled={callPage <= 1}
                  className="ctm-icon-btn"
                >
                  <ChevronLeft size={14} />
                </button>
                <button
                  type="button"
                  onClick={() => { const p = callPage + 1; setCallPage(p); loadCallLog(p) }}
                  disabled={callPage >= callTotalPages}
                  className="ctm-icon-btn"
                >
                  <ChevronRight size={14} />
                </button>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )

  // ============================================================================
  // Main render
  // ============================================================================

  return (
    <div className="ctm-v2">
      {/* GlobalNav carries only the module title — matches Meta/Google, which
          keep all filters out of the top bar. */}
      <GlobalNav module={{ title: 'Call Tracking', path: '/ctm-dashboard' }} />

      {/* Sub-header — Tabs + facility picker (mirrors .ma-subnav) */}
      <div className="ctm-subnav">
        <div className="ctm-subnav-inner">
          <div className="ctm-tabs">
            {TABS.map((tab) => {
              const Icon = tab.icon
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveTab(tab.id)}
                  className={`ctm-tab ${activeTab === tab.id ? 'ctm-tab-active' : ''}`}
                >
                  <Icon />
                  {tab.label}
                </button>
              )
            })}
          </div>
          {(facilityFilter.showPicker || facilityFilter.isOverride) && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginLeft: 'auto' }}>
              {facilityFilter.isOverride && (
                <FacilityFilterBanner style={{ minWidth: 240 }} />
              )}
              <FacilityFilterPicker />
            </div>
          )}
        </div>
      </div>

      {/* Filter bar — client / date range / custom range + Refresh.
          Mirrors Meta's .ma-filters: a dedicated row below the tabs rather
          than crammed into the global nav. */}
      <div className="ctm-filters">
        <div className="ctm-filters-inner">
          {clients.length > 0 && (
            <FilterSelect
              value={selectedClient}
              onChange={setSelectedClient}
              ariaLabel="Client filter"
              options={[
                { value: '', label: 'All Clients' },
                ...clients.map((c) => ({ value: c.client, label: c.client })),
              ]}
            />
          )}

          <FilterSelect
            value={isCustom ? 'custom' : String(days)}
            onChange={handleDateChange}
            ariaLabel="Date range"
            options={[
              { value: '7', label: 'Last 7 days' },
              { value: '14', label: 'Last 14 days' },
              { value: '30', label: 'Last 30 days' },
              { value: '60', label: 'Last 60 days' },
              { value: '90', label: 'Last 90 days' },
              { value: 'custom', label: 'Custom range' },
            ]}
          />

          {isCustom && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
              <input
                type="date"
                value={customStart}
                min="2020-01-01"
                max="2030-12-31"
                onChange={(e) => handleCustomStartChange(e.target.value)}
                className="ctm-date-input"
              />
              <span className="ctm-date-arrow">→</span>
              <input
                type="date"
                value={customEnd}
                min="2020-01-01"
                max="2030-12-31"
                onChange={(e) => handleCustomEndChange(e.target.value)}
                className="ctm-date-input"
              />
              <button
                type="button"
                onClick={applyCustomRange}
                disabled={!customStart || !customEnd}
                className="ctm-btn-apply"
              >
                Apply
              </button>
            </div>
          )}

          <button
            type="button"
            onClick={() => loadAll(true)}
            disabled={refreshing}
            className="ctm-btn ctm-btn-primary"
            style={{ marginLeft: 'auto' }}
            title="Refresh"
          >
            <RefreshCw size={14} className={refreshing ? 'animate-spin' : undefined} />
            Refresh
          </button>
        </div>
      </div>

      {/* Body */}
      <div className="ctm-page">
        {/* Error */}
        {error && (
          <div className="ctm-error">{error}</div>
        )}

        {/* Loading skeleton */}
        {loading ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
            <div className="ctm-kpi-grid">
              {Array.from({ length: 10 }).map((_, i) => (
                <div key={i} className="ctm-skeleton" style={{ height: 112 }} />
              ))}
            </div>
            <div className="ctm-skeleton" style={{ height: 256 }} />
          </div>
        ) : isSpecificFacility && kpis != null && kpis.total_calls === 0 ? (
          /* Epic 12 Phase C — a specific facility is selected with zero calls
           * in range. Two distinct causes, distinguished by
           * `facility_has_ctm_numbers` so we don't mislead:
           *   - numbers NOT mapped → actionable: guide to the mapping screen.
           *   - numbers mapped, just no calls in this window → neutral empty
           *     state; telling them to "map numbers" would be wrong.        */
          <div className="ctm-panel" style={{ textAlign: 'center', padding: '48px 24px' }}>
            <div
              style={{
                display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                width: 48, height: 48, borderRadius: 12, marginBottom: 16,
                background: 'color-mix(in srgb, var(--mod-ctm) 14%, transparent)',
                color: 'var(--mod-ctm)',
              }}
            >
              <PhoneOff size={22} />
            </div>
            <h3 style={{ margin: '0 0 8px', fontSize: 16 }}>
              No call data for {facilityFilter.effectiveLabel}
            </h3>
            {kpis.facility_has_ctm_numbers === false ? (
              <>
                <p style={{ margin: '0 auto 20px', maxWidth: 440, color: 'var(--ink-mute)', fontSize: 13, lineHeight: 1.5 }}>
                  This facility has no CTM tracking numbers mapped to it, so there
                  are no calls to show. Map its tracking numbers in Settings to
                  populate this dashboard.
                </p>
                <button
                  type="button"
                  className="ctm-btn-apply"
                  onClick={() => {
                    const isSaas = window.location.pathname.startsWith('/saas/')
                    navigate(isSaas ? '/saas/settings?tab=facilities' : '/settings?tab=facilities')
                  }}
                >
                  Map tracking numbers
                </button>
              </>
            ) : (
              <p style={{ margin: '0 auto', maxWidth: 440, color: 'var(--ink-mute)', fontSize: 13, lineHeight: 1.5 }}>
                No calls were tracked for this facility in the selected date
                range. Try widening the range or switching facilities.
              </p>
            )}
          </div>
        ) : (
          <>
            {/* KPI Cards — always visible */}
            {kpis && (
              <div className="ctm-kpi-grid">
                <KPICard
                  label="Inbound Calls"
                  value={kpis.total_calls.toLocaleString()}
                  sub="Voice calls only"
                  icon={Phone}
                  accent="var(--mod-ctm)"
                />
                <KPICard
                  label="Answered"
                  value={kpis.answered_calls.toLocaleString()}
                  sub={`${kpis.answer_rate}% answer rate`}
                  icon={PhoneCall}
                  // Epic 12 — color by the benchmark band when set, else green.
                  accent={bandAccent(kpis.bands?.answer_rate) ?? 'var(--ok)'}
                />
                <KPICard
                  label="Missed"
                  value={kpis.missed_calls.toLocaleString()}
                  sub={`${kpis.miss_rate}% miss rate`}
                  icon={PhoneOff}
                  accent={bandAccent(kpis.bands?.miss_rate) ?? 'var(--crit)'}
                />
                <KPICard
                  label="Qualified (2m+)"
                  value={kpis.qualified_calls.toLocaleString()}
                  sub={`${kpis.qualified_call_rate}% qualified`}
                  icon={Target}
                  accent={bandAccent(kpis.bands?.qualified_call_rate) ?? 'var(--accent-2)'}
                />
                <KPICard
                  label="Unique Callers"
                  value={kpis.unique_callers.toLocaleString()}
                  sub="Distinct phone numbers"
                  icon={Users}
                  accent="var(--accent-2)"
                />
                <KPICard
                  label="Avg Call Duration"
                  value={fmtDuration(kpis.avg_duration_seconds)}
                  sub="Answered inbound"
                  icon={Clock}
                  accent={bandAccent(kpis.bands?.avg_duration_seconds) ?? 'var(--warn)'}
                />
                <KPICard
                  label="Avg Talk Time"
                  value={fmtDuration(kpis.avg_talk_time_seconds)}
                  sub="Answered inbound"
                  icon={PhoneIncoming}
                  accent="var(--mod-ctm)"
                />
                <KPICard
                  label="Avg Ring Time"
                  value={fmtDuration(kpis.avg_ring_time_seconds)}
                  sub="All inbound calls"
                  icon={Zap}
                  accent={bandAccent(kpis.bands?.avg_ring_time_seconds) ?? 'var(--warn)'}
                />
                <div className="ctm-kpi-daterange">
                  <div className="ctm-kpi-daterange-icon">
                    <BarChart3 />
                  </div>
                  <div>
                    <p className="ctm-kpi-daterange-label">Date Range</p>
                    <p className="ctm-kpi-daterange-value">
                      {new Date(kpis.date_range.start + 'T00:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}
                      {' — '}
                      {new Date(kpis.date_range.end + 'T00:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })}
                    </p>
                  </div>
                </div>
              </div>
            )}

            {/* Tab content */}
            {activeTab === 'overview' && renderOverview()}
            {activeTab === 'sources' && renderSources()}
            {activeTab === 'keywords' && renderKeywords()}
            {activeTab === 'agents' && renderAgents()}
            {activeTab === 'geo' && renderGeo()}
            {activeTab === 'calls' && renderCallLog()}
          </>
        )}
      </div>
    </div>
  )
}

export default CTMDashboard
