import type { ReactNode } from 'react'
import { Icon, type IconName } from './Icon'
import { authApi } from '../../services/authApi'
import { GlobalNav } from '../../components/navigation/GlobalNav'

import '../../styles/settings-redesign.css'

export type SettingsTabId =
  | 'account'
  | 'connections'
  | 'salesforce'
  | 'usage'
  | 'team'
  | 'groups'
  | 'billing'
  | 'baa'
  | 'org'
  | 'facilities'
  | 'benchmarks'
  | 'lead-transfer'

export interface SettingsNavItem {
  id: SettingsTabId
  label: string
  icon: IconName
  pct?: number
  alert?: boolean
  /** Visible only to internal-org admins */
  internalOnly?: boolean
}

/** Default nav order — Salesforce is the primary item and the default landing. */
export const SETTINGS_NAV: SettingsNavItem[] = [
  { id: 'account',       label: 'Account',            icon: 'user' },
  { id: 'connections',   label: 'Connections',        icon: 'link' },
  { id: 'salesforce',    label: 'Salesforce Mapping', icon: 'shuffle' },
  { id: 'usage',         label: 'Usage',              icon: 'activity' },
  { id: 'team',          label: 'Team',               icon: 'users' },
  { id: 'groups',        label: 'User Groups',        icon: 'user_group' },
  { id: 'billing',       label: 'Billing',            icon: 'card' },
  { id: 'baa',           label: 'BAA',                icon: 'shield' },
  { id: 'org',           label: 'Organization',       icon: 'cog' },
  { id: 'facilities',    label: 'Facilities',         icon: 'cog' },
  { id: 'benchmarks',    label: 'Benchmarks',         icon: 'target' },
  { id: 'lead-transfer', label: 'Lead Transfer',      icon: 'shuffle', internalOnly: true },
]

/* =========================================================
 * TAB STRIP — horizontal nav under GlobalNav.
 * Replaces the legacy vertical Sidebar so page content gets
 * the full frame width. Scrolls horizontally on narrow screens.
 * ========================================================= */
interface TabStripProps {
  active: SettingsTabId
  onSelect: (id: SettingsTabId) => void
  items: SettingsNavItem[]
}

function TabStrip({ active, onSelect, items }: TabStripProps) {
  return (
    <nav className="settings-tabs" aria-label="Settings navigation">
      <div className="settings-tabs-inner">
        {items.map((n) => (
          <button
            key={n.id}
            type="button"
            className={`settings-tab${active === n.id ? ' on' : ''}`}
            onClick={() => onSelect(n.id)}
            aria-current={active === n.id ? 'page' : undefined}
          >
            <span className="settings-tab-icon">
              <Icon name={n.icon} size={15} />
            </span>
            <span className="settings-tab-label">{n.label}</span>
            {n.alert && active !== n.id && (
              <span className="settings-tab-alert" aria-label="needs attention" />
            )}
          </button>
        ))}
      </div>
    </nav>
  )
}

/* =========================================================
 * PAGE BAR
 * ========================================================= */
interface PageBarProps {
  eyebrow: string
  title: string
  tag?: string
  preview?: boolean
  right?: ReactNode
}

export function PageBar({ eyebrow, title, tag, preview, right }: PageBarProps) {
  return (
    <div className="pg-bar">
      <div className="pg-bar-left">
        <div className="pg-bar-eye">
          {eyebrow}
          {preview && <span className="preview-chip">Preview</span>}
        </div>
        <div className="pg-bar-title">
          {title}
          <span className="dot">.</span>
        </div>
        {tag && <div className="pg-bar-tag">{tag}</div>}
      </div>
      {right && <div className="pg-bar-right">{right}</div>}
    </div>
  )
}

/* =========================================================
 * SHELL
 * ========================================================= */
interface SettingsShellProps {
  active: SettingsTabId
  onSelect: (id: SettingsTabId) => void
  children: ReactNode
}

export function SettingsShell({ active, onSelect, children }: SettingsShellProps) {
  const items = SETTINGS_NAV.filter((n) => {
    if (n.internalOnly) return authApi.isInternal() && authApi.isAdmin()
    return true
  })

  return (
    <div className="settings-shell">
      <GlobalNav module={{ title: 'Settings' }} />
      <TabStrip active={active} onSelect={onSelect} items={items} />
      <div className="settings-frame">
        <main className="body-main">{children}</main>
      </div>
    </div>
  )
}
