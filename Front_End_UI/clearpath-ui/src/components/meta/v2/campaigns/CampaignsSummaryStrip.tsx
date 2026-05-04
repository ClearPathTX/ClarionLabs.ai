import { useEffect, useState } from 'react'
import {
  DollarSign,
  Megaphone,
  Target,
  TrendingUp,
  UserPlus,
  type LucideIcon,
  Minus,
  TrendingDown,
} from 'lucide-react'
import { metaAdsApi, type MetaKPIResponse } from '../../../../services/metaAdsApi'

interface Props {
  accountId?: string
  days: number
  /** Placement filter — passed through to API calls when present. */
  placement?: string
  /** Device filter — passed through to API calls when present. */
  device?: string
  refreshNonce?: number
}

interface Stat {
  label: string
  value: string
  icon: LucideIcon
  delta?: string
  dir?: 'up' | 'down' | 'none'
  total?: string
}

const fmtCurrency = (n: number): string =>
  n >= 1_000_000
    ? `$${(n / 1_000_000).toFixed(2)}M`
    : n >= 10_000
      ? `$${(n / 1000).toFixed(1)}K`
      : `$${n.toLocaleString(undefined, { maximumFractionDigits: 0 })}`

const Card = ({ stat }: { stat: Stat }) => {
  const Icon = stat.icon
  const DeltaIcon = stat.dir === 'up' ? TrendingUp : stat.dir === 'down' ? TrendingDown : Minus
  const deltaClass =
    stat.dir === 'up' ? 'ma-up' : stat.dir === 'down' ? 'ma-down' : 'ma-muted'
  return (
    <div className="ma-panel" style={{ padding: 16 }}>
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'flex-start',
          marginBottom: 8,
        }}
      >
        <div className="ma-kpi-label">{stat.label}</div>
        <Icon size={14} style={{ color: 'var(--ink-mute)' }} />
      </div>
      <div
        className="ma-mono"
        style={{
          fontSize: 22,
          color: 'var(--ink)',
          fontWeight: 600,
          letterSpacing: '-0.02em',
        }}
      >
        {stat.value}
        {stat.total !== undefined && (
          <span style={{ color: 'var(--ink-mute)', fontSize: 14, fontWeight: 400 }}>
            {' '}/ {stat.total}
          </span>
        )}
      </div>
      {stat.delta && (
        <div className={`ma-kpi-delta ${deltaClass}`} style={{ marginTop: 4 }}>
          <DeltaIcon size={11} />
          {stat.delta}
        </div>
      )}
    </div>
  )
}

export const CampaignsSummaryStrip = ({ accountId, days, refreshNonce }: Props) => {
  const [kpis, setKpis] = useState<MetaKPIResponse | null>(null)
  const [activeCount, setActiveCount] = useState(0)
  const [totalCount, setTotalCount] = useState(0)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    Promise.all([
      metaAdsApi.getKPIs({ account_id: accountId || undefined, days }),
      metaAdsApi.getCampaigns({ account_id: accountId || undefined, days }),
    ])
      .then(([k, campaigns]) => {
        if (cancelled) return
        setKpis(k)
        setActiveCount(campaigns.filter(c => c.status === 'ACTIVE').length)
        setTotalCount(campaigns.length)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Campaigns summary load failed', err)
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
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(5, 1fr)',
          gap: 12,
          marginBottom: 22,
        }}
      >
        {Array.from({ length: 5 }).map((_, i) => (
          <div key={i} className="ma-panel" style={{ padding: 16, height: 96 }} />
        ))}
      </div>
    )
  }

  if (!kpis) return null

  const deltaStr = (d: number, unit: '%' | 'pp' = '%'): string =>
    `${d >= 0 ? '+' : ''}${d.toFixed(1)}${unit}`

  const stats: Stat[] = [
    {
      label: 'Active · 30d',
      value: String(activeCount),
      total: String(totalCount),
      icon: Megaphone,
    },
    {
      label: `Total spend · ${days}d`,
      value: fmtCurrency(kpis.spend.value),
      delta: deltaStr(kpis.spend.delta),
      dir: kpis.spend.delta >= 0 ? 'up' : 'down',
      icon: DollarSign,
    },
    {
      label: `Total leads · ${days}d`,
      value: kpis.leads.value.toLocaleString(undefined, { maximumFractionDigits: 0 }),
      delta: deltaStr(kpis.leads.delta),
      dir: kpis.leads.delta >= 0 ? 'up' : 'down',
      icon: UserPlus,
    },
    {
      label: 'Avg CPL',
      value: kpis.cpl.value > 0 ? fmtCurrency(kpis.cpl.value) : '—',
      delta: deltaStr(kpis.cpl.delta),
      // CPL is lower-is-better
      dir: kpis.cpl.delta <= 0 ? 'up' : 'down',
      icon: Target,
    },
    {
      label: 'CTR',
      value: `${kpis.ctr.value.toFixed(2)}%`,
      delta: deltaStr(kpis.ctr.delta, 'pp'),
      dir: kpis.ctr.delta >= 0 ? 'up' : 'down',
      icon: TrendingUp,
    },
  ]

  return (
    <div
      style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(5, 1fr)',
        gap: 12,
        marginBottom: 22,
      }}
    >
      {stats.map(s => (
        <Card key={s.label} stat={s} />
      ))}
    </div>
  )
}
