import React, { useEffect, useRef, useState } from 'react'
import { AuthLockup } from '../auth/AuthLockup'
import { McIcon } from './McIcon'
import { useTheme } from '../../context/ThemeContext'

/* ============================================================
 * McHeader — Mission Control top bar
 * ------------------------------------------------------------
 * Ports Header() from mission-control/mc-app.jsx.
 *
 * Theme toggle is wired to ThemeContext. Light mode is unlocked
 * for the dashboard surface only — inner pages still hardcode
 * navy-* colors (Epic 12 follow-up).
 *
 * Team tab renders with title="Coming soon".
 *
 * Notification + profile slots are passed in by the caller so
 * the existing NotificationBell / ProfileButton components
 * can be reused unchanged.
 *
 * Tablet/phone nav (≤980px): the desktop pill of tabs is hidden
 * via CSS and a hamburger button takes its place. The hamburger
 * opens a popover sheet with the same three tabs as a vertical
 * stack. Click-outside + Escape close the sheet, mirroring the
 * pattern in ProfileDropdown. The popover anchors to the toggle
 * via the relatively-positioned `.mc-nav` wrapper, which lives in
 * the same auto middle column as the tabs pill.
 * ============================================================ */

export type McHeaderTab = 'command' | 'pulse' | 'synth'

export interface McHeaderProps {
  /** Active tab slug. Defaults to 'command'. */
  activeTab?: McHeaderTab
  /** Click handler for tabs. Receives the tab slug. */
  onTabClick?: (tab: McHeaderTab) => void
  /** Click on the search bar opens the command palette. */
  onSearchClick?: () => void
  /** Slot for the existing NotificationBell component. */
  notificationSlot?: React.ReactNode
  /** Slot for the existing ProfileButton or SaaSProfileButton. */
  profileSlot?: React.ReactNode
  /**
   * Tab slugs to render as disabled (no-op on click, greyed out, tooltip).
   * Used by MissionControl to hide Pulse/SynthReport from reps without
   * routing them away — RepGuard would otherwise redirect to /auto-dialer
   * mid-click, which feels broken.
   */
  disabledTabs?: McHeaderTab[]
  /** Tooltip shown on hovering a disabled tab. */
  disabledTabTitle?: string
}

