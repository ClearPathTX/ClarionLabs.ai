import { useEffect, useState } from 'react'
import { googleAdsDashboardApi, type SiteSearchRow } from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import { buildOptions, type PanelProps } from '../shared/panelOptions'
import { fmtCompact } from '../shared/format'

export const SiteSearchPanel = (scope: PanelProps) => {
  const [rows, setRows] = useState<SiteSearchRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getGA4SiteSearch(buildOptions(scope))
      .then(r => {
        if (!cancelled) setRows(r.data)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Site search load failed', err)
          setError('Could not load site search')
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

  return (
    <div className="gads-panel" style={{ padding: 0, overflow: 'hidden' }}>
      <div
        className="gads-panel-head"
        style={{ padding: '20px 22px 14px', borderBottom: '1px solid var(--hairline)' }}
      >
        <div>
          <h3>On-site search terms</h3>
          <p>What visitors searched for on the site</p>
        </div>
      </div>
      {loading && (
        <div style={{ padding: 22 }}>
          <PanelLoading height={28} rows={6} />
        </div>
      )}
      {error && <PanelError message={error} />}
      {!loading && !error && rows.length === 0 && <PanelEmpty />}
      {!loading && !error && rows.length > 0 && (
        <table className="gads-table">
          <thead>
            <tr>
              <th>Search term</th>
              <th className="r">Searches</th>
              <th className="r">Users</th>
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, 25).map((r, i) => (
              <tr key={`${r.search_term}-${i}`}>
                <td className="gads-table-row-primary">{r.search_term}</td>
                <td className="r gads-mono">{fmtCompact(r.event_count)}</td>
                <td className="r gads-mono">{fmtCompact(r.users)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}
