/**
 * Hook for polling unread message counts
 * Used to display badge counts in navigation
 */

import { useState, useEffect, useCallback } from 'react'
import { messagingApi } from '../services/messagingApi'
import type { UnreadCounts } from '../services/messagingApi'

const POLLING_INTERVAL = 30000 // 30 seconds

interface UseUnreadCountsOptions {
  /** Polling interval in milliseconds (default: 30000) */
  interval?: number
  /** Whether to enable polling (default: true) */
  enabled?: boolean
}

interface UseUnreadCountsResult {
  counts: UnreadCounts
  isLoading: boolean
  error: Error | null
  refetch: () => Promise<void>
}

const DEFAULT_COUNTS: UnreadCounts = {
  direct_messages: 0,
  shared_conversations: 0,
  room_messages: 0,
  total: 0,
}

export function useUnreadCounts(options: UseUnreadCountsOptions = {}): UseUnreadCountsResult {
  const { interval = POLLING_INTERVAL, enabled = true } = options

  const [counts, setCounts] = useState<UnreadCounts>(DEFAULT_COUNTS)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<Error | null>(null)

  const fetchCounts = useCallback(async () => {
    try {
      const data = await messagingApi.getUnreadCounts()
      setCounts(data)
      setError(null)
    } catch (err) {
      console.error('Failed to fetch unread counts:', err)
      setError(err instanceof Error ? err : new Error('Failed to fetch unread counts'))
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    if (!enabled) return

    // Initial fetch
    fetchCounts()

    // Set up polling
    const intervalId = setInterval(fetchCounts, interval)

    return () => clearInterval(intervalId)
  }, [enabled, interval, fetchCounts])

  return {
    counts,
    isLoading,
    error,
    refetch: fetchCounts,
  }
}

export default useUnreadCounts
