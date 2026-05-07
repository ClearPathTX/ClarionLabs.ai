import { useEffect, useState } from 'react'
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Cell,
} from 'recharts'
import {
  googleAdsDashboardApi,
  type QualityScoreBucket,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import type { PanelProps } from '../shared/panelOptions'

const qsColor = (qs: number): string => {
  if (qs >= 8) return 'var(--ok)'
  if (qs >= 5) return 'var(--warn)'
  return 'var(--crit)'
}

export const QualityScoreDistribution = (scope: PanelProps) => {
  const [rows, setRows] = useState<QualityScoreBucket[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getQualityScoreDistribution({
        customer_id: scope.customerId || undefined,
        campaign_id: scope.campaignId || undefined,
      })
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('QS distribution load failed', err)
          setError('Could not load quality scores')
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [scope.customerId, scope.campaignId, scope.refreshNonce])

  return (
    <div className="gads-panel">
      <div className="gads-panel-head">
        <div>
          <h3>Quality score distribution</h3>
          <p>Keyword count by quality score bucket</p>
        </div>
      </div>
      {loading && <PanelLoading height={200} />}
      {error && <PanelError message={error} />}
      {!loading && !error && rows.length === 0 && <PanelEmpty />}
      {!loading && !error && rows.length > 0 && (
        <ResponsiveContainer width="100%" height={220}>
          <BarChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="var(--hairline)" vertical={false} />
            <XAxis dataKey="quality_score" stroke="var(--ink-mute)" fontSize={11} />
            <YAxis stroke="var(--ink-mute)" fontSize={11} />
            <Tooltip
              contentStyle={{
                background: 'var(--surface)',
                border: '1px solid var(--hairline-2)',
                borderRadius: 10,
                color: 'var(--ink)',
                fontSize: 12,
              }}
            />
            <Bar dataKey="keyword_count" name="Keywords" radius={[4, 4, 0, 0]}>
              {rows.map(r => (
                <Cell key={r.quality_score} fill={qsColor(r.quality_score)} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
