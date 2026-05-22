/**
 * Hook for polling unread message counts.
 *
 * Backed by a module-level singleton store so every component that calls
 * `useUnreadCounts()` shares the same state. When one component triggers
 * `refetch()` (e.g. the MessengerWidget after marking a thread as read),
 * every subscriber — the launcher's unread badge, the new-message toast
 * watcher, the messenger's own counters — sees the update immediately.
 *
 * Previously each call site created an independent useState + interval,
 * so the messenger's refetch didn't propagate to the launcher pill until
 * the next polling cycle (up to 30s of stale UI).
 */

import { useState, useEffect } from 'react'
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

// --- Singleton store ---------------------------------------------------------
//
// Plain pub/sub so any subscriber sees fresh data immediately. We don't reach
// for Zustand/Redux for one number.

interface StoreState {
  counts: UnreadCounts
  isLoading: boolean
  error: Error | null
}

const state: StoreState = {
  counts: DEFAULT_COUNTS,
  isLoading: true,
  error: null,
}

const listeners = new Set<() => void>()
let pollTimer: ReturnType<typeof setInterval> | null = null
let inFlight: Promise<void> | null = null

function emit(): void {
  listeners.forEach((fn) => fn())
}

async function fetchAndApply(): Promise<void> {
  // Coalesce concurrent fetches — if a refetch is already in flight, await it
  // instead of issuing a duplicate API call.
  if (inFlight) {
    await inFlight
    return
  }
  inFlight = (async () => {
    try {
      const data = await messagingApi.getUnreadCounts()
      state.counts = data
      state.error = null
    } catch (err) {
      console.error('Failed to fetch unread counts:', err)
      state.error = err instanceof Error ? err : new Error('Failed to fetch unread counts')
    } finally {
      state.isLoading = false
      inFlight = null
      emit()
    }
  })()
  await inFlight
}

function ensurePolling(interval: number): void {
  if (pollTimer) return
  // First fetch happens immediately on first subscribe.
  fetchAndApply()
  pollTimer = setInterval(fetchAndApply, interval)
}

function maybeStopPolling(): void {
  // When the last subscriber unmounts we keep the poller alive — the
  // launcher is mounted globally so this rarely matters in practice, but
  // tearing it down on subscriber=0 caused a noticeable lag re-mounting
  // after a route transition. Cheaper to keep the 30s timer running.
}

export function useUnreadCounts(options: UseUnreadCountsOptions = {}): UseUnreadCountsResult {
  const { interval = POLLING_INTERVAL, enabled = true } = options

  const [snapshot, setSnapshot] = useState<StoreState>(state)

  useEffect(() => {
    if (!enabled) return

    const update = () => setSnapshot({ ...state })
    listeners.add(update)
    ensurePolling(interval)
    // If state was already populated by a sibling subscriber, push it
    // through immediately so this component renders with real data on mount
    // instead of DEFAULT_COUNTS.
    if (!state.isLoading) update()

    return () => {
      listeners.delete(update)
      maybeStopPolling()
    }
  }, [enabled, interval])

  return {
    counts: snapshot.counts,
    isLoading: snapshot.isLoading,
    error: snapshot.error,
    refetch: fetchAndApply,
  }
}

export default useUnreadCounts
