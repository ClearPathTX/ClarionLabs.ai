import { NavLink, useLocation } from 'react-router-dom'
import { ClipboardCheck } from 'lucide-react'
import { SaaSProfileButton } from '../SaaSProfileButton'
import { GlobalNavThemeToggle } from '../../navigation/GlobalNavThemeToggle'
import { saasApi } from '../../../services/saasApi'

const NAV = [
  { label: 'VOB Queue', to: '/saas/biller/queue', icon: ClipboardCheck },
] as const

/**
 * Sticky top header for the biller portal. Minimal nav (queue only),
 * theme toggle, profile dropdown, and an org-context line so multi-org
 * billers can see which facility they're working on behalf of. Styling
 * uses design-token classes (--canvas/--ink/--line) so the surface flips
 * cleanly between light and dark mode.
 */
export const BillerHeader = () => {
  const location = useLocation()
  const user = saasApi.getUser()
  const orgName = user?.company_name || 'your facility'

  const isActive = (to: string) =>
    location.pathname === to || location.pathname.startsWith(to + '/')

  return (
    <header className="sticky top-0 z-40 border-b border-(--line) bg-(--canvas)/95 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-7xl items-center justify-between px-4">
        <div className="flex items-center gap-6">
          <div className="flex items-center gap-2">
            <span className="text-base font-semibold text-(--ink)">Clarion</span>
            <span className="rounded bg-teal-500/15 px-2 py-0.5 text-xs font-medium uppercase tracking-wider text-teal-500 dark:text-teal-300">
              Biller Portal
            </span>
          </div>
          <nav className="flex items-center gap-1">
            {NAV.map(({ label, to, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                className={`flex items-center gap-2 rounded-md px-3 py-1.5 text-sm font-medium transition ${
                  isActive(to)
                    ? 'bg-teal-500/10 text-teal-500 dark:text-teal-300'
                    : 'text-(--ink-soft) hover:bg-(--ink)/5 hover:text-(--ink)'
                }`}
              >
                <Icon className="h-4 w-4" />
                {label}
              </NavLink>
            ))}
          </nav>
        </div>
        <div className="flex items-center gap-3">
          <GlobalNavThemeToggle />
          <SaaSProfileButton />
        </div>
      </div>
      <div className="border-t border-(--line)/50 bg-(--canvas)/40 px-4 py-1.5">
        <div className="mx-auto max-w-7xl text-xs text-(--ink-mute)">
          Working on behalf of <span className="text-(--ink-soft)">{orgName}</span>
        </div>
      </div>
    </header>
  )
}
