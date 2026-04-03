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
import { ProfileButton } from '../components/ProfileButton'
import { ctmDashboardApi } from '../services/ctmDashboardApi'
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

const STATUS_COLORS: Record<string, string> = {
  answered: '#10b981',
  completed: '#34d399',
  delivered: '#06b6d4',
  received: '#3b82f6',
  sent: '#60a5fa',
  'no answer': '#ef4444',
  hangup: '#f97316',
  busy: '#f59e0b',
  canceled: '#a78bfa',
  failed: '#dc2626',
  delivery_failed: '#b91c1c',
  undelivered: '#6b7280',
  'in progress': '#fbbf24',
  unknown: '#475569',
}

const CHART_COLORS = ['#06b6d4', '#3b82f6', '#8b5cf6', '#ec4899', '#f59e0b', '#10b981', '#f97316', '#14b8a6']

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

// ============================================================================
// Sub-components
// ============================================================================

function KPICard({
  label,
  value,
  sub,
  icon: Icon,
  color,
  trend,
}: {
  label: string
  value: string | number
  sub?: string
  icon: React.ElementType
  color: string
  trend?: 'up' | 'down' | null
}) {
  return (
    <div className={`relative overflow-hidden rounded-2xl border bg-navy-800/60 backdrop-blur-sm p-5 ${color}`}>
      <div className="flex items-start justify-between">
        <div>
          <p className="text-xs font-medium text-slate-400 uppercase tracking-wider mb-1">{label}</p>
          <p className="text-3xl font-bold text-white">{value}</p>
          {sub && <p className="text-xs text-slate-400 mt-1">{sub}</p>}
        </div>
        <div className={`p-3 rounded-xl bg-gradient-to-br ${color.replace('border-', 'from-').split('/')[0]}/20 to-transparent`}>
          <Icon className="w-5 h-5 text-white/80" />
        </div>
      </div>
      {trend && (
        <div className={`absolute top-4 right-4 text-xs font-medium ${trend === 'up' ? 'text-emerald-400' : 'text-red-400'}`}>
          {trend === 'up' ? <TrendingUp className="w-4 h-4" /> : <TrendingDown className="w-4 h-4" />}
        </div>
      )}
      <div className={`absolute inset-x-0 bottom-0 h-0.5 bg-gradient-to-r ${color.replace('border-', 'from-').split('/')[0]} to-transparent`} />
    </div>
  )
}

function SectionHeader({ title, sub }: { title: string; sub?: string }) {
  return (
    <div className="mb-4">
      <h3 className="text-base font-semibold text-white">{title}</h3>
      {sub && <p className="text-xs text-slate-400 mt-0.5">{sub}</p>}
    </div>
  )
}

