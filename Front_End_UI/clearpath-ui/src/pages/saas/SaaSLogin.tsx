import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { SignIn } from '../../components/auth/SignIn'
import { LoginSplash } from '../../components/auth/LoginSplash'
import { useToast } from '../../components/ui/Toast'
import { saasApi } from '../../services/saasApi'

/* ============================================================
 * SaaS Login — wired wrapper around the auth-redesign SignIn
 * ------------------------------------------------------------
 * SignIn renders an UNCONTROLLED <form> internally and only
 * exposes onSubmit. We capture the form values via a ref on a
 * wrapping <div>, then read FormData off the inner <form>
 * inside the SignIn component when onSubmit fires.
 *
 * The old splash-screen overlay has been removed; the new
 * LiveProductStage briefing card and ClarionMark animations
 * inside AuthFrame replace the previous "loading workspace"
 * effect.
 * ============================================================ */
export const SaaSLogin = () => {
  const navigate = useNavigate()
  const toast = useToast()
  const formRef = useRef<HTMLDivElement>(null)
  const [showSplash, setShowSplash] = useState(false)

  // Clear ALL auth data on mount to ensure fresh login and no crossover
  useEffect(() => {
    // Clear SaaS auth
    localStorage.removeItem('saas_token')
    localStorage.removeItem('saas_refresh_token')
    localStorage.removeItem('saas_user')
    // Clear internal auth (prevents SaaS users from accessing internal routes)
    localStorage.removeItem('auth_token')
    localStorage.removeItem('auth_user')
    localStorage.removeItem('is_saas_user')
  }, [])

  const handleSubmit = async () => {
    const form = formRef.current?.querySelector('form')
    if (!form) return

    const fd = new FormData(form)
    const email = String(fd.get('email') || '').trim()
    const password = String(fd.get('password') || '')

    if (!email) {
      toast.error('Email is required')
      return
    }
    if (!password) {
      toast.error('Password is required')
      return
    }

    try {
      await saasApi.login(email, password)
      setShowSplash(true)
      // Billers land in their dedicated portal; everyone else hits the dashboard.
      const landing = saasApi.getUser()?.role === 'biller'
        ? '/saas/biller/queue'
        : '/saas/dashboard'
      // Hold the splash long enough for ClarionMarkReveal (~2.4s) to play
      setTimeout(() => navigate(landing), 2400)
    } catch (error) {
      const errorMessage = error instanceof Error ? error.message : 'Login failed'
      toast.error(errorMessage)
    }
  }

  const handleForgotClick = () => {
    navigate('/forgot-password')
  }

  const handleCreateAccount = () => {
    navigate('/saas/register')
  }

  const handleDemoClick = () => {
    navigate('/login')
  }

  return (
    <>
      <div
        style={{
          minHeight: '100vh',
          background: 'var(--canvas)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
        }}
      >
        <div ref={formRef} style={{ width: '100%' }}>
          <SignIn
            onSubmit={handleSubmit}
            onForgotClick={handleForgotClick}
            onCreateAccount={handleCreateAccount}
            onDemoClick={handleDemoClick}
          />
        </div>
      </div>
      {showSplash && <LoginSplash />}
    </>
  )
}

export default SaaSLogin
