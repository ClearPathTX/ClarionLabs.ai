import { useState, useEffect, useCallback } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import {
  Phone,
  PhoneCall,
  PhoneOff,
  Clock,
  Users,
  TrendingUp,
  Target,
  Zap,
  ChevronLeft,
  Play,
  Star,
  Award,
  UserCheck,
  BarChart3,
  MapPin,
  Hash,
  Radio,
  RefreshCw,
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
import type { AgentProfile } from '../services/ctmDashboardApi'

// ============================================================================
// Constants
// ============================================================================

const STATUS_COLORS: Record<string, string> = {
  answered: '#10b981',
  completed: '#34d399',
  delivered: '#06b6d4',
  received: '#3b82f6',
  'no answer': '#ef4444',
  hangup: '#f97316',
  busy: '#f59e0b',
  canceled: '#a78bfa',
  failed: '#dc2626',
  unknown: '#475569',
}

const CHART_COLORS = ['#06b6d4', '#3b82f6', '#8b5cf6', '#ec4899', '#f59e0b', '#10b981', '#f97316', '#14b8a6']

const DOW_LABELS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

// ============================================================================
// Helpers
// ============================================================================

function fmtDuration(secs: number | null | undefined): string {
  if (!secs) return '--'
  const m = Math.floor(secs / 60)
  const s = Math.round(secs % 60)
  return m > 0 ? `${m}m ${s}s` : `${s}s`
}

function fmtHours(secs: number | null | undefined): string {
  if (secs == null) return '--'
  if (secs === 0) return '0m'
  const h = Math.floor(secs / 3600)
  const m = Math.round((secs % 3600) / 60)
  if (h > 0) return `${h}h ${m}m`
  return `${m}m`
}

function fmtDate(iso: string | null | undefined): string {
  if (!iso) return '--'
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

function fmtHour(h: number): string {
  if (h === 0) return '12a'
  if (h < 12) return `${h}a`
  if (h === 12) return '12p'
  return `${h - 12}p`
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
}: {
  label: string
  value: string | number
  sub?: string
  icon: React.ElementType
  color: string
}) {
  return (
    <div className={`relative overflow-hidden rounded-2xl border bg-navy-800/60 backdrop-blur-sm p-4 ${color}`}>
      <div className="flex items-start justify-between">
        <div>
          <p className="text-[10px] font-medium text-slate-400 uppercase tracking-wider mb-1">{label}</p>
          <p className="text-2xl font-bold text-white">{value}</p>
          {sub && <p className="text-[10px] text-slate-400 mt-0.5">{sub}</p>}
        </div>
        <div className={`p-2 rounded-xl bg-gradient-to-br ${color.replace('border-', 'from-').split('/')[0]}/20 to-transparent`}>
          <Icon className="w-4 h-4 text-white/80" />
        </div>
      </div>
      <div className={`absolute inset-x-0 bottom-0 h-0.5 bg-gradient-to-r ${color.replace('border-', 'from-').split('/')[0]} to-transparent`} />
    </div>
  )
}

function SectionHeader({ title, sub }: { title: string; sub?: string }) {
  return (
    <div className="mb-4">
      <h3 className="text-sm font-semibold text-white">{title}</h3>
      {sub && <p className="text-[10px] text-slate-400 mt-0.5">{sub}</p>}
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

export const CTMAgentProfile = () => {
  const navigate = useNavigate()
  const { agentName } = useParams<{ agentName: string }>()
  const [searchParams] = useSearchParams()
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [profile, setProfile] = useState<AgentProfile | null>(null)

  const decodedName = agentName ? decodeURIComponent(agentName) : ''

  // Build options from query params (preserves date range / client from dashboard)
  const apiOptions = useCallback(() => {
    const opts: Record<string, unknown> = {}
    const days = searchParams.get('days')
    const startDate = searchParams.get('start_date')
    const endDate = searchParams.get('end_date')
    const client = searchParams.get('client')
    if (startDate && endDate) {
      opts.startDate = startDate
      opts.endDate = endDate
    } else if (days) {
      opts.days = Number(days)
    } else {
      opts.days = 30
    }
    if (client) opts.client = client
    return opts
  }, [searchParams])

  const loadProfile = useCallback(async (isRefresh = false) => {
    if (!decodedName) return
    if (isRefresh) setRefreshing(true)
    else setLoading(true)
    setError(null)

    try {
      const data = await ctmDashboardApi.getAgentProfile(decodedName, apiOptions())
      setProfile(data)
    } catch (e: any) {
      setError(e.message || 'Failed to load agent profile')
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [decodedName, apiOptions])

  useEffect(() => {
    loadProfile()
  }, [loadProfile])

  // Navigate back preserving context
  const goBack = () => {
    // Try to go back to CTM dashboard agents tab
    const isSaas = window.location.pathname.startsWith('/saas/')
    const base = isSaas ? '/saas/ctm-dashboard' : '/ctm-dashboard'
    navigate(base)
  }

  // ============================================================================
  // Render sections
  // ============================================================================

  const renderHourlyChart = () => {
    if (!profile) return null
    return (
      <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
        <SectionHeader title="Calls by Hour (ET)" sub="When this agent handles the most calls" />
        <ResponsiveContainer width="100%" height={200}>
          <BarChart data={profile.hourly_distribution} margin={{ top: 0, right: 4, left: -20, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" horizontal={true} vertical={false} />
            <XAxis
              dataKey="hour"
              tickFormatter={fmtHour}
              tick={{ fill: '#64748b', fontSize: 9 }}
              axisLine={false}
              tickLine={false}
            />
            <YAxis tick={{ fill: '#64748b', fontSize: 10 }} axisLine={false} tickLine={false} />
            <Tooltip
              content={<CustomTooltip />}
              labelFormatter={(h: number) => {
                const ampm = h < 12 ? 'AM' : 'PM'
                const hr = h === 0 ? 12 : h > 12 ? h - 12 : h
                return `${hr}:00 ${ampm} ET`
              }}
            />
            <Bar dataKey="count" name="Calls" radius={[3, 3, 0, 0]}>
              {profile.hourly_distribution.map((_, i) => (
                <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} fillOpacity={0.8} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    )
  }

  const renderHeatmap = () => {
    if (!profile || profile.hourly_heatmap.length === 0) return null
    const maxCount = Math.max(...profile.hourly_heatmap.map((c) => c.count), 1)

    // Build a lookup
    const lookup: Record<string, number> = {}
    for (const cell of profile.hourly_heatmap) {
      lookup[`${cell.dow}-${cell.hour}`] = cell.count
    }

    return (
      <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
        <SectionHeader title="Activity Heatmap" sub="Day of week x Hour of day (ET)" />
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr>
                <th className="text-[9px] text-slate-500 font-medium text-left pr-2 w-10"></th>
                {Array.from({ length: 24 }, (_, h) => (
                  <th key={h} className="text-[8px] text-slate-500 font-normal px-0 text-center w-6">
                    {h % 3 === 0 ? fmtHour(h) : ''}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {DOW_LABELS.map((day, dow) => (
                <tr key={dow}>
                  <td className="text-[9px] text-slate-400 font-medium pr-2">{day}</td>
                  {Array.from({ length: 24 }, (_, h) => {
                    const count = lookup[`${dow}-${h}`] || 0
                    const intensity = count / maxCount
                    return (
                      <td key={h} className="px-0 py-0.5">
                        <div
                          className="w-5 h-4 rounded-sm mx-auto"
                          style={{
                            backgroundColor: count === 0
                              ? 'rgba(255,255,255,0.02)'
                              : `rgba(6, 182, 212, ${0.15 + intensity * 0.85})`,
                          }}
                          title={`${day} ${fmtHour(h)}: ${count} calls`}
                        />
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="flex items-center gap-2 mt-3 justify-end">
          <span className="text-[9px] text-slate-500">Less</span>
          {[0.05, 0.2, 0.4, 0.65, 0.9].map((opacity, i) => (
            <div
              key={i}
              className="w-3.5 h-3 rounded-sm"
              style={{ backgroundColor: `rgba(6, 182, 212, ${opacity})` }}
            />
          ))}
          <span className="text-[9px] text-slate-500">More</span>
        </div>
      </div>
    )
  }

  const renderStatusPie = () => {
    if (!profile || profile.status_breakdown.length === 0) return null
    return (
      <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
        <SectionHeader title="Call Status Breakdown" />
        <div className="flex items-center gap-6">
          <ResponsiveContainer width="50%" height={200}>
            <PieChart>
              <Pie
                data={profile.status_breakdown}
                dataKey="count"
                nameKey="status"
                cx="50%"
                cy="50%"
                outerRadius={80}
                innerRadius={45}
                strokeWidth={0}
              >
                {profile.status_breakdown.map((s, i) => (
                  <Cell key={i} fill={STATUS_COLORS[s.status] || '#475569'} />
                ))}
              </Pie>
              <Tooltip content={<CustomTooltip />} />
            </PieChart>
          </ResponsiveContainer>
          <div className="space-y-1.5 flex-1">
            {profile.status_breakdown.map((s) => (
              <div key={s.status} className="flex items-center gap-2">
                <div className="w-2.5 h-2.5 rounded-full shrink-0" style={{ background: STATUS_COLORS[s.status] || '#475569' }} />
                <span className="text-xs text-slate-300 capitalize flex-1">{s.status}</span>
                <span className="text-xs font-bold text-white">{s.count.toLocaleString()}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    )
  }

  const renderDailyTrend = () => {
    if (!profile || profile.daily_trend.length === 0) return null
    return (
      <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
        <SectionHeader title="Daily Call Volume" sub="Answered vs missed over time" />
        <ResponsiveContainer width="100%" height={240}>
          <AreaChart data={profile.daily_trend} margin={{ top: 5, right: 10, left: -20, bottom: 0 }}>
            <defs>
              <linearGradient id="agentAnswered" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#10b981" stopOpacity={0.3} />
                <stop offset="95%" stopColor="#10b981" stopOpacity={0} />
              </linearGradient>
              <linearGradient id="agentMissed" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#ef4444" stopOpacity={0.3} />
                <stop offset="95%" stopColor="#ef4444" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" />
            <XAxis dataKey="date" tickFormatter={fmtShortDate} tick={{ fill: '#64748b', fontSize: 10 }} axisLine={false} tickLine={false} />
            <YAxis tick={{ fill: '#64748b', fontSize: 10 }} axisLine={false} tickLine={false} />
            <Tooltip content={<CustomTooltip />} labelFormatter={fmtShortDate} />
            <Area type="monotone" dataKey="answered" name="Answered" stroke="#10b981" fill="url(#agentAnswered)" strokeWidth={2} />
            <Area type="monotone" dataKey="missed" name="Missed" stroke="#ef4444" fill="url(#agentMissed)" strokeWidth={2} />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    )
  }

  const renderKeywords = () => {
    if (!profile || profile.top_keywords.length === 0) return null
    const maxCalls = profile.top_keywords[0]?.call_count || 1
    return (
      <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
        <SectionHeader title="Top Keywords" sub="Keywords driving calls to this agent" icon={Hash} />
        <div className="space-y-2">
          {profile.top_keywords.map((k, i) => (
            <div key={k.keyword} className="flex items-center gap-3">
              <span className="text-[10px] text-slate-500 w-4 text-right shrink-0">{i + 1}</span>
              <div className="flex-1 min-w-0">
                <div className="flex items-center justify-between mb-0.5">
                  <span className="text-xs text-white truncate max-w-[200px]">{k.keyword}</span>
                  <div className="flex items-center gap-3 shrink-0">
                    <span className="text-[10px] text-slate-400">{fmtDuration(k.avg_duration)}</span>
                    <span className="text-xs font-bold text-cyan-400">{k.call_count}</span>
                  </div>
                </div>
                <div className="w-full bg-navy-700 rounded-full h-1.5">
                  <div
                    className="bg-gradient-to-r from-cyan-500 to-blue-500 h-1.5 rounded-full"
                    style={{ width: `${(k.call_count / maxCalls) * 100}%` }}
                  />
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
    )
  }

  const renderSources = () => {
    if (!profile || profile.top_sources.length === 0) return null
    return (
      <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
        <SectionHeader title="Top Sources" sub="Tracking sources for this agent" icon={Radio} />
        <div className="space-y-2">
          {profile.top_sources.map((s) => (
            <div key={s.source} className="flex items-center justify-between py-1.5 border-b border-white/5 last:border-0">
              <span className="text-xs text-white truncate max-w-[180px]">{s.source}</span>
              <div className="flex items-center gap-4 shrink-0">
                <span className="text-[10px] text-slate-400">{fmtDuration(s.avg_duration)} avg</span>
                <span className="text-xs font-bold text-cyan-400">{s.call_count} calls</span>
              </div>
            </div>
          ))}
        </div>
      </div>
    )
  }

  const renderGeo = () => {
    if (!profile || profile.geo.length === 0) return null
    return (
      <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
        <SectionHeader title="Caller Geography" sub="Where callers are located" icon={MapPin} />
        <div className="space-y-1.5">
          {profile.geo.map((g) => (
            <div key={g.state} className="flex items-center gap-3">
              <span className="w-7 text-xs font-bold text-slate-400 font-mono shrink-0">{g.state}</span>
              <div className="flex-1 bg-navy-700 rounded-full h-1.5">
                <div
                  className="bg-gradient-to-r from-cyan-500 to-blue-500 h-1.5 rounded-full"
                  style={{ width: `${Math.max(g.percentage, 3)}%` }}
                />
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <span className="text-[10px] text-slate-400">{g.percentage}%</span>
                <span className="text-xs font-semibold text-white w-8 text-right">{g.call_count}</span>
              </div>
            </div>
          ))}
        </div>
      </div>
    )
  }

  const renderLikelihood = () => {
    if (!profile) return null
    const hasData = profile.likelihood_distribution.some((b) => b.count > 0)
    if (!hasData) return null
    return (
      <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
        <SectionHeader title="Likelihood Score Distribution" sub="Quality score distribution for handled calls" />
        <ResponsiveContainer width="100%" height={180}>
          <BarChart data={profile.likelihood_distribution} margin={{ top: 0, right: 4, left: -20, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" horizontal={true} vertical={false} />
            <XAxis dataKey="range" tick={{ fill: '#64748b', fontSize: 9 }} axisLine={false} tickLine={false} />
            <YAxis tick={{ fill: '#64748b', fontSize: 10 }} axisLine={false} tickLine={false} />
            <Tooltip content={<CustomTooltip />} />
            <Bar dataKey="count" name="Calls" radius={[3, 3, 0, 0]} fill="#8b5cf6" fillOpacity={0.8} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    )
  }

  const renderOutcomes = () => {
    if (!profile || profile.outcomes.length === 0) return null
    return (
      <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
        <SectionHeader title="Call Outcomes" />
        <div className="space-y-1.5">
          {profile.outcomes.map((o) => (
            <div key={o.outcome} className="flex items-center justify-between py-1 border-b border-white/5 last:border-0">
              <span className="text-xs text-slate-300 capitalize">{o.outcome}</span>
              <span className="text-xs font-bold text-white">{o.count.toLocaleString()}</span>
            </div>
          ))}
        </div>
      </div>
    )
  }

  const renderRecentCalls = () => {
    if (!profile || profile.recent_calls.length === 0) return null
    return (
      <div className="bg-navy-800/50 border border-white/5 rounded-2xl p-5">
        <SectionHeader title="Recent Calls" sub="Last 20 calls handled by this agent" />
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-white/5">
                {['Date & Time', 'Status', 'Duration', 'Talk', 'Keyword', 'Source', 'State', 'First?', 'Score', ''].map((h) => (
                  <th key={h} className={`py-2 ${h === '' ? 'w-7' : 'text-left pr-3'} text-slate-400 font-medium`}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {profile.recent_calls.map((c) => (
                <tr key={c.call_id} className="border-b border-white/5 hover:bg-white/[0.02] transition-colors">
                  <td className="py-2 pr-3 text-slate-300 whitespace-nowrap">{fmtDate(c.call_datetime)}</td>
                  <td className="py-2 pr-3">
                    <span
                      className="px-2 py-0.5 rounded-full text-[10px] font-medium capitalize"
                      style={{
                        background: `${STATUS_COLORS[c.call_status ?? 'unknown']}22`,
                        color: STATUS_COLORS[c.call_status ?? 'unknown'],
                        border: `1px solid ${STATUS_COLORS[c.call_status ?? 'unknown']}44`,
                      }}
                    >
                      {c.call_status || '--'}
                    </span>
                  </td>
                  <td className="py-2 pr-3 text-slate-300">{fmtDuration(c.call_duration_seconds)}</td>
                  <td className="py-2 pr-3 text-slate-300">{fmtDuration(c.talk_time)}</td>
                  <td className="py-2 pr-3 text-slate-400 max-w-[120px] truncate">{c.keyword || '--'}</td>
                  <td className="py-2 pr-3 text-slate-400 max-w-[100px] truncate">{c.tracking_source || '--'}</td>
                  <td className="py-2 pr-3 text-slate-400">{c.state || '--'}</td>
                  <td className="py-2 pr-3">
                    {c.is_first_call === true ? (
                      <span className="text-emerald-400 font-bold text-xs">Y</span>
                    ) : c.is_first_call === false ? (
                      <span className="text-slate-600">--</span>
                    ) : (
                      <span className="text-slate-600">?</span>
                    )}
                  </td>
                  <td className="py-2 pr-3">
                    {c.likelihood != null ? (
                      <span className={`font-semibold ${c.likelihood >= 70 ? 'text-emerald-400' : c.likelihood >= 40 ? 'text-amber-400' : 'text-red-400'}`}>
                        {c.likelihood}
                      </span>
                    ) : (
                      <span className="text-slate-600">--</span>
                    )}
                  </td>
                  <td className="py-2">
                    {c.recording_url && (
                      <a href={c.recording_url} target="_blank" rel="noopener noreferrer"
                        className="text-cyan-500 hover:text-cyan-400 transition-colors" title="Play recording">
                        <Play className="w-3 h-3" />
                      </a>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    )
  }

  // ============================================================================
  // Main render
  // ============================================================================

  return (
    <div className="min-h-screen bg-navy-900 text-white">
      {/* Header */}
      <div className="sticky top-0 z-40 bg-navy-900/80 backdrop-blur-xl border-b border-white/5">
        <div className="max-w-screen-2xl mx-auto px-6 py-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-4">
              <button
                onClick={goBack}
                className="p-2 rounded-xl bg-navy-800 border border-white/10 text-slate-400 hover:text-white hover:border-cyan-500/40 transition-all"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <div className="flex items-center gap-3">
                <div className="w-11 h-11 rounded-xl bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center shadow-lg shadow-cyan-500/20 text-lg font-bold text-white">
                  {decodedName.charAt(0).toUpperCase()}
                </div>
                <div>
                  <h1 className="text-lg font-bold text-white tracking-tight">{decodedName}</h1>
                  <p className="text-[10px] text-slate-400">Agent Performance Profile</p>
                </div>
              </div>
            </div>
            <div className="flex items-center gap-3">
              {profile && (
                <div className="hidden sm:flex items-center gap-2 bg-navy-800/60 border border-white/5 rounded-xl px-3 py-1.5">
                  <BarChart3 className="w-3.5 h-3.5 text-cyan-400" />
                  <span className="text-xs text-slate-300">
                    {new Date(profile.kpis.date_range.start + 'T00:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}
                    {' - '}
                    {new Date(profile.kpis.date_range.end + 'T00:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })}
                  </span>
                </div>
              )}
              <button
                onClick={() => loadProfile(true)}
                disabled={refreshing}
                className="p-2 rounded-xl bg-navy-800 border border-white/10 text-slate-400 hover:text-cyan-400 hover:border-cyan-500/40 transition-all disabled:opacity-40"
                title="Refresh"
              >
                <RefreshCw className={`w-4 h-4 ${refreshing ? 'animate-spin' : ''}`} />
              </button>
              <ProfileButton />
            </div>
          </div>
        </div>
      </div>

      {/* Body */}
      <div className="max-w-screen-2xl mx-auto px-6 py-6">
        {error && (
          <div className="mb-6 bg-red-500/10 border border-red-500/30 rounded-xl px-4 py-3 text-sm text-red-400">
            {error}
          </div>
        )}

        {loading ? (
          <div className="space-y-6">
            <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-5 gap-4">
              {Array.from({ length: 10 }).map((_, i) => (
                <div key={i} className="h-24 rounded-2xl bg-navy-800/60 animate-pulse" />
              ))}
            </div>
            <div className="h-64 rounded-2xl bg-navy-800/60 animate-pulse" />
            <div className="h-48 rounded-2xl bg-navy-800/60 animate-pulse" />
          </div>
        ) : profile ? (
          <div className="space-y-6">
            {/* KPI Cards */}
            <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-5 gap-3">
              <KPICard label="Total Calls" value={profile.kpis.total_calls.toLocaleString()} icon={Phone} color="border-cyan-500/20" />
              <KPICard label="Answered" value={profile.kpis.answered_calls.toLocaleString()} sub={`${profile.kpis.answer_rate}% rate`} icon={PhoneCall} color="border-emerald-500/20" />
              <KPICard label="Missed" value={profile.kpis.missed_calls.toLocaleString()} sub={`${profile.kpis.miss_rate}% rate`} icon={PhoneOff} color="border-red-500/20" />
              <KPICard label="Qualified (2m+)" value={profile.kpis.qualified_calls.toLocaleString()} sub={`${profile.kpis.qualification_rate}% of answered`} icon={Target} color="border-violet-500/20" />
              <KPICard label="Unique Callers" value={profile.kpis.unique_callers.toLocaleString()} icon={Users} color="border-pink-500/20" />
              <KPICard label="First-Time Callers" value={profile.kpis.first_calls.toLocaleString()} icon={UserCheck} color="border-indigo-500/20" />
              <KPICard label="Avg Duration" value={fmtDuration(profile.kpis.avg_duration_seconds)} sub="Answered calls" icon={Clock} color="border-amber-500/20" />
              <KPICard label="Avg Talk Time" value={fmtDuration(profile.kpis.avg_talk_time_seconds)} icon={Zap} color="border-teal-500/20" />
              <KPICard label="Total Talk Time" value={fmtHours(profile.kpis.total_talk_time)} icon={TrendingUp} color="border-blue-500/20" />
              <KPICard
                label="Avg Likelihood"
                value={profile.kpis.avg_likelihood > 0 ? profile.kpis.avg_likelihood.toFixed(0) : '--'}
                sub="Quality score"
                icon={Award}
                color={profile.kpis.avg_likelihood >= 70 ? 'border-emerald-500/20' : profile.kpis.avg_likelihood >= 40 ? 'border-amber-500/20' : 'border-red-500/20'}
              />
            </div>

            {/* Row 1: Daily Trend + Status Pie */}
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
              <div className="lg:col-span-2">
                {renderDailyTrend()}
              </div>
              <div>
                {renderStatusPie()}
              </div>
            </div>

            {/* Row 2: Hourly chart + Heatmap */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              {renderHourlyChart()}
              {renderHeatmap()}
            </div>

            {/* Row 3: Keywords + Sources + Outcomes */}
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
              {renderKeywords()}
              {renderSources()}
              <div className="space-y-6">
                {renderOutcomes()}
                {renderGeo()}
              </div>
            </div>

            {/* Row 4: Likelihood */}
            {renderLikelihood()}

            {/* Row 5: Recent Calls */}
            {renderRecentCalls()}
          </div>
        ) : null}
      </div>
    </div>
  )
}

export default CTMAgentProfile
