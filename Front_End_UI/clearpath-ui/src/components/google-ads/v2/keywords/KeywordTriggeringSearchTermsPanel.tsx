import { useEffect, useState } from 'react'
import {
  googleAdsDashboardApi,
  type TriggeringSearchTermRow,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import { buildOptions, type PanelProps } from '../shared/panelOptions'
import { fmtCurrency, fmtCompact, fmtPct } from '../shared/format'

interface Props extends PanelProps {
  keywordText: string
  matchType?: string
}

export const KeywordTriggeringSearchTermsPanel = ({
  keywordText,
  matchType,
  ...scope
}: Props) => {
  const [rows, setRows] = useState<TriggeringSearchTermRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!keywordText) return
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getKeywordTriggeringSearchTerms(buildOptions(scope), keywordText, matchType)
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Triggering search terms load failed', err)
          setError('Could not load triggering search terms')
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
    keywordText,
    matchType,
    scope.customerId,
    scope.campaignId,
    scope.adGroupId,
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
          <h3>Triggering search terms</h3>
          <p>{rows.length} queries fired this keyword over the window</p>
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
                <th>Search term</th>
                <th>Campaign</th>
                <th>Network</th>
                <th className="r">Impr.</th>
                <th className="r">Clicks</th>
                <th className="r">CTR</th>
                <th className="r">Cost</th>
                <th className="r">Conv.</th>
                <th className="r">CPA</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={`${r.search_term}-${i}`}>
                  <td className="gads-table-row-primary">{r.search_term}</td>
                  <td>
                    <span className="gads-table-row-secondary">{r.campaign_name ?? '—'}</span>
                  </td>
                  <td>
                    <span className="gads-pill gads-pill-mute">
                      {r.ad_network_type === 'SEARCH_PARTNERS'
                        ? 'Partners'
                        : r.ad_network_type === 'YOUTUBE'
                          ? 'YouTube'
                          : 'Search'}
                    </span>
                  </td>
                  <td className="r gads-mono">{fmtCompact(r.impressions)}</td>
                  <td className="r gads-mono">{fmtCompact(r.clicks)}</td>
                  <td className="r gads-mono">{fmtPct(r.ctr)}</td>
                  <td className="r gads-mono">{fmtCurrency(r.cost)}</td>
                  <td className="r gads-mono">{fmtCompact(r.conversions)}</td>
                  <td className="r gads-mono">
                    {r.cost_per_conversion === 0 ? '—' : fmtCurrency(r.cost_per_conversion)}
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
