import { useState, useEffect, useRef } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate } from 'react-router-dom'
import {
  User as UserIcon,
  LogOut,
  Settings,
  ChevronDown,
  HelpCircle,
  FileText,
  Moon,
  Sun,
} from 'lucide-react'
import { authApi } from '../../services/authApi'
import { saasApi, type SaaSUser } from '../../services/saasApi'
import { useTheme } from '../../context/ThemeContext'

/* ============================================================
 * ProfileDropdown — unified avatar + menu used by both the
 * internal-staff dashboard and SaaS-tenant dashboard.
 * ------------------------------------------------------------
 * `variant` selects:
 *   - which auth API to read user details from
 *   - which menu items to render (saas adds Audit Trail + Tour)
 *   - which routes Settings + Logout drive
 *
 * Styling lives in clarion-profile.css. Both light + dark mode
 * resolve through Clarion design tokens — no per-mode logic
 * inside this component.
 * ============================================================ */

export type ProfileVariant = 'staff' | 'saas'

export interface ProfileDropdownProps {
  variant: ProfileVariant
  /** SaaS-only: fired when the user picks "Take a Tour". When omitted,
   *  the menu item is hidden. */
  onStartTour?: () => void
  /** SaaS-only data-* attribute for product tour anchoring. */
  tourTarget?: boolean
}

interface DisplayUser {
  name: string
  email: string
  role?: SaaSUser['role']
}

