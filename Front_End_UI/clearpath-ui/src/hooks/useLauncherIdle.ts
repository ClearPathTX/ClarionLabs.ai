import { useEffect, useState } from 'react'

/**
 * Global "idle" signal for floating launchers (BEN pill, Clarion pill,
 * Messenger FAB). Returns `true` when the user is actively scrolling or
 * has been idle (no pointer / key / touch activity) for `idleMs`. Consumers
 * use the boolean to dim and partially retract themselves so they stop
 * covering page content when the user isn't reaching for them.
 *
 * The hook is shared (not per-launcher state) because all three should
 * fade together — one event listener set, one timer, broadcast via React
 * state. The listeners are passive and don't preventDefault, so this has
 * no measurable impact on scroll performance.
 */
export function useLauncherIdle(idleMs = 2500): boolean {
  const [isIdle, setIsIdle] = useState(false)

  useEffect(() => {
    let idleTimer: ReturnType<typeof setTimeout> | undefined
    let scrollEndTimer: ReturnType<typeof setTimeout> | undefined

    const wake = () => {
      setIsIdle(false)
      if (idleTimer) clearTimeout(idleTimer)
      idleTimer = setTimeout(() => setIsIdle(true), idleMs)
    }

    const handleScroll = () => {
      setIsIdle(true)
      if (scrollEndTimer) clearTimeout(scrollEndTimer)
      scrollEndTimer = setTimeout(() => {
        // After scrolling stops, give the user the same idleMs window
        // before deciding they're idle. Otherwise the launcher snaps
        // back the instant the wheel stops, which feels jumpy.
        if (idleTimer) clearTimeout(idleTimer)
        idleTimer = setTimeout(() => setIsIdle(true), idleMs)
        setIsIdle(false)
      }, 200)
    }

    window.addEventListener('mousemove', wake, { passive: true })
    window.addEventListener('keydown', wake)
    window.addEventListener('touchstart', wake, { passive: true })
    window.addEventListener('scroll', handleScroll, { passive: true, capture: true })

    // Start in the awake state — give the user idleMs to settle in.
    wake()

    return () => {
      window.removeEventListener('mousemove', wake)
      window.removeEventListener('keydown', wake)
      window.removeEventListener('touchstart', wake)
      window.removeEventListener('scroll', handleScroll, { capture: true } as EventListenerOptions)
      if (idleTimer) clearTimeout(idleTimer)
      if (scrollEndTimer) clearTimeout(scrollEndTimer)
    }
  }, [idleMs])

  return isIdle
}
