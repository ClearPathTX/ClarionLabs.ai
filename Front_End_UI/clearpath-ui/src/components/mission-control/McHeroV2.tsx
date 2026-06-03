import { useMemo } from 'react'
import { useNavigate } from 'react-router-dom'

import { McClarionConsole } from './McClarionConsole'
import { McStateOfBusinessRibbon } from './McStateOfBusinessRibbon'
import { McAdsInsights } from './McAdsInsights'
import {
  type StateOfBusinessResponse,
  type AdsInsightsResponse,
} from '../../services/commandCenterApi'
import { authApi } from '../../services/authApi'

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
  /** State-of-business payload — passed in from MissionControl so the
   *  ribbon and the module-card metrics share a single fetch. */
  sob: StateOfBusinessResponse | null
  sobLoading: boolean
  /** Ads-insights payload — lifted up to MissionControl so all three
   *  hero fetches fire in parallel from one place rather than serially
   *  after this component mounts. */
  insights: AdsInsightsResponse | null
  insightsLoading: boolean
  /** Switch the dashboard to the Pulse / Signal view. The signal preview
   *  slab is a teaser — every CTA on it routes here. */
  onOpenPulse: () => void
}

export function McHeroV2({
  userFirstName,
  analystPath,
  sob,
  sobLoading,
  insights,
  insightsLoading,
  onOpenPulse,
}: McHeroV2Props) {
  const navigate = useNavigate()
  const hideAdsSlabs = authApi.isRep() && !authApi.isRepAdmin()

  // Single shared seed-Clarion handler — every chip / starter / insight /
  // action ends up here. Builds the analyst URL and navigates. Optional
  // context ids (briefId / takeawayId) are forwarded as URL params so the
  // analyst page can pass them to the chat backend, which prepends the
  // referenced artifact to the system prompt for grounding.
  const handleAsk = useMemo(
    () => (
      query: string,
      ctx?: { briefId?: number | null; takeawayId?: number | null }
    ) => {
      const q = query.trim()
      if (!q) return
      const params = new URLSearchParams({ q })
      if (ctx?.briefId)    params.set('context_brief_id',    String(ctx.briefId))
      if (ctx?.takeawayId) params.set('context_takeaway_id', String(ctx.takeawayId))
      navigate(`${analystPath}?${params.toString()}`)
    },
    [analystPath, navigate]
  )

  const handleNavigate = (path: string) => {
    if (!path) return
    navigate(path)
  }

  // v2.3 secondary CTA — routes to the analyst page with no prefilled
  // prompt, so users who want the full chat surface don't have to type
  // a starter first.
  const handleOpenAnalyst = () => {
    navigate(analystPath)
  }

  return (
    <section className="mc-hero-v2" aria-label="Command Center hero" data-tour="command-center">
      {!hideAdsSlabs && (
        <McStateOfBusinessRibbon
          chips={sob?.chips ?? []}
          loading={sobLoading}
          scopeUnsupported={sob?.state === 'scope_unsupported'}
          scopeMessage={sob?.scope_message}
          onAsk={handleAsk}
          onNavigate={handleNavigate}
        />
      )}

      <div data-tour="ai-analyst">
        <McClarionConsole
          userFirstName={userFirstName}
          /* Epic 12 Phase 3.4 — surface the active facility's name in
           * the greeting line so the user understands which facility's
           * data Clarion is reading. Null = org-admin "all facilities"
           * aggregate mode (no chip rendered). */
          facilityName={sob?.facility_scope?.name ?? null}
          starters={sob?.starters ?? []}
          loadingStarters={sobLoading}
          onAsk={handleAsk}
          onOpenAnalyst={handleOpenAnalyst}
        />
      </div>

      {!hideAdsSlabs && (
        <McAdsInsights
          data={insights}
          loading={insightsLoading}
          onAsk={handleAsk}
          onOpenPulse={onOpenPulse}
        />
      )}
    </section>
  )
}

export default McHeroV2
