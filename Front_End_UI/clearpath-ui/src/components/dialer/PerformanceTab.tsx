import { useMemo } from 'react'
import { Clock, BarChart3, TrendingUp, CheckCircle } from 'lucide-react'
import type { RepSessionStatus } from '../../services/dialerAdminApi'

interface PerformanceTabProps {
  rep: RepSessionStatus
}

// Token-driven gauge — accent shifts from crit→warn→ok by threshold so
// the gauge stays informative under either theme.
const gaugeColorVar = (percentage: number): string => {
  if (percentage >= 75) return 'var(--ok)'
  if (percentage >= 50) return 'var(--warn)'
  if (percentage >= 25) return 'var(--warn)'
  return 'var(--crit)'
}

const PerformanceGauge = ({
  label,
  value,
  max = 100,
  unit = '%',
}: {
  label: string
  value: number | undefined
  max?: number
  unit?: string
}) => {
  const percentage = value ? Math.min((value / max) * 100, 100) : 0
  const color = gaugeColorVar(percentage)

  return (
    <div className="dialer-kpi">
      <div className="dialer-kpi-head">
        <span>{label}</span>
      </div>
      <div style={{ display: 'flex', alignItems: 'flex-end', gap: 16 }}>
        <div style={{ flex: 1 }}>
          <div
            style={{
              width: '100%',
              height: 8,
              borderRadius: 999,
              background: 'var(--surface-2)',
              border: '1px solid var(--hairline)',
              overflow: 'hidden',
            }}
          >
            <div
              style={{
                width: `${percentage}%`,
                height: '100%',
                background: color,
                borderRadius: 999,
                transition: '300ms ease',
              }}
            />
          </div>
        </div>
        <div style={{ textAlign: 'right', minWidth: 64 }}>
          <div className="dialer-kpi-value" style={{ fontSize: 24, color }}>
            {value !== undefined ? value.toFixed(1) : '—'}
            <span className="unit">{unit}</span>
          </div>
        </div>
      </div>
    </div>
  )
}

