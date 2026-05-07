import { McLauncherCard } from './McLauncherCard'
import type { LauncherIdentity, LauncherStatus } from './data/launcherMap'
import type {
  HeadlineMetric,
  ModuleBriefsResponse,
} from '../../services/commandCenterApi'

/* ============================================================
 * McModulesGrid — grouped sections of launcher cards
 * ------------------------------------------------------------
 * Modules are doors. Each section keeps its eyebrow + label +
 * healthy-count summary on the right. Per-row category color
 * tinting was removed: section headers already differentiate
 * categories, and per-row tint flattens individual module
 * identity (which now lives in each card's glyph treatment).
 *
 * v2.3: each card receives `briefs` and `moduleMetrics` from the
 * parent so it can render its real status dot and inline metric.
 * ============================================================ */

export interface McModuleEntry {
  /** Stable id from src/config/modules.ts. */
  id: string
  /** Display name (Module.title). */
  name: string
  /** Launcher identity (glyph + state + colors + status). */
  identity: LauncherIdentity
  /** Where clicking the card should navigate (Module.path). */
  path: string
}

export interface McCategorySection {
  /** Category slug — drives section dot color via CSS data-cat. */
  key: string
  /** Display label ("Analytics & Data", etc.). */
  label: string
  /** Mono eyebrow text. Defaults to derive from key. */
  eyebrow?: string
  /** Modules in this section, in render order. */
  modules: McModuleEntry[]
}

export interface McModulesGridProps {
  sections: McCategorySection[]
  onModuleClick: (entry: McModuleEntry) => void
  /** Today's per-module briefs (Meta/Google/CTM). Drives status dot
   *  and inline headline metric on the matching launcher cards. */
  briefs?: ModuleBriefsResponse | null
  /** Supplemental headline metrics for modules without a daily brief
   *  (B.E.N./Sync/CRM). Keyed by metricKey from launcherMap. */
  moduleMetrics?: Record<string, HeadlineMetric>
}

const EYEBROW_FALLBACK: Record<string, string> = {
  analytics: 'Data & analytics',
  content: 'Creation tools',
  productivity: 'Workflow',
}

/* Build the per-section meta string. Action-state cards have no
 * status pill, so they're excluded from the alert/watch tally and
 * counted simply as tools in the section size.
 *
 * v2.3: read the resolved per-card status from the same map the
 * cards render, so the section-header tally and the dots agree. */
function buildSectionMeta(
  modules: McModuleEntry[],
  resolvedStatuses: Map<string, LauncherStatus>,
): string {
  // v2.3: only modules with a real status signal (briefKey or metricKey)
  // contribute to the alert/watch tally. Tools without operational state
  // (Database, Tasks, Messages, etc.) don't carry a dot, so counting
  // them as "healthy" was misleading.
  const statuses: LauncherStatus[] = modules
    .filter((m) => Boolean(m.identity.briefKey || m.identity.metricKey))
    .map((m) => resolvedStatuses.get(m.id) ?? m.identity.status ?? 'healthy')
  const alerts = statuses.filter((s) => s === 'alert').length
  const watches = statuses.filter((s) => s === 'watch').length
  const notConnected = statuses.filter((s) => s === 'not-connected').length

  const parts: string[] = []
  if (alerts) parts.push(`${alerts} alert${alerts > 1 ? 's' : ''}`)
  if (watches) parts.push(`${watches} watch`)
  if (notConnected) parts.push(`${notConnected} unlinked`)
  if (parts.length) return parts.join(' · ')

  return `${modules.length} ${modules.length === 1 ? 'module' : 'modules'}`
}

/** Map a brief severity to a launcher status. `urgent` and `watch`
 *  flip the card's dot to amber/red; everything else stays green. */
function severityToStatus(severity?: string | null): LauncherStatus {
  if (severity === 'urgent') return 'alert'
  if (severity === 'watch') return 'watch'
  return 'healthy'
}

/** Resolve the launcher card's effective status + inline metric from
 *  briefs + moduleMetrics. Briefs take precedence over moduleMetrics —
 *  but if a brief slot is null (no brief generated this run), we fall
 *  through to the moduleMetrics fallback so the card still shows a
 *  number when the supplemental endpoint has one (Google fallback CPL,
 *  for example, when the 7d brief window is empty). */
