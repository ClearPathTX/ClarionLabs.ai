import { useEffect, useState } from 'react'
import {
  DollarSign,
  Eye,
  MousePointerClick,
  Target,
  CheckCircle2,
  Activity,
  TrendingUp,
} from 'lucide-react'
import {
  googleAdsDashboardApi,
  type GoogleAdsKPIs,
} from '../../../../services/googleAdsDashboardApi'
import { GAKPI } from '../shared/GAKPI'
import { PanelError } from '../shared/PanelStates'
import { buildOptions, type PanelProps } from '../shared/panelOptions'
import {
  fmtCurrency,
  fmtCompact,
  fmtPct,
  fmtX,
  dirFromDelta,
  fmtDelta,
} from '../shared/format'
import { bandAccent } from '../../../../utils/benchmarkBand'

export const ExecutiveKPIGrid = (scope: PanelProps) => {
  const [kpis, setKpis] = useState<GoogleAdsKPIs | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getKPIs(buildOptions(scope))
      .then(k => {
        if (!cancelled) setKpis(k)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Google Ads KPIs load failed', err)
          setError('Could not load KPIs')
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    scope.customerId,
    scope.campaignId,
    scope.adGroupId,
    scope.adId,
    scope.days,
    scope.startDate,
    scope.endDate,
    scope.refreshNonce,
  ])

  if (loading && !kpis) {
    return (
      <div
        className="gads-kpi-row"
        style={{ gridTemplateColumns: 'repeat(4, 1fr)', marginBottom: 28 }}
      >
        {Array.from({ length: 8 }).map((_, i) => (
          <div key={i} className="gads-skeleton" style={{ height: 108 }} />
        ))}
      </div>
    )
  }
  if (error || !kpis) {
    return <PanelError message={error ?? 'No KPI data available.'} />
  }

  const tiles = [
    {
      label: 'Spend',
      value: fmtCurrency(kpis.spend.value),
      delta: fmtDelta(kpis.spend.delta),
      dir: dirFromDelta(kpis.spend.delta),
      icon: DollarSign,
      accent: 'var(--accent)',
    },
    {
      label: 'Clicks',
      value: fmtCompact(kpis.clicks.value),
      delta: fmtDelta(kpis.clicks.delta),
      dir: dirFromDelta(kpis.clicks.delta),
      icon: MousePointerClick,
      accent: 'var(--accent)',
    },
    {
      label: 'Impressions',
      value: fmtCompact(kpis.impressions.value),
      delta: fmtDelta(kpis.impressions.delta),
      dir: dirFromDelta(kpis.impressions.delta),
      icon: Eye,
      accent: 'var(--accent)',
    },
    {
      label: 'CTR',
      value: fmtPct(kpis.ctr.value),
      delta: fmtDelta(kpis.ctr.delta, 'pp'),
      dir: dirFromDelta(kpis.ctr.delta),
      icon: Activity,
      // Epic 12 — benchmark band overrides the accent when present.
      accent: bandAccent(kpis.ctr.band) ?? 'var(--accent)',
    },
    {
      label: 'CPC',
      value: kpis.cpc.value === 0 ? '—' : `$${kpis.cpc.value.toFixed(2)}`,
      delta: fmtDelta(kpis.cpc.delta),
      dir: dirFromDelta(kpis.cpc.delta, true),
      icon: DollarSign,
      accent: bandAccent(kpis.cpc.band) ?? 'var(--accent-2)',
    },
    {
      label: 'Conversions',
      value: fmtCompact(kpis.conversions.value),
      delta: fmtDelta(kpis.conversions.delta),
      dir: dirFromDelta(kpis.conversions.delta),
      icon: CheckCircle2,
      accent: 'var(--ok)',
    },
    {
      label: 'Cost / Conv',
      value:
        kpis.cost_per_conversion.value === 0
          ? '—'
          : fmtCurrency(kpis.cost_per_conversion.value),
      delta: fmtDelta(kpis.cost_per_conversion.delta),
      dir: dirFromDelta(kpis.cost_per_conversion.delta, true),
      icon: Target,
      accent: bandAccent(kpis.cost_per_conversion.band) ?? 'var(--accent-2)',
    },
    {
      label: 'ROAS',
      value: kpis.roas.value === 0 ? '—' : fmtX(kpis.roas.value),
      delta: fmtDelta(kpis.roas.delta),
      dir: dirFromDelta(kpis.roas.delta),
      icon: TrendingUp,
      accent: bandAccent(kpis.roas.band) ?? 'var(--ok)',
    },
  ]

  return (
    <div
      className="gads-kpi-row"
      style={{ gridTemplateColumns: 'repeat(4, 1fr)', marginBottom: 28 }}
    >
      {tiles.map(t => (
        <GAKPI key={t.label} {...t} />
      ))}
    </div>
  )
}
