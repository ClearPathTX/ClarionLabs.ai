/**
 * Shared fetch wrapper that includes credentials for cross-origin requests.
 * This ensures the CLEARPATH_STICKY cookie is sent with every API request,
 * enabling ALB sticky sessions for dialer state affinity.
 */
export function apiFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  return fetch(input, {
    ...init,
    credentials: 'include',
  });
}
