import { McIcon } from './McIcon'
import { ClarionMark } from '../brand/ClarionMark'
import { FacilityPill } from './FacilityPill'
import type {
  AdsInsight,
  AdsInsightsResponse,
  AdsRecommendedAction,
  BriefSeverity,
} from '../../services/commandCenterApi'

/* ============================================================
 * McAdsInsights — Signal preview slab on the Command Center hero.
 * ------------------------------------------------------------
 * Dashboard role: an *overview* of Clarion's read on the business
 * that nudges users into the Pulse view (the Signal page) for the
 * full picture — every insight, every recommended action, daily
 * briefings across Google / Meta / Salesforce.
 *
 * Layout (one slab, three rows):
 *   ┌─ Header: brand mark · eyebrow · summary line · Open Pulse pill ─┐
 *   ├─ Stat row: Urgent · Insights · Actions · Sources               ─┤
 *   ├─ Two teaser cards (top insight + top action) ─────────────────  ─┤
 *   └─ Foot: full-width Open Pulse CTA + caption                     ─┘
 *
 * Every interactive element routes to onOpenPulse — the dashboard
 * only ever shows a teaser. The full-fidelity surface is McPulseView.
 * The empty state still offers SynthReport as a generation entry
 * point for users who haven't produced a weekly read yet.
 * ============================================================ */

export interface McAdsInsightsProps {
  data: AdsInsightsResponse | null
  loading?: boolean
  /** Seed Clarion with a question. Optional `ctx` carries grounding ids
   *  (briefId / takeawayId) so the analyst can pull the original artifact
   *  and expand on it rather than re-deriving from raw data. */
  onAsk: (
    query: string,
    ctx?: { briefId?: number | null; takeawayId?: number | null }
  ) => void
  /** Open the Pulse / Signal view — the primary (and only) CTA, including
   *  on the empty state. SynthReport isn't a manual entry point for end
   *  users, so the empty state no longer offers it. */
  onOpenPulse: () => void
}

const SEVERITY_LABEL: Record<BriefSeverity, string> = {
  info: 'Info',
  watch: 'Watch',
  urgent: 'Urgent',
}

