import { useEffect } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { Eye, Users } from 'lucide-react'
import { saasApi } from '../../services/saasApi'
import { DemoModeBanner } from './DemoModeBanner'

// Biller (external billing-company staff) is locked to the biller portal
// and their own profile (needed for logout). Everything else — including
// /saas/messages — snaps back to /saas/biller/queue.
const BILLER_ALLOWED_PREFIXES = [
  '/saas/biller',
  '/saas/settings/profile',
]

/* HelpWidget mounts globally via App.tsx (HelpWidgetGlobal) and gates
 * itself to the dashboard route(s) only — keeps it from getting in the
 * way on inner pages. Don't re-mount it here. */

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
        // Clear the legacy 'token' key — older builds wrote it and any
        // surviving value would override saas_token in multipart endpoints.
        localStorage.removeItem('token')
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
            role: user.role || 'member'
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

  const user = saasApi.getUser()
  // PR 3 RBAC refactor: prefer org-membership role (the new canonical axis);
  // fall back to legacy `user.role` so pre-PR-1 sessions still route correctly
  // until they re-fetch /saas/profile.
  const effectiveRole = user?.membership?.role ?? user?.role
  const isViewer = effectiveRole === 'viewer'
  const isRep = effectiveRole === 'rep'
  const isBiller = effectiveRole === 'biller'

  // Biller role: locked to the biller portal + messenger + profile.
  // Any other SaaS path snaps back to /saas/biller/queue.
  if (isBiller) {
    const path = location.pathname
    const isAllowed = BILLER_ALLOWED_PREFIXES.some(
      (prefix) => path === prefix || path.startsWith(prefix + '/')
    )
    if (!isAllowed) {
      return <Navigate to="/saas/biller/queue" replace />
    }
  }

  // Rep role: restrict navigation to CRM, B.E.N., and Messages only
  if (isRep) {
    const path = location.pathname
    const repAllowedPrefixes = [
      '/saas/crm', '/saas/dashboard',
      '/saas/settings', '/saas/profile',
      '/saas/ben', '/saas/messages',
      '/saas/invite',
    ]
    const isAllowed = repAllowedPrefixes.some(
      (prefix) => path === prefix || path.startsWith(prefix + '/')
    )
    if (!isAllowed) {
      return <Navigate to="/saas/crm" replace />
    }
  }

  return (
    <>
      <DemoModeBanner />
      {isViewer && (
        <div className="sticky top-0 z-40 flex items-center justify-center gap-2 bg-amber-500/10 border-b border-amber-500/30 px-4 py-1.5 text-amber-400 text-xs font-medium">
          <Eye className="w-3.5 h-3.5" />
          View-only mode — contact your admin for write access
        </div>
      )}
      {isRep && (
        <div className="sticky top-0 z-40 flex items-center justify-center gap-2 bg-blue-500/10 border-b border-blue-500/30 px-4 py-1.5 text-blue-400 text-xs font-medium">
          <Users className="w-3.5 h-3.5" />
          Rep access — CRM, B.E.N., and Messages
        </div>
      )}
      {children}
    </>
  )
}
