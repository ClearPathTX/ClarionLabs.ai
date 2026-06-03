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
export async function apiFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  // Preserve any Authorization the caller explicitly set (lets specialised
  // flows like SaaS token-bridging override the default).
  const callerHeaders = new Headers(init?.headers);
  // Track which storage key the token came from so we can write the
  // renewed token back to the same key on the way out.
  let tokenStorageKey: 'saas_token' | 'auth_token' | null = null;
  // IMPORTANT: check for non-empty, not just .has(). Several call sites
  // (crmApi.getHeaders, contactApi._authHeaders) build a headers object
  // with `Authorization: token ? \`Bearer ${token}\` : ''` — which sets
  // the header to an EMPTY string when authApi.getToken() returns null.
  // Headers.has('Authorization') returns true for empty strings, so the
  // fallback below was being silently skipped, shipping requests with
  // Authorization: '' → 401 every time. Treat empty/missing the same.
  const existingAuth = callerHeaders.get('Authorization');
  if (!existingAuth) {
    callerHeaders.delete('Authorization');
    try {
      const saasToken = localStorage.getItem('saas_token');
      const authToken = localStorage.getItem('auth_token');
      const token = saasToken || authToken;
      if (token) {
        callerHeaders.set('Authorization', `Bearer ${token}`);
        tokenStorageKey = saasToken ? 'saas_token' : 'auth_token';
      }
    } catch {
      // localStorage unavailable (private mode, sandboxed iframe) — fall
      // through. The request will 401/403 on auth-required endpoints,
      // which the caller's error handling can deal with.
    }
  } else {
    // Track the storage key even when the caller supplied the token, so
    // sliding-refresh below can update the right key.
    try {
      const saasToken = localStorage.getItem('saas_token');
      if (saasToken && existingAuth.includes(saasToken)) {
        tokenStorageKey = 'saas_token';
      } else if (localStorage.getItem('auth_token')) {
        tokenStorageKey = 'auth_token';
      }
    } catch {
      // ignore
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

  const response = await fetch(input, {
    ...init,
    credentials: 'include',
    headers: callerHeaders,
  });

  // Sliding-window renewal: when the backend mints a fresh token (past 50%
  // of the current TTL, within the absolute session cap), it surfaces the
  // new value in X-New-Access-Token. Persist it to the SAME storage key
  // the request used so subsequent calls pick it up automatically. This
  // is what eliminates the "Could not validate credentials" cascade after
  // ~2h of CRM use — see crm-testing-bugs-remediation-plan.md §3.1.
  if (tokenStorageKey) {
    try {
      const newToken = response.headers.get('X-New-Access-Token');
      if (newToken) {
        localStorage.setItem(tokenStorageKey, newToken);
      }
    } catch {
      // Storage write failed (quota, private mode) — drop the renewal.
      // The user will be re-asked to log in once the current token expires.
    }
  }

  // 401 interceptor: the token expired or was revoked between calls.
  // Dispatch a single window event; the app's root listener clears storage
  // and routes to /login. Done at the network layer so every CRM caller
  // gets the behaviour without per-call wiring. Skipped when the caller
  // explicitly suppressed redirects (auth probes during login, etc.).
  if (response.status === 401 && tokenStorageKey) {
    const suppress = callerHeaders.get('X-Suppress-Auth-Redirect') === '1';
    if (!suppress) {
      try {
        window.dispatchEvent(new CustomEvent('clarion:auth-expired', {
          detail: { storageKey: tokenStorageKey },
        }));
      } catch {
        // SSR / non-DOM env — caller's existing 401 handling still fires.
      }
    }
  }

  return response;
}
