/**
 * Mission Control SWR cache.
 *
 * Stores the last good response for each /command-center/* endpoint in
 * localStorage so the dashboard paints instantly on every visit after the
 * first. Pattern: read cache synchronously on mount → render → fetch fresh
 * in background → write back on success → swap state.
 *
 * Keying is per-user (auth user id). Tokens are reissued when org context
 * changes, so user-id keying is safe — a different org always means a
 * different cache slot.
 *
 * Versioned namespace prefix lets us invalidate every cached payload by
 * bumping `CACHE_VERSION` (e.g. when an API response shape changes).
 */
import { authApi } from './authApi'

const CACHE_VERSION = 'v1'
const PREFIX = `mc:cache:${CACHE_VERSION}:`

/** Stale-after window. Beyond this, cached payloads are still rendered
 *  (instant first paint) but treated as definitely-stale — we just trust
 *  the in-flight fetch will replace them. Used today only to guard the
 *  shape: anything older than 24h is dropped on read. */
const MAX_AGE_MS = 24 * 60 * 60 * 1000

interface CacheEntry<T> {
  ts: number
  value: T
}

function userKey(): string | null {
  const u = authApi.getUser()
  return u?.id ? String(u.id) : null
}

function fullKey(slot: string): string | null {
  const uk = userKey()
  return uk ? `${PREFIX}${slot}:${uk}` : null
}

export function readCached<T>(slot: string): T | null {
  if (typeof window === 'undefined') return null
  const k = fullKey(slot)
  if (!k) return null
  try {
    const raw = window.localStorage.getItem(k)
    if (!raw) return null
    const parsed = JSON.parse(raw) as CacheEntry<T>
    if (!parsed || typeof parsed.ts !== 'number') return null
    if (Date.now() - parsed.ts > MAX_AGE_MS) {
      window.localStorage.removeItem(k)
      return null
    }
    return parsed.value
  } catch {
    return null
  }
}

export function writeCached<T>(slot: string, value: T): void {
  if (typeof window === 'undefined') return
  const k = fullKey(slot)
  if (!k) return
  try {
    const entry: CacheEntry<T> = { ts: Date.now(), value }
    window.localStorage.setItem(k, JSON.stringify(entry))
  } catch {
    // Quota errors etc. — non-fatal; the next fetch will paint the data.
  }
}

export const MC_CACHE_SLOTS = {
  sob: 'sob',
  briefs: 'briefs',
  insights: 'insights',
} as const
