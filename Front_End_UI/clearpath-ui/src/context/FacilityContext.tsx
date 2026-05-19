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
  is_default: boolean
}

interface FacilityListResponse {
  facilities: Facility[]
  is_org_admin: boolean
  default_facility_id: string | null
}

export interface FacilityContextValue {
  currentFacility: Facility | null
  availableFacilities: Facility[]
  isOrgAdmin: boolean
  isLoaded: boolean
  setCurrentFacility: (id: string | null) => void
  refetchFacilities: () => Promise<void>
}

const DEFAULT_VALUE: FacilityContextValue = {
  currentFacility: null,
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

      // Reconcile the localStorage selection against the actual list:
      //   1. Keep it if still valid.
      //   2. Else fall back to the user's default.
      //   3. Else first entry in the list.
      //   4. Else null (user has no facility access — empty state).
      const stored = getCurrentFacilityId()
      const validStored = data.facilities.find((f) => f.id === stored)
      const fallbackId =
        (data.default_facility_id &&
          data.facilities.find((f) => f.id === data.default_facility_id)?.id) ??
        data.facilities[0]?.id ??
        null
      const finalId = validStored?.id ?? fallbackId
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
