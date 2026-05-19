/**
 * Singleton store for the current facility ID (Epic 12 Phase 1.3).
 *
 * Mirrors how `authApi.getToken()` manages the auth token: a module-scoped
 * in-memory cache backed by localStorage so per-request reads don't hit
 * localStorage every time.
 *
 * Consumed by:
 *   - `apiFetch` to inject the `X-Facility-Id` header.
 *   - `FacilityContext` provider to hydrate React state on mount.
 *   - `authApi.logout()` to clear the value on sign-out.
 *
 * Storage key: `currentFacilityId` — matches the existing
 * `currentConversationId` naming convention used elsewhere in the app.
 */

const STORAGE_KEY = 'currentFacilityId'

// Undefined = not yet checked. null = explicitly no facility selected.
// String = the current facility ID. The undefined sentinel lets us avoid
// reading from localStorage on every getCurrentFacilityId() call.
let cached: string | null | undefined

function readFromStorage(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY)
  } catch {
    return null
  }
}

export function getCurrentFacilityId(): string | null {
  if (cached === undefined) cached = readFromStorage()
  return cached
}

export function setCurrentFacilityId(id: string | null): void {
  cached = id
  try {
    if (id) localStorage.setItem(STORAGE_KEY, id)
    else localStorage.removeItem(STORAGE_KEY)
  } catch {
    // localStorage unavailable (private browsing, sandboxed iframe).
    // The in-memory cache is still correct for the session.
  }
}

export function clearCurrentFacility(): void {
  setCurrentFacilityId(null)
}

/**
 * Test-only: reset the in-memory cache so each test starts from
 * a clean slate. Not used in production code.
 */
export function __resetCurrentFacilityForTests(): void {
  cached = undefined
}
