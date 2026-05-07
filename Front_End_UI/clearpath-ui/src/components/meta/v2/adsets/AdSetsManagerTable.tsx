import { Fragment, useEffect, useState } from 'react'
import { ChevronRight } from 'lucide-react'
import {
  metaDashboardV2Api,
  type AdSetRow,
  type LearningLabel,
} from '../../../../services/metaDashboardV2Api'
import { metaAdsApi, type MetaAd } from '../../../../services/metaAdsApi'
import { useDrillState } from '../primitives'

interface Props {
  accountId?: string
  days: number
  /** Placement filter — passed through to API calls when present. */
  placement?: string
  /** Device filter — passed through to API calls when present. */
  device?: string
  refreshNonce?: number
}

const LEARNING_PILL: Record<LearningLabel, { label: string; cls: string }> = {
  done: { label: 'Active', cls: 'ma-pill-ok' },
  active: { label: 'Learning', cls: 'ma-pill-info' },
  limited: { label: 'Limited', cls: 'ma-pill-warn' },
  paused: { label: 'Paused', cls: 'ma-pill-mute' },
}

const fmtCurrency = (n: number): string =>
  n >= 10_000
    ? `$${(n / 1000).toFixed(1)}K`
    : `$${n.toLocaleString(undefined, { maximumFractionDigits: 0 })}`

const fmtCompact = (n: number | null): string => {
  if (n === null || n === undefined) return '—'
  return n >= 1_000_000
    ? `${(n / 1_000_000).toFixed(1)}M`
    : n >= 10_000
      ? `${(n / 1000).toFixed(0)}K`
      : n.toLocaleString(undefined, { maximumFractionDigits: 0 })
}

const fmtBudget = (cents: number, perDay: boolean): string => {
  const dollars = cents / 100
  const formatted = dollars >= 10_000
    ? `$${(dollars / 1000).toFixed(1)}K`
    : `$${dollars.toLocaleString(undefined, { maximumFractionDigits: 0 })}`
  return perDay ? `${formatted}/d` : formatted
}

const PACING_COLOR: Record<string, string> = {
  ok: 'var(--ok)',
  warn: 'var(--warn)',
  crit: 'var(--crit)',
  na: 'var(--ink-mute)',
}

