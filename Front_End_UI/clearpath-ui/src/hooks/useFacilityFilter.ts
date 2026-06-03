/**
 * useFacilityFilter — per-view facility scope override hook.
 *
 * Companion to the global FacilityProvider (which manages the session-
 * level "who am I working as" selection). This hook adds a LOCAL
 * override that:
 *
 *   - Lives in the URL as `?facility=<id>` or `?facility=all`.
 *   - Does NOT touch localStorage or the global header default.
 *   - Defaults to the global scope when no URL param is present.
 *
 * Reading + writing the URL means the local override is:
 *   - Bookmarkable / shareable as a link
 *   - Survives reloads on the same view
 *   - Doesn't bleed into navigation away from the view
 *
 * The hook exposes `effective` — that's the scope reads should use.
 * Callers that need the raw distinction (e.g. for the "filtered"
 * banner) get `isOverride` and `global` separately.
 *
 * Access constraints are enforced by `options`: a user with
 * facility-scoped access only sees their assigned facilities; only
 * org admins see the "All facilities" option.
 */
import { useCallback, useMemo } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'

import { useCurrentFacility } from '../context/FacilityContext'

const ALL_FACILITIES_VALUE = 'all'
const MY_FACILITIES_VALUE = 'mine'
const URL_PARAM = 'facility'

export interface FacilityFilterOption {
  /** The scope id. 'all' for aggregate; otherwise a facility id. */
  value: string
  /** Display label. */
  label: string
}

export interface FacilityFilterState {
  /**
   * The effective scope that downstream reads should use:
   *   - `'all'` when aggregate.
   *   - A facility id when scoped to a specific facility.
   *   - `null` when the user has no facility access at all.
   */
  effective: string | null
  /** Same shape as `effective`, but reads from the global (no URL override). */
  global: string | null
  /** True when the URL override differs from the global selector. */
  isOverride: boolean
  /** Facilities the user can pick from in this view. */
  options: FacilityFilterOption[]
  /** Whether this view should render a picker at all (multi-facility access). */
  showPicker: boolean
  /** Pretty label for the current `effective` scope. */
  effectiveLabel: string
  /** Pretty label for `global` (used by the banner copy). */
  globalLabel: string
  /** Set the local override. Pass `null` to clear. */
  setOverride: (id: string | null) => void
  /** Sentinel — convenience export for callers that compare against 'all'. */
  ALL: typeof ALL_FACILITIES_VALUE
  /** Sentinel — "All my facilities" aggregate (multi-facility non-admins). */
  MINE: typeof MY_FACILITIES_VALUE
}

export function useFacilityFilter(): FacilityFilterState {
  const { availableFacilities, currentScope, isOrgAdmin } = useCurrentFacility()
  const [searchParams] = useSearchParams()
  const location = useLocation()
  const navigate = useNavigate()

  const isMultiFacilityNonAdmin = !isOrgAdmin && availableFacilities.length > 1

  // Resolve the global selection from the provider's raw scope value, which
  // already encodes the sentinels ('all' for admins, 'mine' for multi-facility
  // users) and the per-user default. Fall back defensively when unset.
  const global: string | null =
    currentScope ??
    (availableFacilities.length === 0
      ? null
      : isOrgAdmin
        ? ALL_FACILITIES_VALUE
        : isMultiFacilityNonAdmin
          ? MY_FACILITIES_VALUE
          : availableFacilities[0]?.id ?? null)

  // The URL param. Trim + lowercase so `?facility=ALL` and stray
  // whitespace both resolve cleanly.
  const rawParam = searchParams.get(URL_PARAM)?.trim() ?? null

  // Validate the URL value against this user's accessible options
  // before honoring it. A stale link from an admin that gets opened by
  // a facility-scoped user should silently fall back to global, not
  // throw or render a "no data" view.
  const valid = useMemo(() => {
    if (!rawParam) return null
    const lowered = rawParam.toLowerCase()
    if (lowered === ALL_FACILITIES_VALUE) {
      return isOrgAdmin ? ALL_FACILITIES_VALUE : null
    }
    if (lowered === MY_FACILITIES_VALUE) {
      // 'mine' is only meaningful for multi-facility non-admins; an admin or
      // single-facility user opening a stale ?facility=mine link falls back.
      return isMultiFacilityNonAdmin ? MY_FACILITIES_VALUE : null
    }
    return availableFacilities.find((f) => f.id === rawParam)?.id ?? null
  }, [rawParam, isOrgAdmin, isMultiFacilityNonAdmin, availableFacilities])

  const effective: string | null = valid ?? global
  const isOverride = valid !== null && valid !== global

  // Option list: 'All facilities' (admins only) + every facility the
  // user has access to. Single-facility users still get the picker
  // hidden via showPicker=false below.
  const options: FacilityFilterOption[] = useMemo(() => {
    const out: FacilityFilterOption[] = []
    if (isOrgAdmin) {
      out.push({ value: ALL_FACILITIES_VALUE, label: 'All facilities' })
    } else if (isMultiFacilityNonAdmin) {
      // Aggregate across exactly the user's assigned facilities.
      out.push({ value: MY_FACILITIES_VALUE, label: 'All my facilities' })
    }
    for (const f of availableFacilities) {
      out.push({ value: f.id, label: f.name })
    }
    return out
  }, [availableFacilities, isOrgAdmin, isMultiFacilityNonAdmin])

  // A picker should only render when there's a genuine choice. Users
  // with one facility get nothing — their scope is implicit.
  const showPicker = availableFacilities.length > 1 || isOrgAdmin

  const labelFor = useCallback(
    (scope: string | null): string => {
      if (scope === null) return 'No facility'
      if (scope === ALL_FACILITIES_VALUE) return 'All facilities'
      if (scope === MY_FACILITIES_VALUE) return 'All my facilities'
      return availableFacilities.find((f) => f.id === scope)?.name ?? 'Unknown facility'
    },
    [availableFacilities],
  )

  const effectiveLabel = labelFor(effective)
  const globalLabel = labelFor(global)

  const setOverride = useCallback(
    (id: string | null) => {
      const next = new URLSearchParams(searchParams)
      if (!id) {
        next.delete(URL_PARAM)
      } else {
        next.set(URL_PARAM, id)
      }
      // Use replace so the override doesn't pollute browser history —
      // toggling between facilities shouldn't create back-button noise.
      navigate({ pathname: location.pathname, search: next.toString() }, { replace: true })
    },
    [searchParams, navigate, location.pathname],
  )

  return {
    effective,
    global,
    isOverride,
    options,
    showPicker,
    effectiveLabel,
    globalLabel,
    setOverride,
    ALL: ALL_FACILITIES_VALUE,
    MINE: MY_FACILITIES_VALUE,
  }
}
