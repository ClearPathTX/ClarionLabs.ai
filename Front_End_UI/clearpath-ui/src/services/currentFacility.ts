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
 * Resolve the facility scope that `apiFetch` will actually send as the
 * `X-Facility-Id` header for the current request. MUST mirror apiFetch's
 * resolution exactly: per-view URL override (`?facility=<id>` / `?facility=all`)
 * wins over the global localStorage selection.
 *
 * The dashboard API services (googleAdsDashboardApi, metaAdsApi) keep a
 * short-lived in-memory response cache. The facility lives only in the HTTP
 * header — invisible to a cache key built from endpoint + query options — so
 * without folding this value into the key, a cached "All facilities" response
 * would be served after switching to a specific facility (Epic 12 cache-leak).
 *
 * Returns a stable string suitable for embedding in a cache key:
 *   - the facility id, or
 *   - `'all'` / whatever override is in the URL, or
 *   - `'__global__'` when nothing is selected (org-level).
 */
export function getEffectiveFacilityScope(): string {
  try {
    const params = new URLSearchParams(window.location.search)
    const fromUrl = params.get('facility')?.trim()
    if (fromUrl) return fromUrl
  } catch {
    // window.location unavailable (SSR shim, worker) — fall through.
  }
  return getCurrentFacilityId() ?? '__global__'
}

/**
 * Test-only: reset the in-memory cache so each test starts from
 * a clean slate. Not used in production code.
 */
export function __resetCurrentFacilityForTests(): void {
  cached = undefined
}
