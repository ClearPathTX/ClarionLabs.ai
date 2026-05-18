import { useEffect } from 'react'
import { useAuthPalette } from '../lib/clarion-tokens'
import { useDemoLogin } from '../hooks/useDemoLogin'
import { LoginSplash } from '../components/auth/LoginSplash'
import { MarketingHeader } from '../components/marketing/MarketingHeader'
import { MarketingHero } from '../components/marketing/MarketingHero'
import { ConnectedSystems } from '../components/marketing/ConnectedSystems'
import { HowItWorks } from '../components/marketing/HowItWorks'
import { AnalystSection } from '../components/marketing/AnalystSection'
import { PulseSection } from '../components/marketing/PulseSection'
import { SynthReportSection } from '../components/marketing/SynthReportSection'
import { ProofStrip } from '../components/marketing/ProofStrip'
import { DualAudience } from '../components/marketing/DualAudience'
import { CaseStudies } from '../components/marketing/CaseStudies'
import { IndustrySection } from '../components/marketing/IndustrySection'
import { ClosingCall } from '../components/marketing/ClosingCall'
import { MarketingFooter } from '../components/marketing/MarketingFooter'
import '../components/marketing/marketing.css'

/* ============================================================
 * ClarionLabs · Public Marketing Landing — Editorial v3
 * ------------------------------------------------------------
 * Composition (top → bottom):
 *
 *   --   Header             Numbered nav + theme + demo CTA
 *   --   Hero               Stacked headline + animated brand artifact
 *   03   ConnectedSystems   Five sources → one stitched signal
 *   04   HowItWorks         Connect → Reconcile → Act
 *   05   Analyst            Animated chat-mock + bullets
 *   06   Pulse              Insights + recommended actions mock
 *   07   SynthReport        Compact in-product report mock
 *   08   Trust              HIPAA / SOC 2 / RLS / Per-tenant ML
 *   09   DualAudience       Marketing / Admissions split spread
 *   10   CaseStudies        3 anonymized proof tiles
 *   11   Manifesto          Three-proposition vertical case
 *   12   ClosingCall        Final demo CTA on aurora
 *   --   Footer             Colophon
 *
 * Pricing lives on its own route at /pricing.
 *
 * Demo CTA handler mirrors Login.tsx#L79-L105 byte-for-byte.
 * ============================================================ */

export const Landing = () => {
  const { COLOR } = useAuthPalette()
  const { handleDemoClick, isDemoLoading, showSplash, errorMsg } = useDemoLogin()

  // Disable the browser's scroll-restoration on this page so refreshes
  // always land the visitor at the top of the marketing surface — never
  // mid-page, never on whatever section happens to match a stale URL
  // hash. We also strip any hash that came in with the URL so the
  // refresh genuinely resets state. After mount, intra-app hash links
  // (header nav, footer jump links) still work because they call
  // scrollIntoView directly, not through this effect.
  useEffect(() => {
    if (typeof window === 'undefined') return
    const prev = window.history.scrollRestoration
    window.history.scrollRestoration = 'manual'
    window.scrollTo(0, 0)
    if (window.location.hash) {
      // Clear the hash without adding a new history entry.
      window.history.replaceState(null, '', window.location.pathname + window.location.search)
    }
    return () => {
      window.history.scrollRestoration = prev
    }
    // Run once on mount only — we deliberately don't react to later
    // hash changes here.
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
        <MarketingHero
          onDemoClick={handleDemoClick}
          isDemoLoading={isDemoLoading}
          errorMsg={errorMsg}
        />
        <ConnectedSystems />
        <HowItWorks />
        <AnalystSection />
        <PulseSection />
        <SynthReportSection />
        <ProofStrip />
        <DualAudience />
        <CaseStudies />
        <IndustrySection />
        <ClosingCall onDemoClick={handleDemoClick} isDemoLoading={isDemoLoading} />
        <MarketingFooter onDemoClick={handleDemoClick} />
      </main>

      {showSplash && <LoginSplash />}
    </>
  )
}

export default Landing