export const PerformanceTab = ({ rep }: PerformanceTabProps) => {
  const callsPerHour = useMemo(() => {
    if (!rep.started_at) return 0
    const now = new Date()
    const startedAt = new Date(rep.started_at)
    const sessionDurationMinutes = (now.getTime() - startedAt.getTime()) / 60000
    const sessionDurationHours = sessionDurationMinutes / 60
    if (sessionDurationHours === 0) return 0

    const totalCalls =
      (rep.stats_today?.completed || 0) +
      (rep.stats_today?.transferred || 0) +
      (rep.stats_today?.no_answers || 0)

    return Math.round((totalCalls / sessionDurationHours) * 10) / 10
  }, [rep.started_at, rep.stats_today])

  const answerRatePercentage = rep.answer_rate !== undefined
    ? Math.round(rep.answer_rate * 10) / 10
    : 0

  const transferRatePercentage = rep.transfer_success_rate !== undefined
    ? Math.round(rep.transfer_success_rate * 10) / 10
    : 0

  const completionRate = useMemo(() => {
    const completed = rep.stats_today?.completed || 0
    const transferred = rep.stats_today?.transferred || 0
    const totalCalls = completed + transferred + (rep.stats_today?.no_answers || 0)
    if (totalCalls === 0) return 0
    return Math.round(((completed + transferred) / totalCalls) * 100 * 10) / 10
  }, [rep.stats_today])

  return (
    <>
      <section className="dialer-panel">
        <div className="dialer-panel-head">
          <div className="dialer-panel-title">Key Performance Indicators</div>
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <PerformanceGauge label="Answer Rate" value={answerRatePercentage} />
          <PerformanceGauge label="Transfer Success Rate" value={transferRatePercentage} />
          <PerformanceGauge label="Completion Rate" value={completionRate} />
        </div>
      </section>

      <section className="dialer-panel">
        <div className="dialer-panel-head">
          <div className="dialer-panel-title">Call Volume Metrics</div>
        </div>
        <div className="dialer-kpi-grid dialer-kpi-grid-3">
          <div className="dialer-kpi">
            <div className="dialer-kpi-head"><span>Calls Per Hour</span></div>
            <div className="dialer-kpi-value">{callsPerHour}</div>
          </div>
          <div className="dialer-kpi">
            <div className="dialer-kpi-head"><span>Total Today</span></div>
            <div className="dialer-kpi-value">
              {(rep.stats_today?.completed || 0) +
                (rep.stats_today?.transferred || 0) +
                (rep.stats_today?.no_answers || 0)}
            </div>
          </div>
          <div className="dialer-kpi">
            <div className="dialer-kpi-head"><span>Unique Leads Called</span></div>
            <div className="dialer-kpi-value" style={{ color: 'var(--ink-mute)' }}>—</div>
            <div className="dialer-kpi-foot">
              <span style={{ fontSize: 11 }}>Historical data available after Phase 1</span>
            </div>
          </div>
        </div>
      </section>

      {rep.call_duration_stats && (
        <section className="dialer-panel">
          <div className="dialer-panel-head">
            <div className="dialer-panel-title">Call Duration Statistics</div>
          </div>
          <div className="dialer-kpi-grid dialer-kpi-grid-3">
            <div className="dialer-kpi warn">
              <div className="dialer-kpi-head">
                <span><Clock size={11} style={{ marginRight: 6 }} />Average Duration</span>
              </div>
              <div className="dialer-kpi-value">
                {rep.call_duration_stats.avg
                  ? `${rep.call_duration_stats.avg.toFixed(1)}s`
                  : '—'}
              </div>
              <div className="dialer-kpi-foot"><span>Average call length</span></div>
            </div>
            <div className="dialer-kpi">
              <div className="dialer-kpi-head">
                <span><BarChart3 size={11} style={{ marginRight: 6 }} />Minimum Duration</span>
              </div>
              <div className="dialer-kpi-value">
                {rep.call_duration_stats.min
                  ? `${rep.call_duration_stats.min.toFixed(1)}s`
                  : '—'}
              </div>
              <div className="dialer-kpi-foot"><span>Shortest call</span></div>
            </div>
            <div className="dialer-kpi ok">
              <div className="dialer-kpi-head">
                <span><TrendingUp size={11} style={{ marginRight: 6 }} />Maximum Duration</span>
              </div>
              <div className="dialer-kpi-value">
                {rep.call_duration_stats.max
                  ? `${rep.call_duration_stats.max.toFixed(1)}s`
                  : '—'}
              </div>
              <div className="dialer-kpi-foot"><span>Longest call</span></div>
            </div>
          </div>
        </section>
      )}

      <section className="dialer-panel">
        <div className="dialer-panel-head">
          <div className="dialer-panel-title">Session Performance</div>
        </div>
        <div className="dialer-kpi-grid">
          <div className="dialer-kpi">
            <div className="dialer-kpi-head"><span>Dialer Status</span></div>
            <div className="dialer-kpi-value" style={{ fontSize: 18 }}>
              {rep.dialer_status === 'running' && (
                <span style={{ color: 'var(--ok)', display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  <CheckCircle size={16} /> Active
                </span>
              )}
              {rep.dialer_status === 'paused' && (
                <span style={{ color: 'var(--warn)' }}>Paused</span>
              )}
              {rep.dialer_status === 'stopped' && (
                <span style={{ color: 'var(--ink-mute)' }}>Stopped</span>
              )}
            </div>
          </div>
          <div className="dialer-kpi">
            <div className="dialer-kpi-head"><span>Availability</span></div>
            <div className="dialer-kpi-value" style={{ fontSize: 18 }}>
              {rep.is_available ? (
                <span style={{ color: 'var(--ok)' }}>✓ Available</span>
              ) : (
                <span style={{ color: 'var(--crit)' }}>✗ Unavailable</span>
              )}
            </div>
          </div>
          <div className="dialer-kpi">
            <div className="dialer-kpi-head"><span>Login Status</span></div>
            <div className="dialer-kpi-value" style={{ fontSize: 18 }}>
              {rep.is_logged_in ? (
                <span style={{ color: 'var(--ok)' }}>✓ Logged In</span>
              ) : (
                <span style={{ color: 'var(--ink-mute)' }}>✗ Logged Out</span>
              )}
            </div>
          </div>
          <div className="dialer-kpi">
            <div className="dialer-kpi-head"><span>Age Group Focus</span></div>
            <div className="dialer-kpi-value" style={{ fontSize: 18 }}>
              {rep.selected_age_group
                ? rep.selected_age_group
                    .split('_')
                    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
                    .join(' ')
                : 'All'}
            </div>
          </div>
        </div>
      </section>

      <section className="dialer-panel">
        <div className="dialer-panel-head">
          <div className="dialer-panel-title">Historical Performance Data</div>
        </div>
        <div
          style={{
            padding: 14,
            borderRadius: 10,
            border: '1px dashed var(--hairline-2)',
            color: 'var(--ink-mute)',
            fontSize: 13,
          }}
        >
          Historical trends and detailed performance analytics will be available after Phase 1
          database implementation. This includes daily aggregates, weekly trends, and performance
          comparisons.
        </div>
      </section>
    </>
  )
}
