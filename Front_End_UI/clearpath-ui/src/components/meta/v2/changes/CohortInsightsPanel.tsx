/**
 * CohortInsightsPanel — per-event-type aggregated impact across the org's
 * history. Answers "what kinds of changes actually work in this org?"
 *
 * Sits on the Changes tab below the Sessions panel. Each row is one cohort
 * (event_type), with median CPL delta + win/regression ratio + sample size.
 * Click a row → ChangesTab filtered to that event type so the user can
 * drill into the individual events behind the aggregate.
 */
import { useEffect, useMemo, useState } from 'react'
import { Layers, ChevronRight, TrendingUp, TrendingDown } from 'lucide-react'
import {
  metaChangeEventsApi,
  type CohortStats,
} from '../../../../services/metaChangeEventsApi'
import type { MetaScope } from '../scope'

interface Props {
  scope: MetaScope
  refreshNonce?: number
  onSelectCohort?: (eventType: string) => void
}

function fmtPct(v: number | null | undefined): string {
  if (v == null) return '—'
  return `${v > 0 ? '+' : ''}${v.toFixed(1)}%`
}

const RatioBar = ({
  wins,
  regressions,
  noChange,
}: {
  wins: number
  regressions: number
  noChange: number
}) => {
  const total = wins + regressions + noChange
  if (total === 0) return null
  const w = (wins / total) * 100
  const r = (regressions / total) * 100
  const n = 100 - w - r
  return (
    <div
      style={{
        display: 'flex',
        width: 90,
        height: 6,
        borderRadius: 999,
        overflow: 'hidden',
        background: 'var(--surface-2)',
      }}
    >
      <div style={{ width: `${w}%`, background: '#15803d' }} title={`${wins} wins`} />
      <div style={{ width: `${n}%`, background: 'var(--color-text-muted, #6b7280)', opacity: 0.4 }} title={`${noChange} no-change`} />
      <div style={{ width: `${r}%`, background: '#b91c1c' }} title={`${regressions} regressions`} />
    </div>
  )
}