export function McHeader({
  activeTab = 'command',
  onTabClick,
  onSearchClick,
  notificationSlot,
  profileSlot,
  disabledTabs,
  disabledTabTitle,
}: McHeaderProps) {
  const { theme, toggleTheme } = useTheme()
  const isDisabled = (slug: McHeaderTab) =>
    !!disabledTabs && disabledTabs.includes(slug)
  const tabClass = (slug: McHeaderTab) =>
    `mc-tab${activeTab === slug ? ' on' : ''}${isDisabled(slug) ? ' disabled' : ''}`

  const [navOpen, setNavOpen] = useState(false)
  const navRef = useRef<HTMLDivElement>(null)

  /* Click-outside + Escape close — same pattern as ProfileDropdown. */
  useEffect(() => {
    if (!navOpen) return
    const handleMouseDown = (event: MouseEvent) => {
      if (navRef.current && !navRef.current.contains(event.target as Node)) {
        setNavOpen(false)
      }
    }
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setNavOpen(false)
    }
    document.addEventListener('mousedown', handleMouseDown)
    document.addEventListener('keydown', handleKey)
    return () => {
      document.removeEventListener('mousedown', handleMouseDown)
      document.removeEventListener('keydown', handleKey)
    }
  }, [navOpen])

  const handleTab = (slug: McHeaderTab) => {
    onTabClick?.(slug)
    setNavOpen(false)
  }

  return (
    <header className="mc-head">
      {/* Dashboard top-left brand: smaller `sm` size + no tagline so it
       *  doesn't dominate the header on 13" laptops; auth pages still use
       *  the larger `lg` size for hero presence. ink="var(--ink)" makes
       *  the mark + wordmark follow the theme — default COLOR.ink from
       *  clarion-tokens is hardcoded white for the auth dark-stage. */}
      <div className="mc-brand">
        <AuthLockup size="sm" ink="var(--ink)" taglineScale={0} />
      </div>

      {/* Middle grid cell: holds desktop tab pill AND the mobile hamburger
       * + popover. CSS swaps which one is visible at the 980px breakpoint. */}
      <div className="mc-nav" ref={navRef}>
        <div className="mc-tabs">
          <button
            className={tabClass('command')}
            onClick={() => onTabClick?.('command')}
            disabled={isDisabled('command')}
            aria-disabled={isDisabled('command') || undefined}
            title={isDisabled('command') ? disabledTabTitle : undefined}
          >
            Command
          </button>
          <button
            className={tabClass('pulse')}
            onClick={() => { if (!isDisabled('pulse')) onTabClick?.('pulse') }}
            disabled={isDisabled('pulse')}
            aria-disabled={isDisabled('pulse') || undefined}
            title={isDisabled('pulse') ? disabledTabTitle : undefined}
          >
            Pulse
          </button>
          <button
            className={tabClass('synth')}
            onClick={() => { if (!isDisabled('synth')) onTabClick?.('synth') }}
            disabled={isDisabled('synth')}
            aria-disabled={isDisabled('synth') || undefined}
            title={isDisabled('synth') ? disabledTabTitle : undefined}
          >
            SynthReport
          </button>
        </div>

        <button
          type="button"
          className="mc-nav-toggle"
          aria-label="Open navigation"
          aria-expanded={navOpen}
          aria-haspopup="menu"
          onClick={() => setNavOpen((v) => !v)}
        >
          <McIcon name="menu" size={16} />
        </button>

        {navOpen && (
          <div className="mc-nav-sheet" role="menu">
            <button
              role="menuitem"
              className={tabClass('command')}
              onClick={() => handleTab('command')}
              disabled={isDisabled('command')}
              aria-disabled={isDisabled('command') || undefined}
              title={isDisabled('command') ? disabledTabTitle : undefined}
            >
              Command
            </button>
            <button
              role="menuitem"
              className={tabClass('pulse')}
              onClick={() => { if (!isDisabled('pulse')) handleTab('pulse') }}
              disabled={isDisabled('pulse')}
              aria-disabled={isDisabled('pulse') || undefined}
              title={isDisabled('pulse') ? disabledTabTitle : undefined}
            >
              Pulse
            </button>
            <button
              role="menuitem"
              className={tabClass('synth')}
              onClick={() => { if (!isDisabled('synth')) handleTab('synth') }}
              disabled={isDisabled('synth')}
              aria-disabled={isDisabled('synth') || undefined}
              title={isDisabled('synth') ? disabledTabTitle : undefined}
            >
              SynthReport
            </button>
          </div>
        )}
      </div>

      <div className="mc-actions">
        <button
          type="button"
          className="mc-search"
          onClick={onSearchClick}
          aria-label="Open command palette"
        >
          <McIcon name="search" size={14} />
          <span>Search modules, clients, anomalies…</span>
          <span className="mc-search-kbd">⌘K</span>
        </button>

        <div className="mc-theme" role="group" aria-label="Theme">
          <button
            type="button"
            className={`mc-theme-btn${theme === 'dark' ? ' on' : ''}`}
            aria-label="Dark mode"
            aria-pressed={theme === 'dark'}
            onClick={() => { if (theme !== 'dark') toggleTheme() }}
          >
            <McIcon name="moon" />
          </button>
          <button
            type="button"
            className={`mc-theme-btn${theme === 'light' ? ' on' : ''}`}
            aria-label="Light mode"
            aria-pressed={theme === 'light'}
            onClick={() => { if (theme !== 'light') toggleTheme() }}
          >
            <McIcon name="sun" />
          </button>
        </div>

        {notificationSlot ?? (
          <button className="mc-icon-btn" aria-label="Notifications">
            <McIcon name="bell" />
            <span className="mc-icon-btn-dot" />
          </button>
        )}

        {profileSlot ?? (
          <div className="mc-avatar">
            <div className="mc-avatar-img">??</div>
            <div className="mc-avatar-name">User</div>
          </div>
        )}
      </div>
    </header>
  )
}

export default McHeader