export const AdSetsManagerTable = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
}: Props) => {
  const drill = useDrillState()
  const focusedAdsetId = drill.focus.adset

  const [rows, setRows] = useState<AdSetRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // Per-ad-set lazy-loaded child ads. Expand state itself lives in the URL
  // via useDrillState so refresh + share preserve drill context.
  const [adsByAdset, setAdsByAdset] = useState<Record<string, MetaAd[]>>({})
  const [adsLoading, setAdsLoading] = useState<Set<string>>(new Set())

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    setAdsByAdset({})
    metaDashboardV2Api
      .getAdSets({ account_id: accountId || undefined, days, limit: 100 })
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Ad sets load failed', err)
        setError('Could not load ad sets')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, refreshNonce])

  // When an `?focus_adset=X` param arrives (cross-tab nav from Campaigns),
  // expand that row + scroll to it once the list has loaded.
  useEffect(() => {
    if (!focusedAdsetId || loading || rows.length === 0) return
    if (!drill.isExpanded('adsets', focusedAdsetId)) {
      // Auto-expand the focused row to surface its ads immediately.
      toggleExpand(focusedAdsetId)
    }
    const el = document.querySelector<HTMLTableRowElement>(
      `tr[data-adset-id="${focusedAdsetId}"]`,
    )
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusedAdsetId, loading, rows.length])

  const toggleExpand = (adsetId: string): void => {
    const wasOpen = drill.isExpanded('adsets', adsetId)
    drill.toggleExpand('adsets', adsetId)
    // Lazy-load on first expand. Cache after.
    if (!wasOpen && !adsByAdset[adsetId]) {
      setAdsLoading(prev => {
        const ns = new Set(prev)
        ns.add(adsetId)
        return ns
      })
      metaAdsApi
        .getAdsForAdSet(adsetId, {
          account_id: accountId || undefined,
          days,
          placement: placement && placement !== 'all' ? placement : undefined,
          device: device && device !== 'all' ? device : undefined,
        })
        .then(ads => {
          setAdsByAdset(prev => ({ ...prev, [adsetId]: ads }))
        })
        .catch(err => {
          console.error('Ad-set drill-down ads load failed', err)
          setAdsByAdset(prev => ({ ...prev, [adsetId]: [] }))
        })
        .finally(() => {
          setAdsLoading(prev => {
            const ns = new Set(prev)
            ns.delete(adsetId)
            return ns
          })
        })
    }
  }

  return (
    <div className="ma-panel" style={{ padding: 0, overflow: 'hidden' }}>
      {loading && (
        <div style={{ padding: 24, color: 'var(--ink-mute)', fontSize: 13 }}>Loading…</div>
      )}
      {error && !loading && (
        <div style={{ padding: 24, color: 'var(--crit)', fontSize: 13 }}>{error}</div>
      )}
      {!loading && !error && rows.length === 0 && (
        <div style={{ padding: 24, color: 'var(--ink-mute)', fontSize: 13 }}>
          No ad sets for this window.
        </div>
      )}

      {!loading && !error && rows.length > 0 && (
        <table className="ma-table">
          <thead>
            <tr>
              <th style={{ width: 28, paddingRight: 0 }} aria-label="Expand" />
              <th>Ad set</th>
              <th>Campaign</th>
              <th>Learning</th>
              <th className="r">Audience</th>
              <th className="r">Freq</th>
              <th className="r">Reach</th>
              <th className="r">Spend</th>
              <th className="r">Budget · Pacing</th>
              <th className="r">CTR</th>
              <th className="r">Leads</th>
              <th className="r">CPL</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(a => {
              const pill = LEARNING_PILL[a.learning_label]
              const freqColor =
                a.frequency > 4
                  ? 'var(--crit)'
                  : a.frequency > 3
                    ? 'var(--warn)'
                    : 'var(--ok)'
              const isOpen = drill.isExpanded('adsets', a.adset_id)
              const isFocused = focusedAdsetId === a.adset_id
              const childAds = adsByAdset[a.adset_id] ?? []
              const adsLoadingNow = adsLoading.has(a.adset_id)
              const TOTAL_COLS = 12

              // Budget cell content. ABO ad sets show amount + pacing bar;
              // CBO ad sets show a dimmed dash with explanatory tooltip.
              const isAbo = a.budget_level === 'adset'
              const dailyCents = a.daily_budget ?? 0
              const lifetimeCents = a.lifetime_budget ?? 0
              const budgetCents = dailyCents || lifetimeCents
              const isDaily = !!dailyCents
              const pacingPct = a.pacing_pct ?? null
              const pacingColor = PACING_COLOR[a.pacing_status ?? 'na']
              const runway = a.lifetime_runway_days ?? null
              return (
                <Fragment key={a.adset_id}>
                  <tr
                    data-adset-id={a.adset_id}
                    style={{
                      cursor: 'pointer',
                      background: isFocused ? 'var(--accent-soft)' : undefined,
                    }}
                    onClick={() => toggleExpand(a.adset_id)}
                    title="Click to drill into this ad set's ads"
                  >
                    <td style={{ paddingRight: 0 }}>
                      <button
                        type="button"
                        className="ma-iconbtn"
                        title={isOpen ? 'Collapse ads' : 'Expand ads'}
                        aria-expanded={isOpen}
                        style={{
                          width: 22,
                          height: 22,
                          display: 'inline-flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                          padding: 0,
                        }}
                      >
                        <ChevronRight
                          size={12}
                          style={{
                            transform: isOpen ? 'rotate(90deg)' : 'rotate(0deg)',
                            transition: 'transform 140ms ease-out',
                          }}
                        />
                      </button>
                    </td>
                    <td style={{ color: 'var(--ink)', fontWeight: 500 }}>
                      {a.adset_name}
                    </td>
                    <td style={{ color: 'var(--ink-soft)', fontSize: 12 }}>
                      {a.campaign_name ?? '—'}
                    </td>
                    <td>
                      <span className={`ma-pill ${pill.cls}`}>
                        <span className="ma-chip-dot" />
                        {pill.label}
                      </span>
                    </td>
                    <td className="r ma-mono" style={{ color: 'var(--ink-soft)' }}>
                      {fmtCompact(a.audience_size)}
                    </td>
                    <td
                      className="r ma-mono"
                      style={{ color: freqColor, fontWeight: 600 }}
                    >
                      {a.frequency > 0 ? a.frequency.toFixed(1) : '—'}
                    </td>
                    <td className="r ma-mono" style={{ color: 'var(--ink-soft)' }}>
                      {fmtCompact(a.reach)}
                    </td>
                    <td className="r ma-mono" style={{ color: 'var(--ink)', fontWeight: 600 }}>
                      {fmtCurrency(a.spend)}
                    </td>
                    <td
                      className="r"
                      style={{
                        cursor: isAbo ? 'pointer' : 'default',
                        verticalAlign: 'middle',
                      }}
                      title={
                        isAbo
                          ? 'Click to open ad-set detail drawer'
                          : a.budget_level === 'campaign'
                            ? 'Budget set at campaign level (CBO)'
                            : 'No budget configured'
                      }
                      onClick={e => {
                        if (!isAbo) return
                        e.stopPropagation()
                        drill.openDrawer({ kind: 'adset', id: a.adset_id })
                      }}
                    >
                      {isAbo && budgetCents > 0 ? (
                        <div
                          style={{
                            display: 'inline-flex',
                            flexDirection: 'column',
                            alignItems: 'flex-end',
                            gap: 3,
                            minWidth: 92,
                          }}
                        >
                          <span
                            className="ma-mono"
                            style={{ color: 'var(--ink)', fontSize: 12, fontWeight: 600 }}
                          >
                            {fmtBudget(budgetCents, isDaily)}
                            {runway !== null && runway < 7 && (
                              <span
                                style={{ color: 'var(--crit)', marginLeft: 4, fontSize: 11 }}
                              >
                                ⚠ {Math.max(0, Math.floor(runway))}d
                              </span>
                            )}
                          </span>
                          {pacingPct !== null ? (
                            <div
                              style={{
                                display: 'flex',
                                alignItems: 'center',
                                gap: 6,
                                width: '100%',
                              }}
                            >
                              <div
                                style={{
                                  flex: 1,
                                  height: 4,
                                  borderRadius: 2,
                                  background: 'var(--surface-3)',
                                  overflow: 'hidden',
                                  minWidth: 40,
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
                              <span
                                className="ma-mono"
                                style={{ color: pacingColor, fontSize: 11, fontWeight: 600 }}
                              >
                                {Math.round(pacingPct)}%
                              </span>
                            </div>
                          ) : (
                            <span style={{ color: 'var(--ink-mute)', fontSize: 11 }}>
                              No spend
                            </span>
                          )}
                        </div>
                      ) : (
                        <span
                          className="ma-mono"
                          style={{ color: 'var(--ink-mute)', fontSize: 12 }}
                        >
                          —
                        </span>
                      )}
                    </td>
                    <td className="r ma-mono" style={{ color: 'var(--ink-soft)' }}>
                      {a.ctr.toFixed(2)}%
                    </td>
                    <td
                      className="r ma-mono"
                      style={{ color: 'var(--ink)', fontWeight: 600 }}
                    >
                      {a.leads || '—'}
                    </td>
                    <td
                      className="r ma-mono"
                      style={{
                        color: a.cpl > 0 ? 'var(--accent)' : 'var(--ink-mute)',
                        fontWeight: 600,
                      }}
                    >
                      {a.cpl > 0 ? fmtCurrency(a.cpl) : '—'}
                    </td>
                  </tr>

                  {isOpen && adsLoadingNow && (
                    <tr>
                      <td
                        colSpan={TOTAL_COLS}
                        style={{
                          padding: '10px 14px 10px 56px',
                          color: 'var(--ink-mute)',
                          fontSize: 12,
                          background: 'var(--surface-2)',
                        }}
                      >
                        Loading ads…
                      </td>
                    </tr>
                  )}
                  {isOpen && !adsLoadingNow && childAds.length === 0 && (
                    <tr>
                      <td
                        colSpan={TOTAL_COLS}
                        style={{
                          padding: '10px 14px 10px 56px',
                          color: 'var(--ink-mute)',
                          fontSize: 12,
                          background: 'var(--surface-2)',
                        }}
                      >
                        No ads matched this ad set in the selected window.
                      </td>
                    </tr>
                  )}
                  {isOpen &&
                    !adsLoadingNow &&
                    childAds.map(ad => (
                      <tr
                        key={`ad-${ad.ad_id}`}
                        style={{ background: 'var(--surface-2)' }}
                      >
                        <td />
                        <td>
                          <div
                            style={{
                              display: 'flex',
                              alignItems: 'center',
                              gap: 10,
                              paddingLeft: 18,
                            }}
                          >
                            {ad.thumbnail_url ? (
                              <img
                                src={ad.thumbnail_url}
                                alt=""
                                style={{
                                  width: 28,
                                  height: 28,
                                  borderRadius: 5,
                                  objectFit: 'cover',
                                  border: '1px solid var(--hairline)',
                                }}
                              />
                            ) : (
                              <div
                                style={{
                                  width: 28,
                                  height: 28,
                                  borderRadius: 5,
                                  background: 'var(--surface-3)',
                                }}
                              />
                            )}
                            <span
                              title={ad.ad_name}
                              style={{
                                color: 'var(--ink-soft)',
                                fontSize: 12,
                                whiteSpace: 'nowrap',
                                overflow: 'hidden',
                                textOverflow: 'ellipsis',
                                maxWidth: 220,
                              }}
                            >
                              {ad.ad_name}
                            </span>
                          </div>
                        </td>
                        <td colSpan={5} />
                        <td className="r ma-mono" style={{ color: 'var(--ink-soft)' }}>
                          {fmtCurrency(ad.spend)}
                        </td>
                        <td />
                        <td className="r ma-mono" style={{ color: 'var(--ink-soft)' }}>
                          {ad.ctr.toFixed(2)}%
                        </td>
                        <td className="r ma-mono" style={{ color: 'var(--ink-soft)' }}>
                          {ad.leads || '—'}
                        </td>
                        <td
                          className="r ma-mono"
                          style={{
                            color: ad.cpl > 0 ? 'var(--accent)' : 'var(--ink-mute)',
                          }}
                        >
                          {ad.cpl > 0 ? fmtCurrency(ad.cpl) : '—'}
                        </td>
                      </tr>
                    ))}
                </Fragment>
              )
            })}
          </tbody>
        </table>
      )}
    </div>
  )
}
