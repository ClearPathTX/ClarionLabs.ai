import { useEffect, useState } from 'react'
import {
  metaAdsApi,
  type MetaKPIResponse,
  type DemographicPerformance,
} from '../../../../services/metaAdsApi'

interface Props {
  accountId?: string
  days: number
  placement?: string
  device?: string
  refreshNonce?: number
}

const fmtCompact = (n: number): string =>
  n >= 1_000_000
    ? `${(n / 1_000_000).toFixed(1)}M`
    : n >= 10_000
      ? `${(n / 1000).toFixed(0)}K`
      : n.toLocaleString(undefined, { maximumFractionDigits: 0 })

export const AudiencesSummaryStrip = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
}: Props) => {
  const [kpis, setKpis] = useState<MetaKPIResponse | null>(null)
  const [age, setAge] = useState<DemographicPerformance[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    const opts = {
      account_id: accountId || undefined,
      days,
      ...(placement && placement !== 'all' ? { placement } : {}),
      ...(device && device !== 'all' ? { device } : {}),
    } as Parameters<typeof metaAdsApi.getKPIs>[0]
    Promise.all([
      metaAdsApi.getKPIs(opts),
      metaAdsApi.getPerformanceByAge(opts),
    ])
      .then(([k, a]) => {
        if (cancelled) return
        setKpis(k)
        setAge(a)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Audiences summary load failed', err)
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, placement, device, refreshNonce])

  if (loading && !kpis) {
    return (
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(4, 1fr)',
          gap: 12,
          marginBottom: 22,
        }}
      >
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="ma-panel" style={{ padding: 16, height: 96 }} />
        ))}
      </div>
    )
  }
  if (!kpis) return null

  const activeSegments = age.filter(a => a.leads > 0).length
  const cpls = age.filter(a => a.cpl > 0).map(a => a.cpl)
  const minCpl = cpls.length ? Math.min(...cpls) : 0
  const maxCpl = cpls.length ? Math.max(...cpls) : 0
  const spreadRatio = minCpl > 0 ? maxCpl / minCpl : 0

  const freqColor =
    kpis.frequency.value >= 3 ? 'var(--warn)' : 'var(--ok)'

  return (
    <div
      style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(4, 1fr)',
        gap: 12,
        marginBottom: 22,
      }}
    >
      <div className="ma-panel" style={{ padding: 16 }}>
        <div className="ma-kpi-label">Active age segments</div>
        <div
          className="ma-mono"
          style={{
            fontSize: 22,
            color: 'var(--ink)',
            fontWeight: 600,
            marginTop: 6,
          }}
        >
          {activeSegments}
        </div>
        <div style={{ fontSize: 10.5, color: 'var(--ink-mute)', marginTop: 2 }}>
          {age.length} buckets total
        </div>
      </div>

      <div className="ma-panel" style={{ padding: 16 }}>
        <div className="ma-kpi-label">Total reach</div>
        <div
          className="ma-mono"
          style={{
            fontSize: 22,
            color: 'var(--accent)',
            fontWeight: 600,
            marginTop: 6,
          }}
        >
          {kpis.reach.value > 0 ? fmtCompact(kpis.reach.value) : '—'}
        </div>
        <div style={{ fontSize: 10.5, color: 'var(--ink-mute)', marginTop: 2 }}>
          Uniques · {days}d
        </div>
      </div>

      <div className="ma-panel" style={{ padding: 16 }}>
        <div className="ma-kpi-label">CPL spread</div>
        <div
          className="ma-mono"
          style={{
            fontSize: 22,
            color: spreadRatio > 2.5 ? 'var(--warn)' : 'var(--ink)',
            fontWeight: 600,
            marginTop: 6,
          }}
        >
          {cpls.length > 0 ? `$${minCpl.toFixed(0)} – $${maxCpl.toFixed(0)}` : '—'}
        </div>
        <div style={{ fontSize: 10.5, color: 'var(--ink-mute)', marginTop: 2 }}>
          {spreadRatio > 0 ? `${spreadRatio.toFixed(1)}× variance across ages` : 'Across ages'}
        </div>
      </div>

      <div className="ma-panel" style={{ padding: 16 }}>
        <div className="ma-kpi-label">Avg frequency</div>
        <div
          className="ma-mono"
          style={{ fontSize: 22, color: freqColor, fontWeight: 600, marginTop: 6 }}
        >
          {kpis.frequency.value > 0 ? kpis.frequency.value.toFixed(1) : '—'}
        </div>
        <div style={{ fontSize: 10.5, color: 'var(--ink-mute)', marginTop: 2 }}>
          Target &lt; 3.0
        </div>
      </div>
    </div>
  )
}
