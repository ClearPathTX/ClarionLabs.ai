import type { ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { Icon, type IconName } from './Icon'
import { useTheme } from '../../context/ThemeContext'
import { authApi } from '../../services/authApi'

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
  { id: 'lead-transfer', label: 'Lead Transfer',      icon: 'shuffle', internalOnly: true },
]

/* =========================================================
 * TOP HEADER
 * ========================================================= */
function ClarionMarkMini({ size = 32 }: { size?: number }) {
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} aria-hidden="true">
      <g transform="translate(32 32)">
        {[0, 1, 2, 3, 4, 5].map((i) => {
          const a = ((i * 60 - 90) * Math.PI) / 180
          const x = Math.cos(a) * 18
          const y = Math.sin(a) * 18
          return (
            <circle
              key={i}
              cx={x}
              cy={y}
              r="6"
              fill={i === 0 ? 'var(--accent-2)' : 'var(--ink)'}
            />
          )
        })}
        <circle r="5.5" fill="var(--surface)" stroke="var(--ink)" strokeWidth="1.5" />
      </g>
    </svg>
  )
}

function initialsFrom(name?: string | null, email?: string | null): string {
  if (name && name.trim()) {
    const parts = name.trim().split(/\s+/).slice(0, 2)
    return parts.map((p) => p[0]?.toUpperCase() ?? '').join('') || '·'
  }
  if (email) return email[0]?.toUpperCase() ?? '·'
  return '·'
}

interface TopHeaderProps {
  userName?: string | null
  userEmail?: string | null
}

function TopHeader({ userName, userEmail }: TopHeaderProps) {
  const navigate = useNavigate()
  const { theme, toggleTheme } = useTheme()
  const isLight = theme === 'light'
  const initials = initialsFrom(userName, userEmail)

  return (
    <header className="topbar">
      <div className="topbar-brand">
        <ClarionMarkMini size={32} />
        <button
          type="button"
          className="topbar-back"
          title="Back to app"
          onClick={() => navigate('/')}
          aria-label="Back to app"
        >
          <Icon name="arrow_back" size={18} />
        </button>
      </div>
      <div className="topbar-title-wrap">
        <div className="topbar-gear" aria-hidden="true">
          <Icon name="settings" size={22} />
        </div>
        <div className="topbar-title">
          <h1>
            Settings<span className="dot">.</span>
          </h1>
          <p>Manage your account, connections &amp; organization</p>
        </div>
      </div>
      <div className="topbar-spacer" />
      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
        <button
          type="button"
          className="topbar-back"
          title={isLight ? 'Switch to dark' : 'Switch to light'}
          onClick={toggleTheme}
          aria-label="Toggle theme"
        >
          <Icon name={isLight ? 'moon' : 'sun'} size={18} />
        </button>
        <button type="button" className="topbar-user" aria-label="Account menu">
          <span className="topbar-user-avatar">{initials}</span>
          <span className="topbar-user-meta">
            <span className="topbar-user-name">{userName || 'You'}</span>
            <span className="topbar-user-mail">{userEmail || ''}</span>
          </span>
          <span className="topbar-user-chev">
            <Icon name="chevron" size={14} />
          </span>
        </button>
      </div>
    </header>
  )
}

/* =========================================================
 * SIDEBAR
 * ========================================================= */
interface SidebarProps {
  active: SettingsTabId
  onSelect: (id: SettingsTabId) => void
  items: SettingsNavItem[]
}

function Sidebar({ active, onSelect, items }: SidebarProps) {
  return (
    <aside className="body-side">
      <div className="side-section-eyebrow">Workspace</div>
      <nav className="side-nav" aria-label="Settings navigation">
        {items.map((n) => (
          <button
            key={n.id}
            type="button"
            className={`side-item${active === n.id ? ' on' : ''}`}
            onClick={() => onSelect(n.id)}
          >
            <span className="side-item-icon">
              <Icon name={n.icon} size={18} />
            </span>
            <span className="side-item-label">{n.label}</span>
            {n.pct !== undefined ? (
              <span className="side-item-meter">
                <span className="side-item-pct">{n.pct}%</span>
              </span>
            ) : (
              <span />
            )}
            {n.alert && active !== n.id ? (
              <span className="side-item-alert" aria-label="needs attention" />
            ) : (
              <span />
            )}
          </button>
        ))}
      </nav>
    </aside>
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
  const user = authApi.getUser()
  const items = SETTINGS_NAV.filter((n) => {
    if (n.internalOnly) return authApi.isInternal() && authApi.isAdmin()
    return true
  })

  return (
    <div className="settings-shell">
      <TopHeader userName={user?.full_name || null} userEmail={user?.email || null} />
      <div className="body">
        <Sidebar active={active} onSelect={onSelect} items={items} />
        <main className="body-main">{children}</main>
      </div>
    </div>
  )
}
