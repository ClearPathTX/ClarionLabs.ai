import { useEffect } from 'react'
import { ClarionMark } from '../brand/ClarionMark'
import { McIcon } from './McIcon'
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
  /** Seeds the analyst with a question grounded in this brief.
   *  briefId is the row id from clarion_briefs — backend uses it to
   *  prepend the original brief to the system prompt. */
  onAsk: (q: string, ctx: { briefId: number }) => void
}

export function McBriefModal({ brief, source, onClose, onAsk }: McBriefModalProps) {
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
          <button
            type="button"
            className="brief-modal-ask"
            onClick={() =>
              onAsk(brief.seed_question, { briefId: brief.id })
            }
          >
            <McIcon name="sparkles" size={12} />
            Ask Clarion to expand on this
            <McIcon name="arrow-right" size={12} />
          </button>
        </footer>
      </div>
    </div>
  )
}

export default McBriefModal
