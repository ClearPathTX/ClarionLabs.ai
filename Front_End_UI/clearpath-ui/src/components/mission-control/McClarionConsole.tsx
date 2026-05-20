import { useEffect, useMemo, useRef, useState } from 'react'
import { McIcon } from './McIcon'
import { ClarionMark } from '../brand/ClarionMark'
import type {
  ConsoleStarter,
  ConsoleStarterSource,
} from '../../services/commandCenterApi'

/* ============================================================
 * McClarionConsole — the centerpiece of the Command Center hero
 * ------------------------------------------------------------
 * v2.2: full-row width (no more 9/3 split), aura-ringed brand mark,
 * shimmering border on the asker, typed-placeholder rotation,
 * 6 starter chips in a 3×2 grid with attribution badges (META,
 * GOOGLE, BRIEF, PIPELINE, OPS).
 *
 * The eyebrow above the starters now reads "Clarion suggests · N
 * questions from your data" so users understand the chips are
 * data-driven, not hardcoded suggestions.
 *
 * Submit hands the prompt back to the parent via onAsk; the parent
 * already knows how to navigate to /analyst?q=… (preserves the
 * existing wiring from MissionControl.handleAsk).
 * ============================================================ */

/** Cap renders at 6. The backend already LIMITs at 6 too, but defend
 *  in depth so a misbehaving fixture can't blow up the layout. */
const MAX_STARTERS = 6
const SKELETON_STARTERS = 6

/** Placeholder rotation cycle — only animates while the textarea is empty. */
const PLACEHOLDER_ROTATION_MS = 4500
const PLACEHOLDER_PROMPTS = [
  'Ask Clarion anything — Meta CPM, Google CPL, campaign performance…',
  'Where can I scale spend without hurting CPL?',
  'Which Meta campaigns are showing creative fatigue?',
  'What’s driving Google Ads conversions this week?',
]

/** Source badge label — displayed as a small chip on the right edge of
 *  each starter. Maps the backend's source enum to a short, scannable
 *  display string. */
const SOURCE_LABEL: Record<ConsoleStarterSource, string> = {
  META: 'Meta',
  GOOGLE: 'Google',
  BRIEF: 'Brief',
  PIPELINE: 'Pipeline',
  OPS: 'Ops',
}

export interface McClarionConsoleProps {
  /** First name from auth — drives the greeting. */
  userFirstName?: string
  /** Active facility name (Epic 12 Phase 3.4). Surfaced as a small chip
   *  next to the greeting so the user can confirm which facility Clarion
   *  is reading from. Null in org-admin "all facilities" aggregate mode.
   *  Optional so single-facility orgs / pre-3.4 callers don't break. */
  facilityName?: string | null
  /** Server-driven starters from /command-center/state-of-business. */
  starters: ConsoleStarter[]
  /** Submit handler — receives the textarea contents (or starter prompt). */
  onAsk: (query: string) => void
  /** "Open Analyst" handler — routes to the analyst page with no
   *  prefilled prompt. v2.3 secondary CTA next to "Ask Clarion". */
  onOpenAnalyst?: () => void
  /** Loading state — true until the starters API resolves. */
  loadingStarters?: boolean
}

function greeting(): string {
  const h = new Date().getHours()
  if (h < 12) return 'Good morning'
  if (h < 17) return 'Good afternoon'
  return 'Good evening'
}

