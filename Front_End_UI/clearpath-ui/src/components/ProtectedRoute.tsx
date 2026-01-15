import { Navigate, useLocation } from 'react-router-dom'
import { authApi } from '../services/authApi'

interface ProtectedRouteProps {
  children: React.ReactNode
}

/**
 * ProtectedRoute - Ensures user is authenticated before rendering children.
 * Redirects to login page if not authenticated.
 * Preserves the attempted URL so user can be redirected back after login.
 */
export const ProtectedRoute = ({ children }: ProtectedRouteProps) => {
  const location = useLocation()

  if (!authApi.isAuthenticated()) {
    // Redirect to login, preserving the attempted URL
    return <Navigate to="/login" state={{ from: location.pathname }} replace />
  }

  return <>{children}</>
}
