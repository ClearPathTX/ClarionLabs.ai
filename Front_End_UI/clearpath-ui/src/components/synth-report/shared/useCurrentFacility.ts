// SynthReport facility-awareness hook (Epic 12 Phase 3.6)
//
// Provides the page's current facility scope. The canonical
// `useCurrentFacility` hook is planned to live in src/hooks/ (or equivalent)
// once the substrate from Epic 12 Phase 3.5 lands. Until then, this scoped
// shim reads from localStorage so SynthReport can be facility-aware on its
// own.
//
// Storage contract (forward-compat with the substrate):
//   localStorage['clarion.currentFacility'] = JSON.stringify({ id, name })
//   localStorage removal               → null (org-aggregate / all facilities)
//
// Other surfaces (Dialer, CRM, B.E.N.) already write into this key as part
// of Phase 3 — the Phase 3.5 substrate centralises the read, but the
// storage shape is shared.

import { useCallback, useEffect, useState } from 'react'

const STORAGE_KEY = 'clarion.currentFacility'
const CHANGE_EVENT = 'clarion:facility-changed'

export interface CurrentFacility {
  id: string | null
  name: string | null
}

function readFromStorage(): CurrentFacility {
  if (typeof window === 'undefined') return { id: null, name: null }
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY)
    if (!raw) return { id: null, name: null }
    const parsed = JSON.parse(raw)
    return {
      id: typeof parsed?.id === 'string' && parsed.id ? parsed.id : null,
      name: typeof parsed?.name === 'string' && parsed.name ? parsed.name : null,
    }
  } catch {
    return { id: null, name: null }
  }
}

/**
 * Hook returning the current facility scope plus a setter that persists
 * to localStorage and broadcasts a CustomEvent so every consumer (this
 * page, the global selector, etc.) re-renders in sync.
 *
 * Returns `{ id: null, name: null }` when the user has selected
 * "All Facilities" (the org-aggregate view) — equivalent to omitting
 * `?facility_id` on API calls.
 */
export function useCurrentFacility(): {
  facility: CurrentFacility
  setFacility: (f: CurrentFacility) => void
} {
  const [facility, setFacilityState] = useState<CurrentFacility>(() => readFromStorage())

  useEffect(() => {
    function onChange() {
      setFacilityState(readFromStorage())
    }
    // `storage` covers cross-tab updates; `CHANGE_EVENT` covers same-tab
    // updates triggered by setFacility (the `storage` event does NOT fire
    // in the originating tab).
    window.addEventListener('storage', onChange)
    window.addEventListener(CHANGE_EVENT, onChange)
    return () => {
      window.removeEventListener('storage', onChange)
      window.removeEventListener(CHANGE_EVENT, onChange)
    }
  }, [])

  const setFacility = useCallback((next: CurrentFacility) => {
    if (typeof window === 'undefined') return
    try {
      if (!next.id) {
        window.localStorage.removeItem(STORAGE_KEY)
      } else {
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
      }
      window.dispatchEvent(new CustomEvent(CHANGE_EVENT))
    } catch {
      // localStorage may be unavailable (private mode); silently noop —
      // the state still updates locally for the current tab.
    }
    setFacilityState(next)
  }, [])

  return { facility, setFacility }
}
