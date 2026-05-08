import { useMemo } from 'react'
import {
  BarChart,
  Bar,
  Cell,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts'
import type { RepSessionStatus } from '../../services/dialerAdminApi'
import { useTheme } from '../../context/ThemeContext'

interface CallsTabProps {
  rep: RepSessionStatus
}

// Token-driven status palette. Every entry resolves to a CSS variable
// so the chart re-themes when the user flips light/dark.
const callStatusVar = (status: string): string => {
  switch (status) {
    case 'dialing':     return 'var(--accent)'
    case 'ringing':     return 'var(--warn)'
    case 'answered':    return 'var(--ok)'
    case 'transferred': return 'var(--ok)'
    case 'completed':   return 'var(--ok)'
    case 'failed':      return 'var(--crit)'
    case 'no_answer':   return 'var(--warn)'
    default:            return 'var(--ink-mute)'
  }
}

// Recharts can't read CSS variables directly. We resolve them off the
// document at render time so charts pick up the theme correctly.
// Reads from <body> first because the design-system mode tokens
// (--accent, --ok, --warn, --crit, etc.) live on .mode-dark / .mode-light
// which ThemeContext applies to document.body — NOT documentElement.
const resolveVar = (name: string): string => {
  if (typeof window === 'undefined') return '#94a3b8'
  const fromBody = getComputedStyle(document.body).getPropertyValue(name).trim()
  if (fromBody) return fromBody
  const fromRoot = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  return fromRoot || '#94a3b8'
}

export const CallsTab = ({ rep }: CallsTabProps) => {
  const { theme } = useTheme()

  // Re-resolved on every render so theme flips repaint chart colors.
  // Cheap (a handful of getPropertyValue calls per re-render).
  const chartTheme = useMemo(() => ({
    grid: resolveVar('--hairline'),
    tick: resolveVar('--ink-mute'),
    tooltipBg: resolveVar('--surface'),
    tooltipBorder: resolveVar('--hairline'),
    tooltipInk: resolveVar('--ink'),
    accent: resolveVar('--accent'),
    ok: resolveVar('--ok'),
    warn: resolveVar('--warn'),
    crit: resolveVar('--crit'),
    inkMute: resolveVar('--ink-mute'),
  }), [theme])

  const callStatusData = useMemo(() => {
    if (!rep.call_status_breakdown) return []
    return Object.entries(rep.call_status_breakdown).map(([status, count]) => ({
      status: status
        .split('_')
        .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
        .join(' '),
      count,
      originalStatus: status,
    }))
  }, [rep.call_status_breakdown])

  const callDurationStats = rep.call_duration_stats ?? { min: 0, avg: 0, max: 0 }

  const formatDuration = (seconds: number): string => {
    const mins = Math.floor(seconds / 60)
    const secs = seconds % 60
    return `${mins}m ${secs}s`
  }

  const statusFill = (originalStatus: string): string => {
    const v = callStatusVar(originalStatus)
    if (v.startsWith('var(')) {
      const name = v.slice(4, -1).trim()
      return chartTheme[name.replace('--', '') as keyof typeof chartTheme] as string ?? chartTheme.inkMute
    }
    return v
  }

  return (
    <>
      <section className="dialer-panel">
        <div className="dialer-panel-head">
          <div className="dialer-panel-title">Active Calls</div>
        </div>
        {rep.active_calls && rep.active_calls > 0 ? (
          <div className="dialer-kpi-grid dialer-kpi-grid-3">
            <KPI label="Current Calls" value={rep.active_calls} accent="ok" />
            {rep.current_call && (
              <>
                <KPI
                  label="To Number"
                  value={rep.current_call.to_number || 'Unknown'}
                  mono
                />
                <KPI label="Status" value="In Progress" accent="ok" />
              </>
            )}
          </div>
        ) : (
          <div className="dialer-empty">
            <div className="dialer-empty-title">No Active Calls</div>
            <div className="dialer-empty-sub">Rep is not currently on a call</div>
          </div>
        )}
      </section>

      {callStatusData.length > 0 && (
        <section className="dialer-panel">
          <div className="dialer-panel-head">
            <div className="dialer-panel-title">Call Status Distribution</div>
          </div>
          <ResponsiveContainer width="100%" height={250}>
            <BarChart data={callStatusData}>
              <CartesianGrid strokeDasharray="3 3" stroke={chartTheme.grid} />
              <XAxis
                dataKey="status"
                tick={{ fontSize: 11, fill: chartTheme.tick }}
                stroke={chartTheme.grid}
                angle={-15}
                textAnchor="end"
                height={80}
              />
              <YAxis
                tick={{ fontSize: 11, fill: chartTheme.tick }}
                stroke={chartTheme.grid}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: chartTheme.tooltipBg,
                  border: `1px solid ${chartTheme.tooltipBorder}`,
                  borderRadius: 10,
                  color: chartTheme.tooltipInk,
                }}
                cursor={{ fill: 'transparent' }}
              />
              <Bar dataKey="count" radius={[8, 8, 0, 0]}>
                {callStatusData.map((item) => (
                  <Cell key={item.originalStatus} fill={statusFill(item.originalStatus)} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </section>
      )}

      <section className="dialer-panel">
        <div className="dialer-panel-head">
          <div className="dialer-panel-title">Call Duration Statistics</div>
        </div>
        <div className="dialer-kpi-grid dialer-kpi-grid-3">
          <KPI
            label="Minimum"
            value={callDurationStats.min > 0 ? formatDuration(callDurationStats.min) : '—'}
          />
          <KPI
            label="Average"
            value={callDurationStats.avg > 0 ? formatDuration(callDurationStats.avg) : '—'}
            accent="default"
          />
          <KPI
            label="Maximum"
            value={callDurationStats.max > 0 ? formatDuration(callDurationStats.max) : '—'}
            accent="ok"
          />
        </div>
      </section>

      {rep.stats_today && (
        <section className="dialer-panel">
          <div className="dialer-panel-head">
            <div className="dialer-panel-title">Today's Call Summary</div>
          </div>
          <div className="dialer-kpi-grid dialer-kpi-grid-3">
            <KPI label="Completed" value={rep.stats_today.completed || 0} accent="ok" />
            <KPI label="Transferred" value={rep.stats_today.transferred || 0} />
            <KPI label="No Answers" value={rep.stats_today.no_answers || 0} accent="warn" />
          </div>
        </section>
      )}
    </>
  )
}

const KPI = ({
  label,
  value,
  accent,
  mono = false,
}: {
  label: string
  value: string | number
  accent?: 'ok' | 'warn' | 'crit' | 'alert' | 'default'
  mono?: boolean
}) => {
  const klass = accent && accent !== 'default' ? `dialer-kpi ${accent}` : 'dialer-kpi'
  return (
    <div className={klass}>
      <div className="dialer-kpi-head">
        <span>{label}</span>
      </div>
      <div
        className="dialer-kpi-value"
        style={mono ? { fontSize: 18, letterSpacing: '0.04em' } : undefined}
      >
        {value}
      </div>
    </div>
  )
}
