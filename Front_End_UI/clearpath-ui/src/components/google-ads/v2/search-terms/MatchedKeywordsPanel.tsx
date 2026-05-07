import { useEffect, useMemo, useState } from 'react'
import {
  googleAdsDashboardApi,
  type MatchedKeywordRow,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import { buildOptions, type PanelProps } from '../shared/panelOptions'
import { fmtCurrency, fmtCompact } from '../shared/format'

interface Props extends PanelProps {
  searchTerm: string
  /** Optional callback so the parent page can use the aggregate totals as a header summary. */
  onAggregate?: (agg: {
    impressions: number
    clicks: number
    cost: number
    conversions: number
  }) => void
}

export const MatchedKeywordsPanel = ({ searchTerm, onAggregate, ...scope }: Props) => {
  const [rows, setRows] = useState<MatchedKeywordRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!searchTerm) return
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getSearchTermMatchedKeywords(buildOptions(scope), searchTerm)
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Matched keywords load failed', err)
          setError('Could not load matched keywords')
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
    searchTerm,
    scope.customerId,
    scope.campaignId,
    scope.adGroupId,
    scope.days,
    scope.startDate,
    scope.endDate,
    scope.refreshNonce,
  ])

  const agg = useMemo(
    () => ({
      impressions: rows.reduce((s, r) => s + r.impressions, 0),
      clicks: rows.reduce((s, r) => s + r.clicks, 0),
      cost: rows.reduce((s, r) => s + r.cost, 0),
      conversions: rows.reduce((s, r) => s + r.conversions, 0),
    }),
    [rows],
  )

  useEffect(() => {
    if (onAggregate && rows.length > 0) onAggregate(agg)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agg.impressions, agg.clicks, agg.cost, agg.conversions])

  return (
    <div className="gads-panel" style={{ padding: 0, overflow: 'hidden' }}>
      <div
        className="gads-panel-head"
        style={{ padding: '20px 22px 14px', borderBottom: '1px solid var(--hairline)' }}
      >
        <div>
          <h3>Matched keywords</h3>
          <p>Keywords that bid on this search term over the window</p>
        </div>
      </div>
      {loading && (
        <div style={{ padding: 22 }}>
          <PanelLoading height={32} rows={4} />
        </div>
      )}
      {error && <PanelError message={error} />}
      {!loading && !error && rows.length === 0 && <PanelEmpty />}
      {!loading && !error && rows.length > 0 && (
        <div style={{ overflowX: 'auto' }}>
          <table className="gads-table">
            <thead>
              <tr>
                <th>Keyword</th>
                <th>Match</th>
                <th>Ad group</th>
                <th>Campaign</th>
                <th className="r">Impr.</th>
                <th className="r">Clicks</th>
                <th className="r">Cost</th>
                <th className="r">Conv.</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={`${r.keyword_text}-${r.match_type}-${i}`}>
                  <td className="gads-table-row-primary">{r.keyword_text}</td>
                  <td>
                    <span className="gads-pill gads-pill-mute">{r.match_type ?? '—'}</span>
                  </td>
                  <td>
                    <span className="gads-table-row-secondary">{r.ad_group_name ?? '—'}</span>
                  </td>
                  <td>
                    <span className="gads-table-row-secondary">{r.campaign_name ?? '—'}</span>
                  </td>
                  <td className="r gads-mono">{fmtCompact(r.impressions)}</td>
                  <td className="r gads-mono">{fmtCompact(r.clicks)}</td>
                  <td className="r gads-mono">{fmtCurrency(r.cost)}</td>
                  <td className="r gads-mono">{fmtCompact(r.conversions)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
