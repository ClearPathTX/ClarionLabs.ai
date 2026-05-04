import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  googleAdsDashboardApi,
  type AdGroupRow,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import {
  buildOptions,
  buildDrillQuery,
  getDashboardBasePath,
  type PanelProps,
} from '../shared/panelOptions'
import { fmtCurrency, fmtCompact, fmtPct } from '../shared/format'

export const AdGroupsTable = (scope: PanelProps) => {
  const navigate = useNavigate()
  const [rows, setRows] = useState<AdGroupRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getAdGroups(buildOptions(scope))
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Ad groups load failed', err)
          setError('Could not load ad groups')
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

  const drillQuery = buildDrillQuery(scope)
  const basePath = getDashboardBasePath()

  return (
    <div className="gads-panel" style={{ padding: 0, overflow: 'hidden' }}>
      <div
        className="gads-panel-head"
        style={{ padding: '20px 22px 14px', borderBottom: '1px solid var(--hairline)' }}
      >
        <div>
          <h3>Ad groups</h3>
          <p>{rows.length} groups · sorted by spend</p>
        </div>
      </div>
      {loading && (
        <div style={{ padding: 22 }}>
          <PanelLoading height={36} rows={6} />
        </div>
      )}
      {error && <PanelError message={error} />}
      {!loading && !error && rows.length === 0 && <PanelEmpty />}
      {!loading && !error && rows.length > 0 && (
        <div style={{ overflowX: 'auto' }}>
          <table className="gads-table">
            <thead>
              <tr>
                <th>Ad group</th>
                <th>Campaign</th>
                <th className="r">Status</th>
                <th className="r">Spend</th>
                <th className="r">Impr.</th>
                <th className="r">Clicks</th>
                <th className="r">CTR</th>
                <th className="r">Conv.</th>
                <th className="r">CPA</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(r => (
                <tr
                  key={r.ad_group_id}
                  className="gads-clickable"
                  onClick={() =>
                    navigate(
                      `${basePath}/campaign/${r.campaign_id}/ad-group/${r.ad_group_id}?${drillQuery}`,
                    )
                  }
                >
                  <td className="gads-table-row-primary">{r.ad_group_name}</td>
                  <td>
                    <span className="gads-table-row-secondary">{r.campaign_name}</span>
                  </td>
                  <td className="r">
                    <span
                      className={`gads-pill ${r.status === 'PAUSED' ? 'gads-pill-mute' : 'gads-pill-ok'}`}
                    >
                      <span className="gads-chip-dot" />
                      {r.status === 'PAUSED' ? 'Paused' : 'Active'}
                    </span>
                  </td>
                  <td className="r gads-mono">{fmtCurrency(r.spend)}</td>
                  <td className="r gads-mono">{fmtCompact(r.impressions)}</td>
                  <td className="r gads-mono">{fmtCompact(r.clicks)}</td>
                  <td className="r gads-mono">{fmtPct(r.ctr)}</td>
                  <td className="r gads-mono">{fmtCompact(r.conversions)}</td>
                  <td className="r gads-mono">
                    {r.cost_per_conversion === 0 ? '—' : fmtCurrency(r.cost_per_conversion)}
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
