/**
 * NewMessageToastWatcher — fires a toast when the unread count *increases*.
 *
 * Required since we collapsed the standalone messenger FAB into the
 * WidgetLauncher. The persistent unread badge on the launcher tells users
 * they have unread messages; this watcher gives them the loud, transient
 * "you just got a new one" nudge they used to get from the FAB lighting up.
 *
 * Mount once, globally, next to the launcher. Listens to the same
 * useUnreadCounts hook the launcher uses (Pollshare the API call thanks to
 * React Query / hook caching).
 *
 * Behavior:
 * - First poll establishes a baseline; no toast fired.
 * - Subsequent polls where total > previous_total fire a single toast.
 * - The toast includes an "Open" action that opens the messenger via the
 *   WidgetLauncher context.
 */
import { useEffect, useRef } from 'react'
import { useUnreadCounts } from '../hooks/useUnreadCounts'
import { useWidgetLauncher } from '../contexts/WidgetLauncherContext'
import { useToast } from './ui/Toast'

export function NewMessageToastWatcher() {
  const { counts } = useUnreadCounts()
  const launcher = useWidgetLauncher()
  const toast = useToast()

  // Track the last total we observed so we only fire toasts on increase.
  // null on first render so we don't fire a toast for the initial count
  // (e.g. user has 3 unread when they refresh the page — that shouldn't
  // pop a toast).
  const lastTotalRef = useRef<number | null>(null)

  useEffect(() => {
    const current = counts.total
    const previous = lastTotalRef.current
    lastTotalRef.current = current

    // First poll — just record the baseline.
    if (previous === null) return

    if (current > previous) {
      const delta = current - previous
      const message = delta === 1 ? 'New message' : `${delta} new messages`
      toast.info(message, {
        duration: 5000,
        action: {
          label: 'Open',
          onClick: () => launcher.openWidget('messenger'),
        },
      })
    }
  }, [counts.total, launcher, toast])

  return null
}
