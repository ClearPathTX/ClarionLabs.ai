import { Navigate, useLocation } from 'react-router-dom'
import { authApi } from '../services/authApi'

interface ProtectedRouteProps {
  children: React.ReactNode
}

/**
 * Decode JWT token to check its type
 * SaaS tokens have type: "saas_access" in the payload
 */
function isSaaSToken(token: string): boolean {
  try {
    // JWT format: header.payload.signature
    const parts = token.split('.')
    if (parts.length !== 3) return false

    // Decode the payload (middle part)
    const payload = JSON.parse(atob(parts[1]))

    // SaaS tokens have type: "saas_access"
    return payload.type === 'saas_access'
  } catch {
    return false
  }
}

/**
 * Check if a JWT token has expired by decoding the exp claim.
 * Returns true if expired or unparseable.
 */
function isTokenExpired(token: string): boolean {
  try {
    const parts = token.split('.')
    if (parts.length !== 3) return true
    const payload = JSON.parse(atob(parts[1]))
    return payload.exp ? payload.exp * 1000 < Date.now() : false
  } catch {
    return true
  }
}

/**
 * ProtectedRoute - Ensures user is authenticated before rendering children.
 * Redirects to login page if not authenticated.
 * Preserves the attempted URL so user can be redirected back after login.
 *
 * IMPORTANT: SaaS users should not access internal routes - redirect to /saas/dashboard
 */
export const ProtectedRoute = ({ children }: ProtectedRouteProps) => {
  const location = useLocation()

  // Check if there's a token at all
  const token = localStorage.getItem('auth_token')

  // If token exists, check if it's a SaaS token (which shouldn't access internal routes)
  if (token && isSaaSToken(token)) {
    // This is a SaaS token - user should not access internal routes
    return <Navigate to="/saas/dashboard" replace />
  }

  // Also fall back to the cached user record (handles sessions where the
  // token check above didn't trip — e.g. SSO-issued tokens without the
  // SaaS-token claim shape).
  if (authApi.isSaaS()) {
    return <Navigate to="/saas/dashboard" replace />
  }

  // Check if token is expired — clear auth and redirect to login
  if (token && isTokenExpired(token)) {
    authApi.logout()
    return <Navigate to="/login" state={{ from: location.pathname }} replace />
  }

  if (!authApi.isAuthenticated()) {
    // Redirect to login, preserving the attempted URL
    return <Navigate to="/login" state={{ from: location.pathname }} replace />
  }

  return <>{children}</>
}
