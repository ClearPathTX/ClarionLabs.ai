import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useAuthPalette } from '../lib/clarion-tokens'
import { saasApi } from '../services/saasApi'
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
  const navigate = useNavigate()
  const location = useLocation()
  const [isDemoLoading, setIsDemoLoading] = useState(false)
  const [showSplash, setShowSplash] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  // If the visitor arrived with a hash (e.g. /#analyst from another
  // page's footer link), scroll to that section after the page mounts.
  useEffect(() => {
    if (location.hash) {
      const id = location.hash.replace(/^#/, '')
      // Defer so the section has mounted before we measure its position.
      const t = setTimeout(() => {
        document.getElementById(id)?.scrollIntoView({ behavior: 'smooth' })
      }, 60)
      return () => clearTimeout(t)
    }
  }, [location.hash])

  const handleDemoClick = async () => {
    setIsDemoLoading(true)
    setErrorMsg(null)
    try {
      const result = await saasApi.demoLogin()
      localStorage.setItem('saas_token', result.access_token)
      localStorage.setItem(
        'saas_user',
        JSON.stringify({
          user_id: result.user_id,
          email: 'demo@clarionlabs.ai',
          first_name: 'Demo',
          last_name: 'User',
          company_name: 'Serenity Springs Recovery',
          subscription_tier: 'professional',
          subscription_status: 'active',
        }),
      )
      localStorage.setItem('is_saas_user', 'true')
      localStorage.setItem('is_demo_user', 'true')
      setShowSplash(true)
      setTimeout(() => navigate('/saas/dashboard'), 2400)
    } catch (error) {
      setErrorMsg(error instanceof Error ? error.message : 'Demo unavailable')
      setIsDemoLoading(false)
    }
  }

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
