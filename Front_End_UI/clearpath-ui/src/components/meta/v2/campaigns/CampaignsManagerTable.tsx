import { useEffect, useMemo, useState } from 'react'
import {
  BarChart3,
  Check,
  Copy,
  MoreHorizontal,
  Pause,
  Search,
  Wallet,
} from 'lucide-react'
import {
  metaAdsApi,
  type CampaignPacingData,
  type MetaCampaign,
} from '../../../../services/metaAdsApi'

type StatusFilter = 'all' | 'active' | 'paused' | 'issues'

interface Props {
  accountId?: string
  days: number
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

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    Promise.all([
      metaAdsApi.getCampaigns({ account_id: accountId || undefined, days }),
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
  }, [accountId, days, refreshNonce])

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
              return (
                <tr
                  key={c.campaign_id}
                  style={{
                    background: isFocused ? 'rgba(0,230,230,0.05)' : undefined,
                    cursor: 'pointer',
                  }}
                  onClick={() => focus(c)}
                >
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
              )
            })}
          </tbody>
        </table>
      )}
    </div>
  )
}
