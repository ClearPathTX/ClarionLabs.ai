// Facility role + access-level enums + helpers — frontend mirror of
// app/core/facility_roles.py (Epic 12 Phase 0.6).
//
// Keep this file's constants byte-identical to the Python source. The
// JWT carries role strings, and any mismatch between front and back
// will manifest as silent 403s.

export const FacilityAccessRole = {
  VIEWER: 'viewer',
  EDITOR: 'editor',
  ADMIN: 'admin',
} as const

export type FacilityAccessRole =
  (typeof FacilityAccessRole)[keyof typeof FacilityAccessRole]

export const FacilityAccessLevel = {
  // User has explicit rows in user_facility_assignments.
  SPECIFIC: 'specific',
  // User is an org-level admin; implicit access to all facilities.
  ALL: 'all',
} as const

export type FacilityAccessLevel =
  (typeof FacilityAccessLevel)[keyof typeof FacilityAccessLevel]

// Hierarchy. Higher value = more powerful. Mirror of _ROLE_HIERARCHY
// in the Python module.
const ROLE_HIERARCHY: Record<FacilityAccessRole, number> = {
  [FacilityAccessRole.VIEWER]: 0,
  [FacilityAccessRole.EDITOR]: 1,
  [FacilityAccessRole.ADMIN]: 2,
}

/**
 * Returns true when `actual` satisfies the `required` role.
 *
 * Returns false if `actual` is null/undefined (no assignment = no
 * access). Throws on unknown role strings — caller's responsibility
 * to normalize before passing in.
 */
export function roleAtLeast(
  actual: FacilityAccessRole | null | undefined,
  required: FacilityAccessRole,
): boolean {
  if (!actual) return false
  const a = ROLE_HIERARCHY[actual]
  const r = ROLE_HIERARCHY[required]
  if (a === undefined || r === undefined) {
    throw new Error(`Unknown role: actual=${actual}, required=${required}`)
  }
  return a >= r
}

/**
 * Coerce a raw string to a valid FacilityAccessRole or null.
 * Useful for reading the JWT claim where the value might be missing.
 */
export function normalizeRole(value: string | null | undefined): FacilityAccessRole | null {
  if (!value) return null
  if (value === FacilityAccessRole.VIEWER) return FacilityAccessRole.VIEWER
  if (value === FacilityAccessRole.EDITOR) return FacilityAccessRole.EDITOR
  if (value === FacilityAccessRole.ADMIN) return FacilityAccessRole.ADMIN
  return null
}
