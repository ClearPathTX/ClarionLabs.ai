import { useLocation, useNavigate } from 'react-router-dom'
import {
  Home,
  Trophy,
  UserCircle2,
  Users,
  CalendarDays,
  BarChart3,
  Upload,
  RefreshCw,
  Settings,
  FileBarChart,
  ClipboardCheck,
} from 'lucide-react'
import { ProfileButton } from '../ProfileButton'
import { BackButton } from '../navigation/BackButton'
import { HomeLogo } from '../navigation/HomeLogo'
import { ModuleHeader } from '../navigation/ModuleHeader'
import { CRMProvider } from '../../contexts/CRMContext'

/* ── helpers ─────────────────────────────────────────────────────── */

const isSaaS = () => localStorage.getItem('is_saas_user') === 'true'
export const getCrmBase = () => (isSaaS() ? '/saas/crm' : '/crm')

/* ── nav definition ──────────────────────────────────────────────── */

interface NavItem {
  label: string
  path: string // relative to crmBase, e.g. '' for home, '/opportunities'
  icon: React.ComponentType<{ className?: string }>
}

const NAV_ITEMS: NavItem[] = [
  { label: 'Home', path: '', icon: Home },
  { label: 'Opportunities', path: '/opportunities', icon: Trophy },
  { label: 'My Opportunities', path: '/my-opportunities', icon: UserCircle2 },
  { label: 'Contacts', path: '/contacts', icon: Users },
  { label: 'VOB Queue', path: '/vob-dashboard', icon: ClipboardCheck },
  { label: 'Calendar', path: '/calendar', icon: CalendarDays },
  { label: 'Dashboards', path: '/dashboard', icon: BarChart3 },
  { label: 'Reports', path: '/reports', icon: FileBarChart },
  { label: 'Activity', path: '/activity-insights', icon: BarChart3 },
  { label: 'Import', path: '/import', icon: Upload },
  { label: 'Settings', path: '/settings', icon: Settings },
]

/* ── breadcrumb type ─────────────────────────────────────────────── */

export interface Breadcrumb {
  label: string
  path?: string // omit for current (last) crumb
}

/* ── loading state ───────────────────────────────────────────────── */

export const CRMLoadingState = ({ message = 'Loading...' }: { message?: string }) => (
  <div className="min-h-screen bg-gradient-to-br from-navy-950 via-navy-900 to-navy-950 flex items-center justify-center">
    <div className="text-center">
      <RefreshCw className="w-8 h-8 text-cyan-400 mx-auto mb-3 animate-spin" />
      <p className="text-cyan-400 text-sm">{message}</p>
    </div>
  </div>
)

/* ── layout props ────────────────────────────────────────────────── */

interface CRMLayoutProps {
  children: React.ReactNode
  /** Current page title shown in the header */
  title?: string
  /** Optional subtitle under the title */
  subtitle?: string
  /** Breadcrumbs for detail/sub-pages. When provided, the nav bar is
   *  replaced with a breadcrumb trail + back arrow. */
  breadcrumbs?: Breadcrumb[]
  /** Extra elements rendered on the right side of the header (buttons, filters, etc.) */
  headerActions?: React.ReactNode
  /** If true, shows full-screen loading state instead of children */
  loading?: boolean
  /** Loading message text */
  loadingMessage?: string
  /** Max-width wrapper class. Defaults to none (full width). */
  maxWidth?: string
  /** When true, hides the nav bar entirely (for modals / full-screen detail views) */
  hideNav?: boolean
}

/* ── component ───────────────────────────────────────────────────── */

