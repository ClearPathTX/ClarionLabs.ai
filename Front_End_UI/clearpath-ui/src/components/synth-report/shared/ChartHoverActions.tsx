/**
 * ChartHoverActions — Phase 6 Track B4.
 *
 * Pure-presentational wrapper that places an `<AskClarionButton variant="overlay">`
 * in the top-right of any SynthReport chart. The overlay is hidden by default and
 * fades in when the wrapper is hovered (or the button itself receives keyboard
 * focus). All visibility/positioning is owned by `AskClarionButton.css`
 * (`.cla-chart-host` + `.cla-ask-clarion--overlay`); this component only:
 *
 *   1. Stamps the `cla-chart-host` className + `position: relative` on the
 *      element wrapping the chart, so the overlay's absolute positioning has a
 *      containing block AND the hover selector has something to key off of.
 *   2. Builds a sensible default seed string from the (reportType, chartLabel,
 *      window) trio so callers don't have to hand-write a prompt for every
 *      chart — though they can override via `seed`.
 *   3. Forwards an analyst path so the SaaS surface can deep-link into
 *      `/saas/analyst` while internal mission-control stays on `/analyst`.
 *
 * Phase 6 decision D5: chart instances aren't persisted, so the button uses
 * the `chart` discriminant on `AskClarionContext` and carries no row id. The
 * seed prompt is the only payload that crosses into the analyst.
 */
import type { ReactElement, ReactNode } from 'react'
import { AskClarionButton } from '../../clarion/AskClarionButton'


export interface ChartHoverActionsProps {
  /** The chart component(s) to wrap. */
  children: ReactNode
  /** Synth-report flavor — e.g. "Meta Ads weekly synth report". */
  reportType: string
  /** The metric or dimension this chart highlights — e.g. "CPL trend". */
  chartLabel: string
  /** The window — e.g. "the last 30 days", "2025-10-01 → 2025-10-30". */
  window: string
  /** Override the analyst path (saas vs internal). Defaults to '/analyst'. */
  analystPath?: string
  /** Optional custom seed prompt — defaults to a sensible template. */
  seed?: string
  /** Forwarded to the wrapper for layout — e.g. `width: 100%` on the parent. */
  className?: string
}


/**
 * Default seed prompt, kept in sync with the operator-facing copy used in the
 * Pulse and Brief CTAs ("Tell me about …"). Composing the prompt here means
 * each tab only has to pass the three labels and the wrapper handles wording.
 */
function defaultSeed(reportType: string, chartLabel: string, window: string): string {
  return `Tell me about the ${chartLabel} for ${window} on the ${reportType} synth report.`
}


export function ChartHoverActions({
  children,
  reportType,
  chartLabel,
  window,
  analystPath = '/analyst',
  seed,
  className = '',
}: ChartHoverActionsProps): ReactElement {
  const finalSeed = seed ?? defaultSeed(reportType, chartLabel, window)
  const hostClass = `cla-chart-host ${className}`.trim()

  return (
    <div className={hostClass} style={{ position: 'relative' }}>
      {children}
      <AskClarionButton
        variant="overlay"
        analystPath={analystPath}
        context={{
          kind: 'chart',
          seed: finalSeed,
          chartContext: { reportType, metric: chartLabel, window },
        }}
      />
    </div>
  )
}

export default ChartHoverActions
