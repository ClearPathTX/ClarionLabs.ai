import { useEffect, useMemo, useState } from 'react'
import { googleAdsDashboardApi, type ScrollDepthRow } from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import { buildOptions, type PanelProps } from '../shared/panelOptions'
import { fmtCompact } from '../shared/format'

export const ScrollDepthPanel = (scope: PanelProps) => {
  const [rows, setRows] = useState<ScrollDepthRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getGA4ScrollDepth(buildOptions(scope))
      .then(r => {
        if (!cancelled) setRows(r.data)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Scroll depth load failed', err)
          setError('Could not load scroll depth')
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

  /* Aggregate by depth bucket across all pages so we get an at-a-glance distribution. */
  const buckets = useMemo(() => {
    const m = new Map<number, number>([
      [25, 0],
      [50, 0],
      [75, 0],
      [90, 0],
    ])
    for (const r of rows) {
      const closest = [25, 50, 75, 90].reduce((best, b) =>
        Math.abs(b - r.percent_scrolled) < Math.abs(best - r.percent_scrolled) ? b : best,
      )
      m.set(closest, (m.get(closest) ?? 0) + r.event_count)
    }
    return Array.from(m.entries())
      .sort((a, b) => a[0] - b[0])
      .map(([depth, events]) => ({ depth, events }))
  }, [rows])

  const max = buckets.reduce((m, b) => Math.max(m, b.events), 0)

  return (
    <div className="gads-panel">
      <div className="gads-panel-head">
        <div>
          <h3>Scroll depth</h3>
          <p>How far visitors scroll across all pages</p>
        </div>
      </div>
      {loading && <PanelLoading height={180} />}
      {error && <PanelError message={error} />}
      {!loading && !error && rows.length === 0 && <PanelEmpty />}
      {!loading && !error && rows.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {buckets.map(b => (
            <div key={b.depth}>
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  fontSize: 12,
                  marginBottom: 4,
                  color: 'var(--ink)',
                }}
              >
                <span>Reached {b.depth}%</span>
                <span className="gads-mono">{fmtCompact(b.events)}</span>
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
                    width: `${max > 0 ? (b.events / max) * 100 : 0}%`,
                    background:
                      b.depth >= 75
                        ? 'var(--ok)'
                        : b.depth >= 50
                          ? 'var(--accent)'
                          : 'var(--warn)',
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
