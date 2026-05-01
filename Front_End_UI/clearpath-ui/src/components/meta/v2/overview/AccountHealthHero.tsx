import { useEffect, useState } from 'react'
import { Activity, ExternalLink, Wand2 } from 'lucide-react'
import {
  metaDashboardV2Api,
  type HealthResponse,
} from '../../../../services/metaDashboardV2Api'

interface Props {
  accountId?: string
  days: number
  refreshNonce?: number
}

export const AccountHealthHero = ({ accountId, days, refreshNonce }: Props) => {
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    metaDashboardV2Api
      .getHealth({ account_id: accountId || undefined, days })
      .then(h => {
        if (!cancelled) setHealth(h)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Meta health load failed', err)
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, refreshNonce])

  if (loading || !health) return null
  // Hide when there's nothing useful to surface
  if (health.score === 0 && health.critical_count === 0 && health.warn_count === 0) {
    return null
  }

  const issuesLine =
    health.critical_count || health.warn_count
      ? `${health.critical_count + health.warn_count} issue${health.critical_count + health.warn_count === 1 ? '' : 's'} costing an est.`
      : 'All systems green — no flagged issues right now.'

  return (
    <div className="ma-hero">
      <div className="ma-hero-bg" />
      <div className="ma-hero-left">
        <div className="ma-hero-icon">
          <Activity size={28} />
        </div>
        <div>
          <div className="ma-hero-eyebrow">
            Account Health ·{' '}
            <b style={{ color: '#fff' }}>{health.score}/100</b> · {health.score_label}
          </div>
          <div className="ma-hero-title">
            <span>{issuesLine}</span>
            {health.total_weekly_cost_at_risk_usd > 0 && (
              <span className="ma-grad-text">
                ${health.total_weekly_cost_at_risk_usd.toLocaleString()}
                /week
              </span>
            )}
            {(health.critical_count > 0 || health.warn_count > 0) && (
              <span className="ma-hero-subchips">
                {health.critical_count > 0 && (
                  <span className="ma-pill ma-pill-err">
                    <span className="ma-chip-dot" />
                    {health.critical_count} critical
                  </span>
                )}
                {health.warn_count > 0 && (
                  <span className="ma-pill ma-pill-warn">
                    <span className="ma-chip-dot" />
                    {health.warn_count} warning{health.warn_count === 1 ? '' : 's'}
                  </span>
                )}
              </span>
            )}
          </div>
          {health.top_issue && (
            <div className="ma-hero-sub">
              Top driver: <b>{health.top_issue.scope}</b> is{' '}
              {health.top_issue.description}. Fix now to recover ~$
              {health.top_issue.weekly_impact_usd.toLocaleString()}/week.
            </div>
          )}
          {!health.top_issue && (
            <div
              className="ma-hero-sub"
              title={`pacing ${health.pacing_score} · cpl ${health.cpl_score} · freq ${health.frequency_score} · roas ${health.roas_score}`}
            >
              Pacing, frequency, CPL, and ROAS-consistency are all within band.
            </div>
          )}
        </div>
      </div>
      <div className="ma-hero-actions">
        <button className="ma-btn ma-btn-ghost" type="button">
          <ExternalLink size={12} />
          View report
        </button>
        <button className="ma-btn ma-btn-primary" type="button">
          <Wand2 size={12} />
          Auto-fix all
        </button>
      </div>
    </div>
  )
}
