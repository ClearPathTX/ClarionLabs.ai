import { useState } from 'react'
import { X, Mail, CheckCircle, AlertCircle } from 'lucide-react'
import { Input } from '../ui/Input'
import { Button } from '../ui/Button'
import { authApi } from '../../services/authApi'

interface ForgotPasswordModalProps {
  isOpen: boolean
  onClose: () => void
}

type ModalState = 'form' | 'success' | 'error'

export const ForgotPasswordModal = ({
  isOpen,
  onClose
}: ForgotPasswordModalProps) => {
  const [email, setEmail] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [modalState, setModalState] = useState<ModalState>('form')
  const [errorMessage, setErrorMessage] = useState('')
  const [emailError, setEmailError] = useState('')

  if (!isOpen) return null

  const validateEmail = (email: string): boolean => {
    const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
    return emailRegex.test(email)
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setEmailError('')

    if (!email) {
      setEmailError('Email is required')
      return
    }

    if (!validateEmail(email)) {
      setEmailError('Please enter a valid email address')
      return
    }

    setIsLoading(true)

    try {
      await authApi.forgotPassword(email)
      setModalState('success')
    } catch (error) {
      // Show success anyway to prevent enumeration
      setModalState('success')
    } finally {
      setIsLoading(false)
    }
  }

  const handleClose = () => {
    setEmail('')
    setModalState('form')
    setErrorMessage('')
    setEmailError('')
    onClose()
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/60 backdrop-blur-sm"
        onClick={handleClose}
      />

      {/* Modal */}
      <div className="relative bg-navy-900 border border-navy-600 rounded-xl shadow-2xl max-w-md w-full mx-4 animate-in zoom-in-95 duration-200">
        {/* Header */}
        <div className="flex items-center justify-between p-4 border-b border-navy-700">
          <div className="flex items-center gap-3">
            <div className="p-2 bg-primary-500/20 rounded-lg">
              <Mail className="w-5 h-5 text-primary-400" />
            </div>
            <h3 className="text-lg font-semibold text-white">Reset Password</h3>
          </div>
          <button
            onClick={handleClose}
            className="p-1 hover:bg-navy-700 rounded-lg transition-colors"
          >
            <X className="w-5 h-5 text-gray-400" />
          </button>
        </div>

        {/* Body */}
        <div className="p-6">
          {modalState === 'form' && (
            <form onSubmit={handleSubmit} className="space-y-4">
              <p className="text-gray-300 text-sm">
                Enter your email address and we'll send you a link to reset your password.
              </p>

              <Input
                label="Email Address"
                type="email"
                placeholder="you@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                error={emailError}
                autoComplete="email"
                autoFocus
              />

              <div className="flex justify-end gap-3 pt-2">
                <Button
                  type="button"
                  variant="secondary"
                  onClick={handleClose}
                >
                  Cancel
                </Button>
                <Button
                  type="submit"
                  variant="glow"
                  isLoading={isLoading}
                >
                  {isLoading ? 'Sending...' : 'Send Reset Link'}
                </Button>
              </div>
            </form>
          )}

          {modalState === 'success' && (
            <div className="text-center py-4">
              <div className="w-16 h-16 bg-green-500/20 rounded-full flex items-center justify-center mx-auto mb-4">
                <CheckCircle className="w-8 h-8 text-green-400" />
              </div>
              <h4 className="text-lg font-semibold text-white mb-2">Check Your Email</h4>
              <p className="text-gray-300 text-sm mb-4">
                If an account exists for <strong className="text-white">{email}</strong>, you'll receive a password reset link shortly.
              </p>
              <p className="text-gray-400 text-xs mb-6">
                The link will expire in 1 hour. Check your spam folder if you don't see it.
              </p>
              <Button variant="glow" onClick={handleClose} className="w-full">
                Got it
              </Button>
            </div>
          )}

          {modalState === 'error' && (
            <div className="text-center py-4">
              <div className="w-16 h-16 bg-red-500/20 rounded-full flex items-center justify-center mx-auto mb-4">
                <AlertCircle className="w-8 h-8 text-red-400" />
              </div>
              <h4 className="text-lg font-semibold text-white mb-2">Something Went Wrong</h4>
              <p className="text-gray-300 text-sm mb-6">{errorMessage}</p>
              <div className="flex gap-3">
                <Button variant="secondary" onClick={() => setModalState('form')} className="flex-1">
                  Try Again
                </Button>
                <Button variant="glow" onClick={handleClose} className="flex-1">
                  Close
                </Button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
