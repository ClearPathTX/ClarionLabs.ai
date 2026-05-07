import { useEffect, useState } from 'react'
import { googleAdsDashboardApi, type GA4GeoRow } from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import { buildOptions, type PanelProps } from '../shared/panelOptions'
import { fmtCompact } from '../shared/format'

export const GeoSessionsPanel = (scope: PanelProps) => {
  const [rows, setRows] = useState<GA4GeoRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getGA4Geo(buildOptions(scope))
      .then(r => {
        if (!cancelled) setRows(r.data)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Geo load failed', err)
          setError('Could not load geo sessions')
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

  const max = rows.reduce((m, r) => Math.max(m, r.sessions), 0)
  const top = rows.slice(0, 10)

  return (
    <div className="gads-panel">
      <div className="gads-panel-head">
        <div>
          <h3>Top US states by sessions</h3>
          <p>Where your traffic comes from (GA4)</p>
        </div>
      </div>
      {loading && <PanelLoading height={240} />}
      {error && <PanelError message={error} />}
      {!loading && !error && top.length === 0 && <PanelEmpty />}
      {!loading && !error && top.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {top.map(r => (
            <div key={r.state} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  fontSize: 12,
                  color: 'var(--ink)',
                }}
              >
                <span>{r.state || 'Unknown'}</span>
                <span className="gads-mono">
                  {fmtCompact(r.sessions)}
                  {r.conversions > 0 && (
                    <span style={{ color: 'var(--ok)', marginLeft: 8 }}>
                      · {r.conversions.toFixed(0)} conv
                    </span>
                  )}
                </span>
              </div>
              <div
                style={{
                  height: 6,
                  background: 'var(--surface-2)',
                  borderRadius: 3,
                  overflow: 'hidden',
                }}
              >
                <div
                  style={{
                    height: '100%',
                    width: `${max > 0 ? (r.sessions / max) * 100 : 0}%`,
                    background: 'var(--accent)',
                  }}
                />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
