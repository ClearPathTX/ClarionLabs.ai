// Facility role + access-level enums + helpers — frontend mirror of
// app/core/facility_roles.py (Epic 12 Phase 8b unified-role refactor).
//
// Roles match OrganizationMember.role exactly so org-level + facility-
// level scope share the same set. Keep this file's constants byte-
// identical to the Python source — the JWT carries role strings and any
// mismatch will manifest as silent 403s.

export const FacilityAccessRole = {
  REP: 'rep',
  MANAGER: 'manager',
  ADMIN: 'admin',
  BILLER: 'biller',
} as const

export type FacilityAccessRole =
  (typeof FacilityAccessRole)[keyof typeof FacilityAccessRole]

export const FacilityAccessLevel = {
  // User has explicit rows in user_facility_assignments.
  SPECIFIC: 'specific',
  // User is an org-level admin OR has no per-facility assignments;
  // implicit access to every facility in the org.
  ALL: 'all',
} as const

export type FacilityAccessLevel =
  (typeof FacilityAccessLevel)[keyof typeof FacilityAccessLevel]

// Hierarchy. Higher value = more powerful. Biller and rep share rung 0
// (parallel lanes — billing vs operations).
const ROLE_HIERARCHY: Record<FacilityAccessRole, number> = {
  [FacilityAccessRole.REP]: 0,
  [FacilityAccessRole.BILLER]: 0,
  [FacilityAccessRole.MANAGER]: 1,
  [FacilityAccessRole.ADMIN]: 2,
}

// Legacy values that may appear on un-migrated rows. We translate at
// read time and don't backfill the DB.
const LEGACY_ALIASES: Record<string, FacilityAccessRole> = {
  viewer: FacilityAccessRole.REP,
  editor: FacilityAccessRole.MANAGER,
  member: FacilityAccessRole.REP,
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
 * Coerce a raw string to a valid FacilityAccessRole or null. Translates
 * legacy values (viewer/editor/member) into their unified equivalents.
 */
export function normalizeRole(value: string | null | undefined): FacilityAccessRole | null {
  if (!value) return null
  const lower = value.toLowerCase()
  const aliased = LEGACY_ALIASES[lower]
  if (aliased) return aliased
  if (Object.values(FacilityAccessRole).includes(value as FacilityAccessRole)) {
    return value as FacilityAccessRole
  }
  return null
}
