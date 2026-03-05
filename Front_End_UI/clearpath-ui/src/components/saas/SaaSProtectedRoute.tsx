import { useEffect, Suspense, lazy } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { saasApi } from '../../services/saasApi'
import { DemoModeBanner } from './DemoModeBanner'

const HelpWidget = lazy(() => import('./HelpWidget').then(m => ({ default: m.HelpWidget })))

interface SaaSProtectedRouteProps {
  children: React.ReactNode
}

/**
 * SaaSProtectedRoute - Ensures SaaS user is authenticated before rendering children.
 * Redirects to SaaS login page if not authenticated.
 * Preserves the attempted URL so user can be redirected back after login.
 *
 * Also bridges auth by copying saas_token to auth_token so existing components
 * (Analyst, Dashboard, etc.) can work with their current auth logic.
 */
export const SaaSProtectedRoute = ({ children }: SaaSProtectedRouteProps) => {
  const location = useLocation()
  const isAuthenticated = saasApi.isAuthenticated()

  // Bridge: Copy saas_token to auth_token so existing components work
  // Also set a marker so ProtectedRoute knows this is a SaaS user
  useEffect(() => {
    if (isAuthenticated) {
      const saasToken = localStorage.getItem('saas_token')
      if (saasToken) {
        localStorage.setItem('auth_token', saasToken)
        // Mark this as a SaaS user so internal routes redirect properly
        localStorage.setItem('is_saas_user', 'true')
      }

      // Also bridge user data if available
      const saasUser = localStorage.getItem('saas_user')
      if (saasUser) {
        try {
          const user = JSON.parse(saasUser)
          // Map SaaS user format to auth user format
          const authUser = {
            id: user.user_id,
            email: user.email,
            full_name: `${user.first_name || ''} ${user.last_name || ''}`.trim(),
            is_active: true,
            role: 'admin' // SaaS users get admin-level access to their data
          }
          localStorage.setItem('auth_user', JSON.stringify(authUser))
        } catch (e) {
          console.error('Failed to bridge user data:', e)
        }
      }
    }
  }, [isAuthenticated])

  if (!isAuthenticated) {
    // Redirect to SaaS login, preserving the attempted URL
    return <Navigate to="/saas/login" state={{ from: location.pathname }} replace />
  }

  return (
    <>
      <DemoModeBanner />
      {children}
      <Suspense fallback={null}>
        <HelpWidget />
      </Suspense>
    </>
  )
}
