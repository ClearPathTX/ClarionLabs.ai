import { useState, useEffect } from 'react'
import { useNavigate, useSearchParams, Link } from 'react-router-dom'
import { CheckCircle, XCircle, Loader2, UserPlus, LogIn } from 'lucide-react'
import { saasApi } from '../../services/saasApi'

export const SaaSAcceptInvitation = () => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const token = searchParams.get('token')

  const [status, setStatus] = useState<'loading' | 'success' | 'error' | 'no-token' | 'needs-auth'>('loading')
  const [message, setMessage] = useState('')
  const [_orgName, setOrgName] = useState('')

  useEffect(() => {
    if (!token) {
      setStatus('no-token')
      return
    }

    // Check if user is authenticated
    const saasToken = localStorage.getItem('saas_token')
    if (!saasToken) {
      setStatus('needs-auth')
      return
    }

    acceptInvitation(token)
  }, [token])

  const acceptInvitation = async (inviteToken: string) => {
    try {
      const result = await saasApi.acceptInvitation(inviteToken)
      setStatus('success')
      setOrgName(result.organization_id || '')
      setMessage(`You've joined as ${result.role || 'member'}`)
    } catch (err: any) {
      setStatus('error')
      setMessage(err.message || 'Failed to accept invitation')
    }
  }

  if (status === 'no-token') {
    return (
      <div className="min-h-screen hexagon-bg flex items-center justify-center p-4">
        <div className="text-center max-w-md">
          <XCircle className="w-16 h-16 text-red-400 mx-auto mb-4" />
          <h1 className="text-2xl font-bold text-white mb-2">Invalid Invitation</h1>
          <p className="text-gray-400 mb-6">No invitation token was provided.</p>
          <button
            onClick={() => navigate('/login')}
            className="px-6 py-2.5 bg-cyan-500 hover:bg-cyan-400 text-white font-semibold rounded-lg transition-colors"
          >
            Go to Login
          </button>
        </div>
      </div>
    )
  }

  if (status === 'needs-auth') {
    return (
      <div className="min-h-screen hexagon-bg flex items-center justify-center p-4">
        <div className="text-center max-w-md">
          <UserPlus className="w-16 h-16 text-cyan-400 mx-auto mb-4" />
          <h1 className="text-2xl font-bold text-white mb-2">You've Been Invited!</h1>
          <p className="text-gray-400 mb-8">
            Create an account or sign in to accept your team invitation.
          </p>
          <div className="space-y-3">
            <Link
              to={`/saas/register?invitation_token=${token}`}
              className="flex items-center justify-center gap-2 w-full px-6 py-3 bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-white font-semibold rounded-lg transition-all"
            >
              <UserPlus className="w-4 h-4" />
              Create Account
            </Link>
            <Link
              to={`/login?redirect=${encodeURIComponent(`/saas/invite/accept?token=${token}`)}`}
              className="flex items-center justify-center gap-2 w-full px-6 py-3 border border-navy-500 hover:border-cyan-500/50 text-gray-300 hover:text-white font-semibold rounded-lg transition-all"
            >
              <LogIn className="w-4 h-4" />
              Already have an account? Sign in
            </Link>
          </div>
        </div>
      </div>
    )
  }

  if (status === 'loading') {
    return (
      <div className="min-h-screen hexagon-bg flex items-center justify-center">
        <div className="text-center">
          <Loader2 className="w-12 h-12 text-cyan-400 animate-spin mx-auto mb-4" />
          <p className="text-gray-400">Accepting invitation...</p>
        </div>
      </div>
    )
  }

  if (status === 'error') {
    return (
      <div className="min-h-screen hexagon-bg flex items-center justify-center p-4">
        <div className="text-center max-w-md">
          <XCircle className="w-16 h-16 text-red-400 mx-auto mb-4" />
          <h1 className="text-2xl font-bold text-white mb-2">Invitation Failed</h1>
          <p className="text-gray-400 mb-6">{message}</p>
          <button
            onClick={() => navigate('/login')}
            className="px-6 py-2.5 bg-cyan-500 hover:bg-cyan-400 text-white font-semibold rounded-lg transition-colors"
          >
            Go to Login
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen hexagon-bg flex items-center justify-center p-4">
      <div className="text-center max-w-md">
        <CheckCircle className="w-16 h-16 text-emerald-400 mx-auto mb-4" />
        <h1 className="text-2xl font-bold text-white mb-2">Welcome to the Team!</h1>
        <p className="text-gray-400 mb-6">{message}</p>
        <button
          onClick={() => navigate('/saas/dashboard')}
          className="px-6 py-2.5 bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-white font-semibold rounded-lg transition-all"
        >
          Go to Dashboard
        </button>
      </div>
    </div>
  )
}
