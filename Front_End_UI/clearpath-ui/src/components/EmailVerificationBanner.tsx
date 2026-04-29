import { useState } from 'react'
import { Mail, Loader2, CheckCircle2, AlertCircle } from 'lucide-react'
import { Button } from './ui/Button'
import { apiFetch } from '../services/apiFetch'
import { API_URL } from '../config'

interface EmailVerificationBannerProps {
  email: string
  isVerified: boolean | undefined
}

export const EmailVerificationBanner = ({ email, isVerified }: EmailVerificationBannerProps) => {
  const [isResending, setIsResending] = useState(false)
  const [status, setStatus] = useState<'idle' | 'sent' | 'error'>('idle')
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  if (isVerified !== false) return null

  const handleResend = async () => {
    setIsResending(true)
    setStatus('idle')
    setErrorMessage(null)
    try {
      const res = await apiFetch(`${API_URL}/auth/resend-verification`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email }),
      })
      if (res.status === 429) {
        const body = await res.json().catch(() => ({}))
        const retry = res.headers.get('Retry-After')
        const detail = typeof body.detail === 'string' ? body.detail : 'Too many requests.'
        setErrorMessage(retry ? `${detail} Try again in ${Math.ceil(parseInt(retry, 10) / 60)} min.` : detail)
        setStatus('error')
        return
      }
      if (!res.ok) {
        const body = await res.json().catch(() => ({ detail: 'Failed to send verification email' }))
        setErrorMessage(typeof body.detail === 'string' ? body.detail : 'Failed to send verification email')
        setStatus('error')
        return
      }
      setStatus('sent')
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : 'Network error')
      setStatus('error')
    } finally {
      setIsResending(false)
    }
  }

  return (
    <div className="p-4 bg-amber-500/10 border border-amber-500/30 rounded-2xl flex items-start gap-3">
      <div className="w-10 h-10 rounded-xl bg-amber-500/20 flex items-center justify-center flex-shrink-0">
        <Mail className="w-5 h-5 text-amber-400" />
      </div>
      <div className="flex-1 min-w-0">
        <p className="text-amber-300 font-medium">Verify your email address</p>
        <p className="text-sm text-gray-400 mt-1">
          We sent a verification link to <span className="text-gray-200">{email}</span>.
          Some features stay locked until your email is verified.
        </p>
        {status === 'sent' && (
          <p className="text-sm text-emerald-400 mt-2 inline-flex items-center gap-1.5">
            <CheckCircle2 className="w-4 h-4" /> Verification email sent — check your inbox.
          </p>
        )}
        {status === 'error' && errorMessage && (
          <p className="text-sm text-red-400 mt-2 inline-flex items-center gap-1.5" role="alert">
            <AlertCircle className="w-4 h-4" /> {errorMessage}
          </p>
        )}
      </div>
      <Button
        onClick={handleResend}
        disabled={isResending}
        variant="secondary"
        className="flex-shrink-0"
      >
        {isResending ? (
          <>
            <Loader2 className="w-4 h-4 mr-2 animate-spin" /> Sending…
          </>
        ) : (
          'Resend email'
        )}
      </Button>
    </div>
  )
}
