import { useState, useEffect, useRef } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { Card } from '../components/ui/Card'
import { Sparkles, FlaskConical, Shield } from 'lucide-react'
import { authApi } from '../services/authApi'
import { saasApi } from '../services/saasApi'
import { ForgotPasswordModal } from '../components/auth/ForgotPasswordModal'

export const Login = () => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const redirectPath = searchParams.get('redirect')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [rememberMe, setRememberMe] = useState(false)
  const [isLoading, setIsLoading] = useState(false)
  const [isDemoLoading, setIsDemoLoading] = useState(false)
  const [showSplash, setShowSplash] = useState(false)
  const [showForgotPassword, setShowForgotPassword] = useState(false)
  const [errors, setErrors] = useState<{ email?: string; password?: string }>({})

  // SSO state
  const [ssoInfo, setSsoInfo] = useState<{
    sso_enabled: boolean
    provider_type: string | null
    org_slug: string | null
  } | null>(null)
  const [checkingSso, setCheckingSso] = useState(false)
  const [showPasswordFallback, setShowPasswordFallback] = useState(false)
  const ssoCheckTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  // Check for SSO error in URL params
  useEffect(() => {
    const ssoError = searchParams.get('sso_error')
    if (ssoError) {
      setErrors({ password: decodeURIComponent(ssoError) })
    }
  }, [searchParams])

  // Clear ALL auth data on mount to ensure fresh login
  useEffect(() => {
    // Clear internal auth
    localStorage.removeItem('auth_token')
    localStorage.removeItem('auth_user')
    // Clear SaaS auth
    localStorage.removeItem('saas_token')
    localStorage.removeItem('saas_refresh_token')
    localStorage.removeItem('saas_user')
    localStorage.removeItem('is_saas_user')
    localStorage.removeItem('is_demo_user')
    return () => { if (ssoCheckTimerRef.current) clearTimeout(ssoCheckTimerRef.current) }
  }, [])

  // Check if email domain has SSO configured (debounced on blur)
  const checkSSODomain = async (emailValue: string) => {
    if (!emailValue || !emailValue.includes('@')) {
      setSsoInfo(null)
      return
    }
    setCheckingSso(true)
    try {
      const result = await saasApi.checkSSODomain(emailValue)
      setSsoInfo(result)
      if (result.sso_enabled) {
        setShowPasswordFallback(false)
      }
    } catch {
      setSsoInfo(null)
    } finally {
      setCheckingSso(false)
    }
  }

  const handleSSOLogin = () => {
    if (!ssoInfo?.org_slug || !ssoInfo?.provider_type) return
    window.location.href = saasApi.getSSOLoginUrl(ssoInfo.org_slug, ssoInfo.provider_type)
  }

  const handleDemoLogin = async () => {
    setIsDemoLoading(true)
    setErrors({})
    try {
      const result = await saasApi.demoLogin()

      // Store SaaS auth data for SaaSProtectedRoute bridging
      localStorage.setItem('saas_token', result.access_token)
      localStorage.setItem('saas_user', JSON.stringify({
        user_id: result.user_id,
        email: 'demo@clarionlabs.ai',
        first_name: 'Demo',
        last_name: 'User',
        company_name: 'Serenity Springs Recovery',
        subscription_tier: 'professional',
        subscription_status: 'active',
      }))
      localStorage.setItem('is_saas_user', 'true')
      localStorage.setItem('is_demo_user', 'true')

      setShowSplash(true)
      setTimeout(() => navigate('/saas/dashboard'), 2500)
    } catch (error) {
      setErrors({ password: error instanceof Error ? error.message : 'Demo unavailable' })
      setIsDemoLoading(false)
    }
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setErrors({})

    const newErrors: { email?: string; password?: string } = {}
    if (!email) newErrors.email = 'Email is required'
    if (!password) newErrors.password = 'Password is required'

    if (Object.keys(newErrors).length > 0) {
      setErrors(newErrors)
      return
    }

    setIsLoading(true)

    try {
      // Call the actual authentication API
      const response = await authApi.login(email, password)

      // Show splash screen animation
      setShowSplash(true)

      // Navigate to redirect path if provided (only relative paths), otherwise by user type
      const destination = (redirectPath && redirectPath.startsWith('/'))
        ? redirectPath
        : (response.user_type === 'saas' ? '/saas/dashboard' : '/home')

      // After animation completes, navigate to appropriate dashboard
      setTimeout(() => {
        navigate(destination)
      }, 2500) // 2.5 seconds for animation
    } catch (error) {
      const errorMessage = error instanceof Error ? error.message : 'Login failed'
      setErrors({ password: errorMessage })
      setIsLoading(false)
    }
  }

  return (
    <>
      {/* Splash Screen Animation */}
      {showSplash && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-gradient-to-br from-navy-900 via-black to-navy-900 animate-fadeIn">
          {/* Animated background particles */}
          <div className="absolute inset-0 overflow-hidden">
            <div className="absolute top-1/4 left-1/4 w-96 h-96 bg-cyan-500/20 rounded-full blur-3xl animate-pulse"></div>
            <div className="absolute bottom-1/4 right-1/4 w-96 h-96 bg-blue-500/20 rounded-full blur-3xl animate-pulse" style={{ animationDelay: '0.5s' }}></div>
            <div className="absolute top-1/2 left-1/2 w-96 h-96 bg-purple-500/10 rounded-full blur-3xl animate-pulse" style={{ animationDelay: '1s' }}></div>
          </div>

          {/* Logo with animations */}
          <div className="relative z-10 text-center">
            {/* Outer glow ring */}
            <div className="absolute inset-0 flex items-center justify-center">
              <div className="w-64 h-64 rounded-full bg-gradient-to-r from-cyan-500 via-blue-500 to-purple-500 opacity-20 blur-2xl animate-ping"></div>
            </div>

            {/* Logo container with scale animation */}
            <div className="relative animate-scaleIn">
              <img
                src="/clearpath-logo.png"
                alt="ClarionLabs.AI Logo"
                className="h-40 w-40 mx-auto drop-shadow-[0_0_40px_rgba(6,182,212,0.8)] animate-float"
              />

              {/* Rotating ring around logo */}
              <div className="absolute inset-0 flex items-center justify-center">
                <div className="w-48 h-48 border-2 border-cyan-500/30 rounded-full animate-spin-slow"></div>
              </div>
            </div>

            {/* Text animations */}
            <div className="mt-8 animate-fadeInUp" style={{ animationDelay: '0.3s' }}>
              <h2 className="text-4xl font-black text-transparent bg-gradient-to-r from-white via-cyan-200 to-blue-200 bg-clip-text mb-2">
                Welcome Back
              </h2>
              <div className="flex items-center justify-center gap-2 text-cyan-400 animate-pulse">
                <div className="w-2 h-2 bg-cyan-400 rounded-full"></div>
                <p className="text-sm font-medium">Loading your workspace</p>
                <div className="w-2 h-2 bg-cyan-400 rounded-full"></div>
              </div>
            </div>

            {/* Loading bar */}
            <div className="mt-6 w-64 mx-auto h-1 bg-navy-800 rounded-full overflow-hidden animate-fadeInUp" style={{ animationDelay: '0.5s' }}>
              <div className="h-full bg-gradient-to-r from-cyan-500 via-blue-500 to-purple-500 rounded-full animate-loadingBar"></div>
            </div>
          </div>
        </div>
      )}

      {/* Login Page */}
      <div className="min-h-screen flex items-center justify-center px-4 hexagon-bg relative overflow-hidden">
      {/* Animated background elements */}
      <div className="absolute inset-0 overflow-hidden pointer-events-none">
        <div className="absolute top-1/4 left-1/4 w-96 h-96 bg-primary-500/10 rounded-full blur-3xl animate-pulse-glow"></div>
        <div className="absolute bottom-1/4 right-1/4 w-96 h-96 bg-cyan-500/10 rounded-full blur-3xl animate-pulse-glow" style={{ animationDelay: '1s' }}></div>
      </div>

      <div className="w-full max-w-md relative z-10">
        {/* Logo and Title */}
        <div className="text-center mb-10">
          <div className="flex justify-center mb-5">
            <div className="relative inline-block">
              <img
                src="/clearpath-logo.png"
                alt="ClarionLabs.AI Logo"
                className="h-28 w-auto drop-shadow-[0_0_20px_rgba(0,191,255,0.6)] hover:drop-shadow-[0_0_30px_rgba(0,191,255,0.8)] transition-all duration-300"
              />
            </div>
          </div>
          <h1 className="text-5xl font-bold mb-2 gradient-text">ClarionLabs.AI</h1>
          <div className="h-px w-24 mx-auto bg-gradient-to-r from-transparent via-cyan-500 to-transparent mb-3 opacity-50"></div>
          <p className="text-gray-400 text-sm flex items-center justify-center gap-2">
            <Sparkles className="w-4 h-4 text-cyan-500" />
            Next-Gen Marketing Intelligence
            <Sparkles className="w-4 h-4 text-cyan-500" />
          </p>
        </div>

        {/* Login Card */}
        <Card className="shadow-glow">
          <form onSubmit={handleSubmit} className="space-y-5">
            <Input
              label="Email"
              type="email"
              name="email"
              placeholder="you@example.com"
              value={email}
              onChange={(e) => {
                setEmail(e.target.value)
                // Reset SSO info when email changes
                if (ssoInfo) setSsoInfo(null)
              }}
              onBlur={() => {
                if (ssoCheckTimerRef.current) clearTimeout(ssoCheckTimerRef.current)
                ssoCheckTimerRef.current = setTimeout(() => checkSSODomain(email), 300)
              }}
              error={errors.email}
              autoComplete="email"
            />

            {/* SSO detected — show SSO button */}
            {ssoInfo?.sso_enabled && !showPasswordFallback ? (
              <div className="space-y-4">
                <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-cyan-500/10 border border-cyan-500/30">
                  <Shield className="w-4 h-4 text-cyan-400 flex-shrink-0" />
                  <p className="text-sm text-cyan-300">Your organization uses Single Sign-On</p>
                </div>

                <Button
                  type="button"
                  variant="glow"
                  className="w-full"
                  onClick={handleSSOLogin}
                >
                  <Shield className="w-4 h-4 mr-2" />
                  Sign in with SSO
                </Button>

                <button
                  type="button"
                  onClick={() => setShowPasswordFallback(true)}
                  className="w-full text-xs text-gray-500 hover:text-gray-400 transition-colors"
                >
                  Use password instead
                </button>
              </div>
            ) : (
              <>
                {checkingSso && (
                  <p className="text-xs text-gray-500 animate-pulse">Checking SSO...</p>
                )}

                <Input
                  label="Password"
                  type="password"
                  name="password"
                  placeholder="Enter your password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  error={errors.password}
                  autoComplete="current-password"
                />

                <div className="flex items-center justify-between pt-1">
                  <label className="flex items-center cursor-pointer group">
                    <input
                      type="checkbox"
                      checked={rememberMe}
                      onChange={(e) => setRememberMe(e.target.checked)}
                      className="rounded border-navy-500 bg-surface text-primary-500 focus:ring-primary-500 focus:ring-offset-surface cursor-pointer"
                    />
                    <span className="ml-2 text-sm text-gray-400 group-hover:text-gray-300 transition-colors">Remember me</span>
                  </label>

                  <button
                    type="button"
                    onClick={() => setShowForgotPassword(true)}
                    className="text-sm text-primary-400 hover:text-primary-300 transition-colors"
                  >
                    Forgot password?
                  </button>
                </div>

                <Button type="submit" variant="glow" className="w-full !mt-6" isLoading={isLoading}>
                  {isLoading ? 'Authenticating...' : 'Access Platform'}
                </Button>
              </>
            )}
          </form>

          {/* Divider */}
          <div className="relative my-6">
            <div className="absolute inset-0 flex items-center">
              <div className="w-full border-t border-navy-600/50"></div>
            </div>
            <div className="relative flex justify-center text-xs uppercase">
              <span className="bg-surface px-3 text-gray-500">or</span>
            </div>
          </div>

          {/* Client Sign Up Button */}
          <Button
            type="button"
            variant="secondary"
            className="w-full"
            onClick={() => navigate('/saas/register')}
          >
            Sign Up for ClarionLabs
          </Button>

          {/* Demo Access */}
          <div className="mt-3">
            <button
              type="button"
              onClick={handleDemoLogin}
              disabled={isDemoLoading}
              className="w-full flex items-center justify-center gap-2 py-2.5 px-4 rounded-lg border border-cyan-500/30 text-cyan-400 hover:bg-cyan-500/10 hover:border-cyan-500/50 transition-all duration-200 text-sm font-medium disabled:opacity-50"
            >
              <FlaskConical className="w-4 h-4" />
              {isDemoLoading ? 'Loading Demo...' : 'Try Interactive Demo'}
            </button>
            <p className="text-center text-xs text-gray-500 mt-1.5">No sign up required</p>
          </div>
        </Card>

        {/* Footer */}
        <div className="text-center mt-6 text-xs text-gray-500 space-y-1">
          <p>Powered by Advanced AI & Machine Learning</p>
          <a href="/privacy" className="text-gray-500 hover:text-gray-400 transition-colors underline">Privacy Policy</a>
        </div>
      </div>
    </div>

      {/* Forgot Password Modal */}
      <ForgotPasswordModal
        isOpen={showForgotPassword}
        onClose={() => setShowForgotPassword(false)}
      />
    </>
  )
}
