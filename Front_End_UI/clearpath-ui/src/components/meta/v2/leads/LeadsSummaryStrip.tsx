import { useEffect, useState } from 'react'
import { Minus, TrendingUp, UserCheck, UserPlus } from 'lucide-react'
import {
  metaDashboardV2Api,
  type LeadSummary,
} from '../../../../services/metaDashboardV2Api'

interface Props {
  days: number
  refreshNonce?: number
}

export const LeadsSummaryStrip = ({ days, refreshNonce }: Props) => {
  const [sum, setSum] = useState<LeadSummary | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    metaDashboardV2Api
      .getLeadSummary({ days })
      .then(s => {
        if (!cancelled) setSum(s)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Lead summary load failed', err)
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [days, refreshNonce])

  if (loading && !sum) {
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
  if (!sum) return null

  const admitRate =
    sum.qualified_count > 0
      ? (sum.admitted_count / sum.qualified_count) * 100
      : 0

  const stats = [
    {
      label: `New · ${days}d`,
      value: sum.new_count,
      color: '#fff',
      icon: UserPlus,
      sub: `${sum.total_count} total`,
    },
    {
      label: 'Qualified',
      value: sum.qualified_count,
      color: '#00e6e6',
      icon: UserCheck,
      sub:
        sum.total_count > 0
          ? `${((sum.qualified_count / sum.total_count) * 100).toFixed(0)}% of total`
          : '—',
    },
    {
      label: 'Admitted',
      value: sum.admitted_count,
      color: '#9ccc65',
      icon: TrendingUp,
      sub: sum.qualified_count > 0 ? `${admitRate.toFixed(0)}% admit rate` : '—',
    },
    {
      label: 'Disqualified',
      value: sum.disqualified_count,
      color: '#8b95a5',
      icon: Minus,
      sub: sum.total_count > 0
        ? `${((sum.disqualified_count / sum.total_count) * 100).toFixed(0)}% of total`
        : '—',
    },
  ]

  return (
    <div
      style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(4, 1fr)',
        gap: 12,
        marginBottom: 22,
      }}
    >
      {stats.map(s => {
        const Icon = s.icon
        return (
          <div key={s.label} className="ma-panel" style={{ padding: 16 }}>
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'flex-start',
              }}
            >
              <div className="ma-kpi-label">{s.label}</div>
              <Icon size={14} color="#8b95a5" />
            </div>
            <div
              className="ma-mono"
              style={{
                fontSize: 22,
                color: s.color,
                fontWeight: 600,
                marginTop: 6,
                letterSpacing: '-0.015em',
              }}
            >
              {s.value}
            </div>
            <div style={{ fontSize: 10.5, color: '#8b95a5', marginTop: 2 }}>{s.sub}</div>
          </div>
        )
      })}
    </div>
  )
}
