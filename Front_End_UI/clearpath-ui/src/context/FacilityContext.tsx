/**
 * FacilityContext — current facility + available facilities for the
 * authenticated user (Epic 12 Phase 1.4).
 *
 * Loads the list once on mount from GET /auth/facilities, reconciles
 * against the localStorage `currentFacilityId` selection, and exposes:
 *   - `currentFacility`: the resolved Facility object, or null in
 *     "all facilities" mode (org admins only).
 *   - `availableFacilities`: every facility the user can switch to.
 *   - `isOrgAdmin`: whether the user has cross-facility "all" access.
 *   - `isLoaded`: true after the first fetch resolves (success or fail).
 *   - `setCurrentFacility(id)`: persist a new selection.
 *   - `refetchFacilities()`: re-pull the list (used after admin actions
 *     that change a user's facility access).
 *
 * Mirrors how ThemeContext manages server-persisted + localStorage state.
 * The selected facility ID is the single source of truth for the
 * X-Facility-Id header injected by apiFetch.
 */
import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import type { ReactNode } from 'react'

import { apiFetch } from '../services/apiFetch'
import { authApi } from '../services/authApi'
import { API_URL } from '../config'
import {
  getCurrentFacilityId,
  setCurrentFacilityId as persistFacilityId,
} from '../services/currentFacility'
import type { FacilityAccessRole } from '../lib/facilityRoles'

export interface Facility {
  id: string
  name: string
  slug: string
  role: FacilityAccessRole
}

interface FacilityListResponse {
  facilities: Facility[]
  is_org_admin: boolean
  default_facility_id: string | null
}

export interface FacilityContextValue {
  currentFacility: Facility | null
  /**
   * The raw active scope value (what gets sent as X-Facility-Id):
   *   - a facility id   → single facility (currentFacility is the object)
   *   - 'all'           → whole-org aggregate (org admins)
   *   - 'mine'          → "All my facilities" aggregate (multi-facility users)
   *   - null            → no facility access
   * Use this to distinguish 'mine' from 'all'/single, since currentFacility
   * is null for both aggregate modes.
   */
  currentScope: string | null
  availableFacilities: Facility[]
  isOrgAdmin: boolean
  isLoaded: boolean
  setCurrentFacility: (id: string | null) => void
  refetchFacilities: () => Promise<void>
}

const DEFAULT_VALUE: FacilityContextValue = {
  currentFacility: null,
  currentScope: null,
  availableFacilities: [],
  isOrgAdmin: false,
  isLoaded: false,
  setCurrentFacility: () => {},
  refetchFacilities: async () => {},
}

const FacilityContext = createContext<FacilityContextValue>(DEFAULT_VALUE)

export function FacilityProvider({ children }: { children: ReactNode }) {
  const [facilities, setFacilities] = useState<Facility[]>([])
  const [isOrgAdmin, setIsOrgAdmin] = useState(false)
  const [isLoaded, setIsLoaded] = useState(false)
  const [currentId, setCurrentIdState] = useState<string | null>(() =>
    getCurrentFacilityId(),
  )

  const load = useCallback(async () => {
    if (!authApi.isAuthenticated()) {
      // Don't fetch until the user logs in. The provider re-mounts (or the
      // useEffect re-runs after login) once a token is present.
      setIsLoaded(true)
      return
    }
    try {
      const res = await apiFetch(`${API_URL}/auth/facilities`)
      if (!res.ok) {
        // 401/403 — silently fail (downstream UI handles the empty state).
        setIsLoaded(true)
        return
      }
      const data: FacilityListResponse = await res.json()
      setFacilities(data.facilities)
      setIsOrgAdmin(data.is_org_admin)

      // Reconcile the localStorage selection against the actual list.
      //
      // Resolution rules (post Epic 12 Phase 8b default-facility removal):
      //   1. One-time migration: pre-fix admins had their stored value
      //      auto-set to whichever facility sorted first (the old
      //      fallback bug). For org admins we wipe that stored value
      //      once so the new "default to All facilities" rule wins.
      //      Tracked via a separate `facility-scope-migrated-v1` flag
      //      so we don't keep clobbering an admin who legitimately
      //      picked a specific facility from the switcher.
      //   2. Honor the (post-migration) localStorage selection if it
      //      still maps to a facility in the user's list. The 'all'
      //      sentinel is honored only for org admins (matches the
      //      backend's permission check).
      //   3. For org admins → default to 'All facilities' (sentinel
      //      'all'). They're meant to see aggregate by default, not be
      //      silently scoped to whichever facility sorts first.
      //   4. For facility-scoped users with at least one assignment →
      //      default to the first assigned facility.
      //   5. Else null (no facility access — empty state).
      const MIGRATION_KEY = 'facility-scope-migrated-v1'
      let stored = getCurrentFacilityId()
      try {
        if (data.is_org_admin && !localStorage.getItem(MIGRATION_KEY)) {
          // One-time reset for pre-fix admins. Clear the stored value
          // so step 3 below applies and admins land on 'All facilities'.
          if (stored && stored !== 'all') {
            persistFacilityId(null)
            stored = null
          }
          localStorage.setItem(MIGRATION_KEY, '1')
        }
      } catch {
        // localStorage unavailable — skip the migration; the resolver
        // below still does the right thing for new sessions.
      }

      // Sentinels:
      //   'all'  — whole-org aggregate (org admins only).
      //   'mine' — "All my facilities" aggregate (multi-facility NON-admins
      //            only); the backend unions exactly the user's facilities.
      const isMultiFacilityNonAdmin =
        !data.is_org_admin && data.facilities.length > 1
      const validStored =
        stored === 'all' && data.is_org_admin
          ? 'all'
          : stored === 'mine' && isMultiFacilityNonAdmin
            ? 'mine'
            : data.facilities.find((f) => f.id === stored)?.id
      // Default scope: admins → whole org; multi-facility users → their
      // aggregate ('mine'); single-facility users → that facility.
      const fallbackId: string | null = data.is_org_admin
        ? 'all'
        : isMultiFacilityNonAdmin
          ? 'mine'
          : data.facilities[0]?.id ?? null
      const finalId = validStored ?? fallbackId
      if (finalId !== stored) {
        persistFacilityId(finalId)
      }
      setCurrentIdState(finalId)
    } catch {
      // Network error — leave state empty, mark loaded so the UI doesn't
      // block forever. The next user-driven action will retry implicitly.
    } finally {
      setIsLoaded(true)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const setCurrentFacility = useCallback((id: string | null) => {
    persistFacilityId(id)
    setCurrentIdState(id)
  }, [])

  const currentFacility = facilities.find((f) => f.id === currentId) ?? null

  const value: FacilityContextValue = {
    currentFacility,
    currentScope: currentId,
    availableFacilities: facilities,
    isOrgAdmin,
    isLoaded,
    setCurrentFacility,
    refetchFacilities: load,
  }

  return (
    <FacilityContext.Provider value={value}>{children}</FacilityContext.Provider>
  )
}

export function useCurrentFacility(): FacilityContextValue {
  return useContext(FacilityContext)
}
