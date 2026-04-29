import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { McClarionConsole } from './McClarionConsole'
import { McStateOfBusinessRibbon } from './McStateOfBusinessRibbon'
import { McAdsInsights } from './McAdsInsights'
import {
  commandCenterApi,
  type StateOfBusinessResponse,
  type AdsInsightsResponse,
} from '../../services/commandCenterApi'

/* ============================================================
 * McHeroV2 — Command Center hero orchestrator (Clarion-led).
 * ------------------------------------------------------------
 * v2.2 layout (single column, three full-width slabs):
 *   ┌─────────────────────────────────────────────┐
 *   │ STATE-OF-BUSINESS RIBBON (ads-focused)      │
 *   ├─────────────────────────────────────────────┤
 *   │                                             │
 *   │   CLARION CONSOLE (full width — centerpiece)│
 *   │   • shimmering asker                        │
 *   │   • 6 starter chips in 3×2 grid             │
 *   │   • aura-ringed brand mark                  │
 *   │                                             │
 *   ├─────────────────────────────────────────────┤
 *   │ CLARION'S ADS INSIGHTS & RECOMMENDATIONS    │
 *   └─────────────────────────────────────────────┘
 *
 * Removed in v2.2: the right-rail Overnight Brief panel. The Console
 * now owns the full row, eliminating the visual competition with the
 * brief and giving the asker the gravity it earned in the design spec.
 *
 * Owns the two /command-center/* fetches and the parent's onAsk
 * callback. Kids get plain-data props.
 * ============================================================ */

export interface McHeroV2Props {
  /** First name from auth — drives the Console greeting. */
  userFirstName?: string
  /** Where the analyst lives — Console + chip + insight CTAs route here.
   *  Path receives a `?q=<encoded prompt>` query string. */
  analystPath: string
  /** Where the SynthReport lives — defaults to /synth-report for internal,
   *  /saas/synth-report for SaaS users. Caller chooses. */
  synthReportPath?: string
  /** State-of-business payload — passed in from MissionControl so the
   *  ribbon and the module-card metrics share a single fetch. */
  sob: StateOfBusinessResponse | null
  sobLoading: boolean
}

export function McHeroV2({
  userFirstName,
  analystPath,
  synthReportPath = '/synth-report',
  sob,
  sobLoading,
}: McHeroV2Props) {
  const navigate = useNavigate()

  const [insights, setInsights] = useState<AdsInsightsResponse | null>(null)
  const [insightsLoading, setInsightsLoading] = useState(true)

  // Hero fetches only ads-insights now. State-of-business is fetched by
  // the parent (MissionControl) and passed down as a prop so the modules
  // grid can also read its `module_metrics` field without duplicating
  // the request.
  useEffect(() => {
    const ctl = new AbortController()

    commandCenterApi
      .adsInsights(ctl.signal)
      .then((r) => setInsights(r))
      .catch((e) => {
        if (e?.name !== 'AbortError') console.warn('ads-insights fetch failed', e)
      })
      .finally(() => setInsightsLoading(false))

    return () => ctl.abort()
  }, [])

  // Single shared seed-Clarion handler — every chip / starter / insight /
  // action ends up here. Builds the analyst URL and navigates.
  const handleAsk = useMemo(
    () => (query: string) => {
      const q = query.trim()
      if (!q) return
      navigate(`${analystPath}?q=${encodeURIComponent(q)}`)
    },
    [analystPath, navigate]
  )

  const handleNavigate = (path: string) => {
    if (!path) return
    navigate(path)
  }

  const handleOpenSynth = () => {
    navigate(synthReportPath)
  }

  // v2.3 secondary CTA — routes to the analyst page with no prefilled
  // prompt, so users who want the full chat surface don't have to type
  // a starter first.
  const handleOpenAnalyst = () => {
    navigate(analystPath)
  }

  return (
    <section className="mc-hero-v2" aria-label="Command Center hero">
      <McStateOfBusinessRibbon
        chips={sob?.chips ?? []}
        loading={sobLoading}
        onAsk={handleAsk}
        onNavigate={handleNavigate}
      />

      <McClarionConsole
        userFirstName={userFirstName}
        starters={sob?.starters ?? []}
        loadingStarters={sobLoading}
        onAsk={handleAsk}
        onOpenAnalyst={handleOpenAnalyst}
      />

      <McAdsInsights
        data={insights}
        loading={insightsLoading}
        onAsk={handleAsk}
        onOpenSynth={handleOpenSynth}
      />
    </section>
  )
}

export default McHeroV2
