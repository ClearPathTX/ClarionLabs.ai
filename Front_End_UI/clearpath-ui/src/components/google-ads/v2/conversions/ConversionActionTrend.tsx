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
  type ConversionActionDetailResponse,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import { buildOptions, type PanelProps } from '../shared/panelOptions'
import { fmtCurrency, fmtCompact } from '../shared/format'

interface Props extends PanelProps {
  actionId: string
  /** Optional callback so the parent page can render the action's metadata header. */
  onMeta?: (meta: ConversionActionDetailResponse['meta']) => void
}

export const ConversionActionTrend = ({ actionId, onMeta, ...scope }: Props) => {
  const [data, setData] = useState<ConversionActionDetailResponse['trend']>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!actionId) return
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getConversionActionDetail(actionId, buildOptions(scope))
      .then(r => {
        if (cancelled) return
        setData(r.trend)
        if (onMeta) onMeta(r.meta)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Conv-action trend load failed', err)
          setError('Could not load conversion action trend')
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
    actionId,
    scope.customerId,
    scope.days,
    scope.startDate,
    scope.endDate,
    scope.refreshNonce,
  ])

  return (
    <div className="gads-panel">
      <div className="gads-panel-head">
        <div>
          <h3>Conversion trend</h3>
          <p>Daily volume (bars) and value (line)</p>
        </div>
      </div>
      {loading && <PanelLoading height={240} />}
      {error && <PanelError message={error} />}
      {!loading && !error && data.length === 0 && <PanelEmpty />}
      {!loading && !error && data.length > 0 && (
        <ResponsiveContainer width="100%" height={260}>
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
              tickFormatter={fmtCurrency}
            />
            <Tooltip
              contentStyle={{
                background: 'var(--surface)',
                border: '1px solid var(--hairline-2)',
                borderRadius: 10,
                color: 'var(--ink)',
                fontSize: 12,
              }}
              formatter={(v: number, name: string) =>
                name === 'Value' ? fmtCurrency(v) : fmtCompact(v)
              }
            />
            <Legend wrapperStyle={{ fontSize: 11, color: 'var(--ink-soft)' }} />
            <Bar
              yAxisId="left"
              dataKey="conversions"
              name="Conversions"
              fill="var(--ok)"
              opacity={0.65}
              radius={[3, 3, 0, 0]}
            />
            <Line
              yAxisId="right"
              type="monotone"
              dataKey="conversion_value"
              name="Value"
              stroke="var(--accent)"
              strokeWidth={2}
              dot={false}
            />
          </ComposedChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
