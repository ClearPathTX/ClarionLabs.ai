import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { McHeader, type McHeaderTab } from './McHeader'
import { McStatusStrip } from './McStatusStrip'
import { McHero } from './McHero'
import { McBriefing } from './McBriefing'
import {
  McModulesGrid,
  type McCategorySection,
  type McModuleEntry,
} from './McModulesGrid'
import { McSearchPalette, type McSearchEntry } from './McSearchPalette'
import { McFooter } from './McFooter'
import {
  defaultModuleDecorations,
  makeFallbackDecoration,
  type CategoryKey,
  type ModuleDecoration,
  type Weather,
} from './data/demoData'
import type { Module, ModuleCategory } from '../../config/modules'

/* ============================================================
 * MissionControl — orchestrator component
 * ------------------------------------------------------------
 * Composes the new Command Center layout. Both the internal
 * /home page and the SaaS /saas/dashboard page render this
 * component with the appropriate per-user-type slots.
 *
 * Live wiring:
 *   - User name → drives hero greeting
 *   - Module list (filtered by role) → grouped by category in grid
 *   - Clock → 1s setInterval
 *   - ProfileButton / SaaSProfileButton → passed in via slot
 *   - NotificationBell → passed in via slot
 *   - AI asker → navigates to analystPath?q=...
 *   - ⌘K / search bar → opens palette → navigates on select
 *   - Theme toggle → ThemeContext (unlocked for dashboard surface)
 *
 * Demo wiring (until backend ready):
 *   - Trajectory chart, briefing insights, weather state,
 *     status-strip "Last sync · 14s ago"
 * ============================================================ */

export interface MissionControlProps {
  /** First name used in the hero greeting. */
  userFirstName?: string
  /** Categories from getVisibleCategories() / getSaasVisibleCategories(). */
  categories: Record<string, ModuleCategory>
  /** Slot for the existing NotificationBell (already wired). */
  notificationSlot?: React.ReactNode
  /** Slot for the existing ProfileButton / SaaSProfileButton. */
  profileSlot?: React.ReactNode
  /** Where the AI asker / Analyst CTA should route. Default '/analyst'. */
  analystPath?: string
  /** Optional: override demo weather state (defaults to 'calm'). */
  weather?: Weather
  /** Optional: extra content rendered AFTER the main page (e.g. SaaS overlays). */
  children?: React.ReactNode
}

const KNOWN_CATEGORY_KEYS: CategoryKey[] = ['ai', 'analytics', 'content', 'productivity']

function isKnownCategoryKey(key: string): key is CategoryKey {
  return (KNOWN_CATEGORY_KEYS as string[]).includes(key)
}

/* Build grouped sections from the live category config. Each section
 * preserves the input config order so role-filtered roster renders
 * deterministically. */
function groupModules(
  categories: Record<string, ModuleCategory>
): McCategorySection[] {
  const sections: McCategorySection[] = []
  for (const [key, cat] of Object.entries(categories)) {
    if (cat.modules.length === 0) continue
    const categoryKey: CategoryKey | undefined = isKnownCategoryKey(key)
      ? key
      : undefined
    sections.push({
      key,
      label: cat.label,
      modules: cat.modules.map((m) => buildEntry(m, cat.label, categoryKey)),
    })
  }
  return sections
}

function buildEntry(
  m: Module,
  categoryLabel: string,
  categoryKey: CategoryKey | undefined
): McModuleEntry {
  const lookup = defaultModuleDecorations[m.id]
  // If the live module has a category key we recognize, layer it onto the
  // decoration so the section accent cascades correctly even when the
  // decoration's own categoryKey was omitted.
  const fallback: ModuleDecoration = makeFallbackDecoration({
    iconName: lucideIconNameFor(m),
    cat: categoryLabel.toUpperCase(),
    categoryKey,
    description: m.description,
  })
  const merged: ModuleDecoration = lookup
    ? { ...lookup, categoryKey: lookup.categoryKey ?? categoryKey }
    : fallback

  return {
    id: m.id,
    name: m.title,
    decoration: merged,
    path: m.path,
  }
}

