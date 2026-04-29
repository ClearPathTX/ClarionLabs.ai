import { McIcon } from './McIcon'
import { ClarionMark } from '../brand/ClarionMark'
import type {
  AdsInsight,
  AdsInsightsResponse,
  AdsRecommendedAction,
  BriefSeverity,
} from '../../services/commandCenterApi'

/* ============================================================
 * McAdsInsights — full-width strip below the Console + Brief row.
 * ------------------------------------------------------------
 * Surfaces Clarion's already-generated weekly takeaways from
 * synth_report_takeaways, filtered to ads-focused report types
 * (combined > google_ads > meta_ads). Two-column layout inside:
 *
 *   ┌─ Insights ─────────────────┬─ Recommended actions ────┐
 *   │ • Insight card (severity)  │ • Action (priority pill) │
 *   │ ...                        │ ...                      │
 *   └────────────────────────────┴──────────────────────────┘
 *
 * Both halves are clickable: insight click seeds Clarion with
 * "Tell me more about this insight: <title>"; action click seeds
 * "Walk me through how to <action>". Empty state directs the user
 * to SynthReport to generate one.
 * ============================================================ */

export interface McAdsInsightsProps {
  data: AdsInsightsResponse | null
  loading?: boolean
  /** Seed Clarion with a question. */
  onAsk: (query: string) => void
  /** Open the full SynthReport page. */
  onOpenSynth: () => void
}

const SEVERITY_LABEL: Record<BriefSeverity, string> = {
  info: 'Info',
  watch: 'Watch',
  urgent: 'Urgent',
}

const REPORT_TYPE_LABEL: Record<string, string> = {
  combined: 'All ad platforms',
  merged: 'Google + Meta',
  google_ads: 'Google Ads',
  meta_ads: 'Meta Ads',
}

function formatGeneratedAt(iso: string | null): string {
  if (!iso) return 'Generated weekly'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return 'Generated weekly'
  const diffDays = Math.max(0, Math.floor((Date.now() - d.getTime()) / (24 * 60 * 60 * 1000)))
  if (diffDays === 0) return 'Generated today'
  if (diffDays === 1) return 'Generated yesterday'
  return `Generated ${diffDays}d ago`
}

/** synth_takeaways stores priority as either an integer (1..N) or a
 *  string ("HIGH"/"MEDIUM"/"LOW"). Normalize to an integer for the pill
 *  rendering. Unknown shapes default to mid-priority. */
function normalizePriority(p: unknown): number {
  if (typeof p === 'number' && Number.isFinite(p)) return Math.max(1, Math.floor(p))
  if (typeof p === 'string') {
    const u = p.trim().toUpperCase()
    if (u === 'HIGH' || u === 'P1' || u === '1') return 1
    if (u === 'MEDIUM' || u === 'MED' || u === 'P2' || u === '2') return 2
    if (u === 'LOW' || u === 'P3' || u === '3') return 3
  }
  return 2
}

function priorityPill(p: unknown): string {
  const n = normalizePriority(p)
  if (n <= 1) return 'P1'
  if (n === 2) return 'P2'
  return 'P3'
}

function priorityTone(p: unknown): 'urgent' | 'watch' | 'info' {
  const n = normalizePriority(p)
  if (n <= 1) return 'urgent'
  if (n === 2) return 'watch'
  return 'info'
}

function InsightCard({
  insight,
  onAsk,
}: {
  insight: AdsInsight
  onAsk: (q: string) => void
}) {
  const severity = (insight.severity || 'info') as BriefSeverity
  return (
    <button
      type="button"
      className="mc-ads-insight-card"
      data-severity={severity}
      onClick={() => onAsk(`Tell me more about this insight: ${insight.title}`)}
      title={insight.title}
    >
      <div className="mc-ads-insight-head">
        <span className="mc-ads-insight-eyebrow">{insight.category || 'Insight'}</span>
        <span className="mc-ads-insight-severity" data-severity={severity}>
          <span className="mc-ads-insight-severity-dot" />
          {SEVERITY_LABEL[severity]}
        </span>
      </div>
      <h4 className="mc-ads-insight-title">{insight.title}</h4>
      <p className="mc-ads-insight-body">{insight.body}</p>
    </button>
  )
}

function ActionCard({
  action,
  onAsk,
}: {
  action: AdsRecommendedAction
  onAsk: (q: string) => void
}) {
  const tone = priorityTone(action.priority)
  return (
    <button
      type="button"
      className="mc-ads-action-card"
      data-tone={tone}
      onClick={() => onAsk(`Walk me through how to: ${action.action}`)}
      title={action.action}
    >
      <div className="mc-ads-action-head">
        <span className="mc-ads-action-priority" data-tone={tone}>
          {/* Pulsing dot — only on P1/urgent actions. CSS-only via the
              [data-tone="urgent"]::before rule. */}
          <span className="mc-ads-action-priority-dot" aria-hidden />
          {priorityPill(action.priority)}
        </span>
        <span className="mc-ads-action-timeline">{action.timeline || ''}</span>
      </div>
      <div className="mc-ads-action-text">{action.action}</div>
      {action.impact && <div className="mc-ads-action-impact">{action.impact}</div>}
    </button>
  )
}

