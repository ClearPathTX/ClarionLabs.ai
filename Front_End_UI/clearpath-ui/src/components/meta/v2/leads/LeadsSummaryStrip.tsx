import { useEffect, useState } from 'react'
import { Minus, TrendingUp, UserCheck, UserPlus } from 'lucide-react'
import {
  metaDashboardV2Api,
  type LeadSummary,
} from '../../../../services/metaDashboardV2Api'
import { type MetaScope, scopeWindowLabel } from '../scope'

interface Props {
  scope: MetaScope
  refreshNonce?: number
}

type Tone = 'ink' | 'accent' | 'success' | 'mute'

const toneColor = (tone: Tone): string => {
  switch (tone) {
    case 'accent':
      return 'var(--accent)'
    case 'success':
      return 'var(--accent)'
    case 'mute':
      return 'var(--ink-mute)'
    case 'ink':
    default:
      return 'var(--ink)'
  }
}

export const LeadsSummaryStrip = ({ scope, refreshNonce }: Props) => {
  const [sum, setSum] = useState<LeadSummary | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    metaDashboardV2Api
      .getLeadSummary({ ...scope })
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
  }, [scope, refreshNonce])

  if (loading && !sum) {
    return (
      <div className="ma-leads-kpis">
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

  const stats: Array<{
    label: string
    value: number
    tone: Tone
    icon: typeof UserPlus
    sub: string
  }> = [
    {
      label: `New · ${scopeWindowLabel(scope)}`,
      value: sum.new_count,
      tone: 'ink',
      icon: UserPlus,
      sub: `${sum.total_count} total`,
    },
    {
      label: 'Qualified',
      value: sum.qualified_count,
      tone: 'accent',
      icon: UserCheck,
      sub:
        sum.total_count > 0
          ? `${((sum.qualified_count / sum.total_count) * 100).toFixed(0)}% of total`
          : '—',
    },
    {
      label: 'Admitted',
      value: sum.admitted_count,
      tone: 'success',
      icon: TrendingUp,
      sub: sum.qualified_count > 0 ? `${admitRate.toFixed(0)}% admit rate` : '—',
    },
    {
      label: 'Disqualified',
      value: sum.disqualified_count,
      tone: 'mute',
      icon: Minus,
      sub: sum.total_count > 0
        ? `${((sum.disqualified_count / sum.total_count) * 100).toFixed(0)}% of total`
        : '—',
    },
  ]

  return (
    <div className="ma-leads-kpis">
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
              <Icon size={14} color="var(--ink-mute)" />
            </div>
            <div
              className="ma-mono"
              style={{
                fontSize: 22,
                color: toneColor(s.tone),
                fontWeight: 600,
                marginTop: 6,
                letterSpacing: '-0.015em',
              }}
            >
              {s.value}
            </div>
            <div style={{ fontSize: 10.5, color: 'var(--ink-mute)', marginTop: 2 }}>
              {s.sub}
            </div>
          </div>
        )
      })}
    </div>
  )
}
