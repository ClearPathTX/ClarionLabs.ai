import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { ClarionMark } from '../brand/ClarionMark'
import { McIcon } from './McIcon'
import {
  commandCenterApi,
  type ModuleBriefsResponse,
  type ModuleBrief,
  type BriefSeverity,
} from '../../services/commandCenterApi'
import {
  synthReportApi,
  type TakeawayAction,
  type TakeawayInsight,
  type TakeawaysData,
  type TakeawayWindow,
} from '../../services/synthReportApi'
import { readCached, writeCached } from '../../services/missionControlCache'

/* ============================================================
 * McPulseView — inline "Pulse" tab content for Mission Control.
 * ------------------------------------------------------------
 * Renders inside the existing .mc-shell + main.mc-page so the
 * dashboard top chrome (McHeader, McStatusStrip) stays put while
 * the body swaps. Visual vocabulary matches McAdsInsights —
 * .mc-ads-insights* and .mc-ads-insight-card* are reused so this
 * doesn't look like a different app pasted into the Command Center.
 *
 * Three slabs:
 *   1. Header strip (eyebrow + title + 30d/7d toggle)
 *   2. Daily briefings (3 cards — Meta, Google, CTM)
 *   3. Insights & recommended actions (source tabs → 2-col grid)
 * ============================================================ */

const SOURCES = ['google_ads', 'meta_ads', 'sf_leads', 'sf_opps'] as const
type PulseSource = typeof SOURCES[number]

const SOURCE_LABEL: Record<PulseSource, string> = {
  google_ads: 'Google Ads',
  meta_ads:   'Meta Ads',
  sf_leads:   'Salesforce Leads',
  sf_opps:    'Salesforce Opps',
}

const BRIEF_MODULES: Array<{ slug: keyof ModuleBriefsResponse; label: string }> = [
  { slug: 'meta',      label: 'Meta Ads' },
  { slug: 'googleads', label: 'Google Ads' },
  { slug: 'ctm',       label: 'Call Tracking' },
]

type TakeawayMap = Partial<Record<PulseSource, TakeawaysData | null>>

const cacheKey = (window: TakeawayWindow) => `pulse:takeaways:${window}`

export interface McPulseViewProps {
  /** Where the analyst lives — insights/actions click navigates here. */
  analystPath: string
}

