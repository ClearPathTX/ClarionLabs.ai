import { useEffect, useState } from 'react'
import {
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
  Tooltip,
} from 'recharts'
import {
  googleAdsDashboardApi,
  type ChannelValueRow,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import { buildOptions, type PanelProps } from '../shared/panelOptions'
import { fmtCurrency } from '../shared/format'

const COLORS = [
  'var(--accent)',
  'var(--accent-2)',
  'var(--ok)',
  'var(--warn)',
  '#a855f7',
  '#0080ff',
]

export const ChannelMixDonut = (scope: PanelProps) => {
  const [rows, setRows] = useState<ChannelValueRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getConversionValueByChannel(buildOptions(scope))
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Channel mix load failed', err)
          setError('Could not load channel mix')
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

  const total = rows.reduce((s, r) => s + r.spend, 0)

  return (
    <div className="gads-panel">
      <div className="gads-panel-head">
        <div>
          <h3>Spend by channel</h3>
          <p>Where the budget is going</p>
        </div>
      </div>
      {loading && <PanelLoading height={220} />}
      {error && <PanelError message={error} />}
      {!loading && !error && rows.length === 0 && <PanelEmpty />}
      {!loading && !error && rows.length > 0 && (
        <div style={{ display: 'flex', gap: 20, alignItems: 'center' }}>
          <div style={{ flex: 1, height: 220 }}>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={rows as unknown as Array<Record<string, unknown>>}
                  dataKey="spend"
                  nameKey="channel_type"
                  innerRadius={50}
                  outerRadius={90}
                  paddingAngle={2}
                >
                  {rows.map((_, i) => (
                    <Cell key={i} fill={COLORS[i % COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip
                  formatter={(v: number) => fmtCurrency(v)}
                  contentStyle={{
                    background: 'var(--surface)',
                    border: '1px solid var(--hairline-2)',
                    borderRadius: 10,
                    color: 'var(--ink)',
                    fontSize: 12,
                  }}
                />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div
            style={{
              flex: 1,
              display: 'flex',
              flexDirection: 'column',
              gap: 8,
            }}
          >
            {rows.map((r, i) => (
              <div
                key={r.channel_type}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 8,
                  fontSize: 12,
                  color: 'var(--ink)',
                }}
              >
                <span
                  style={{
                    width: 10,
                    height: 10,
                    borderRadius: 3,
                    background: COLORS[i % COLORS.length],
                  }}
                />
                <span style={{ flex: 1 }}>{r.channel_type}</span>
                <span className="gads-mono" style={{ color: 'var(--ink-soft)' }}>
                  {fmtCurrency(r.spend)}
                </span>
                <span
                  className="gads-mono"
                  style={{ color: 'var(--ink-mute)', minWidth: 40, textAlign: 'right' }}
                >
                  {total > 0 ? `${((r.spend / total) * 100).toFixed(0)}%` : '0%'}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
