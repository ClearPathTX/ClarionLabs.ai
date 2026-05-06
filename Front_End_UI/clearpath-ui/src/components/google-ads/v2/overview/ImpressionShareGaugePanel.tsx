import { useEffect, useState } from 'react'
import {
  googleAdsDashboardApi,
  type ImpressionShareGauge,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import { buildOptions, type PanelProps } from '../shared/panelOptions'

const Gauge = ({ label, value, color }: { label: string; value: number; color: string }) => (
  <div>
    <div
      style={{
        display: 'flex',
        justifyContent: 'space-between',
        fontSize: 12,
        marginBottom: 6,
      }}
    >
      <span style={{ color: 'var(--ink-soft)' }}>{label}</span>
      <span className="gads-mono" style={{ color: 'var(--ink)', fontWeight: 600 }}>
        {value.toFixed(1)}%
      </span>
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
          width: `${Math.min(100, Math.max(0, value))}%`,
          background: color,
          transition: 'width .5s ease',
        }}
      />
    </div>
  </div>
)

export const ImpressionShareGaugePanel = (scope: PanelProps) => {
  const [is, setIS] = useState<ImpressionShareGauge | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getImpressionShare(buildOptions(scope))
      .then(s => {
        if (!cancelled) setIS(s)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Impression share load failed', err)
          setError('Could not load impression share')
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
    <div className="gads-panel">
      <div className="gads-panel-head">
        <div>
          <h3>Impression share</h3>
          <p>Search auctions where ads showed</p>
        </div>
      </div>
      {loading && <PanelLoading height={140} />}
      {error && <PanelError message={error} />}
      {!loading && !error && !is && <PanelEmpty />}
      {!loading && !error && is && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <Gauge
            label="Search IS"
            value={is.search_impression_share}
            color="var(--accent)"
          />
          <Gauge
            label="Top IS"
            value={is.search_top_impression_share}
            color="var(--accent-2)"
          />
          <Gauge
            label="Absolute top IS"
            value={is.search_absolute_top_impression_share}
            color="var(--ok)"
          />
          <div
            style={{
              display: 'flex',
              gap: 12,
              fontSize: 11,
              color: 'var(--ink-mute)',
              marginTop: 4,
            }}
          >
            <span>Lost (budget): {is.lost_is_budget_estimate.toFixed(1)}%</span>
            <span>Lost (rank): {is.lost_is_rank_estimate.toFixed(1)}%</span>
          </div>
        </div>
      )}
    </div>
  )
}