const SEVERITY_RANK: Record<BriefSeverity, number> = {
  urgent: 0,
  watch: 1,
  info: 2,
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

function pickFeaturedInsight(insights: AdsInsight[]): AdsInsight | null {
  if (insights.length === 0) return null
  return [...insights].sort((a, b) => {
    const ra = SEVERITY_RANK[(a.severity || 'info') as BriefSeverity] ?? 9
    const rb = SEVERITY_RANK[(b.severity || 'info') as BriefSeverity] ?? 9
    return ra - rb
  })[0]
}

function pickFeaturedAction(actions: AdsRecommendedAction[]): AdsRecommendedAction | null {
  if (actions.length === 0) return null
  return [...actions].sort(
    (a, b) => normalizePriority(a.priority) - normalizePriority(b.priority)
  )[0]
}

function countBySeverity(insights: AdsInsight[]) {
  const counts: Record<BriefSeverity, number> = { info: 0, watch: 0, urgent: 0 }
  for (const i of insights) {
    const s = (i.severity || 'info') as BriefSeverity
    counts[s] = (counts[s] ?? 0) + 1
  }
  return counts
}

export function McAdsInsights({
  data,
  loading,
  onAsk,
  onOpenPulse,
}: McAdsInsightsProps) {
  if (loading) {
    return (
      <section className="mc-signal-preview" aria-busy aria-label="Clarion's signal — loading">
        <header className="mc-signal-preview-head">
          <div className="mc-signal-preview-head-left">
            <div className="mc-signal-preview-mark" aria-hidden>
              <ClarionMark ink="var(--ink)" />
            </div>
            <div>
              <div className="mc-signal-preview-eyebrow">Today's signal</div>
              <h3 className="mc-signal-preview-title">Reading the business…</h3>
            </div>
          </div>
        </header>
        <div className="mc-signal-stats">
          <div className="mc-signal-stat mc-signal-stat-skeleton" aria-hidden />
          <div className="mc-signal-stat mc-signal-stat-skeleton" aria-hidden />
          <div className="mc-signal-stat mc-signal-stat-skeleton" aria-hidden />
        </div>
        <div className="mc-signal-features">
          <div className="mc-signal-feature mc-signal-feature-skeleton" aria-hidden />
          <div className="mc-signal-feature mc-signal-feature-skeleton" aria-hidden />
        </div>
      </section>
    )
  }

  const isEmpty =
    !data ||
    data.state !== 'ready' ||
    (data.insights.length === 0 && (data.recommended_actions || []).length === 0)

  if (isEmpty) {
    return (
      <section
        className="mc-signal-preview mc-signal-preview-empty"
        aria-label="Clarion's signal — empty"
      >
        <div className="mc-signal-empty-card">
          <div className="mc-signal-empty-mark" aria-hidden>
            <ClarionMark ink="var(--ink)" />
          </div>
          <div className="mc-signal-empty-body">
            <div className="mc-signal-preview-eyebrow">Today's signal</div>
            <h3 className="mc-signal-empty-title">No fresh signal yet</h3>
            <p className="mc-signal-empty-text">
              Clarion produces a fresh read every Monday from your last 30 days
              of Google, Meta, and Salesforce activity. Open Pulse to check
              what's there so far.
            </p>
            <button
              type="button"
              className="mc-signal-cta mc-signal-cta-primary"
              onClick={onOpenPulse}
            >
              Open Pulse
              <McIcon name="chevron-right" size={12} />
            </button>
          </div>
        </div>
      </section>
    )
  }

  // Narrow: data is the ready response below this point.
  const insights = data!.insights
  const actions = data!.recommended_actions || []
  const sev = countBySeverity(insights)
  const featuredInsight = pickFeaturedInsight(insights)
  const featuredAction = pickFeaturedAction(actions)
  // Anchor for grounding: when the user clicks "Ask Clarion" on the
  // featured insight or action card, we forward the parent
  // synth_report_takeaways row id so Clarion expands on the original
  // takeaway instead of re-deriving from raw data.
  const takeawayId = data!.takeaway_id ?? null
  const reportLabel = data!.report_type
    ? REPORT_TYPE_LABEL[data!.report_type] || 'All ad platforms'
    : 'All ad platforms'

  // Header summary line — leads with urgent if any exist, else a calm read.
  const summaryLine =
    sev.urgent > 0
      ? `${sev.urgent} urgent · ${insights.length} insights · ${actions.length} actions`
      : `${insights.length} insights · ${actions.length} recommended actions`

  return (
    <section className="mc-signal-preview" aria-label="Clarion's signal — overview">
      <header className="mc-signal-preview-head">
        <div className="mc-signal-preview-head-left">
          <div className="mc-signal-preview-mark" aria-hidden>
            <ClarionMark ink="var(--ink)" />
          </div>
          <div>
            <div className="mc-signal-preview-eyebrow">
              Today's signal · {reportLabel}
            </div>
            <h3 className="mc-signal-preview-title">{summaryLine}</h3>
          </div>
        </div>
        <div className="mc-signal-preview-meta">
          <span className="mc-signal-preview-stamp">
            {formatGeneratedAt(data!.generated_at)}
          </span>
          <button
            type="button"
            className="mc-signal-cta mc-signal-cta-pill"
            onClick={onOpenPulse}
            aria-label="Open Pulse — full signal"
          >
            Open Pulse
            <McIcon name="chevron-right" size={11} />
          </button>
        </div>
      </header>

      <div className="mc-signal-stats" role="group" aria-label="Signal stats">
        <button
          type="button"
          className="mc-signal-stat"
          data-tone={sev.urgent > 0 ? 'urgent' : 'idle'}
          onClick={onOpenPulse}
        >
          <span className="mc-signal-stat-num">{sev.urgent}</span>
          <span className="mc-signal-stat-label">Urgent</span>
        </button>
        <button
          type="button"
          className="mc-signal-stat"
          data-tone="info"
          onClick={onOpenPulse}
        >
          <span className="mc-signal-stat-num">{insights.length}</span>
          <span className="mc-signal-stat-label">Insights</span>
        </button>
        <button
          type="button"
          className="mc-signal-stat"
          data-tone="watch"
          onClick={onOpenPulse}
        >
          <span className="mc-signal-stat-num">{actions.length}</span>
          <span className="mc-signal-stat-label">Recommended actions</span>
        </button>
      </div>

      <div className="mc-signal-features">
        {featuredInsight ? (
          <div
            className="mc-signal-feature"
            data-kind="insight"
            data-severity={(featuredInsight.severity || 'info') as BriefSeverity}
          >
            {/* Card body is the primary "open Pulse" target. The Ask Clarion
                pill below is a separate action — explicit and discoverable
                instead of the old hidden middle-click affordance. */}
            <button
              type="button"
              className="mc-signal-feature-body-btn"
              onClick={onOpenPulse}
              title="Open Pulse for the full insight"
            >
              <div className="mc-signal-feature-head">
                <span className="mc-signal-feature-eyebrow">
                  Top insight · {SEVERITY_LABEL[(featuredInsight.severity || 'info') as BriefSeverity]}
                </span>
                <FacilityPill facility={featuredInsight.facility} />
                <McIcon name="arrow-right" size={11} />
              </div>
              <h4 className="mc-signal-feature-title">{featuredInsight.title}</h4>
              <p className="mc-signal-feature-body">{featuredInsight.body}</p>
            </button>
            <div className="mc-signal-feature-foot">
              <button
                type="button"
                className="mc-signal-ask"
                onClick={() =>
                  onAsk(
                    `Expand on this insight from your weekly read: "${featuredInsight.title}". ${featuredInsight.body}`,
                    { takeawayId }
                  )
                }
              >
                <McIcon name="sparkles" size={11} />
                Ask Clarion
              </button>
            </div>
          </div>
        ) : (
          <div className="mc-signal-feature mc-signal-feature-empty">
            No insights this cycle.
          </div>
        )}

        {featuredAction ? (
          <div
            className="mc-signal-feature"
            data-kind="action"
            data-tone={priorityTone(featuredAction.priority)}
          >
            <button
              type="button"
              className="mc-signal-feature-body-btn"
              onClick={onOpenPulse}
              title="Open Pulse for the full action plan"
            >
              <div className="mc-signal-feature-head">
                <span className="mc-signal-feature-eyebrow">
                  Top action · {priorityPill(featuredAction.priority)}
                  {featuredAction.timeline ? ` · ${featuredAction.timeline}` : ''}
                </span>
                <FacilityPill facility={featuredAction.facility} />
                <McIcon name="arrow-right" size={11} />
              </div>
              <div className="mc-signal-feature-title">{featuredAction.action}</div>
              {featuredAction.impact && (
                <p className="mc-signal-feature-body">{featuredAction.impact}</p>
              )}
            </button>
            <div className="mc-signal-feature-foot">
              <button
                type="button"
                className="mc-signal-ask"
                onClick={() =>
                  onAsk(
                    `Walk me through how to act on this recommendation from your weekly read: ${featuredAction.action}`,
                    { takeawayId }
                  )
                }
              >
                <McIcon name="sparkles" size={11} />
                Ask Clarion
              </button>
            </div>
          </div>
        ) : (
          <div className="mc-signal-feature mc-signal-feature-empty">
            No recommended actions this cycle.
          </div>
        )}
      </div>

      <footer className="mc-signal-preview-foot">
        <span className="mc-signal-preview-foot-text">
          Pulse has the full picture — every insight, every recommended action,
          today's daily briefings across Google Ads, Meta Ads, and Salesforce.
        </span>
        <button
          type="button"
          className="mc-signal-cta mc-signal-cta-block"
          onClick={onOpenPulse}
        >
          Open Pulse · See everything
          <McIcon name="chevron-right" size={12} />
        </button>
      </footer>
    </section>
  )
}

export default McAdsInsights
