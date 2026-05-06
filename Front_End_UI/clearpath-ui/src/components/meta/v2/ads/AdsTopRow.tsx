import { useEffect, useState } from 'react'
import { Sparkles } from 'lucide-react'
import {
  metaDashboardV2Api,
  type FormatMixRow,
  type RotationHealth,
} from '../../../../services/metaDashboardV2Api'

interface Props {
  accountId?: string
  days: number
  /** Placement filter — accepted for prop pass-through. */
  placement?: string
  /** Device filter — accepted for prop pass-through. */
  device?: string
  refreshNonce?: number
}

const FORMAT_COLORS: Record<string, string> = {
  video: '#00e6e6',
  image: '#0080ff',
  carousel: '#a855f7',
  dynamic_product_ad: '#f5c85d',
  dpa: '#f5c85d',
  unknown: '#8b95a5',
}

const formatLabel = (raw: string): string =>
  raw === 'dpa' || raw === 'dynamic_product_ad'
    ? 'Dynamic'
    : raw.charAt(0).toUpperCase() + raw.slice(1)

const BUCKET_COLOR: Record<string, string> = {
  fresh: '#9ccc65',
  stable: '#00e6e6',
  fatigued: '#f5c85d',
}

const FormatMixPanel = ({ accountId, days, refreshNonce }: Props) => {
  const [rows, setRows] = useState<FormatMixRow[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    metaDashboardV2Api
      .getFormatMix({ account_id: accountId || undefined, days })
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Format mix load failed', err)
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, refreshNonce])

  return (
    <div className="ma-panel" style={{ padding: 16 }}>
      <div className="ma-kpi-label">Format mix · spend</div>
      {loading && (
        <div style={{ padding: '16px 0', color: 'var(--ink-mute)', fontSize: 13 }}>Loading…</div>
      )}
      {!loading && rows.length === 0 && (
        <div style={{ padding: '16px 0', color: 'var(--ink-mute)', fontSize: 13 }}>
          No ad spend this window.
        </div>
      )}
      {!loading && rows.length > 0 && (
        <div style={{ marginTop: 12 }}>
          <div
            style={{
              display: 'flex',
              height: 24,
              borderRadius: 6,
              overflow: 'hidden',
              marginBottom: 10,
              background: 'rgba(30,58,95,0.3)',
            }}
          >
            {rows.map(r => (
              <div
                key={r.format}
                style={{
                  width: `${r.spend_pct}%`,
                  background: FORMAT_COLORS[r.format.toLowerCase()] || FORMAT_COLORS.unknown,
                  opacity: 0.9,
                }}
                title={`${formatLabel(r.format)} — ${r.spend_pct}% ($${r.spend.toLocaleString()})`}
              />
            ))}
          </div>
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: '1fr 1fr',
              gap: 6,
              fontSize: 11,
            }}
          >
            {rows.map(r => (
              <div
                key={r.format}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  color: 'var(--ink-soft)',
                }}
              >
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  <span
                    style={{
                      width: 8,
                      height: 8,
                      background:
                        FORMAT_COLORS[r.format.toLowerCase()] || FORMAT_COLORS.unknown,
                      borderRadius: 2,
                    }}
                  />
                  {formatLabel(r.format)}
                </span>
                <span className="ma-mono">{r.spend_pct.toFixed(0)}%</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

const BestFormatPanel = ({ accountId, days, refreshNonce }: Props) => {
  const [rows, setRows] = useState<FormatMixRow[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    metaDashboardV2Api
      .getFormatMix({ account_id: accountId || undefined, days })
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Format mix (best) load failed', err)
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, refreshNonce])

  // Winner = format with lowest CPL and at least some scale.
  const withLeads = rows.filter(r => r.cpl > 0 && r.ads >= 1)
  const sorted = withLeads.slice().sort((a, b) => a.cpl - b.cpl)
  const winner = sorted[0]
  const avgCpl = (() => {
    const leads = rows.reduce((acc, r) => acc + (r.cpl > 0 ? r.spend / r.cpl : 0), 0)
    const spend = rows.reduce((acc, r) => acc + r.spend, 0)
    return leads > 0 ? spend / leads : 0
  })()
  const cplVsAvgPct = winner && avgCpl > 0 ? ((winner.cpl - avgCpl) / avgCpl) * 100 : 0

  return (
    <div className="ma-panel" style={{ padding: 16 }}>
      <div className="ma-kpi-label">Best performing format</div>
      {loading && (
        <div style={{ padding: '16px 0', color: 'var(--ink-mute)', fontSize: 13 }}>Loading…</div>
      )}
      {!loading && !winner && (
        <div style={{ padding: '16px 0', color: 'var(--ink-mute)', fontSize: 13 }}>
          Not enough data to rank formats.
        </div>
      )}
      {!loading && winner && (
        <div style={{ marginTop: 10 }}>
          <div
            style={{
              fontSize: 22,
              fontWeight: 600,
              color: 'var(--ink)',
              letterSpacing: '-0.015em',
            }}
          >
            {formatLabel(winner.format)}
          </div>
          <div style={{ fontSize: 12, color: 'var(--ink-soft)', marginTop: 4 }}>
            CPL{' '}
            <span className="ma-mono" style={{ color: '#9ccc65' }}>
              ${winner.cpl.toFixed(0)}
            </span>
            {cplVsAvgPct < 0 && (
              <>
                {' · '}
                {Math.abs(cplVsAvgPct).toFixed(0)}% below avg
              </>
            )}
          </div>
          <div
            style={{
              marginTop: 12,
              padding: 10,
              background: 'rgba(107,157,62,0.1)',
              border: '1px solid rgba(107,157,62,0.3)',
              borderRadius: 10,
              fontSize: 11.5,
              color: 'var(--ink-soft)',
              lineHeight: 1.5,
              display: 'flex',
              gap: 8,
              alignItems: 'flex-start',
            }}
          >
            <Sparkles size={12} color="#9ccc65" />
            <div>
              {cplVsAvgPct < -10
                ? `${formatLabel(winner.format)} is delivering meaningfully cheaper leads — worth scaling more budget into this format.`
                : `${formatLabel(winner.format)} is your leader. Keep testing new creatives inside this format.`}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

const RotationHealthPanel = ({ accountId, days, refreshNonce }: Props) => {
  const [data, setData] = useState<RotationHealth | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    metaDashboardV2Api
      .getRotationHealth({
        account_id: accountId || undefined,
        days: Math.max(21, days),
      })
      .then(d => {
        if (!cancelled) setData(d)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Rotation health load failed', err)
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, refreshNonce])

  return (
    <div className="ma-panel" style={{ padding: 16 }}>
      <div className="ma-kpi-label">Creative rotation health</div>
      {loading && (
        <div style={{ padding: '16px 0', color: 'var(--ink-mute)', fontSize: 13 }}>Loading…</div>
      )}
      {!loading && !data && (
        <div style={{ padding: '16px 0', color: 'var(--ink-mute)', fontSize: 13 }}>
          Not enough data.
        </div>
      )}
      {!loading && data && (
        <div style={{ marginTop: 10 }}>
          <div
            style={{
              fontSize: 22,
              fontWeight: 600,
              color: data.fatigued_count > 0 ? '#f5c85d' : '#9ccc65',
              letterSpacing: '-0.015em',
            }}
          >
            {data.fatigued_count} / {data.total_ads} fatigued
          </div>
          <div style={{ fontSize: 12, color: 'var(--ink-soft)', marginTop: 4 }}>
            Running &gt; 21 days with declining CTR
          </div>
          <div style={{ marginTop: 12 }}>
            {data.buckets.map(b => {
              const pct = data.total_ads > 0 ? (b.count / data.total_ads) * 100 : 0
              return (
                <div key={b.bucket} style={{ marginBottom: 6 }}>
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      fontSize: 11,
                      color: 'var(--ink-mute)',
                      marginBottom: 4,
                    }}
                  >
                    <span style={{ textTransform: 'capitalize' }}>
                      {b.bucket} <span style={{ opacity: 0.6 }}>· {b.threshold_days}</span>
                    </span>
                    <span className="ma-mono">{b.count}</span>
                  </div>
                  <div
                    style={{
                      height: 6,
                      background: 'rgba(30,58,95,0.4)',
                      borderRadius: 3,
                      overflow: 'hidden',
                    }}
                  >
                    <div
                      style={{
                        width: `${pct}%`,
                        height: '100%',
                        background: BUCKET_COLOR[b.bucket] || '#8b95a5',
                      }}
                    />
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}

export const AdsTopRow = (props: Props) => (
  <div
    style={{
      display: 'grid',
      gridTemplateColumns: '1.4fr 1fr 1fr',
      gap: 12,
      marginBottom: 24,
    }}
  >
    <FormatMixPanel {...props} />
    <BestFormatPanel {...props} />
    <RotationHealthPanel {...props} />
  </div>
)
