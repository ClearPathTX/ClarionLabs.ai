import { useState, useEffect } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { Card } from '../components/ui/Card'
import { Lock, CheckCircle, AlertCircle, Eye, EyeOff } from 'lucide-react'
import { authApi } from '../services/authApi'

type PageState = 'loading' | 'valid' | 'invalid' | 'success'

export const ResetPassword = () => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const token = searchParams.get('token')

  const [pageState, setPageState] = useState<PageState>('loading')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirmPassword, setShowConfirmPassword] = useState(false)
  const [isLoading, setIsLoading] = useState(false)
  const [errors, setErrors] = useState<{ password?: string; confirmPassword?: string }>({})

  // Validate token on mount
  useEffect(() => {
    if (!token) {
      setPageState('invalid')
      return
    }

    const validateToken = async () => {
      try {
        const data = await authApi.validateResetToken(token)

        if (data.valid) {
          setEmail(data.email || '')
          setPageState('valid')
        } else {
          setPageState('invalid')
        }
      } catch (error) {
        setPageState('invalid')
      }
    }

    validateToken()
  }, [token])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setErrors({})

    const newErrors: typeof errors = {}

    if (!password) {
      newErrors.password = 'Password is required'
    } else if (password.length < 8) {
      newErrors.password = 'Password must be at least 8 characters'
    }

    if (!confirmPassword) {
      newErrors.confirmPassword = 'Please confirm your password'
    } else if (password !== confirmPassword) {
      newErrors.confirmPassword = 'Passwords do not match'
    }

    if (Object.keys(newErrors).length > 0) {
      setErrors(newErrors)
      return
    }

    setIsLoading(true)

    try {
      await authApi.resetPassword(token!, password)
      setPageState('success')
    } catch (error) {
      const errorMessage = error instanceof Error ? error.message : 'Failed to reset password'
      setErrors({ password: errorMessage })
    } finally {
      setIsLoading(false)
    }
  }

  // Loading state
  if (pageState === 'loading') {
    return (
      <div className="min-h-screen flex items-center justify-center hexagon-bg">
        <div className="text-center">
          <div className="w-12 h-12 border-4 border-primary-500 border-t-transparent rounded-full animate-spin mx-auto mb-4"></div>
          <p className="text-gray-400">Validating reset link...</p>
        </div>
      </div>
    )
  }

  // Invalid token state
  if (pageState === 'invalid') {
    return (
      <div className="min-h-screen flex items-center justify-center px-4 hexagon-bg">
        <Card className="max-w-md w-full text-center py-8">
          <div className="w-16 h-16 bg-red-500/20 rounded-full flex items-center justify-center mx-auto mb-4">
            <AlertCircle className="w-8 h-8 text-red-400" />
          </div>
          <h2 className="text-xl font-bold text-white mb-2">Invalid or Expired Link</h2>
          <p className="text-gray-400 mb-6">
            This password reset link is invalid or has expired. Please request a new one.
          </p>
          <Button variant="glow" onClick={() => navigate('/login')} className="w-full">
            Return to Login
          </Button>
        </Card>
      </div>
    )
  }

  // Success state
  if (pageState === 'success') {
    return (
      <div className="min-h-screen flex items-center justify-center px-4 hexagon-bg">
        <Card className="max-w-md w-full text-center py-8">
          <div className="w-16 h-16 bg-green-500/20 rounded-full flex items-center justify-center mx-auto mb-4">
            <CheckCircle className="w-8 h-8 text-green-400" />
          </div>
          <h2 className="text-xl font-bold text-white mb-2">Password Reset Successful</h2>
          <p className="text-gray-400 mb-6">
            Your password has been updated. You can now log in with your new password.
          </p>
          <Button variant="glow" onClick={() => navigate('/login')} className="w-full">
            Go to Login
          </Button>
        </Card>
      </div>
    )
  }

  // Valid token - show reset form
  return (
    <div className="min-h-screen flex items-center justify-center px-4 hexagon-bg relative overflow-hidden">
      {/* Background effects */}
      <div className="absolute inset-0 overflow-hidden pointer-events-none">
        <div className="absolute top-1/4 left-1/4 w-96 h-96 bg-primary-500/10 rounded-full blur-3xl animate-pulse-glow"></div>
        <div className="absolute bottom-1/4 right-1/4 w-96 h-96 bg-cyan-500/10 rounded-full blur-3xl animate-pulse-glow" style={{ animationDelay: '1s' }}></div>
      </div>

      <div className="w-full max-w-md relative z-10">
        {/* Logo */}
        <div className="text-center mb-10">
          <div className="flex justify-center mb-5">
            <img
              src="/clearpath-logo.png"
              alt="ClarionLabs.AI Logo"
              className="h-28 w-auto drop-shadow-[0_0_20px_rgba(0,191,255,0.6)]"
            />
          </div>
          <h1 className="text-3xl font-bold mb-2 gradient-text">Reset Your Password</h1>
          <p className="text-gray-400 text-sm flex items-center justify-center gap-2">
            <Lock className="w-4 h-4" />
            Create a new secure password for {email}
          </p>
        </div>

        <Card className="shadow-glow">
          <form onSubmit={handleSubmit} className="space-y-5">
            <div className="relative">
              <Input
                label="New Password"
                type={showPassword ? 'text' : 'password'}
                placeholder="Enter new password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                error={errors.password}
                autoComplete="new-password"
              />
              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                className="absolute right-3 top-9 text-gray-400 hover:text-gray-300"
              >
                {showPassword ? <EyeOff className="w-5 h-5" /> : <Eye className="w-5 h-5" />}
              </button>
            </div>

            <div className="relative">
              <Input
                label="Confirm Password"
                type={showConfirmPassword ? 'text' : 'password'}
                placeholder="Confirm new password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                error={errors.confirmPassword}
                autoComplete="new-password"
              />
              <button
                type="button"
                onClick={() => setShowConfirmPassword(!showConfirmPassword)}
                className="absolute right-3 top-9 text-gray-400 hover:text-gray-300"
              >
                {showConfirmPassword ? <EyeOff className="w-5 h-5" /> : <Eye className="w-5 h-5" />}
              </button>
            </div>

            {/* Password requirements */}
            <div className="text-xs text-gray-400 space-y-1">
              <p className={password.length >= 8 ? 'text-green-400' : ''}>
                {password.length >= 8 ? '✓' : '○'} At least 8 characters
              </p>
            </div>

            <Button type="submit" variant="glow" className="w-full !mt-6" isLoading={isLoading}>
              {isLoading ? 'Resetting...' : 'Reset Password'}
            </Button>
          </form>
        </Card>

        <div className="text-center mt-6">
          <button
            onClick={() => navigate('/login')}
            className="text-sm text-gray-400 hover:text-primary-400 transition-colors"
          >
            Back to Login
          </button>
        </div>
      </div>
    </div>
  )
}
