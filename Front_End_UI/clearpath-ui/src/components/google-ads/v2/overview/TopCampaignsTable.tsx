import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  googleAdsDashboardApi,
  type CampaignRow,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import {
  buildOptions,
  buildDrillQuery,
  getDashboardBasePath,
  type PanelProps,
} from '../shared/panelOptions'
import { fmtCurrency, fmtCompact, fmtPct, fmtX } from '../shared/format'

const statusPill = (status: string | null, pacing: number) => {
  if (status === 'PAUSED') return { cls: 'gads-pill-mute', label: 'Paused' }
  if (status === 'REMOVED' || status === 'ARCHIVED')
    return { cls: 'gads-pill-mute', label: 'Archived' }
  if (pacing < 50) return { cls: 'gads-pill-err', label: 'Under-pacing' }
  if (pacing < 70) return { cls: 'gads-pill-warn', label: 'Slow' }
  if (pacing > 120) return { cls: 'gads-pill-warn', label: 'Over-pacing' }
  return { cls: 'gads-pill-ok', label: 'Healthy' }
}

export const TopCampaignsTable = (scope: PanelProps) => {
  const navigate = useNavigate()
  const [rows, setRows] = useState<CampaignRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getTopCampaigns({ ...buildOptions(scope), limit: 5 })
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Top campaigns load failed', err)
          setError('Could not load campaigns')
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
      <div className="gads-panel-head" style={{ padding: '20px 22px 0' }}>
        <div>
          <h3>Top campaigns</h3>
          <p>Ranked by spend · top 5</p>
        </div>
      </div>
      {loading && (
        <div style={{ padding: 22 }}>
          <PanelLoading height={36} rows={5} />
        </div>
      )}
      {error && <PanelError message={error} />}
      {!loading && !error && rows.length === 0 && <PanelEmpty />}
      {!loading && !error && rows.length > 0 && (
        <table className="gads-table">
          <thead>
            <tr>
              <th>Campaign</th>
              <th className="r">Status</th>
              <th className="r">Spend</th>
              <th className="r">Clicks</th>
              <th className="r">CTR</th>
              <th className="r">Conv.</th>
              <th className="r">CPA</th>
              <th className="r">ROAS</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(r => {
              const pill = statusPill(r.status, r.pacing_pct)
              return (
                <tr
                  key={r.campaign_id}
                  className="gads-clickable"
                  onClick={() =>
                    navigate(
                      `${basePath}/campaign/${r.campaign_id}?${drillQuery}`,
                    )
                  }
                >
                  <td>
                    <div className="gads-table-row-primary">
                      <span>{r.campaign_name}</span>
                      <span className="gads-table-row-secondary">
                        {r.channel_type ?? '—'} · {r.bidding_strategy ?? 'Auto'}
                      </span>
                    </div>
                  </td>
                  <td className="r">
                    <span className={`gads-pill ${pill.cls}`}>
                      <span className="gads-chip-dot" />
                      {pill.label}
                    </span>
                  </td>
                  <td className="r gads-mono">{fmtCurrency(r.spend)}</td>
                  <td className="r gads-mono">{fmtCompact(r.clicks)}</td>
                  <td className="r gads-mono">{fmtPct(r.ctr)}</td>
                  <td className="r gads-mono">{fmtCompact(r.conversions)}</td>
                  <td className="r gads-mono">
                    {r.cost_per_conversion === 0 ? '—' : fmtCurrency(r.cost_per_conversion)}
                  </td>
                  <td className="r gads-mono" style={{ color: 'var(--ok)' }}>
                    {r.roas === 0 ? '—' : fmtX(r.roas)}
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
