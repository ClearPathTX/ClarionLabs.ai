import React from 'react'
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
 * Reports + Team tabs render with title="Coming soon".
 *
 * Notification + profile slots are passed in by the caller so
 * the existing NotificationBell / ProfileButton components
 * can be reused unchanged.
 * ============================================================ */

export type McHeaderTab = 'command' | 'reports' | 'modules' | 'team'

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
}

export function McHeader({
  activeTab = 'command',
  onTabClick,
  onSearchClick,
  notificationSlot,
  profileSlot,
}: McHeaderProps) {
  const { theme, toggleTheme } = useTheme()
  const tabClass = (slug: McHeaderTab) =>
    `mc-tab${activeTab === slug ? ' on' : ''}`

  return (
    <header className="mc-head">
      {/* v2.3: dashboard top-left brand lockup matches the login page —
       *  AuthLockup encapsulates the lens mark + accent-treated wordmark
       *  ("a" + "i" stem/dot + "Labs" all in rose). Size 'md' for header
       *  presence (sm felt cramped against the rest of the header chrome).
       *  ink="var(--ink)" makes the mark + wordmark follow the theme — the
       *  default COLOR.ink from clarion-tokens is hardcoded white for the
       *  auth dark-stage. */}
      <div className="mc-brand">
        <AuthLockup size="md" ink="var(--ink)" />
      </div>

      <div className="mc-tabs">
        <button
          className={tabClass('command')}
          onClick={() => onTabClick?.('command')}
        >
          Command
        </button>
        <button
          className={tabClass('reports')}
          title="Coming soon"
          onClick={() => onTabClick?.('reports')}
        >
          Reports
        </button>
        <button
          className={tabClass('modules')}
          onClick={() => onTabClick?.('modules')}
        >
          Modules
        </button>
        <button
          className={tabClass('team')}
          title="Coming soon"
          onClick={() => onTabClick?.('team')}
        >
          Team
        </button>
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
