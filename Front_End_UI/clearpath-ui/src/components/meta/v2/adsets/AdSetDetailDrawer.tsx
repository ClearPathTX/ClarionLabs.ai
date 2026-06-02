import { useEffect, useMemo, useState } from 'react'
import { ArrowRight, Clock } from 'lucide-react'
import { MADrawer, MASpark, useDrillState } from '../primitives'
import {
  metaDashboardV2Api,
  type AdSetRow,
  type BudgetPacingRow,
} from '../../../../services/metaDashboardV2Api'
import { metaAdsApi, type MetaAd } from '../../../../services/metaAdsApi'
import { type MetaScope, scopeWindowLabel } from '../scope'

/**
 * Ad-set detail drawer (86e17zmb2).
 *
 * Reads `?drill=adset:<id>` from useDrillState. Coexists with the
 * cross-tab navigation pattern (`?focus_adset=… switchTab=ad-sets`):
 * the drawer is a peek; cross-tab nav is the deep dive. Click the
 * "Open in Ad Sets tab" footer link to convert a peek into a deep dive.
 */
interface Props {
  scope: MetaScope
  refreshNonce?: number
}

const fmtCompact = (n: number): string =>
  n >= 1_000_000
    ? `${(n / 1_000_000).toFixed(1)}M`
    : n >= 10_000
      ? `${(n / 1000).toFixed(0)}K`
      : n.toLocaleString(undefined, { maximumFractionDigits: 0 })

const fmtCurrency = (n: number): string =>
  n >= 10_000
    ? `$${(n / 1000).toFixed(1)}K`
    : `$${n.toLocaleString(undefined, { maximumFractionDigits: 0 })}`

const fmtBudget = (cents: number, perDay: boolean): string => {
  const dollars = cents / 100
  return perDay ? `${fmtCurrency(dollars)}/day` : `${fmtCurrency(dollars)} lifetime`
}

const PACING_COLOR: Record<string, string> = {
  ok: 'var(--ok)',
  warn: 'var(--warn)',
  crit: 'var(--crit)',
  na: 'var(--ink-mute)',
}

const Stat = ({
  label,
  value,
  color,
}: {
  label: string
  value: string
  color?: string
}) => (
  <div>
    <div
      style={{
        fontSize: 10.5,
        letterSpacing: '0.12em',
        textTransform: 'uppercase',
        color: 'var(--ink-mute)',
        fontWeight: 600,
      }}
    >
      {label}
    </div>
    <div
      style={{
        fontFamily: 'var(--f-mono)',
        fontSize: 22,
        color: color ?? 'var(--ink)',
        fontWeight: 600,
        marginTop: 4,
      }}
    >
      {value}
    </div>
  </div>
)

