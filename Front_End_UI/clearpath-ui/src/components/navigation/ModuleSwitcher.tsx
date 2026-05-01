import { useEffect, useMemo, useRef } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import {
  findModuleByPath,
  findSaasModuleByPath,
  getSaasVisibleCategories,
  getVisibleCategories,
} from '../../config/modules'

/* ============================================================
 * ModuleSwitcher — categorized dropdown of every reachable module.
 * ------------------------------------------------------------
 * Mounted next to the active-module breadcrumb crumb. Reads from
 * the same `getVisibleCategories()` / `getSaasVisibleCategories()`
 * helpers the previous ModuleHeader used, so role-based filtering
 * (admin / rep / media-generator) is unchanged.
 *
 * Visual style follows the design-system tokens (var(--surface-2),
 * var(--hairline), JetBrains Mono category eyebrows, var(--accent)
 * for the active module) — the dropdown sits next to Mission
 * Control chrome without a visual seam, and light + dark are
 * automatic via CSS vars.
 *
 * The caller controls open/closed state so the breadcrumb's
 * aria-expanded attribute can stay in sync.
 * ============================================================ */

export interface ModuleSwitcherProps {
  open: boolean
  onClose: () => void
  /** Anchor element for outside-click detection. The dropdown only
   *  closes on clicks *outside* this element AND outside the
   *  dropdown panel itself. Caller passes the breadcrumb crumb's
   *  ref so clicking it again is treated as toggle, not close. */
  anchorRef?: React.RefObject<HTMLElement | null>
}

export function ModuleSwitcher({ open, onClose, anchorRef }: ModuleSwitcherProps) {
  const navigate = useNavigate()
  const location = useLocation()
  const panelRef = useRef<HTMLDivElement | null>(null)

  const isSaas = location.pathname.startsWith('/saas/')

  const visibleCategories = useMemo(
    () => (isSaas ? getSaasVisibleCategories() : getVisibleCategories()),
    [isSaas, location.pathname]
  )
  const currentModule = useMemo(
    () =>
      isSaas
        ? findSaasModuleByPath(location.pathname)
        : findModuleByPath(location.pathname),
    [isSaas, location.pathname]
  )

  // Close on route change — the user navigated, panel should fold.
  useEffect(() => {
    if (open) onClose()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.pathname])

  // Outside-click + Escape close.
  useEffect(() => {
    if (!open) return
    const handleClick = (e: MouseEvent) => {
      const target = e.target as Node
      if (panelRef.current?.contains(target)) return
      if (anchorRef?.current?.contains(target)) return
      onClose()
    }
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('mousedown', handleClick)
    document.addEventListener('keydown', handleKey)
    return () => {
      document.removeEventListener('mousedown', handleClick)
      document.removeEventListener('keydown', handleKey)
    }
  }, [open, onClose, anchorRef])

  if (!open) return null

  return (
    <div
      ref={panelRef}
      role="menu"
      aria-label="Switch module"
      className="global-switcher-panel"
    >
      {Object.entries(visibleCategories).map(([key, category]) => (
        <div key={key} className="global-switcher-category">
          <div className="global-switcher-eyebrow">{category.label}</div>
          {category.modules.map((module) => {
            const Icon = module.icon
            const isActive = currentModule?.id === module.id
            return (
              <button
                key={module.id}
                type="button"
                role="menuitem"
                onClick={() => {
                  navigate(module.path)
                  onClose()
                }}
                className={`global-switcher-item${isActive ? ' is-active' : ''}`}
                aria-current={isActive ? 'page' : undefined}
              >
                <Icon className="global-switcher-item-icon" aria-hidden />
                <span className="global-switcher-item-text">
                  <span className="global-switcher-item-title">{module.title}</span>
                  <span className="global-switcher-item-desc">{module.description}</span>
                </span>
              </button>
            )
          })}
        </div>
      ))}
    </div>
  )
}

export default ModuleSwitcher
