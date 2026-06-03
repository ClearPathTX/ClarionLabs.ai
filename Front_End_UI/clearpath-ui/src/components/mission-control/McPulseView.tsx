import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { useCurrentFacility } from '../../context/FacilityContext'
import { ClarionMark } from '../brand/ClarionMark'
import { McIcon } from './McIcon'
import { McBriefModal } from './McBriefModal'
import { LiveAnomaliesBand } from './LiveAnomaliesBand'
import { AnomalyDetailModal } from './AnomalyDetailModal'
import { AskClarionButton } from '../clarion/AskClarionButton'
import {
  commandCenterApi,
  type ModuleBriefsResponse,
  type ModuleBriefsPayload,
  type ModuleBrief,
  type LiveAnomaly,
  type FacilityScope,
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
 * McPulseView v2 — redesigned Pulse tab.
 *
 * Layout:
 *   1. Strip header (eyebrow + page title)
 *   2. Hero slab — source tabs + horizon toggle inside the same
 *      card as the insights / recommended-actions split grid
 *   3. Daily briefings band (3 cards — Meta, Google, CTM)
 * ============================================================ */

const SOURCES = ['google_ads', 'meta_ads', 'sf_leads', 'sf_opps'] as const
type PulseSource = (typeof SOURCES)[number]

const SOURCE_LABEL: Record<PulseSource, string> = {
  google_ads: 'Google Ads',
  meta_ads:   'Meta Ads',
  sf_leads:   'Salesforce Leads',
  sf_opps:    'Salesforce Opps',
}

const SOURCE_PILL: Record<PulseSource, 'GOOGLE' | 'META' | 'PIPELINE' | 'OPPS'> = {
  google_ads: 'GOOGLE',
  meta_ads:   'META',
  sf_leads:   'PIPELINE',
  sf_opps:    'OPPS',
}

type Tone = 'alert' | 'warn' | 'win' | 'rhythm'

const BRIEF_MODULES: Array<{
  slug: keyof ModuleBriefsResponse
  label: string
  source: 'META' | 'GOOGLE' | 'CALLS'
}> = [
  { slug: 'meta',      label: 'Meta Ads',      source: 'META' },
  { slug: 'googleads', label: 'Google Ads',    source: 'GOOGLE' },
  { slug: 'ctm',       label: 'Call Tracking', source: 'CALLS' },
]

type TakeawayMap = Partial<Record<PulseSource, TakeawaysData | null>>
// Cache keys are per-facility. The Pulse payloads (takeaways/briefs/anomalies)
// are facility-scoped server-side via X-Facility-Id, so the local cache must
// be keyed by facility too — otherwise switching facilities shows the previous
// facility's cached data until the refetch lands, and writes pollute the
// shared key. `__all__` is the all-facilities/org-aggregate scope.
const facScope = (facilityId: string | null) => facilityId ?? '__all__'
const cacheKey = (window: TakeawayWindow, facilityId: string | null) =>
  `pulse:takeaways:${facScope(facilityId)}:${window}`
const briefsKey = (facilityId: string | null) => `pulse:briefs:${facScope(facilityId)}`
const anomaliesKey = (facilityId: string | null) => `pulse:anomalies:${facScope(facilityId)}`

export interface McPulseViewProps {
  /** Where the analyst lives — clicking an insight/action seeds it here. */
  analystPath: string
}

export function McPulseView({ analystPath }: McPulseViewProps) {
  const navigate = useNavigate()

  // Epic 12 Phase 3.5 — re-fetch briefs + anomalies + takeaways when the
  // active facility changes. apiFetch attaches X-Facility-Id; the
  // command-center endpoints scope rows accordingly. The dependency
  // list on the effect below uses facilityId so a switch retriggers.
  const { currentFacility, currentScope, availableFacilities, isOrgAdmin } =
    useCurrentFacility()

  // In-Pulse facility filter (local to this view). null = follow the global
  // selection; otherwise a facility id / 'all' / 'mine' that overrides scope
  // for Pulse's fetches WITHOUT changing the global session selection.
  const [pulseFilter, setPulseFilter] = useState<string | null>(null)
  // The org's active facilities, populated from the briefs/anomalies response
  // roster. Empty = org-level-only org → no filter shown, no pills.
  const [facilityRoster, setFacilityRoster] = useState<FacilityScope[]>([])

  // Effective scope id used for fetch override + cache keying. The local
  // filter wins; else the global selection (id, or 'all'/'mine' sentinel).
  const effectiveScope = pulseFilter ?? currentScope ?? null
  // The id passed to apiFetch as X-Facility-Id (null → apiFetch uses global).
  const fetchOverride = pulseFilter
  // Cache key dimension — distinguishes scopes (id / 'all' / 'mine' / null).
  const facilityId = effectiveScope

  // Show the in-Pulse facility filter only when the org is faceted (roster has
  // >1) AND this user can span more than one facility. Single-facility users
  // and org-level-only orgs get no filter (their scope is implicit).
  const showPulseFilter =
    facilityRoster.length > 1 && (isOrgAdmin || availableFacilities.length > 1)

  // 7d default matches the cadence of the upstream weekly takeaway job;
  // 30d refreshes monthly so it can read empty for ~28 days of any given
  // month. Defaulting to 7d means users land on the surface that's most
  // likely to have content (also the surface tied to weekly tactical
  // planning, not strategic monthly review).
  const [windowSel, setWindowSel] = useState<TakeawayWindow>('7d')
  const [activeSource, setActiveSource] = useState<PulseSource>('google_ads')

  const [takeaways30d, setTakeaways30d] = useState<TakeawayMap>(
    () => readCached<TakeawayMap>(cacheKey('30d', facilityId)) ?? {}
  )
  const [takeaways7d, setTakeaways7d] = useState<TakeawayMap>(
    () => readCached<TakeawayMap>(cacheKey('7d', facilityId)) ?? {}
  )
  const [briefs, setBriefs] = useState<ModuleBriefsPayload | null>(
    () => readCached<ModuleBriefsPayload>(briefsKey(facilityId))
  )
  const [anomalies, setAnomalies] = useState<LiveAnomaly[]>(
    () => readCached<LiveAnomaly[]>(anomaliesKey(facilityId)) ?? []
  )

  // Brief modal — opened when the user clicks a daily-briefing card body.
  // Holds the (brief, source) pair so the modal can render the source pill
  // and pass the right grounding id to the "Ask Clarion to expand" CTA.
  const [briefModal, setBriefModal] = useState<
    { brief: ModuleBrief; source: 'META' | 'GOOGLE' | 'CALLS' } | null
  >(null)
  const [anomalyModal, setAnomalyModal] = useState<LiveAnomaly | null>(null)

  useEffect(() => {
    let cancelled = false

    // On a facility switch, immediately swap to the new facility's cached
    // payloads (or empties) so the UI never shows the prior facility's data
    // while the refetch is in flight. The fetches below then refresh them.
    setBriefs(readCached<ModuleBriefsPayload>(briefsKey(facilityId)) ?? null)
    setAnomalies(readCached<LiveAnomaly[]>(anomaliesKey(facilityId)) ?? [])
    setTakeaways30d(readCached<TakeawayMap>(cacheKey('30d', facilityId)) ?? {})
    setTakeaways7d(readCached<TakeawayMap>(cacheKey('7d', facilityId)) ?? {})

    commandCenterApi
      .moduleBriefs(undefined, fetchOverride)
      .then((r) => {
        if (cancelled) return
        setBriefs(r)
        if (r.facilities) setFacilityRoster(r.facilities)
        writeCached(briefsKey(facilityId), r)
      })
      .catch((e) => console.warn('module-briefs fetch failed', e))

    commandCenterApi
      .liveAnomalies(undefined, fetchOverride)
      .then((r) => {
        if (cancelled) return
        setAnomalies(r.anomalies)
        if (r.facilities) setFacilityRoster(r.facilities)
        writeCached(anomaliesKey(facilityId), r.anomalies)
      })
      .catch((e) => console.warn('anomalies fetch failed', e))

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
          writeCached(cacheKey('30d', facilityId), next)
        } else {
          setTakeaways7d(next)
          writeCached(cacheKey('7d', facilityId), next)
        }
      })
    }

    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [facilityId, fetchOverride])

  const currentMap = windowSel === '30d' ? takeaways30d : takeaways7d
  const activeData = currentMap[activeSource] ?? null

  const sourceCounts = useMemo(() => {
    const out: Record<PulseSource, number> = {
      google_ads: 0, meta_ads: 0, sf_leads: 0, sf_opps: 0,
    }
    for (const src of SOURCES) {
      const t = currentMap[src]
      out[src] = (t?.insights.length ?? 0) + (t?.recommended_actions.length ?? 0)
    }
    return out
  }, [currentMap])

  // Per-window totals — sum insights + actions across all sources for
  // each horizon. Surfaced on the horizon toggle so users can see at a
  // glance whether the other horizon has content before clicking.
  // Without this, a user landing on a horizon that genuinely has zero
  // takeaways assumes Pulse is broken.
  const horizonCounts = useMemo(() => {
    const tally = (map: TakeawayMap) => {
      let n = 0
      for (const src of SOURCES) {
        const t = map[src]
        n += (t?.insights.length ?? 0) + (t?.recommended_actions.length ?? 0)
      }
      return n
    }
    return { '7d': tally(takeaways7d), '30d': tally(takeaways30d) }
  }, [takeaways7d, takeaways30d])

  const generatedAgo = formatGenerated(activeData?.generated_at ?? null)
  const synthPath = analystPath.startsWith('/saas/') ? '/saas/synth-report' : '/synth-report'

  // seedClarion stays alive for the daily-brief card's bottom CTA — that
  // surface still hand-rolls navigation. Insight / action clicks have
  // moved to the shared <AskClarionButton> (Phase 6 Track B3) which owns
  // its own URL assembly + navigation; the seed text composition lives
  // alongside each call-site below.
  const seedClarion = (
    q: string,
    ctx?: { briefId?: number | null; takeawayId?: number | null }
  ) => {
    const trimmed = q.trim()
    if (!trimmed) return
    const params = new URLSearchParams({ q: trimmed })
    if (ctx?.briefId)    params.set('context_brief_id',    String(ctx.briefId))
    if (ctx?.takeawayId) params.set('context_takeaway_id', String(ctx.takeawayId))
    navigate(`${analystPath}?${params.toString()}`)
  }
  // TakeawaysData (from synthReportApi) carries the row id directly as `id`.
  // The dashboard signal preview reads its takeaway id off command-center's
  // `takeaway_id` field — different name, same row in synth_report_takeaways.
  const activeTakeawayId = activeData?.id ?? null

  return (
    <section className="mc-pulse" aria-label="Pulse — Clarion's read on the business">
      {/* ── 1. Strip header (full-width — spans both columns) ──── */}
      <div className="pulse-strip">
        <div className="pulse-strip-head">
          <div className="pulse-section-eyebrow">
            Pulse · Clarion's read on the business
            {currentFacility && !pulseFilter && (
              <>
                {' · '}
                <span
                  className="pulse-facility-chip"
                  title="Pulse is scoped to this facility"
                  data-testid="pulse-facility-chip"
                >
                  {currentFacility.name}
                </span>
              </>
            )}
          </div>
          {/* In-Pulse facility filter — only when the org is faceted AND this
              user can span >1 facility (admin, or multi-facility assignment).
              Lets them narrow Pulse to one facility (or back to all/their set)
              without changing the global session selection. */}
          {showPulseFilter && (
            <label className="pulse-facility-filter">
              <McIcon name="map-pin" size={12} />
              <select
                className="pulse-facility-filter-select"
                aria-label="Filter Pulse by facility"
                value={pulseFilter ?? '__global__'}
                onChange={(e) => {
                  const v = e.target.value
                  setPulseFilter(v === '__global__' ? null : v)
                }}
              >
                <option value="__global__">
                  {isOrgAdmin ? 'All facilities' : 'All my facilities'}
                </option>
                {facilityRoster.map((f) => (
                  <option key={f.id} value={f.id}>{f.name}</option>
                ))}
              </select>
            </label>
          )}
        </div>
        <h1 className="pulse-section-title">Insights &amp; recommended actions</h1>
      </div>

      {/* ── 2. Two-column layout ────────────────────────────────
       * Left column: the insights/actions hero slab. Grows tall as
       * each source populates with cards.
       * Right rail: the daily briefings stack. Pinned via sticky so
       * the user can always see today's overnight read regardless of
       * how much insights content is on screen. Collapses to a single
       * column with the briefings band underneath at narrow widths.
       * ─────────────────────────────────────────────────────── */}
      <div className="pulse-layout">

      {/* Hero slab (insights + actions + tabs + horizon) */}
      <section className="pulse-hero" aria-labelledby="pulse-hero-title">
        <div className="pulse-hero-head">
          <div className="pulse-hero-head-l">
            <div className="pulse-hero-meta-row">
              <div className="pulse-hero-mark" aria-hidden>
                <ClarionMark ink="var(--accent-2)" accent="var(--accent-2)" size={22} />
              </div>
              <span className="pulse-eyebrow">Clarion's weekly synth · all platforms</span>
            </div>
            <h2 id="pulse-hero-title" className="pulse-hero-title">
              {activeData
                ? `${activeData.insights.length} insight${activeData.insights.length === 1 ? '' : 's'} · ${activeData.recommended_actions.length} recommended action${activeData.recommended_actions.length === 1 ? '' : 's'}`
                : `${SOURCE_LABEL[activeSource]} · no signal this window`}
            </h2>
          </div>
          <div className="pulse-hero-head-r">
            {generatedAgo ? (
              <span className="pulse-gen">
                Generated {generatedAgo}
                <button
                  type="button"
                  className="pulse-gen-link"
                  onClick={() => navigate(synthPath)}
                >
                  Open SynthReport →
                </button>
              </span>
            ) : (
              <span className="pulse-gen">Awaiting next synth · Monday 6:00 AM CT</span>
            )}
          </div>
        </div>

        <div className="pulse-hero-controls">
          <div className="pulse-tabs" role="tablist" aria-label="Source">
            {SOURCES.map((src) => (
              <button
                key={src}
                type="button"
                role="tab"
                className={`pulse-tab${activeSource === src ? ' on' : ''}`}
                aria-selected={activeSource === src}
                onClick={() => setActiveSource(src)}
              >
                {SOURCE_LABEL[src]}
                <span className="pulse-tab-count">{sourceCounts[src]}</span>
              </button>
            ))}
          </div>
          <div className="pulse-horizon" role="group" aria-label="Time horizon">
            <button
              type="button"
              className={`pulse-horizon-btn${windowSel === '7d' ? ' on' : ''}`}
              aria-pressed={windowSel === '7d'}
              onClick={() => setWindowSel('7d')}
            >
              7 days
              <span className="pulse-horizon-count" aria-label={`${horizonCounts['7d']} items in 7-day window`}>
                {horizonCounts['7d']}
              </span>
            </button>
            <button
              type="button"
              className={`pulse-horizon-btn${windowSel === '30d' ? ' on' : ''}`}
              aria-pressed={windowSel === '30d'}
              onClick={() => setWindowSel('30d')}
            >
              30 days
              <span className="pulse-horizon-count" aria-label={`${horizonCounts['30d']} items in 30-day window`}>
                {horizonCounts['30d']}
              </span>
            </button>
          </div>
        </div>

        <PulseHeroBody
          data={activeData}
          source={activeSource}
          windowSel={windowSel}
          analystPath={analystPath}
          activeTakeawayId={activeTakeawayId}
        />
      </section>

      {/* ── 2b/3. Right rail (anomalies on top + daily briefings) ──
       * Wraps both into a single grid-column 2 child so the anomalies
       * card stays above the briefings stack regardless of how tall the
       * synth hero grows. The wrapper takes the sticky position so both
       * the band and the briefs ride together on scroll.
       * ─────────────────────────────────────────────────────── */}
      <div className="pulse-rail">
        <LiveAnomaliesBand
          anomalies={anomalies}
          onSelect={setAnomalyModal}
        />

        <section className="pulse-briefs" aria-labelledby="pulse-briefs-title">
        <div className="pulse-briefs-head">
          <div className="pulse-briefs-head-l">
            <span className="pulse-section-eyebrow" style={{ marginBottom: 0 }}>
              Daily briefings · Today's overnight read
            </span>
            <h2 id="pulse-briefs-title" className="pulse-briefs-title">
              Three reads from last night
            </h2>
          </div>
          <span className="pulse-briefs-meta">{formatBriefsStamp(briefs)}</span>
        </div>
        <div className="pulse-briefs-grid">
          {BRIEF_MODULES.map(({ slug, label, source }) => {
            const brief = briefs?.[slug] ?? null
            if (!brief) return <BriefEmpty key={slug} label={label} source={source} />
            return (
              <BriefCard
                key={slug}
                source={source}
                brief={brief}
                onAsk={seedClarion}
                onOpenModal={(b) => setBriefModal({ brief: b, source })}
              />
            )
          })}
        </div>
        </section>
      </div>

      </div>

      {/* Brief modal — full body + supporting numbers + Ask Clarion CTA.
          Mounted at the section root so it overlays the whole Pulse view.
          The bottom CTA inside the modal is now the shared
          <AskClarionButton> (Phase 6 Track B3); the modal handles its
          own close-on-click via `onAfterClick`. */}
      {briefModal && (
        <McBriefModal
          brief={briefModal.brief}
          source={briefModal.source}
          analystPath={analystPath}
          onClose={() => setBriefModal(null)}
        />
      )}

      {anomalyModal && (
        <AnomalyDetailModal
          anomaly={anomalyModal}
          analystPath={analystPath}
          onClose={() => setAnomalyModal(null)}
        />
      )}
    </section>
  )
}

