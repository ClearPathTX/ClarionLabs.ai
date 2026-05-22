import React from 'react'

/* ============================================================
 * useReveal — shared scroll-reveal hook for the marketing surface.
 * ------------------------------------------------------------
 * Returns a ref + a boolean. Attach the ref to any element; the
 * boolean flips to true the first time it crosses the viewport
 * threshold, then the observer disconnects (no re-animation on
 * re-scroll). Respects prefers-reduced-motion: if the user has
 * it on, returns `revealed = true` immediately.
 *
 * Pair with the `.clarion-reveal` / `.is-revealed` classes in
 * marketing.css for the opacity + translate-Y entrance.
 * ============================================================ */
export function useReveal<T extends Element = HTMLDivElement>(
  threshold = 0.18,
): [React.RefObject<T | null>, boolean] {
  const ref = React.useRef<T | null>(null)
  const [revealed, setRevealed] = React.useState(false)

  React.useEffect(() => {
    if (
      typeof window !== 'undefined' &&
      window.matchMedia &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches
    ) {
      setRevealed(true)
      return
    }
    const node = ref.current
    if (!node) return
    const obs = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            setRevealed(true)
            obs.disconnect()
          }
        })
      },
      { threshold },
    )
    obs.observe(node)
    return () => obs.disconnect()
  }, [threshold])

  return [ref, revealed]
}
