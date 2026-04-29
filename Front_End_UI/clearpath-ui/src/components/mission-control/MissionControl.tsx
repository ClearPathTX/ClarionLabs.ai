import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { McHeader, type McHeaderTab } from './McHeader'
import { McStatusStrip } from './McStatusStrip'
import { McHeroV2 } from './McHeroV2'
import {
  McModulesGrid,
  type McCategorySection,
  type McModuleEntry,
} from './McModulesGrid'
import { McSearchPalette, type McSearchEntry } from './McSearchPalette'
import { McFooter } from './McFooter'
import { type Weather } from './data/demoData'
import { getLauncherIdentity, type LauncherIdentity } from './data/launcherMap'
import {
  commandCenterApi,
  type ModuleBriefsResponse,
  type StateOfBusinessResponse,
} from '../../services/commandCenterApi'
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

/* Build grouped sections from the live category config. Each section
 * preserves the input config order so role-filtered roster renders
 * deterministically. Launcher identity comes from launcherMap.ts —
 * the single source of truth for module-to-state mapping. */
function groupModules(
  categories: Record<string, ModuleCategory>
): McCategorySection[] {
  const sections: McCategorySection[] = []
  for (const [key, cat] of Object.entries(categories)) {
    if (cat.modules.length === 0) continue
    sections.push({
      key,
      label: cat.label,
      modules: cat.modules.map((m) => buildEntry(m)),
    })
  }
  return sections
}

function buildEntry(m: Module): McModuleEntry {
  const identity: LauncherIdentity = getLauncherIdentity(m.id)
  return {
    id: m.id,
    name: m.title,
    identity,
    path: m.path,
  }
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

  // Hero data — fetched once at the parent level so McHeroV2 (Console +
  // ribbon) and McModulesGrid (launcher cards) read from a single source.
  // State-of-business carries `module_metrics` for the supplemental
  // metrics on B.E.N./Sync/CRM cards. Module briefs drive the status dot
  // + headline metric on Meta/Google/CTM cards.
  const [sob, setSob] = useState<StateOfBusinessResponse | null>(null)
  const [sobLoading, setSobLoading] = useState(true)
  const [briefs, setBriefs] = useState<ModuleBriefsResponse | null>(null)
  useEffect(() => {
    const ctl = new AbortController()
    commandCenterApi
      .stateOfBusiness(ctl.signal)
      .then((r) => setSob(r))
      .catch((e) => {
        if (e?.name !== 'AbortError') console.warn('state-of-business fetch failed', e)
      })
      .finally(() => setSobLoading(false))
    commandCenterApi
      .moduleBriefs(ctl.signal)
      .then((r) => setBriefs(r))
      .catch((e) => {
        if (e?.name !== 'AbortError') console.warn('module-briefs fetch failed', e)
      })
    return () => ctl.abort()
  }, [])

  // Grouped sections derived from live config + launcher identities.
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
        description: m.identity.subtitle,
        category: m.identity.category,
        icon: m.identity.glyphIcon ?? 'activity',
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
        <McHeroV2
          userFirstName={userFirstName}
          analystPath={analystPath}
          // SaaS users land at /saas/* paths; mirror the analyst's prefix
          // for the SynthReport CTA so the deep-link stays in-tenant.
          synthReportPath={
            analystPath.startsWith('/saas/') ? '/saas/synth-report' : '/synth-report'
          }
          sob={sob}
          sobLoading={sobLoading}
        />
        <McModulesGrid
          sections={sections}
          onModuleClick={handleModuleClick}
          briefs={briefs}
          moduleMetrics={sob?.module_metrics}
        />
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
