import { Check, Loader2 } from 'lucide-react'

/**
 * Phase 1 Track C — Tools progress chip
 *
 * Phased states driven by the SSE `tool_call` events:
 *   - On `executing`: show "Fetching <Friendly>" with a spinner.
 *   - On `done`:      mark that phase complete (check icon).
 *   - When all tools done: show "Analyzing..." while the LLM streams text.
 *   - When stream completes: parent unmounts the chip.
 *
 * Maps tool names to friendly labels — the same vocabulary used in the
 * data-summary block surface so the user sees consistent terminology.
 */

const TOOL_LABELS: Record<string, string> = {
  fetch_google_ads_data: 'Google Ads',
  fetch_meta_ads_data: 'Meta Ads',
  fetch_ga4_website_data: 'GA4',
  fetch_salesforce_data: 'Salesforce',
  fetch_call_data: 'CTM calls',
  search_call_notes: 'call notes',
  fetch_dialer_analytics: 'Power Dialer',
}

export interface ToolPhase {
  /** Raw tool name from the SSE event (e.g. `fetch_meta_ads_data`). */
  tool: string
  /** Whether this phase has completed (status `done`). */
  done: boolean
}

export function friendlyToolLabel(tool: string): string {
  if (TOOL_LABELS[tool]) return TOOL_LABELS[tool]
  // Fallback: drop a `fetch_` prefix and replace underscores with spaces.
  return tool.replace(/^fetch_/, '').replace(/_/g, ' ')
}

export function ToolsProgressChip({
  phases,
  analyzing,
}: {
  /** Ordered list of tool phases (insertion order = SSE arrival order). */
  phases: ToolPhase[]
  /** True once all tools are done and the LLM is streaming text. Falls
   *  back to the "Analyzing..." indicator. */
  analyzing: boolean
}) {
  if (phases.length === 0 && !analyzing) return null

  return (
    <div className="cla-tools-progress" role="status" aria-live="polite">
      {phases.map((phase, i) => {
        const label = friendlyToolLabel(phase.tool)
        return (
          <span
            key={`${phase.tool}-${i}`}
            className={
              'cla-tools-progress-step ' +
              (phase.done ? 'cla-tools-progress-done' : 'cla-tools-progress-active')
            }
          >
            {phase.done ? (
              <Check size={11} aria-hidden />
            ) : (
              <Loader2 size={11} className="cla-tools-progress-spin" aria-hidden />
            )}
            <span>{phase.done ? label : `Fetching ${label}`}</span>
          </span>
        )
      })}
      {analyzing ? (
        <span className="cla-tools-progress-step cla-tools-progress-active">
          <Loader2 size={11} className="cla-tools-progress-spin" aria-hidden />
          <span>Analyzing&hellip;</span>
        </span>
      ) : null}
    </div>
  )
}
