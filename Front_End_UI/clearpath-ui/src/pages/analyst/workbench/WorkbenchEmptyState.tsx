/**
 * WorkbenchEmptyState — icon-led empty state for the templates workbench.
 *
 * Mirrors the .gads-ga4-prompt pattern from google-ads-v2.css: 56px
 * accent-soft icon tile + dashed border + headline + value-prop paragraph +
 * optional CTA button. Used in the middle pane (no template selected) and
 * right pane (no run history yet / no template selected).
 */
import type { ReactNode } from 'react'

export interface WorkbenchEmptyStateProps {
  /** Icon to render inside the 56px accent-soft tile. Pass a Lucide icon
   *  at size 24 for visual parity with .gads-ga4-prompt-icon. */
  icon: ReactNode
  title: string
  body: ReactNode
  cta?: {
    label: string
    onClick: () => void
  }
  /** Optional smaller "muted" variant — softer dashed border, lower
   *  contrast — used when the empty state is contextual (e.g. right pane
   *  before a template is selected) rather than the primary onboarding
   *  surface (left rail with zero templates). */
  muted?: boolean
}


export function WorkbenchEmptyState({
  icon,
  title,
  body,
  cta,
  muted = false,
}: WorkbenchEmptyStateProps) {
  return (
    <div
      className={
        muted
          ? 'cla-wb-empty cla-wb-empty--muted'
          : 'cla-wb-empty'
      }
      data-testid="workbench-empty-state"
    >
      <div className="cla-wb-empty-icon" aria-hidden="true">
        {icon}
      </div>
      <h3 className="cla-wb-empty-title">{title}</h3>
      <div className="cla-wb-empty-body">{body}</div>
      {cta ? (
        <button
          type="button"
          className="cla-actbtn cla-actbtn-primary cla-wb-empty-cta"
          onClick={cta.onClick}
          data-testid="workbench-empty-cta"
        >
          {cta.label}
        </button>
      ) : null}
    </div>
  )
}

export default WorkbenchEmptyState
