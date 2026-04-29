import { useState, useEffect } from 'react'
import { useSearchParams, useNavigate } from 'react-router-dom'
import { CheckCircle, XCircle, Loader2 } from 'lucide-react'
import { saasApi } from '../../services/saasApi'

const REDIRECT_DELAY_MS = 1500

const friendlyErrorCopy = (raw: string): string => {
  // Backend returns "Invalid or expired verification token" for the truly-invalid
  // case and "Verification token has expired..." for the actually-expired case.
  // Both contain "expired", so check for "invalid" first to distinguish them.
  const lowered = (raw ?? '').toLowerCase()
  if (lowered.includes('invalid')) {
    return 'This verification link is invalid. It may have already been used or copied incorrectly.'
  }
  if (lowered.includes('expired')) {
    return 'This verification link has expired. Request a new one from the login page.'
  }
  return raw || 'Verification failed. The link may have expired.'
}

export const SaaSVerifyEmail = () => {
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const token = searchParams.get('token')
  const hasSession =
    typeof window !== 'undefined' && !!window.localStorage.getItem('saas_token')

  const [status, setStatus] = useState<'verifying' | 'success' | 'error'>('verifying')
  const [message, setMessage] = useState('')

  useEffect(() => {
    if (!token) {
      setStatus('error')
      setMessage('No verification token provided.')
      return
    }

    let redirectTimer: ReturnType<typeof setTimeout> | undefined
    let cancelled = false

    saasApi.verifyEmail(token)
      .then((result) => {
        if (cancelled) return
        setStatus('success')
        setMessage(result.message || 'Your email has been verified!')
        if (hasSession) {
          redirectTimer = setTimeout(
            () => navigate('/saas/dashboard'),
            REDIRECT_DELAY_MS,
          )
        }
      })
      .catch((err) => {
        if (cancelled) return
        setStatus('error')
        setMessage(friendlyErrorCopy(err?.message ?? ''))
      })

    return () => {
      cancelled = true
      if (redirectTimer) clearTimeout(redirectTimer)
    }
  }, [token, hasSession, navigate])

  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-950 via-navy-900 to-navy-950 flex items-center justify-center p-4">
      <div className="w-full max-w-md">
        <div className="bg-navy-900/80 backdrop-blur-xl border border-navy-700/50 rounded-2xl p-8 text-center">
          {status === 'verifying' && (
            <>
              <Loader2 className="w-12 h-12 text-primary-400 animate-spin mx-auto mb-4" />
              <h2 className="text-xl font-semibold text-white mb-2">Verifying your email...</h2>
              <p className="text-gray-400 text-sm">Please wait a moment.</p>
            </>
          )}

          {status === 'success' && (
            <>
              <CheckCircle className="w-12 h-12 text-emerald-400 mx-auto mb-4" />
              <h2 className="text-xl font-semibold text-white mb-2">Email Verified!</h2>
              {hasSession ? (
                <p className="text-gray-400 text-sm">Taking you to your dashboard...</p>
              ) : (
                <>
                  <p className="text-gray-400 text-sm mb-6">{message}</p>
                  <button
                    onClick={() => navigate('/login')}
                    className="w-full py-3 px-4 rounded-xl bg-gradient-to-r from-primary-500 to-cyan-500 text-white font-semibold hover:opacity-90 transition-opacity"
                  >
                    Continue to Login
                  </button>
                </>
              )}
            </>
          )}

          {status === 'error' && (
            <>
              <XCircle className="w-12 h-12 text-red-400 mx-auto mb-4" />
              <h2 className="text-xl font-semibold text-white mb-2">Verification Failed</h2>
              <p className="text-gray-400 text-sm mb-6">{message}</p>
              <button
                onClick={() => navigate('/login')}
                className="w-full py-3 px-4 rounded-xl bg-navy-800 border border-navy-600 text-white font-semibold hover:bg-navy-700 transition-colors"
              >
                Go to Login
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
