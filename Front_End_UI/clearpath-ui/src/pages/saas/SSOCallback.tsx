import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { saasApi } from '../../services/saasApi'

/**
 * SSO Callback Page
 *
 * Receives JWT tokens from the URL fragment after IdP redirect.
 * Stores tokens in localStorage and redirects to dashboard.
 *
 * URL format: /sso/callback#token=...&refresh=...&user_id=...
 */
export const SSOCallback = () => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const processCallback = async () => {
      try {
        // Parse tokens from URL fragment (hash)
        const hash = window.location.hash.substring(1) // Remove '#'
        const params = new URLSearchParams(hash)
        const token = params.get('token')
        const refresh = params.get('refresh')
        const userId = params.get('user_id')

        if (!token) {
          // Check for error in query params
          const ssoError = searchParams.get('sso_error')
          if (ssoError) {
            setError(ssoError)
            return
          }
          setError('Missing authentication token')
          return
        }

        // Store auth data (same pattern as regular login)
        localStorage.setItem('saas_token', token)
        if (refresh) {
          localStorage.setItem('saas_refresh_token', refresh)
        }
        localStorage.setItem('is_saas_user', 'true')

        // Fetch user profile to populate saas_user
        try {
          const profile = await saasApi.getProfile()
          localStorage.setItem('saas_user', JSON.stringify(profile))
        } catch {
          // Profile fetch failed — clean up partial auth state and show error
          localStorage.removeItem('saas_token')
          localStorage.removeItem('saas_refresh_token')
          localStorage.removeItem('is_saas_user')
          setError('SSO login succeeded but failed to load your profile. Please try again.')
          return
        }

        // Clean up the URL fragment (security: don't leave tokens in URL)
        window.history.replaceState(null, '', '/sso/callback')

        // Navigate to dashboard
        navigate('/saas/dashboard', { replace: true })
      } catch (err) {
        setError(err instanceof Error ? err.message : 'SSO login failed')
      }
    }

    processCallback()
  }, [navigate, searchParams])

  if (error) {
    return (
      <div className="min-h-screen flex items-center justify-center px-4 hexagon-bg">
        <div className="w-full max-w-md text-center">
          <div className="bg-surface border border-red-500/30 rounded-xl p-8">
            <h2 className="text-xl font-bold text-red-400 mb-3">SSO Login Failed</h2>
            <p className="text-gray-400 text-sm mb-6">{error}</p>
            <button
              onClick={() => navigate('/login', { replace: true })}
              className="px-6 py-2.5 bg-primary-600 hover:bg-primary-500 text-white rounded-lg transition-colors text-sm font-medium"
            >
              Back to Login
            </button>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen flex items-center justify-center px-4 hexagon-bg">
      <div className="text-center">
        <div className="w-12 h-12 border-4 border-cyan-500 border-t-transparent rounded-full animate-spin mx-auto mb-4" />
        <p className="text-gray-400 text-sm">Completing SSO login...</p>
      </div>
    </div>
  )
}