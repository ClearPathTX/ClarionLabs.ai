/**
 * RecurringPromptBanner — Phase 7 Track A3.
 *
 * Surfaces a dismissible banner inside the analyst chat header when the
 * backend detects a user prompt asked >= 3 times in the last 30 days
 * that doesn't already have a template covering it. Clicking "Save as
 * template" pre-fills the standard SaveAsTemplateModal with the
 * detected representative prompt.
 *
 * Dismissal: signature-based via sessionStorage so the same suggestion
 * doesn't re-pop within a session if the user said no.
 *
 * Quiet failure: if the endpoint 404s, 401s, or returns nothing useful,
 * the banner stays unmounted. It's a growth lever, not a critical path
 * — never block the analyst UI on a failed fetch.
 */
import { useCallback, useEffect, useState } from 'react'
import { BookmarkPlus, X, Sparkles } from 'lucide-react'
import templatesApi, { type RecurringPrompt } from '../../services/templatesApi'

const DISMISSED_KEY = 'tpl.recurring_prompts.dismissed_v1'

function readDismissed(): Set<string> {
  try {
    const raw = window.sessionStorage.getItem(DISMISSED_KEY)
    if (!raw) return new Set()
    const parsed = JSON.parse(raw)
    if (Array.isArray(parsed)) {
      return new Set(parsed.filter((s) => typeof s === 'string'))
    }
  } catch {
    /* corrupt storage — ignore */
  }
  return new Set()
}

function writeDismissed(sigs: Set<string>): void {
  try {
    window.sessionStorage.setItem(DISMISSED_KEY, JSON.stringify(Array.from(sigs)))
  } catch {
    /* sessionStorage unavailable — ignore */
  }
}

export interface RecurringPromptBannerProps {
  /** Called when the user clicks "Save as template" — the parent
   *  opens the SaveAsTemplateModal with the chosen prompt's text
   *  pre-filled as the seed. The parent should call
   *  `markPromptHandled(signature)` after the modal closes
   *  successfully so this suggestion doesn't re-pop. */
  onSavePrompt: (prompt: RecurringPrompt) => void
}

export function RecurringPromptBanner({ onSavePrompt }: RecurringPromptBannerProps) {
  const [suggestion, setSuggestion] = useState<RecurringPrompt | null>(null)
  const [dismissed, setDismissed] = useState<Set<string>>(readDismissed)

  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const prompts = await templatesApi.getRecurringPrompts()
        if (cancelled) return
        // Pick the first prompt not already dismissed this session.
        const next = prompts.find((p) => !dismissed.has(p.cluster_signature))
        setSuggestion(next ?? null)
      } catch {
        // Quiet failure — see file header.
        if (!cancelled) setSuggestion(null)
      }
    })()
    return () => {
      cancelled = true
    }
    // We intentionally don't re-fetch when `dismissed` changes — the
    // initial fetch already covers all suggestions; dismissal just
    // hides the current one and reveals the next from the cached list.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const handleDismiss = useCallback(() => {
    if (!suggestion) return
    setDismissed((prev) => {
      const next = new Set(prev)
      next.add(suggestion.cluster_signature)
      writeDismissed(next)
      return next
    })
    setSuggestion(null)
  }, [suggestion])

  const handleSave = useCallback(() => {
    if (!suggestion) return
    onSavePrompt(suggestion)
    // Mark dismissed so we don't re-pop the same suggestion if the
    // user opens and closes the modal without saving. The parent
    // shouldn't need to re-call markPromptHandled in that case.
    setDismissed((prev) => {
      const next = new Set(prev)
      next.add(suggestion.cluster_signature)
      writeDismissed(next)
      return next
    })
    setSuggestion(null)
  }, [suggestion, onSavePrompt])

  if (!suggestion) return null

  // Truncate the representative text for display — full text goes into
  // the modal as the seed. Keep ~80 chars so the banner stays single-line
  // on most viewports.
  const previewText =
    suggestion.representative_text.length > 80
      ? suggestion.representative_text.slice(0, 77) + '…'
      : suggestion.representative_text

  return (
    <div className="cla-recurring-banner" data-testid="recurring-prompt-banner">
      <Sparkles size={13} aria-hidden className="cla-recurring-banner-icon" />
      <div className="cla-recurring-banner-body">
        <span className="cla-recurring-banner-lede">
          You've asked this {suggestion.occurrence_count}× this month:
        </span>
        <span
          className="cla-recurring-banner-prompt"
          title={suggestion.representative_text}
        >
          "{previewText}"
        </span>
        <span className="cla-recurring-banner-cta">
          Save it as a template?
        </span>
      </div>
      <div className="cla-recurring-banner-actions">
        <button
          type="button"
          className="cla-actbtn cla-actbtn-primary"
          onClick={handleSave}
          data-testid="recurring-prompt-save-btn"
        >
          <BookmarkPlus size={12} aria-hidden /> Save as template
        </button>
        <button
          type="button"
          className="cla-iconbtn"
          onClick={handleDismiss}
          title="Dismiss"
          aria-label="Dismiss suggestion"
          data-testid="recurring-prompt-dismiss-btn"
        >
          <X size={12} />
        </button>
      </div>
    </div>
  )
}

export default RecurringPromptBanner