/* Best-effort: extract a lucide string name from the live module's
 * LucideIcon component. lucide-react components have a displayName.
 * If we can't read it, default to a safe icon. */
function lucideIconNameFor(m: Module): string {
  const dn = (m.icon as { displayName?: string })?.displayName
  if (!dn) return 'activity'
  return dn
    .replace(/([a-z])([A-Z0-9])/g, '$1-$2')
    .replace(/([0-9])([A-Z])/g, '$1-$2')
    .toLowerCase()
}

export function MissionControl({
  userFirstName = 'there',
  categories,
  notificationSlot,
  profileSlot,
  analystPath = '/analyst',
  weather = 'calm',
  children,
}: MissionControlProps) {
  const navigate = useNavigate()

  // Weather attribute on body — the rest of the mode-dark/mode-light
  // class management lives in ThemeContext now (so the toggle works).
  useEffect(() => {
    document.body.dataset.weather = weather
    return () => {
      delete document.body.dataset.weather
    }
  }, [weather])

  // Live clock — tick every second so the status strip stays current.
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 1000)
    return () => clearInterval(id)
  }, [])

  // Grouped sections derived from live config + decorations.
  const sections = useMemo(() => groupModules(categories), [categories])

  // Flat list (for status strip count + search palette).
  const allModules = useMemo(
    () => sections.flatMap((s) => s.modules),
    [sections]
  )

  // Search-palette entries (same data, different shape).
  const searchEntries = useMemo<McSearchEntry[]>(
    () =>
      allModules.map((m) => ({
        id: m.id,
        title: m.name,
        description: m.decoration.cat,
        category: m.decoration.cat,
        icon: m.decoration.icon,
        path: m.path,
      })),
    [allModules]
  )

  // Search-palette open state. ⌘K / Ctrl+K toggles it.
  const [paletteOpen, setPaletteOpen] = useState(false)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setPaletteOpen((open) => !open)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // Tab clicks: Modules scrolls, Reports/Team are placeholders.
  const handleTabClick = (tab: McHeaderTab) => {
    if (tab === 'modules') {
      const el = document.getElementById('mc-modules')
      el?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
    // command/reports/team — no-op for now
  }

  // AI asker: navigate to analyst with the query as a URL param.
  const handleAsk = (query: string) => {
    if (!query.trim()) return
    navigate(`${analystPath}?q=${encodeURIComponent(query.trim())}`)
  }

  // Pill clicks: send the pill label as a canned query to the analyst.
  const handlePillClick = (label: string) => {
    navigate(`${analystPath}?q=${encodeURIComponent(label)}`)
  }

  // Module card click → navigate.
  const handleModuleClick = (entry: McModuleEntry) => {
    navigate(entry.path)
  }

  // Search palette select → navigate + close.
  const handleSearchSelect = (entry: McSearchEntry) => {
    navigate(entry.path)
    setPaletteOpen(false)
  }

  return (
    <div className="mc-shell">
      <McHeader
        activeTab="command"
        onTabClick={handleTabClick}
        onSearchClick={() => setPaletteOpen(true)}
        notificationSlot={notificationSlot}
        profileSlot={profileSlot}
      />

      <McStatusStrip
        now={now}
        weather={weather}
        sourceCount={allModules.length}
        clientCount={1}
      />

      <main className="mc-page">
        <McHero
          weather={weather}
          userFirstName={userFirstName}
          onAsk={handleAsk}
          onPillClick={handlePillClick}
        />
        <McBriefing weather={weather} />
        <McModulesGrid sections={sections} onModuleClick={handleModuleClick} />
      </main>

      <McFooter sourceCount={allModules.length} clientCount={1} />

      <McSearchPalette
        isOpen={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        entries={searchEntries}
        onSelect={handleSearchSelect}
      />

      {/* Caller-supplied overlays (TrialBanner, OnboardingChecklist, ProductTour, etc.) */}
      {children}
    </div>
  )
}

export default MissionControl
