import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { authApi } from '../services/authApi'
import { apiFetch } from '../services/apiFetch'
import { API_URL } from '../config'
import { BENWidget } from './BENWidget'

/** Exact-match routes where the B.E.N. widget should NOT render.
 *  - Public/auth pages: no user context
 *  - Full B.E.N. page: the widget is redundant there
 *  - Mission Control dashboards: keep the UI clean */
const EXCLUDED_PATHS = [
  '/',
  '/login',
  '/client-login',
  '/reset-password',
  '/privacy',
  '/cookie-policy',
  '/saas/register',
  '/verify-email',
  '/ben',
  '/saas/ben',
  '/home',
  '/saas/dashboard',
]

/** Prefix-match routes where the widget should NOT render. Anything
 *  under these prefixes (e.g. `/analyst/templates/123`,
 *  `/saas/analyst/template-runs/45`) is excluded. The analyst surface
 *  has its own knowledge canvas + sidebar; the floating BEN widget
 *  competes for the same chrome space, so we suppress it here. */
const EXCLUDED_PREFIXES = [
  '/analyst',
  '/saas/analyst',
]

// Cached BEN-access probe result so we don't repeatedly call a 403
// endpoint on every navigation. Cleared on logout (see authApi.logout)
// and on session repair (see authApi.repairLegacySession).
//
// Cache key bumped to v2 once already; bumped to v3 here when the probe
// loop changed to skip caching for internal users — old `denied` rows
// from internal sessions would otherwise leak into the new behavior.
const BEN_ACCESS_KEY = 'ben_access_v3'

type BenAccessState = 'unknown' | 'allowed' | 'denied'

function readCachedAccess(): BenAccessState {
  try {
    const v = sessionStorage.getItem(BEN_ACCESS_KEY)
    if (v === 'allowed' || v === 'denied') return v
  } catch {
    // sessionStorage unavailable — fall through to unknown
  }
  return 'unknown'
}

export function BENWidgetGlobal() {
  const location = useLocation()
  const [access, setAccess] = useState<BenAccessState>(readCachedAccess)

  // Probe the BEN endpoint exactly once per session — only for SaaS tenants
  // whose plan might not include BEN. Internal Clarion users always have
  // access, so we short-circuit them to `'allowed'` without hitting the
  // endpoint at all. This avoids the cache-poisoning failure mode where
  // a transient 403 (e.g. during a deploy or capability-gate change) gets
  // stuck as `denied` for the rest of the session.
  useEffect(() => {
    if (access !== 'unknown') return
    if (!authApi.isAuthenticated() || authApi.isClient()) return

    // Internal users: skip the probe, always allow.
    if (authApi.isInternal()) {
      setAccess('allowed')
      try {
        sessionStorage.setItem(BEN_ACCESS_KEY, 'allowed')
      } catch {
        // ignore
      }
      return
    }

    let cancelled = false
    apiFetch(`${API_URL}/ben/eligibility/checks?page_size=1&page=1`)
      .then((r) => {
        if (cancelled) return
        const next: BenAccessState = r.status === 403 ? 'denied' : 'allowed'
        setAccess(next)
        try {
          sessionStorage.setItem(BEN_ACCESS_KEY, next)
        } catch {
          // ignore storage write failures
        }
      })
      .catch(() => {
        // Network/auth failures — leave access as 'unknown' so we try
        // again on the next mount.
      })
    return () => {
      cancelled = true
    }
  }, [access])

  if (EXCLUDED_PATHS.includes(location.pathname)) return null
  if (
    EXCLUDED_PREFIXES.some(
      (prefix) =>
        location.pathname === prefix ||
        location.pathname.startsWith(`${prefix}/`),
    )
  ) {
    return null
  }
  if (!authApi.isAuthenticated()) return null
  if (authApi.isClient()) return null
  if (access === 'denied') return null

  return <BENWidget />
}
