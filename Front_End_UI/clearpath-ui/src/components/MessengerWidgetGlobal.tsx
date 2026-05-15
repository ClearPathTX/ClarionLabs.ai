import { useLocation } from 'react-router-dom'
import { authApi } from '../services/authApi'
import { MessengerWidget } from './MessengerWidget'

/** Routes where the Messenger widget should NOT render.
 *  - Public/auth pages: no user context
 *  - Full /messages and /saas/messages: the widget is redundant there
 *  - Login/register/reset flows */
const EXCLUDED_PATHS = [
  '/',
  '/login',
  '/client-login',
  '/reset-password',
  '/forgot-password',
  '/privacy',
  '/cookie-policy',
  '/saas/register',
  '/saas/login',
  '/verify-email',
  '/sso/callback',
  '/messages',
  '/saas/messages',
]

export function MessengerWidgetGlobal() {
  const location = useLocation()

  if (EXCLUDED_PATHS.includes(location.pathname)) return null
  if (!authApi.isAuthenticated()) return null
  // Client users have a stripped dashboard — no internal team messaging
  if (authApi.isClient()) return null

  return <MessengerWidget />
}
