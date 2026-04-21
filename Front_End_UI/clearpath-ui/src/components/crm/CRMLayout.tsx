import { useLocation, useNavigate } from 'react-router-dom'
import {
  Home,
  Trophy,
  UserCircle2,
  Users,
  CalendarDays,
  BarChart3,
  Upload,
  ArrowLeft,
  RefreshCw,
} from 'lucide-react'
import { ProfileButton } from '../ProfileButton'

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
  { label: 'Calendar', path: '/calendar', icon: CalendarDays },
  { label: 'Dashboards', path: '/dashboard', icon: BarChart3 },
  { label: 'Activity', path: '/activity-insights', icon: BarChart3 },
  { label: 'Import', path: '/import', icon: Upload },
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
    <div className="min-h-screen bg-gradient-to-br from-navy-950 via-navy-900 to-navy-950 text-white">
      {/* ── Header ──────────────────────────────────────────────── */}
      {!hideNav && (
        <header className="sticky top-0 z-50 bg-navy-900/95 backdrop-blur-xl border-b border-navy-700/50 shadow-md">
          {/* Top accent line */}
          <div className="h-0.5 bg-gradient-to-r from-cyan-500 via-blue-500 to-purple-500 opacity-60" />

          <div className="px-6 py-3">
            <div className="flex items-center justify-between">
              {/* Left side */}
              <div className="flex items-center gap-4">
                {/* Logo — always visible, navigates to app home */}
                <div
                  className="relative group cursor-pointer shrink-0"
                  onClick={() => navigate('/home')}
                >
                  <div className="absolute -inset-1 bg-gradient-to-r from-cyan-500 to-blue-600 rounded-lg opacity-20 group-hover:opacity-40 blur transition duration-300" />
                  <img src="/clearpath-logo.png" alt="ClarionLabs" className="relative h-8 w-8 object-contain" />
                </div>

                {isDetailPage ? (
                  /* ── Breadcrumb mode (detail pages) ──────────── */
                  <>
                    <button
                      onClick={() => {
                        // Navigate to the second-to-last breadcrumb, or crmBase
                        const backPath =
                          breadcrumbs && breadcrumbs.length >= 2
                            ? breadcrumbs[breadcrumbs.length - 2].path
                            : crmBase
                        navigate(backPath || crmBase)
                      }}
                      className="p-1.5 rounded-lg text-gray-400 hover:text-cyan-400 hover:bg-navy-700/50 transition-colors"
                      aria-label="Go back"
                    >
                      <ArrowLeft className="w-5 h-5" />
                    </button>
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
                  </>
                ) : (
                  /* ── Nav bar mode (list/dashboard pages) ─────── */
                  <>
                    <h1 className="text-lg font-bold text-white tracking-tight">Sales Hub</h1>
                    <nav className="flex items-center gap-1 text-sm">
                      {NAV_ITEMS.map((item) => {
                        const active = isActive(item.path)
                        const Icon = item.icon
                        return (
                          <button
                            key={item.path}
                            onClick={() => navigate(crmBase + item.path)}
                            className={`px-3 py-1.5 rounded-full transition-all flex items-center gap-1.5 text-xs ${
                              active
                                ? 'text-white bg-cyan-500/20 border border-cyan-500/40 font-medium'
                                : 'text-gray-400 hover:text-white hover:bg-navy-700/40'
                            }`}
                          >
                            <Icon className="w-3.5 h-3.5" />
                            {item.label}
                          </button>
                        )
                      })}
                    </nav>
                  </>
                )}
              </div>

              {/* Right side */}
              <div className="flex items-center gap-2">
                {headerActions}
                <ProfileButton />
              </div>
            </div>
          </div>

          {/* Bottom accent line (removed — clean edge) */}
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
  )
}

export default CRMLayout
