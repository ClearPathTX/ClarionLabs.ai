import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { saasApi } from '../services/saasApi'

/* ============================================================
 * useDemoLogin — shared demo-login flow for marketing surfaces.
 * ------------------------------------------------------------
 * Every public marketing page exposes the same "Try the interactive
 * demo" CTA. The flow is:
 *
 *   1. Call saasApi.demoLogin() to mint a short-lived demo session
 *   2. Hydrate localStorage so the rest of the app recognises this
 *      session as a SaaS demo user
 *   3. Show LoginSplash for ~2.4s, then route to /saas/dashboard
 *
 * The handler mirrors Login.tsx byte-for-byte and was previously
 * duplicated across Landing.tsx and Pricing.tsx; this hook is the
 * single source of truth so new public pages stay in sync.
 *
 * Returns { handleDemoClick, isDemoLoading, showSplash, errorMsg }
 * — render <LoginSplash /> conditionally on showSplash, surface
 * isDemoLoading on the CTA, and optionally render errorMsg.
 * ============================================================ */
export function useDemoLogin() {
  const navigate = useNavigate()
  const [isDemoLoading, setIsDemoLoading] = useState(false)
  const [showSplash, setShowSplash] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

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

  return { handleDemoClick, isDemoLoading, showSplash, errorMsg }
}
