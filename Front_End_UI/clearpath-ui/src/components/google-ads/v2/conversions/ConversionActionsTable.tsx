import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { CheckCircle2 } from 'lucide-react'
import {
  googleAdsDashboardApi,
  type ConversionActionRow,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import {
  buildOptions,
  buildDrillQuery,
  getDashboardBasePath,
  type PanelProps,
} from '../shared/panelOptions'
import { fmtCurrency, fmtCompact } from '../shared/format'

export const ConversionActionsTable = (scope: PanelProps) => {
  const navigate = useNavigate()
  const basePath = getDashboardBasePath()
  const drillQuery = buildDrillQuery(scope)
  const [rows, setRows] = useState<ConversionActionRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getConversionActions(buildOptions(scope))
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Conversion actions load failed', err)
          setError('Could not load conversion actions')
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
    <div className="gads-panel" style={{ padding: 0, overflow: 'hidden' }}>
      <div
        className="gads-panel-head"
        style={{ padding: '20px 22px 14px', borderBottom: '1px solid var(--hairline)' }}
      >
        <div>
          <h3>Conversion actions</h3>
          <p>Tracked goals · {rows.length} actions</p>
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
              <th>Action</th>
              <th>Category</th>
              <th>Type</th>
              <th>Primary</th>
              <th className="r">All conv.</th>
              <th className="r">Value</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(r => (
              <tr
                key={r.conversion_action_id}
                className="gads-clickable"
                onClick={() =>
                  navigate(
                    `${basePath}/conversion-action/${r.conversion_action_id}?${drillQuery}`,
                  )
                }
              >
                <td className="gads-table-row-primary">{r.conversion_action_name}</td>
                <td>
                  <span className="gads-pill gads-pill-mute">{r.category ?? '—'}</span>
                </td>
                <td>
                  <span className="gads-table-row-secondary">{r.action_type ?? '—'}</span>
                </td>
                <td>
                  {r.primary_for_goal ? (
                    <CheckCircle2 size={14} style={{ color: 'var(--ok)' }} />
                  ) : (
                    <span style={{ color: 'var(--ink-mute)' }}>—</span>
                  )}
                </td>
                <td className="r gads-mono">{fmtCompact(r.all_conversions)}</td>
                <td className="r gads-mono" style={{ color: 'var(--ok)' }}>
                  {fmtCurrency(r.all_conversions_value)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}
