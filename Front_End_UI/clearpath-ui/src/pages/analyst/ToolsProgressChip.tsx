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

/** Active-state copy (shown with a spinner). Reads as "the analyst is in
 *  the process of getting this." Past-tense / noun-ish phrases below are
 *  for the done state. Keep both tables aligned 1:1. */
const TOOL_LABELS_ACTIVE: Record<string, string> = {
  fetch_google_ads_data: 'Pulling your Google Ads data',
  fetch_meta_ads_data: 'Pulling your Meta Ads data',
  fetch_ga4_website_data: 'Pulling your GA4 traffic data',
  fetch_salesforce_data: 'Pulling your Salesforce funnel',
  fetch_call_data: 'Pulling your CTM call data',
  search_call_notes: 'Searching your call notes',
  fetch_dialer_analytics: 'Pulling your Power Dialer analytics',
  emit_takeaways: 'Synthesizing key takeaways',
}

const TOOL_LABELS_DONE: Record<string, string> = {
  fetch_google_ads_data: 'Google Ads data',
  fetch_meta_ads_data: 'Meta Ads data',
  fetch_ga4_website_data: 'GA4 traffic data',
  fetch_salesforce_data: 'Salesforce funnel',
  fetch_call_data: 'CTM call data',
  search_call_notes: 'Call notes',
  fetch_dialer_analytics: 'Power Dialer analytics',
  emit_takeaways: 'Key takeaways',
}

export interface ToolPhase {
  /** Raw tool name from the SSE event (e.g. `fetch_meta_ads_data`). */
  tool: string
  /** Whether this phase has completed (status `done`). */
  done: boolean
}

export function friendlyToolLabel(tool: string, done = false): string {
  const table = done ? TOOL_LABELS_DONE : TOOL_LABELS_ACTIVE
  if (table[tool]) return table[tool]
  // Fallback: drop a `fetch_` prefix and replace underscores with spaces.
  const cleaned = tool.replace(/^fetch_/, '').replace(/_/g, ' ')
  return done ? cleaned : `Pulling ${cleaned}`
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
        const label = friendlyToolLabel(phase.tool, phase.done)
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
            <span>{label}</span>
          </span>
        )
      })}
      {analyzing ? (
        <span className="cla-tools-progress-step cla-tools-progress-active">
          <Loader2 size={11} className="cla-tools-progress-spin" aria-hidden />
          <span>Synthesizing your read&hellip;</span>
        </span>
      ) : null}
    </div>
  )
}
