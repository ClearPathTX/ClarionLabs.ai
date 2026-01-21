import { useState, useEffect } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { Button } from '../../components/ui/Button'
import { Input } from '../../components/ui/Input'
import { Card } from '../../components/ui/Card'
import { Sparkles, Mail, Lock } from 'lucide-react'
import { saasApi } from '../../services/saasApi'

export const SaaSLogin = () => {
  const navigate = useNavigate()
  const [email, setEmail] = useState('')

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
  const [password, setPassword] = useState('')
  const [rememberMe, setRememberMe] = useState(false)
  const [isLoading, setIsLoading] = useState(false)
  const [showSplash, setShowSplash] = useState(false)
  const [errors, setErrors] = useState<{ email?: string; password?: string }>({})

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
      await saasApi.login(email, password)

      // Show splash screen animation
      setShowSplash(true)

      // Navigate to dashboard after animation
      setTimeout(() => {
        navigate('/saas/dashboard')
      }, 2500)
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
          <div className="absolute inset-0 overflow-hidden">
            <div className="absolute top-1/4 left-1/4 w-96 h-96 bg-cyan-500/20 rounded-full blur-3xl animate-pulse"></div>
            <div className="absolute bottom-1/4 right-1/4 w-96 h-96 bg-blue-500/20 rounded-full blur-3xl animate-pulse" style={{ animationDelay: '0.5s' }}></div>
          </div>

          <div className="relative z-10 text-center">
            <div className="relative animate-scaleIn">
              <img
                src="/clearpath-logo.png"
                alt="ClarionLabs.AI Logo"
                className="h-40 w-40 mx-auto drop-shadow-[0_0_40px_rgba(6,182,212,0.8)] animate-float"
              />
            </div>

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

            <div className="mt-6 w-64 mx-auto h-1 bg-navy-800 rounded-full overflow-hidden animate-fadeInUp" style={{ animationDelay: '0.5s' }}>
              <div className="h-full bg-gradient-to-r from-cyan-500 via-blue-500 to-purple-500 rounded-full animate-loadingBar"></div>
            </div>
          </div>
        </div>
      )}

      {/* Login Page */}
      <div className="min-h-screen flex items-center justify-center px-4 hexagon-bg relative overflow-hidden">
        {/* Animated background */}
        <div className="absolute inset-0 overflow-hidden pointer-events-none">
          <div className="absolute top-1/4 left-1/4 w-96 h-96 bg-primary-500/10 rounded-full blur-3xl animate-pulse-glow"></div>
          <div className="absolute bottom-1/4 right-1/4 w-96 h-96 bg-cyan-500/10 rounded-full blur-3xl animate-pulse-glow" style={{ animationDelay: '1s' }}></div>
        </div>

        <div className="w-full max-w-md relative z-10">
          {/* Logo and Title */}
          <div className="text-center mb-10">
            <div className="flex justify-center mb-5">
              <img
                src="/clearpath-logo.png"
                alt="ClarionLabs.AI Logo"
                className="h-28 w-auto drop-shadow-[0_0_20px_rgba(0,191,255,0.6)] hover:drop-shadow-[0_0_30px_rgba(0,191,255,0.8)] transition-all duration-300"
              />
            </div>
            <h1 className="text-5xl font-bold mb-2 gradient-text">Marketing Platform</h1>
            <div className="h-px w-24 mx-auto bg-gradient-to-r from-transparent via-cyan-500 to-transparent mb-3 opacity-50"></div>
            <p className="text-gray-400 text-sm flex items-center justify-center gap-2">
              <Sparkles className="w-4 h-4 text-cyan-500" />
              Analytics & Insights for Your Business
              <Sparkles className="w-4 h-4 text-cyan-500" />
            </p>
          </div>

          {/* Login Card */}
          <Card className="shadow-glow">
            <form onSubmit={handleSubmit} className="space-y-5">
              <div className="relative">
                <Mail className="absolute left-3 top-9 h-4 w-4 text-gray-500" />
                <Input
                  label="Email"
                  type="email"
                  name="email"
                  placeholder="you@company.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  error={errors.email}
                  autoComplete="email"
                  className="pl-9"
                />
              </div>

              <div className="relative">
                <Lock className="absolute left-3 top-9 h-4 w-4 text-gray-500" />
                <Input
                  label="Password"
                  type="password"
                  name="password"
                  placeholder="Enter your password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  error={errors.password}
                  autoComplete="current-password"
                  className="pl-9"
                />
              </div>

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
                  className="text-sm text-primary-400 hover:text-primary-300 transition-colors"
                >
                  Forgot password?
                </button>
              </div>

              <Button type="submit" variant="glow" className="w-full !mt-6" isLoading={isLoading}>
                {isLoading ? 'Signing in...' : 'Sign In'}
              </Button>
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

            {/* Sign Up Link */}
            <p className="text-center text-gray-400">
              Don't have an account?{' '}
              <Link to="/saas/register" className="text-primary-400 hover:text-primary-300 font-medium transition-colors">
                Start free trial
              </Link>
            </p>
          </Card>

          {/* Footer */}
          <div className="text-center mt-6 text-xs text-gray-500">
            <p>Powered by Advanced AI & Machine Learning</p>
          </div>
        </div>
      </div>
    </>
  )
}
