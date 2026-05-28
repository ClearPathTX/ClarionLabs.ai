import { getCurrentFacilityId } from './currentFacility'

/**
 * Shared fetch wrapper for the Clarion API.
 *
 * Responsibilities:
 *  1. `credentials: 'include'` so the CLEARPATH_STICKY cookie rides every
 *     request (ALB sticky sessions for dialer state affinity).
 *  2. `X-Requested-With: XMLHttpRequest` to satisfy the CSRF middleware.
 *  3. Auto-attach `Authorization: Bearer <token>` when the caller hasn't
 *     already supplied one. The token is read from localStorage in this
 *     order: `saas_token` → `auth_token`. This matches the precedence the
 *     backend's `get_current_user` uses (it accepts either SaaS or internal
 *     tokens via the same dependency).
 *  4. Auto-attach `X-Facility-Id: <id>` when the caller hasn't already
 *     supplied one and a facility has been selected (Epic 12 Phase 1.3).
 *     Read from the in-memory cache backed by `localStorage.currentFacilityId`.
 *     Consumed by the new `get_facility_context` dependency on the backend.
 *
 *     Callers that need to send a request *without* a token (login,
 *     registration, public legal pages, etc.) can explicitly pass
 *     `headers: { Authorization: '' }` or set `_skipAuth: true` via the
 *     init — but the cleaner pattern is to call `fetch()` directly for
 *     unauthenticated routes since `apiFetch` was always intended for the
 *     authenticated API surface.
 *
 *     Historically this wrapper did NOT attach the token, leaving every
 *     caller responsible for it. Many callers forgot — BEN widget probes,
 *     command-center fetches, etc. silently 403'd. Centralizing token
 *     attachment here fixes those without touching every call site.
 */
export function apiFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  // Preserve any Authorization the caller explicitly set (lets specialised
  // flows like SaaS token-bridging override the default).
  const callerHeaders = new Headers(init?.headers);
  if (!callerHeaders.has('Authorization')) {
    try {
      const token =
        localStorage.getItem('saas_token') ||
        localStorage.getItem('auth_token');
      if (token) callerHeaders.set('Authorization', `Bearer ${token}`);
    } catch {
      // localStorage unavailable (private mode, sandboxed iframe) — fall
      // through. The request will 401/403 on auth-required endpoints,
      // which the caller's error handling can deal with.
    }
  }
  if (!callerHeaders.has('X-Facility-Id')) {
    // Per-view override (Epic 12 Phase 8b): if the current URL carries
    // ?facility=<id> or ?facility=all, that wins over the global
    // localStorage selection. Lets a report/dashboard narrow its scope
    // without changing the user's session-level identity. The override
    // is local-only because the URL is the only place it lives.
    let facilityId: string | null = null;
    try {
      const params = new URLSearchParams(window.location.search);
      const fromUrl = params.get('facility')?.trim();
      if (fromUrl) facilityId = fromUrl;
    } catch {
      // window.location unavailable (SSR shim, web worker, etc.) — fall
      // through to the localStorage default.
    }
    if (!facilityId) facilityId = getCurrentFacilityId();
    if (facilityId) callerHeaders.set('X-Facility-Id', facilityId);
  }
  callerHeaders.set('X-Requested-With', 'XMLHttpRequest');

  return fetch(input, {
    ...init,
    credentials: 'include',
    headers: callerHeaders,
  });
}
