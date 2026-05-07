import { useEffect, useMemo, useState } from 'react'
import {
  googleAdsDashboardApi,
  type DayDeviceCell,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import { buildOptions, type PanelProps } from '../shared/panelOptions'
import { fmtCurrency, fmtCompact, fmtPct } from '../shared/format'

interface DeviceTotal {
  device: string
  cost: number
  clicks: number
  impressions: number
  conversions: number
}

const DEVICE_COLOR: Record<string, string> = {
  MOBILE: 'var(--accent)',
  DESKTOP: 'var(--accent-2)',
  TABLET: 'var(--ok)',
  OTHER: 'var(--ink-mute)',
}

export const DeviceSplitPanel = (scope: PanelProps) => {
  const [rows, setRows] = useState<DayDeviceCell[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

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
          console.error('Device split load failed', err)
          setError('Could not load device split')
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

  const totals = useMemo<DeviceTotal[]>(() => {
    const m = new Map<string, DeviceTotal>()
    for (const r of rows) {
      const dev = r.device ?? 'OTHER'
      const cur = m.get(dev) ?? {
        device: dev,
        cost: 0,
        clicks: 0,
        impressions: 0,
        conversions: 0,
      }
      cur.cost += r.cost
      cur.clicks += r.clicks
      cur.impressions += r.impressions
      cur.conversions += r.conversions
      m.set(dev, cur)
    }
    return Array.from(m.values()).sort((a, b) => b.cost - a.cost)
  }, [rows])

  const grandSpend = totals.reduce((s, d) => s + d.cost, 0)

  return (
    <div className="gads-panel">
      <div className="gads-panel-head">
        <div>
          <h3>Device split</h3>
          <p>Where the budget &amp; conversions land</p>
        </div>
      </div>
      {loading && <PanelLoading height={160} />}
      {error && <PanelError message={error} />}
      {!loading && !error && totals.length === 0 && <PanelEmpty />}
      {!loading && !error && totals.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {totals.map(t => {
            const pct = grandSpend > 0 ? (t.cost / grandSpend) * 100 : 0
            const cvr = t.clicks > 0 ? (t.conversions / t.clicks) * 100 : 0
            const cpa = t.conversions > 0 ? t.cost / t.conversions : 0
            return (
              <div key={t.device}>
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    fontSize: 12,
                    marginBottom: 4,
                    color: 'var(--ink)',
                  }}
                >
                  <span style={{ textTransform: 'capitalize' }}>
                    {t.device.toLowerCase()}
                  </span>
                  <span className="gads-mono">
                    {fmtCurrency(t.cost)} · {fmtCompact(t.clicks)} clicks · {fmtPct(cvr)} CVR · CPA {cpa > 0 ? fmtCurrency(cpa) : '—'}
                  </span>
                </div>
                <div
                  style={{
                    height: 8,
                    background: 'var(--surface-2)',
                    borderRadius: 4,
                    overflow: 'hidden',
                  }}
                >
                  <div
                    style={{
                      height: '100%',
                      width: `${pct}%`,
                      background: DEVICE_COLOR[t.device] ?? 'var(--ink-mute)',
                    }}
                  />
                </div>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
