import { useEffect } from 'react'
import { useAuthPalette } from '../lib/clarion-tokens'
import { useDemoLogin } from '../hooks/useDemoLogin'
import { LoginSplash } from '../components/auth/LoginSplash'
import { MarketingHeader } from '../components/marketing/MarketingHeader'
import { MarketingHero } from '../components/marketing/MarketingHero'
import { HowItWorks } from '../components/marketing/HowItWorks'
import { ConnectedSystemsTeaser } from '../components/marketing/teasers/ConnectedSystemsTeaser'
import { AnalystTeaser } from '../components/marketing/teasers/AnalystTeaser'
import { PulseTeaser } from '../components/marketing/teasers/PulseTeaser'
import { SynthReportTeaser } from '../components/marketing/teasers/SynthReportTeaser'
import { ProofStrip } from '../components/marketing/ProofStrip'
import { DualAudience } from '../components/marketing/DualAudience'
import { IndustrySection } from '../components/marketing/IndustrySection'
import { ClosingCall } from '../components/marketing/ClosingCall'
import { MarketingFooter } from '../components/marketing/MarketingFooter'
import '../components/marketing/marketing.css'

/* ============================================================
 * ClarionLabs · Public Marketing Landing — Editorial v4
 * ------------------------------------------------------------
 * Composition (top → bottom):
 *
 *   --   Header             Numbered nav + theme + demo CTA
 *   --   Hero               Stacked headline + animated brand artifact
 *   03   ConnectedSystems   Teaser → /product/connected-systems
 *   04   HowItWorks         Connect → Reconcile → Act
 *   05   Analyst            Teaser → /product/analyst
 *   06   Pulse              Teaser → /product/pulse
 *   07   SynthReport        Teaser → /product/synth-report
 *   08   Trust              HIPAA / RLS / per-tenant ML teaser
 *   09   DualAudience       Marketing / Admissions split spread
 *   10   Manifesto          Three-proposition vertical case
 *   11   ClosingCall        Final demo CTA on aurora
 *   --   Footer             Colophon
 *
 * v4 changes vs v3:
 *   - Analyst / Pulse / SynthReport / ConnectedSystems shrunk
 *     from full-screen mocks to teaser cards. Mocks live on the
 *     dedicated /product/* deep pages.
 *   - CaseStudies removed entirely — the anonymized tiles were
 *     the largest unbacked-claim risk on the page.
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
        <ConnectedSystemsTeaser />
        <HowItWorks />
        <AnalystTeaser />
        <PulseTeaser />
        <SynthReportTeaser />
        <ProofStrip />
        <DualAudience />
        <IndustrySection />
        <ClosingCall onDemoClick={handleDemoClick} isDemoLoading={isDemoLoading} />
        <MarketingFooter onDemoClick={handleDemoClick} />
      </main>

      {showSplash && <LoginSplash />}
    </>
  )
}

export default Landing
