import { useEffect, useMemo, useState } from 'react'
import {
  googleAdsDashboardApi,
  type DayDeviceCell,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import { buildOptions, type PanelProps } from '../shared/panelOptions'
import { fmtCurrency, fmtCompact } from '../shared/format'

const DAYS = ['MONDAY', 'TUESDAY', 'WEDNESDAY', 'THURSDAY', 'FRIDAY', 'SATURDAY', 'SUNDAY']
const DEVICES = ['MOBILE', 'DESKTOP', 'TABLET']

interface CellMetric {
  cost: number
  clicks: number
  conversions: number
}

export const DayDeviceHeatmap = (scope: PanelProps) => {
  const [rows, setRows] = useState<DayDeviceCell[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [metric, setMetric] = useState<'cost' | 'clicks' | 'conversions'>('cost')

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getDayDeviceBreakdown(buildOptions(scope))
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Day-device breakdown load failed', err)
          setError('Could not load breakdown')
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
    scope.days,
    scope.startDate,
    scope.endDate,
    scope.refreshNonce,
  ])

  /* Build a lookup keyed by day|device. */
  const grid = useMemo(() => {
    const m = new Map<string, CellMetric>()
    for (const r of rows) {
      const key = `${r.day_of_week}|${r.device ?? 'OTHER'}`
      const cur = m.get(key) ?? { cost: 0, clicks: 0, conversions: 0 }
      cur.cost += r.cost
      cur.clicks += r.clicks
      cur.conversions += r.conversions
      m.set(key, cur)
    }
    return m
  }, [rows])

  const max = useMemo(() => {
    let mx = 0
    for (const v of grid.values()) {
      mx = Math.max(mx, v[metric])
    }
    return mx
  }, [grid, metric])

  const intensity = (val: number) => {
    if (max === 0) return 0
    return Math.max(0.05, val / max)
  }

  const fmtVal = (v: number) =>
    metric === 'cost' ? fmtCurrency(v) : fmtCompact(v)

  return (
    <div className="gads-panel">
      <div className="gads-panel-head">
        <div>
          <h3>Day × device performance</h3>
          <p>Spot when &amp; on what device the budget delivers</p>
        </div>
        <div style={{ display: 'flex', gap: 6 }}>
          {(['cost', 'clicks', 'conversions'] as const).map(m => (
            <button
              key={m}
              type="button"
              className={`gads-btn ${metric === m ? 'gads-btn-primary' : 'gads-btn-ghost'}`}
              style={{ padding: '6px 10px', fontSize: 11 }}
              onClick={() => setMetric(m)}
            >
              {m === 'cost' ? 'Spend' : m === 'clicks' ? 'Clicks' : 'Conversions'}
            </button>
          ))}
        </div>
      </div>
      {loading && <PanelLoading height={200} />}
      {error && <PanelError message={error} />}
      {!loading && !error && rows.length === 0 && <PanelEmpty />}
      {!loading && !error && rows.length > 0 && (
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'separate', borderSpacing: 4 }}>
            <thead>
              <tr>
                <th style={{ textAlign: 'left', fontSize: 10, color: 'var(--ink-mute)' }} />
                {DEVICES.map(d => (
                  <th
                    key={d}
                    style={{
                      fontSize: 10,
                      color: 'var(--ink-mute)',
                      textTransform: 'uppercase',
                      letterSpacing: '0.1em',
                      padding: '4px 0',
                    }}
                  >
                    {d}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {DAYS.map(day => (
                <tr key={day}>
                  <td
                    style={{
                      fontSize: 11,
                      color: 'var(--ink-soft)',
                      paddingRight: 8,
                      textTransform: 'capitalize',
                    }}
                  >
                    {day.toLowerCase().slice(0, 3)}
                  </td>
                  {DEVICES.map(dev => {
                    const cell = grid.get(`${day}|${dev}`)
                    const val = cell?.[metric] ?? 0
                    const i = intensity(val)
                    return (
                      <td
                        key={dev}
                        title={`${day} · ${dev} · ${fmtVal(val)}`}
                        style={{
                          background: `rgba(0, 195, 180, ${i})`,
                          color: i > 0.5 ? '#fff' : 'var(--ink-soft)',
                          textAlign: 'center',
                          padding: '12px 8px',
                          borderRadius: 6,
                          fontFamily: 'var(--f-mono)',
                          fontSize: 11,
                          fontWeight: 600,
                          border: '1px solid var(--hairline)',
                        }}
                      >
                        {val > 0 ? fmtVal(val) : '—'}
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
