import { useEffect, useState } from 'react'
import {
  DollarSign,
  Eye,
  Radio,
  MousePointerClick,
  UserPlus,
  Target,
} from 'lucide-react'
import { MAKPI, type DeltaDir } from '../primitives'
import { metaAdsApi, type MetaKPIResponse } from '../../../../services/metaAdsApi'
import { bandAccent } from '../../../../utils/benchmarkBand'

interface Props {
  accountId?: string
  days: number
  refreshNonce?: number
}

const fmtCurrency = (n: number): string =>
  n >= 1_000_000
    ? `$${(n / 1_000_000).toFixed(2)}M`
    : n >= 10_000
      ? `$${(n / 1000).toFixed(1)}K`
      : `$${n.toLocaleString(undefined, { maximumFractionDigits: 0 })}`

const fmtCompact = (n: number): string =>
  n >= 1_000_000
    ? `${(n / 1_000_000).toFixed(2)}M`
    : n >= 10_000
      ? `${(n / 1000).toFixed(1)}K`
      : n.toLocaleString(undefined, { maximumFractionDigits: 0 })

const dirFromDelta = (delta: number, lowerIsBetter = false): DeltaDir => {
  if (delta === 0 || !Number.isFinite(delta)) return 'none'
  const improving = lowerIsBetter ? delta < 0 : delta > 0
  return improving ? 'up' : 'down'
}

const deltaString = (delta: number, unit: 'pct' | 'pp' = 'pct'): string =>
  `${Math.abs(delta).toFixed(unit === 'pp' ? 1 : 1)}${unit === 'pp' ? 'pp' : '%'}`

export const ExecutiveKPIGrid = ({ accountId, days, refreshNonce }: Props) => {
  const [kpis, setKpis] = useState<MetaKPIResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    metaAdsApi
      .getKPIs({ account_id: accountId || undefined, days })
      .then(res => {
        if (!cancelled) setKpis(res)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Meta KPIs load failed', err)
        setError('Could not load KPIs')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, refreshNonce])

  if (loading && !kpis) {
    return (
      <div
        className="ma-kpi-row"
        style={{ gridTemplateColumns: 'repeat(6, 1fr)', marginBottom: 28 }}
      >
        {Array.from({ length: 6 }).map((_, i) => (
          <div key={i} className="ma-kpi" style={{ height: 108 }} />
        ))}
      </div>
    )
  }

  if (error || !kpis) {
    return (
      <div className="ma-panel" style={{ marginBottom: 28, color: '#ff8a8a' }}>
        {error ?? 'No KPI data available.'}
      </div>
    )
  }

  const tiles = [
    {
      label: 'Spend',
      value: fmtCurrency(kpis.spend.value),
      delta: deltaString(kpis.spend.delta),
      dir: dirFromDelta(kpis.spend.delta),
      icon: DollarSign,
      accent: '#0080ff',
      spark: kpis.spend.trend,
    },
    {
      label: 'Impressions',
      value: fmtCompact(kpis.impressions.value),
      delta: deltaString(kpis.impressions.delta),
      dir: dirFromDelta(kpis.impressions.delta),
      icon: Eye,
      accent: '#00e6e6',
      spark: kpis.impressions.trend,
    },
    {
      label: 'Reach',
      value: fmtCompact(kpis.reach.value),
      delta: deltaString(kpis.reach.delta),
      dir: dirFromDelta(kpis.reach.delta),
      icon: Radio,
      accent: '#a855f7',
      spark: kpis.reach.trend,
    },
    {
      label: 'CTR',
      value: `${kpis.ctr.value.toFixed(2)}%`,
      delta: deltaString(kpis.ctr.delta, 'pp'),
      dir: dirFromDelta(kpis.ctr.delta),
      icon: MousePointerClick,
      // Epic 12 — benchmark band overrides the accent when present.
      accent: bandAccent(kpis.ctr.band) ?? '#00e6e6',
      spark: kpis.ctr.trend,
    },
    {
      label: 'Leads',
      value: fmtCompact(kpis.leads.value),
      delta: deltaString(kpis.leads.delta),
      dir: dirFromDelta(kpis.leads.delta),
      icon: UserPlus,
      accent: '#6B9D3E',
      spark: kpis.leads.trend,
    },
    {
      label: 'Cost / lead',
      // CPL is lower-is-better; dir flips meaning.
      value: fmtCurrency(kpis.cpl.value),
      delta: deltaString(kpis.cpl.delta),
      dir: dirFromDelta(kpis.cpl.delta, true),
      icon: Target,
      accent: bandAccent(kpis.cpl.band) ?? '#0080ff',
      spark: kpis.cpl.trend,
    },
  ]

  return (
    <div
      className="ma-kpi-row"
      style={{ gridTemplateColumns: 'repeat(6, 1fr)', marginBottom: 28 }}
    >
      {tiles.map(t => (
        <MAKPI key={t.label} {...t} />
      ))}
    </div>
  )
}
