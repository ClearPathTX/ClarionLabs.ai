import { useMemo, useRef, useState, type ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { ClarionMark } from '../brand/ClarionMark'
import { ProfileButton } from '../ProfileButton'
import { SaaSProfileButton } from '../saas/SaaSProfileButton'
import {
  findModuleByPath,
  findSaasModuleByPath,
} from '../../config/modules'
import { Breadcrumb, type BreadcrumbItem } from './Breadcrumb'
import { ModuleSwitcher } from './ModuleSwitcher'
import { GlobalNavThemeToggle } from './GlobalNavThemeToggle'
import { FacilitySwitcher } from './FacilitySwitcher'

/* ============================================================
 * GlobalNav — the unified header that sits at the top of every
 * module page. Replaces the legacy <BackButton/> + <HomeLogo/> +
 * <ModuleHeader/> trio with a single mount.
 *
 * Layout (left → right):
 *   [ClarionMark]   Home › Module ▾ [› trailing crumbs]   ⋯   [actions] [profile]
 *
 * - ClarionMark navigates to /home (or /saas/dashboard) — the
 *   home anchor parity preserved from HomeLogo.
 * - Breadcrumb derives a 2-crumb default (Home › <currentModule>)
 *   from the URL via modules.ts. Detail pages pass `trailing` to
 *   append more crumbs (e.g. lead name).
 * - The active-module crumb carries a small chevron-down that
 *   opens ModuleSwitcher — same categorized list ModuleHeader
 *   used to render, restyled with design-system tokens.
 * - `actions` is a slot for page-specific buttons that used to
 *   sit next to the profile in the old custom <header>s (e.g.
 *   "Sync Fireflies" on Tasks).
 * - The right-side profile defaults to <ProfileButton/> (internal)
 *   or <SaaSProfileButton/> (when on /saas/* routes); pass
 *   `profileSlot` to override for a specific page.
 * ============================================================ */

export interface GlobalNavBreadcrumbCrumb {
  label: string
  path?: string
}

export interface GlobalNavProps {
  /** Override the active-module crumb. By default, derived from
   *  modules.ts using the current pathname; if no match, falls
   *  back to "Module" (visible but neutral). */
  module?: { title: string; path?: string }
  /** Crumbs appended *after* the active-module crumb. Use on
   *  detail pages — the last crumb has no `path` and renders
   *  as plain text (current page). */
  trailing?: GlobalNavBreadcrumbCrumb[]
  /** Page-specific buttons — sit between the breadcrumb and the
   *  profile slot (mirrors the spot Tasks etc. used to put their
   *  "Sync" / action buttons). */
  actions?: ReactNode
  /** Override the right-side profile slot. Default picks the
   *  variant by route prefix. */
  profileSlot?: ReactNode
  /** Hide the built-in sun/moon theme toggle. Mission Control already
   *  renders its own canonical toggle in `<McHeader/>`, so set this
   *  true on pages that mount McHeader to avoid two toggles in view. */
  hideThemeToggle?: boolean
  /** Optional extra class on the `<header>` root. */
  className?: string
}

export function GlobalNav({
  module,
  trailing,
  actions,
  profileSlot,
  hideThemeToggle = false,
  className = '',
}: GlobalNavProps) {
  const navigate = useNavigate()
  const location = useLocation()
  const [switcherOpen, setSwitcherOpen] = useState(false)

  const isSaas = location.pathname.startsWith('/saas/')
  const homePath = isSaas ? '/saas/dashboard' : '/home'

  // Auto-derive the active module crumb from the URL when not overridden.
  const derivedModule = useMemo(() => {
    if (module) return module
    const m = isSaas
      ? findSaasModuleByPath(location.pathname)
      : findModuleByPath(location.pathname)
    return m ? { title: m.title, path: m.path } : { title: 'Module' }
  }, [module, location.pathname, isSaas])

  // The crumb wrapper anchors the switcher's outside-click logic so
  // clicking the crumb again toggles instead of double-firing close+open.
  const switcherAnchorRef = useRef<HTMLDivElement | null>(null)

  // Build the crumb list: Home → Module(switcher) → ...trailing
  const crumbs = useMemo<BreadcrumbItem[]>(() => {
    const items: BreadcrumbItem[] = [
      { label: 'Home', path: homePath },
    ]

    // Active-module crumb. Whether it has trailing crumbs after it
    // controls whether it's "the current page" or just a step on the
    // path — but it always carries the switcher caret.
    items.push({
      label: derivedModule.title,
      caret: true,
      caretExpanded: switcherOpen,
      onCaretClick: () => setSwitcherOpen((v) => !v),
    })

    if (trailing && trailing.length > 0) {
      for (const c of trailing) items.push({ label: c.label, path: c.path })
    }

    return items
  }, [homePath, derivedModule.title, switcherOpen, trailing])

  // Default profile slot picks the right variant by route prefix.
  const resolvedProfile = profileSlot ?? (isSaas ? <SaaSProfileButton /> : <ProfileButton />)

  return (
    <header className={`global-nav ${className}`.trim()}>
      <div className="global-nav-inner">
        {/* Home anchor */}
        <button
          type="button"
          className="global-nav-home"
          onClick={() => navigate(homePath)}
          aria-label="Go to home"
          title="Home"
        >
          <ClarionMark size={36} ink="var(--ink)" />
        </button>

        {/* Breadcrumb + switcher (anchored together for outside-click) */}
        <div ref={switcherAnchorRef} className="global-nav-trail">
          <Breadcrumb items={crumbs} />
          <ModuleSwitcher
            open={switcherOpen}
            onClose={() => setSwitcherOpen(false)}
            anchorRef={switcherAnchorRef}
          />
        </div>

        <div className="global-nav-spacer" aria-hidden />

        {/* Page-specific actions slot */}
        {actions && <div className="global-nav-actions">{actions}</div>}

        {/* Theme toggle — sun/moon. Available on every page that mounts
            GlobalNav so the user can flip the theme from anywhere. */}
        {!hideThemeToggle && <GlobalNavThemeToggle />}

        {/* Facility switcher (Epic 12 Phase 2.8) — self-hides for
            single-facility orgs so most users never see it. */}
        <FacilitySwitcher />

        {/* Profile (right-aligned) */}
        <div className="global-nav-profile">{resolvedProfile}</div>
      </div>
    </header>
  )
}

export default GlobalNav