function resolveCardData(
  identity: LauncherIdentity,
  briefs: ModuleBriefsResponse | null | undefined,
  moduleMetrics: Record<string, HeadlineMetric> | undefined,
): { status: LauncherStatus; metric: HeadlineMetric | null } {
  // Step 1 — try the brief first. Brief carries BOTH status and metric.
  let brief: ModuleBriefsResponse[keyof ModuleBriefsResponse] | null = null
  if (identity.briefKey && briefs) {
    brief = briefs[identity.briefKey] ?? null
  }
  // Step 2 — for the metric, prefer the brief's headline_metric, then
  // fall back to module_metrics keyed by either the brief slug (e.g.
  // 'googleads') or the explicit metricKey when set.
  let metric: HeadlineMetric | null = brief?.headline_metric ?? null
  if (!metric && moduleMetrics) {
    if (identity.briefKey && moduleMetrics[identity.briefKey]) {
      metric = moduleMetrics[identity.briefKey]
    } else if (identity.metricKey && moduleMetrics[identity.metricKey]) {
      metric = moduleMetrics[identity.metricKey]
    }
  }
  // Step 3 — status. Brief wins if present; otherwise fall back to the
  // launcher map's declared default (almost always 'healthy').
  const status: LauncherStatus = brief
    ? severityToStatus(brief.severity)
    : identity.status ?? 'healthy'
  return { status, metric }
}

export function McModulesGrid({
  sections,
  onModuleClick,
  briefs,
  moduleMetrics,
}: McModulesGridProps) {
  // Pre-resolve every card's status so the section-header counts and
  // the cards stay in agreement.
  const resolvedStatuses = new Map<string, LauncherStatus>()
  for (const section of sections) {
    for (const m of section.modules) {
      resolvedStatuses.set(
        m.id,
        resolveCardData(m.identity, briefs, moduleMetrics).status,
      )
    }
  }

  return (
    <section id="mc-modules" data-tour="analytics-modules">
      {/* v2.3 status-dot legend — explains what the colored dots on the
       *  module cards mean. Compact, mono caps, sits at the top of the
       *  modules region. Only meaningful for the 6 modules that get a
       *  status signal; the rest of the cards render no dot. */}
      <div className="mc-modules-legend" aria-label="Module status legend">
        <span className="mc-modules-legend-label">Status</span>
        <span className="mc-modules-legend-item">
          <span className="mc-launcher-dot" data-status="healthy" aria-hidden />
          Healthy
        </span>
        <span className="mc-modules-legend-item">
          <span className="mc-launcher-dot" data-status="watch" aria-hidden />
          Watch
        </span>
        <span className="mc-modules-legend-item">
          <span className="mc-launcher-dot" data-status="alert" aria-hidden />
          Needs attention
        </span>
      </div>

      {sections.map((section) => (
        <div key={section.key} className="mc-mod-section" data-cat={section.key}>
          <div className="mc-mod-section-head">
            <div className="mc-mod-section-head-l">
              <span className="mc-mod-section-dot" />
              <div>
                <div className="mc-mod-section-eyebrow">
                  {section.eyebrow ?? EYEBROW_FALLBACK[section.key] ?? 'Section'}
                </div>
                <div className="mc-mod-section-label">{section.label}</div>
              </div>
            </div>
            <div className="mc-section-head-r">
              <span className="mc-mod-section-meta">
                {buildSectionMeta(section.modules, resolvedStatuses)}
              </span>
            </div>
          </div>

          <div className="mc-launchers">
            {section.modules.map((m) => {
              const { status, metric } = resolveCardData(
                m.identity,
                briefs,
                moduleMetrics,
              )
              return (
                <McLauncherCard
                  key={m.id}
                  name={m.name}
                  identity={m.identity}
                  status={status}
                  metric={metric}
                  onClick={() => onModuleClick(m)}
                />
              )
            })}
          </div>
        </div>
      ))}
    </section>
  )
}

export default McModulesGrid
