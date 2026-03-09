import { useState, useEffect } from 'react'
import { useNavigate, Link, useSearchParams } from 'react-router-dom'
import { Button } from '../../components/ui/Button'
import { Input } from '../../components/ui/Input'
import { Card } from '../../components/ui/Card'
import {
  Sparkles, Building2, User, Mail, Lock, ArrowRight, ArrowLeft,
  Check, CreditCard, Brain, BarChart3, Megaphone
} from 'lucide-react'
import { saasApi } from '../../services/saasApi'

type Step = 'account' | 'pricing'

export const SaaSRegister = () => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const canceled = searchParams.get('canceled') === 'true'
  const invitationToken = searchParams.get('invitation_token')

  const [step, setStep] = useState<Step>('account')

  // Clear any existing SaaS auth data on mount to ensure fresh registration
  useEffect(() => {
    localStorage.removeItem('saas_token')
    localStorage.removeItem('saas_refresh_token')
    localStorage.removeItem('saas_user')
  }, [])
  const [formData, setFormData] = useState({
    email: '',
    password: '',
    confirmPassword: '',
    companyName: '',
    firstName: '',
    lastName: ''
  })
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [isLoading, setIsLoading] = useState(false)
  const [showSplash, setShowSplash] = useState(false)

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const { name, value } = e.target
    setFormData(prev => ({ ...prev, [name]: value }))
    if (errors[name]) {
      setErrors(prev => ({ ...prev, [name]: '' }))
    }
  }

  const validateAccount = (): boolean => {
    const newErrors: Record<string, string> = {}

    if (!formData.email) {
      newErrors.email = 'Email is required'
    } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(formData.email)) {
      newErrors.email = 'Invalid email format'
    }

    if (!formData.password) {
      newErrors.password = 'Password is required'
    } else if (formData.password.length < 8) {
      newErrors.password = 'Password must be at least 8 characters'
    }

    if (formData.password !== formData.confirmPassword) {
      newErrors.confirmPassword = 'Passwords do not match'
    }

    if (!invitationToken && !formData.companyName) {
      newErrors.companyName = 'Company name is required'
    }

    if (!formData.firstName) {
      newErrors.firstName = 'First name is required'
    }

    if (!formData.lastName) {
      newErrors.lastName = 'Last name is required'
    }

    setErrors(newErrors)
    return Object.keys(newErrors).length === 0
  }

  const handleAccountSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!validateAccount()) return

    setIsLoading(true)
    try {
      // Register the user (no Stripe customer yet - only created when subscribing)
      await saasApi.register({
        email: formData.email,
        password: formData.password,
        company_name: formData.companyName,
        first_name: formData.firstName,
        last_name: formData.lastName,
        ...(invitationToken ? { invitation_token: invitationToken } : {})
      })

      if (invitationToken) {
        // Invitation users skip pricing — they join an existing org
        setShowSplash(true)
        setTimeout(() => navigate('/saas/dashboard'), 2500)
        return
      }

      setStep('pricing')
    } catch (error) {
      const errorMessage = error instanceof Error ? error.message : 'Registration failed'
      setErrors({ email: errorMessage })
    } finally {
      setIsLoading(false)
    }
  }

  const handleCheckout = async () => {
    setIsLoading(true)
    setErrors({})
    try {
      // Create Stripe customer first (only when subscribing)
      await saasApi.createStripeCustomer()

      const { checkout_url } = await saasApi.createCheckoutSession()
      // Redirect to Stripe Checkout
      window.location.href = checkout_url
    } catch (error) {
      const errorMessage = error instanceof Error ? error.message : 'Failed to start checkout'
      setErrors({ checkout: errorMessage })
      setIsLoading(false)
    }
  }

  const handleSkipToDashboard = () => {
    // Allow users to skip payment and use free trial
    setShowSplash(true)
    setTimeout(() => {
      navigate('/saas/dashboard')
    }, 2500)
  }

  const features = [
    { icon: Brain, label: 'AI Analyst', description: 'Ask questions about your marketing data' },
    { icon: BarChart3, label: 'Dashboard', description: 'Campaign performance and analytics' },
    { icon: Megaphone, label: 'Meta Dashboard', description: 'Facebook & Instagram ad management' }
  ]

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
                Welcome to ClarionLabs
              </h2>
              <div className="flex items-center justify-center gap-2 text-cyan-400 animate-pulse">
                <div className="w-2 h-2 bg-cyan-400 rounded-full"></div>
                <p className="text-sm font-medium">Setting up your workspace</p>
                <div className="w-2 h-2 bg-cyan-400 rounded-full"></div>
              </div>
            </div>

            <div className="mt-6 w-64 mx-auto h-1 bg-navy-800 rounded-full overflow-hidden animate-fadeInUp" style={{ animationDelay: '0.5s' }}>
              <div className="h-full bg-gradient-to-r from-cyan-500 via-blue-500 to-purple-500 rounded-full animate-loadingBar"></div>
            </div>
          </div>
        </div>
      )}

      {/* Registration Page */}
      <div className="min-h-screen flex items-center justify-center px-4 hexagon-bg relative overflow-hidden py-8">
        {/* Animated background */}
        <div className="absolute inset-0 overflow-hidden pointer-events-none">
          <div className="absolute top-1/4 left-1/4 w-96 h-96 bg-primary-500/10 rounded-full blur-3xl animate-pulse-glow"></div>
          <div className="absolute bottom-1/4 right-1/4 w-96 h-96 bg-cyan-500/10 rounded-full blur-3xl animate-pulse-glow" style={{ animationDelay: '1s' }}></div>
        </div>

        <div className="w-full max-w-lg relative z-10">
          {/* Logo and Title */}
          <div className="text-center mb-6">
            <div className="flex justify-center mb-4">
              <img
                src="/clearpath-logo.png"
                alt="ClarionLabs.AI Logo"
                className="h-16 w-auto drop-shadow-[0_0_20px_rgba(0,191,255,0.6)]"
              />
            </div>
            <h1 className="text-3xl font-bold mb-2 gradient-text">
              {step === 'account' && (invitationToken ? 'Join Your Team' : 'Create Your Account')}
              {step === 'pricing' && 'Choose Your Plan'}
            </h1>
            <p className="text-gray-400 text-sm flex items-center justify-center gap-2">
              <Sparkles className="w-4 h-4 text-cyan-500" />
              ClarionLabs.AI
              <Sparkles className="w-4 h-4 text-cyan-500" />
            </p>
          </div>

          {/* Step Indicator — hidden for invitation flow */}
          {!invitationToken && <div className="flex justify-center mb-8">
            <div className="flex items-center gap-2">
              <div className={`flex items-center justify-center w-10 h-10 rounded-full border-2 transition-all ${
                step === 'account'
                  ? 'border-cyan-500 bg-cyan-500/20 text-cyan-400'
                  : 'border-green-500 bg-green-500/20 text-green-400'
              }`}>
                {step === 'pricing' ? <Check className="w-5 h-5" /> : <User className="w-5 h-5" />}
              </div>
              <div className={`w-12 h-0.5 mx-2 ${step === 'pricing' ? 'bg-green-500' : 'bg-navy-600'}`} />
              <div className={`flex items-center justify-center w-10 h-10 rounded-full border-2 transition-all ${
                step === 'pricing'
                  ? 'border-cyan-500 bg-cyan-500/20 text-cyan-400'
                  : 'border-navy-600 bg-navy-800 text-gray-500'
              }`}>
                <CreditCard className="w-5 h-5" />
              </div>
            </div>
          </div>}

          {/* Canceled notification */}
          {canceled && step === 'account' && (
            <div className="mb-4 p-3 bg-yellow-500/10 border border-yellow-500/30 rounded-lg text-yellow-400 text-sm text-center">
              Payment was canceled. You can try again or continue with the free trial.
            </div>
          )}

          {/* Step Content */}
          <Card className="shadow-glow">
            {/* STEP 1: Account Details */}
            {step === 'account' && (
              <form onSubmit={handleAccountSubmit} className="space-y-4">
                {/* Name Row */}
                <div className="grid grid-cols-2 gap-3">
                  <div className="relative">
                    <User className="absolute left-3 top-9 h-4 w-4 text-gray-500" />
                    <Input
                      label="First Name"
                      type="text"
                      name="firstName"
                      placeholder="John"
                      value={formData.firstName}
                      onChange={handleChange}
                      error={errors.firstName}
                      className="pl-9"
                    />
                  </div>
                  <Input
                    label="Last Name"
                    type="text"
                    name="lastName"
                    placeholder="Smith"
                    value={formData.lastName}
                    onChange={handleChange}
                    error={errors.lastName}
                  />
                </div>

                {/* Company — hidden when joining via invitation */}
                {!invitationToken && (
                  <div className="relative">
                    <Building2 className="absolute left-3 top-9 h-4 w-4 text-gray-500" />
                    <Input
                      label="Company Name"
                      type="text"
                      name="companyName"
                      placeholder="Acme Marketing Inc"
                      value={formData.companyName}
                      onChange={handleChange}
                      error={errors.companyName}
                      className="pl-9"
                    />
                  </div>
                )}

                {/* Email */}
                <div className="relative">
                  <Mail className="absolute left-3 top-9 h-4 w-4 text-gray-500" />
                  <Input
                    label="Email"
                    type="email"
                    name="email"
                    placeholder="you@company.com"
                    value={formData.email}
                    onChange={handleChange}
                    error={errors.email}
                    autoComplete="email"
                    className="pl-9"
                  />
                </div>

                {/* Password */}
                <div className="relative">
                  <Lock className="absolute left-3 top-9 h-4 w-4 text-gray-500" />
                  <Input
                    label="Password"
                    type="password"
                    name="password"
                    placeholder="Minimum 8 characters"
                    value={formData.password}
                    onChange={handleChange}
                    error={errors.password}
                    autoComplete="new-password"
                    className="pl-9"
                  />
                </div>

                {/* Confirm Password */}
                <div className="relative">
                  <Lock className="absolute left-3 top-9 h-4 w-4 text-gray-500" />
                  <Input
                    label="Confirm Password"
                    type="password"
                    name="confirmPassword"
                    placeholder="Repeat your password"
                    value={formData.confirmPassword}
                    onChange={handleChange}
                    error={errors.confirmPassword}
                    autoComplete="new-password"
                    className="pl-9"
                  />
                </div>

                <Button type="submit" variant="glow" className="w-full !mt-6" isLoading={isLoading}>
                  {isLoading ? 'Creating Account...' : (
                    <span className="flex items-center justify-center gap-2">
                      {invitationToken ? 'Join Team' : 'Continue'} <ArrowRight className="w-4 h-4" />
                    </span>
                  )}
                </Button>

                {/* Terms */}
                <p className="mt-4 text-xs text-gray-500 text-center">
                  By signing up, you agree to our{' '}
                  <a href="#" className="text-primary-400 hover:underline">Terms of Service</a>
                  {' '}and{' '}
                  <a href="#" className="text-primary-400 hover:underline">Privacy Policy</a>
                </p>
              </form>
            )}

            {/* STEP 2: Pricing */}
            {step === 'pricing' && (
              <div className="space-y-6">
                {/* Plan Card */}
                <div className="border-2 border-cyan-500 rounded-xl p-6 bg-gradient-to-br from-cyan-500/10 to-blue-500/10 relative">
                  <div className="absolute -top-3 left-4 bg-cyan-500 text-white text-xs font-bold px-3 py-1 rounded-full">
                    PROFESSIONAL
                  </div>

                  <div className="flex justify-between items-start mb-4 mt-2">
                    <div>
                      <h3 className="text-2xl font-bold text-white">ClarionLabs Pro</h3>
                      <p className="text-gray-400">Everything you need for marketing success</p>
                    </div>
                    <div className="text-right">
                      <div className="text-4xl font-bold text-white">$500</div>
                      <div className="text-gray-400">/month</div>
                    </div>
                  </div>

                  {/* Features */}
                  <div className="space-y-3 mb-6">
                    {features.map((feature) => (
                      <div key={feature.label} className="flex items-center gap-3">
                        <div className="p-2 bg-cyan-500/20 rounded-lg">
                          <feature.icon className="w-5 h-5 text-cyan-400" />
                        </div>
                        <div>
                          <div className="text-white font-medium">{feature.label}</div>
                          <div className="text-sm text-gray-400">{feature.description}</div>
                        </div>
                      </div>
                    ))}
                  </div>

                  {/* Additional benefits */}
                  <div className="border-t border-navy-600 pt-4 space-y-2">
                    {[
                      'Unlimited queries to AI Analyst',
                      'Real-time campaign analytics',
                      'Multi-channel attribution',
                      'Priority support'
                    ].map((benefit) => (
                      <div key={benefit} className="flex items-center gap-2 text-sm text-gray-300">
                        <Check className="w-4 h-4 text-green-400" />
                        {benefit}
                      </div>
                    ))}
                  </div>
                </div>

                {errors.checkout && (
                  <div className="p-3 bg-red-500/10 border border-red-500/30 rounded-lg text-red-400 text-sm text-center">
                    {errors.checkout}
                  </div>
                )}

                {/* Action Buttons */}
                <div className="space-y-3">
                  <Button
                    onClick={handleCheckout}
                    variant="glow"
                    className="w-full"
                    isLoading={isLoading}
                  >
                    {isLoading ? 'Redirecting to checkout...' : (
                      <span className="flex items-center justify-center gap-2">
                        <CreditCard className="w-4 h-4" />
                        Subscribe Now - $500/month
                      </span>
                    )}
                  </Button>

                  <Button
                    onClick={handleSkipToDashboard}
                    variant="tertiary"
                    className="w-full"
                  >
                    <span className="flex items-center justify-center gap-2">
                      Start 14-day Free Trial
                    </span>
                  </Button>
                </div>

                {/* Back button */}
                <button
                  onClick={() => setStep('account')}
                  className="flex items-center justify-center gap-2 w-full text-gray-400 hover:text-white transition-colors text-sm"
                >
                  <ArrowLeft className="w-4 h-4" />
                  Back to account details
                </button>
              </div>
            )}
          </Card>

          {/* Login Link */}
          {step === 'account' && (
            <>
              <div className="relative my-5">
                <div className="absolute inset-0 flex items-center">
                  <div className="w-full border-t border-navy-600/50"></div>
                </div>
                <div className="relative flex justify-center text-xs uppercase">
                  <span className="bg-navy-900 px-3 text-gray-500">or</span>
                </div>
              </div>
              <p className="text-center text-gray-400">
                Already have an account?{' '}
                <Link to="/saas/login" className="text-primary-400 hover:text-primary-300 font-medium transition-colors">
                  Sign in
                </Link>
              </p>
            </>
          )}
        </div>
      </div>
    </>
  )
}
