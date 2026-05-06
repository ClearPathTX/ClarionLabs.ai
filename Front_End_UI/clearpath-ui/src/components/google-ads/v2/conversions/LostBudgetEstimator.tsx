import { useEffect, useState } from 'react'
import { TrendingDown } from 'lucide-react'
import { googleAdsDashboardApi, type LostBudgetRow } from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import { buildOptions, type PanelProps } from '../shared/panelOptions'
import { fmtCurrency, fmtCompact } from '../shared/format'

export const LostBudgetEstimator = (scope: PanelProps) => {
  const [rows, setRows] = useState<LostBudgetRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getLostBudgetEstimator(buildOptions(scope))
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Lost budget load failed', err)
          setError('Could not load lost budget estimates')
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

  const totalLostRevenue = rows.reduce((s, r) => s + r.lost_revenue_estimate, 0)
  const totalLostConv = rows.reduce((s, r) => s + r.lost_conversions_estimate, 0)

  return (
    <div className="gads-panel" style={{ padding: 0, overflow: 'hidden' }}>
      <div
        className="gads-panel-head"
        style={{ padding: '20px 22px 14px', borderBottom: '1px solid var(--hairline)' }}
      >
        <div>
          <h3>Lost-budget estimator</h3>
          <p>Estimated revenue lost to constrained budget &amp; impression share</p>
        </div>
        {totalLostRevenue > 0 && (
          <div style={{ textAlign: 'right' }}>
            <div className="gads-table-row-secondary">Estimated lost revenue</div>
            <div
              className="gads-mono"
              style={{ fontSize: 22, fontWeight: 600, color: 'var(--crit)' }}
            >
              <TrendingDown size={16} style={{ verticalAlign: 'middle', marginRight: 4 }} />
              {fmtCurrency(totalLostRevenue)}
            </div>
            <div className="gads-table-row-secondary">
              ~{totalLostConv.toFixed(0)} conv.
            </div>
          </div>
        )}
      </div>
      {loading && (
        <div style={{ padding: 22 }}>
          <PanelLoading height={36} rows={5} />
        </div>
      )}
      {error && <PanelError message={error} />}
      {!loading && !error && rows.length === 0 && <PanelEmpty />}
      {!loading && !error && rows.length > 0 && (
        <div style={{ overflowX: 'auto' }}>
          <table className="gads-table">
            <thead>
              <tr>
                <th>Campaign</th>
                <th className="r">Spend</th>
                <th className="r">Avg IS</th>
                <th className="r">Lost clicks</th>
                <th className="r">Lost conv.</th>
                <th className="r">Lost revenue</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(r => (
                <tr key={r.campaign_id}>
                  <td className="gads-table-row-primary">{r.campaign_name}</td>
                  <td className="r gads-mono">{fmtCurrency(r.spend)}</td>
                  <td className="r gads-mono">{r.avg_impression_share.toFixed(1)}%</td>
                  <td className="r gads-mono">{fmtCompact(r.lost_clicks_estimate)}</td>
                  <td className="r gads-mono">{r.lost_conversions_estimate.toFixed(1)}</td>
                  <td className="r gads-mono" style={{ color: 'var(--crit)', fontWeight: 600 }}>
                    {fmtCurrency(r.lost_revenue_estimate)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