/* ─── Hero body — insights / actions split ─────────────────── */

function PulseHeroBody({
  data,
  source,
  windowSel,
  analystPath,
  activeTakeawayId,
}: {
  data: TakeawaysData | null
  source: PulseSource
  windowSel: TakeawayWindow
  /** Forwarded to the shared <AskClarionButton> on each insight / action. */
  analystPath: string
  /** Row id of the active takeaway — used as `context_takeaway_id` on
   *  Ask-Clarion deep-links so the analyst can pull the original synth
   *  context. Null when the active source has no takeaway this window. */
  activeTakeawayId: number | null
}) {
  if (!data || (data.insights.length === 0 && data.recommended_actions.length === 0)) {
    const horizonLabel = windowSel === '7d' ? '7 days' : '30 days'
    return (
      <div className="pulse-empty">
        <div className="pulse-empty-eyebrow">Nothing flagged</div>
        <h3 className="pulse-empty-title">No takeaways yet for this window.</h3>
        <p className="pulse-empty-explain">
          Synth runs weekly and writes new {SOURCE_LABEL[source]} insights when at least one
          metric crosses a trend or alert band over the last {horizonLabel}. Nothing crossed
          this week — next refresh Monday 6:00 AM CT.
        </p>
        <div className="pulse-empty-meta">
          {SOURCE_LABEL[source]} · {horizonLabel} · No active recommendations
        </div>
      </div>
    )
  }

  const insights = data.insights.slice(0, 6)
  const actions = data.recommended_actions.slice(0, 6)

  return (
    <div className="pulse-split">
      <div className="pulse-col">
        <div className="pulse-col-head">
          <span className="pulse-col-eyebrow">Insights</span>
          <span className="pulse-col-count">{insights.length} · what the data says</span>
        </div>
        {insights.map((it, i) => {
          const tone = insightTone(it)
          // Seed text identical to the previous handleAskInsight() — keep
          // wording stable so the analyst's grounding prompt doesn't shift.
          const seed = `Expand on this ${SOURCE_LABEL[source]} insight from your ${windowSel} analysis: "${it.title}". ${it.body}`
          return (
            <div
              key={i}
              className="pulse-card"
              data-tone={tone}
              title={it.title}
            >
              <div className="pulse-card-row">
                <span className="pulse-pill" data-tone={tone}>{insightTagLabel(it)}</span>
                <span className="pulse-source-pill" data-source={SOURCE_PILL[source]}>
                  {SOURCE_PILL[source]}
                </span>
                <span className="pulse-card-row-spacer" />
              </div>
              <h4 className="pulse-card-title">{it.title}</h4>
              <p className="pulse-card-body">{it.body}</p>
              {/* Per-insight Ask-Clarion entry point — Track B3 migrated
                  this from a card-as-button + visual pill into the shared
                  AskClarionButton, so the URL shape (q + context_takeaway_id)
                  matches every other surface. */}
              {activeTakeawayId !== null && (
                <AskClarionButton
                  variant="inline"
                  context={{
                    kind: 'takeaway',
                    takeawayId: activeTakeawayId,
                    seed,
                  }}
                  analystPath={analystPath}
                  label="Ask Clarion"
                  className="pulse-card-ask"
                />
              )}
            </div>
          )
        })}
      </div>

      <div className="pulse-col">
        <div className="pulse-col-head">
          <span className="pulse-col-eyebrow">Recommended actions</span>
          <span className="pulse-col-count">{actions.length} · what to do next</span>
        </div>
        {actions.map((it, i) => {
          const tone = actionTone(it.priority)
          const urgency = (it.timeline || '').trim()
          // Seed text identical to the previous handleAskAction() — keep
          // wording stable so the analyst's grounding prompt doesn't shift.
          const seed = `Walk me through how to act on this ${SOURCE_LABEL[source]} recommendation from your ${windowSel} analysis: ${it.action}`
          return (
            <div
              key={i}
              className="pulse-card"
              data-tone={tone}
              title={it.action}
            >
              <div className="pulse-card-row">
                <span className="pulse-pill" data-tone={tone}>{actionPillLabel(it.priority)}</span>
                <span className="pulse-card-row-spacer" />
                {urgency && <span className="pulse-pill-urgency">{urgency}</span>}
              </div>
              <h4 className="pulse-card-title">{it.action}</h4>
              {it.impact && (
                <div className="pulse-card-impact">
                  <b>Impact</b>
                  {it.impact}
                </div>
              )}
              {/* Per-action Ask-Clarion entry point — see the parallel
                  comment on the insights map above for the rationale. */}
              {activeTakeawayId !== null && (
                <AskClarionButton
                  variant="inline"
                  context={{
                    kind: 'takeaway',
                    takeawayId: activeTakeawayId,
                    seed,
                  }}
                  analystPath={analystPath}
                  label="Ask Clarion"
                  className="pulse-card-ask"
                />
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}

/* ─── Daily briefing card ─────────────────────────────────── */

function BriefCard({
  source,
  brief,
  onAsk,
  onOpenModal,
}: {
  source: 'META' | 'GOOGLE' | 'CALLS'
  brief: ModuleBrief
  /** Seeds the analyst with a follow-up question grounded in this brief. */
  onAsk: (q: string, ctx: { briefId: number }) => void
  /** Opens the in-app full-brief modal — replaces the previous fake
   *  "Read the full brief →" affordance that just routed to the analyst. */
  onOpenModal: (brief: ModuleBrief) => void
}) {
  const severity = brief.severity || 'info'
  return (
    <div className="pulse-brief" data-state={severity}>
      {/* Body click → modal with the un-clamped body + supporting numbers.
          Separate from the "Ask Clarion" foot pill so users can read the
          full brief without auto-routing to a chat. */}
      <button
        type="button"
        className="pulse-brief-body-btn"
        onClick={() => onOpenModal(brief)}
        title="Read the full brief"
      >
        <div className="pulse-brief-row">
          <span className="pulse-source-pill" data-source={source}>{source}</span>
          {severity === 'urgent' && <span className="pulse-urgent">Urgent</span>}
          {severity === 'watch' && <span className="pulse-watch">Watch</span>}
        </div>
        <h4 className="pulse-brief-headline">{brief.headline}</h4>
        <p className="pulse-brief-body">{brief.body}</p>
        {/* Explicit "this expands" affordance — sits inside the body button so
            the user can see at rest that clicking opens more content. The
            arrow + uppercase label match the visual vocabulary of the rest
            of the dashboard's "open" CTAs. */}
        <span className="pulse-brief-expand-hint">
          Read the full brief
          <McIcon name="arrow-right" size={10} />
        </span>
      </button>
      <div className="pulse-brief-foot">
        <button
          type="button"
          className="pulse-brief-ask"
          onClick={(e) => {
            e.stopPropagation()
            onAsk(brief.seed_question, { briefId: brief.id })
          }}
        >
          <McIcon name="sparkles" size={11} />
          Ask Clarion
        </button>
        <span className="pulse-brief-stamp">{formatBriefStamp(brief.generated_at)}</span>
      </div>
    </div>
  )
}

function BriefEmpty({
  source,
  label,
}: {
  source: 'META' | 'GOOGLE' | 'CALLS'
  label: string
}) {
  return (
    <div className="pulse-brief" data-state="empty">
      <div className="pulse-brief-row">
        <span className="pulse-source-pill" data-source={source}>{source}</span>
      </div>
      <div className="pulse-brief-empty-eyebrow">{label} · No brief today</div>
      <h4 className="pulse-brief-empty-title">No fresh briefing today.</h4>
      <p className="pulse-brief-empty-body">
        The overnight synth ran clean — nothing crossed an alert band, nothing crossed a trend
        band worth a paragraph. Next read posts tomorrow at 6:00 AM CT.
      </p>
      <div className="pulse-brief-foot">
        <span className="pulse-brief-stamp">Next read · Tomorrow 6:00 AM CT</span>
      </div>
    </div>
  )
}

/* ─── Mappings + format helpers ───────────────────────────── */

function insightTone(insight: TakeawayInsight): Tone {
  switch (insight.category) {
    case 'CRITICAL':    return 'alert'
    case 'TREND':       return 'rhythm'
    case 'STRONG':      return 'win'
    case 'OPPORTUNITY': return 'win'
  }
  if (insight.severity === 'red')   return 'alert'
  if (insight.severity === 'amber') return 'warn'
  return 'win'
}

function insightTagLabel(insight: TakeawayInsight): string {
  switch (insight.category) {
    case 'CRITICAL':    return 'CRITICAL'
    case 'TREND':       return 'TREND'
    case 'STRONG':      return 'STRONG'
    case 'OPPORTUNITY': return 'OPPORTUNITY'
  }
  return 'INSIGHT'
}

function actionTone(priority: TakeawayAction['priority']): Tone {
  if (priority === 'HIGH')    return 'alert'
  if (priority === 'MEDIUM')  return 'warn'
  return 'rhythm' // ONGOING
}

function actionPillLabel(priority: TakeawayAction['priority']): string {
  if (priority === 'HIGH')   return 'P1'
  if (priority === 'MEDIUM') return 'P2'
  return 'P3' // ONGOING
}

function formatGenerated(iso: string | null): string | null {
  if (!iso) return null
  try {
    const d = new Date(iso)
    const ms = Date.now() - d.getTime()
    const hours = Math.floor(ms / (60 * 60 * 1000))
    if (hours < 1)  return 'just now'
    if (hours < 24) return `${hours}h ago`
    const days = Math.floor(hours / 24)
    if (days === 1) return 'yesterday'
    if (days < 7)   return `${days}d ago`
    return `${Math.floor(days / 7)}w ago`
  } catch {
    return null
  }
}

function formatBriefStamp(iso: string | null): string {
  if (!iso) return 'Posted today'
  try {
    const d = new Date(iso)
    return `Posted ${d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}`
  } catch {
    return 'Posted today'
  }
}

function formatBriefsStamp(briefs: ModuleBriefsResponse | null): string {
  if (!briefs) return 'Awaiting overnight synth'
  const stamps = Object.values(briefs)
    .map((b) => b?.generated_at)
    .filter((s): s is string => Boolean(s))
    .sort()
  const latest = stamps.at(-1)
  if (!latest) return 'Awaiting overnight synth'
  try {
    const d = new Date(latest)
    const day = d.toLocaleDateString([], { weekday: 'long', month: 'long', day: 'numeric' })
    const time = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
    return `Generated ${time} · ${day}`
  } catch {
    return 'Generated overnight'
  }
}

export default McPulseView