export const CRMLayout = ({
  children,
  title,
  subtitle,
  breadcrumbs,
  headerActions,
  loading = false,
  loadingMessage,
  maxWidth,
  hideNav = false,
}: CRMLayoutProps) => {
  const navigate = useNavigate()
  const location = useLocation()
  const crmBase = getCrmBase()

  if (loading) {
    return <CRMLoadingState message={loadingMessage} />
  }

  const isActive = (navPath: string) => {
    const fullPath = crmBase + navPath
    if (navPath === '') {
      // Home — exact match only
      return location.pathname === crmBase || location.pathname === crmBase + '/'
    }
    return location.pathname.startsWith(fullPath)
  }

  const isDetailPage = !!breadcrumbs

  return (
    <CRMProvider>
    <div className="min-h-screen bg-gradient-to-br from-navy-950 via-navy-900 to-navy-950 text-white">
      {/* ── Header ──────────────────────────────────────────────── */}
      {!hideNav && (
        <header className="sticky top-0 z-50 bg-navy-900/95 backdrop-blur-xl border-b border-navy-700/50 shadow-md">
          {/* Top accent line */}
          <div className="h-0.5 bg-gradient-to-r from-cyan-500 via-blue-500 to-purple-500 opacity-60" />

          {/* Row 1: Branding + Actions */}
          <div className="px-6 py-2">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-3">
                <BackButton fallback={crmBase} />
                <HomeLogo />
                {isDetailPage ? (
                  <nav className="flex items-center gap-1.5 text-sm">
                    {breadcrumbs!.map((crumb, i) => {
                      const isLast = i === breadcrumbs!.length - 1
                      return (
                        <span key={i} className="flex items-center gap-1.5">
                          {i > 0 && <span className="text-gray-600">/</span>}
                          {isLast ? (
                            <span className="text-white font-medium">{crumb.label}</span>
                          ) : (
                            <button
                              onClick={() => crumb.path && navigate(crumb.path)}
                              className="text-gray-400 hover:text-cyan-400 transition-colors"
                            >
                              {crumb.label}
                            </button>
                          )}
                        </span>
                      )
                    })}
                  </nav>
                ) : (
                  <ModuleHeader title="Sales Hub" size="sm" showIcon={false} />
                )}
              </div>

              <div className="flex items-center gap-2">
                {headerActions}
                <ProfileButton />
              </div>
            </div>
          </div>

          {/* Row 2: Nav tabs (list/dashboard pages only) */}
          {!isDetailPage && (
            <div className="px-6 overflow-x-auto scrollbar-hide">
              <nav className="flex items-center gap-0.5 pb-0 -mb-px">
                {NAV_ITEMS.map((item) => {
                  const active = isActive(item.path)
                  const Icon = item.icon
                  return (
                    <button
                      key={item.path}
                      onClick={() => navigate(crmBase + item.path)}
                      className={`relative px-3 py-2 text-xs font-medium whitespace-nowrap transition-colors flex items-center gap-1.5 ${
                        active
                          ? 'text-cyan-400'
                          : 'text-gray-400 hover:text-white'
                      }`}
                    >
                      <Icon className="w-3.5 h-3.5" />
                      {item.label}
                      {active && (
                        <span className="absolute bottom-0 left-2 right-2 h-0.5 bg-cyan-400 rounded-full" />
                      )}
                    </button>
                  )
                })}
              </nav>
            </div>
          )}
        </header>
      )}

      {/* ── Page title bar (optional — shown when title is provided) ── */}
      {title && !isDetailPage && (
        <div className="px-6 pt-6 pb-2">
          <div className="flex items-center gap-3">
            <div className="w-1 h-6 rounded-sm bg-cyan-500" />
            <div>
              <h2 className="text-xl font-bold text-white tracking-tight">
                {title}
              </h2>
              {subtitle && (
                <p className="text-xs text-cyan-500/70 font-medium mt-0.5">{subtitle}</p>
              )}
            </div>
          </div>
        </div>
      )}

      {/* ── Content ─────────────────────────────────────────────── */}
      <main className={maxWidth ? `${maxWidth} mx-auto` : ''}>
        {children}
      </main>
    </div>
    </CRMProvider>
  )
}

export default CRMLayout
