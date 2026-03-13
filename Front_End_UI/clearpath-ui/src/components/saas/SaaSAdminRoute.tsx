import { Navigate } from 'react-router-dom'
import { saasApi } from '../../services/saasApi'

interface SaaSAdminRouteProps {
  children: React.ReactNode
}

/**
 * SaaSAdminRoute - Restricts access to owner/admin roles only.
 * Must be nested inside SaaSProtectedRoute (which handles auth).
 * Non-admin users are redirected to the dashboard.
 */
export const SaaSAdminRoute = ({ children }: SaaSAdminRouteProps) => {
  const user = saasApi.getUser()
  const role = user?.role

  if (role && role !== 'owner' && role !== 'admin') {
    return <Navigate to="/saas/dashboard" replace />
  }

  return <>{children}</>
}
