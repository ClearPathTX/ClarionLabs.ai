import { useLocation } from 'react-router-dom'
import { authApi } from '../services/authApi'
import { saasApi } from '../services/saasApi'
import { AppTopBar } from './AppTopBar'

const EXCLUDED_PATHS = [
  '/',
  '/login',
  '/client-login',
  '/reset-password',
  '/privacy',
  '/cookie-policy',
  '/verify-email',
  '/saas/register',
  '/saas/invite/accept',
  '/saas/login',
  '/home',
  '/saas/dashboard',
]

export function AppTopBarGlobal() {
  const location = useLocation()
  const pathname = location.pathname

  if (EXCLUDED_PATHS.includes(pathname)) return null

  const isSaasRoute = pathname.startsWith('/saas/')
  if (isSaasRoute) {
    if (!saasApi.isAuthenticated()) return null
  } else {
    if (!authApi.isAuthenticated()) return null
    if (authApi.isClient()) return null
  }

  return <AppTopBar />
}