function SkeletonCard() {
  return <div className="mc-ads-skeleton-card" aria-hidden />
}

export function McAdsInsights({
  data,
  loading,
  onAsk,
  onOpenSynth,
}: McAdsInsightsProps) {
  if (loading) {
    return (
      <section className="mc-ads-insights" aria-busy aria-label="Clarion's ads insights">
        <header className="mc-ads-insights-head">
          <div className="mc-ads-insights-head-left">
            <div className="mc-ads-insights-mark" aria-hidden>
              <ClarionMark ink="var(--ink)" />
            </div>
            <div>
              <div className="mc-ads-insights-eyebrow">Clarion's ads insights</div>
              <h3 className="mc-ads-insights-title">Loading…</h3>
            </div>
          </div>
        </header>
        <div className="mc-ads-insights-grid">
          <div className="mc-ads-insights-col">
            <SkeletonCard />
            <SkeletonCard />
            <SkeletonCard />
          </div>
          <div className="mc-ads-insights-col">
            <SkeletonCard />
            <SkeletonCard />
            <SkeletonCard />
          </div>
        </div>
      </section>
    )
  }

  if (!data || data.state !== 'ready' || (data.insights.length === 0 && data.recommended_actions.length === 0)) {
    return (
      <section className="mc-ads-insights mc-ads-insights-empty" aria-label="Clarion's ads insights — empty">
        <div className="mc-ads-empty-card">
          <div className="mc-ads-empty-mark" aria-hidden>
            <ClarionMark ink="var(--ink)" />
          </div>
          <div className="mc-ads-empty-body">
            <div className="mc-ads-insights-eyebrow">Clarion's ads insights</div>
            <h3 className="mc-ads-empty-title">No fresh insights yet</h3>
            <p className="mc-ads-empty-text">
              Clarion produces ads insights every Monday from your last 30 days
              of campaign data. Generate one now in SynthReport, or ask Clarion
              directly above.
            </p>
            <button
              type="button"
              className="mc-ads-insights-cta"
              onClick={onOpenSynth}
            >
              <McIcon name="sparkles" size={12} />
              Generate now in SynthReport
              <McIcon name="chevron-right" size={12} />
            </button>
          </div>
        </div>
      </section>
    )
  }

  // Cap each column at 6 entries so a verbose week doesn't make the panel huge.
  const insights = data.insights.slice(0, 6)
  const actions = (data.recommended_actions || [])
    .slice()
    .sort((a, b) => normalizePriority(a.priority) - normalizePriority(b.priority))
    .slice(0, 6)

  const reportLabel = data.report_type ? REPORT_TYPE_LABEL[data.report_type] || 'Ads' : 'Ads'

  return (
    <section className="mc-ads-insights" aria-label="Clarion's ads insights">
      <header className="mc-ads-insights-head">
        <div className="mc-ads-insights-head-left">
          <div className="mc-ads-insights-mark" aria-hidden>
            <ClarionMark ink="var(--ink)" />
          </div>
          <div>
            <div className="mc-ads-insights-eyebrow">
              Clarion's ads insights · {reportLabel}
            </div>
            <h3 className="mc-ads-insights-title">
              {insights.length} insight{insights.length !== 1 ? 's' : ''} ·{' '}
              {actions.length} recommended action{actions.length !== 1 ? 's' : ''}
            </h3>
          </div>
        </div>
        <div className="mc-ads-insights-meta">
          <span>{formatGeneratedAt(data.generated_at)}</span>
          <button
            type="button"
            className="mc-ads-insights-open-synth"
            onClick={onOpenSynth}
          >
            Open SynthReport
            <McIcon name="chevron-right" size={11} />
          </button>
        </div>
      </header>

      <div className="mc-ads-insights-grid">
        <div className="mc-ads-insights-col">
          <div className="mc-ads-insights-col-label">Insights</div>
          {insights.length === 0 ? (
            <div className="mc-ads-insights-col-empty">No insights this week.</div>
          ) : (
            insights.map((ins, i) => (
              <InsightCard key={`ins-${i}`} insight={ins} onAsk={onAsk} />
            ))
          )}
        </div>
        <div className="mc-ads-insights-col">
          <div className="mc-ads-insights-col-label">Recommended actions</div>
          {actions.length === 0 ? (
            <div className="mc-ads-insights-col-empty">No recommended actions this week.</div>
          ) : (
            actions.map((act, i) => (
              <ActionCard key={`act-${i}`} action={act} onAsk={onAsk} />
            ))
          )}
        </div>
      </div>
    </section>
  )
}

export default McAdsInsights
