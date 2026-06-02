import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  Repeat,
  Sparkles,
  FlagTriangleRight,
  TrendingDown,
  ArrowRight,
  type LucideIcon,
} from 'lucide-react'
import {
  metaDashboardV2Api,
  type InsightCard,
} from '../../../../services/metaDashboardV2Api'
import type { MetaScope } from '../scope'

interface Props {
  scope: MetaScope
  refreshNonce?: number
}

const ICON_MAP: Record<string, LucideIcon> = {
  'alert-triangle': AlertTriangle,
  repeat: Repeat,
  sparkles: Sparkles,
  'flag-triangle-right': FlagTriangleRight,
  'trending-down': TrendingDown,
}

export const InsightsRail = ({ scope, refreshNonce }: Props) => {
  const [cards, setCards] = useState<InsightCard[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    metaDashboardV2Api
      .getInsights({ ...scope, limit: 4 })
      .then(c => {
        if (!cancelled) setCards(c)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Meta insights load failed', err)
        setError('Could not load insights')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [scope, refreshNonce])

  if (loading) return null
  if (error || cards.length === 0) return null

  return (
    <>
      <div className="ma-sec-head" style={{ marginTop: 24 }}>
        <h2>Needs attention</h2>
        <div className="ma-sec-rule" />
        <p>Ranked by impact</p>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 12 }}>
        {cards.map((c, idx) => {
          const Icon = ICON_MAP[c.icon] || AlertTriangle
          return (
            <div key={idx} className={`ma-insight ma-insight-${c.kind}`}>
              <div className="ma-insight-icon">
                <Icon size={16} />
              </div>
              <div className="ma-insight-body">
                <div className="ma-insight-title">{c.title}</div>
                <p className="ma-insight-desc">{c.description}</p>
                <div className="ma-insight-meta">
                  {c.tags.map((m, j) => (
                    <span key={j}>
                      {m}
                      {j < c.tags.length - 1 && (
                        <span style={{ marginLeft: 10, opacity: 0.4 }}>·</span>
                      )}
                    </span>
                  ))}
                </div>
              </div>
              {c.cta_label && (
                <button className="ma-insight-cta" type="button">
                  {c.cta_label}
                  <ArrowRight size={11} />
                </button>
              )}
            </div>
          )
        })}
      </div>
    </>
  )
}
