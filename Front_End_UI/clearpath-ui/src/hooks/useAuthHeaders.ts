import { useCallback } from 'react'
import { authApi } from '../services/authApi'

/**
 * Returns a stable memoized function that builds the auth headers for
 * authenticated API calls. Safe to include in useEffect / useCallback
 * dependency arrays — the reference is stable across renders.
 *
 * Use this instead of defining a per-component `getAuthHeaders`.
 * Unmemoized local helpers were the root cause of the 2026-04-15 prod
 * outage: their identity changed every render, breaking downstream
 * useCallback stability and causing an infinite-fetch loop.
 */
export function useAuthHeaders(): () => Record<string, string> {
  return useCallback(() => {
    const token = authApi.getToken()
    return {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    }
  }, [])
}
