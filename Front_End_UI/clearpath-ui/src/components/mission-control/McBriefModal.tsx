import { useEffect } from 'react'
import { ClarionMark } from '../brand/ClarionMark'
import { McIcon } from './McIcon'
import { AskClarionButton } from '../clarion/AskClarionButton'
import type { ModuleBrief } from '../../services/commandCenterApi'

/* ============================================================
 * McBriefModal — in-app full-content view for a daily briefing.
 * ------------------------------------------------------------
 * Replaces the previous "Read the full brief →" hint that was
 * just label inside the same button that asked the analyst.
 * The full body + supporting numbers are already in the API
 * response (just CSS-clamped on the card), so this modal opens
 * a real reading surface without a network round-trip.
 *
 * The Ask Clarion CTA at the bottom is the only path that
 * routes to the analyst — and when clicked it forwards the
 * brief id as `context_brief_id` so Clarion expands on the
 * original write-up rather than re-deriving from raw data.
 * ============================================================ */

const SOURCE_LABEL: Record<'META' | 'GOOGLE' | 'CALLS', string> = {
  META: 'Meta Ads',
  GOOGLE: 'Google Ads',
  CALLS: 'Call Tracking',
}

export interface McBriefModalProps {
  brief: ModuleBrief
  source: 'META' | 'GOOGLE' | 'CALLS'
  onClose: () => void
  /** Where the analyst lives — `/analyst` for the internal mission-control
   *  surface, `/saas/analyst` for the SaaS surface. Forwarded to the
   *  shared <AskClarionButton> so deep-links land on the right route. */
  analystPath: string
}

export function McBriefModal({ brief, source, onClose, analystPath }: McBriefModalProps) {
  // ESC closes. Mount-only effect so we don't re-bind on every render.
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [onClose])

  const severity = brief.severity || 'info'
  const metric = brief.headline_metric
  const stamp = brief.generated_at
    ? new Date(brief.generated_at).toLocaleString(undefined, {
        weekday: 'short',
        month: 'short',
        day: 'numeric',
        hour: 'numeric',
        minute: '2-digit',
      })
    : null

  return (
    <div
      className="brief-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label={`Briefing — ${brief.headline}`}
      onClick={onClose}
    >
      <div
        className="brief-modal-card"
        // Stop click propagation so clicks inside the card don't dismiss.
        onClick={(e) => e.stopPropagation()}
      >
        <header className="brief-modal-head">
          <div className="brief-modal-mark" aria-hidden>
            <ClarionMark ink="var(--accent-2)" accent="var(--accent-2)" size={22} />
          </div>
          <div className="brief-modal-head-meta">
            <div className="brief-modal-row">
              <span className="pulse-source-pill" data-source={source}>{source}</span>
              {severity === 'urgent' && <span className="pulse-urgent">Urgent</span>}
              {severity === 'watch' && <span className="pulse-watch">Watch</span>}
              <span className="brief-modal-eyebrow">
                Daily briefing · {SOURCE_LABEL[source]}
              </span>
            </div>
            {stamp && <span className="brief-modal-stamp">Generated {stamp}</span>}
          </div>
          <button
            type="button"
            className="brief-modal-close"
            onClick={onClose}
            aria-label="Close briefing"
          >
            <McIcon name="x" size={14} />
          </button>
        </header>

        <h2 className="brief-modal-headline">{brief.headline}</h2>

        <div className="brief-modal-body">{brief.body}</div>

        {metric && (
          <div className="brief-modal-numbers" aria-label="Headline metric">
            <span className="brief-modal-numbers-label">By the numbers</span>
            <div className="brief-modal-metric">
              <span className="brief-modal-metric-value">
                {metric.prefix ?? ''}
                {Number.isFinite(metric.value)
                  ? metric.value.toLocaleString()
                  : metric.value}
                {metric.suffix ?? ''}
              </span>
              <span className="brief-modal-metric-label">{metric.label}</span>
            </div>
          </div>
        )}

        <footer className="brief-modal-foot">
          {/* Migrated to the shared AskClarionButton (Phase 6 Track A2).
              The component owns URL assembly + navigation; we keep the
              original copy via `label` so the modal CTA reads identically
              to its hand-rolled predecessor. `onAfterClick` closes the
              modal once navigation has fired so the user lands on the
              analyst with a clean view. */}
          <AskClarionButton
            variant="primary"
            context={{
              kind: 'brief',
              briefId: brief.id,
              seed: brief.seed_question,
            }}
            analystPath={analystPath}
            label="Ask Clarion to expand on this"
            onAfterClick={onClose}
          />
        </footer>
      </div>
    </div>
  )
}

export default McBriefModal
