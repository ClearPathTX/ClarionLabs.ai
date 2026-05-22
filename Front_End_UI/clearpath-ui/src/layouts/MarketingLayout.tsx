import { useEffect, type ReactNode } from 'react'
import { useAuthPalette } from '../lib/clarion-tokens'
import { useDemoLogin } from '../hooks/useDemoLogin'
import { LoginSplash } from '../components/auth/LoginSplash'
import { MarketingHeader } from '../components/marketing/MarketingHeader'
import { MarketingFooter } from '../components/marketing/MarketingFooter'
import '../components/marketing/marketing.css'

/* ============================================================
 * MarketingLayout — shared wrapper for every public marketing page.
 * ------------------------------------------------------------
 * Renders:
 *   <MarketingHeader />
 *   {children}
 *   <MarketingFooter />
 *   <LoginSplash />  (conditional on demo CTA in flight)
 *
 * Owns:
 *   - The page's canvas/ink background tokens (theme-aware).
 *   - Scroll-restoration suppression on mount: every public page
 *     should land at the top on refresh; stale hashes are stripped
 *     so a previous "Analyst" jump doesn't keep firing.
 *   - The shared useDemoLogin hook so every page exposes the same
 *     demo CTA flow without duplicating handler logic.
 *
 * Pass `disableScrollReset` if a page needs to honour an inbound
 * hash (e.g. /pricing#enterprise). The default is to reset on
 * mount and strip the hash.
 * ============================================================ */
interface MarketingLayoutProps {
  children: ReactNode
  /** When true, skip the scroll-to-top + hash-strip on mount. */
  disableScrollReset?: boolean
}

export function MarketingLayout({ children, disableScrollReset }: MarketingLayoutProps) {
  const { COLOR } = useAuthPalette()
  const { handleDemoClick, isDemoLoading, showSplash } = useDemoLogin()

  useEffect(() => {
    if (disableScrollReset) return
    if (typeof window === 'undefined') return
    const prev = window.history.scrollRestoration
    window.history.scrollRestoration = 'manual'
    window.scrollTo(0, 0)
    if (window.location.hash) {
      window.history.replaceState(null, '', window.location.pathname + window.location.search)
    }
    return () => {
      window.history.scrollRestoration = prev
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  return (
    <>
      <main
        style={{
          minHeight: '100vh',
          background: COLOR.canvas,
          color: COLOR.ink,
        }}
      >
        <MarketingHeader onDemoClick={handleDemoClick} isDemoLoading={isDemoLoading} />
        {children}
        <MarketingFooter onDemoClick={handleDemoClick} />
      </main>

      {showSplash && <LoginSplash />}
    </>
  )
}

export default MarketingLayout
