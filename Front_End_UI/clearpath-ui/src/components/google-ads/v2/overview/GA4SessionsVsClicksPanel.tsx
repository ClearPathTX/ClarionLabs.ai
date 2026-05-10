import { useEffect, useState } from 'react'
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from 'recharts'
import { googleAdsDashboardApi } from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import { GA4ConnectPrompt } from '../shared/GA4ConnectPrompt'
import { useGA4Status } from '../shared/useGA4Status'
import { buildOptions, type PanelProps } from '../shared/panelOptions'
import { fmtCompact } from '../shared/format'

interface Row {
  date: string
  google_ads_clicks: number
  ga4_sessions: number
  match_rate: number
}

export const GA4SessionsVsClicksPanel = (scope: PanelProps) => {
  const ga4 = useGA4Status()
  const [data, setData] = useState<Row[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!ga4.connected || ga4.loading) {
      setLoading(false)
      return
    }
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getGA4SessionsVsClicks(buildOptions(scope))
      .then(r => {
        if (!cancelled) setData(r.data)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('GA4 sessions-vs-clicks load failed', err)
          setError('Could not load tracking comparison')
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
    ga4.connected,
    ga4.loading,
  ])

  return (
    <div className="gads-panel">
      <div className="gads-panel-head">
        <div>
          <h3>Tracking health · GA4 sessions vs Google Ads clicks</h3>
          <p>Large gaps suggest tracking problems (redirects, blockers)</p>
        </div>
      </div>
      {!ga4.connected && !ga4.loading && (
        <GA4ConnectPrompt
          compact
          title="Tracking comparison needs GA4"
          description="Connect a GA4 property to see how reported sessions compare to Google Ads clicks day-over-day."
        />
      )}
      {ga4.connected && loading && <PanelLoading height={240} />}
      {ga4.connected && error && <PanelError message={error} />}
      {ga4.connected && !loading && !error && data.length === 0 && <PanelEmpty />}
      {ga4.connected && !loading && !error && data.length > 0 && (
        <ResponsiveContainer width="100%" height={260}>
          <LineChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="var(--hairline)" vertical={false} />
            <XAxis
              dataKey="date"
              stroke="var(--ink-mute)"
              fontSize={11}
              tickFormatter={(v: string) => v.slice(5)}
            />
            <YAxis stroke="var(--ink-mute)" fontSize={11} tickFormatter={fmtCompact} />
            <Tooltip
              contentStyle={{
                background: 'var(--surface)',
                border: '1px solid var(--hairline-2)',
                borderRadius: 10,
                color: 'var(--ink)',
                fontSize: 12,
              }}
            />
            <Legend wrapperStyle={{ fontSize: 11, color: 'var(--ink-soft)' }} />
            <Line
              type="monotone"
              dataKey="google_ads_clicks"
              name="Google Ads clicks"
              stroke="var(--accent)"
              strokeWidth={2}
              dot={false}
            />
            <Line
              type="monotone"
              dataKey="ga4_sessions"
              name="GA4 sessions"
              stroke="var(--accent-2)"
              strokeWidth={2}
              dot={false}
            />
          </LineChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