export const AdSetDetailDrawer = ({ scope, refreshNonce }: Props) => {
  const drill = useDrillState()
  const target = drill.drawer
  const open = !!target && target.kind === 'adset'

  const [row, setRow] = useState<AdSetRow | null>(null)
  const [pacing, setPacing] = useState<BudgetPacingRow | null>(null)
  const [topAds, setTopAds] = useState<MetaAd[]>([])
  const [loading, setLoading] = useState(false)

  const opts = useMemo(() => ({ ...scope }), [scope])

  useEffect(() => {
    if (!open || !target || target.kind !== 'adset') return
    let cancelled = false
    setLoading(true)
    setRow(null)
    setPacing(null)
    setTopAds([])

    Promise.allSettled([
      metaDashboardV2Api.getAdSets({ ...opts, limit: 500 }),
      metaDashboardV2Api.getAdSetBudgetPacing({ ...opts, limit: 40 }),
      metaAdsApi.getAdsForAdSet(target.id, opts),
    ])
      .then(results => {
        if (cancelled) return
        if (results[0].status === 'fulfilled') {
          setRow(results[0].value.find(r => r.adset_id === target.id) ?? null)
        }
        if (results[1].status === 'fulfilled') {
          setPacing(results[1].value.find(r => r.adset_id === target.id) ?? null)
        }
        if (results[2].status === 'fulfilled') {
          // Top 3 by leads, then spend.
          const sorted = [...results[2].value].sort(
            (a, b) => b.leads - a.leads || b.spend - a.spend,
          )
          setTopAds(sorted.slice(0, 3))
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [open, target, opts, refreshNonce])

  if (!open || !target || target.kind !== 'adset') return null

  const title = row?.adset_name ?? `Ad Set ${target.id}`
  const windowLabel = scopeWindowLabel(scope)
  const subtitle =
    row?.campaign_name != null
      ? `${row.campaign_name} · ${windowLabel}`
      : windowLabel

  const budgetCents = row?.daily_budget ?? row?.lifetime_budget ?? 0
  const isDaily = !!row?.daily_budget
  const pacingPct = row?.pacing_pct ?? null
  const pacingStatus = row?.pacing_status ?? 'na'
  const pacingColor = PACING_COLOR[pacingStatus]
  const runway = row?.lifetime_runway_days ?? null
  const avgDaily = pacing?.avg_daily_spend ?? 0
  const isAbo = row?.budget_level === 'adset'

  return (
    <MADrawer open={open} onClose={() => drill.closeDrawer()} title={title} subtitle={subtitle}>
      {loading && (
        <div style={{ color: 'var(--ink-mute)', fontSize: 13 }}>Loading detail…</div>
      )}

      {!loading && row && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
          {/* Header pills */}
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <span className="ma-pill" style={{ fontSize: 11 }}>
              {row.learning_label === 'done'
                ? 'Active'
                : row.learning_label === 'active'
                  ? 'Learning'
                  : row.learning_label === 'limited'
                    ? 'Limited'
                    : 'Paused'}
            </span>
            {isAbo ? (
              <span
                className="ma-pill"
                style={{ fontSize: 11, color: 'var(--accent)', borderColor: 'var(--accent-line)' }}
              >
                ABO budget
              </span>
            ) : row.budget_level === 'campaign' ? (
              <span className="ma-pill" style={{ fontSize: 11, color: 'var(--ink-mute)' }}>
                CBO (campaign-level)
              </span>
            ) : null}
          </div>

          {/* Budget block */}
          {isAbo && budgetCents > 0 ? (
            <div
              style={{
                padding: 16,
                background: 'var(--surface-2)',
                border: '1px solid var(--hairline)',
                borderRadius: 'var(--r-md)',
                display: 'flex',
                flexDirection: 'column',
                gap: 14,
              }}
            >
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 18 }}>
                <Stat
                  label={isDaily ? 'Daily budget' : 'Lifetime budget'}
                  value={fmtBudget(budgetCents, isDaily)}
                />
                <Stat
                  label="Pacing"
                  value={pacingPct !== null ? `${Math.round(pacingPct)}%` : '—'}
                  color={pacingColor}
                />
              </div>
              {pacingPct !== null && (
                <div
                  style={{
                    height: 6,
                    borderRadius: 3,
                    background: 'var(--surface-3)',
                    overflow: 'hidden',
                  }}
                >
                  <div
                    style={{
                      width: `${Math.min(150, Math.max(0, pacingPct))}%`,
                      height: '100%',
                      background: pacingColor,
                      transition: 'width 200ms ease-out',
                    }}
                  />
                </div>
              )}
              {runway !== null && (
                <div
                  style={{
                    display: 'flex',
                    gap: 8,
                    alignItems: 'flex-start',
                    fontSize: 12,
                    color: runway < 7 ? 'var(--crit)' : 'var(--ink-soft)',
                    lineHeight: 1.5,
                  }}
                >
                  <Clock size={13} style={{ flexShrink: 0, marginTop: 2 }} />
                  <span>
                    At current burn (~{fmtCurrency(avgDaily)}/day), this lifetime budget runs out in
                    <strong style={{ margin: '0 4px' }}>
                      {Math.max(0, Math.floor(runway))} day{runway < 1 || runway >= 2 ? 's' : ''}
                    </strong>
                    .
                    {runway < 3 ? ' Critical — refresh budget before campaigns pause.' : null}
                  </span>
                </div>
              )}
            </div>
          ) : row.budget_level === 'campaign' ? (
            <div
              style={{
                padding: 14,
                background: 'var(--surface-2)',
                border: '1px solid var(--hairline)',
                borderRadius: 'var(--r-md)',
                fontSize: 12,
                color: 'var(--ink-soft)',
                lineHeight: 1.5,
              }}
            >
              Budget set at the campaign level (Campaign Budget Optimization). View pacing on the
              parent campaign.
            </div>
          ) : null}

          {/* Window stats */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 18 }}>
            <Stat label="Spend" value={fmtCurrency(row.spend)} />
            <Stat
              label="CPL"
              value={row.cpl > 0 ? fmtCurrency(row.cpl) : '—'}
              color={row.cpl > 0 ? 'var(--accent)' : undefined}
            />
            <Stat label="Leads" value={fmtCompact(row.leads)} />
            <Stat label="CTR" value={`${row.ctr.toFixed(2)}%`} />
            <Stat label="Reach" value={fmtCompact(row.reach)} />
            <Stat label="Frequency" value={row.frequency.toFixed(1)} />
          </div>

          {/* Spend curve */}
          {pacing && pacing.spend_spark.length > 0 && (
            <div
              style={{
                padding: 14,
                background: 'var(--surface-2)',
                border: '1px solid var(--hairline)',
                borderRadius: 'var(--r-md)',
              }}
            >
              <div
                style={{
                  fontSize: 10.5,
                  letterSpacing: '0.12em',
                  textTransform: 'uppercase',
                  color: 'var(--ink-mute)',
                  fontWeight: 600,
                  marginBottom: 8,
                }}
              >
                Last 10 days · spend
              </div>
              <MASpark
                data={pacing.spend_spark}
                color="var(--accent)"
                fill
                width={420}
                height={48}
              />
            </div>
          )}

          {/* Top ads */}
          {topAds.length > 0 && (
            <div>
              <div
                style={{
                  fontSize: 10.5,
                  letterSpacing: '0.12em',
                  textTransform: 'uppercase',
                  color: 'var(--ink-mute)',
                  fontWeight: 600,
                  marginBottom: 8,
                }}
              >
                Top ads in this ad set
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                {topAds.map(ad => (
                  <div
                    key={ad.ad_id}
                    style={{
                      display: 'grid',
                      gridTemplateColumns: '36px 1fr auto auto',
                      alignItems: 'center',
                      gap: 12,
                      padding: 10,
                      background: 'var(--surface-2)',
                      border: '1px solid var(--hairline)',
                      borderRadius: 'var(--r-md)',
                    }}
                  >
                    {ad.thumbnail_url ? (
                      <img
                        src={ad.thumbnail_url}
                        alt=""
                        style={{
                          width: 36,
                          height: 36,
                          borderRadius: 6,
                          objectFit: 'cover',
                          border: '1px solid var(--hairline)',
                        }}
                      />
                    ) : (
                      <div
                        style={{
                          width: 36,
                          height: 36,
                          borderRadius: 6,
                          background: 'var(--surface-3)',
                        }}
                      />
                    )}
                    <span
                      title={ad.ad_name}
                      style={{
                        color: 'var(--ink)',
                        fontSize: 12,
                        whiteSpace: 'nowrap',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                      }}
                    >
                      {ad.ad_name}
                    </span>
                    <span
                      className="ma-mono"
                      style={{ fontSize: 12, color: 'var(--ink-soft)' }}
                    >
                      {ad.leads || '—'} leads
                    </span>
                    <span
                      className="ma-mono"
                      style={{
                        fontSize: 12,
                        color: ad.cpl > 0 ? 'var(--accent)' : 'var(--ink-mute)',
                      }}
                    >
                      {ad.cpl > 0 ? fmtCurrency(ad.cpl) : '—'}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Footer link */}
          <button
            type="button"
            onClick={() => {
              drill.closeDrawer()
              drill.focusOn('adset', target.id, { switchTab: 'ad-sets' })
            }}
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: 8,
              padding: 12,
              background: 'transparent',
              border: '1px solid var(--accent-line)',
              borderRadius: 'var(--r-md)',
              color: 'var(--accent)',
              fontSize: 13,
              fontWeight: 500,
              cursor: 'pointer',
              transition: 'background 120ms ease-out',
            }}
            onMouseEnter={e => {
              e.currentTarget.style.background = 'var(--accent-soft)'
            }}
            onMouseLeave={e => {
              e.currentTarget.style.background = 'transparent'
            }}
          >
            Open in Ad Sets tab
            <ArrowRight size={14} />
          </button>
        </div>
      )}

      {!loading && !row && (
        <div style={{ color: 'var(--ink-mute)', fontSize: 13 }}>
          No data for this ad set in the current window.
        </div>
      )}
    </MADrawer>
  )
}
