import { useEffect, useState } from 'react'
import { Lightbulb, ShieldX } from 'lucide-react'
import {
  googleAdsDashboardApi,
  type KeywordRecommendation,
  type NegativeKeywordRecommendation,
} from '../../../../services/googleAdsDashboardApi'
import { PanelLoading, PanelError, PanelEmpty } from '../shared/PanelStates'
import type { PanelProps } from '../shared/panelOptions'
import { fmtCurrency } from '../shared/format'

interface Props extends PanelProps {
  variant: 'positive' | 'negative'
}

export const KeywordRecommendationsPanel = ({ variant, ...scope }: Props) => {
  const [posRows, setPosRows] = useState<KeywordRecommendation[]>([])
  const [negRows, setNegRows] = useState<NegativeKeywordRecommendation[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    const promise =
      variant === 'positive'
        ? googleAdsDashboardApi.getSearchTermRecommendations({
            customer_id: scope.customerId || undefined,
            campaign_id: scope.campaignId || undefined,
          })
        : googleAdsDashboardApi.getSearchTermNegativeRecommendations({
            customer_id: scope.customerId || undefined,
            campaign_id: scope.campaignId || undefined,
          })
    promise
      .then(r => {
        if (cancelled) return
        if (variant === 'positive') setPosRows(r as KeywordRecommendation[])
        else setNegRows(r as NegativeKeywordRecommendation[])
      })
      .catch(err => {
        if (!cancelled) {
          console.error(`${variant} recs load failed`, err)
          setError('Could not load recommendations')
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [variant, scope.customerId, scope.campaignId, scope.refreshNonce])

  const isPositive = variant === 'positive'
  const Icon = isPositive ? Lightbulb : ShieldX
  const accent = isPositive ? 'var(--ok)' : 'var(--warn)'

  return (
    <div className="gads-panel" style={{ padding: 0, overflow: 'hidden' }}>
      <div
        className="gads-panel-head"
        style={{ padding: '20px 22px 14px', borderBottom: '1px solid var(--hairline)' }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <div
            style={{
              width: 30,
              height: 30,
              borderRadius: 8,
              background: isPositive ? 'var(--ok-soft)' : 'var(--warn-soft)',
              color: accent,
              display: 'grid',
              placeItems: 'center',
            }}
          >
            <Icon size={15} />
          </div>
          <div>
            <h3>
              {isPositive ? 'Add as keywords' : 'Add as negatives'}
            </h3>
            <p>
              {isPositive
                ? 'High-converting search terms not yet bid on'
                : 'Wasteful terms — block them with negatives'}
            </p>
          </div>
        </div>
      </div>
      {loading && (
        <div style={{ padding: 22 }}>
          <PanelLoading height={36} rows={4} />
        </div>
      )}
      {error && <PanelError message={error} />}
      {!loading && !error && isPositive && posRows.length === 0 && (
        <PanelEmpty message="No keyword recommendations yet — they'll appear once enough converting traffic accumulates." />
      )}
      {!loading && !error && !isPositive && negRows.length === 0 && (
        <PanelEmpty message="No negative recommendations — your search terms look healthy." />
      )}
      {!loading && !error && isPositive && posRows.length > 0 && (
        <table className="gads-table">
          <thead>
            <tr>
              <th>Search term</th>
              <th>Campaign</th>
              <th className="r">Match</th>
              <th className="r">Score</th>
              <th className="r">Conv.</th>
              <th className="r">Cost</th>
              <th className="r">Est. impact</th>
            </tr>
          </thead>
          <tbody>
            {posRows.map(r => (
              <tr key={r.id}>
                <td className="gads-table-row-primary">{r.search_term}</td>
                <td>
                  <span className="gads-table-row-secondary">{r.campaign_name}</span>
                </td>
                <td className="r">
                  <span className="gads-pill gads-pill-mute">
                    {r.recommended_match_type ?? '—'}
                  </span>
                </td>
                <td className="r gads-mono" style={{ color: 'var(--ok)', fontWeight: 600 }}>
                  {r.opportunity_score.toFixed(0)}
                </td>
                <td className="r gads-mono">{r.conversions}</td>
                <td className="r gads-mono">{fmtCurrency(r.cost)}</td>
                <td className="r gads-mono" style={{ color: 'var(--ok)' }}>
                  +{fmtCurrency(r.estimated_monthly_impact)}/mo
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {!loading && !error && !isPositive && negRows.length > 0 && (
        <table className="gads-table">
          <thead>
            <tr>
              <th>Search term</th>
              <th>Campaign</th>
              <th>Reason</th>
              <th className="r">Risk</th>
              <th className="r">Cost</th>
              <th className="r">Est. savings</th>
            </tr>
          </thead>
          <tbody>
            {negRows.map(r => (
              <tr key={r.id}>
                <td className="gads-table-row-primary">{r.search_term}</td>
                <td>
                  <span className="gads-table-row-secondary">{r.campaign_name}</span>
                </td>
                <td>
                  <span className="gads-pill gads-pill-mute">
                    {(r.reason ?? '').replace(/_/g, ' ')}
                  </span>
                </td>
                <td className="r gads-mono" style={{ color: 'var(--warn)', fontWeight: 600 }}>
                  {r.risk_score.toFixed(0)}
                </td>
                <td className="r gads-mono">{fmtCurrency(r.cost)}</td>
                <td className="r gads-mono" style={{ color: 'var(--ok)' }}>
                  +{fmtCurrency(r.estimated_monthly_savings)}/mo
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}
