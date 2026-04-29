import { useCallback, useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { PendingDeletionBanner } from './PendingDeletionBanner'
import { authApi } from '../services/authApi'
import { saasApi } from '../services/saasApi'

type AuthMode = 'internal' | 'saas'

interface DeletionState {
  authMode: AuthMode
  scheduledFor: string | null
}

// Most users never have a pending deletion — fetching /me on every route change
// for the 99% no-op case wastes bandwidth. Cache the last lookup result in
// sessionStorage with a stale-time so we only re-fetch periodically. Code that
// changes deletion status (request / cancel) dispatches `deletion-status-changed`
// to force an immediate refresh.
const CACHE_KEY = 'deletion_status_cache_v1'
const STALE_MS = 60_000
const INVALIDATION_EVENT = 'deletion-status-changed'

interface CachedLookup {
  // null = explicitly no pending deletion. A DeletionState = pending deletion.
  state: DeletionState | null
  fetchedAt: number
}

const readCache = (): CachedLookup | null => {
  try {
    const raw = sessionStorage.getItem(CACHE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as CachedLookup
    if (Date.now() - parsed.fetchedAt > STALE_MS) return null
    return parsed
  } catch {
    return null
  }
}

const writeCache = (state: DeletionState | null) => {
  try {
    sessionStorage.setItem(CACHE_KEY, JSON.stringify({ state, fetchedAt: Date.now() }))
  } catch {
    // sessionStorage may be unavailable (private mode, quota); fall through.
  }
}

const clearCache = () => {
  try {
    sessionStorage.removeItem(CACHE_KEY)
  } catch {
    // sessionStorage may be unavailable; fall through.
  }
}

export const PendingDeletionBannerGlobal = () => {
  const location = useLocation()
  const [state, setState] = useState<DeletionState | null>(() => readCache()?.state ?? null)

  const fetchStatus = useCallback(async () => {
    const isSaaS = localStorage.getItem('is_saas_user') === 'true'
    try {
      if (isSaaS) {
        if (!localStorage.getItem('saas_token')) return
        const profile = await saasApi.getProfile()
        if (profile.deletion_status === 'pending' && profile.deletion_scheduled_for) {
          const next = { authMode: 'saas' as const, scheduledFor: profile.deletion_scheduled_for }
          setState(next)
          writeCache(next)
        } else {
          setState(null)
          writeCache(null)
        }
      } else {
        if (!authApi.isAuthenticated()) return
        const user = await authApi.getCurrentUser()
        if (user.deletion_status === 'pending' && user.deletion_scheduled_for) {
          const next = { authMode: 'internal' as const, scheduledFor: user.deletion_scheduled_for }
          setState(next)
          writeCache(next)
        } else {
          setState(null)
          writeCache(null)
        }
      }
    } catch {
      // Silent — banner only shows when we have confirmed pending state.
    }
  }, [])

  // Route change: use cache if fresh, otherwise fetch.
  useEffect(() => {
    let cancelled = false
    const cached = readCache()
    if (cached) {
      setState(cached.state)
      return
    }
    void (async () => {
      if (cancelled) return
      await fetchStatus()
    })()
    return () => {
      cancelled = true
    }
  }, [location.pathname, fetchStatus])

  // External invalidation (e.g. user just requested or cancelled deletion).
  useEffect(() => {
    const handler = () => {
      clearCache()
      void fetchStatus()
    }
    window.addEventListener(INVALIDATION_EVENT, handler)
    return () => window.removeEventListener(INVALIDATION_EVENT, handler)
  }, [fetchStatus])

  if (!state) return null

  return (
    <PendingDeletionBanner
      authMode={state.authMode}
      scheduledFor={state.scheduledFor}
      onCancelled={() => {
        setState(null)
        writeCache(null)
      }}
    />
  )
}

/**
 * Notify the global banner that the user's deletion status just changed.
 * Call this after requesting or cancelling deletion so the banner updates
 * without waiting for the route-change cache stale-time.
 */
export const notifyDeletionStatusChanged = () => {
  window.dispatchEvent(new Event(INVALIDATION_EVENT))
}
