import { useState, type ReactNode } from 'react'
import { Icon } from './Icon'

/** localStorage key prefix — one dismissal flag per area. */
const DISMISS_PREFIX = 'clarion.setupIntro.dismissed.'

function readDismissed(area: string): boolean {
  try {
    return localStorage.getItem(DISMISS_PREFIX + area) === '1'
  } catch {
    return false
  }
}

function writeDismissed(area: string, val: boolean): void {
  try {
    if (val) localStorage.setItem(DISMISS_PREFIX + area, '1')
    else localStorage.removeItem(DISMISS_PREFIX + area)
  } catch {
    /* private mode / disabled storage — degrade to session-only */
  }
}

export interface SetupIntroProps {
  /** Stable id for persisting dismissal, e.g. 'salesforce'. */
  area: string
  /** Short heading, e.g. "What is Salesforce Mapping?" */
  title: string
  /** Plain-language explanation of what this area is and does. */
  what: ReactNode
  /** Why it matters — the payoff. */
  why: ReactNode
  /** Optional: what happens if the user skips this. */
  ifSkipped?: ReactNode
  /** Optional: who actually needs this (optionality). */
  whoNeeds?: ReactNode
}

/**
 * "About this area" intro panel for the Data Setup tabs.
 *
 * A first-time user has no idea what "Salesforce Mapping" or "Benchmarks"
 * means — this explains each area in plain, outcome-led language: what it is,
 * why it matters, what happens if skipped, and whether they even need it.
 *
 * Dismissible AND recoverable: the × persists a dismissal (so power users
 * aren't nagged), but a quiet "What's this?" affordance remains so the
 * explanation is never lost for good. Reuses the welcome-banner visual idiom.
 */
export function SetupIntro({ area, title, what, why, ifSkipped, whoNeeds }: SetupIntroProps) {
  const [dismissed, setDismissed] = useState<boolean>(() => readDismissed(area))

  const dismiss = () => {
    setDismissed(true)
    writeDismissed(area, true)
  }
  const reopen = () => {
    setDismissed(false)
    writeDismissed(area, false)
  }

  if (dismissed) {
    return (
      <button type="button" className="setup-intro-reopen" onClick={reopen}>
        <Icon name="info" size={13} /> What is this for?
      </button>
    )
  }

  return (
    <section className="setup-intro" role="note" aria-label={title}>
      <div className="setup-intro-icon" aria-hidden>
        <Icon name="info" size={18} />
      </div>
      <div className="setup-intro-body">
        <div className="setup-intro-title">{title}</div>
        <p className="setup-intro-what">{what}</p>
        <div className="setup-intro-rows">
          <div className="setup-intro-row">
            <span className="setup-intro-eye">Why it matters</span>
            <span className="setup-intro-text">{why}</span>
          </div>
          {ifSkipped && (
            <div className="setup-intro-row">
              <span className="setup-intro-eye">If you skip it</span>
              <span className="setup-intro-text">{ifSkipped}</span>
            </div>
          )}
          {whoNeeds && (
            <div className="setup-intro-row">
              <span className="setup-intro-eye">Who needs this</span>
              <span className="setup-intro-text">{whoNeeds}</span>
            </div>
          )}
        </div>
      </div>
      <button
        type="button"
        className="setup-intro-dismiss"
        onClick={dismiss}
        aria-label="Dismiss explanation"
        title="Dismiss — you can reopen it anytime"
      >
        <Icon name="x" size={14} />
      </button>
    </section>
  )
}
