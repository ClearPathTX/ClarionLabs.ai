import { useLocation } from 'react-router-dom'
import { authApi } from '../services/authApi'
import { BENWidget } from './BENWidget'

/** Routes where the B.E.N. widget should NOT render.
 *  - Public/auth pages: no user context
 *  - Full B.E.N. page: the widget is redundant there
 *  - Mission Control dashboards: keep the UI clean */
const EXCLUDED_PATHS = [
  '/',
  '/login',
  '/client-login',
  '/reset-password',
  '/privacy',
  '/cookie-policy',
  '/saas/register',
  '/verify-email',
  '/ben',
  '/saas/ben',
  '/home',
  '/saas/dashboard',
]

export function BENWidgetGlobal() {
  const location = useLocation()

  if (EXCLUDED_PATHS.includes(location.pathname)) return null
  if (!authApi.isAuthenticated()) return null
  if (authApi.isClient()) return null

  return <BENWidget />
}
