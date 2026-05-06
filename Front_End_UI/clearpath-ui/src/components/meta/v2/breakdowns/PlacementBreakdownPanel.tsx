import { useEffect, useMemo, useState } from 'react'
import {
  metaAdsApi,
  type DemographicPerformance,
} from '../../../../services/metaAdsApi'
import { formatCurrency, formatNumber } from '../../../../lib/utils'
import { MADonut } from '../primitives'

interface Props {
  accountId?: string
  days: number
  placement?: string
  device?: string
  refreshNonce?: number
}

/**
 * Performance by placement (Facebook / Instagram / Audience Network / etc.).
 *
 * Backend: GET /meta/demographics/platform — segments are derived from
 * MetaAdsAdSet.targeting.publisher_platforms. Granular placement_position
 * (feed vs reels vs stories) lives in the same JSONB but isn't currently
 * surfaced as a separate dimension by the backend.
 *
 * TODO(backend): expose `platform_position` slicing for true Feed/Reels/Stories
 * cuts; currently this panel renders the publisher-platform level only.
 */
export const PlacementBreakdownPanel = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
}: Props) => {
  const [rows, setRows] = useState<DemographicPerformance[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    if (!accountId) {
      setRows([])
      setLoading(false)
      return
    }
    setLoading(true)
    setError(null)
    metaAdsApi
      .getPlacementBreakdown({
        account_id: accountId,
        days,
        placement,
        device,
      })
      .then(data => {
        if (!cancelled) setRows(Array.isArray(data) ? data : [])
      })
      .catch(err => {
        if (cancelled) return
        console.error('Placement breakdown load failed', err)
        setError('Could not load placement performance')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, placement, device, refreshNonce])

  const { maxCpl, totalSpend } = useMemo(() => {
    const cpls = rows.map(r => r.cpl || 0).filter(v => v > 0)
    const max = cpls.length ? Math.max(...cpls) : 0
    const total = rows.reduce((acc, r) => acc + (r.spend || 0), 0)
    return { maxCpl: max, totalSpend: total }
  }, [rows])

  return (
    <div className="meta-slab ma-panel" style={{ marginTop: 28 }}>
      <div className="meta-slab-head ma-panel-head">
        <div>
          <div className="meta-eyebrow ma-eyebrow">PLACEMENT</div>
          <h3>Performance by placement</h3>
          <p>Where your spend goes and what it returns</p>
        </div>
      </div>

      {!accountId && (
        <PlacementSkeleton message="Select an account to view placement breakdown" />
      )}

      {accountId && loading && rows.length === 0 && (
        <PlacementSkeleton message="Loading placement performance…" />
      )}

      {accountId && !loading && error && (
        <div style={{ padding: '24px 0', color: 'var(--crit, #ff8a8a)', fontSize: 13 }}>
          {error}
        </div>
      )}

      {accountId && !loading && !error && rows.length === 0 && (
        <div style={{ padding: '24px 0', color: 'var(--ink-mute, #8b95a5)', fontSize: 13 }}>
          No placement data for this window.
        </div>
      )}

      {accountId && !loading && !error && rows.length > 0 && (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: '1fr 200px',
            gap: 24,
            alignItems: 'flex-start',
          }}
        >
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {rows.map(row => {
              const cpl = row.cpl || 0
              const widthPct =
                maxCpl > 0 ? Math.max(4, (cpl / maxCpl) * 100) : 4
              return (
                <div key={row.segment} style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      fontSize: 12,
                      color: 'var(--ink-soft, #b8c1cc)',
                    }}
                  >
                    <span style={{ fontWeight: 500 }}>{row.segment}</span>
                    <span style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                      {formatCurrency(cpl)} CPL · {formatNumber(row.leads)} leads
                    </span>
                  </div>
                  <div
                    style={{
                      height: 10,
                      borderRadius: 6,
                      background: 'rgba(30,58,95,0.25)',
                      overflow: 'hidden',
                    }}
                  >
                    <div
                      style={{
                        width: `${widthPct}%`,
                        height: '100%',
                        background:
                          'linear-gradient(90deg, var(--accent, #0080ff), var(--mod-meta, #00e6e6))',
                        borderRadius: 6,
                        transition: 'width .4s ease',
                      }}
                    />
                  </div>
                </div>
              )
            })}
          </div>

          <div
            style={{
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              gap: 8,
            }}
          >
            <MADonut
              value={
                rows[0]?.spend && totalSpend
                  ? Math.round((rows[0].spend / totalSpend) * 100)
                  : 0
              }
              max={100}
              size={96}
              label={`${rows[0]?.percentage?.toFixed(0) ?? 0}%`}
              sub={rows[0]?.segment ?? 'TOP'}
            />
            <div
              style={{
                fontSize: 10.5,
                color: 'var(--ink-mute, #8b95a5)',
                textAlign: 'center',
                letterSpacing: '0.06em',
                textTransform: 'uppercase',
              }}
            >
              Top placement<br />
              spend share
            </div>
            <div
              style={{
                fontSize: 11,
                color: 'var(--ink-soft, #b8c1cc)',
                fontFamily: "'JetBrains Mono', monospace",
                marginTop: 4,
              }}
            >
              Total {formatCurrency(totalSpend)}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

const PlacementSkeleton = ({ message }: { message: string }) => (
  <div style={{ display: 'flex', flexDirection: 'column', gap: 12, padding: '8px 0 4px' }}>
    {[0, 1, 2, 3].map(i => (
      <div
        key={i}
        style={{
          height: 28,
          borderRadius: 6,
          background:
            'linear-gradient(90deg, rgba(30,58,95,0.18), rgba(30,58,95,0.32), rgba(30,58,95,0.18))',
          backgroundSize: '200% 100%',
          animation: 'maShim 1.4s linear infinite',
          opacity: 0.85 - i * 0.12,
        }}
      />
    ))}
    <div
      style={{
        fontSize: 11.5,
        color: 'var(--ink-mute, #8b95a5)',
        textAlign: 'center',
        marginTop: 8,
      }}
    >
      {message}
    </div>
  </div>
)
