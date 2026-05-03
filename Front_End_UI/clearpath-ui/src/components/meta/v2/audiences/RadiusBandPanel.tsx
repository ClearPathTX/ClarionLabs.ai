import { useEffect, useMemo, useState } from 'react'
import {
  metaAdsApi,
  type RadiusBandPerformance,
} from '../../../../services/metaAdsApi'

interface Props {
  accountId?: string
  days: number
  placement?: string
  device?: string
  refreshNonce?: number
}

const fmtSpend = (v: number) =>
  v >= 10_000
    ? `$${(v / 1000).toFixed(1)}k`
    : `$${v.toLocaleString(undefined, { maximumFractionDigits: 0 })}`
const fmtCpl = (v: number) => (v > 0 ? `$${v.toFixed(0)}` : '—')

// Canonical band order (the backend returns these labels but order is not
// guaranteed; we sort by `band_min`).
const BAND_DISPLAY: Record<string, string> = {
  '0-5mi': '0–5 mi',
  '5-10mi': '5–10 mi',
  '10-25mi': '10–25 mi',
  '25-50mi': '25–50 mi',
  '50+mi': '50+ mi',
}

export const RadiusBandPanel = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
}: Props) => {
  const [rows, setRows] = useState<RadiusBandPerformance[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    const opts = {
      account_id: accountId || undefined,
      days,
      ...(placement && placement !== 'all' ? { placement } : {}),
      ...(device && device !== 'all' ? { device } : {}),
    } as Parameters<typeof metaAdsApi.getRadiusBandPerformance>[0]
    metaAdsApi
      .getRadiusBandPerformance(opts)
      .then(r => {
        if (!cancelled) setRows(Array.isArray(r) ? r : [])
      })
      .catch(err => {
        if (cancelled) return
        console.error('Radius band load failed', err)
        setError('Could not load radius breakdown')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, placement, device, refreshNonce])

  const ordered = useMemo(() => {
    return rows.slice().sort((a, b) => (a.band_min ?? 0) - (b.band_min ?? 0))
  }, [rows])

  const maxLeads = useMemo(
    () => ordered.reduce((acc, r) => Math.max(acc, r.leads), 0),
    [ordered],
  )
  const maxSpend = useMemo(
    () => ordered.reduce((acc, r) => Math.max(acc, r.spend), 0),
    [ordered],
  )

  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div>
          <h3>Geo radius bands</h3>
          <p>Leads + spend by distance from facility · {days}d</p>
        </div>
        <div
          style={{
            display: 'flex',
            gap: 14,
            fontSize: 11,
            color: 'var(--ink-mute)',
          }}
        >
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
            <span
              style={{
                width: 10,
                height: 10,
                background: 'var(--accent)',
                borderRadius: 2,
              }}
            />
            Leads
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
            <span
              style={{
                width: 10,
                height: 10,
                background: 'var(--mod-meta)',
                borderRadius: 2,
              }}
            />
            Spend
          </span>
        </div>
      </div>

      {loading && (
        <div style={{ padding: '24px 0', color: 'var(--ink-mute)', fontSize: 13 }}>
          Loading…
        </div>
      )}
      {error && !loading && (
        <div style={{ padding: '24px 0', color: 'var(--crit)', fontSize: 13 }}>
          {error}
        </div>
      )}
      {!loading && !error && ordered.length === 0 && (
        <div style={{ padding: '24px 0', color: 'var(--ink-mute)', fontSize: 13 }}>
          No radius data — set up city + radius targeting to populate this view.
        </div>
      )}

      {!loading && !error && ordered.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          {ordered.map(r => {
            const leadsPct = maxLeads > 0 ? (r.leads / maxLeads) * 100 : 0
            const spendPct = maxSpend > 0 ? (r.spend / maxSpend) * 100 : 0
            const label = BAND_DISPLAY[r.band] ?? r.band
            return (
              <div
                key={r.band}
                style={{
                  display: 'grid',
                  gridTemplateColumns: '90px 1fr 1fr',
                  alignItems: 'center',
                  gap: 12,
                }}
              >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                  <span
                    className="ma-mono"
                    style={{
                      color: 'var(--ink)',
                      fontSize: 13,
                      fontWeight: 600,
                    }}
                  >
                    {label}
                  </span>
                  <span style={{ fontSize: 10.5, color: 'var(--ink-mute)' }}>
                    {r.city_count} cit{r.city_count === 1 ? 'y' : 'ies'} · CPL{' '}
                    {fmtCpl(r.cpl)}
                  </span>
                </div>

                {/* Leads bar */}
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 8,
                  }}
                  title={`Leads: ${r.leads}`}
                >
                  <div
                    style={{
                      flex: 1,
                      height: 16,
                      background: 'var(--hairline)',
                      borderRadius: 4,
                      overflow: 'hidden',
                    }}
                  >
                    <div
                      style={{
                        width: `${leadsPct}%`,
                        height: '100%',
                        background: 'var(--accent)',
                        borderRadius: 4,
                        transition: 'width .25s',
                      }}
                    />
                  </div>
                  <span
                    className="ma-mono"
                    style={{
                      color: 'var(--ink)',
                      fontSize: 12,
                      minWidth: 36,
                      textAlign: 'right',
                    }}
                  >
                    {r.leads}
                  </span>
                </div>

                {/* Spend bar */}
                <div
                  style={{ display: 'flex', alignItems: 'center', gap: 8 }}
                  title={`Spend: ${fmtSpend(r.spend)}`}
                >
                  <div
                    style={{
                      flex: 1,
                      height: 16,
                      background: 'var(--hairline)',
                      borderRadius: 4,
                      overflow: 'hidden',
                    }}
                  >
                    <div
                      style={{
                        width: `${spendPct}%`,
                        height: '100%',
                        background: 'var(--mod-meta)',
                        borderRadius: 4,
                        transition: 'width .25s',
                      }}
                    />
                  </div>
                  <span
                    className="ma-mono"
                    style={{
                      color: 'var(--ink-soft)',
                      fontSize: 12,
                      minWidth: 52,
                      textAlign: 'right',
                    }}
                  >
                    {fmtSpend(r.spend)}
                  </span>
                </div>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
