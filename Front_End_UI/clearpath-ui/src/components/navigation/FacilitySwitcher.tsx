/**
 * FacilitySwitcher — dropdown that lets multi-facility users switch
 * the active facility from anywhere in the app (Epic 12 Phase 2.8).
 *
 * Reads from `useCurrentFacility()` (Phase 1.4). When the user has
 * exactly one facility, the switcher renders nothing — single-facility
 * orgs never see the UI, matching the "invisible for the common case"
 * principle from the epic plan.
 *
 * Selecting a facility calls `setCurrentFacility(id)`, which updates
 * `localStorage.currentFacilityId` and the `X-Facility-Id` header
 * injected by apiFetch — so the next request automatically scopes to
 * the new facility.
 *
 * Org admins see an "All facilities" option (sends X-Facility-Id: all)
 * that puts the app in cross-facility aggregate mode. Phase 5 uses
 * this for the benchmarking surface.
 *
 * Mount: passed via the `profileSlot` prop on GlobalNav, wrapping the
 * default profile button so both controls render together in the
 * right-aligned slot.
 */
import { useEffect, useRef, useState } from 'react'

import { useCurrentFacility } from '../../context/FacilityContext'

// Sentinel string the backend reads from X-Facility-Id when org admins
// want to view aggregate data across every facility. Matches
// `_ALL_FACILITIES_SENTINEL = "all"` in app/core/facility_context.py.
const ALL_FACILITIES_VALUE = 'all'
// Sentinel for a multi-facility NON-admin viewing the aggregate across only
// their assigned facilities. Mirrors `_MY_FACILITIES_SENTINEL = "mine"` in
// app/core/facility_context.py.
const MY_FACILITIES_VALUE = 'mine'

export interface FacilitySwitcherProps {
  /** Optional extra class on the root for layout-tuning by callers. */
  className?: string
}

export function FacilitySwitcher({ className = '' }: FacilitySwitcherProps) {
  const {
    currentFacility,
    currentScope,
    availableFacilities,
    isOrgAdmin,
    isLoaded,
    setCurrentFacility,
  } = useCurrentFacility()

  const [open, setOpen] = useState(false)
  const containerRef = useRef<HTMLDivElement | null>(null)

  // Close on outside click. Matches the pattern used by ModuleSwitcher.
  useEffect(() => {
    if (!open) return
    function onDocClick(e: MouseEvent) {
      const node = containerRef.current
      if (node && !node.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', onDocClick)
    return () => document.removeEventListener('mousedown', onDocClick)
  }, [open])

  // Don't render until the FacilityProvider's initial fetch resolves —
  // avoids a flash of "no facilities" while /auth/facilities is in flight.
  if (!isLoaded) return null

  // Hide entirely for single-facility users. Org admins with implicit
  // access to a 1-facility org also see nothing — the switcher only
  // matters when there's something to switch between.
  if (availableFacilities.length <= 1) return null

  // Is this a multi-facility non-admin (eligible for the "All my facilities"
  // aggregate)? Org admins get "All facilities" (whole org) instead.
  const isMultiFacilityNonAdmin = !isOrgAdmin && availableFacilities.length > 1

  // The label shown on the closed switcher chip. currentFacility is null for
  // both aggregate scopes, so distinguish via currentScope.
  const label =
    currentFacility?.name ??
    (currentScope === MY_FACILITIES_VALUE
      ? 'All my facilities'
      : 'All facilities')

  return (
    <div ref={containerRef} className={`facility-switcher ${className}`.trim()}>
      <button
        type="button"
        className="facility-switcher-trigger"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label="Switch facility"
        onClick={() => setOpen((v) => !v)}
      >
        <span className="facility-switcher-label">{label}</span>
        <span className="facility-switcher-caret" aria-hidden>
          {open ? '▴' : '▾'}
        </span>
      </button>

      {open && (
        <div
          className="facility-switcher-menu"
          role="listbox"
          aria-label="Available facilities"
        >
          {/* "All facilities" sentinel — org admins only. Sends
              X-Facility-Id: 'all' which the backend's get_facility_context
              treats as whole-org aggregate mode. */}
          {isOrgAdmin && (
            <button
              type="button"
              role="option"
              aria-selected={currentScope === ALL_FACILITIES_VALUE}
              className={`facility-switcher-item ${
                currentScope === ALL_FACILITIES_VALUE ? 'is-selected' : ''
              }`}
              onClick={() => {
                setCurrentFacility(ALL_FACILITIES_VALUE)
                setOpen(false)
              }}
            >
              <span className="facility-switcher-item-name">All facilities</span>
              <span className="facility-switcher-item-meta">aggregate</span>
            </button>
          )}

          {/* "All my facilities" — multi-facility NON-admins only. Sends
              X-Facility-Id: 'mine'; the backend unions exactly the user's
              assigned facilities (never the whole org). */}
          {isMultiFacilityNonAdmin && (
            <button
              type="button"
              role="option"
              aria-selected={currentScope === MY_FACILITIES_VALUE}
              className={`facility-switcher-item ${
                currentScope === MY_FACILITIES_VALUE ? 'is-selected' : ''
              }`}
              onClick={() => {
                setCurrentFacility(MY_FACILITIES_VALUE)
                setOpen(false)
              }}
            >
              <span className="facility-switcher-item-name">All my facilities</span>
              <span className="facility-switcher-item-meta">aggregate</span>
            </button>
          )}

          {/* Facility list — sorted by FacilityProvider, so default
              first (when present), then by name. */}
          {availableFacilities.map((f) => (
            <button
              key={f.id}
              type="button"
              role="option"
              aria-selected={currentFacility?.id === f.id}
              className={`facility-switcher-item ${
                currentFacility?.id === f.id ? 'is-selected' : ''
              }`}
              onClick={() => {
                setCurrentFacility(f.id)
                setOpen(false)
              }}
            >
              <span className="facility-switcher-item-name">{f.name}</span>
              <span className="facility-switcher-item-meta">{f.role}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

export default FacilitySwitcher