export function McPulseView({ analystPath }: McPulseViewProps) {
  const navigate = useNavigate()

  const [windowSel, setWindowSel] = useState<TakeawayWindow>('30d')
  const [activeSource, setActiveSource] = useState<PulseSource>('google_ads')

  const [takeaways30d, setTakeaways30d] = useState<TakeawayMap>(
    () => readCached<TakeawayMap>(cacheKey('30d')) ?? {}
  )
  const [takeaways7d, setTakeaways7d] = useState<TakeawayMap>(
    () => readCached<TakeawayMap>(cacheKey('7d')) ?? {}
  )
  const [briefs, setBriefs] = useState<ModuleBriefsResponse | null>(
    () => readCached<ModuleBriefsResponse>('briefs')
  )
  const [loading, setLoading] = useState({
    '30d': Object.keys(takeaways30d).length === 0,
    '7d':  Object.keys(takeaways7d).length === 0,
  })

  useEffect(() => {
    let cancelled = false

    commandCenterApi
      .moduleBriefs()
      .then((r) => {
        if (cancelled) return
        setBriefs(r)
        writeCached('briefs', r)
      })
      .catch((e) => console.warn('module-briefs fetch failed', e))

    for (const w of ['30d', '7d'] as const) {
      Promise.all(
        SOURCES.map((src) =>
          synthReportApi
            .getTakeaways(src, w)
            .then((res) => [src, res.takeaways] as const)
            .catch(() => [src, null] as const)
        )
      ).then((entries) => {
        if (cancelled) return
        const next: TakeawayMap = {}
        for (const [src, data] of entries) next[src] = data
        if (w === '30d') {
          setTakeaways30d(next)
          writeCached(cacheKey('30d'), next)
        } else {
          setTakeaways7d(next)
          writeCached(cacheKey('7d'), next)
        }
        setLoading((prev) => ({ ...prev, [w]: false }))
      })
    }

    return () => {
      cancelled = true
    }
  }, [])

  const currentMap = windowSel === '30d' ? takeaways30d : takeaways7d
  const currentLoading = loading[windowSel]
  const activeData = currentMap[activeSource] ?? null

  // Freshest "generated_at" across all takeaways for the header timestamp.
  const lastGeneratedAt = useMemo(() => {
    const stamps: string[] = []
    for (const map of [takeaways30d, takeaways7d]) {
      for (const src of SOURCES) {
        const t = map[src]
        if (t?.generated_at) stamps.push(t.generated_at)
      }
    }
    if (stamps.length === 0) return null
    return stamps.sort().at(-1) ?? null
  }, [takeaways30d, takeaways7d])

  const seedClarion = (q: string) => {
    const trimmed = q.trim()
    if (!trimmed) return
    navigate(`${analystPath}?q=${encodeURIComponent(trimmed)}`)
  }

  const handleAskInsight = (insight: TakeawayInsight) => {
    seedClarion(
      `Expand on this ${SOURCE_LABEL[activeSource]} insight from your ${windowSel} analysis: "${insight.title}". ${insight.body}`
    )
  }

  const handleAskAction = (action: TakeawayAction) => {
    seedClarion(
      `Walk me through how to act on this ${SOURCE_LABEL[activeSource]} recommendation from your ${windowSel} analysis: ${action.action}`
    )
  }

  return (
    <section className="mc-pulse" aria-label="Pulse — Clarion's read on the business">
      {/* ── Header strip ───────────────────────────────────── */}
      <header className="mc-pulse-head">
        <div className="mc-pulse-head-left">
          <div className="mc-pulse-mark" aria-hidden>
            <ClarionMark ink="var(--ink)" />
          </div>
          <div>
            <div className="mc-ads-insights-eyebrow">
              Pulse · Clarion's read on the business
            </div>
            <h2 className="mc-pulse-title">
              Daily briefings &amp; weekly insights
            </h2>
            <p className="mc-pulse-tagline">
              Overnight reads on each ad source, plus weekly insights and
              recommended actions for Google Ads, Meta Ads, and Salesforce.
            </p>
          </div>
        </div>

        <div className="mc-pulse-head-right">
          <div
            className="mc-pulse-window"
            role="group"
            aria-label="Time horizon"
          >
            <button
              type="button"
              className={`mc-pulse-window-btn${windowSel === '30d' ? ' on' : ''}`}
              aria-pressed={windowSel === '30d'}
              onClick={() => setWindowSel('30d')}
            >
              30 days
            </button>
            <button
              type="button"
              className={`mc-pulse-window-btn${windowSel === '7d' ? ' on' : ''}`}
              aria-pressed={windowSel === '7d'}
              onClick={() => setWindowSel('7d')}
            >
              7 days
            </button>
          </div>
          {lastGeneratedAt && (
            <div className="mc-pulse-refreshed">
              {formatGenerated(lastGeneratedAt)}
            </div>
          )}
        </div>
      </header>

      {/* ── Daily briefings strip ──────────────────────────── */}
      <section className="mc-pulse-section" aria-labelledby="pulse-briefings-h">
        <div className="mc-pulse-section-head">
          <span className="mc-ads-insights-eyebrow">Daily briefings</span>
          <h3 id="pulse-briefings-h" className="mc-pulse-section-title">
            Today's overnight read
          </h3>
        </div>
        <div className="mc-pulse-briefings">
          {BRIEF_MODULES.map(({ slug, label }) => {
            const brief = briefs?.[slug] ?? null
            if (!brief) return <BriefEmpty key={slug} label={label} />
            return (
              <BriefCard
                key={slug}
                label={label}
                brief={brief}
                onAsk={seedClarion}
              />
            )
          })}
        </div>
      </section>

      {/* ── Insights & recommended actions ─────────────────── */}
      <section className="mc-pulse-section" aria-labelledby="pulse-takeaways-h">
        <div className="mc-pulse-section-head">
          <span className="mc-ads-insights-eyebrow">
            Insights &amp; recommended actions
          </span>
          <h3 id="pulse-takeaways-h" className="mc-pulse-section-title">
            What Clarion's seeing across your sources
          </h3>
          <p className="mc-pulse-section-sub">
            Clarion analyzes the last {windowSel === '7d' ? '7' : '30'} days
            for each source and writes both the patterns it sees and the
            next steps it would take. Click any insight or action to
            continue the conversation.
          </p>
        </div>

        <div className="mc-pulse-tabs" role="tablist" aria-label="Source">
          {SOURCES.map((src) => (
            <button
              key={src}
              type="button"
              role="tab"
              className={`mc-pulse-tab${activeSource === src ? ' on' : ''}`}
              aria-selected={activeSource === src}
              onClick={() => setActiveSource(src)}
            >
              {SOURCE_LABEL[src]}
            </button>
          ))}
        </div>

        <PulseTakeawayBody
          data={activeData}
          loading={currentLoading}
          windowSel={windowSel}
          source={activeSource}
          onAskInsight={handleAskInsight}
          onAskAction={handleAskAction}
        />
      </section>
    </section>
  )
}

