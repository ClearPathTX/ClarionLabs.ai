import { useMemo } from 'react'
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
} from 'recharts'
import type { LandingPageHourlyPoint } from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'

interface Props {
  data: LandingPageHourlyPoint[]
  /** When false, the chart shows account-wide hourly data, not just this URL.
   * (GA4's hourly_patterns table has no page_path column.) */
  landingPageSpecific: boolean
  loading?: boolean
  error?: string | null
}

interface HourBucket {
  hour: number
  hourLabel: string
  sessions: number
  conversions: number
}

export const LandingPageHourlyPanel = ({
  data,
  landingPageSpecific,
  loading,
  error,
}: Props) => {
  const filled = useMemo<HourBucket[]>(() => {
    const m = new Map<number, HourBucket>()
    for (let h = 0; h < 24; h++) {
      m.set(h, { hour: h, hourLabel: `${h}:00`, sessions: 0, conversions: 0 })
    }
    for (const r of data) {
      const b = m.get(r.hour)
      if (b) {
        b.sessions += r.sessions
        b.conversions += r.conversions
      }
    }
    return Array.from(m.values())
  }, [data])

  const hasData = filled.some(r => r.sessions > 0)

  return (
    <div className="gads-panel">
      <div className="gads-panel-head">
        <div>
          <h3>Hourly traffic pattern</h3>
          <p>
            {landingPageSpecific
              ? 'Sessions by hour-of-day for this page'
              : 'Sessions by hour-of-day · account-wide (GA4 doesn’t carry per-URL hourly)'}
          </p>
        </div>
      </div>
      {loading && <PanelLoading height={220} />}
      {error && <PanelError message={error} />}
      {!loading && !error && !hasData && <PanelEmpty />}
      {!loading && !error && hasData && (
        <ResponsiveContainer width="100%" height={240}>
          <AreaChart data={filled} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
            <defs>
              <linearGradient id="gads-lp-hour" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="var(--accent)" stopOpacity={0.5} />
                <stop offset="100%" stopColor="var(--accent)" stopOpacity={0.05} />
              </linearGradient>
            </defs>
            <CartesianGrid stroke="var(--hairline)" vertical={false} />
            <XAxis dataKey="hourLabel" stroke="var(--ink-mute)" fontSize={10} interval={2} />
            <YAxis stroke="var(--ink-mute)" fontSize={11} />
            <Tooltip
              contentStyle={{
                background: 'var(--surface)',
                border: '1px solid var(--hairline-2)',
                borderRadius: 10,
                color: 'var(--ink)',
                fontSize: 12,
              }}
            />
            <Area
              type="monotone"
              dataKey="sessions"
              name="Sessions"
              stroke="var(--accent)"
              strokeWidth={2}
              fill="url(#gads-lp-hour)"
            />
          </AreaChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
