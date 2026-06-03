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
  /** Membership in a Data Setup-style group — drives the nested sub-tab row. */
  parent?: SettingsParentId
}

/**
 * Top-level nav groups. Data Setup bundles the four org-configuration areas
 * (Connections, Salesforce Mapping, Facilities, Benchmarks) behind one parent;
 * its children render as a secondary sub-tab row only while one is active. The
 * other settings remain flat top-level tabs (parent omitted).
 */
export type SettingsParentId = 'data-setup'

export interface SettingsParent {
  id: SettingsParentId
  label: string
  icon: IconName
  /** Child landed on when the parent is selected with no specific child. */
  defaultChild: SettingsTabId
}

export const SETTINGS_PARENTS: SettingsParent[] = [
  // Connections is the root of the funnel, so it's the default landing child.
  { id: 'data-setup', label: 'Data Setup', icon: 'database', defaultChild: 'connections' },
]

/** Default nav order — Salesforce is the primary item and the default landing. */
export const SETTINGS_NAV: SettingsNavItem[] = [
  { id: 'account',       label: 'Account',            icon: 'user' },
  { id: 'connections',   label: 'Connections',        icon: 'link',       parent: 'data-setup' },
  { id: 'salesforce',    label: 'Salesforce Mapping', icon: 'shuffle',    parent: 'data-setup' },
  { id: 'facilities',    label: 'Facilities',         icon: 'cog',        parent: 'data-setup' },
  { id: 'benchmarks',    label: 'Benchmarks',         icon: 'target',     parent: 'data-setup' },
  { id: 'usage',         label: 'Usage',              icon: 'activity' },
  { id: 'team',          label: 'Team',               icon: 'users' },
  { id: 'groups',        label: 'User Groups',        icon: 'user_group' },
  { id: 'billing',       label: 'Billing',            icon: 'card' },
  { id: 'baa',           label: 'BAA',                icon: 'shield' },
  { id: 'org',           label: 'Organization',       icon: 'cog' },
  { id: 'lead-transfer', label: 'Lead Transfer',      icon: 'shuffle', internalOnly: true },
]

/** The parent a tab belongs to, or undefined for flat top-level tabs. */
export function parentOf(id: SettingsTabId): SettingsParentId | undefined {
  return SETTINGS_NAV.find((n) => n.id === id)?.parent
}

/* =========================================================
 * TAB STRIP — horizontal nav under GlobalNav.
 * Replaces the legacy vertical Sidebar so page content gets
 * the full frame width. Scrolls horizontally on narrow screens.
 *
 * Two-level: the primary strip mixes flat tabs with parent groups
 * (Data Setup). Selecting a parent — or any of its children — reveals
 * a secondary sub-tab row beneath, scoped to that parent's children.
 * ========================================================= */

/** One row entry in the primary strip: either a flat tab or a parent group. */
type PrimaryEntry =
  | { kind: 'tab'; item: SettingsNavItem }
  | { kind: 'parent'; parent: SettingsParent; children: SettingsNavItem[] }

/**
 * Collapse the (already permission-filtered) flat nav into the primary row,
 * preserving order: a parent appears at the position of its first child and
 * absorbs the rest. Flat tabs pass through untouched.
 */
function buildPrimaryRow(items: SettingsNavItem[]): PrimaryEntry[] {
  const row: PrimaryEntry[] = []
  const seenParents = new Set<SettingsParentId>()
  for (const item of items) {
    if (!item.parent) {
      row.push({ kind: 'tab', item })
      continue
    }
    if (seenParents.has(item.parent)) continue
    seenParents.add(item.parent)
    const parent = SETTINGS_PARENTS.find((p) => p.id === item.parent)
    if (!parent) {
      // Parent metadata missing — degrade to a flat tab rather than dropping it.
      row.push({ kind: 'tab', item })
      continue
    }
    row.push({
      kind: 'parent',
      parent,
      children: items.filter((n) => n.parent === item.parent),
    })
  }
  return row
}

interface TabStripProps {
  active: SettingsTabId
  onSelect: (id: SettingsTabId) => void
  items: SettingsNavItem[]
}

function TabStrip({ active, onSelect, items }: TabStripProps) {
  const row = buildPrimaryRow(items)
  const activeParent = parentOf(active)
  return (
    <nav className="settings-tabs" aria-label="Settings navigation">
      <div className="settings-tabs-inner">
        {row.map((entry) => {
          if (entry.kind === 'tab') {
            const n = entry.item
            return (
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
            )
          }
          const { parent, children } = entry
          const isActive = activeParent === parent.id
          const childAlert = !isActive && children.some((c) => c.alert)
          return (
            <button
              key={parent.id}
              type="button"
              className={`settings-tab${isActive ? ' on' : ''}`}
              // Selecting the parent lands on its current child (if already
              // inside it) or its default child.
              onClick={() => onSelect(isActive ? active : parent.defaultChild)}
              aria-current={isActive ? 'page' : undefined}
            >
              <span className="settings-tab-icon">
                <Icon name={parent.icon} size={15} />
              </span>
              <span className="settings-tab-label">{parent.label}</span>
              {childAlert && <span className="settings-tab-alert" aria-label="needs attention" />}
            </button>
          )
        })}
      </div>
    </nav>
  )
}

/* =========================================================
 * SUB-TAB STRIP — secondary row for a parent group's children.
 * Renders only while a Data Setup child is active. Each child uses
 * the same underline vocabulary as the primary tabs, plus the pink
 * alert dot for "needs attention".
 * ========================================================= */
interface SubTabStripProps {
  parent: SettingsParent
  active: SettingsTabId
  onSelect: (id: SettingsTabId) => void
  items: SettingsNavItem[]
}

function SubTabStrip({ parent, active, onSelect, items }: SubTabStripProps) {
  return (
    <nav className="settings-subtabs" aria-label={`${parent.label} navigation`}>
      <div className="settings-subtabs-inner">
        <span className="settings-subtabs-label">{parent.label}</span>
        <span className="settings-subtabs-divider" aria-hidden />
        {items.map((n) => (
          <button
            key={n.id}
            type="button"
            className={`settings-subtab${active === n.id ? ' on' : ''}`}
            onClick={() => onSelect(n.id)}
            aria-current={active === n.id ? 'page' : undefined}
          >
            <span className="settings-subtab-icon">
              <Icon name={n.icon} size={14} />
            </span>
            <span className="settings-subtab-label">{n.label}</span>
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

  // When the active tab belongs to a parent group, surface that group's
  // children as a secondary sub-tab row.
  const activeParentId = parentOf(active)
  const activeParent = activeParentId
    ? SETTINGS_PARENTS.find((p) => p.id === activeParentId)
    : undefined
  const subTabs = activeParent ? items.filter((n) => n.parent === activeParent.id) : []

  return (
    <div className="settings-shell">
      <GlobalNav module={{ title: 'Settings' }} />
      <TabStrip active={active} onSelect={onSelect} items={items} />
      {activeParent && subTabs.length > 0 && (
        <SubTabStrip
          parent={activeParent}
          active={active}
          onSelect={onSelect}
          items={subTabs}
        />
      )}
      <div className="settings-frame">
        <main className="body-main">{children}</main>
      </div>
    </div>
  )
}
