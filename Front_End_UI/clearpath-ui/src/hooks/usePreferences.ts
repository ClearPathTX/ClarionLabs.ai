/**
 * usePreferences — React hook for per-user, sync-across-devices settings.
 *
 * Backed by GET/PATCH /preferences. Module-level cache shared by all
 * instances so multiple components on the same page don't refetch.
 *
 * Side effect: when prefs.reduced_motion changes, toggles the `reduced-motion`
 * class on <html> so the global CSS rule (in src/index.css) takes effect.
 *
 * Usage:
 *   const { prefs, isLoading, update } = usePreferences()
 *   await update({ default_date_range: '90' })  // optimistic; reverts on error
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { apiFetch } from '../services/apiFetch'
import { API_URL } from '../config'

export interface QuietHours {
  start: string  // HH:MM
  end: string    // HH:MM
  timezone: string
}

export type AnomalySensitivity = 'low' | 'medium' | 'high'

export interface UserPreferences {
  locale: string
  reduced_motion: boolean
  default_date_range: string
  auto_refresh: boolean
  export_format: string
  digest_frequency: 'off' | 'daily' | 'weekly'
  quiet_hours: QuietHours | null
  muted_notification_types: string[]
  anomaly_notifications_enabled: boolean
  anomaly_sensitivity: AnomalySensitivity
  anomaly_min_confidence: number
  updated_at?: string
}

interface UsePreferencesResult {
  prefs: UserPreferences | null
  isLoading: boolean
  error: string | null
  update: (partial: Partial<UserPreferences>) => Promise<void>
  refetch: () => Promise<void>
}

let _cache: UserPreferences | null = null
let _cacheTimestamp = 0
let _fetchPromise: Promise<UserPreferences> | null = null

const CACHE_TTL_MS = 60 * 1000  // 60s — short because prefs are user-mutable

const LISTENERS = new Set<(p: UserPreferences) => void>()

function isCacheValid(): boolean {
  return _cache !== null && Date.now() - _cacheTimestamp < CACHE_TTL_MS
}

function getActiveToken(): string | null {
  // Prefer the SaaS token when present; falling back to the staff token
  // mirrors ThemeContext.detectAuthMode and avoids depending on the
  // legacy `is_saas_user` marker which is being retired.
  const saasToken = localStorage.getItem('saas_token')
  if (saasToken) return saasToken
  return localStorage.getItem('auth_token')
}

function applyReducedMotion(reduced: boolean) {
  if (typeof document === 'undefined') return
  const root = document.documentElement
  if (reduced) {
    root.classList.add('reduced-motion')
  } else {
    root.classList.remove('reduced-motion')
  }
}

function setCache(p: UserPreferences) {
  _cache = p
  _cacheTimestamp = Date.now()
  applyReducedMotion(p.reduced_motion)
  for (const fn of LISTENERS) {
    try { fn(p) } catch { /* ignore listener errors */ }
  }
}

async function fetchPrefs(): Promise<UserPreferences> {
  if (_fetchPromise) return _fetchPromise
  const token = getActiveToken()
  if (!token) {
    throw new Error('Not authenticated')
  }

  _fetchPromise = apiFetch(`${API_URL}/preferences/`, {
    headers: { Authorization: `Bearer ${token}` },
  })
    .then(async (res) => {
      if (!res.ok) {
        const body = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }))
        const detail = typeof body.detail === 'string' ? body.detail : `HTTP ${res.status}`
        throw new Error(detail)
      }
      const data = (await res.json()) as UserPreferences
      setCache(data)
      _fetchPromise = null
      return data
    })
    .catch((err) => {
      _fetchPromise = null
      throw err
    })

  return _fetchPromise
}

async function patchPrefs(partial: Partial<UserPreferences>): Promise<UserPreferences> {
  const token = getActiveToken()
  if (!token) throw new Error('Not authenticated')

  const res = await apiFetch(`${API_URL}/preferences/`, {
    method: 'PATCH',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(partial),
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }))
    const detail = typeof body.detail === 'string'
      ? body.detail
      : (Array.isArray(body.detail) ? body.detail.map((e: { msg?: string }) => e.msg).join('; ') : `HTTP ${res.status}`)
    throw new Error(detail)
  }
  const data = (await res.json()) as UserPreferences
  setCache(data)
  return data
}

export function usePreferences(): UsePreferencesResult {
  const [prefs, setPrefs] = useState<UserPreferences | null>(_cache)
  const [isLoading, setIsLoading] = useState(!isCacheValid())
  const [error, setError] = useState<string | null>(null)
  const mountedRef = useRef(true)

  useEffect(() => {
    mountedRef.current = true
    return () => { mountedRef.current = false }
  }, [])

  // Subscribe to cache updates triggered by other hook instances
  useEffect(() => {
    const listener = (p: UserPreferences) => {
      if (mountedRef.current) setPrefs(p)
    }
    LISTENERS.add(listener)
    return () => { LISTENERS.delete(listener) }
  }, [])

  useEffect(() => {
    if (isCacheValid()) {
      setPrefs(_cache!)
      setIsLoading(false)
      applyReducedMotion(_cache!.reduced_motion)
      return
    }
    setIsLoading(true)
    fetchPrefs()
      .then((data) => {
        if (mountedRef.current) {
          setPrefs(data)
          setError(null)
          setIsLoading(false)
        }
      })
      .catch((err: Error) => {
        if (mountedRef.current) {
          setError(err.message)
          setIsLoading(false)
        }
      })
  }, [])

  const update = useCallback(async (partial: Partial<UserPreferences>) => {
    // Optimistic update — apply locally immediately so the UI feels instant.
    const previous = _cache
    if (_cache) {
      const optimistic = { ..._cache, ...partial }
      setCache(optimistic)
    }
    try {
      await patchPrefs(partial)
      setError(null)
    } catch (err) {
      // Revert
      if (previous) setCache(previous)
      const message = err instanceof Error ? err.message : 'Failed to update preferences'
      setError(message)
      throw err
    }
  }, [])

  const refetch = useCallback(async () => {
    _cache = null
    _cacheTimestamp = 0
    await fetchPrefs()
  }, [])

  return { prefs, isLoading, error, update, refetch }
}
