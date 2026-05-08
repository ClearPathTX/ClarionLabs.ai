import { useMemo } from 'react'
import {
  BarChart,
  Bar,
  PieChart,
  Pie,
  Cell,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts'
import type { RepSessionStatus } from '../../services/dialerAdminApi'
import { useTheme } from '../../context/ThemeContext'

interface LeadsTabProps {
  rep: RepSessionStatus
}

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

export const LeadsTab = ({ rep }: LeadsTabProps) => {
  const { theme } = useTheme()

  const chart = useMemo(() => ({
    grid: resolveVar('--hairline'),
    tick: resolveVar('--ink-mute'),
    tooltipBg: resolveVar('--surface'),
    tooltipBorder: resolveVar('--hairline'),
    tooltipInk: resolveVar('--ink'),
    accent: resolveVar('--accent'),
    accent2: resolveVar('--accent-2'),
    ok: resolveVar('--ok'),
    warn: resolveVar('--warn'),
    crit: resolveVar('--crit'),
    inkMute: resolveVar('--ink-mute'),
  }), [theme])

  const leadStatusFill = (status: string): string => {
    switch (status) {
      case 'new':       return chart.accent2
      case 'queued':    return chart.accent
      case 'calling':   return chart.warn
      case 'contacted': return chart.ok
      default:          return chart.inkMute
    }
  }

  const outcomeFill = (outcome: string): string => {
    switch (outcome) {
      case 'claimed':         return chart.ok
      case 'kept_in_dialer':  return chart.accent
      case 'auto_dnc':        return chart.crit
      case 'no_answer':       return chart.warn
      case 'voicemail':       return chart.accent2
      case 'busy':            return chart.warn
      default:                return chart.inkMute
    }
  }

  const leadStatusData = useMemo(() => {
    if (!rep.lead_status_breakdown) return []
    return Object.entries(rep.lead_status_breakdown).map(([status, count]) => ({
      status: status.charAt(0).toUpperCase() + status.slice(1),
      count,
      originalStatus: status,
    }))
  }, [rep.lead_status_breakdown])

  const outcomeData = useMemo(() => {
    if (!rep.lead_outcome_breakdown) return []
    return Object.entries(rep.lead_outcome_breakdown).map(([outcome, count]) => ({
      name: outcome
        .split('_')
        .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
        .join(' '),
      value: count,
      originalOutcome: outcome,
    }))
  }, [rep.lead_outcome_breakdown])

  const totalLeadsInQueue = rep.queue_depth || 0

  const statusCards = leadStatusData.slice(0, 4)

  return (
    <>
      <section className="dialer-panel">
        <div className="dialer-panel-head">
          <div className="dialer-panel-title">Queue Overview</div>
        </div>
        <div className="dialer-kpi-grid">
          {statusCards.length === 0 ? (
            <div className="dialer-empty" style={{ gridColumn: '1 / -1' }}>
              <div className="dialer-empty-sub">No queue breakdown available</div>
            </div>
          ) : (
            statusCards.map((card) => (
              <div key={card.originalStatus} className="dialer-kpi">
                <div className="dialer-kpi-head"><span>{card.status}</span></div>
                <div
                  className="dialer-kpi-value"
                  style={{ color: leadStatusFill(card.originalStatus) }}
                >
                  {card.count}
                </div>
              </div>
            ))
          )}
        </div>
      </section>

      <section className="dialer-panel">
        <div className="dialer-panel-head">
          <div className="dialer-panel-title">Lead Status Distribution</div>
        </div>
        {leadStatusData.length > 0 ? (
          <ResponsiveContainer width="100%" height={250}>
            <BarChart data={leadStatusData}>
              <CartesianGrid strokeDasharray="3 3" stroke={chart.grid} />
              <XAxis
                dataKey="status"
                tick={{ fontSize: 12, fill: chart.tick }}
                stroke={chart.grid}
              />
              <YAxis
                tick={{ fontSize: 11, fill: chart.tick }}
                stroke={chart.grid}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: chart.tooltipBg,
                  border: `1px solid ${chart.tooltipBorder}`,
                  borderRadius: 10,
                  color: chart.tooltipInk,
                }}
                cursor={{ fill: 'transparent' }}
              />
              <Bar dataKey="count" radius={[8, 8, 0, 0]}>
                {leadStatusData.map((item) => (
                  <Cell key={item.originalStatus} fill={leadStatusFill(item.originalStatus)} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        ) : (
          <div className="dialer-empty">
            <div className="dialer-empty-sub">No lead status data available</div>
          </div>
        )}
      </section>

      <section className="dialer-panel">
        <div className="dialer-panel-head">
          <div className="dialer-panel-title">Lead Outcome Distribution</div>
        </div>
        {outcomeData.length > 0 ? (
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 24 }}>
            <ResponsiveContainer width="100%" height={250}>
              <PieChart>
                <Pie
                  data={outcomeData}
                  dataKey="value"
                  nameKey="name"
                  cx="50%"
                  cy="50%"
                  outerRadius={80}
                  label={{ fontSize: 12, fill: chart.tick }}
                >
                  {outcomeData.map((item) => (
                    <Cell key={item.originalOutcome} fill={outcomeFill(item.originalOutcome)} />
                  ))}
                </Pie>
                <Tooltip
                  contentStyle={{
                    backgroundColor: chart.tooltipBg,
                    border: `1px solid ${chart.tooltipBorder}`,
                    borderRadius: 10,
                    color: chart.tooltipInk,
                  }}
                />
              </PieChart>
            </ResponsiveContainer>

            <div style={{ display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 10 }}>
              {outcomeData.map((item) => (
                <div
                  key={item.originalOutcome}
                  style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13 }}
                >
                  <span
                    style={{
                      width: 10,
                      height: 10,
                      borderRadius: 3,
                      background: outcomeFill(item.originalOutcome),
                      flexShrink: 0,
                    }}
                  />
                  <span style={{ color: 'var(--ink)' }}>{item.name}</span>
                  <span
                    className="dialer-num"
                    style={{ marginLeft: 'auto', color: 'var(--ink-mute)', fontSize: 12 }}
                  >
                    {item.value}
                  </span>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <div className="dialer-empty">
            <div className="dialer-empty-sub">No outcome data available</div>
          </div>
        )}
      </section>

      <section className="dialer-panel">
        <div className="dialer-panel-head">
          <div className="dialer-panel-title">Total Leads in Queue</div>
        </div>
        <div className="dialer-kpi-value" style={{ fontSize: 44 }}>{totalLeadsInQueue}</div>
        <div style={{ color: 'var(--ink-mute)', fontSize: 12 }}>
          {totalLeadsInQueue === 0
            ? 'No leads waiting'
            : `${totalLeadsInQueue} lead${totalLeadsInQueue === 1 ? '' : 's'} ready to dial`}
        </div>
      </section>
    </>
  )
}
