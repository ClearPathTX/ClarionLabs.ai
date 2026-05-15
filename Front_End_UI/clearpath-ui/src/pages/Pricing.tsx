import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuthPalette } from '../lib/clarion-tokens'
import { saasApi } from '../services/saasApi'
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
  const navigate = useNavigate()
  const [isDemoLoading, setIsDemoLoading] = useState(false)
  const [showSplash, setShowSplash] = useState(false)

  const handleDemoClick = async () => {
    setIsDemoLoading(true)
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
    } catch {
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
        <PricingSection />
        <ClosingCall onDemoClick={handleDemoClick} isDemoLoading={isDemoLoading} />
        <MarketingFooter onDemoClick={handleDemoClick} />
      </main>

      {showSplash && <LoginSplash />}
    </>
  )
}

export default Pricing
