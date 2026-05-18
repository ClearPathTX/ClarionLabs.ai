import { useLocation } from 'react-router-dom'
import { authApi } from '../services/authApi'
import { AnalystWidget } from './AnalystWidget'

/** Routes where the widget should NOT render.
 *  - Public/auth pages: nothing to ask Clarion about
 *  - Full Analyst page (and SaaS variant): the widget is redundant there
 *  - Mission Control dashboards (/home, /saas/dashboard): the dashboards
 *    have their own first-class "Ask Clarion" panel inline, so the
 *    floating slide-out would compete with it. */
const EXCLUDED_PATHS = [
  '/',
  '/pricing',
  '/login',
  '/client-login',
  '/reset-password',
  '/privacy',
  '/cookie-policy',
  '/analyst',
  '/saas/analyst',
  '/saas/register',
  '/verify-email',
  '/home',
  '/saas/dashboard',
  // Public marketing surfaces — keep the floating widget off the
  // sales pages even for authenticated demo users.
  '/product',
  '/product/analyst',
  '/product/pulse',
  '/product/synth-report',
  '/product/connected-systems',
  '/solutions',
  '/solutions/marketing-teams',
  '/solutions/admissions-teams',
  '/security',
  '/customers',
  '/company/contact',
  '/resources/changelog',
  '/resources/blog',
  '/resources/docs',
  '/legal/baa',
]

export function AnalystWidgetGlobal() {
  const location = useLocation()

  if (EXCLUDED_PATHS.includes(location.pathname)) return null
  if (!authApi.isAuthenticated()) return null
  // Client users only see a limited dashboard — no analyst widget
  if (authApi.isClient()) return null

  return <AnalystWidget />
}
