import { useEffect, useState } from 'react'
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
} from 'recharts'
import {
  googleAdsDashboardApi,
  type MatchTypeRow,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import { buildOptions, type PanelProps } from '../shared/panelOptions'
import { fmtCurrency } from '../shared/format'

export const MatchTypePerformance = (scope: PanelProps) => {
  const [rows, setRows] = useState<MatchTypeRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getMatchTypePerformance(buildOptions(scope))
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Match type load failed', err)
          setError('Could not load match-type performance')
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
    scope.days,
    scope.startDate,
    scope.endDate,
    scope.refreshNonce,
  ])

  return (
    <div className="gads-panel">
      <div className="gads-panel-head">
        <div>
          <h3>Match-type performance</h3>
          <p>Spend &amp; conversions by keyword match type</p>
        </div>
      </div>
      {loading && <PanelLoading height={200} />}
      {error && <PanelError message={error} />}
      {!loading && !error && rows.length === 0 && <PanelEmpty />}
      {!loading && !error && rows.length > 0 && (
        <ResponsiveContainer width="100%" height={220}>
          <BarChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="var(--hairline)" vertical={false} />
            <XAxis dataKey="match_type" stroke="var(--ink-mute)" fontSize={11} />
            <YAxis
              yAxisId="left"
              stroke="var(--ink-mute)"
              fontSize={11}
              tickFormatter={fmtCurrency}
            />
            <YAxis yAxisId="right" orientation="right" stroke="var(--ink-mute)" fontSize={11} />
            <Tooltip
              contentStyle={{
                background: 'var(--surface)',
                border: '1px solid var(--hairline-2)',
                borderRadius: 10,
                color: 'var(--ink)',
                fontSize: 12,
              }}
              formatter={(v: number, name: string) =>
                name === 'Spend' ? fmtCurrency(v) : v.toFixed(0)
              }
            />
            <Bar yAxisId="left" dataKey="spend" name="Spend" fill="var(--accent)" radius={[4, 4, 0, 0]} />
            <Bar yAxisId="right" dataKey="conversions" name="Conversions" fill="var(--ok)" radius={[4, 4, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
