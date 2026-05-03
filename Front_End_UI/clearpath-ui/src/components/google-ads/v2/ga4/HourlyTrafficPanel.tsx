import { useEffect, useState } from 'react'
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
} from 'recharts'
import { googleAdsDashboardApi, type HourlyRow } from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import { buildOptions, type PanelProps } from '../shared/panelOptions'

interface HourBucket {
  hour: number
  hourLabel: string
  sessions: number
  conversions: number
}

export const HourlyTrafficPanel = (scope: PanelProps) => {
  const [rows, setRows] = useState<HourBucket[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getGA4Hourly(buildOptions(scope))
      .then(r => {
        if (cancelled) return
        // Aggregate by hour across all day-of-week values.
        const map = new Map<number, HourBucket>()
        for (let h = 0; h < 24; h++) {
          map.set(h, {
            hour: h,
            hourLabel: `${h}:00`,
            sessions: 0,
            conversions: 0,
          })
        }
        for (const row of r.data as HourlyRow[]) {
          const h = row.hour
          const b = map.get(h)
          if (b) {
            b.sessions += row.sessions
            // Hourly type doesn't include conversions in current API; safe-default to 0
            b.conversions += (row as HourlyRow & { conversions?: number }).conversions ?? 0
          }
        }
        setRows(Array.from(map.values()))
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Hourly load failed', err)
          setError('Could not load hourly traffic')
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    scope.customerId,
    scope.days,
    scope.startDate,
    scope.endDate,
    scope.refreshNonce,
  ])

  const hasData = rows.some(r => r.sessions > 0)

  return (
    <div className="gads-panel">
      <div className="gads-panel-head">
        <div>
          <h3>Traffic by hour-of-day</h3>
          <p>Aggregated GA4 sessions across the date range</p>
        </div>
      </div>
      {loading && <PanelLoading height={220} />}
      {error && <PanelError message={error} />}
      {!loading && !error && !hasData && <PanelEmpty />}
      {!loading && !error && hasData && (
        <ResponsiveContainer width="100%" height={240}>
          <AreaChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
            <defs>
              <linearGradient id="gads-hour" x1="0" y1="0" x2="0" y2="1">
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
              fill="url(#gads-hour)"
            />
          </AreaChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
