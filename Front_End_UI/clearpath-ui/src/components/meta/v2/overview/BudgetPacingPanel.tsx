import { useEffect, useMemo, useState } from 'react'
import { CheckCircle2, Clock, AlertTriangle } from 'lucide-react'
import { MADonut } from '../primitives'
import { metaAdsApi, type CampaignPacingData } from '../../../../services/metaAdsApi'
import type { MetaScope } from '../scope'

interface Props {
  scope: MetaScope
  refreshNonce?: number
}

const BUDGET_COLORS = ['#0080ff', '#00e6e6', '#a855f7', '#f5c85d']

export const BudgetPacingPanel = ({ scope, refreshNonce }: Props) => {
  const [rows, setRows] = useState<CampaignPacingData[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    metaAdsApi
      .getPacingData(scope.account_id)
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Meta pacing load failed', err)
        setError('Could not load budget pacing')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [scope, refreshNonce])

  const stats = useMemo(() => {
    const withBudget = rows.filter(r => r.budget_amount > 0)
    if (withBudget.length === 0) {
      return {
        totalBudget: 0,
        totalSpend: 0,
        averagePct: 0,
        remaining: 0,
        onPace: false,
      }
    }
    const totalBudget = withBudget.reduce((acc, r) => acc + r.budget_amount, 0)
    const totalSpend = withBudget.reduce((acc, r) => acc + r.today_spend, 0)
    const averagePct =
      withBudget.reduce((acc, r) => acc + r.pacing_pct, 0) / withBudget.length
    const remaining = totalBudget - totalSpend
    const onPace = averagePct >= 80 && averagePct <= 110
    return { totalBudget, totalSpend, averagePct, remaining, onPace }
  }, [rows])

  // Take up to 4 campaigns with budget, ranked by spend, for the breakdown list.
  const breakdown = useMemo(
    () =>
      rows
        .filter(r => r.budget_amount > 0)
        .sort((a, b) => b.today_spend - a.today_spend)
        .slice(0, 4),
    [rows],
  )

  const emptyState = !loading && !error && rows.length === 0

  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div>
          <h3>Budget pacing</h3>
          <p>Daily spend vs. campaign budgets</p>
        </div>
        <span className="ma-pill ma-pill-info">
          <Clock size={10} />
          Today
        </span>
      </div>

      {loading && (
        <div style={{ padding: '24px 0', color: '#8b95a5', fontSize: 13 }}>Loading…</div>
      )}
      {error && !loading && (
        <div style={{ padding: '24px 0', color: '#ff8a8a', fontSize: 13 }}>{error}</div>
      )}
      {emptyState && (
        <div style={{ padding: '24px 0', color: '#8b95a5', fontSize: 13 }}>
          No campaigns with budgets configured.
        </div>
      )}

      {!loading && !error && rows.length > 0 && (
        <>
          <div style={{ display: 'flex', alignItems: 'center', gap: 20, marginBottom: 20 }}>
            <MADonut
              value={Math.min(100, Math.round(stats.averagePct))}
              size={96}
              color="#00e6e6"
              label={`${Math.min(100, Math.round(stats.averagePct))}%`}
              sub="avg pacing"
            />
            <div style={{ fontSize: 12, color: '#b8c1cc', lineHeight: 1.55 }}>
              <div
                style={{
                  color: '#fff',
                  fontWeight: 600,
                  fontSize: 15,
                  letterSpacing: '-0.01em',
                }}
              >
                ${stats.totalSpend.toLocaleString(undefined, { maximumFractionDigits: 0 })}{' '}
                spent
              </div>
              <div style={{ color: '#8b95a5', fontSize: 11.5 }}>
                of ${stats.totalBudget.toLocaleString(undefined, { maximumFractionDigits: 0 })}{' '}
                daily budget
              </div>
              <div
                style={{
                  marginTop: 8,
                  color: stats.onPace ? '#9ccc65' : '#f5c85d',
                  fontSize: 11,
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 4,
                }}
              >
                {stats.onPace ? <CheckCircle2 size={11} /> : <AlertTriangle size={11} />}
                {stats.onPace ? 'On pace' : stats.averagePct < 80 ? 'Under-pacing' : 'Over-pacing'}
              </div>
            </div>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 11 }}>
            {breakdown.map((b, i) => {
              const pct = Math.min(140, Math.round(b.pacing_pct))
              const color = BUDGET_COLORS[i % BUDGET_COLORS.length]
              const warn = pct > 110 || pct < 70
              return (
                <div key={b.campaign_id}>
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      fontSize: 11.5,
                      marginBottom: 5,
                    }}
                  >
                    <span
                      style={{
                        color: '#e6edf3',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                        paddingRight: 10,
                      }}
                    >
                      {b.campaign_name}
                    </span>
                    <span
                      className="ma-mono"
                      style={{ color: warn ? '#f5c85d' : '#8b95a5' }}
                    >
                      {pct}%
                    </span>
                  </div>
                  <div className="ma-pacing-track">
                    <div
                      className="ma-pacing-fill"
                      style={{
                        width: `${Math.min(100, pct)}%`,
                        background: `linear-gradient(90deg, ${color}, ${color}99)`,
                      }}
                    />
                  </div>
                </div>
              )
            })}
          </div>
        </>
      )}
    </div>
  )
}
