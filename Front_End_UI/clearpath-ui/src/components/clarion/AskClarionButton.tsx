/**
 * AskClarionButton — Phase 6 Track A.
 *
 * Single shared "Ask Clarion about this" entry point for every cross-surface
 * deep-link into the analyst. Replaces three near-duplicate hand-rolled CTAs
 * (Pulse insight/action buttons, BriefModal bottom CTA, future SynthReport
 * chart overlay) with one component that owns:
 *
 *   - URL assembly (`q`, `context_brief_id` | `context_takeaway_id` |
 *     `context_notification_id`) — discriminated by `context.kind`.
 *   - Navigation via react-router `useNavigate`.
 *   - Three visual treatments — `primary` (modal CTA), `inline` (per-item
 *     button), `overlay` (chart hover overlay). All three render the same
 *     icon + label, only the wrapper class differs.
 *
 * The component never directly mutates DOM or fires API calls. Surfaces feed
 * a typed payload in; the URL clears once `AnalystV3` consumes its query
 * params on mount, so a refresh doesn't re-fire the seeded turn.
 */
import type { ReactElement } from 'react'
import { Sparkles } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import './AskClarionButton.css'


export type AskClarionContext =
  | { kind: 'brief';        briefId: number;        seed: string }
  | { kind: 'takeaway';     takeawayId: number;     seed: string }
  | { kind: 'notification'; notificationId: number; seed: string }
  | {
      kind: 'chart'
      seed: string
      // No row id — chart instances aren't persisted in Phase 6. The seed
      // string is the only carry-over. Optional metadata for telemetry.
      chartContext?: { reportType: string; metric: string; window: string }
    }
  // Phase 7 Track A — template-run deep-link. Used by the "your scheduled
  // report ran" notification render branch and the recent-runs sidebar
  // section so the analyst grounds the follow-up in stored result_blocks.
  | { kind: 'template_run'; templateRunId: number; seed: string }
  // Phase 7 Track A — "What changed" view. Both windows ride into the
  // analyst URL; the backend composes a paired-period directive that
  // re-uses Phase 5's Compare-to substrate at the response level (no new
  // BlockType). Used by the sidebar "since last login" CTA AND the
  // dashboard date-range picker.
  | {
      kind: 'change_view'
      windowStartIso: string
      windowEndIso: string
      seed: string
    }

export type AskClarionVariant = 'primary' | 'inline' | 'overlay'


export interface AskClarionButtonProps {
  context: AskClarionContext
  variant?: AskClarionVariant
  /** Where the analyst lives. Pulse + dashboards pass `/saas/analyst` for
   *  the SaaS surface and `/analyst` for the internal mission-control
   *  surface. Defaults to `/analyst` so basic embeds work without prop. */
  analystPath?: string
  /** Override the rendered label. Defaults to "Ask Clarion about this". */
  label?: string
  /** When true, the button takes no extra width — used inside dense rows. */
  compact?: boolean
  /** Forwarded to the underlying <button>. */
  className?: string
  /** Forwarded to the underlying <button>. */
  ariaLabel?: string
  /** Optional click hook for telemetry. Fires AFTER navigation. */
  onAfterClick?: () => void
}


export function AskClarionButton({
  context,
  variant = 'inline',
  analystPath = '/analyst',
  label = 'Ask Clarion about this',
  compact = false,
  className = '',
  ariaLabel,
  onAfterClick,
}: AskClarionButtonProps): ReactElement {
  const navigate = useNavigate()

  const handleClick = () => {
    const url = buildAskClarionUrl(context, analystPath)
    navigate(url)
    onAfterClick?.()
  }

  const variantClass = `cla-ask-clarion--${variant}`
  const compactClass = compact ? 'cla-ask-clarion--compact' : ''

  return (
    <button
      type="button"
      className={`cla-ask-clarion ${variantClass} ${compactClass} ${className}`.trim()}
      onClick={handleClick}
      aria-label={ariaLabel ?? label}
      title={label}
    >
      <Sparkles size={14} aria-hidden="true" className="cla-ask-clarion__icon" />
      <span className="cla-ask-clarion__label">{label}</span>
    </button>
  )
}


/**
 * Pure URL builder. Exposed for unit testing — the component itself goes
 * through `useNavigate`, but we want to be able to assert URL shape
 * without mounting React.
 */
export function buildAskClarionUrl(
  context: AskClarionContext,
  analystPath: string
): string {
  const params = new URLSearchParams({ q: context.seed })
  switch (context.kind) {
    case 'brief':
      params.set('context_brief_id', String(context.briefId))
      break
    case 'takeaway':
      params.set('context_takeaway_id', String(context.takeawayId))
      break
    case 'notification':
      params.set('context_notification_id', String(context.notificationId))
      break
    case 'chart':
      // No grounding id — the seed prompt is the only payload.
      break
    case 'template_run':
      params.set('context_template_run_id', String(context.templateRunId))
      break
    case 'change_view':
      // Both windows ride together; backend is a silent no-op if either
      // is missing or end <= start.
      params.set('change_window_start', context.windowStartIso)
      params.set('change_window_end', context.windowEndIso)
      break
  }
  return `${analystPath}?${params.toString()}`
}
