import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  googleAdsDashboardApi,
  type AdRow,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import {
  buildOptions,
  buildDrillQuery,
  getDashboardBasePath,
  type PanelProps,
} from '../shared/panelOptions'
import { fmtCurrency, fmtCompact, fmtPct } from '../shared/format'

const strengthPill = (strength: string | null) => {
  switch (strength) {
    case 'EXCELLENT':
      return { cls: 'gads-pill-ok', label: 'Excellent' }
    case 'GOOD':
      return { cls: 'gads-pill-ok', label: 'Good' }
    case 'AVERAGE':
      return { cls: 'gads-pill-warn', label: 'Average' }
    case 'POOR':
      return { cls: 'gads-pill-err', label: 'Poor' }
    default:
      return { cls: 'gads-pill-mute', label: '—' }
  }
}

interface AdsTableProps extends PanelProps {
  problemOnly?: boolean
}

export const AdsTable = ({ problemOnly, ...scope }: AdsTableProps) => {
  const navigate = useNavigate()
  const [rows, setRows] = useState<AdRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getAds(buildOptions(scope), problemOnly ?? false)
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Ads load failed', err)
          setError('Could not load ads')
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
    problemOnly,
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
          <h3>{problemOnly ? 'Underperforming ads' : 'Ads'}</h3>
          <p>
            {problemOnly
              ? '$50+ spent, 0 conversions in this window'
              : `${rows.length} ads · sorted by spend`}
          </p>
        </div>
      </div>
      {loading && (
        <div style={{ padding: 22 }}>
          <PanelLoading height={48} rows={5} />
        </div>
      )}
      {error && <PanelError message={error} />}
      {!loading && !error && rows.length === 0 && (
        <PanelEmpty
          message={problemOnly ? 'No underperforming ads — nice.' : 'No ads in this window.'}
        />
      )}
      {!loading && !error && rows.length > 0 && (
        <div style={{ overflowX: 'auto' }}>
          <table className="gads-table">
            <thead>
              <tr>
                <th>Ad</th>
                <th>Ad group</th>
                <th className="r">Strength</th>
                <th className="r">Status</th>
                <th className="r">Spend</th>
                <th className="r">Impr.</th>
                <th className="r">Clicks</th>
                <th className="r">CTR</th>
                <th className="r">Conv.</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(r => {
                const pill = strengthPill(r.ad_strength)
                return (
                  <tr
                    key={r.ad_id}
                    className="gads-clickable"
                    onClick={() => {
                      if (r.campaign_id && r.ad_group_id) {
                        navigate(
                          `${basePath}/campaign/${r.campaign_id}/ad-group/${r.ad_group_id}/ad/${r.ad_id}?${drillQuery}`,
                        )
                      }
                    }}
                  >
                    <td>
                      <div className="gads-table-row-primary">
                        <span>{r.headline ?? `Ad ${r.ad_id}`}</span>
                        {r.description_1 && (
                          <span className="gads-table-row-secondary">
                            {r.description_1.slice(0, 80)}
                            {r.description_1.length > 80 ? '…' : ''}
                          </span>
                        )}
                      </div>
                    </td>
                    <td>
                      <span className="gads-table-row-secondary">{r.ad_group_name ?? '—'}</span>
                    </td>
                    <td className="r">
                      <span className={`gads-pill ${pill.cls}`}>{pill.label}</span>
                    </td>
                    <td className="r">
                      <span
                        className={`gads-pill ${r.ad_status === 'PAUSED' ? 'gads-pill-mute' : 'gads-pill-ok'}`}
                      >
                        {r.ad_status === 'PAUSED' ? 'Paused' : 'Active'}
                      </span>
                    </td>
                    <td className="r gads-mono">{fmtCurrency(r.spend)}</td>
                    <td className="r gads-mono">{fmtCompact(r.impressions)}</td>
                    <td className="r gads-mono">{fmtCompact(r.clicks)}</td>
                    <td className="r gads-mono">{fmtPct(r.ctr)}</td>
                    <td className="r gads-mono">{fmtCompact(r.conversions)}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