/* ─── Daily briefing card ───────────────────────────────── */

function BriefCard({
  label,
  brief,
  onAsk,
}: {
  label: string
  brief: ModuleBrief
  onAsk: (q: string) => void
}) {
  const severity = (brief.severity || 'info') as BriefSeverity
  return (
    <button
      type="button"
      className="mc-ads-insight-card mc-pulse-brief-card"
      data-severity={severity}
      onClick={() => onAsk(brief.seed_question)}
      title={brief.headline}
    >
      <div className="mc-ads-insight-head">
        <span className="mc-ads-insight-eyebrow">{label}</span>
        <span className="mc-ads-insight-severity" data-severity={severity}>
          <span className="mc-ads-insight-severity-dot" />
          {severity === 'urgent' ? 'Urgent' : severity === 'watch' ? 'Watch' : 'Info'}
        </span>
      </div>
      <h4 className="mc-ads-insight-title">{brief.headline}</h4>
      <p className="mc-ads-insight-body">{brief.body}</p>
    </button>
  )
}

function BriefEmpty({ label }: { label: string }) {
  return (
    <div className="mc-ads-insight-card mc-pulse-brief-empty" data-severity="info">
      <div className="mc-ads-insight-head">
        <span className="mc-ads-insight-eyebrow">{label}</span>
      </div>
      <p className="mc-ads-insight-body">
        No fresh briefing today. Check back tomorrow morning.
      </p>
    </div>
  )
}

/* ─── Insights + actions body ───────────────────────────── */

function PulseTakeawayBody({
  data,
  loading,
  windowSel,
  source,
  onAskInsight,
  onAskAction,
}: {
  data: TakeawaysData | null
  loading: boolean
  windowSel: TakeawayWindow
  source: PulseSource
  onAskInsight: (insight: TakeawayInsight) => void
  onAskAction: (action: TakeawayAction) => void
}) {
  if (loading && !data) {
    return (
      <div className="mc-pulse-body" aria-busy>
        <div className="mc-ads-insights-grid">
          <div className="mc-ads-insights-col">
            <div className="mc-ads-skeleton-card" aria-hidden />
            <div className="mc-ads-skeleton-card" aria-hidden />
            <div className="mc-ads-skeleton-card" aria-hidden />
          </div>
          <div className="mc-ads-insights-col">
            <div className="mc-ads-skeleton-card" aria-hidden />
            <div className="mc-ads-skeleton-card" aria-hidden />
            <div className="mc-ads-skeleton-card" aria-hidden />
          </div>
        </div>
      </div>
    )
  }

  if (!data || (data.insights.length === 0 && data.recommended_actions.length === 0)) {
    return (
      <div className="mc-pulse-empty">
        <div className="mc-pulse-empty-mark" aria-hidden>
          <ClarionMark ink="var(--ink)" />
        </div>
        <div>
          <div className="mc-ads-insights-eyebrow">
            {SOURCE_LABEL[source]} · {windowSel === '7d' ? '7-day' : '30-day'}
          </div>
          <h4 className="mc-pulse-empty-title">No insights yet for this view</h4>
          <p className="mc-pulse-empty-body">
            Clarion runs every Monday and writes insights for both horizons.
            Once it has enough {SOURCE_LABEL[source]} data for the {windowSel === '7d' ? '7-day' : '30-day'}
            window, this panel will populate.
          </p>
        </div>
      </div>
    )
  }

  const insights = data.insights.slice(0, 6)
  const actions = data.recommended_actions.slice(0, 6)

  return (
    <div className="mc-pulse-body">
      <div className="mc-pulse-meta">
        <span>
          {insights.length} insight{insights.length === 1 ? '' : 's'}
          {actions.length > 0 &&
            ` · ${actions.length} recommended action${actions.length === 1 ? '' : 's'}`}
        </span>
        <span>
          {(data.period_start || '').slice(0, 10)} → {(data.period_end || '').slice(0, 10)}
        </span>
      </div>

      <div className="mc-ads-insights-grid">
        <div className="mc-ads-insights-col">
          <div className="mc-ads-insights-col-label">Insights</div>
          {insights.length === 0 ? (
            <div className="mc-ads-insights-col-empty">No insights this period.</div>
          ) : (
            insights.map((insight, i) => (
              <button
                key={i}
                type="button"
                className="mc-ads-insight-card"
                data-severity={mapInsightSeverity(insight)}
                onClick={() => onAskInsight(insight)}
                title={insight.title}
              >
                <div className="mc-ads-insight-head">
                  <span className="mc-ads-insight-eyebrow">
                    {insight.category || 'Insight'}
                  </span>
                  <span
                    className="mc-ads-insight-severity"
                    data-severity={mapInsightSeverity(insight)}
                  >
                    <span className="mc-ads-insight-severity-dot" />
                    {insightSeverityLabel(insight)}
                  </span>
                </div>
                <h4 className="mc-ads-insight-title">{insight.title}</h4>
                <p className="mc-ads-insight-body">{insight.body}</p>
              </button>
            ))
          )}
        </div>

        <div className="mc-ads-insights-col">
          <div className="mc-ads-insights-col-label">Recommended actions</div>
          {actions.length === 0 ? (
            <div className="mc-ads-insights-col-empty">No recommended actions this period.</div>
          ) : (
            actions.map((action, i) => {
              const tone = priorityTone(action.priority)
              return (
                <button
                  key={i}
                  type="button"
                  className="mc-ads-action-card"
                  data-tone={tone}
                  onClick={() => onAskAction(action)}
                  title={action.action}
                >
                  <div className="mc-ads-action-head">
                    <span className="mc-ads-action-priority" data-tone={tone}>
                      <span className="mc-ads-action-priority-dot" aria-hidden />
                      {priorityPill(action.priority)}
                    </span>
                    {action.timeline && (
                      <span className="mc-ads-action-timeline">{action.timeline}</span>
                    )}
                  </div>
                  <div className="mc-ads-action-text">{action.action}</div>
                  {action.impact && (
                    <div className="mc-ads-action-impact">{action.impact}</div>
                  )}
                </button>
              )
            })
          )}
        </div>
      </div>
    </div>
  )
}

