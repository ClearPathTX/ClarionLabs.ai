import { useAuthPalette } from '../lib/clarion-tokens'
import { useDemoLogin } from '../hooks/useDemoLogin'
import { LoginSplash } from '../components/auth/LoginSplash'
import { MarketingHeader } from '../components/marketing/MarketingHeader'
import { PricingSection } from '../components/marketing/PricingSection'
import { ClosingCall } from '../components/marketing/ClosingCall'
import { MarketingFooter } from '../components/marketing/MarketingFooter'
import '../components/marketing/marketing.css'

/* ============================================================
 * ClarionLabs · /pricing
 * ------------------------------------------------------------
 * Dedicated pricing page. Reuses the marketing header + footer
 * so the surface stays consistent with the landing page, and
 * mounts the same PricingSection (single source of truth for
 * tier data).
 *
 * Demo CTA handler mirrors Login.tsx#L79-L105 byte-for-byte so
 * the demo flow is identical from any entrypoint.
 * ============================================================ */

export const Pricing = () => {
  const { COLOR } = useAuthPalette()
  const { handleDemoClick, isDemoLoading, showSplash } = useDemoLogin()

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
        <PricingSection />
        <ClosingCall onDemoClick={handleDemoClick} isDemoLoading={isDemoLoading} />
        <MarketingFooter onDemoClick={handleDemoClick} />
      </main>

      {showSplash && <LoginSplash />}
    </>
  )
}

export default Pricing
