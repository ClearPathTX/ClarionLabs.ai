import { useEffect, useMemo, useState } from 'react'
import {
  metaAdsApi,
  type MetaCampaign,
  type CampaignPacingData,
} from '../../../../services/metaAdsApi'
import { useDrillState } from '../primitives'

interface Props {
  accountId?: string
  days: number
  refreshNonce?: number
}

interface PacingBarProps {
  v: number
  /** Lifetime budgets have no time-of-day expected %, so the bar is just
   *  "burn so far" — render neutral, not red/amber. */
  neutral?: boolean
}

const PacingBar = ({ v, neutral }: PacingBarProps) => {
  const pct = Math.max(0, Math.min(140, Math.round(v)))
  const color = neutral
    ? 'var(--ink-soft)'
    : pct < 70
      ? '#ff6b6b'
      : pct > 110
        ? '#f5c85d'
        : '#6B9D3E'
  return (
    <div
      style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'flex-end',
        gap: 8,
      }}
    >
      <div
        style={{
          width: 60,
          height: 5,
          background: 'rgba(30,58,95,0.5)',
          borderRadius: 3,
          overflow: 'hidden',
          position: 'relative',
        }}
      >
        <div
          style={{
            position: 'absolute',
            left: '100%',
            top: -1,
            width: 1,
            height: 7,
            background: 'rgba(255,255,255,0.25)',
          }}
        />
        <div
          style={{
            width: `${Math.min(pct, 120)}%`,
            height: '100%',
            background: color,
            transition: 'width .5s',
          }}
        />
      </div>
      <span className="ma-mono" style={{ fontSize: 11.5, color, minWidth: 36 }}>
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

/**
 * Pill styling derived from the backend's authoritative `pacing_status`.
 * Lifetime budgets always come back as `on_track` from the backend (we
 * can't compute a daily expected % without flight start/end), so we don't
 * reclassify them by raw pacing_pct on the frontend — that's what caused
 * lifetime campaigns to flash "Under-delivery" at low burn levels.
 */
const statusPillClass = (
  pacingStatus: CampaignPacingData['pacing_status'] | undefined,
  status: string,
): string => {
  if (status === 'PAUSED' || status === 'ARCHIVED') return 'ma-pill-mute'
  if (!pacingStatus) return 'ma-pill-ok'
  if (pacingStatus === 'paused' || pacingStatus === 'no_budget') return 'ma-pill-mute'
  if (pacingStatus === 'underpacing') return 'ma-pill-warn'
  if (pacingStatus === 'overpacing') return 'ma-pill-warn'
  return 'ma-pill-ok'
}

const statusLabel = (
  pacingStatus: CampaignPacingData['pacing_status'] | undefined,
  status: string,
  budgetType: CampaignPacingData['budget_type'] | undefined,
): string => {
  if (status === 'PAUSED') return 'Paused'
  if (status === 'ARCHIVED') return 'Archived'
  if (!pacingStatus) return 'Active'
  if (pacingStatus === 'paused') return 'Paused'
  if (pacingStatus === 'no_budget') return 'No budget'
  // Lifetime budgets: backend always returns "on_track" — show a neutral
  // label instead of "Active" so the user knows pacing isn't applicable.
  if (budgetType === 'lifetime') return 'Lifetime'
  if (pacingStatus === 'underpacing') return 'Underpacing'
  if (pacingStatus === 'overpacing') return 'Overpacing'
  return 'Active'
}

export const TopCampaignsTable = ({ accountId, days, refreshNonce }: Props) => {
  const drill = useDrillState()
  const [campaigns, setCampaigns] = useState<MetaCampaign[]>([])
  const [pacing, setPacing] = useState<CampaignPacingData[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // Click handler: navigate to the Campaigns tab and pre-focus the row that
  // was clicked so the user lands on the deep-dive context. Campaigns tab
  // consumes `focus_campaign` and scroll-to-rows + highlights it on mount.
  const focusCampaign = (campaignId: string): void => {
    drill.focusOn('campaign', campaignId, { switchTab: 'campaigns' })
  }

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    Promise.all([
      metaAdsApi.getTopCampaigns(
        { account_id: accountId || undefined, days },
        5,
      ),
      metaAdsApi.getPacingData(accountId || undefined),
    ])
      .then(([c, p]) => {
        if (cancelled) return
        setCampaigns(c)
        setPacing(p)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Meta top-campaigns load failed', err)
        setError('Could not load top campaigns')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, refreshNonce])

  const pacingById = useMemo(() => {
    const m = new Map<string, CampaignPacingData>()
    pacing.forEach(p => m.set(p.campaign_id, p))
    return m
  }, [pacing])

  return (
    <div className="ma-panel" style={{ padding: 0, overflow: 'hidden' }}>
      {loading && (
        <div style={{ padding: '24px', color: '#8b95a5', fontSize: 13 }}>Loading…</div>
      )}
      {error && (
        <div style={{ padding: '24px', color: '#ff8a8a', fontSize: 13 }}>{error}</div>
      )}
      {!loading && !error && campaigns.length === 0 && (
        <div style={{ padding: '24px', color: '#8b95a5', fontSize: 13 }}>
          No campaigns for this window.
        </div>
      )}
      {!loading && !error && campaigns.length > 0 && (
        <table className="ma-table">
          <thead>
            <tr>
              <th>Campaign</th>
              <th className="r">Spend</th>
              <th className="r">Pacing</th>
              <th className="r">Impressions</th>
              <th className="r">CTR</th>
              <th className="r">Leads</th>
              <th className="r">Cost / lead</th>
            </tr>
          </thead>
          <tbody>
            {campaigns.map(c => {
              const pRow = pacingById.get(c.campaign_id)
              const pPct = pRow?.pacing_pct
              const pill = statusPillClass(pRow?.pacing_status, c.status)
              const label = statusLabel(pRow?.pacing_status, c.status, pRow?.budget_type)
              const isLifetime = pRow?.budget_type === 'lifetime'
              return (
                <tr
                  key={c.campaign_id}
                  onClick={() => focusCampaign(c.campaign_id)}
                  style={{ cursor: 'pointer' }}
                  title="Click to deep-dive on the Campaigns tab"
                >
                  <td>
                    <div className="ma-table-row-primary">
                      <span
                        style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}
                      >
                        <span
                          className={`ma-pill ${pill}`}
                          style={{ padding: '2px 7px' }}
                        >
                          <span className="ma-chip-dot" />
                          {label}
                        </span>
                        <span>{c.campaign_name}</span>
                      </span>
                      {pRow && (
                        <span className="ma-table-row-secondary">
                          {pRow.data_label} · {pRow.budget_type} budget
                        </span>
                      )}
                    </div>
                  </td>
                  <td className="r ma-mono" style={{ color: '#fff' }}>
                    {fmtCurrency(c.spend)}
                  </td>
                  <td className="r">
                    {pPct !== undefined ? (
                      <PacingBar v={pPct} neutral={isLifetime} />
                    ) : (
                      <span style={{ color: '#8b95a5' }}>—</span>
                    )}
                  </td>
                  <td className="r ma-mono" style={{ color: '#b8c1cc' }}>
                    {fmtCompact(c.impressions)}
                  </td>
                  <td className="r ma-mono" style={{ color: '#b8c1cc' }}>
                    {c.ctr.toFixed(2)}%
                  </td>
                  <td className="r ma-mono" style={{ color: '#fff', fontWeight: 600 }}>
                    {c.leads}
                  </td>
                  <td className="r ma-mono" style={{ color: '#00e6e6' }}>
                    {c.cpl > 0 ? fmtCurrency(c.cpl) : '—'}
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
