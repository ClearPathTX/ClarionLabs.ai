import { useEffect, useState } from 'react'
import { saasApi, type ConnectionStatus, type ServiceConnection } from '../../services/saasApi'

/** Platform keys that map 1:1 to a ServiceConnection on ConnectionStatus. */
export type ConnectablePlatform = 'google_ads' | 'meta_ads' | 'ga4' | 'ctm' | 'salesforce'

export interface UseConnectionStatus {
  status: ConnectionStatus | null
  loading: boolean
  error: string | null
  /** True once the fetch has resolved (success or failure) — gate UI off this, not `loading`. */
  ready: boolean
  /** Connection record for a platform, or null if status not yet loaded. */
  conn: (p: ConnectablePlatform) => ServiceConnection | null
  /** Is the platform's OAuth connection established? */
  isConnected: (p: ConnectablePlatform) => boolean
  /** Connected AND last refresh healthy. */
  isHealthy: (p: ConnectablePlatform) => boolean
  refresh: () => void
}

/**
 * Shared connection-status reader for the Data Setup areas.
 *
 * Connections, Salesforce Mapping, Facilities, and Benchmarks all gate their
 * relevance off "is platform X connected?" — this hook centralizes the single
 * `getConnectionStatus()` fetch so each area reads the same signal instead of
 * Connections being the only consumer. Failures resolve to a null status (the
 * areas then render ungated rather than trapping the user behind a fetch error).
 */
export function useConnectionStatus(): UseConnectionStatus {
  const [status, setStatus] = useState<ConnectionStatus | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [ready, setReady] = useState(false)
  const [nonce, setNonce] = useState(0)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    saasApi
      .getConnectionStatus()
      .then((s) => {
        if (cancelled) return
        setStatus(s)
      })
      .catch((e) => {
        if (cancelled) return
        setError(e instanceof Error ? e.message : 'Failed to load connection status')
      })
      .finally(() => {
        if (cancelled) return
        setLoading(false)
        setReady(true)
      })
    return () => {
      cancelled = true
    }
  }, [nonce])

  const conn = (p: ConnectablePlatform): ServiceConnection | null => status?.[p] ?? null
  const isConnected = (p: ConnectablePlatform): boolean => !!conn(p)?.connected
  const isHealthy = (p: ConnectablePlatform): boolean => {
    const c = conn(p)
    return !!c?.connected && c.healthy !== false
  }

  return {
    status,
    loading,
    error,
    ready,
    conn,
    isConnected,
    isHealthy,
    refresh: () => setNonce((n) => n + 1),
  }
}
