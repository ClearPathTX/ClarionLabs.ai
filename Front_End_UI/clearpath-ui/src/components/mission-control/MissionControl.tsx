import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { authApi } from '../../services/authApi'
import { useCurrentFacility } from '../../context/FacilityContext'
import { McHeader, type McHeaderTab } from './McHeader'
import { McStatusStrip } from './McStatusStrip'
import { McHeroV2 } from './McHeroV2'
import { McPulseView } from './McPulseView'
import { SynthReport } from '../../pages/SynthReport'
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
  type AdsInsightsResponse,
  type ModuleBriefsResponse,
  type StateOfBusinessResponse,
} from '../../services/commandCenterApi'
import {
  MC_CACHE_SLOTS,
  readCached,
  writeCached,
} from '../../services/missionControlCache'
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
  /** Optional: which view to mount at first paint. Default 'command'.
   *  Set to 'pulse' / 'synth' when this is rendered for the /pulse or
   *  /synth-report route so the URL-driven entrypoint lands on that tab. */
  initialView?: McHeaderTab
  /** Optional: page-scoped banners rendered ABOVE the main content
   *  (e.g. trial countdown, onboarding checklist). They sit between the
   *  status strip and the hero so they read as part of the page chrome,
   *  not as floating overlays. */
  topBanners?: React.ReactNode
  /** Optional: extra content rendered AFTER the main page (e.g. modal
   *  overlays like the onboarding wizard or product tour). */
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
  initialView = 'command',
  topBanners,
  children,
}: MissionControlProps) {
  const navigate = useNavigate()

  // Epic 12 Phase 3.4 — track the selected facility so the hero refetches
  // when it changes. apiFetch already attaches X-Facility-Id; the effect
  // below re-runs the three command-center fetches whenever the selected
  // facility ID changes. The hero greeting now also shows the facility
  // name when one is selected (single-facility orgs see it implicitly).
  const { currentFacility } = useCurrentFacility()
  const facilityId = currentFacility?.id ?? null

  // Inline view state. Pulse + SynthReport render as sibling content
  // blocks inside the MC shell — the header/status strip/footer stay
  // mounted while the body swaps. Keeps URL deep-links honest without
  // remounting the dashboard chrome on every tab click.
  const [activeView, setActiveView] = useState<McHeaderTab>(initialView)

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

  // Hero data — fetched at the parent so McHeroV2 (Console + ribbon),
  // McAdsInsights (the strip), and McModulesGrid (launcher cards) read
  // from a single source. State-of-business carries `module_metrics` for
  // the supplemental metrics on B.E.N./Sync/CRM cards. Module briefs drive
  // the status dot + headline metric on Meta/Google/CTM cards.
  //
  // SWR pattern: hydrate from localStorage synchronously so the dashboard
  // paints instantly with last-known data on every visit after the first,
  // then fetch fresh in parallel and swap when responses land. Skeletons
  // only show on the first-ever visit (no cached payload yet).
  const [sob, setSob] = useState<StateOfBusinessResponse | null>(
    () => readCached<StateOfBusinessResponse>(MC_CACHE_SLOTS.sob)
  )
  const [sobLoading, setSobLoading] = useState(() => sob === null)
  const [briefs, setBriefs] = useState<ModuleBriefsResponse | null>(
    () => readCached<ModuleBriefsResponse>(MC_CACHE_SLOTS.briefs)
  )
  const [insights, setInsights] = useState<AdsInsightsResponse | null>(
    () => readCached<AdsInsightsResponse>(MC_CACHE_SLOTS.insights)
  )
  const [insightsLoading, setInsightsLoading] = useState(() => insights === null)

  useEffect(() => {
    const ctl = new AbortController()

    // Three parallel fetches — none waits on another. Cached data stays
    // visible until each fetch resolves. On error: keep the cached value.
    // Effect re-runs whenever the selected facility changes (Phase 3.4)
    // so the hero scopes to the new facility immediately. apiFetch
    // attaches X-Facility-Id; the backend's get_facility_context reads
    // it and scopes the queries.
    setSobLoading(sob === null)
    setInsightsLoading(insights === null)

    commandCenterApi
      .stateOfBusiness(ctl.signal)
      .then((r) => {
        setSob(r)
        writeCached(MC_CACHE_SLOTS.sob, r)
      })
      .catch((e) => {
        if (e?.name !== 'AbortError') console.warn('state-of-business fetch failed', e)
      })
      .finally(() => setSobLoading(false))

    commandCenterApi
      .moduleBriefs(ctl.signal)
      .then((r) => {
        setBriefs(r)
        writeCached(MC_CACHE_SLOTS.briefs, r)
      })
      .catch((e) => {
        if (e?.name !== 'AbortError') console.warn('module-briefs fetch failed', e)
      })

    commandCenterApi
      .adsInsights(ctl.signal)
      .then((r) => {
        setInsights(r)
        writeCached(MC_CACHE_SLOTS.insights, r)
      })
      .catch((e) => {
        if (e?.name !== 'AbortError') console.warn('ads-insights fetch failed', e)
      })
      .finally(() => setInsightsLoading(false))

    return () => ctl.abort()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [facilityId])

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

  // Switch between Command / Pulse / SynthReport without unmounting MC.
  // Path sync keeps the URL honest as the user tabs around so deep-links
  // continue to work and the help widget allowlist matches.
  const isSaaS = analystPath.startsWith('/saas/')
  const PATH_FOR_VIEW: Record<'command' | 'pulse' | 'synth', string> = {
    command: isSaaS ? '/saas/dashboard'    : '/home',
    pulse:   isSaaS ? '/saas/pulse'        : '/pulse',
    synth:   isSaaS ? '/saas/synth-report' : '/synth-report',
  }

  const switchView = (tab: 'command' | 'pulse' | 'synth') => {
    setActiveView(tab)
    const targetPath = PATH_FOR_VIEW[tab]
    if (window.location.pathname !== targetPath) {
      navigate(targetPath, { replace: true })
    }
  }

  // Tab clicks. Command / Pulse / SynthReport are real views — state swap,
  // no nav. URL syncs through switchView so deep-links stay honest.
  const handleTabClick = (tab: McHeaderTab) => {
    switchView(tab)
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
        activeTab={activeView}
        onTabClick={handleTabClick}
        onSearchClick={() => setPaletteOpen(true)}
        notificationSlot={notificationSlot}
        profileSlot={profileSlot}
        // Reps don't have access to Pulse / SynthReport. Disable the tabs in
        // place rather than letting the click navigate — RepGuard would
        // otherwise redirect them to /auto-dialer mid-click, which feels
        // broken. rep_admin is allowed through (matches RepGuard semantics).
        disabledTabs={authApi.isRep() && !authApi.isRepAdmin() ? ['pulse', 'synth'] : undefined}
        disabledTabTitle="Not available for your role"
      />

      <McStatusStrip
        now={now}
        weather={weather}
        sourceCount={allModules.length}
        clientCount={1}
      />

      {topBanners && <div className="mc-banners">{topBanners}</div>}

      <main
        className={`mc-page${activeView === 'pulse' || activeView === 'synth' ? ' mc-page--wide' : ''}`}
      >
        {activeView === 'pulse' ? (
          <McPulseView analystPath={analystPath} />
        ) : activeView === 'synth' ? (
          <SynthReport />
        ) : (
          <>
            <McHeroV2
              userFirstName={userFirstName}
              analystPath={analystPath}
              sob={sob}
              sobLoading={sobLoading}
              insights={insights}
              insightsLoading={insightsLoading}
              onOpenPulse={() => switchView('pulse')}
            />
            <McModulesGrid
              sections={sections}
              onModuleClick={handleModuleClick}
              briefs={briefs}
              moduleMetrics={sob?.module_metrics}
            />
          </>
        )}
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
