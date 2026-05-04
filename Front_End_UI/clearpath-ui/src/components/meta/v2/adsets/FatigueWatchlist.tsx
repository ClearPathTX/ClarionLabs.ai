import { useEffect, useState } from 'react'
import { ArrowRight } from 'lucide-react'
import { MASpark, useDrillState } from '../primitives'
import {
  metaDashboardV2Api,
  type FatigueRow,
} from '../../../../services/metaDashboardV2Api'

interface Props {
  accountId?: string
  days: number
  /** Placement filter — passed through to API calls when present. */
  placement?: string
  /** Device filter — passed through to API calls when present. */
  device?: string
  refreshNonce?: number
}

const RISK_COLOR: Record<FatigueRow['risk'], string> = {
  high: '#ff6b6b',
  med: '#f5c85d',
  low: '#6B9D3E',
}

export const FatigueWatchlist = ({ accountId, days, refreshNonce }: Props) => {
  const drill = useDrillState()
  const [rows, setRows] = useState<FatigueRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    metaDashboardV2Api
      .getAdSetFatigue({
        account_id: accountId || undefined,
        // fatigue needs 14 days to compare windows; if the user picked 7, upgrade.
        days: Math.max(14, days),
        limit: 6,
      })
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Fatigue watchlist load failed', err)
        setError('Could not load fatigue watchlist')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, refreshNonce])

  if (loading) {
    return (
      <div className="ma-panel">
        <div style={{ padding: '24px 0', color: 'var(--ink-mute)', fontSize: 13 }}>Loading…</div>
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
  if (rows.length === 0) {
    return (
      <div className="ma-panel">
        <div style={{ padding: '24px 0', color: 'var(--ink-mute)', fontSize: 13 }}>
          No ad sets flagged for fatigue. All frequencies healthy.
        </div>
      </div>
    )
  }

  return (
    <div className="ma-panel">
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {rows.map(r => {
          const risk = RISK_COLOR[r.risk]
          return (
            <div
              key={r.adset_id}
              role="button"
              tabIndex={0}
              onClick={() =>
                drill.focusOn('adset', r.adset_id, { switchTab: 'ad-sets' })
              }
              onKeyDown={e => {
                if (e.key === 'Enter' || e.key === ' ')
                  drill.focusOn('adset', r.adset_id, { switchTab: 'ad-sets' })
              }}
              title="Click to view this ad set's ads"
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
                  Running {r.days_running} day{r.days_running === 1 ? '' : 's'}
                  {r.campaign_name ? ` · ${r.campaign_name}` : ''}
                </div>
              </div>
              <div style={{ textAlign: 'center' }}>
                <div
                  className="ma-mono"
                  style={{
                    color:
                      r.frequency > 4
                        ? '#ff8a8a'
                        : r.frequency > 3
                          ? '#f5c85d'
                          : '#9ccc65',
                    fontSize: 16,
                    fontWeight: 600,
                  }}
                >
                  {r.frequency.toFixed(1)}
                </div>
                <div
                  style={{
                    fontSize: 9,
                    color: 'var(--ink-mute)',
                    letterSpacing: '0.08em',
                    textTransform: 'uppercase',
                  }}
                >
                  Frequency
                </div>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <MASpark
                  data={r.ctr_spark}
                  color={r.ctr_delta_pct < 0 ? '#ff6b6b' : '#9ccc65'}
                  fill={false}
                  width={80}
                  height={22}
                />
                <span
                  className="ma-mono"
                  style={{
                    fontSize: 11.5,
                    color: r.ctr_delta_pct < 0 ? '#ff8a8a' : '#9ccc65',
                  }}
                >
                  {r.ctr_delta_pct > 0 ? '+' : ''}
                  {r.ctr_delta_pct.toFixed(0)}% ctr
                </span>
              </div>
              <div
                className="ma-mono"
                style={{ textAlign: 'right', fontSize: 13, color: 'var(--ink)' }}
              >
                {r.cpl > 0 ? `$${r.cpl.toFixed(0)}` : '—'}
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
                  {r.risk.toUpperCase()}
                </span>
                <ArrowRight size={14} style={{ color: 'var(--ink-mute)' }} />
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
