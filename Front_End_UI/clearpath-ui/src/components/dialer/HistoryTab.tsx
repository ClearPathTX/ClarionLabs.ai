import { useEffect, useState, useMemo } from 'react'
import { Clock, MessageSquare, ArrowDown, ArrowUp, ArrowRight } from 'lucide-react'
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
  BarChart,
  Bar,
} from 'recharts'
import axios from 'axios'
import { API_URL } from '../../config'
import type { RepSessionStatus } from '../../services/dialerAdminApi'
import { useTheme } from '../../context/ThemeContext'

interface HistoryTabProps {
  rep: RepSessionStatus
}

interface HistoryData {
  rep_id: number
  date_range: { start: string; end: string }
  daily_stats: Array<{
    date: string
    total_calls: number
    calls_answered: number
    calls_transferred: number
    no_answers: number
    busy_signals: number
    voicemails: number
    screening_detected: number
    answer_rate: number
    transfer_rate: number
    avg_ring_time: number | null
    avg_wait_time: number | null
    avg_talk_time: number | null
  }>
  this_week_average: {
    avg_ring_time: number
    avg_wait_time: number
    avg_talk_time: number
    answer_rate: number
    transfer_rate: number
    total_calls: number
  }
  last_week_average: {
    avg_ring_time: number
    avg_wait_time: number
    avg_talk_time: number
    answer_rate: number
    transfer_rate: number
    total_calls: number
  }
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

// Trend semantic: lower-is-better metrics (ring_time, wait_time) flip
// the up/down meaning; the caller decides via `lowerIsBetter`.
const TrendBadge = ({
  current,
  previous,
  lowerIsBetter = false,
}: {
  current: number
  previous: number
  lowerIsBetter?: boolean
}) => {
  if (previous === 0) return <span className="dialer-delta">—</span>
  const change = current - previous
  const percent = ((change / previous) * 100).toFixed(1)

  const wentUp = change > 0
  const wentDown = change < 0
  const isGood = lowerIsBetter ? wentDown : wentUp

  if (wentUp) {
    return (
      <span className={`dialer-delta ${isGood ? 'up' : 'down'}`}>
        <ArrowUp size={11} />+{percent}%
      </span>
    )
  }
  if (wentDown) {
    return (
      <span className={`dialer-delta ${isGood ? 'up' : 'down'}`}>
        <ArrowDown size={11} />{percent}%
      </span>
    )
  }
  return (
    <span className="dialer-delta">
      <ArrowRight size={11} />0%
    </span>
  )
}

export const HistoryTab = ({ rep }: HistoryTabProps) => {
  const { theme } = useTheme()
  const [historyData, setHistoryData] = useState<HistoryData | null>(null)
  const [loading, setLoading] = useState(true)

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
  }), [theme])

  useEffect(() => {
    const fetchHistory = async () => {
      try {
        const token = localStorage.getItem('auth_token')
        if (!token) return

        const response = await axios.get<HistoryData>(
          `${API_URL}/auto-dialer/admin/reps/${rep.rep_id}/history?days=14`,
          { headers: { Authorization: `Bearer ${token}` } },
        )
        setHistoryData(response.data)
      } catch (error) {
        console.error('Failed to fetch history:', error)
      } finally {
        setLoading(false)
      }
    }

    fetchHistory()
  }, [rep.rep_id])

  const chartData = useMemo(() => {
    if (!historyData) return []
    return historyData.daily_stats.map((stat) => ({
      date: new Date(stat.date).toLocaleDateString('en-US', { month: 'short', day: 'numeric' }),
      ring_time: stat.avg_ring_time || 0,
      wait_time: stat.avg_wait_time || 0,
      talk_time: stat.avg_talk_time || 0,
      total_calls: stat.total_calls,
      answer_rate: stat.answer_rate || 0,
      transfer_rate: stat.transfer_rate || 0,
    }))
  }, [historyData])

  if (loading) {
    return (
      <section className="dialer-panel">
        <div className="dialer-empty">
          <div className="dialer-empty-sub">Loading history…</div>
        </div>
      </section>
    )
  }

  if (!historyData) {
    return (
      <section className="dialer-panel">
        <div className="dialer-empty">
          <div className="dialer-empty-title">No historical data</div>
          <div className="dialer-empty-sub">No history available for this rep yet</div>
        </div>
      </section>
    )
  }

  const tooltipStyle = {
    backgroundColor: chart.tooltipBg,
    border: `1px solid ${chart.tooltipBorder}`,
    borderRadius: 10,
    color: chart.tooltipInk,
  }

  return (
    <>
      <section className="dialer-panel">
        <div className="dialer-panel-head">
          <div className="dialer-panel-title">Weekly Comparison</div>
        </div>
        <div className="dialer-kpi-grid dialer-kpi-grid-3">
          <ComparisonCard
            icon={<Clock size={12} />}
            label="Ring Time"
            current={`${historyData.this_week_average.avg_ring_time}s`}
            previous={`Last week: ${historyData.last_week_average.avg_ring_time}s`}
            trend={
              <TrendBadge
                current={historyData.this_week_average.avg_ring_time}
                previous={historyData.last_week_average.avg_ring_time}
                lowerIsBetter
              />
            }
          />
          <ComparisonCard
            icon={<Clock size={12} />}
            label="Wait Time"
            current={`${historyData.this_week_average.avg_wait_time}s`}
            previous={`Last week: ${historyData.last_week_average.avg_wait_time}s`}
            trend={
              <TrendBadge
                current={historyData.this_week_average.avg_wait_time}
                previous={historyData.last_week_average.avg_wait_time}
                lowerIsBetter
              />
            }
          />
          <ComparisonCard
            icon={<MessageSquare size={12} />}
            label="Talk Time"
            current={`${historyData.this_week_average.avg_talk_time}s`}
            previous={`Last week: ${historyData.last_week_average.avg_talk_time}s`}
            trend={
              <TrendBadge
                current={historyData.this_week_average.avg_talk_time}
                previous={historyData.last_week_average.avg_talk_time}
              />
            }
          />
        </div>
      </section>

      <section className="dialer-panel">
        <div className="dialer-panel-head">
          <div className="dialer-panel-title">
            Timing Trends <span className="sub">Last 14 Days</span>
          </div>
        </div>
        <ResponsiveContainer width="100%" height={300}>
          <LineChart data={chartData}>
            <CartesianGrid strokeDasharray="3 3" stroke={chart.grid} />
            <XAxis
              dataKey="date"
              tick={{ fontSize: 11, fill: chart.tick }}
              stroke={chart.grid}
            />
            <YAxis
              tick={{ fontSize: 11, fill: chart.tick }}
              stroke={chart.grid}
              label={{ value: 'Seconds', angle: -90, position: 'insideLeft', fill: chart.tick }}
            />
            <Tooltip contentStyle={tooltipStyle} />
            <Legend wrapperStyle={{ color: chart.tick, fontSize: 12 }} />
            <Line type="monotone" dataKey="ring_time" stroke={chart.warn} name="Ring Time" />
            <Line type="monotone" dataKey="wait_time" stroke={chart.accent} name="Wait Time" />
            <Line type="monotone" dataKey="talk_time" stroke={chart.ok} name="Talk Time" />
          </LineChart>
        </ResponsiveContainer>
      </section>

      <section className="dialer-panel">
        <div className="dialer-panel-head">
          <div className="dialer-panel-title">
            Daily Call Volume <span className="sub">Last 14 Days</span>
          </div>
        </div>
        <ResponsiveContainer width="100%" height={250}>
          <BarChart data={chartData}>
            <CartesianGrid strokeDasharray="3 3" stroke={chart.grid} />
            <XAxis
              dataKey="date"
              tick={{ fontSize: 11, fill: chart.tick }}
              stroke={chart.grid}
            />
            <YAxis
              tick={{ fontSize: 11, fill: chart.tick }}
              stroke={chart.grid}
            />
            <Tooltip contentStyle={tooltipStyle} cursor={{ fill: 'transparent' }} />
            <Bar dataKey="total_calls" fill={chart.accent} radius={[8, 8, 0, 0]} name="Total Calls" />
          </BarChart>
        </ResponsiveContainer>
      </section>

      <section className="dialer-panel">
        <div className="dialer-panel-head">
          <div className="dialer-panel-title">Performance Metrics Comparison</div>
        </div>
        <div className="dialer-kpi-grid dialer-kpi-grid-3">
          <RateCard
            label="Answer Rate"
            current={`${historyData.this_week_average.answer_rate.toFixed(1)}%`}
            previous={`${historyData.last_week_average.answer_rate.toFixed(1)}%`}
            trend={
              <TrendBadge
                current={historyData.this_week_average.answer_rate}
                previous={historyData.last_week_average.answer_rate}
              />
            }
            accent="ok"
          />
          <RateCard
            label="Transfer Rate"
            current={`${historyData.this_week_average.transfer_rate.toFixed(1)}%`}
            previous={`${historyData.last_week_average.transfer_rate.toFixed(1)}%`}
            trend={
              <TrendBadge
                current={historyData.this_week_average.transfer_rate}
                previous={historyData.last_week_average.transfer_rate}
              />
            }
          />
          <RateCard
            label="Total Calls"
            current={`${historyData.this_week_average.total_calls}`}
            previous={`${historyData.last_week_average.total_calls}`}
            trend={
              <TrendBadge
                current={historyData.this_week_average.total_calls}
                previous={historyData.last_week_average.total_calls}
              />
            }
          />
        </div>
      </section>

      <section className="dialer-panel">
        <div className="dialer-panel-head">
          <div className="dialer-panel-title">
            Performance Rate Trends <span className="sub">Last 14 Days</span>
          </div>
        </div>
        <ResponsiveContainer width="100%" height={300}>
          <LineChart data={chartData}>
            <CartesianGrid strokeDasharray="3 3" stroke={chart.grid} />
            <XAxis
              dataKey="date"
              tick={{ fontSize: 11, fill: chart.tick }}
              stroke={chart.grid}
            />
            <YAxis
              tick={{ fontSize: 11, fill: chart.tick }}
              stroke={chart.grid}
              label={{ value: 'Percentage %', angle: -90, position: 'insideLeft', fill: chart.tick }}
            />
            <Tooltip contentStyle={tooltipStyle} />
            <Legend wrapperStyle={{ color: chart.tick, fontSize: 12 }} />
            <Line type="monotone" dataKey="answer_rate" stroke={chart.ok} name="Answer Rate %" />
          </LineChart>
        </ResponsiveContainer>
      </section>

      <section className="dialer-panel">
        <div className="dialer-panel-head">
          <div className="dialer-panel-title">Daily Details</div>
        </div>
        <div style={{ overflowX: 'auto' }}>
          <table className="dialer-table">
            <thead>
              <tr>
                <th>Date</th>
                <th style={{ textAlign: 'right' }}>Calls</th>
                <th style={{ textAlign: 'right' }}>Answered</th>
                <th style={{ textAlign: 'right' }}>Transferred</th>
                <th style={{ textAlign: 'right' }}>Ring</th>
                <th style={{ textAlign: 'right' }}>Wait</th>
                <th style={{ textAlign: 'right' }}>Talk</th>
                <th style={{ textAlign: 'right' }}>Answer %</th>
                <th style={{ textAlign: 'right' }}>Transfer %</th>
              </tr>
            </thead>
            <tbody>
              {historyData.daily_stats.map((stat) => (
                <tr key={stat.date}>
                  <td>{new Date(stat.date).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}</td>
                  <td className="num right">{stat.total_calls}</td>
                  <td className="num right" style={{ color: 'var(--ok)' }}>{stat.calls_answered}</td>
                  <td className="num right" style={{ color: 'var(--accent)' }}>{stat.calls_transferred}</td>
                  <td className="num right" style={{ color: 'var(--warn)' }}>{stat.avg_ring_time || '—'}s</td>
                  <td className="num right">{stat.avg_wait_time || '—'}s</td>
                  <td className="num right" style={{ color: 'var(--ok)' }}>{stat.avg_talk_time || '—'}s</td>
                  <td className="num right" style={{ color: 'var(--ok)' }}>{stat.answer_rate.toFixed(1)}%</td>
                  <td className="num right" style={{ color: 'var(--accent)' }}>{stat.transfer_rate.toFixed(1)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  )
}

const ComparisonCard = ({
  icon,
  label,
  current,
  previous,
  trend,
}: {
  icon: React.ReactNode
  label: string
  current: string
  previous: string
  trend: React.ReactNode
}) => (
  <div className="dialer-kpi">
    <div className="dialer-kpi-head">
      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
        {icon}
        {label}
      </span>
    </div>
    <div className="dialer-kpi-value">{current}</div>
    <div className="dialer-kpi-foot">
      {trend}
      <span style={{ marginLeft: 'auto', fontSize: 11 }}>{previous}</span>
    </div>
  </div>
)

const RateCard = ({
  label,
  current,
  previous,
  trend,
  accent,
}: {
  label: string
  current: string
  previous: string
  trend: React.ReactNode
  accent?: 'ok' | 'warn' | 'crit'
}) => (
  <div className={accent ? `dialer-kpi ${accent}` : 'dialer-kpi'}>
    <div className="dialer-kpi-head"><span>{label}</span></div>
    <div className="dialer-kpi-value">{current}</div>
    <div className="dialer-kpi-foot">
      {trend}
      <span style={{ marginLeft: 'auto', fontSize: 11 }}>Last week: {previous}</span>
    </div>
  </div>
)
