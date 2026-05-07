import { useEffect, useState } from 'react'
import {
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
  Tooltip,
} from 'recharts'
import {
  googleAdsDashboardApi,
  type AdStrengthBucket,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import type { PanelProps } from '../shared/panelOptions'

const STRENGTH_COLOR: Record<string, string> = {
  EXCELLENT: 'var(--ok)',
  GOOD: 'var(--ok)',
  AVERAGE: 'var(--warn)',
  POOR: 'var(--crit)',
  UNKNOWN: 'var(--ink-mute)',
}

export const AdStrengthDonut = (scope: PanelProps) => {
  const [rows, setRows] = useState<AdStrengthBucket[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getAdStrengthDistribution({
        customer_id: scope.customerId || undefined,
        campaign_id: scope.campaignId || undefined,
      })
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Ad strength load failed', err)
          setError('Could not load ad strength')
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [scope.customerId, scope.campaignId, scope.refreshNonce])

  const total = rows.reduce((s, r) => s + r.ad_count, 0)

  return (
    <div className="gads-panel">
      <div className="gads-panel-head">
        <div>
          <h3>Ad strength distribution</h3>
          <p>How Google rates your creatives</p>
        </div>
      </div>
      {loading && <PanelLoading height={220} />}
      {error && <PanelError message={error} />}
      {!loading && !error && rows.length === 0 && <PanelEmpty />}
      {!loading && !error && rows.length > 0 && (
        <div style={{ display: 'flex', gap: 20, alignItems: 'center' }}>
          <div style={{ flex: 1, height: 200 }}>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={rows as unknown as Array<Record<string, unknown>>}
                  dataKey="ad_count"
                  nameKey="ad_strength"
                  innerRadius={48}
                  outerRadius={84}
                  paddingAngle={2}
                >
                  {rows.map(r => (
                    <Cell
                      key={r.ad_strength}
                      fill={STRENGTH_COLOR[r.ad_strength] ?? 'var(--ink-mute)'}
                    />
                  ))}
                </Pie>
                <Tooltip
                  contentStyle={{
                    background: 'var(--surface)',
                    border: '1px solid var(--hairline-2)',
                    borderRadius: 10,
                    color: 'var(--ink)',
                    fontSize: 12,
                  }}
                />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 8 }}>
            {rows.map(r => (
              <div
                key={r.ad_strength}
                style={{
                  display: 'flex',
                  gap: 8,
                  alignItems: 'center',
                  fontSize: 12,
                  color: 'var(--ink)',
                }}
              >
                <span
                  style={{
                    width: 10,
                    height: 10,
                    borderRadius: 3,
                    background: STRENGTH_COLOR[r.ad_strength] ?? 'var(--ink-mute)',
                  }}
                />
                <span style={{ flex: 1, textTransform: 'capitalize' }}>
                  {r.ad_strength.toLowerCase()}
                </span>
                <span className="gads-mono" style={{ color: 'var(--ink)', fontWeight: 600 }}>
                  {r.ad_count}
                </span>
                <span
                  className="gads-mono"
                  style={{ color: 'var(--ink-mute)', minWidth: 40, textAlign: 'right' }}
                >
                  {total > 0 ? `${((r.ad_count / total) * 100).toFixed(0)}%` : '0%'}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
