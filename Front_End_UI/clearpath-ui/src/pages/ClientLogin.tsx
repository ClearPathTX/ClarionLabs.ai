import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { Card } from '../components/ui/Card'
import { BarChart3, ArrowLeft } from 'lucide-react'
import { authApi } from '../services/authApi'

export const ClientLogin = () => {
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [isLoading, setIsLoading] = useState(false)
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
      // HARDCODED TEST CLIENT - For testing purposes only
      if (email === 'client@test.com' && password === 'client123') {
        // Create a mock client user and store in localStorage
        const mockClientUser = {
          id: 999,
          email: 'client@test.com',
          full_name: 'Forward Recovery Client',
          is_active: true,
          role: 'client',
          allowed_campaign_ids: [23027192055], // Forward Recovery campaign ID
          allowed_customer_ids: []
        }

        // Create a mock token
        const mockToken = 'mock-client-token-' + Date.now()

        // Store in localStorage using authApi methods
        authApi.setToken(mockToken)
        authApi.setUser(mockClientUser)

        // Navigate to client dashboard
        navigate('/client-dashboard')
        return
      }

      // For other credentials, try actual API authentication
      const response = await authApi.login(email, password)

      // Check if user has client role
      if (response.user.role !== 'client') {
        setErrors({ password: 'This login is for clients only. Please use the main login.' })
        authApi.logout()
        setIsLoading(false)
        return
      }

      // Navigate to client dashboard on success
      navigate('/client-dashboard')
    } catch (error) {
      // Show error message
      const errorMessage = error instanceof Error ? error.message : 'Login failed'
      setErrors({ password: errorMessage })
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center px-4 hexagon-bg relative overflow-hidden">
      {/* Animated background elements */}
      <div className="absolute inset-0 overflow-hidden pointer-events-none">
        <div className="absolute top-1/4 left-1/4 w-96 h-96 bg-primary-500/10 rounded-full blur-3xl animate-pulse-glow"></div>
        <div className="absolute bottom-1/4 right-1/4 w-96 h-96 bg-cyan-500/10 rounded-full blur-3xl animate-pulse-glow" style={{ animationDelay: '1s' }}></div>
      </div>

      <div className="w-full max-w-md relative z-10">
        {/* Back Button */}
        <button
          onClick={() => navigate('/')}
          className="flex items-center gap-2 text-gray-400 hover:text-gray-300 transition-colors mb-6 group"
        >
          <ArrowLeft className="w-4 h-4 group-hover:-translate-x-1 transition-transform" />
          <span className="text-sm">Back to main login</span>
        </button>

        {/* Logo and Title */}
        <div className="text-center mb-10">
          <div className="flex justify-center mb-5">
            <div className="relative inline-block">
              <div className="w-24 h-24 rounded-2xl bg-gradient-to-br from-primary-500 to-cyan-500 flex items-center justify-center shadow-glow">
                <BarChart3 className="w-12 h-12 text-white" />
              </div>
            </div>
          </div>
          <h1 className="text-4xl font-bold mb-2 gradient-text">Client Portal</h1>
          <div className="h-px w-24 mx-auto bg-gradient-to-r from-transparent via-cyan-500 to-transparent mb-3 opacity-50"></div>
          <p className="text-gray-400 text-sm">
            Analytics Dashboard Access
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
              onChange={(e) => setEmail(e.target.value)}
              error={errors.email}
              autoComplete="email"
            />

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

            <Button type="submit" variant="glow" className="w-full !mt-6" isLoading={isLoading}>
              {isLoading ? 'Authenticating...' : 'Access Dashboard'}
            </Button>
          </form>
        </Card>

        {/* Footer */}
        <div className="text-center mt-6 text-xs text-gray-500">
          <p>Secure Analytics Access</p>
        </div>
      </div>
    </div>
  )
}
