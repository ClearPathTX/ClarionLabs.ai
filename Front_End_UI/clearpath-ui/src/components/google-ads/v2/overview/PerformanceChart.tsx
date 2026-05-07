import { useEffect, useState } from 'react'
import {
  ResponsiveContainer,
  ComposedChart,
  Line,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from 'recharts'
import {
  googleAdsDashboardApi,
  type TimeSeriesPoint,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import { buildOptions, type PanelProps } from '../shared/panelOptions'
import { fmtCurrency, fmtCompact } from '../shared/format'

interface TooltipProps {
  active?: boolean
  payload?: Array<{ name: string; value: number; color: string; dataKey: string }>
  label?: string
}

const ChartTooltip = ({ active, payload, label }: TooltipProps) => {
  if (!active || !payload?.length) return null
  return (
    <div className="gads-tooltip">
      <div className="gads-tooltip-label">{label}</div>
      {payload.map(p => (
        <div
          key={p.dataKey}
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            gap: 16,
            color: p.color,
          }}
        >
          <span>{p.name}</span>
          <span className="gads-mono">
            {p.dataKey === 'spend' ? fmtCurrency(p.value) : fmtCompact(p.value)}
          </span>
        </div>
      ))}
    </div>
  )
}

export const PerformanceChart = (scope: PanelProps) => {
  const [data, setData] = useState<TimeSeriesPoint[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getTimeSeries(buildOptions(scope))
      .then(d => {
        if (!cancelled) setData(d)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Time series load failed', err)
          setError('Could not load performance time-series')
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
    scope.campaignId,
    scope.adGroupId,
    scope.adId,
    scope.days,
    scope.startDate,
    scope.endDate,
    scope.refreshNonce,
  ])

  return (
    <div className="gads-panel">
      <div className="gads-panel-head">
        <div>
          <h3>Performance over time</h3>
          <p>Daily spend (bars) · clicks &amp; conversions (lines)</p>
        </div>
      </div>
      {loading && <PanelLoading height={260} />}
      {error && <PanelError message={error} />}
      {!loading && !error && data.length === 0 && <PanelEmpty />}
      {!loading && !error && data.length > 0 && (
        <ResponsiveContainer width="100%" height={300}>
          <ComposedChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="var(--hairline)" vertical={false} />
            <XAxis
              dataKey="date"
              stroke="var(--ink-mute)"
              fontSize={11}
              tickFormatter={(v: string) => v.slice(5)}
            />
            <YAxis
              yAxisId="left"
              stroke="var(--ink-mute)"
              fontSize={11}
              tickFormatter={fmtCompact}
            />
            <YAxis
              yAxisId="right"
              orientation="right"
              stroke="var(--ink-mute)"
              fontSize={11}
              tickFormatter={fmtCompact}
            />
            <Tooltip content={<ChartTooltip />} />
            <Legend
              wrapperStyle={{
                fontSize: 11,
                color: 'var(--ink-soft)',
                paddingTop: 8,
              }}
            />
            <Bar
              yAxisId="left"
              dataKey="spend"
              name="Spend"
              fill="var(--accent)"
              opacity={0.65}
              radius={[3, 3, 0, 0]}
            />
            <Line
              yAxisId="right"
              type="monotone"
              dataKey="clicks"
              name="Clicks"
              stroke="var(--accent-2)"
              strokeWidth={2}
              dot={false}
            />
            <Line
              yAxisId="right"
              type="monotone"
              dataKey="conversions"
              name="Conversions"
              stroke="var(--ok)"
              strokeWidth={2}
              dot={false}
            />
          </ComposedChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
