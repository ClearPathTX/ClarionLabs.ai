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
  Award,
  UserCheck,
  BarChart3,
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
import '../styles/clarion-tokens.css'
import '../styles/ctm-v2.css'

// ============================================================================
// Constants
// ============================================================================

const STATUS_COLORS: Record<string, string> = {
  answered:        'var(--ok)',
  completed:       'var(--ok)',
  delivered:       'var(--mod-ctm)',
  received:        'var(--accent)',
  'no answer':     'var(--crit)',
  hangup:          'var(--warn)',
  busy:            'var(--warn)',
  canceled:        'var(--ink-mute)',
  failed:          'var(--crit)',
  unknown:         'var(--ink-mute)',
}

const STATUS_SOFT: Record<string, { soft: string; line: string }> = {
  answered:    { soft: 'var(--ok-soft)',     line: 'var(--ok-line)' },
  completed:   { soft: 'var(--ok-soft)',     line: 'var(--ok-line)' },
  delivered:   { soft: 'var(--accent-soft)', line: 'var(--accent-line)' },
  received:    { soft: 'var(--accent-soft)', line: 'var(--accent-line)' },
  'no answer': { soft: 'var(--crit-soft)',   line: 'var(--crit-line)' },
  hangup:      { soft: 'var(--warn-soft)',   line: 'var(--warn-line)' },
  busy:        { soft: 'var(--warn-soft)',   line: 'var(--warn-line)' },
  canceled:    { soft: 'var(--surface-2)',   line: 'var(--hairline-2)' },
  failed:      { soft: 'var(--crit-soft)',   line: 'var(--crit-line)' },
  unknown:     { soft: 'var(--surface-2)',   line: 'var(--hairline-2)' },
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
}: {
  label: string
  value: string | number
  sub?: string
  icon: React.ElementType
  accent?: string
}) {
  return (
    <div
      className="ctm-kpi"
      style={{ ['--kpi-accent' as never]: accent } as React.CSSProperties}
    >
      <div className="ctm-kpi-head">
        <div>
          <p className="ctm-kpi-label">{label}</p>
          <p className="ctm-kpi-value" style={{ fontSize: 24 }}>{value}</p>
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
      <div className="ctm-panel">
        <SectionHeader title="Calls by Hour (ET)" sub="When this agent handles the most calls" />
        <ResponsiveContainer width="100%" height={200}>
          <BarChart data={profile.hourly_distribution} margin={{ top: 0, right: 4, left: -20, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--hairline)" horizontal={true} vertical={false} />
            <XAxis
              dataKey="hour"
              tickFormatter={fmtHour}
              tick={{ fill: 'var(--ink-mute)', fontSize: 9 }}
              axisLine={false}
              tickLine={false}
            />
            <YAxis tick={{ fill: 'var(--ink-mute)', fontSize: 10 }} axisLine={false} tickLine={false} />
            <Tooltip
              content={<CustomTooltip />}
              cursor={{ fill: 'var(--surface-2)', opacity: 0.5 }}
              labelFormatter={(h: number) => {
                const ampm = h < 12 ? 'AM' : 'PM'
                const hr = h === 0 ? 12 : h > 12 ? h - 12 : h
                return `${hr}:00 ${ampm} ET`
              }}
            />
            <Bar dataKey="count" name="Calls" radius={[3, 3, 0, 0]}>
              {profile.hourly_distribution.map((_, i) => (
                <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} fillOpacity={0.85} />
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
      <div className="ctm-panel">
        <SectionHeader title="Activity Heatmap" sub="Day of week x Hour of day (ET)" />
        <div style={{ overflowX: 'auto' }}>
          <table className="ctm-heatmap-table">
            <thead>
              <tr>
                <th className="ctm-heatmap-row-label" />
                {Array.from({ length: 24 }, (_, h) => (
                  <th key={h}>{h % 3 === 0 ? fmtHour(h) : ''}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {DOW_LABELS.map((day, dow) => (
                <tr key={dow}>
                  <td className="ctm-heatmap-row-label">{day}</td>
                  {Array.from({ length: 24 }, (_, h) => {
                    const count = lookup[`${dow}-${h}`] || 0
                    const intensity = count / maxCount
                    return (
                      <td key={h}>
                        <div
                          className="ctm-heatmap-cell"
                          style={{
                            backgroundColor:
                              count === 0
                                ? 'var(--surface-2)'
                                : `rgba(var(--ctm-heat-rgb), ${0.15 + intensity * 0.85})`,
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
        <div className="ctm-heatmap-legend">
          <span className="ctm-heatmap-legend-label">Less</span>
          {[0.05, 0.2, 0.4, 0.65, 0.9].map((opacity, i) => (
            <div
              key={i}
              className="ctm-heatmap-legend-swatch"
              style={{ backgroundColor: `rgba(var(--ctm-heat-rgb), ${opacity})` }}
            />
          ))}
          <span className="ctm-heatmap-legend-label">More</span>
        </div>
      </div>
    )
  }

  const renderStatusPie = () => {
    if (!profile || profile.status_breakdown.length === 0) return null
    return (
      <div className="ctm-panel">
        <SectionHeader title="Call Status Breakdown" />
        <div style={{ display: 'flex', alignItems: 'center', gap: 24 }}>
          <ResponsiveContainer width="50%" height={200}>
            <PieChart>
              <Pie
                data={profile.status_breakdown as any[]}
                dataKey="count"
                nameKey="status"
                cx="50%"
                cy="50%"
                outerRadius={80}
                innerRadius={45}
                strokeWidth={0}
              >
                {profile.status_breakdown.map((s, i) => (
                  <Cell key={i} fill={STATUS_COLORS[s.status] || 'var(--ink-mute)'} />
                ))}
              </Pie>
              <Tooltip content={<CustomTooltip />} />
            </PieChart>
          </ResponsiveContainer>
          <div className="ctm-legend">
            {profile.status_breakdown.map((s) => (
              <div key={s.status} className="ctm-legend-row">
                <span className="ctm-legend-dot" style={{ background: STATUS_COLORS[s.status] || 'var(--ink-mute)' }} />
                <span className="ctm-legend-name">{s.status}</span>
                <span className="ctm-legend-value">{s.count.toLocaleString()}</span>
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
      <div className="ctm-panel">
        <SectionHeader title="Daily Call Volume" sub="Answered vs missed over time" />
        <ResponsiveContainer width="100%" height={240}>
          <AreaChart data={profile.daily_trend} margin={{ top: 5, right: 10, left: -20, bottom: 0 }}>
            <defs>
              <linearGradient id="agentAnswered" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="var(--ok)" stopOpacity={0.3} />
                <stop offset="95%" stopColor="var(--ok)" stopOpacity={0} />
              </linearGradient>
              <linearGradient id="agentMissed" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="var(--crit)" stopOpacity={0.3} />
                <stop offset="95%" stopColor="var(--crit)" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--hairline)" />
            <XAxis dataKey="date" tickFormatter={fmtShortDate} tick={{ fill: 'var(--ink-mute)', fontSize: 10 }} axisLine={false} tickLine={false} />
            <YAxis tick={{ fill: 'var(--ink-mute)', fontSize: 10 }} axisLine={false} tickLine={false} />
            <Tooltip content={<CustomTooltip />} labelFormatter={fmtShortDate} />
            <Area type="monotone" dataKey="answered" name="Answered" stroke="var(--ok)" fill="url(#agentAnswered)" strokeWidth={2} />
            <Area type="monotone" dataKey="missed" name="Missed" stroke="var(--crit)" fill="url(#agentMissed)" strokeWidth={2} />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    )
  }

  const renderKeywords = () => {
    if (!profile || profile.top_keywords.length === 0) return null
    const maxCalls = profile.top_keywords[0]?.call_count || 1
    return (
      <div className="ctm-panel">
        <SectionHeader title="Top Keywords" sub="Keywords driving calls to this agent" />
        <div>
          {profile.top_keywords.map((k, i) => (
            <div key={k.keyword} className="ctm-keyword-row">
              <span className="ctm-keyword-rank">{i + 1}</span>
              <div className="ctm-keyword-body">
                <div className="ctm-keyword-head">
                  <span className="ctm-keyword-name">{k.keyword}</span>
                  <div className="ctm-keyword-meta">
                    <span className="ctm-keyword-dur">{fmtDuration(k.avg_duration)}</span>
                    <span className="ctm-keyword-count">{k.call_count}</span>
                  </div>
                </div>
                <div className="ctm-bar-track ctm-bar-track-thin">
                  <div
                    className="ctm-bar-fill"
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
      <div className="ctm-panel">
        <SectionHeader title="Top Sources" sub="Tracking sources for this agent" />
        <div>
          {profile.top_sources.map((s) => (
            <div
              key={s.source}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 12,
                padding: '8px 0',
                borderBottom: '1px solid var(--hairline)',
              }}
            >
              <span style={{ fontSize: 13, color: 'var(--ink)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 200 }}>
                {s.source}
              </span>
              <div style={{ display: 'flex', alignItems: 'center', gap: 14, flexShrink: 0 }}>
                <span className="ctm-keyword-dur">{fmtDuration(s.avg_duration)} avg</span>
                <span className="ctm-keyword-count">{s.call_count} calls</span>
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
      <div className="ctm-panel">
        <SectionHeader title="Caller Geography" sub="Where callers are located" />
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          {profile.geo.map((g) => (
            <div key={g.state} className="ctm-geo-row">
              <span className="ctm-geo-state">{g.state}</span>
              <div className="ctm-bar-track ctm-bar-track-thin" style={{ flex: 1 }}>
                <div
                  className="ctm-bar-fill"
                  style={{ width: `${Math.max(g.percentage, 3)}%` }}
                />
              </div>
              <span className="ctm-geo-pct">{g.percentage}%</span>
              <span className="ctm-geo-count">{g.call_count}</span>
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
      <div className="ctm-panel">
        <SectionHeader title="Likelihood Score Distribution" sub="Quality score distribution for handled calls" />
        <ResponsiveContainer width="100%" height={180}>
          <BarChart data={profile.likelihood_distribution} margin={{ top: 0, right: 4, left: -20, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--hairline)" horizontal={true} vertical={false} />
            <XAxis dataKey="range" tick={{ fill: 'var(--ink-mute)', fontSize: 9 }} axisLine={false} tickLine={false} />
            <YAxis tick={{ fill: 'var(--ink-mute)', fontSize: 10 }} axisLine={false} tickLine={false} />
            <Tooltip content={<CustomTooltip />} cursor={{ fill: 'var(--surface-2)', opacity: 0.5 }} />
            <Bar dataKey="count" name="Calls" radius={[3, 3, 0, 0]} fill="var(--accent-2)" fillOpacity={0.85} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    )
  }

  const renderOutcomes = () => {
    if (!profile || profile.outcomes.length === 0) return null
    return (
      <div className="ctm-panel">
        <SectionHeader title="Call Outcomes" />
        <div style={{ display: 'flex', flexDirection: 'column' }}>
          {profile.outcomes.map((o) => (
            <div
              key={o.outcome}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                padding: '6px 0',
                borderBottom: '1px solid var(--hairline)',
              }}
            >
              <span style={{ fontSize: 12, color: 'var(--ink-soft)', textTransform: 'capitalize' }}>{o.outcome}</span>
              <span style={{ fontSize: 12, fontWeight: 700, color: 'var(--ink)' }}>{o.count.toLocaleString()}</span>
            </div>
          ))}
        </div>
      </div>
    )
  }

  const renderRecentCalls = () => {
    if (!profile || profile.recent_calls.length === 0) return null
    return (
      <div className="ctm-panel">
        <SectionHeader title="Recent Calls" sub="Last 20 calls handled by this agent" />
        <div style={{ overflowX: 'auto' }}>
          <table className="ctm-table">
            <thead>
              <tr>
                <th>Date &amp; Time</th>
                <th>Status</th>
                <th>Duration</th>
                <th>Talk</th>
                <th>Keyword</th>
                <th>Source</th>
                <th>State</th>
                <th>First?</th>
                <th>Score</th>
                <th style={{ width: 28 }}></th>
              </tr>
            </thead>
            <tbody>
              {profile.recent_calls.map((c) => {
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
                        {c.call_status || '--'}
                      </span>
                    </td>
                    <td className="ctm-table-soft">{fmtDuration(c.call_duration_seconds)}</td>
                    <td className="ctm-table-soft">{fmtDuration(c.talk_time)}</td>
                    <td className="ctm-table-mute" style={{ maxWidth: 130, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.keyword || '--'}</td>
                    <td className="ctm-table-mute" style={{ maxWidth: 110, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.tracking_source || '--'}</td>
                    <td className="ctm-table-mute">{c.state || '--'}</td>
                    <td>
                      {c.is_first_call === true ? (
                        <span className="ctm-first-yes">Y</span>
                      ) : c.is_first_call === false ? (
                        <span className="ctm-first-no">--</span>
                      ) : (
                        <span className="ctm-first-unk">?</span>
                      )}
                    </td>
                    <td>
                      {c.likelihood != null ? (
                        <span className={scoreClass(c.likelihood)}>{c.likelihood}</span>
                      ) : (
                        <span className="ctm-score-none">--</span>
                      )}
                    </td>
                    <td>
                      {c.recording_url && (
                        <a href={c.recording_url} target="_blank" rel="noopener noreferrer" className="ctm-rec-link" title="Play recording">
                          <Play size={12} />
                        </a>
                      )}
                    </td>
                  </tr>
                )
              })}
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
    <div className="ctm-v2">
      {/* Header */}
      <div className="ctm-agent-header">
        <div className="ctm-agent-header-inner">
          <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
            <button
              type="button"
              onClick={goBack}
              className="ctm-icon-btn"
              title="Back to dashboard"
            >
              <ChevronLeft size={14} />
            </button>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <div className="ctm-avatar ctm-avatar-lg">
                {decodedName.charAt(0).toUpperCase()}
              </div>
              <div>
                <h1 className="ctm-agent-title">{decodedName}</h1>
                <p className="ctm-agent-subtitle">Agent Performance Profile</p>
              </div>
            </div>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            {profile && (
              <div className="ctm-agent-daterange">
                <BarChart3 />
                <span>
                  {new Date(profile.kpis.date_range.start + 'T00:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}
                  {' - '}
                  {new Date(profile.kpis.date_range.end + 'T00:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })}
                </span>
              </div>
            )}
            <button
              type="button"
              onClick={() => loadProfile(true)}
              disabled={refreshing}
              className="ctm-icon-btn"
              title="Refresh"
            >
              <RefreshCw size={14} className={refreshing ? 'animate-spin' : undefined} />
            </button>
            <ProfileButton />
          </div>
        </div>
      </div>

      {/* Body */}
      <div className="ctm-page">
        {error && (
          <div className="ctm-error">{error}</div>
        )}

        {loading ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
            <div className="ctm-kpi-grid">
              {Array.from({ length: 10 }).map((_, i) => (
                <div key={i} className="ctm-skeleton" style={{ height: 96 }} />
              ))}
            </div>
            <div className="ctm-skeleton" style={{ height: 256 }} />
            <div className="ctm-skeleton" style={{ height: 192 }} />
          </div>
        ) : profile ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
            {/* KPI Cards */}
            <div className="ctm-kpi-grid">
              <KPICard label="Total Calls" value={profile.kpis.total_calls.toLocaleString()} icon={Phone} accent="var(--mod-ctm)" />
              <KPICard label="Answered" value={profile.kpis.answered_calls.toLocaleString()} sub={`${profile.kpis.answer_rate}% rate`} icon={PhoneCall} accent="var(--ok)" />
              <KPICard label="Missed" value={profile.kpis.missed_calls.toLocaleString()} sub={`${profile.kpis.miss_rate}% rate`} icon={PhoneOff} accent="var(--crit)" />
              <KPICard label="Qualified (2m+)" value={profile.kpis.qualified_calls.toLocaleString()} sub={`${profile.kpis.qualification_rate}% of answered`} icon={Target} accent="var(--accent-2)" />
              <KPICard label="Unique Callers" value={profile.kpis.unique_callers.toLocaleString()} icon={Users} accent="var(--accent-2)" />
              <KPICard label="First-Time Callers" value={profile.kpis.first_calls.toLocaleString()} icon={UserCheck} accent="var(--accent)" />
              <KPICard label="Avg Duration" value={fmtDuration(profile.kpis.avg_duration_seconds)} sub="Answered calls" icon={Clock} accent="var(--warn)" />
              <KPICard label="Avg Talk Time" value={fmtDuration(profile.kpis.avg_talk_time_seconds)} icon={Zap} accent="var(--mod-ctm)" />
              <KPICard label="Total Talk Time" value={fmtHours(profile.kpis.total_talk_time)} icon={TrendingUp} accent="var(--accent)" />
              <KPICard
                label="Avg Likelihood"
                value={profile.kpis.avg_likelihood > 0 ? profile.kpis.avg_likelihood.toFixed(0) : '--'}
                sub="Quality score"
                icon={Award}
                accent={
                  profile.kpis.avg_likelihood >= 70
                    ? 'var(--ok)'
                    : profile.kpis.avg_likelihood >= 40
                      ? 'var(--warn)'
                      : 'var(--crit)'
                }
              />
            </div>

            {/* Row 1: Daily Trend + Status Pie */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))', gap: 24 }}>
              <div style={{ gridColumn: 'span 2' }}>
                {renderDailyTrend()}
              </div>
              <div>
                {renderStatusPie()}
              </div>
            </div>

            {/* Row 2: Hourly chart + Heatmap */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))', gap: 24 }}>
              {renderHourlyChart()}
              {renderHeatmap()}
            </div>

            {/* Row 3: Keywords + Sources + Outcomes */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 24 }}>
              {renderKeywords()}
              {renderSources()}
              <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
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