/* ─── Helpers ───────────────────────────────────────────── */

function mapInsightSeverity(insight: TakeawayInsight): BriefSeverity {
  // Synth's category is the dominant signal; map to launcher severities.
  // Severity field on the row is "red"/"amber"/"green" — use as backup.
  switch (insight.category) {
    case 'CRITICAL':    return 'urgent'
    case 'TREND':       return 'watch'
    case 'STRONG':      return 'info'
    case 'OPPORTUNITY': return 'info'
  }
  if (insight.severity === 'red')   return 'urgent'
  if (insight.severity === 'amber') return 'watch'
  return 'info'
}

function insightSeverityLabel(insight: TakeawayInsight): string {
  switch (insight.category) {
    case 'CRITICAL':    return 'Critical'
    case 'TREND':       return 'Trend'
    case 'STRONG':      return 'Strong'
    case 'OPPORTUNITY': return 'Opportunity'
  }
  return 'Info'
}

function priorityTone(priority: string | number): 'urgent' | 'watch' | 'info' {
  const p = typeof priority === 'string' ? priority.toUpperCase() : priority
  if (p === 'HIGH' || p === 1) return 'urgent'
  if (p === 'MEDIUM' || p === 2) return 'watch'
  return 'info'
}

function priorityPill(priority: string | number): string {
  const p = typeof priority === 'string' ? priority.toUpperCase() : priority
  if (p === 'HIGH' || p === 1) return 'P1'
  if (p === 'MEDIUM' || p === 2) return 'P2'
  if (p === 'ONGOING' || p === 'LOW' || p === 3) return 'P3'
  return String(priority)
}

function formatGenerated(iso: string): string {
  try {
    const d = new Date(iso)
    const diffDays = Math.max(0, Math.floor((Date.now() - d.getTime()) / (24 * 60 * 60 * 1000)))
    if (diffDays === 0) return 'Refreshed today'
    if (diffDays === 1) return 'Refreshed yesterday'
    return `Refreshed ${diffDays}d ago`
  } catch {
    return 'Refreshed weekly'
  }
}

export default McPulseView
