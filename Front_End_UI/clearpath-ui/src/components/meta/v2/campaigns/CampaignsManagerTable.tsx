import { Fragment, useEffect, useMemo, useState } from 'react'
import {
  BarChart3,
  Check,
  ChevronRight,
  Copy,
  MoreHorizontal,
  Pause,
  Search,
  Wallet,
} from 'lucide-react'
import {
  metaAdsApi,
  type CampaignPacingData,
  type MetaAd,
  type MetaAdSet,
  type MetaCampaign,
} from '../../../../services/metaAdsApi'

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
  const color = pct < 70 ? '#ff6b6b' : pct > 110 ? '#f5c85d' : '#6B9D3E'
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
      <div
        style={{
          width: 52,
          height: 4,
          background: 'rgba(30,58,95,0.5)',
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

export const CampaignsManagerTable = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
  onSelectCampaign,
}: Props) => {
  const [campaigns, setCampaigns] = useState<MetaCampaign[]>([])
  const [pacing, setPacing] = useState<CampaignPacingData[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState<StatusFilter>('all')
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [focusedId, setFocusedId] = useState<string | null>(null)

  /**
   * Drill-down state. Keys are `${level}:${id}` so a campaign and an ad-set
   * with colliding numeric IDs never confuse each other.
   */
  const [expandedRows, setExpandedRows] = useState<Set<string>>(new Set())
  const [adsetsByCampaign, setAdsetsByCampaign] = useState<Record<string, MetaAdSet[]>>(
    {},
  )
  const [adsByAdset, setAdsByAdset] = useState<Record<string, MetaAd[]>>({})
  const [adsetLoading, setAdsetLoading] = useState<Set<string>>(new Set())
  const [adsLoading, setAdsLoading] = useState<Set<string>>(new Set())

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
    // Reset cascade state whenever the underlying account/window/filter changes
    // — stale ad-sets from a different account would be misleading.
    setExpandedRows(new Set())
    setAdsetsByCampaign({})
    setAdsByAdset({})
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
        // Auto-select the top spender for the deep-dive panel.
        if (sorted.length > 0 && !focusedId) {
          setFocusedId(sorted[0].campaign_id)
          onSelectCampaign?.(sorted[0])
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

  const filteredIds = useMemo(() => filtered.map(e => e.campaign.campaign_id), [filtered])
  const allSelected =
    filteredIds.length > 0 && filteredIds.every(id => selected.has(id))

  const toggleAll = () => {
    const next = new Set(selected)
    if (allSelected) {
      filteredIds.forEach(id => next.delete(id))
    } else {
      filteredIds.forEach(id => next.add(id))
    }
    setSelected(next)
  }
  const toggleOne = (id: string) => {
    const next = new Set(selected)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    setSelected(next)
  }

  const focus = (c: MetaCampaign) => {
    setFocusedId(c.campaign_id)
    onSelectCampaign?.(c)
  }

  // ---------- Drill-down helpers ----------

  const isExpanded = (level: 'campaign' | 'adset', id: string): boolean =>
    expandedRows.has(`${level}:${id}`)

  const toggleExpand = (level: 'campaign' | 'adset', id: string): void => {
    const key = `${level}:${id}`
    const next = new Set(expandedRows)
    if (next.has(key)) {
      next.delete(key)
    } else {
      next.add(key)
    }
    setExpandedRows(next)

    // Lazy-load child rows on first expand. Cache afterwards.
    if (!expandedRows.has(key)) {
      if (level === 'campaign' && !adsetsByCampaign[id]) {
        setAdsetLoading(prev => {
          const ns = new Set(prev)
          ns.add(id)
          return ns
        })
        metaAdsApi
          .getAdSetsForCampaign(id, drillOpts)
          .then(rows => {
            setAdsetsByCampaign(prev => ({ ...prev, [id]: rows }))
          })
          .catch(err => {
            console.error('Drill-down ad-sets load failed', err)
            setAdsetsByCampaign(prev => ({ ...prev, [id]: [] }))
          })
          .finally(() => {
            setAdsetLoading(prev => {
              const ns = new Set(prev)
              ns.delete(id)
              return ns
            })
          })
      }
      if (level === 'adset' && !adsByAdset[id]) {
        setAdsLoading(prev => {
          const ns = new Set(prev)
          ns.add(id)
          return ns
        })
        metaAdsApi
          .getAdsForAdSet(id, drillOpts)
          .then(rows => {
            setAdsByAdset(prev => ({ ...prev, [id]: rows }))
          })
          .catch(err => {
            console.error('Drill-down ads load failed', err)
            setAdsByAdset(prev => ({ ...prev, [id]: [] }))
          })
          .finally(() => {
            setAdsLoading(prev => {
              const ns = new Set(prev)
              ns.delete(id)
              return ns
            })
          })
      }
    }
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
        {selected.size > 0 && (
          <div
            style={{
              display: 'flex',
              gap: 6,
              padding: '4px 10px',
              background: 'rgba(0,230,230,0.08)',
              border: '1px solid rgba(0,230,230,0.3)',
              borderRadius: 10,
            }}
          >
            <span
              style={{
                color: '#00e6e6',
                fontSize: 11.5,
                fontWeight: 500,
                alignSelf: 'center',
              }}
            >
              {selected.size} selected
            </span>
            {/*
              Bulk-action buttons are visual-only for now: the backend has no
              mutation endpoints for campaign-level pause/duplicate/budget.
              Remove entirely when we're certain they won't be wired in Phase 8.
            */}
            <button className="ma-chipbtn" type="button" disabled>
              <Pause size={11} />
              Pause
            </button>
            <button className="ma-chipbtn" type="button" disabled>
              <Copy size={11} />
              Duplicate
            </button>
            <button className="ma-chipbtn" type="button" disabled>
              <Wallet size={11} />
              Adjust budget
            </button>
          </div>
        )}
      </div>

      {loading && (
        <div style={{ padding: 24, color: '#8b95a5', fontSize: 13 }}>Loading…</div>
      )}
      {error && !loading && (
        <div style={{ padding: 24, color: '#ff8a8a', fontSize: 13 }}>{error}</div>
      )}
      {!loading && !error && filtered.length === 0 && (
        <div style={{ padding: 24, color: '#8b95a5', fontSize: 13 }}>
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
              <th style={{ width: 36, paddingRight: 0 }}>
                <div
                  className={`ma-checkbox ${allSelected ? 'on' : ''}`}
                  onClick={toggleAll}
                  role="checkbox"
                  aria-checked={allSelected}
                  tabIndex={0}
                >
                  {allSelected && <Check size={10} />}
                </div>
              </th>
              <th>Campaign</th>
              <th className="r">Spend · Pacing</th>
              <th className="r">Delivery</th>
              <th className="r">CTR</th>
              <th className="r">Leads</th>
              <th className="r">CPL</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {filtered.map(({ campaign: c, pacingPct, pacingRow }) => {
              const isSelected = selected.has(c.campaign_id)
              const isFocused = focusedId === c.campaign_id
              const campOpen = isExpanded('campaign', c.campaign_id)
              const childAdsets = adsetsByCampaign[c.campaign_id] ?? []
              const adsetsLoadingNow = adsetLoading.has(c.campaign_id)
              const TOTAL_COLS = 9
              return (
                <Fragment key={c.campaign_id}>
                  <tr
                    style={{
                      background: isFocused ? 'rgba(0,230,230,0.05)' : undefined,
                      cursor: 'pointer',
                    }}
                    onClick={() => focus(c)}
                  >
                    <td
                      onClick={e => {
                        e.stopPropagation()
                        toggleExpand('campaign', c.campaign_id)
                      }}
                      style={{ paddingRight: 0 }}
                    >
                      <button
                        type="button"
                        className="ma-iconbtn"
                        title={campOpen ? 'Collapse ad sets' : 'Expand ad sets'}
                        aria-expanded={campOpen}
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
                            transform: campOpen ? 'rotate(90deg)' : 'rotate(0deg)',
                            transition: 'transform 140ms ease-out',
                          }}
                        />
                      </button>
                    </td>
                    <td onClick={e => e.stopPropagation()}>
                      <div
                        className={`ma-checkbox ${isSelected ? 'on' : ''}`}
                        onClick={() => toggleOne(c.campaign_id)}
                        role="checkbox"
                        aria-checked={isSelected}
                      >
                        {isSelected && <Check size={10} />}
                      </div>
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
                          style={{ color: '#fff', fontWeight: 600 }}
                        >
                          {fmtCurrency(c.spend)}
                        </span>
                        {pacingPct !== undefined && <PacingBar v={pacingPct} />}
                      </div>
                    </td>
                    <td className="r ma-mono" style={{ color: '#b8c1cc', fontSize: 12 }}>
                      {fmtCompact(c.impressions)}
                      <br />
                      <span style={{ fontSize: 10, opacity: 0.7 }}>
                        {fmtCompact(c.clicks)} clicks
                      </span>
                    </td>
                    <td className="r ma-mono" style={{ color: '#b8c1cc' }}>
                      {c.ctr.toFixed(2)}%
                    </td>
                    <td
                      className="r ma-mono"
                      style={{ color: '#fff', fontWeight: 600 }}
                    >
                      {c.leads || '—'}
                    </td>
                    <td
                      className="r ma-mono"
                      style={{
                        color:
                          c.cpl === 0 ? '#8b95a5' : c.cpl > 120 ? '#ff8a8a' : '#00e6e6',
                      }}
                    >
                      {c.cpl ? fmtCurrency(c.cpl) : '—'}
                    </td>
                    <td className="r" onClick={e => e.stopPropagation()}>
                      <div className="ma-row-actions">
                        <button
                          className="ma-iconbtn"
                          type="button"
                          title="Focus deep-dive"
                          onClick={() => focus(c)}
                        >
                          <BarChart3 size={12} />
                        </button>
                        <button
                          className="ma-iconbtn"
                          type="button"
                          title="More"
                          disabled
                        >
                          <MoreHorizontal size={12} />
                        </button>
                      </div>
                    </td>
                  </tr>

                  {/* Drill-down: ad-sets under this campaign */}
                  {campOpen && adsetsLoadingNow && (
                    <tr key={`${c.campaign_id}-loading`}>
                      <td
                        colSpan={TOTAL_COLS}
                        style={{
                          padding: '10px 14px 10px 56px',
                          color: '#8b95a5',
                          fontSize: 12,
                          background: 'var(--surface-2, rgba(30,58,95,0.18))',
                        }}
                      >
                        Loading ad sets…
                      </td>
                    </tr>
                  )}
                  {campOpen &&
                    !adsetsLoadingNow &&
                    childAdsets.length === 0 && (
                      <tr key={`${c.campaign_id}-empty`}>
                        <td
                          colSpan={TOTAL_COLS}
                          style={{
                            padding: '10px 14px 10px 56px',
                            color: '#8b95a5',
                            fontSize: 12,
                            background: 'var(--surface-2, rgba(30,58,95,0.18))',
                          }}
                        >
                          No ad sets in this window.
                        </td>
                      </tr>
                    )}
                  {campOpen &&
                    !adsetsLoadingNow &&
                    childAdsets.map(as => {
                      const adsOpen = isExpanded('adset', as.adset_id)
                      const childAds = adsByAdset[as.adset_id] ?? []
                      const adsLoadingNow = adsLoading.has(as.adset_id)
                      return (
                        <Fragment key={`as-${as.adset_id}`}>
                          <tr
                            style={{
                              background: 'var(--surface-2, rgba(30,58,95,0.18))',
                            }}
                          >
                            <td
                              onClick={e => {
                                e.stopPropagation()
                                toggleExpand('adset', as.adset_id)
                              }}
                              style={{ paddingLeft: 28, paddingRight: 0 }}
                            >
                              <button
                                type="button"
                                className="ma-iconbtn"
                                title={adsOpen ? 'Collapse ads' : 'Expand ads'}
                                aria-expanded={adsOpen}
                                style={{
                                  width: 20,
                                  height: 20,
                                  display: 'inline-flex',
                                  alignItems: 'center',
                                  justifyContent: 'center',
                                  padding: 0,
                                }}
                              >
                                <ChevronRight
                                  size={11}
                                  style={{
                                    transform: adsOpen
                                      ? 'rotate(90deg)'
                                      : 'rotate(0deg)',
                                    transition: 'transform 140ms ease-out',
                                  }}
                                />
                              </button>
                            </td>
                            <td />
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
                                    color: '#b8c1cc',
                                    fontSize: 12.5,
                                    fontWeight: 500,
                                  }}
                                >
                                  {as.adset_name}
                                </span>
                                <span
                                  style={{ color: '#8b95a5', fontSize: 10.5 }}
                                >
                                  Ad set
                                </span>
                              </div>
                            </td>
                            <td className="r ma-mono" style={{ color: '#b8c1cc' }}>
                              {fmtCurrency(as.spend)}
                            </td>
                            <td
                              className="r ma-mono"
                              style={{ color: '#b8c1cc', fontSize: 12 }}
                            >
                              {fmtCompact(as.impressions)}
                            </td>
                            <td className="r ma-mono" style={{ color: '#b8c1cc' }}>
                              {as.ctr.toFixed(2)}%
                            </td>
                            <td className="r ma-mono" style={{ color: '#b8c1cc' }}>
                              {as.leads || '—'}
                            </td>
                            <td
                              className="r ma-mono"
                              style={{
                                color: as.cpl === 0 ? '#8b95a5' : '#00e6e6',
                              }}
                            >
                              {as.cpl ? fmtCurrency(as.cpl) : '—'}
                            </td>
                            <td />
                          </tr>

                          {/* Drill-down: ads under this ad set */}
                          {adsOpen && adsLoadingNow && (
                            <tr key={`${as.adset_id}-loading`}>
                              <td
                                colSpan={TOTAL_COLS}
                                style={{
                                  padding: '8px 14px 8px 84px',
                                  color: '#8b95a5',
                                  fontSize: 12,
                                  background:
                                    'var(--surface-2, rgba(30,58,95,0.22))',
                                }}
                              >
                                Loading ads…
                              </td>
                            </tr>
                          )}
                          {adsOpen && !adsLoadingNow && childAds.length === 0 && (
                            <tr key={`${as.adset_id}-empty`}>
                              <td
                                colSpan={TOTAL_COLS}
                                style={{
                                  padding: '8px 14px 8px 84px',
                                  color: '#8b95a5',
                                  fontSize: 12,
                                  background:
                                    'var(--surface-2, rgba(30,58,95,0.22))',
                                }}
                              >
                                No ads matched this ad set in the selected
                                window.
                              </td>
                            </tr>
                          )}
                          {adsOpen &&
                            !adsLoadingNow &&
                            childAds.map(ad => (
                              <tr
                                key={`ad-${ad.ad_id}`}
                                style={{
                                  background:
                                    'var(--surface-2, rgba(30,58,95,0.22))',
                                }}
                              >
                                <td />
                                <td />
                                <td>
                                  <div
                                    style={{
                                      display: 'flex',
                                      alignItems: 'center',
                                      gap: 10,
                                      paddingLeft: 36,
                                    }}
                                  >
                                    {ad.thumbnail_url ? (
                                      <img
                                        src={ad.thumbnail_url}
                                        alt=""
                                        style={{
                                          width: 32,
                                          height: 32,
                                          borderRadius: 6,
                                          objectFit: 'cover',
                                          border:
                                            '1px solid var(--hairline, rgba(30,58,95,0.45))',
                                        }}
                                      />
                                    ) : (
                                      <div
                                        style={{
                                          width: 32,
                                          height: 32,
                                          borderRadius: 6,
                                          background:
                                            'linear-gradient(135deg,#1e3a5f,#0080ff)',
                                          opacity: 0.5,
                                        }}
                                      />
                                    )}
                                    <div
                                      style={{
                                        display: 'flex',
                                        flexDirection: 'column',
                                        minWidth: 0,
                                      }}
                                    >
                                      <span
                                        title={ad.ad_name}
                                        style={{
                                          color: '#b8c1cc',
                                          fontSize: 12,
                                          whiteSpace: 'nowrap',
                                          overflow: 'hidden',
                                          textOverflow: 'ellipsis',
                                          maxWidth: 320,
                                        }}
                                      >
                                        {ad.ad_name}
                                      </span>
                                      <span
                                        style={{ color: '#8b95a5', fontSize: 10 }}
                                      >
                                        Ad
                                      </span>
                                    </div>
                                  </div>
                                </td>
                                <td className="r ma-mono" style={{ color: '#b8c1cc' }}>
                                  {fmtCurrency(ad.spend)}
                                </td>
                                <td />
                                <td className="r ma-mono" style={{ color: '#b8c1cc' }}>
                                  {ad.ctr.toFixed(2)}%
                                </td>
                                <td className="r ma-mono" style={{ color: '#b8c1cc' }}>
                                  {ad.leads || '—'}
                                </td>
                                <td
                                  className="r ma-mono"
                                  style={{
                                    color: ad.cpl === 0 ? '#8b95a5' : '#00e6e6',
                                  }}
                                >
                                  {ad.cpl ? fmtCurrency(ad.cpl) : '—'}
                                </td>
                                <td />
                              </tr>
                            ))}
                        </Fragment>
                      )
                    })}
                </Fragment>
              )
            })}
          </tbody>
        </table>
      )}
    </div>
  )
}
