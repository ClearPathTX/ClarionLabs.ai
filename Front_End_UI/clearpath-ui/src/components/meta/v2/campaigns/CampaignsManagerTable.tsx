import { Fragment, useEffect, useMemo, useState } from 'react'
import { ArrowRight, ChevronRight, Search } from 'lucide-react'
import {
  metaAdsApi,
  type CampaignPacingData,
  type MetaAdSet,
  type MetaCampaign,
} from '../../../../services/metaAdsApi'
import { useDrillState } from '../primitives'

type StatusFilter = 'all' | 'active' | 'paused' | 'issues'

interface Props {
  accountId?: string
  days: number
  /** Placement filter forwarded into every drill-down API call. */
  placement?: string
  /** Device filter forwarded into every drill-down API call. */
  device?: string
  refreshNonce?: number
  /** Selected campaign row for the deep-dive panel below (uncontrolled: we own it). */
  onSelectCampaign?: (campaign: MetaCampaign | null) => void
}

interface PacingBarProps {
  v: number
}

const PacingBar = ({ v }: PacingBarProps) => {
  const pct = Math.max(0, Math.min(140, Math.round(v)))
  const color =
    pct < 70 ? 'var(--crit)' : pct > 110 ? 'var(--warn)' : 'var(--ok)'
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
      <div
        style={{
          width: 52,
          height: 4,
          background: 'var(--surface-2)',
          border: '1px solid var(--hairline)',
          borderRadius: 2,
          overflow: 'hidden',
        }}
      >
        <div
          style={{
            width: `${Math.min(pct, 120)}%`,
            height: '100%',
            background: color,
          }}
        />
      </div>
      <span className="ma-mono" style={{ fontSize: 10.5, color, minWidth: 32 }}>
        {pct}%
      </span>
    </div>
  )
}

const fmtCurrency = (n: number): string =>
  n >= 10_000
    ? `$${(n / 1000).toFixed(1)}K`
    : `$${n.toLocaleString(undefined, { maximumFractionDigits: 0 })}`

const fmtCompact = (n: number): string =>
  n >= 1_000_000
    ? `${(n / 1_000_000).toFixed(2)}M`
    : n >= 10_000
      ? `${(n / 1000).toFixed(1)}K`
      : n.toLocaleString(undefined, { maximumFractionDigits: 0 })

const statusPillClass = (pacingPct: number | undefined, status: string): string => {
  if (status === 'PAUSED' || status === 'ARCHIVED') return 'ma-pill-mute'
  if (pacingPct === undefined) return 'ma-pill-ok'
  if (pacingPct < 50) return 'ma-pill-err'
  if (pacingPct < 70 || pacingPct > 120) return 'ma-pill-warn'
  return 'ma-pill-ok'
}

const statusLabel = (pacingPct: number | undefined, status: string): string => {
  if (status === 'PAUSED') return 'Paused'
  if (status === 'ARCHIVED') return 'Archived'
  if (pacingPct === undefined) return 'Active'
  if (pacingPct < 50) return 'Under-delivery'
  if (pacingPct < 70) return 'Underpacing'
  if (pacingPct > 120) return 'Overpacing'
  return 'Active'
}

const classify = (pacingPct: number | undefined, status: string): StatusFilter => {
  if (status === 'PAUSED' || status === 'ARCHIVED') return 'paused'
  if (pacingPct !== undefined && (pacingPct < 70 || pacingPct > 120)) return 'issues'
  return 'active'
}

/**
 * Two-level cascade: campaign → ad-set.
 *
 * Click a campaign chevron to expand its ad sets in place. Click an
 * ad-set row to leave the Campaigns tab and continue drilling on the
 * Ad Sets tab (which knows how to expand the ad-set into its ads,
 * shows fatigue/freq context, etc). This avoids a 3-level nested
 * table and keeps each tab the home for its own kind.
 *
 * Expand state lives in the URL (`?expanded_campaigns=id1,id2`) so
 * refresh + share preserve the user's drill context.
 */
