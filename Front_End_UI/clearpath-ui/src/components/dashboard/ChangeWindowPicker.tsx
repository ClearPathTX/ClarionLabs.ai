/**
 * ChangeWindowPicker — Phase 7 Track B3.
 *
 * Dashboard-home tile that lets the user pick any two dates and route
 * the comparison through Clarion. Shares the same backend pathway as
 * the sidebar `WhatChangedCTA`: both fire an AskClarionButton with
 * `kind='change_view'`, and Track A1's
 * `_build_change_window_grounding_section` composes the
 * paired-period directive on the analyst side.
 *
 * Date → ISO conversion:
 *   - `<input type="date">` returns YYYY-MM-DD strings (no time).
 *   - Start gets `T00:00:00Z`, end gets `T23:59:59Z` so the backend
 *     receives a real datetime that spans the full day in UTC.
 *
 * Validation:
 *   - "Compare" disabled until BOTH dates are filled and end > start.
 *   - When end <= start, an inline error is shown beneath the inputs.
 *
 * Tokens only — no hard-coded colors. The card sits in the dashboard
 * tile/card layout next to other Mission Control banners.
 */
import { useMemo, useState } from 'react'

import { AskClarionButton, type AskClarionContext } from '../clarion/AskClarionButton'

interface ChangeWindowPickerProps {
  /** Override the analyst path for SaaS vs internal. Defaults to
   *  `/analyst`; SaaS callers pass `/saas/analyst`. */
  analystPath?: string
}

export function ChangeWindowPicker({ analystPath }: ChangeWindowPickerProps) {
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')

  const validation = useMemo(() => {
    if (!start || !end) return { ok: false, error: null as string | null }
    // Compare as strings — YYYY-MM-DD orders lexicographically.
    if (end <= start) {
      return { ok: false, error: 'End date must be after start date.' }
    }
    return { ok: true, error: null }
  }, [start, end])

  const context: AskClarionContext = {
    kind: 'change_view',
    windowStartIso: start ? `${start}T00:00:00Z` : '',
    windowEndIso: end ? `${end}T23:59:59Z` : '',
    seed: validation.ok
      ? `What changed between ${formatFriendly(start)} and ${formatFriendly(end)}?`
      : 'What changed between these dates?',
  }

  return (
    <section
      className="cla-change-window-picker"
      data-testid="change-window-picker"
      aria-labelledby="cla-change-window-title"
    >
      <header className="cla-change-window-picker__head">
        <h3
          id="cla-change-window-title"
          className="cla-change-window-picker__title"
        >
          Compare two time periods
        </h3>
        <p className="cla-change-window-picker__hint">
          Pick any two dates and Clarion will diff your account.
        </p>
      </header>

      <div className="cla-change-window-picker__row">
        <label className="cla-change-window-picker__field">
          <span className="cla-change-window-picker__label">Start</span>
          <input
            type="date"
            className="cla-change-window-picker__input"
            value={start}
            onChange={(e) => setStart(e.target.value)}
            data-testid="change-window-start"
            aria-label="Start date"
          />
        </label>

        <label className="cla-change-window-picker__field">
          <span className="cla-change-window-picker__label">End</span>
          <input
            type="date"
            className="cla-change-window-picker__input"
            value={end}
            onChange={(e) => setEnd(e.target.value)}
            data-testid="change-window-end"
            aria-label="End date"
          />
        </label>
      </div>

      {validation.error ? (
        <div
          className="cla-change-window-picker__error"
          role="alert"
          data-testid="change-window-error"
        >
          {validation.error}
        </div>
      ) : null}

      <div className="cla-change-window-picker__actions">
        {validation.ok ? (
          <AskClarionButton
            context={context}
            variant="primary"
            analystPath={analystPath}
            label="Compare"
            ariaLabel="Compare these two dates with Clarion"
            className="cla-change-window-picker__submit"
          />
        ) : (
          <button
            type="button"
            className="cla-ask-clarion cla-ask-clarion--primary cla-change-window-picker__submit"
            disabled
            aria-disabled="true"
            data-testid="change-window-submit-disabled"
          >
            <span className="cla-ask-clarion__label">Compare</span>
          </button>
        )}
      </div>
    </section>
  )
}

/**
 * Friendly date format for the seed prompt — e.g. "Apr 1, 2026".
 * `<input type="date">` returns YYYY-MM-DD; we parse manually rather
 * than going through `new Date(str)` (which is locale-and-TZ-flaky for
 * date-only inputs) so the displayed month/day always matches what the
 * user picked.
 */
function formatFriendly(ymd: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(ymd)
  if (!m) return ymd
  const [, year, month, day] = m
  const monthIdx = Number(month) - 1
  const months = [
    'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
    'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec',
  ]
  if (monthIdx < 0 || monthIdx > 11) return ymd
  // Strip leading zero from the day to read like "Apr 1" not "Apr 01".
  const dayNum = Number(day)
  return `${months[monthIdx]} ${dayNum}, ${year}`
}

export default ChangeWindowPicker