export function ProfileDropdown({
  variant,
  onStartTour,
  tourTarget = false,
}: ProfileDropdownProps) {
  const navigate = useNavigate()
  const [isOpen, setIsOpen] = useState(false)
  const [user, setUser] = useState<DisplayUser | null>(null)
  const [dropdownPosition, setDropdownPosition] = useState({ top: 0, right: 0 })
  const buttonRef = useRef<HTMLButtonElement>(null)
  const dropdownRef = useRef<HTMLDivElement>(null)
  const { theme, setTheme } = useTheme()

  /* ── Identity load ─────────────────────────────────────────
   * Staff: synchronous read from localStorage via authApi.
   * SaaS:  cached read first (so initial paint isn't blank),
   *        then fresh fetch so role + name stay current. */
  useEffect(() => {
    if (variant === 'staff') {
      const u = authApi.getUser()
      if (u) {
        setUser({ name: u.full_name || 'User', email: u.email })
      }
      return
    }
    // SaaS variant
    const cached = saasApi.getUser()
    if (cached) {
      setUser({
        name: `${cached.first_name || ''} ${cached.last_name || ''}`.trim() || 'User',
        email: cached.email,
        role: cached.role,
      })
    }
    saasApi
      .getProfile()
      .then((fresh) => {
        setUser({
          name: `${fresh.first_name || ''} ${fresh.last_name || ''}`.trim() || 'User',
          email: fresh.email,
          role: fresh.role,
        })
      })
      .catch(() => {
        /* keep cached */
      })
  }, [variant])

  /* ── Dropdown positioning relative to the trigger ───────── */
  useEffect(() => {
    if (isOpen && buttonRef.current) {
      const rect = buttonRef.current.getBoundingClientRect()
      setDropdownPosition({
        top: rect.bottom + 8,
        right: window.innerWidth - rect.right,
      })
    }
  }, [isOpen])

  /* ── Click-outside to close ─────────────────────────────── */
  useEffect(() => {
    if (!isOpen) return
    const handleClickOutside = (event: MouseEvent) => {
      if (
        dropdownRef.current &&
        !dropdownRef.current.contains(event.target as Node) &&
        buttonRef.current &&
        !buttonRef.current.contains(event.target as Node)
      ) {
        setIsOpen(false)
      }
    }
    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [isOpen])

  if (!user) return null

  /* ── Action handlers (variant-aware) ─────────────────────── */

  const goToSettings = () => {
    setIsOpen(false)
    if (variant === 'saas') {
      navigate('/saas/settings')
      return
    }
    // Staff: respect the legacy dual-mode flag — staff users who
    // dual-belong to a tenant should land in their saas settings.
    const isSaaS = localStorage.getItem('is_saas_user') === 'true'
    navigate(isSaaS ? '/saas/settings' : '/settings')
  }

  const goToAudit = () => {
    setIsOpen(false)
    navigate('/saas/audit')
  }

  const startTour = () => {
    setIsOpen(false)
    onStartTour?.()
  }

  const logout = async () => {
    setIsOpen(false)
    if (variant === 'saas') {
      await saasApi.logout()
      navigate('/saas/login')
      return
    }
    // Staff variant: the same dual-mode flag controls which API to call.
    const isSaaS = localStorage.getItem('is_saas_user') === 'true'
    if (isSaaS) {
      await saasApi.logout()
    } else {
      authApi.logout()
    }
    localStorage.removeItem('is_saas_user')
    navigate('/login')
  }

  const isAdmin = variant === 'saas' && (user.role === 'owner' || user.role === 'admin')

  /* ── Menu (portal-mounted) ───────────────────────────────── */

  const dropdownMenu = isOpen ? (
    <div
      ref={dropdownRef}
      className="clarion-pf-menu"
      style={{
        position: 'fixed',
        top: `${dropdownPosition.top}px`,
        right: `${dropdownPosition.right}px`,
      }}
      role="menu"
    >
      <div className="clarion-pf-menu-head">
        <div className="clarion-pf-avatar" aria-hidden>
          <UserIcon size={18} />
        </div>
        <div className="clarion-pf-menu-id">
          <div className="clarion-pf-menu-name">{user.name}</div>
          <div className="clarion-pf-menu-email">{user.email}</div>
        </div>
      </div>

      <div className="clarion-pf-list">
        <button
          type="button"
          className="clarion-pf-item"
          data-tone="accent"
          onClick={goToSettings}
          role="menuitem"
        >
          <span className="clarion-pf-item-icon">
            <Settings />
          </span>
          <span>Settings</span>
        </button>

        {isAdmin && (
          <button
            type="button"
            className="clarion-pf-item"
            data-tone="ok"
            onClick={goToAudit}
            role="menuitem"
          >
            <span className="clarion-pf-item-icon">
              <FileText />
            </span>
            <span>Audit Trail</span>
          </button>
        )}

        {variant === 'saas' && onStartTour && (
          <button
            type="button"
            className="clarion-pf-item"
            data-tone="accent"
            onClick={startTour}
            role="menuitem"
          >
            <span className="clarion-pf-item-icon">
              <HelpCircle />
            </span>
            <span>Take a Tour</span>
          </button>
        )}

        {/* Theme — segmented Light/Dark control. Lives next to the
            other persistent prefs (Settings); choice persists per
            device via localStorage and is synced to the user's
            server profile when authenticated. */}
        <div className="clarion-pf-theme" role="group" aria-label="Theme">
          <span className="clarion-pf-theme-label">Theme</span>
          <div className="clarion-pf-theme-seg">
            <button
              type="button"
              className={`clarion-pf-theme-btn${theme === 'light' ? ' on' : ''}`}
              aria-pressed={theme === 'light'}
              onClick={() => setTheme('light')}
            >
              <Sun size={13} />
              <span>Light</span>
            </button>
            <button
              type="button"
              className={`clarion-pf-theme-btn${theme === 'dark' ? ' on' : ''}`}
              aria-pressed={theme === 'dark'}
              onClick={() => setTheme('dark')}
            >
              <Moon size={13} />
              <span>Dark</span>
            </button>
          </div>
        </div>

        <div className="clarion-pf-divider" role="separator" />

        <button
          type="button"
          className="clarion-pf-item"
          data-tone="crit"
          onClick={logout}
          role="menuitem"
        >
          <span className="clarion-pf-item-icon">
            <LogOut />
          </span>
          <span>Logout</span>
        </button>
      </div>
    </div>
  ) : null

  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        onClick={() => setIsOpen((v) => !v)}
        className="clarion-pf-button"
        aria-expanded={isOpen}
        aria-haspopup="menu"
        {...(tourTarget ? { 'data-tour': 'profile-button' } : {})}
      >
        <span className="clarion-pf-avatar" aria-hidden>
          <UserIcon size={18} />
        </span>
        <span className="clarion-pf-id">
          <span className="clarion-pf-name">{user.name}</span>
          <span className="clarion-pf-email">{user.email}</span>
        </span>
        <ChevronDown
          className="clarion-pf-chevron"
          data-open={isOpen ? 'true' : 'false'}
        />
      </button>

      {dropdownMenu && createPortal(dropdownMenu, document.body)}
    </>
  )
}

export default ProfileDropdown