const CustomTooltip = ({ active, payload, label }: any) => {
  if (!active || !payload?.length) return null
  return (
    <div className="bg-navy-800 border border-cyan-500/30 rounded-xl p-3 shadow-xl text-xs">
      <p className="text-slate-300 font-medium mb-2">{label}</p>
      {payload.map((p: any, i: number) => (
        <div key={i} className="flex items-center gap-2">
          <span className="w-2 h-2 rounded-full" style={{ background: p.color }} />
          <span className="text-slate-400">{p.name}:</span>
          <span className="text-white font-semibold">{p.value?.toLocaleString()}</span>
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
  }, [isCustom, appliedStart, appliedEnd, days, selectedClient])

  const loadAll = useCallback(async (isRefresh = false) => {
    if (isRefresh) setRefreshing(true)
    else setLoading(true)
    setError(null)
    const opts = apiOptions()

    try {
      const [k, vt, cs, ts, tn, kw, ag, g, attr, fc, lk] = await Promise.all([
        ctmDashboardApi.getKPIs(opts),
        ctmDashboardApi.getVolumeTrend(opts),
        ctmDashboardApi.getCallStatus(opts),
        ctmDashboardApi.getTrackingSources(opts),
        ctmDashboardApi.getTrackingNumbers(opts),
        ctmDashboardApi.getTopKeywords(opts),
        ctmDashboardApi.getAgents(opts),
        ctmDashboardApi.getGeo(opts),
        ctmDashboardApi.getAttribution(opts),
        ctmDashboardApi.getFirstCallAnalysis(opts),
        ctmDashboardApi.getLikelihood(opts),
      ])
      setKpis(k)
      setVolumeTrend(vt)
      setCallStatus(cs)
      setTrackingSources(ts)
      setTrackingNumbers(tn)
      setKeywords(kw)
      setAgents(ag)
      setGeo(g)
      setUtmRows(attr.utm)
      setFirstCall(fc)
      setLikelihood(lk)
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
    <div className="space-y-6">
      {/* Volume Trend */}
      <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
        <SectionHeader title="Call Volume Over Time" sub="Daily answered vs missed calls" />
        <ResponsiveContainer width="100%" height={220}>
          {useBarChart ? (
            <BarChart data={volumeTrend} margin={{ top: 4, right: 4, left: -20, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" />
              <XAxis dataKey="date" tickFormatter={fmtShortDate} tick={{ fill: '#64748b', fontSize: 10 }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fill: '#64748b', fontSize: 10 }} axisLine={false} tickLine={false} />
              <Tooltip content={<CustomTooltip />} />
              <Bar dataKey="total" name="Total" fill="#06b6d4" radius={[4, 4, 0, 0]} />
              <Bar dataKey="answered" name="Answered" fill="#10b981" radius={[4, 4, 0, 0]} />
              <Bar dataKey="missed" name="Missed" fill="#ef4444" radius={[4, 4, 0, 0]} />
            </BarChart>
          ) : (
            <AreaChart data={volumeTrend} margin={{ top: 4, right: 4, left: -20, bottom: 0 }}>
              <defs>
                <linearGradient id="totalGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#06b6d4" stopOpacity={0.3} />
                  <stop offset="95%" stopColor="#06b6d4" stopOpacity={0} />
                </linearGradient>
                <linearGradient id="answeredGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#10b981" stopOpacity={0.3} />
                  <stop offset="95%" stopColor="#10b981" stopOpacity={0} />
                </linearGradient>
                <linearGradient id="missedGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#ef4444" stopOpacity={0.3} />
                  <stop offset="95%" stopColor="#ef4444" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" />
              <XAxis
                dataKey="date"
                tickFormatter={fmtShortDate}
                tick={{ fill: '#64748b', fontSize: 10 }}
                axisLine={false}
                tickLine={false}
                interval="preserveStartEnd"
              />
              <YAxis tick={{ fill: '#64748b', fontSize: 10 }} axisLine={false} tickLine={false} />
              <Tooltip content={<CustomTooltip />} />
              <Area type="monotone" dataKey="total" name="Total" stroke="#06b6d4" strokeWidth={2} fill="url(#totalGrad)" />
              <Area type="monotone" dataKey="answered" name="Answered" stroke="#10b981" strokeWidth={2} fill="url(#answeredGrad)" />
              <Area type="monotone" dataKey="missed" name="Missed" stroke="#ef4444" strokeWidth={2} fill="url(#missedGrad)" />
            </AreaChart>
          )}
        </ResponsiveContainer>
      </div>

      {/* Call Status */}
      <div className="grid grid-cols-1 gap-6">
        <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
          <SectionHeader title="Call Status" />
          <div className="flex items-center gap-4">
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
                    <Cell key={s.status} fill={STATUS_COLORS[s.status] ?? '#6b7280'} />
                  ))}
                </Pie>
                <Tooltip
                  contentStyle={{ background: '#0c1726', border: '1px solid #164e63', borderRadius: 12, fontSize: 12 }}
                />
              </PieChart>
            </ResponsiveContainer>
            <div className="flex-1 space-y-2">
              {callStatus.slice(0, 6).map((s) => (
                <div key={s.status} className="flex items-center justify-between text-xs">
                  <div className="flex items-center gap-2">
                    <span className="w-2 h-2 rounded-full" style={{ background: STATUS_COLORS[s.status] ?? '#6b7280' }} />
                    <span className="text-slate-300 capitalize">{s.status}</span>
                  </div>
                  <span className="font-semibold text-white">{(s.count ?? 0).toLocaleString()}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Likelihood Distribution — only shown when data exists */}
      {likelihood.some((l) => l.count > 0) && (
        <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
          <SectionHeader title="Likelihood Score Distribution" sub="CTM call quality scores (0-100)" />
          <ResponsiveContainer width="100%" height={160}>
            <BarChart data={likelihood} margin={{ top: 4, right: 4, left: -20, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" />
              <XAxis dataKey="range" tick={{ fill: '#64748b', fontSize: 9 }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fill: '#64748b', fontSize: 10 }} axisLine={false} tickLine={false} />
              <Tooltip content={<CustomTooltip />} />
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
    <div className="space-y-6">
      {/* Tracking Sources */}
      <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
        <SectionHeader title="Tracking Sources" sub="Call volume by source" />
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-white/5">
                <th className="text-left py-2 pr-4 text-slate-400 font-medium">Source</th>
                <th className="text-right py-2 px-4 text-slate-400 font-medium">Calls</th>
                <th className="text-right py-2 px-4 text-slate-400 font-medium">Unique Callers</th>
                <th className="text-right py-2 px-4 text-slate-400 font-medium">Avg Duration</th>
                <th className="text-right py-2 pl-4 text-slate-400 font-medium">Volume</th>
              </tr>
            </thead>
            <tbody>
              {trackingSources.map((s, i) => {
                const maxCalls = trackingSources[0]?.total_calls ?? 1
                return (
                  <tr key={s.tracking_source} className="border-b border-white/5 hover:bg-white/2 transition-colors">
                    <td className="py-3 pr-4">
                      <div className="flex items-center gap-2">
                        <span className="w-5 h-5 rounded-full bg-navy-700 border border-white/10 flex items-center justify-center text-[10px] text-slate-400 font-mono">
                          {i + 1}
                        </span>
                        <span className="text-white font-medium truncate max-w-[200px]">{s.tracking_source}</span>
                      </div>
                    </td>
                    <td className="text-right py-3 px-4 text-cyan-400 font-semibold">{s.total_calls.toLocaleString()}</td>
                    <td className="text-right py-3 px-4 text-slate-300">{s.unique_callers.toLocaleString()}</td>
                    <td className="text-right py-3 px-4 text-slate-300">{fmtDuration(s.avg_duration)}</td>
                    <td className="py-3 pl-4">
                      <div className="w-24 bg-navy-700 rounded-full h-1.5 ml-auto">
                        <div
                          className="bg-gradient-to-r from-cyan-500 to-blue-500 h-1.5 rounded-full"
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
            <p className="text-slate-500 text-sm text-center py-8">No tracking source data in this period.</p>
          )}
        </div>
      </div>

      {/* Tracking Numbers */}
      <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
        <SectionHeader title="Tracking Numbers" sub="Performance by individual tracking number" />
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-white/5">
                <th className="text-left py-2 pr-4 text-slate-400 font-medium">Number</th>
                <th className="text-left py-2 px-4 text-slate-400 font-medium">Source</th>
                <th className="text-right py-2 px-4 text-slate-400 font-medium">Calls</th>
                <th className="text-right py-2 px-4 text-slate-400 font-medium">Unique Callers</th>
                <th className="text-right py-2 pl-4 text-slate-400 font-medium">Avg Duration</th>
              </tr>
            </thead>
            <tbody>
              {trackingNumbers.map((n) => (
                <tr key={n.tracking_number} className="border-b border-white/5 hover:bg-white/2 transition-colors">
                  <td className="py-3 pr-4 font-mono text-cyan-400">{n.tracking_number}</td>
                  <td className="py-3 px-4 text-slate-400">{n.tracking_source || '—'}</td>
                  <td className="text-right py-3 px-4 text-white font-semibold">{n.total_calls.toLocaleString()}</td>
                  <td className="text-right py-3 px-4 text-slate-300">{n.unique_callers.toLocaleString()}</td>
                  <td className="text-right py-3 pl-4 text-slate-300">{fmtDuration(n.avg_duration)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {trackingNumbers.length === 0 && (
            <p className="text-slate-500 text-sm text-center py-8">No tracking numbers in this period.</p>
          )}
        </div>
      </div>

      {/* UTM Attribution */}
      {utmRows.length > 0 && (
        <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
          <SectionHeader title="UTM Attribution" sub="Traffic source / medium / campaign breakdown" />
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-white/5">
                  <th className="text-left py-2 pr-4 text-slate-400 font-medium">Source</th>
                  <th className="text-left py-2 px-4 text-slate-400 font-medium">Medium</th>
                  <th className="text-left py-2 px-4 text-slate-400 font-medium">Campaign</th>
                  <th className="text-right py-2 px-4 text-slate-400 font-medium">Calls</th>
                  <th className="text-right py-2 pl-4 text-slate-400 font-medium">Avg Duration</th>
                </tr>
              </thead>
              <tbody>
                {utmRows.map((r, i) => (
                  <tr key={i} className="border-b border-white/5 hover:bg-white/2 transition-colors">
                    <td className="py-3 pr-4 text-cyan-400">{r.source || '—'}</td>
                    <td className="py-3 px-4 text-slate-300">{r.medium || '—'}</td>
                    <td className="py-3 px-4 text-slate-400 max-w-[200px] truncate">{r.campaign || '—'}</td>
                    <td className="text-right py-3 px-4 text-white font-semibold">{r.call_count.toLocaleString()}</td>
                    <td className="text-right py-3 pl-4 text-slate-300">{fmtDuration(r.avg_duration)}</td>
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
    <div className="space-y-6">
      <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
        <SectionHeader title="Top Keywords by Call Volume" sub={`${keywords.length} keywords in this period`} />
        {keywords.length > 0 ? (
          <div className="space-y-2">
            {keywords.map((k, i) => (
              <div key={k.keyword} className="flex items-center gap-3 py-2 border-b border-white/5 last:border-0">
                <span className="w-6 text-center text-[10px] text-slate-500 font-mono">{i + 1}</span>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-sm text-white font-medium truncate pr-4">{k.keyword}</span>
                    <div className="flex items-center gap-4 shrink-0">
                      <span className="text-xs text-slate-400">{fmtDuration(k.avg_duration)}</span>
                      <span className="text-sm font-bold text-cyan-400 w-12 text-right">{k.call_count.toLocaleString()}</span>
                    </div>
                  </div>
                  <div className="w-full bg-navy-700 rounded-full h-1">
                    <div
                      className="bg-gradient-to-r from-cyan-500 to-blue-500 h-1 rounded-full transition-all duration-500"
                      style={{ width: `${(k.call_count / maxKeywordCount) * 100}%` }}
                    />
                  </div>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-slate-500 text-sm text-center py-12">No keyword data in this period.</p>
        )}
      </div>

      {/* Keyword Bar Chart */}
      {keywords.length > 0 && (
        <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
          <SectionHeader title="Top 10 Keywords — Visual" />
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={keywords.slice(0, 10)} layout="vertical" margin={{ top: 0, right: 16, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" horizontal={false} />
              <XAxis type="number" tick={{ fill: '#64748b', fontSize: 10 }} axisLine={false} tickLine={false} />
              <YAxis
                type="category"
                dataKey="keyword"
                width={160}
                tick={{ fill: '#94a3b8', fontSize: 10 }}
                axisLine={false}
                tickLine={false}
                tickFormatter={(v) => (v.length > 22 ? v.slice(0, 22) + '…' : v)}
              />
              <Tooltip content={<CustomTooltip />} />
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
    <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
      <SectionHeader title="Agent Performance" sub="Calls handled, duration, and quality scores by agent" />
      {agents.length > 0 ? (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-white/5">
                <th className="text-left py-2 pr-4 text-slate-400 font-medium">Agent</th>
                <th className="text-right py-2 px-4 text-slate-400 font-medium">Total Calls</th>
                <th className="text-right py-2 px-4 text-slate-400 font-medium">Total Time</th>
                <th className="text-right py-2 px-4 text-slate-400 font-medium">Wait Time</th>
                <th className="text-right py-2 px-4 text-slate-400 font-medium">Avg Duration</th>
                <th className="text-right py-2 px-4 text-slate-400 font-medium">Avg Talk Time</th>
                <th className="text-right py-2 pl-4 text-slate-400 font-medium">Avg Likelihood</th>
              </tr>
            </thead>
            <tbody>
              {agents.map((a, i) => (
                <tr
                  key={a.agent_name}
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
                  className="border-b border-white/5 hover:bg-white/[0.04] transition-colors cursor-pointer group"
                >
                  <td className="py-3 pr-4">
                    <div className="flex items-center gap-3">
                      <div className="w-7 h-7 rounded-full bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center text-[10px] font-bold text-white">
                        {a.agent_name.charAt(0).toUpperCase()}
                      </div>
                      <span className="text-white font-medium group-hover:text-cyan-400 transition-colors">{a.agent_name}</span>
                      {i === 0 && <Star className="w-3 h-3 text-amber-400" />}
                    </div>
                  </td>
                  <td className="text-right py-3 px-4 text-cyan-400 font-bold">{a.total_calls.toLocaleString()}</td>
                  <td className="text-right py-3 px-4 text-white font-semibold">{fmtHours(a.total_time)}</td>
                  <td className="text-right py-3 px-4 text-amber-400">{fmtHours(a.total_wait_time)}</td>
                  <td className="text-right py-3 px-4 text-slate-300">{fmtDuration(a.avg_duration)}</td>
                  <td className="text-right py-3 px-4 text-slate-300">{fmtDuration(a.avg_talk_time)}</td>
                  <td className="text-right py-3 pl-4">
                    {a.avg_likelihood > 0 ? (
                      <span className={`font-semibold ${a.avg_likelihood >= 70 ? 'text-emerald-400' : a.avg_likelihood >= 40 ? 'text-amber-400' : 'text-red-400'}`}>
                        {a.avg_likelihood.toFixed(0)}
                      </span>
                    ) : (
                      <span className="text-slate-600">--</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="text-slate-500 text-sm text-center py-12">No agent data in this period.</p>
      )}

      {/* Agent Bar Chart */}
      {agents.length > 0 && (
        <div className="mt-6">
          <SectionHeader title="Calls by Agent" />
          <ResponsiveContainer width="100%" height={Math.max(agents.length * 36, 120)}>
            <BarChart data={agents} layout="vertical" margin={{ top: 0, right: 16, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" horizontal={false} />
              <XAxis type="number" tick={{ fill: '#64748b', fontSize: 10 }} axisLine={false} tickLine={false} />
              <YAxis
                type="category"
                dataKey="agent_name"
                width={130}
                tick={{ fill: '#94a3b8', fontSize: 10 }}
                axisLine={false}
                tickLine={false}
              />
              <Tooltip content={<CustomTooltip />} />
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
    <div className="space-y-6">
      <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
        <SectionHeader title="Geographic Distribution" sub="Call volume by state" />
        {geo.length > 0 ? (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            <div className="space-y-2">
              {geo.slice(0, 15).map((g) => (
                <div key={g.state} className="flex items-center gap-3">
                  <span className="w-8 text-xs font-bold text-slate-400 font-mono shrink-0">{g.state}</span>
                  <div className="flex-1 bg-navy-700 rounded-full h-2">
                    <div
                      className="bg-gradient-to-r from-cyan-500 to-blue-500 h-2 rounded-full"
                      style={{ width: `${Math.max(g.percentage, 2)}%` }}
                    />
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <span className="text-xs text-slate-400">{g.percentage}%</span>
                    <span className="text-xs font-semibold text-white w-10 text-right">{g.call_count.toLocaleString()}</span>
                  </div>
                </div>
              ))}
            </div>

            <ResponsiveContainer width="100%" height={300}>
              <BarChart data={geo.slice(0, 15)} margin={{ top: 0, right: 4, left: -20, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" />
                <XAxis dataKey="state" tick={{ fill: '#64748b', fontSize: 10 }} axisLine={false} tickLine={false} />
                <YAxis tick={{ fill: '#64748b', fontSize: 10 }} axisLine={false} tickLine={false} />
                <Tooltip content={<CustomTooltip />} />
                <Bar dataKey="call_count" name="Calls" radius={[4, 4, 0, 0]}>
                  {geo.slice(0, 15).map((_, i) => (
                    <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <p className="text-slate-500 text-sm text-center py-12">No geographic data in this period.</p>
        )}
      </div>
    </div>
  )

  const renderCallLog = () => (
    <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
      <div className="flex items-center justify-between mb-4">
        <SectionHeader
          title="Call Log"
          sub={`${callTotal.toLocaleString()} total calls`}
        />
        <div className="flex items-center gap-2">
          <select
            value={statusFilter}
            onChange={(e) => { setStatusFilter(e.target.value); setCallPage(1) }}
            className="text-xs bg-navy-700 border border-white/10 rounded-lg px-2 py-1.5 text-slate-300 focus:outline-none focus:border-cyan-500/50"
          >
            <option value="">All Statuses</option>
            <option value="answered">Answered</option>
            <option value="no answer">No Answer</option>
            <option value="hangup">Hangup</option>
            <option value="busy">Busy</option>
            <option value="canceled">Canceled</option>
          </select>
          <button
            onClick={() => loadCallLog(callPage)}
            className="text-xs bg-navy-700 border border-white/10 rounded-lg px-2 py-1.5 text-slate-300 hover:border-cyan-500/40 transition-colors"
          >
            <RefreshCw className="w-3 h-3" />
          </button>
        </div>
      </div>

      {callLogLoading ? (
        <div className="py-12 text-center text-slate-500 text-sm">Loading calls…</div>
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-white/5">
                  {['Date & Time', 'Status', 'Duration', 'Agent', 'Keyword', 'Source', 'State', 'First?', 'Score', ''].map((h) => (
                    <th key={h} className={`py-2 ${h === '' ? 'w-8' : 'text-left pr-3'} text-slate-400 font-medium`}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {callLog.map((c) => (
                  <tr key={c.call_id} className="border-b border-white/5 hover:bg-white/2 transition-colors">
                    <td className="py-2.5 pr-3 text-slate-300 whitespace-nowrap">{fmtDate(c.call_datetime)}</td>
                    <td className="py-2.5 pr-3">
                      <span
                        className="px-2 py-0.5 rounded-full text-[10px] font-medium capitalize"
                        style={{
                          background: `${STATUS_COLORS[c.call_status ?? 'unknown']}22`,
                          color: STATUS_COLORS[c.call_status ?? 'unknown'],
                          border: `1px solid ${STATUS_COLORS[c.call_status ?? 'unknown']}44`,
                        }}
                      >
                        {c.call_status || '—'}
                      </span>
                    </td>
                    <td className="py-2.5 pr-3 text-slate-300">{fmtDuration(c.call_duration_seconds)}</td>
                    <td className="py-2.5 pr-3 text-slate-300 max-w-[100px] truncate">{c.agent_name || '—'}</td>
                    <td className="py-2.5 pr-3 text-slate-400 max-w-[120px] truncate">{c.keyword || '—'}</td>
                    <td className="py-2.5 pr-3 text-slate-400 max-w-[100px] truncate">{c.tracking_source || c.utm_source || '—'}</td>
                    <td className="py-2.5 pr-3 text-slate-400">{c.state || '—'}</td>
                    <td className="py-2.5 pr-3">
                      {c.is_first_call === true ? (
                        <span className="text-emerald-400 font-bold">✓</span>
                      ) : c.is_first_call === false ? (
                        <span className="text-slate-600">—</span>
                      ) : (
                        <span className="text-slate-600">?</span>
                      )}
                    </td>
                    <td className="py-2.5 pr-3">
                      {c.likelihood != null ? (
                        <span className={`font-semibold ${c.likelihood >= 70 ? 'text-emerald-400' : c.likelihood >= 40 ? 'text-amber-400' : 'text-red-400'}`}>
                          {c.likelihood}
                        </span>
                      ) : (
                        <span className="text-slate-600">—</span>
                      )}
                    </td>
                    <td className="py-2.5">
                      {c.recording_url && (
                        <a
                          href={c.recording_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-cyan-500 hover:text-cyan-400 transition-colors"
                          title="Play recording"
                        >
                          <Play className="w-3 h-3" />
                        </a>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {callLog.length === 0 && (
              <p className="text-slate-500 text-sm text-center py-8">No calls found for this filter.</p>
            )}
          </div>

          {/* Pagination */}
          {callTotalPages > 1 && (
            <div className="flex items-center justify-between mt-4 pt-4 border-t border-white/5">
              <span className="text-xs text-slate-400">
                Page {callPage} of {callTotalPages} · {callTotal.toLocaleString()} calls
              </span>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => { const p = callPage - 1; setCallPage(p); loadCallLog(p) }}
                  disabled={callPage <= 1}
                  className="p-1.5 rounded-lg bg-navy-700 border border-white/10 text-slate-400 hover:text-white hover:border-cyan-500/40 disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
                >
                  <ChevronLeft className="w-4 h-4" />
                </button>
                <button
                  onClick={() => { const p = callPage + 1; setCallPage(p); loadCallLog(p) }}
                  disabled={callPage >= callTotalPages}
                  className="p-1.5 rounded-lg bg-navy-700 border border-white/10 text-slate-400 hover:text-white hover:border-cyan-500/40 disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
                >
                  <ChevronRight className="w-4 h-4" />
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
    <div className="min-h-screen bg-navy-900 text-white">
      {/* Header */}
      <div className="sticky top-0 z-40 bg-navy-900/80 backdrop-blur-xl border-b border-white/5">
        <div className="max-w-screen-2xl mx-auto px-6 py-4">
          <div className="flex items-center justify-between gap-4">
            {/* Left */}
            <div className="flex items-center gap-4">
              <button
                onClick={() => navigate('/home')}
                className="p-2 rounded-xl bg-navy-800 border border-white/10 text-slate-400 hover:text-white hover:border-cyan-500/40 transition-all"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <div className="flex items-center gap-3">
                <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center shadow-lg shadow-cyan-500/20">
                  <PhoneCall className="w-5 h-5 text-white" />
                </div>
                <div>
                  <h1 className="text-base font-bold text-white tracking-tight">CTM Dashboard</h1>
                  <p className="text-[10px] text-slate-400">Call Tracking Metrics Analytics</p>
                </div>
              </div>
            </div>

            {/* Center — Tabs */}
            <div className="hidden md:flex items-center gap-1 bg-navy-800/60 border border-white/5 rounded-2xl p-1">
              {TABS.map((tab) => {
                const Icon = tab.icon
                return (
                  <button
                    key={tab.id}
                    onClick={() => setActiveTab(tab.id)}
                    className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium transition-all duration-200 ${
                      activeTab === tab.id
                        ? 'bg-gradient-to-r from-cyan-500/20 to-blue-500/20 text-cyan-400 border border-cyan-500/30 shadow-sm'
                        : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    <Icon className="w-3.5 h-3.5" />
                    {tab.label}
                  </button>
                )
              })}
            </div>

            {/* Right */}
            <div className="flex items-center gap-2">
              {/* Client selector */}
              {clients.length > 0 && (
                <select
                  value={selectedClient}
                  onChange={(e) => setSelectedClient(e.target.value)}
                  className="text-xs bg-navy-800 border border-white/10 rounded-xl px-3 py-2 text-slate-300 focus:outline-none focus:border-cyan-500/50 max-w-[180px]"
                >
                  <option value="">All Clients</option>
                  {clients.map((c) => (
                    <option key={c.client} value={c.client}>{c.client}</option>
                  ))}
                </select>
              )}

              {/* Date range */}
              <select
                value={isCustom ? 'custom' : String(days)}
                onChange={(e) => handleDateChange(e.target.value)}
                className="text-xs bg-navy-800 border border-white/10 rounded-xl px-3 py-2 text-slate-300 focus:outline-none focus:border-cyan-500/50 transition-colors"
              >
                <option value="7">Last 7 days</option>
                <option value="14">Last 14 days</option>
                <option value="30">Last 30 days</option>
                <option value="60">Last 60 days</option>
                <option value="90">Last 90 days</option>
                <option value="custom">Custom range</option>
              </select>

              {isCustom && (
                <div className="flex items-center gap-1">
                  <input
                    type="date"
                    value={customStart}
                    min="2020-01-01"
                    max="2030-12-31"
                    onChange={(e) => handleCustomStartChange(e.target.value)}
                    className="text-xs bg-navy-800 border border-white/10 rounded-xl px-2 py-2 text-slate-300 focus:outline-none focus:border-cyan-500/50"
                  />
                  <span className="text-slate-600 text-xs">→</span>
                  <input
                    type="date"
                    value={customEnd}
                    min="2020-01-01"
                    max="2030-12-31"
                    onChange={(e) => handleCustomEndChange(e.target.value)}
                    className="text-xs bg-navy-800 border border-white/10 rounded-xl px-2 py-2 text-slate-300 focus:outline-none focus:border-cyan-500/50"
                  />
                  <button
                    onClick={applyCustomRange}
                    disabled={!customStart || !customEnd}
                    className="text-xs bg-cyan-500/10 border border-cyan-500/30 rounded-xl px-3 py-2 text-cyan-400 hover:bg-cyan-500/20 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                  >
                    Apply
                  </button>
                </div>
              )}

              <button
                onClick={() => loadAll(true)}
                disabled={refreshing}
                className="p-2 rounded-xl bg-navy-800 border border-white/10 text-slate-400 hover:text-cyan-400 hover:border-cyan-500/40 transition-all disabled:opacity-40"
                title="Refresh"
              >
                <RefreshCw className={`w-4 h-4 ${refreshing ? 'animate-spin' : ''}`} />
              </button>

              <ProfileButton />
            </div>
          </div>

          {/* Mobile tabs */}
          <div className="flex md:hidden items-center gap-1 mt-3 overflow-x-auto pb-1">
            {TABS.map((tab) => {
              const Icon = tab.icon
              return (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id)}
                  className={`flex items-center gap-1 px-3 py-1.5 rounded-xl text-xs font-medium whitespace-nowrap transition-all ${
                    activeTab === tab.id
                      ? 'bg-cyan-500/20 text-cyan-400 border border-cyan-500/30'
                      : 'text-slate-400 hover:text-slate-200 bg-navy-800/40'
                  }`}
                >
                  <Icon className="w-3 h-3" />
                  {tab.label}
                </button>
              )
            })}
          </div>
        </div>
      </div>

      {/* Body */}
      <div className="max-w-screen-2xl mx-auto px-6 py-6">
        {/* Error */}
        {error && (
          <div className="mb-6 bg-red-500/10 border border-red-500/30 rounded-xl px-4 py-3 text-sm text-red-400">
            {error}
          </div>
        )}

        {/* Loading skeleton */}
        {loading ? (
          <div className="space-y-6">
            <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-5 gap-4">
              {Array.from({ length: 10 }).map((_, i) => (
                <div key={i} className="h-28 rounded-2xl bg-navy-800/60 animate-pulse" />
              ))}
            </div>
            <div className="h-64 rounded-2xl bg-navy-800/60 animate-pulse" />
          </div>
        ) : (
          <>
            {/* KPI Cards — always visible */}
            {kpis && (
              <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-5 gap-4 mb-6">
                <KPICard
                  label="Inbound Calls"
                  value={kpis.total_calls.toLocaleString()}
                  sub="Voice calls only"
                  icon={Phone}
                  color="border-cyan-500/20"
                />
                <KPICard
                  label="Answered"
                  value={kpis.answered_calls.toLocaleString()}
                  sub={`${kpis.answer_rate}% answer rate`}
                  icon={PhoneCall}
                  color="border-emerald-500/20"
                />
                <KPICard
                  label="Missed"
                  value={kpis.missed_calls.toLocaleString()}
                  sub={`${kpis.miss_rate}% miss rate`}
                  icon={PhoneOff}
                  color="border-red-500/20"
                />
                <KPICard
                  label="Qualified (2m+)"
                  value={kpis.qualified_calls.toLocaleString()}
                  sub="Answered & ≥2 min"
                  icon={Target}
                  color="border-violet-500/20"
                />
                <KPICard
                  label="Unique Callers"
                  value={kpis.unique_callers.toLocaleString()}
                  sub="Distinct phone numbers"
                  icon={Users}
                  color="border-pink-500/20"
                />
                <KPICard
                  label="Avg Call Duration"
                  value={fmtDuration(kpis.avg_duration_seconds)}
                  sub="Answered inbound"
                  icon={Clock}
                  color="border-amber-500/20"
                />
                <KPICard
                  label="Avg Talk Time"
                  value={fmtDuration(kpis.avg_talk_time_seconds)}
                  sub="Answered inbound"
                  icon={PhoneIncoming}
                  color="border-teal-500/20"
                />
                <KPICard
                  label="Avg Ring Time"
                  value={fmtDuration(kpis.avg_ring_time_seconds)}
                  sub="All inbound calls"
                  icon={Zap}
                  color="border-orange-500/20"
                />
                <div className="bg-gradient-to-r from-cyan-500/10 to-blue-500/10 border border-cyan-500/20 rounded-2xl p-4 flex items-center gap-4">
                  <BarChart3 className="w-8 h-8 text-cyan-400 shrink-0" />
                  <div>
                    <p className="text-xs text-slate-400">Date Range</p>
                    <p className="text-sm font-semibold text-white">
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