export const CohortInsightsPanel = ({ scope, refreshNonce, onSelectCohort }: Props) => {
  const [cohorts, setCohorts] = useState<CohortStats[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    metaChangeEventsApi
      .cohorts({
        days: Math.max(90, scope.days || 90),
        accountId: scope.account_id,
      })
      .then((r) => { if (!cancelled) setCohorts(r.cohorts) })
      .catch(() => {})
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [scope, refreshNonce])

  // Sort so the most actionable cohorts surface first: best-performing first,
  // then worst (those tell you what NOT to do). Tied on sample size.
  const sorted = useMemo(() => {
    const ranked = [...cohorts]
    ranked.sort((a, b) => {
      // Wins first, then by sample size as a tiebreaker.
      if (a.wins !== b.wins) return b.wins - a.wins
      return b.sample_size - a.sample_size
    })
    return ranked
  }, [cohorts])

  if (!loading && cohorts.length === 0) return null

  return (
    <div
      className="ma-card"
      style={{
        marginBottom: 16,
        background: 'var(--surface)',
        border: '1px solid var(--border, var(--surface-3))',
        borderRadius: 12,
        overflow: 'hidden',
      }}
    >
      <div
        style={{
          padding: '12px 16px',
          background: 'color-mix(in srgb, var(--mod-meta, #5b8def) 6%, transparent)',
          borderBottom: '1px solid var(--border, var(--surface-3))',
          display: 'flex',
          alignItems: 'baseline',
          gap: 10,
        }}
      >
        <h3 style={{ margin: 0, fontSize: 14, fontWeight: 700 }}>
          <Layers size={13} style={{ verticalAlign: 'middle', marginRight: 6, color: 'var(--mod-meta, #5b8def)' }} />
          What kinds of changes work
        </h3>
        <span style={{ fontSize: 11, color: 'var(--color-text-muted, #6b7280)' }}>
          Median impact by event type · last 90 days · {sorted.length} cohort{sorted.length === 1 ? '' : 's'}
        </span>
      </div>

      {loading && cohorts.length === 0 && (
        <div style={{ padding: 16, fontSize: 12, color: 'var(--color-text-muted, #6b7280)' }}>
          Loading…
        </div>
      )}

      <div>
        {sorted.slice(0, 8).map((c) => {
          const winRate = c.sample_size > 0 ? (c.wins / c.sample_size) * 100 : 0
          const cplTone =
            c.median_cpl_delta_pct == null
              ? 'flat'
              : c.median_cpl_delta_pct < 0
                ? 'up'    // CPL down is good
                : c.median_cpl_delta_pct > 0
                  ? 'down'
                  : 'flat'
          return (
            <button
              key={c.event_type}
              type="button"
              onClick={() => onSelectCohort?.(c.event_type)}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 12,
                padding: '12px 16px',
                background: 'var(--surface)',
                border: 'none',
                borderTop: '1px solid var(--border, var(--surface-3))',
                cursor: onSelectCohort ? 'pointer' : 'default',
                textAlign: 'left',
                width: '100%',
                transition: 'background 120ms',
              }}
              onMouseEnter={onSelectCohort ? (e) =>
                (e.currentTarget.style.background = 'var(--surface-2)') : undefined
              }
              onMouseLeave={onSelectCohort ? (e) =>
                (e.currentTarget.style.background = 'var(--surface)') : undefined
              }
            >
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--color-text, #111827)' }}>
                  {c.event_type.replace(/_/g, ' ')}
                </div>
                <div
                  style={{
                    fontSize: 11,
                    color: 'var(--color-text-muted, #6b7280)',
                    marginTop: 2,
                    display: 'flex',
                    gap: 8,
                    flexWrap: 'wrap',
                  }}
                >
                  <span style={{ fontVariantNumeric: 'tabular-nums' }}>
                    n = <strong style={{ color: 'var(--color-text, #374151)' }}>{c.sample_size}</strong>
                  </span>
                  <span>·</span>
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 3 }}>
                    <TrendingUp size={10} style={{ color: '#15803d' }} />
                    {c.wins} wins
                  </span>
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 3 }}>
                    <TrendingDown size={10} style={{ color: '#b91c1c' }} />
                    {c.regressions} regressions
                  </span>
                  {c.high_confidence_count > 0 && (
                    <>
                      <span>·</span>
                      <span style={{ color: 'var(--mod-meta, #5b8def)', fontWeight: 600 }}>
                        {c.high_confidence_count} high-conf
                      </span>
                    </>
                  )}
                </div>
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4, alignItems: 'flex-end' }}>
                <RatioBar wins={c.wins} regressions={c.regressions} noChange={c.no_change} />
                <span
                  style={{ fontSize: 10, color: 'var(--color-text-muted, #6b7280)', fontVariantNumeric: 'tabular-nums' }}
                >
                  {winRate.toFixed(0)}% win rate
                </span>
              </div>
              <div
                style={{
                  width: 90,
                  textAlign: 'right',
                  fontSize: 12,
                  fontWeight: 700,
                  fontVariantNumeric: 'tabular-nums',
                  color:
                    cplTone === 'up'
                      ? '#15803d'
                      : cplTone === 'down'
                        ? '#b91c1c'
                        : 'var(--color-text-muted, #6b7280)',
                }}
                title="Median CPL delta across the cohort"
              >
                {fmtPct(c.median_cpl_delta_pct)}
                <div
                  style={{
                    fontSize: 9,
                    fontWeight: 600,
                    textTransform: 'uppercase',
                    letterSpacing: 0.4,
                    color: 'var(--color-text-muted, #6b7280)',
                    marginTop: 1,
                  }}
                >
                  median CPL
                </div>
              </div>
              {onSelectCohort && (
                <ChevronRight size={14} style={{ color: 'var(--color-text-muted, #6b7280)' }} />
              )}
            </button>
          )
        })}
      </div>
    </div>
  )
}
