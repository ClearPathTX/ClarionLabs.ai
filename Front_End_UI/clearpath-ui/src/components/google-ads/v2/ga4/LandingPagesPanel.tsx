import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { googleAdsDashboardApi, type LandingPageRow } from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import {
  buildOptions,
  buildDrillQuery,
  getDashboardBasePath,
  type PanelProps,
} from '../shared/panelOptions'
import { fmtCompact, fmtPct } from '../shared/format'

export const LandingPagesPanel = (scope: PanelProps) => {
  const navigate = useNavigate()
  const basePath = getDashboardBasePath()
  const drillQuery = buildDrillQuery(scope)
  const [rows, setRows] = useState<LandingPageRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getGA4LandingPages(buildOptions(scope))
      .then(r => {
        if (!cancelled) setRows(r.data)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Landing pages load failed', err)
          setError('Could not load landing pages')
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
          <h3>Landing pages</h3>
          <p>GA4 sessions, engagement &amp; conversions</p>
        </div>
      </div>
      {loading && (
        <div style={{ padding: 22 }}>
          <PanelLoading height={32} rows={6} />
        </div>
      )}
      {error && <PanelError message={error} />}
      {!loading && !error && rows.length === 0 && <PanelEmpty />}
      {!loading && !error && rows.length > 0 && (
        <div style={{ overflowX: 'auto' }}>
          <table className="gads-table">
            <thead>
              <tr>
                <th>Landing page</th>
                <th className="r">Sessions</th>
                <th className="r">Users</th>
                <th className="r">Engaged</th>
                <th className="r">Bounce</th>
                <th className="r">Avg duration</th>
                <th className="r">Conv.</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr
                  key={`${r.landing_page}-${i}`}
                  className="gads-clickable"
                  onClick={() => {
                    const p = new URLSearchParams(drillQuery)
                    p.set('url', r.landing_page)
                    navigate(`${basePath}/landing-page?${p.toString()}`)
                  }}
                >
                  <td
                    className="gads-table-row-primary"
                    style={{
                      maxWidth: 360,
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                    title={r.landing_page}
                  >
                    {r.landing_page}
                  </td>
                  <td className="r gads-mono">{fmtCompact(r.sessions)}</td>
                  <td className="r gads-mono">{fmtCompact(r.active_users)}</td>
                  <td className="r gads-mono">{fmtCompact(r.engaged_sessions)}</td>
                  <td className="r gads-mono">{fmtPct(r.bounce_rate * 100, 1)}</td>
                  <td className="r gads-mono">{r.avg_session_duration.toFixed(0)}s</td>
                  <td className="r gads-mono" style={{ color: 'var(--ok)' }}>
                    {fmtCompact(r.conversions)}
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
