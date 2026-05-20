import { useEffect } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import {
  Home,
  Trophy,
  UserCircle2,
  Users,
  CalendarDays,
  BarChart3,
  RefreshCw,
  Settings,
  FileBarChart,
  ClipboardCheck,
  Building2,
} from 'lucide-react'
import { GlobalNav } from '../navigation/GlobalNav'
import { CRMProvider, useCRM } from '../../contexts/CRMContext'
import { authApi } from '../../services/authApi'
import { useCurrentFacility } from '../../context/FacilityContext'

/* ── helpers ─────────────────────────────────────────────────────── */

export const getCrmBase = () => (authApi.isSaaS() ? '/saas/crm' : '/crm')

/* ── nav definition ──────────────────────────────────────────────── */

interface NavItem {
  label: string
  path: string // relative to crmBase, e.g. '' for home, '/opportunities'
  icon: React.ComponentType<{ className?: string }>
  billerVisible?: boolean // if true, shown to biller role users
}

const NAV_ITEMS: NavItem[] = [
  { label: 'Home', path: '', icon: Home },
  { label: 'Prospects', path: '/prospects', icon: Trophy },
  { label: 'My Prospects', path: '/my-prospects', icon: UserCircle2 },
  { label: 'Contacts', path: '/contacts', icon: Users },
  { label: 'VOB Queue', path: '/vob-dashboard', icon: ClipboardCheck, billerVisible: true },
  { label: 'Calendar', path: '/calendar', icon: CalendarDays },
  { label: 'Dashboards', path: '/google-ads-dashboard', icon: BarChart3 },
  { label: 'Reports', path: '/reports', icon: FileBarChart },
  { label: 'Activity', path: '/activity-insights', icon: BarChart3 },
  { label: 'Settings', path: '/settings', icon: Settings },
]

/* ── breadcrumb type ─────────────────────────────────────────────── */

export interface Breadcrumb {
  label: string
  path?: string // omit for current (last) crumb
}

/* ── loading state ───────────────────────────────────────────────── */

export const CRMLoadingState = ({ message = 'Loading...' }: { message?: string }) => (
  <div className="min-h-screen bg-(--canvas) flex items-center justify-center">
    <div className="text-center">
      <RefreshCw className="w-8 h-8 text-(--accent) mx-auto mb-3 animate-spin" />
      <p className="text-(--accent) text-sm">{message}</p>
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

/* ── Inner layout (rendered inside CRMProvider so useCRM() works) ── */

const CRMLayoutInner = ({
  children,
  title,
  subtitle,
  breadcrumbs,
  headerActions,
  maxWidth,
  hideNav = false,
}: Omit<CRMLayoutProps, 'loading' | 'loadingMessage'>) => {
  const navigate = useNavigate()
  const location = useLocation()
  const crmBase = getCrmBase()
  const { orgCrmConfig } = useCRM()
  // Facility scope indicator (Epic 12 Phase 3.7). Shown in the page-title
  // row when a title is set so each CRM screen displays the active facility
  // — falls back to "All Facilities" when the org admin uses the sentinel.
  const { currentFacility, isOrgAdmin, isLoaded: facilityLoaded } = useCurrentFacility()

  const isBiller = orgCrmConfig.user_role === 'biller'

  // SPA guard: billers should only ever land on the VOB dashboard inside CRM.
  // Backend already 403s other CRM routes, but the page renders briefly first.
  // Redirect once the role is known (no-op until config loads).
  useEffect(() => {
    if (!isBiller) return
    const vobPath = crmBase + '/vob-dashboard'
    if (!location.pathname.startsWith(vobPath)) {
      navigate(vobPath, { replace: true })
    }
  }, [isBiller, crmBase, location.pathname, navigate])

  // Billers only see tabs marked billerVisible (VOB Queue). All other roles
  // get the full nav. Prospects is the inbox for Meta lead-form + CTM inbound
  // leads and is always visible — orgs that skip the prospect stage in their
  // pipeline still need a place to triage new records.
  const visibleNavItems = isBiller ? NAV_ITEMS.filter((i) => i.billerVisible) : NAV_ITEMS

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
    <div className="min-h-screen bg-(--canvas) text-(--ink)">
      {/* ── Header ──────────────────────────────────────────────── */}
      {!hideNav && (
        <>
          <GlobalNav
            module={{ title: 'CRM', path: crmBase }}
            trailing={breadcrumbs}
            actions={headerActions}
          />

          {/* Row 2: Nav tabs (always visible) */}
          <div className="sticky top-14 z-40 bg-(--surface) border-b border-(--hairline) px-6 overflow-x-auto scrollbar-hide">
              <nav className="flex items-center gap-0.5 pb-0 -mb-px">
                {visibleNavItems.map((item) => {
                  const active = isActive(item.path)
                  const Icon = item.icon
                  return (
                    <button
                      key={item.path}
                      onClick={() => navigate(crmBase + item.path)}
                      className={`relative px-3 py-2 text-xs font-medium whitespace-nowrap transition-colors flex items-center gap-1.5 ${
                        active
                          ? 'text-(--accent)'
                          : 'text-(--ink-soft) hover:text-(--ink)'
                      }`}
                    >
                      <Icon className="w-3.5 h-3.5" />
                      {item.label}
                      {active && (
                        <span className="absolute bottom-0 left-2 right-2 h-0.5 bg-(--accent) rounded-full" />
                      )}
                    </button>
                  )
                })}
              </nav>
            </div>
        </>
      )}

      {/* ── Page title bar (optional — shown when title is provided) ── */}
      {title && !isDetailPage && (
        <div className="px-6 pt-6 pb-2">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="w-1 h-6 rounded-sm bg-(--accent)" />
              <div>
                <h2 className="text-xl font-bold text-(--ink) tracking-tight">
                  {title}
                </h2>
                {subtitle && (
                  <p className="text-xs text-(--accent)/70 font-medium mt-0.5">{subtitle}</p>
                )}
              </div>
            </div>
            {/* Facility scope indicator (Epic 12 Phase 3.7) */}
            {facilityLoaded && (
              <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-(--surface) border border-(--hairline) text-xs text-(--ink-soft)">
                <Building2 className="w-3.5 h-3.5 text-(--accent)" />
                <span className="font-medium text-(--ink)">
                  {currentFacility?.name ?? (isOrgAdmin ? 'All Facilities' : 'No Facility')}
                </span>
              </div>
            )}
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

/* ── Public component (wraps in CRMProvider) ────────────────────── */

export const CRMLayout = ({
  loading = false,
  loadingMessage,
  ...rest
}: CRMLayoutProps) => {
  if (loading) {
    return <CRMLoadingState message={loadingMessage} />
  }

  return (
    <CRMProvider>
      <CRMLayoutInner {...rest} />
    </CRMProvider>
  )
}

export default CRMLayout
