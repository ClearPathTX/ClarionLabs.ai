import { useEffect, useState } from 'react'
import { ArrowRight } from 'lucide-react'
import { MASpark, useDrillState } from '../primitives'
import {
  metaDashboardV2Api,
  type BudgetPacingRow,
} from '../../../../services/metaDashboardV2Api'

interface Props {
  accountId?: string
  days: number
  refreshNonce?: number
}

const RISK_COLOR: Record<BudgetPacingRow['risk'], string> = {
  critical: '#ff6b6b',
  warning: '#f5c85d',
  info: '#0080ff',
  ok: '#6B9D3E',
}

const RISK_LABEL: Record<BudgetPacingRow['risk'], string> = {
  critical: 'CRITICAL',
  warning: 'WARNING',
  info: 'INFO',
  ok: 'OK',
}

const fmtBudget = (cents: number, perDay: boolean): string => {
  const dollars = cents / 100
  const formatted =
    dollars >= 10_000
      ? `$${(dollars / 1000).toFixed(1)}K`
      : `$${dollars.toLocaleString(undefined, { maximumFractionDigits: 0 })}`
  return perDay ? `${formatted}/d` : formatted
}

export const BudgetPacingWatchlist = ({ accountId, days, refreshNonce }: Props) => {
  const drill = useDrillState()
  const [rows, setRows] = useState<BudgetPacingRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    metaDashboardV2Api
      .getAdSetBudgetPacing({
        account_id: accountId || undefined,
        days,
        limit: 8,
      })
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Budget-pacing watchlist load failed', err)
        setError('Could not load budget pacing watchlist')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, refreshNonce])

  // For CBO-only orgs the endpoint returns []. Hide the entire panel rather
  // than render an empty-state — there's nothing useful to say.
  if (loading) {
    return (
      <div className="ma-panel">
        <div style={{ padding: '24px 0', color: 'var(--ink-mute)', fontSize: 13 }}>
          Loading…
        </div>
      </div>
    )
  }
  if (error) {
    return (
      <div className="ma-panel">
        <div style={{ padding: '24px 0', color: '#ff8a8a', fontSize: 13 }}>{error}</div>
      </div>
    )
  }
  if (rows.length === 0) return null

  return (
    <div className="ma-panel">
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {rows.map(r => {
          const risk = RISK_COLOR[r.risk]
          const budgetCents = r.daily_budget ?? r.lifetime_budget ?? 0
          const isDaily = r.budget_type === 'daily'
          // Headline metric: pacing % for daily, runway for lifetime.
          const headlineNum =
            r.budget_type === 'lifetime' && r.lifetime_runway_days !== null
              ? `${Math.max(0, Math.floor(r.lifetime_runway_days))}d`
              : r.pacing_pct !== null
                ? `${Math.round(r.pacing_pct)}%`
                : '—'
          const headlineLabel =
            r.budget_type === 'lifetime' && r.lifetime_runway_days !== null
              ? 'Runway'
              : 'Pacing'
          return (
            <div
              key={r.adset_id}
              role="button"
              tabIndex={0}
              onClick={() => drill.openDrawer({ kind: 'adset', id: r.adset_id })}
              onKeyDown={e => {
                if (e.key === 'Enter' || e.key === ' ')
                  drill.openDrawer({ kind: 'adset', id: r.adset_id })
              }}
              title="Click to peek at this ad set's budget detail"
              style={{
                display: 'grid',
                gridTemplateColumns: '1.8fr 80px 1fr 80px auto',
                alignItems: 'center',
                gap: 14,
                padding: 12,
                background: 'var(--surface-2)',
                borderRadius: 10,
                border: '1px solid var(--hairline)',
                cursor: 'pointer',
                transition: 'background 120ms ease-out, border-color 120ms ease-out',
              }}
              onMouseEnter={e => {
                e.currentTarget.style.borderColor = 'var(--accent-line)'
              }}
              onMouseLeave={e => {
                e.currentTarget.style.borderColor = 'var(--hairline)'
              }}
            >
              <div>
                <div style={{ fontSize: 13, color: 'var(--ink)', fontWeight: 500 }}>
                  {r.adset_name}
                </div>
                <div style={{ fontSize: 10.5, color: 'var(--ink-mute)' }}>
                  {fmtBudget(budgetCents, isDaily)}
                  {r.campaign_name ? ` · ${r.campaign_name}` : ''}
                </div>
              </div>
              <div style={{ textAlign: 'center' }}>
                <div
                  className="ma-mono"
                  style={{
                    color: risk,
                    fontSize: 16,
                    fontWeight: 600,
                  }}
                >
                  {headlineNum}
                </div>
                <div
                  style={{
                    fontSize: 9,
                    color: 'var(--ink-mute)',
                    letterSpacing: '0.08em',
                    textTransform: 'uppercase',
                  }}
                >
                  {headlineLabel}
                </div>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <MASpark
                  data={r.spend_spark}
                  color={risk}
                  fill={false}
                  width={80}
                  height={22}
                />
                <span
                  className="ma-mono"
                  style={{ fontSize: 11.5, color: 'var(--ink-soft)' }}
                >
                  ${r.avg_daily_spend.toFixed(0)}/d
                </span>
              </div>
              <div
                className="ma-mono"
                style={{ textAlign: 'right', fontSize: 13, color: 'var(--ink)' }}
              >
                ${r.spend_window.toFixed(0)}
              </div>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                <span
                  className="ma-pill"
                  style={{
                    background: `${risk}22`,
                    color: risk,
                    borderColor: `${risk}66`,
                  }}
                >
                  {RISK_LABEL[r.risk]}
                </span>
                <button
                  type="button"
                  className="ma-iconbtn"
                  onClick={e => {
                    e.stopPropagation()
                    drill.focusOn('adset', r.adset_id, { switchTab: 'ad-sets' })
                  }}
                  title="Open in Ad Sets tab"
                  style={{
                    width: 22,
                    height: 22,
                    display: 'inline-flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    padding: 0,
                  }}
                >
                  <ArrowRight size={14} style={{ color: 'var(--ink-mute)' }} />
                </button>
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
