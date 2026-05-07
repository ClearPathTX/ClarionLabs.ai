import { useEffect, useState } from 'react'
import { googleAdsDashboardApi, type GA4Status } from '../../../../services/googleAdsDashboardApi'

export interface GA4StatusState {
  connected: boolean
  loading: boolean
  status: GA4Status | null
}

/* Page-level cache so multiple panels don't re-fetch the status. */
let cached: GA4Status | null = null
let inflight: Promise<GA4Status> | null = null

export const useGA4Status = (): GA4StatusState => {
  const [status, setStatus] = useState<GA4Status | null>(cached)
  const [loading, setLoading] = useState(cached === null)

  useEffect(() => {
    let cancelled = false
    if (cached) {
      setStatus(cached)
      setLoading(false)
      return
    }
    if (!inflight) {
      inflight = googleAdsDashboardApi.getGA4Status()
    }
    inflight
      .then(s => {
        cached = s
        if (!cancelled) {
          setStatus(s)
          setLoading(false)
        }
      })
      .catch(() => {
        if (!cancelled) {
          setStatus({ connected: false, property_ids: [], last_sync: null })
          setLoading(false)
        }
      })
      .finally(() => {
        inflight = null
      })
    return () => {
      cancelled = true
    }
  }, [])

  return {
    connected: status?.connected ?? false,
    loading,
    status,
  }
}
