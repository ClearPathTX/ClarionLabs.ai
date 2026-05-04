import { useEffect, useMemo, useState } from 'react'
import {
  metaAdsApi,
  type DemographicPerformance,
  type MetaCampaign,
  type TimeSeriesPoint,
} from '../../../../services/metaAdsApi'

interface Props {
  accountId?: string
  days: number
  campaign: MetaCampaign | null
  /** Placement filter — passed through to API calls when present. */
  placement?: string
  /** Device filter — passed through to API calls when present. */
  device?: string
  refreshNonce?: number
}

const PLATFORM_COLORS: Record<string, string> = {
  facebook: '#0080ff',
  instagram: '#a855f7',
  audience_network: '#f5c85d',
  messenger: '#00e6e6',
  unknown: '#8b95a5',
}

/**
 * Daily spend bars + CPL line chart, scoped to a single campaign.
 */
const CampaignTimeline = ({
  accountId,
  days,
  campaign,
  refreshNonce,
}: Props) => {
  const [series, setSeries] = useState<TimeSeriesPoint[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!campaign) {
      setSeries([])
      setLoading(false)
      return
    }
    let cancelled = false
    setLoading(true)
    setError(null)
    metaAdsApi
      .getTimeSeries({
        account_id: accountId || undefined,
        campaign_id: campaign.campaign_id,
        days,
      })
      .then(pts => {
        if (!cancelled) setSeries(pts)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Campaign timeseries load failed', err)
        setError('Could not load timeline')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, campaign, refreshNonce])

  const W = 820
  const H = 260
  const pad = 34

  const chart = useMemo(() => {
    if (series.length === 0) {
      return null
    }
    const spend = series.map(s => Number(s.spend) || 0)
    const cpl = series.map(s => Number(s.cpl) || 0)
    const labels = series.map(s => s.date)
    const n = series.length
    const maxS = Math.max(1, ...spend)
    const cplValues = cpl.filter(v => v > 0)
    const hasCpl = cplValues.length > 0
    const minC = hasCpl ? Math.min(...cplValues) : 0
    const maxC = hasCpl ? Math.max(...cplValues) : 1
    const denomC = Math.max(maxC - minC, 0.0001)
    const xs = (i: number) => pad + (i * (W - pad * 2)) / Math.max(n - 1, 1)
    const ysS = (v: number) => H - pad - (v * (H - pad * 2)) / maxS
    const ysC = (v: number) => H - pad - ((v - minC) * (H - pad * 2)) / denomC
    const barW = ((W - pad * 2) / n) * 0.6
    const cplPath = cpl
      .map((v, i) => (v > 0 ? `${i === 0 ? 'M' : 'L'}${xs(i)},${ysC(v)}` : ''))
      .filter(Boolean)
      .join(' ')
    return { spend, cpl, labels, n, maxS, xs, ysS, cplPath, barW, hasCpl }
  }, [series])

  const labelIdxs: number[] =
    chart && chart.n > 1
      ? [0, Math.floor(chart.n / 3), Math.floor((2 * chart.n) / 3), chart.n - 1]
      : [0]

  const fmtDate = (iso: string): string => {
    try {
      const d = new Date(iso)
      return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
    } catch {
      return iso.slice(5)
    }
  }

  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div>
          <h3>Daily spend &amp; CPL</h3>
          <p>{campaign ? campaign.campaign_name : 'Select a campaign above'}</p>
        </div>
        <div style={{ display: 'flex', gap: 14, fontSize: 11, color: 'var(--ink-soft)' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <span
              style={{
                width: 10,
                height: 10,
                background: 'linear-gradient(180deg,#0080ff,#00e6e6)',
                borderRadius: 2,
              }}
            />
            Spend
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <span
              style={{ width: 10, height: 2, background: '#f5c85d', borderRadius: 1 }}
            />
            CPL
          </span>
        </div>
      </div>

      {!campaign && (
        <div style={{ height: H, display: 'grid', placeItems: 'center', color: 'var(--ink-mute)' }}>
          Pick a campaign from the table.
        </div>
      )}
      {campaign && loading && (
        <div style={{ height: H, display: 'grid', placeItems: 'center', color: 'var(--ink-mute)' }}>
          Loading…
        </div>
      )}
      {campaign && error && (
        <div style={{ height: H, display: 'grid', placeItems: 'center', color: '#ff8a8a' }}>
          {error}
        </div>
      )}
      {campaign && !loading && !error && !chart && (
        <div style={{ height: H, display: 'grid', placeItems: 'center', color: 'var(--ink-mute)' }}>
          No spend in this window.
        </div>
      )}

      {campaign && chart && (
        <svg viewBox={`0 0 ${W} ${H}`} width="100%" height={H}>
          <defs>
            <linearGradient id="gCT1" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor="#00e6e6" stopOpacity="0.9" />
              <stop offset="100%" stopColor="#0080ff" stopOpacity="0.4" />
            </linearGradient>
          </defs>
          {[0.25, 0.5, 0.75, 1].map(t => (
            <line
              key={t}
              x1={pad}
              x2={W - pad}
              y1={pad + (H - pad * 2) * t}
              y2={pad + (H - pad * 2) * t}
              stroke="rgba(255,255,255,0.04)"
            />
          ))}
          {chart.spend.map((v, i) => {
            const h = (v / chart.maxS) * (H - pad * 2)
            return (
              <rect
                key={i}
                x={chart.xs(i) - chart.barW / 2}
                y={H - pad - h}
                width={chart.barW}
                height={h}
                fill="url(#gCT1)"
                rx="2"
              />
            )
          })}
          {chart.hasCpl && (
            <path
              d={chart.cplPath}
              fill="none"
              stroke="#f5c85d"
              strokeWidth="2"
              strokeDasharray="4 3"
            />
          )}
          {labelIdxs.map(i => (
            <text
              key={i}
              x={chart.xs(i)}
              y={H - 10}
              fill="#8b95a5"
              fontSize="10"
              textAnchor="middle"
              fontFamily="JetBrains Mono"
            >
              {fmtDate(chart.labels[i] ?? '')}
            </text>
          ))}
        </svg>
      )}
    </div>
  )
}

/**
 * Platform split (Facebook / Instagram / Messenger / Audience Network).
 * Meta's `publisher_platform` field drives this — no placement-level breakdown
 * (Feed / Reels / Stories) is queryable from our current pipeline.
 */
const PlatformSplitPanel = ({
  accountId,
  days,
  campaign,
  refreshNonce,
}: Props) => {
  const [rows, setRows] = useState<DemographicPerformance[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    metaAdsApi
      .getPerformanceByPlatform({
        account_id: accountId || undefined,
        campaign_id: campaign?.campaign_id,
        days,
      })
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Platform split load failed', err)
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, campaign, days, refreshNonce])

  const total = rows.reduce((acc, r) => acc + r.spend, 0)
  const sorted = rows.slice().sort((a, b) => b.spend - a.spend)

  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div>
          <h3>Platform split</h3>
          <p>Spend &amp; CPL by publisher platform</p>
        </div>
      </div>
      {loading && (
        <div style={{ padding: '16px 0', color: 'var(--ink-mute)', fontSize: 13 }}>Loading…</div>
      )}
      {!loading && sorted.length === 0 && (
        <div style={{ padding: '16px 0', color: 'var(--ink-mute)', fontSize: 13 }}>
          No platform breakdown for this scope.
        </div>
      )}
      {!loading && sorted.length > 0 && sorted.map(p => {
        const pct = total > 0 ? (p.spend / total) * 100 : 0
        const key = (p.segment || 'unknown').toLowerCase().replace(/\s+/g, '_')
        const color = PLATFORM_COLORS[key] || PLATFORM_COLORS.unknown
        return (
          <div key={p.segment} style={{ marginBottom: 12 }}>
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                fontSize: 12,
                marginBottom: 4,
              }}
            >
              <span style={{ color: 'var(--ink)', textTransform: 'capitalize' }}>
                {p.segment.replace(/_/g, ' ')}
              </span>
              <span className="ma-mono" style={{ color: 'var(--ink-mute)' }}>
                {p.cpl > 0 ? `$${p.cpl.toFixed(0)} cpl` : '— cpl'}
              </span>
            </div>
            <div
              style={{
                height: 8,
                background: 'rgba(30,58,95,0.3)',
                borderRadius: 4,
                overflow: 'hidden',
              }}
            >
              <div
                style={{
                  width: `${Math.min(100, pct)}%`,
                  height: '100%',
                  background: `linear-gradient(90deg, ${color}66, ${color})`,
                }}
              />
            </div>
          </div>
        )
      })}
    </div>
  )
}

export const CampaignDeepDive = (props: Props) => {
  return (
    <>
      {/* `id` anchor used by CampaignsManagerTable.focus() to scrollIntoView
          when the user clicks a campaign row. Without this, clicking a row
          felt like nothing happened — the deep-dive lives below the table
          and was easy to miss on a long page. */}
      <div id="meta-campaign-deep-dive" className="ma-sec-head" style={{ marginTop: 28 }}>
        <h2>Campaign deep-dive</h2>
        <div className="ma-sec-rule" />
        <p>
          {props.campaign
            ? props.campaign.campaign_name
            : 'Click a row above to focus'}
        </p>
      </div>
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '2fr 1fr',
          gap: 20,
          marginBottom: 28,
        }}
      >
        <CampaignTimeline {...props} />
        <PlatformSplitPanel {...props} />
      </div>
    </>
  )
}
