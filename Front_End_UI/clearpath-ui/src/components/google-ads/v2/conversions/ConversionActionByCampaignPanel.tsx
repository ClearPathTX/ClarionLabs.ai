import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  googleAdsDashboardApi,
  type ConversionActionByCampaignRow,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import {
  buildOptions,
  buildDrillQuery,
  getDashboardBasePath,
  type PanelProps,
} from '../shared/panelOptions'
import { fmtCurrency, fmtCompact } from '../shared/format'

interface Props extends PanelProps {
  actionId: string
}

export const ConversionActionByCampaignPanel = ({ actionId, ...scope }: Props) => {
  const navigate = useNavigate()
  const [rows, setRows] = useState<ConversionActionByCampaignRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!actionId) return
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getConversionActionByCampaign(actionId, buildOptions(scope))
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Conv-action by-campaign load failed', err)
          setError('Could not load campaign breakdown')
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [actionId, scope.customerId, scope.days, scope.startDate, scope.endDate, scope.refreshNonce])

  const drillQuery = buildDrillQuery(scope)
  const basePath = getDashboardBasePath()
  const total = rows.reduce((s, r) => s + r.conversions, 0)

  return (
    <div className="gads-panel" style={{ padding: 0, overflow: 'hidden' }}>
      <div
        className="gads-panel-head"
        style={{ padding: '20px 22px 14px', borderBottom: '1px solid var(--hairline)' }}
      >
        <div>
          <h3>By campaign</h3>
          <p>{rows.length} campaigns drove this action over the window</p>
        </div>
      </div>
      {loading && (
        <div style={{ padding: 22 }}>
          <PanelLoading height={32} rows={5} />
        </div>
      )}
      {error && <PanelError message={error} />}
      {!loading && !error && rows.length === 0 && <PanelEmpty />}
      {!loading && !error && rows.length > 0 && (
        <table className="gads-table">
          <thead>
            <tr>
              <th>Campaign</th>
              <th className="r">Conversions</th>
              <th className="r">Share</th>
              <th className="r">Value</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(r => {
              const pct = total > 0 ? (r.conversions / total) * 100 : 0
              return (
                <tr
                  key={r.campaign_id}
                  className="gads-clickable"
                  onClick={() =>
                    navigate(`${basePath}/campaign/${r.campaign_id}?${drillQuery}`)
                  }
                >
                  <td className="gads-table-row-primary">
                    {r.campaign_name ?? `Campaign ${r.campaign_id}`}
                  </td>
                  <td className="r gads-mono">{fmtCompact(r.conversions)}</td>
                  <td className="r gads-mono" style={{ color: 'var(--ink-mute)' }}>
                    {pct.toFixed(1)}%
                  </td>
                  <td className="r gads-mono" style={{ color: 'var(--ok)' }}>
                    {fmtCurrency(r.conversion_value)}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}
    </div>
  )
}
