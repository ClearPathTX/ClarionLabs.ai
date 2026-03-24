/**
 * Shared fetch wrapper that includes credentials for cross-origin requests.
 * This ensures the CLEARPATH_STICKY cookie is sent with every API request,
 * enabling ALB sticky sessions for dialer state affinity.
 *
 * Also sets X-Requested-With header for CSRF protection — the backend
 * rejects state-changing requests (POST/PUT/DELETE/PATCH) without it.
 */
export function apiFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  return fetch(input, {
    ...init,
    credentials: 'include',
    headers: {
      ...init?.headers,
      'X-Requested-With': 'XMLHttpRequest',
    },
  });
}
