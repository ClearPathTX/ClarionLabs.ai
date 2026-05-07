import { useEffect, useState } from 'react'
import { Activity, ChevronDown, ChevronUp } from 'lucide-react'
import {
  metaDashboardV2Api,
  type HealthResponse,
} from '../../../../services/metaDashboardV2Api'

interface Props {
  accountId?: string
  days: number
  refreshNonce?: number
}

const SCORE_FORMULA =
  'Score = 0.3 × pacing + 0.3 × CPL outliers + 0.2 × frequency + 0.2 × CPL consistency'

const ScoreAxis = ({
  label,
  score,
  explainer,
}: {
  label: string
  score: number
  explainer: string
}) => (
  <div title={explainer}>
    <div
      style={{
        fontSize: 10.5,
        letterSpacing: '0.12em',
        textTransform: 'uppercase',
        color: 'var(--ink-mute)',
        fontWeight: 600,
      }}
    >
      {label}
    </div>
    <div
      style={{
        fontFamily: 'var(--f-mono)',
        fontSize: 22,
        color: 'var(--ink)',
        fontWeight: 600,
        marginTop: 2,
      }}
    >
      {score}
      <span style={{ fontSize: 12, color: 'var(--ink-mute)', fontWeight: 400 }}>
        /100
      </span>
    </div>
    <div
      style={{
        fontSize: 11,
        color: 'var(--ink-soft)',
        lineHeight: 1.45,
        marginTop: 6,
      }}
    >
      {explainer}
    </div>
  </div>
)

export const AccountHealthHero = ({ accountId, days, refreshNonce }: Props) => {
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [showBreakdown, setShowBreakdown] = useState(false)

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
        <button
          className="ma-btn ma-btn-ghost"
          type="button"
          onClick={() => setShowBreakdown(s => !s)}
          title={SCORE_FORMULA}
          aria-expanded={showBreakdown}
        >
          {showBreakdown ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
          {showBreakdown ? 'Hide breakdown' : 'How is this scored?'}
        </button>
      </div>
      {showBreakdown && (
        <div
          style={{
            gridColumn: '1 / -1',
            marginTop: 16,
            padding: '16px 18px',
            background: 'var(--surface-2)',
            borderRadius: 'var(--r-md)',
            border: '1px solid var(--hairline)',
            display: 'grid',
            gridTemplateColumns: 'repeat(4, 1fr)',
            gap: 20,
          }}
        >
          <ScoreAxis
            label="Pacing"
            score={health.pacing_score}
            explainer="Mean delivery rate across active campaigns. 100 means every campaign is on or over its expected daily spend; below 70 = under-delivering. For CBO campaigns we read the campaign's daily/lifetime budget; for ABO campaigns (Meta's default) we sum the budgets across the campaign's ad sets."
          />
          <ScoreAxis
            label="CPL outliers"
            score={health.cpl_score}
            explainer="Penalises campaigns whose CPL is more than 2× the account median. Lower score = more outliers dragging the average."
          />
          <ScoreAxis
            label="Frequency"
            score={health.frequency_score}
            explainer="Degrades above an avg frequency of 3.0. High frequency = audience saturation risk."
          />
          <ScoreAxis
            label="CPL consistency"
            score={health.roas_score}
            explainer="Coefficient of variation across per-campaign CPL. Higher score = more consistent performance. (Used as a ROAS proxy since conversion-value isn't synced.)"
          />
        </div>
      )}
    </div>
  )
}