export const CampaignsManagerTable = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
  onSelectCampaign,
}: Props) => {
  const drill = useDrillState()
  const focusedId = drill.focus.campaign

  const [campaigns, setCampaigns] = useState<MetaCampaign[]>([])
  const [pacing, setPacing] = useState<CampaignPacingData[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState<StatusFilter>('all')

  const [adsetsByCampaign, setAdsetsByCampaign] = useState<Record<string, MetaAdSet[]>>({})
  const [adsetLoading, setAdsetLoading] = useState<Set<string>>(new Set())

  // Build the options object once per render so child fetches stay consistent.
  const drillOpts = useMemo(
    () => ({
      account_id: accountId || undefined,
      days,
      placement: placement && placement !== 'all' ? placement : undefined,
      device: device && device !== 'all' ? device : undefined,
    }),
    [accountId, days, placement, device],
  )

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    setAdsetsByCampaign({})
    Promise.all([
      metaAdsApi.getCampaigns({
        account_id: accountId || undefined,
        days,
        placement: drillOpts.placement,
        device: drillOpts.device,
      }),
      metaAdsApi.getPacingData(accountId || undefined),
    ])
      .then(([c, p]) => {
        if (cancelled) return
        const sorted = c.slice().sort((a, b) => b.spend - a.spend)
        setCampaigns(sorted)
        setPacing(p)
        // Auto-select the top spender for the deep-dive panel below if
        // nothing is focused via URL.
        if (sorted.length > 0 && !focusedId) {
          drill.focusOn('campaign', sorted[0].campaign_id)
          onSelectCampaign?.(sorted[0])
        } else if (focusedId) {
          // Re-emit the focused campaign so the parent's deep-dive panel
          // gets the right MetaCampaign object after a refresh / direct nav.
          const match = sorted.find(c => c.campaign_id === focusedId)
          if (match) onSelectCampaign?.(match)
        }
      })
      .catch(err => {
        if (cancelled) return
        console.error('Campaigns manager load failed', err)
        setError('Could not load campaigns')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [accountId, days, placement, device, refreshNonce])

  // When `focus_campaign` arrives via URL (e.g. user clicked a row on the
  // Overview tab), scroll the row into view + highlight it once campaigns
  // have loaded.
  useEffect(() => {
    if (!focusedId || loading || campaigns.length === 0) return
    const el = document.querySelector<HTMLTableRowElement>(
      `tr[data-campaign-id="${focusedId}"]`,
    )
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }, [focusedId, loading, campaigns.length])

  const pacingById = useMemo(() => {
    const m = new Map<string, CampaignPacingData>()
    pacing.forEach(p => m.set(p.campaign_id, p))
    return m
  }, [pacing])

  const enriched = useMemo(
    () =>
      campaigns.map(c => {
        const p = pacingById.get(c.campaign_id)
        const pPct = p?.pacing_pct
        return {
          campaign: c,
          pacingPct: pPct,
          pacingRow: p,
          tier: classify(pPct, c.status),
        }
      }),
    [campaigns, pacingById],
  )

  const counts = useMemo(
    () => ({
      all: enriched.length,
      active: enriched.filter(e => e.tier === 'active').length,
      issues: enriched.filter(e => e.tier === 'issues').length,
      paused: enriched.filter(e => e.tier === 'paused').length,
    }),
    [enriched],
  )

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    return enriched.filter(e => {
      if (filter !== 'all' && e.tier !== filter) return false
      if (q && !e.campaign.campaign_name.toLowerCase().includes(q)) return false
      return true
    })
  }, [enriched, filter, query])

  const focus = (c: MetaCampaign): void => {
    drill.focusOn('campaign', c.campaign_id)
    onSelectCampaign?.(c)
    requestAnimationFrame(() => {
      const el = document.getElementById('meta-campaign-deep-dive')
      if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' })
    })
  }

  const toggleCampaignExpand = (campaignId: string): void => {
    const wasOpen = drill.isExpanded('campaigns', campaignId)
    drill.toggleExpand('campaigns', campaignId)
    // Lazy-load ad sets on first expand. Cached afterwards.
    if (!wasOpen && !adsetsByCampaign[campaignId]) {
      setAdsetLoading(prev => {
        const ns = new Set(prev)
        ns.add(campaignId)
        return ns
      })
      metaAdsApi
        .getAdSetsForCampaign(campaignId, drillOpts)
        .then(rows => {
          setAdsetsByCampaign(prev => ({ ...prev, [campaignId]: rows }))
        })
        .catch(err => {
          console.error('Drill-down ad-sets load failed', err)
          setAdsetsByCampaign(prev => ({ ...prev, [campaignId]: [] }))
        })
        .finally(() => {
          setAdsetLoading(prev => {
            const ns = new Set(prev)
            ns.delete(campaignId)
            return ns
          })
        })
    }
  }

  const goToAdSet = (adsetId: string): void => {
    // Hand off to the Ad Sets tab — that's the home for ad-set-level work
    // (fatigue, frequency, learning, ad-level cascade). Avoids a 3-deep
    // nested table here.
    drill.focusOn('adset', adsetId, { switchTab: 'ad-sets' })
  }

  return (
    <div className="ma-panel" style={{ padding: 0, overflow: 'hidden' }}>
      <div className="ma-toolbar">
        <div className="ma-search">
          <Search size={12} />
          <input
            placeholder="Search campaigns…"
            value={query}
            onChange={e => setQuery(e.target.value)}
          />
        </div>
        <div style={{ display: 'flex', gap: 6 }}>
          {(
            [
              ['all', 'All', counts.all],
              ['active', 'Active', counts.active],
              ['issues', 'Issues', counts.issues],
              ['paused', 'Paused', counts.paused],
            ] as const
          ).map(([v, l, n]) => (
            <button
              key={v}
              type="button"
              className={`ma-chipbtn ${filter === v ? 'on' : ''}`}
              onClick={() => setFilter(v)}
            >
              {l}{' '}
              <span style={{ opacity: 0.6, fontFamily: "'JetBrains Mono', monospace" }}>
                {n}
              </span>
            </button>
          ))}
        </div>
        <div style={{ flex: 1 }} />
      </div>

      {loading && (
        <div style={{ padding: 24, color: 'var(--ink-mute)', fontSize: 13 }}>Loading…</div>
      )}
      {error && !loading && (
        <div style={{ padding: 24, color: 'var(--crit)', fontSize: 13 }}>{error}</div>
      )}
      {!loading && !error && filtered.length === 0 && (
        <div style={{ padding: 24, color: 'var(--ink-mute)', fontSize: 13 }}>
          {query || filter !== 'all'
            ? 'No campaigns match the current filters.'
            : 'No campaigns for this window.'}
        </div>
      )}

      {!loading && !error && filtered.length > 0 && (
        <table className="ma-table">
          <thead>
            <tr>
              <th style={{ width: 28, paddingRight: 0 }} aria-label="Expand" />
              <th>Campaign</th>
              <th className="r">Spend · Pacing</th>
              <th className="r">Delivery</th>
              <th className="r">CTR</th>
              <th className="r">Leads</th>
              <th className="r">CPL</th>
              <th style={{ width: 28 }} aria-label="Drill" />
            </tr>
          </thead>
          <tbody>
            {filtered.map(({ campaign: c, pacingPct, pacingRow }) => {
              const isFocused = focusedId === c.campaign_id
              const isOpen = drill.isExpanded('campaigns', c.campaign_id)
              const childAdsets = adsetsByCampaign[c.campaign_id] ?? []
              const adsetsLoadingNow = adsetLoading.has(c.campaign_id)
              const TOTAL_COLS = 8
              return (
                <Fragment key={c.campaign_id}>
                  <tr
                    data-campaign-id={c.campaign_id}
                    style={{
                      background: isFocused ? 'var(--accent-soft)' : undefined,
                      cursor: 'pointer',
                    }}
                    onClick={() => focus(c)}
                    title="Click row to focus the deep-dive · click chevron to expand ad sets"
                  >
                    <td
                      onClick={e => {
                        e.stopPropagation()
                        toggleCampaignExpand(c.campaign_id)
                      }}
                      style={{ paddingRight: 0 }}
                    >
                      <button
                        type="button"
                        className="ma-iconbtn"
                        title={isOpen ? 'Collapse ad sets' : 'Expand ad sets'}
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
                    <td>
                      <div className="ma-table-row-primary">
                        <span
                          style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: 8,
                            flexWrap: 'wrap',
                          }}
                        >
                          <span
                            className={`ma-pill ${statusPillClass(pacingPct, c.status)}`}
                            style={{ padding: '2px 7px' }}
                          >
                            <span className="ma-chip-dot" />
                            {statusLabel(pacingPct, c.status)}
                          </span>
                          <span>{c.campaign_name}</span>
                        </span>
                        {pacingRow && (
                          <span className="ma-table-row-secondary">
                            {pacingRow.budget_type === 'none'
                              ? 'No budget set'
                              : `${fmtCurrency(pacingRow.budget_amount)} ${pacingRow.budget_type}`}
                            {' · '}
                            {pacingRow.data_label}
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="r">
                      <div
                        style={{
                          display: 'flex',
                          flexDirection: 'column',
                          alignItems: 'flex-end',
                          gap: 3,
                        }}
                      >
                        <span
                          className="ma-mono"
                          style={{ color: 'var(--ink)', fontWeight: 600 }}
                        >
                          {fmtCurrency(c.spend)}
                        </span>
                        {pacingPct !== undefined && <PacingBar v={pacingPct} />}
                      </div>
                    </td>
                    <td className="r ma-mono" style={{ color: 'var(--ink-soft)', fontSize: 12 }}>
                      {fmtCompact(c.impressions)}
                      <br />
                      <span style={{ fontSize: 10, color: 'var(--ink-mute)' }}>
                        {fmtCompact(c.clicks)} clicks
                      </span>
                    </td>
                    <td className="r ma-mono" style={{ color: 'var(--ink-soft)' }}>
                      {c.ctr.toFixed(2)}%
                    </td>
                    <td
                      className="r ma-mono"
                      style={{ color: 'var(--ink)', fontWeight: 600 }}
                    >
                      {c.leads || '—'}
                    </td>
                    <td
                      className="r ma-mono"
                      style={{
                        color:
                          c.cpl === 0
                            ? 'var(--ink-mute)'
                            : c.cpl > 120
                              ? 'var(--crit)'
                              : 'var(--accent)',
                        fontWeight: 600,
                      }}
                    >
                      {c.cpl ? fmtCurrency(c.cpl) : '—'}
                    </td>
                    <td className="r" style={{ paddingLeft: 0 }}>
                      <ChevronRight
                        size={14}
                        style={{
                          color: isFocused ? 'var(--accent)' : 'var(--ink-mute)',
                          transition: 'color 120ms ease-out',
                        }}
                      />
                    </td>
                  </tr>

                  {/* Ad-set children (single level — clicking an ad-set
                      navigates to the Ad Sets tab where the ad-level cascade
                      lives). */}
                  {isOpen && adsetsLoadingNow && (
                    <tr key={`${c.campaign_id}-loading`}>
                      <td
                        colSpan={TOTAL_COLS}
                        style={{
                          padding: '10px 14px 10px 56px',
                          color: 'var(--ink-mute)',
                          fontSize: 12,
                          background: 'var(--surface-2)',
                        }}
                      >
                        Loading ad sets…
                      </td>
                    </tr>
                  )}
                  {isOpen && !adsetsLoadingNow && childAdsets.length === 0 && (
                    <tr key={`${c.campaign_id}-empty`}>
                      <td
                        colSpan={TOTAL_COLS}
                        style={{
                          padding: '10px 14px 10px 56px',
                          color: 'var(--ink-mute)',
                          fontSize: 12,
                          background: 'var(--surface-2)',
                        }}
                      >
                        No ad sets in this window.
                      </td>
                    </tr>
                  )}
                  {isOpen &&
                    !adsetsLoadingNow &&
                    childAdsets.map(as => (
                      <tr
                        key={`as-${as.adset_id}`}
                        onClick={() => goToAdSet(as.adset_id)}
                        style={{
                          background: 'var(--surface-2)',
                          cursor: 'pointer',
                        }}
                        title="Click to drill into this ad set on the Ad Sets tab"
                      >
                        <td style={{ paddingLeft: 28, paddingRight: 0 }} />
                        <td>
                          <div
                            style={{
                              display: 'flex',
                              flexDirection: 'column',
                              paddingLeft: 8,
                            }}
                          >
                            <span
                              style={{
                                color: 'var(--ink-soft)',
                                fontSize: 12.5,
                                fontWeight: 500,
                              }}
                            >
                              {as.adset_name}
                            </span>
                            <span style={{ color: 'var(--ink-mute)', fontSize: 10.5 }}>
                              Ad set · click to view ads
                            </span>
                          </div>
                        </td>
                        <td className="r ma-mono" style={{ color: 'var(--ink-soft)' }}>
                          {fmtCurrency(as.spend)}
                        </td>
                        <td
                          className="r ma-mono"
                          style={{ color: 'var(--ink-soft)', fontSize: 12 }}
                        >
                          {fmtCompact(as.impressions)}
                        </td>
                        <td className="r ma-mono" style={{ color: 'var(--ink-soft)' }}>
                          {as.ctr.toFixed(2)}%
                        </td>
                        <td className="r ma-mono" style={{ color: 'var(--ink-soft)' }}>
                          {as.leads || '—'}
                        </td>
                        <td
                          className="r ma-mono"
                          style={{
                            color: as.cpl > 0 ? 'var(--accent)' : 'var(--ink-mute)',
                          }}
                        >
                          {as.cpl ? fmtCurrency(as.cpl) : '—'}
                        </td>
                        <td className="r" style={{ paddingLeft: 0 }}>
                          <ArrowRight size={12} style={{ color: 'var(--ink-mute)' }} />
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
