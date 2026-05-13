/**
 * WhatChangedCTA — Phase 7 Track B3.
 *
 * Sidebar entry point for the "What changed since you were last here?"
 * paired-period analysis. Renders a single AskClarionButton (kind:
 * `change_view`) wired to the analyst, where Track A1's
 * `_build_change_window_grounding_section` composes a comparison
 * directive that re-uses Phase 5's Compare-to substrate at the response
 * level (existing `comparison_summary` + `trend_summary` renderers — no
 * new BlockType).
 *
 * Window math:
 *   - `windowStartIso` = user.last_login.toISOString() (or 7 days ago
 *     if last_login is missing — first session ever).
 *   - `windowEndIso`   = now.
 *
 * Suppression:
 *   - When `(now - last_login) < 1 hour`, the section returns `null`.
 *     There's no useful delta to show right after the user just logged
 *     in / refreshed.
 *
 * Collapsed-rail support:
 *   - Mirrors AnomaliesSection — when `collapsed` is true, render a
 *     small icon-only button. Clicking it lifts the rail (parent's
 *     `onExpand`) and the user can then click the full CTA. We don't
 *     fire navigation directly from the collapsed icon because the
 *     change-view directive has user-meaningful seed copy that should
 *     remain visible until clicked.
 */
import { useEffect, useMemo, useState } from 'react'
import { History } from 'lucide-react'

import { AskClarionButton, type AskClarionContext } from '../../components/clarion/AskClarionButton'
import { authApi, type User } from '../../services/authApi'

const SUPPRESS_THRESHOLD_MS = 60 * 60 * 1000 // 1 hour
const FALLBACK_WINDOW_MS = 7 * 24 * 60 * 60 * 1000 // 7 days
const SEED_PROMPT = 'What changed in my account since I was last here?'

interface WhatChangedCTAProps {
  /** When true, render the rail-mode (icon only). Mirrors
   *  AnomaliesSection's API surface. */
  collapsed?: boolean
  /** Click handler for the rail icon — typically lifts the sidebar out
   *  of collapsed mode. No-op when not provided. */
  onExpand?: () => void
  /** Override the analyst path for SaaS vs internal. Defaults to
   *  `/analyst`; SaaS callers pass `/saas/analyst`. */
  analystPath?: string
  /** Test seam: inject a fixed "now" so suppression and ISO emission
   *  are deterministic in unit tests. Defaults to `Date.now()`. */
  now?: number
  /** Test seam: inject a User directly instead of fetching `/auth/me`.
   *  When provided, skips the fetch entirely. */
  user?: User | null
}

export function WhatChangedCTA({
  collapsed = false,
  onExpand,
  analystPath,
  now,
  user: userProp,
}: WhatChangedCTAProps) {
  const [fetchedUser, setFetchedUser] = useState<User | null>(null)
  const [hydrated, setHydrated] = useState(userProp !== undefined)

  // Synchronously hydrate from the cached user to paint the CTA on
  // first render — `/auth/me` only refines the value. We deliberately
  // don't gate the render on the network fetch: the localStorage user
  // already has `last_login` if the caller hydrated it from a previous
  // /auth/me hit, and we fall back gracefully when it doesn't.
  useEffect(() => {
    if (userProp !== undefined) return
    let cancelled = false

    const cached = authApi.getUser()
    if (cached) setFetchedUser(cached)

    void authApi
      .getCurrentUser()
      .then((u) => {
        if (cancelled) return
        setFetchedUser(u)
      })
      .catch(() => {
        // Silent — we'll fall back to the cached user (or null), and
        // the CTA's own missing-last_login branch will use the 7-day
        // fallback window. We don't want a transient `/auth/me` 401 to
        // hide the entry point entirely.
      })
      .finally(() => {
        if (!cancelled) setHydrated(true)
      })

    return () => {
      cancelled = true
    }
  }, [userProp])

  const user = userProp !== undefined ? userProp : fetchedUser
  const nowMs = now ?? Date.now()

  const window = useMemo(() => {
    const lastLogin = user?.last_login ? new Date(user.last_login) : null
    if (lastLogin && Number.isFinite(lastLogin.getTime())) {
      const ageMs = nowMs - lastLogin.getTime()
      if (ageMs < SUPPRESS_THRESHOLD_MS) {
        // Within the suppress threshold — render nothing.
        return null
      }
      return {
        startIso: lastLogin.toISOString(),
        endIso: new Date(nowMs).toISOString(),
      }
    }
    // Missing or invalid last_login (first session?) — fall back to a
    // generic 7-day window so the CTA still lands on a real comparison.
    return {
      startIso: new Date(nowMs - FALLBACK_WINDOW_MS).toISOString(),
      endIso: new Date(nowMs).toISOString(),
    }
  }, [user, nowMs])

  // Don't render anything until we've hydrated — avoids a flash of the
  // CTA disappearing once the suppression check runs. When `userProp`
  // is provided, we treat it as already hydrated.
  if (!hydrated) return null
  if (window === null) return null

  const context: AskClarionContext = {
    kind: 'change_view',
    windowStartIso: window.startIso,
    windowEndIso: window.endIso,
    seed: SEED_PROMPT,
  }

  if (collapsed) {
    return (
      <button
        type="button"
        className="cla-rail-action cla-what-changed-rail"
        onClick={onExpand}
        aria-label="What changed since you were last here"
        title="What changed since you were last here"
        data-testid="what-changed-rail"
      >
        <History size={16} />
      </button>
    )
  }

  return (
    <div
      className="cla-what-changed-section"
      data-testid="what-changed-section"
    >
      <div className="cla-what-changed-header">
        <span>Since last visit</span>
      </div>
      <AskClarionButton
        context={context}
        variant="inline"
        analystPath={analystPath}
        label="What changed since you were last here"
        ariaLabel="What changed since you were last here"
        className="cla-what-changed-cta"
      />
    </div>
  )
}

export default WhatChangedCTA
