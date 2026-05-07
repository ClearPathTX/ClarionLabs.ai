import { useMemo } from 'react'
import type { LandingPageScrollBucket } from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import { fmtCompact } from '../shared/format'

interface Props {
  buckets: LandingPageScrollBucket[]
  loading?: boolean
  error?: string | null
}

/* Group raw scroll-depth events into 25/50/75/90 quartile buckets, since GA4
 * frequently emits more granular percent_scrolled values (e.g. 10, 25, 40,
 * 60, 75, 90, 100). The buckets are inclusive thresholds — events fire when
 * the user reaches at least that depth. */
const BUCKETS = [25, 50, 75, 90]

const closest = (n: number) =>
  BUCKETS.reduce((best, b) => (Math.abs(b - n) < Math.abs(best - n) ? b : best))

export const LandingPageScrollPanel = ({ buckets, loading, error }: Props) => {
  const grouped = useMemo(() => {
    const m = new Map<number, number>(BUCKETS.map(b => [b, 0]))
    for (const b of buckets) {
      const target = closest(b.percent_scrolled)
      m.set(target, (m.get(target) ?? 0) + b.event_count)
    }
    return Array.from(m.entries())
      .sort((a, b) => a[0] - b[0])
      .map(([depth, events]) => ({ depth, events }))
  }, [buckets])

  const max = grouped.reduce((m, b) => Math.max(m, b.events), 0)
  const empty = grouped.every(b => b.events === 0)

  return (
    <div className="gads-panel">
      <div className="gads-panel-head">
        <div>
          <h3>Scroll depth</h3>
          <p>How far visitors scroll on this page</p>
        </div>
      </div>
      {loading && <PanelLoading height={180} />}
      {error && <PanelError message={error} />}
      {!loading && !error && empty && (
        <PanelEmpty
          message="No scroll events recorded for this page."
          hint="GA4 only emits scroll events when the page tracks them — verify the GTM/GA4 setup."
        />
      )}
      {!loading && !error && !empty && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {grouped.map(b => (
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