export function McClarionConsole({
  userFirstName,
  facilityName,
  starters,
  onAsk,
  onOpenAnalyst,
  loadingStarters,
}: McClarionConsoleProps) {
  const [query, setQuery] = useState('')
  const [placeholderIdx, setPlaceholderIdx] = useState(0)
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  // Autofocus on mount so the user can start typing immediately. Don't
  // refocus on subsequent renders — that would steal focus from anyone
  // interacting with the rest of the page.
  useEffect(() => {
    textareaRef.current?.focus()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Rotate the placeholder while the textarea is empty so the asker
  // signals "this is alive" without being noisy. Pauses while the user
  // is typing so we never disrupt them mid-thought.
  useEffect(() => {
    if (query.length > 0) return
    const id = setInterval(
      () => setPlaceholderIdx((i) => (i + 1) % PLACEHOLDER_PROMPTS.length),
      PLACEHOLDER_ROTATION_MS,
    )
    return () => clearInterval(id)
  }, [query])

  const submit = () => {
    const v = query.trim()
    if (v.length === 0) return
    onAsk(v)
    setQuery('')
  }

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    // Enter submits, Shift+Enter inserts a newline. Standard chat UX.
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      submit()
    }
  }

  const visibleStarters = useMemo(
    () => starters.slice(0, MAX_STARTERS),
    [starters],
  )

  const placeholder = PLACEHOLDER_PROMPTS[placeholderIdx]

  return (
    <section
      className="mc-console"
      aria-label="Talk to Clarion"
      role="region"
    >
      {/* Header: brand mark inside an aura ring + greeting line.
          The aura is a CSS-only outer ring that pulses on the same beat
          as the mark so the entire emblem reads as "Clarion is alive." */}
      <header className="mc-console-head">
        <div className="mc-console-aura" aria-hidden>
          <span className="mc-console-aura-ring" />
          <div className="mc-console-mark mc-clarion-pulse">
            {/* ink="var(--ink)" follows the theme automatically — light
                mode flips to dark ink via design-system tokens. */}
            <ClarionMark ink="var(--ink)" />
          </div>
        </div>
        <div className="mc-console-head-text">
          <div className="mc-console-eyebrow">
            Clarion · your AI analyst
            {facilityName && (
              <>
                {' · '}
                <span
                  className="mc-console-facility"
                  title="Clarion's reads are scoped to this facility"
                  data-testid="mc-console-facility"
                >
                  {facilityName}
                </span>
              </>
            )}
          </div>
          <h1 className="mc-console-greet">
            {greeting()}, <em>{userFirstName ?? 'there'}</em>.
          </h1>
        </div>
      </header>

      {/* The ask: large textarea + submit. The wrapper carries a slow
          shimmer animation along its border so the asker reads as a
          "live" surface, not an inline search box. Placeholder rotates
          every ~4.5s while empty. */}
      <div className="mc-console-ask">
        <span className="mc-console-ask-shimmer" aria-hidden />
        <textarea
          ref={textareaRef}
          className="mc-console-input"
          placeholder={placeholder}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={handleKeyDown}
          rows={4}
          aria-label="Ask Clarion a question"
        />
        <div className="mc-console-ask-foot">
          <span className="mc-console-hint">
            <kbd className="mc-console-kbd">⏎</kbd> to ask ·{' '}
            <kbd className="mc-console-kbd">⇧⏎</kbd> for newline
          </span>
          <div className="mc-console-go-row">
            {onOpenAnalyst && (
              <button
                type="button"
                className="mc-console-go-secondary"
                onClick={onOpenAnalyst}
                title="Open the full Clarion analyst page"
              >
                Open Analyst
                <McIcon name="arrow-right" size={11} />
              </button>
            )}
            <button
              type="button"
              className="mc-console-go"
              onClick={submit}
              disabled={query.trim().length === 0}
            >
              <McIcon name="sparkles" size={13} />
              Ask Clarion
              <McIcon name="arrow-right" size={12} />
            </button>
          </div>
        </div>
      </div>

      {/* Suggested starters. Server-driven from clarion_starters table.
          v2.2: 6 chips in a 3×2 grid, each with an attribution badge
          showing the data source that triggered the suggestion. The
          eyebrow framing makes it clear these came from Clarion analyzing
          the user's data, not a hardcoded list. */}
      <div className="mc-console-starters" aria-label="Suggested questions">
        <div className="mc-console-starters-label">
          <McIcon name="sparkles" size={11} />
          <span>
            Clarion suggests ·{' '}
            <strong>
              {loadingStarters ? '…' : visibleStarters.length}
            </strong>{' '}
            questions from your data
          </span>
        </div>
        <div className="mc-console-starters-grid">
          {loadingStarters
            ? Array.from({ length: SKELETON_STARTERS }).map((_, i) => (
                <div
                  key={`sk-${i}`}
                  className="mc-console-starter mc-console-starter-skeleton"
                />
              ))
            : visibleStarters.map((s, i) => (
                <button
                  key={`${s.label}-${i}`}
                  type="button"
                  className="mc-console-starter"
                  onClick={() => onAsk(s.prompt)}
                  title={s.prompt}
                  data-source={s.source ?? undefined}
                >
                  <McIcon name={s.icon || 'sparkles'} size={12} />
                  <span className="mc-console-starter-label">{s.label}</span>
                  {s.source && (
                    <span className="mc-console-starter-attribution">
                      {SOURCE_LABEL[s.source]}
                    </span>
                  )}
                </button>
              ))}
        </div>
      </div>
    </section>
  )
}

export default McClarionConsole
