import { useState, useEffect, useCallback, useRef } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { X, ChevronLeft, ChevronRight, Compass, Sparkles, Loader2 } from 'lucide-react'

// =============================================================================
// Types
// =============================================================================

export interface TourStep {
  /** data-tour attribute value on the target element */
  target: string
  /** Tooltip title */
  title: string
  /** Tooltip body text */
  content: string
  /** Preferred placement relative to the target */
  placement?: 'top' | 'bottom' | 'left' | 'right'
  /** Optional action label for a CTA button */
  actionLabel?: string
  /** Optional callback when CTA is clicked */
  onAction?: () => void
  /** Route the step lives on. If the user is not currently here when the
   *  step activates, the tour will navigate first, then wait for the target
   *  to mount before highlighting. Pass `pathname` plus optional `?query`. */
  route?: string
}

interface ProductTourProps {
  steps: TourStep[]
  tourId?: string
  onComplete: () => void
  onDismiss: () => void
  /** Optional backend sync callback — called with tourId on completion */
  onTourCompleted?: (tourId: string) => void
}

// =============================================================================
// Constants
// =============================================================================

const SPOTLIGHT_PADDING = 12
const TOOLTIP_GAP = 16
const TOUR_STORAGE_PREFIX = 'clarion_tour_'

// =============================================================================
// Helpers — per-tour localStorage + backend sync
// =============================================================================

export const isTourCompleted = (tourId: string = 'dashboard'): boolean => {
  return localStorage.getItem(`${TOUR_STORAGE_PREFIX}${tourId}`) === 'true'
}

export const markTourCompleted = (tourId: string = 'dashboard'): void => {
  localStorage.setItem(`${TOUR_STORAGE_PREFIX}${tourId}`, 'true')
}

export const resetTour = (tourId: string = 'dashboard'): void => {
  localStorage.removeItem(`${TOUR_STORAGE_PREFIX}${tourId}`)
}

/** Sync all completed tours from backend into localStorage (call once on mount) */
export const syncTourStatus = async (
  getTourStatus: () => Promise<{ tours_completed: Record<string, string> }>
): Promise<Record<string, string>> => {
  try {
    const { tours_completed } = await getTourStatus()
    for (const tourId of Object.keys(tours_completed)) {
      localStorage.setItem(`${TOUR_STORAGE_PREFIX}${tourId}`, 'true')
    }
    return tours_completed
  } catch {
    return {}
  }
}

// =============================================================================
// Component
// =============================================================================

// Match a step's `route` against the current location. The step's route can
// include a query string ("/saas/settings?tab=team"); when it does, we require
// the search params to match. When it doesn't, only the pathname matters.
const isOnStepRoute = (step: TourStep, pathname: string, search: string): boolean => {
  if (!step.route) return true
  const [path, query] = step.route.split('?')
  if (pathname !== path) return false
  if (!query) return true
  const want = new URLSearchParams(query)
  const have = new URLSearchParams(search)
  for (const [k, v] of want.entries()) {
    if (have.get(k) !== v) return false
  }
  return true
}

const TARGET_POLL_TIMEOUT_MS = 3000
const TARGET_POLL_INTERVAL_MS = 80

export const ProductTour = ({ steps, tourId = 'dashboard', onComplete, onDismiss, onTourCompleted }: ProductTourProps) => {
  const navigate = useNavigate()
  const location = useLocation()
  const [currentStep, setCurrentStep] = useState(0)
  const [targetRect, setTargetRect] = useState<DOMRect | null>(null)
  const [tooltipStyle, setTooltipStyle] = useState<React.CSSProperties>({})
  const [arrowStyle, setArrowStyle] = useState<React.CSSProperties>({})
  const [arrowDirection, setArrowDirection] = useState<'top' | 'bottom' | 'left' | 'right'>('top')
  const [isVisible, setIsVisible] = useState(false)
  // True while we're polling for the step's target anchor (or have just
  // navigated and are waiting for the new route to mount). Drives the
  // small "Loading next step…" pill so the user sees we're still working
  // instead of staring at an empty overlay.
  const [isResolving, setIsResolving] = useState(false)
  const tooltipRef = useRef<HTMLDivElement>(null)
  // Bumped each time we kick off a fresh resolution pass. Lets in-flight
  // pollers detect that they've been superseded (step changed, route changed)
  // and bail out instead of clobbering newer state.
  const resolveTokenRef = useRef(0)

  const step = steps[currentStep]
  const isFirst = currentStep === 0
  const isLast = currentStep === steps.length - 1

  // Resolve the target: navigate first if the step lives on a different route,
  // then poll the DOM for the data-tour anchor. If the anchor never mounts
  // within the timeout, give up on the spotlight and let the tooltip render
  // in fallback (centered) position so the user can read the copy and click
  // Next/Skip themselves. Never auto-advance — silently skipping steps was
  // making the whole tour rip through itself on slow page loads.
  const computePosition = useCallback(() => {
    if (!step) return

    const token = ++resolveTokenRef.current
    setIsResolving(true)

    if (step.route && !isOnStepRoute(step, location.pathname, location.search)) {
      navigate(step.route)
      // Bail — the location change will retrigger this effect, and the
      // next pass will fall through to the polling branch. Stay in the
      // "resolving" state so the loading pill keeps showing while the
      // new route mounts.
      return
    }

    const startedAt = performance.now()
    const tryFind = () => {
      // Step or route changed under us — abandon this poll cycle.
      if (token !== resolveTokenRef.current) return

      const el = document.querySelector(
        `[data-tour="${step.target}"]`
      ) as HTMLElement | null

      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'center' })
        requestAnimationFrame(() => {
          if (token !== resolveTokenRef.current) return
          setTargetRect(el.getBoundingClientRect())
          setIsResolving(false)
        })
        return
      }

      if (performance.now() - startedAt > TARGET_POLL_TIMEOUT_MS) {
        // Give up — leave targetRect null so the tooltip renders centered
        // without a spotlight, and clear the resolving state so the user
        // sees the fallback copy instead of a stuck loading pill.
        if (token === resolveTokenRef.current) setIsResolving(false)
        return
      }

      setTimeout(tryFind, TARGET_POLL_INTERVAL_MS)
    }

    tryFind()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step, currentStep, location.pathname, location.search, navigate])

  // Position the tooltip relative to target
  useEffect(() => {
    if (!tooltipRef.current) return

    const tooltip = tooltipRef.current
    const tooltipRect = tooltip.getBoundingClientRect()
    const vw = window.innerWidth
    const vh = window.innerHeight

    // No target resolved (anchor missing or still mounting) — drop the
    // tooltip in the center of the viewport with no arrow so the user can
    // still read the copy and click Next/Skip.
    if (!targetRect) {
      setTooltipStyle({
        top: Math.max(12, vh / 2 - tooltipRect.height / 2),
        left: Math.max(12, vw / 2 - tooltipRect.width / 2),
      })
      setArrowStyle({ display: 'none' })
      return
    }

    const placement = step?.placement || 'bottom'

    let top = 0
    let left = 0
    let finalPlacement = placement

    // Try preferred placement, fallback if it doesn't fit
    const placements: Array<'bottom' | 'top' | 'right' | 'left'> = [placement, 'bottom', 'top', 'right', 'left']

    for (const p of placements) {
      if (p === 'bottom') {
        top = targetRect.bottom + SPOTLIGHT_PADDING + TOOLTIP_GAP
        left = targetRect.left + targetRect.width / 2 - tooltipRect.width / 2
        if (top + tooltipRect.height < vh && left > 0 && left + tooltipRect.width < vw) {
          finalPlacement = 'bottom'
          break
        }
      }
      if (p === 'top') {
        top = targetRect.top - SPOTLIGHT_PADDING - TOOLTIP_GAP - tooltipRect.height
        left = targetRect.left + targetRect.width / 2 - tooltipRect.width / 2
        if (top > 0 && left > 0 && left + tooltipRect.width < vw) {
          finalPlacement = 'top'
          break
        }
      }
      if (p === 'right') {
        top = targetRect.top + targetRect.height / 2 - tooltipRect.height / 2
        left = targetRect.right + SPOTLIGHT_PADDING + TOOLTIP_GAP
        if (left + tooltipRect.width < vw && top > 0 && top + tooltipRect.height < vh) {
          finalPlacement = 'right'
          break
        }
      }
      if (p === 'left') {
        top = targetRect.top + targetRect.height / 2 - tooltipRect.height / 2
        left = targetRect.left - SPOTLIGHT_PADDING - TOOLTIP_GAP - tooltipRect.width
        if (left > 0 && top > 0 && top + tooltipRect.height < vh) {
          finalPlacement = 'left'
          break
        }
      }
    }

    // Clamp within viewport
    left = Math.max(12, Math.min(left, vw - tooltipRect.width - 12))
    top = Math.max(12, Math.min(top, vh - tooltipRect.height - 12))

    setTooltipStyle({ top, left })

    // Arrow positioning
    const arrowSize = 8
    let aStyle: React.CSSProperties = {}
    if (finalPlacement === 'bottom') {
      aStyle = {
        top: -arrowSize,
        left: Math.min(
          Math.max(targetRect.left + targetRect.width / 2 - left - arrowSize, 16),
          tooltipRect.width - 32
        ),
      }
      setArrowDirection('top')
    } else if (finalPlacement === 'top') {
      aStyle = {
        bottom: -arrowSize,
        left: Math.min(
          Math.max(targetRect.left + targetRect.width / 2 - left - arrowSize, 16),
          tooltipRect.width - 32
        ),
      }
      setArrowDirection('bottom')
    } else if (finalPlacement === 'right') {
      aStyle = {
        left: -arrowSize,
        top: Math.min(
          Math.max(targetRect.top + targetRect.height / 2 - top - arrowSize, 16),
          tooltipRect.height - 32
        ),
      }
      setArrowDirection('left')
    } else if (finalPlacement === 'left') {
      aStyle = {
        right: -arrowSize,
        top: Math.min(
          Math.max(targetRect.top + targetRect.height / 2 - top - arrowSize, 16),
          tooltipRect.height - 32
        ),
      }
      setArrowDirection('right')
    }
    setArrowStyle(aStyle)
  }, [targetRect, step])

  // Recompute on step change. Clear the previous target rect first so we
  // don't render a stale spotlight on the old element while the new one is
  // still resolving (especially noticeable across cross-route hops).
  useEffect(() => {
    setTargetRect(null)
    computePosition()
  }, [currentStep, computePosition])

  // Fade in on mount
  useEffect(() => {
    const t = setTimeout(() => setIsVisible(true), 50)
    return () => clearTimeout(t)
  }, [])

  // Handle resize/scroll
  useEffect(() => {
    const handleResize = () => computePosition()
    window.addEventListener('resize', handleResize)
    window.addEventListener('scroll', handleResize, true)
    return () => {
      window.removeEventListener('resize', handleResize)
      window.removeEventListener('scroll', handleResize, true)
    }
  }, [computePosition])

  // Keyboard navigation
  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        handleDismiss()
      } else if (e.key === 'ArrowRight' || e.key === 'Enter') {
        if (!isLast) handleNext()
        else handleComplete()
      } else if (e.key === 'ArrowLeft') {
        if (!isFirst) handlePrev()
      }
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [currentStep, isFirst, isLast])

  const handleNext = () => {
    setCurrentStep(prev => Math.min(prev + 1, steps.length - 1))
  }

  const handlePrev = () => {
    setCurrentStep(prev => Math.max(prev - 1, 0))
  }

  const handleComplete = () => {
    markTourCompleted(tourId)
    onTourCompleted?.(tourId)
    onComplete()
  }

  const handleDismiss = () => {
    markTourCompleted(tourId)
    onTourCompleted?.(tourId)
    onDismiss()
  }

  if (!step) return null

  // Arrow CSS class based on direction
  const arrowClasses: Record<string, string> = {
    top: 'border-l-transparent border-r-transparent border-t-transparent border-b-navy-700',
    bottom: 'border-l-transparent border-r-transparent border-b-transparent border-t-navy-700',
    left: 'border-t-transparent border-b-transparent border-l-transparent border-r-navy-700',
    right: 'border-t-transparent border-b-transparent border-r-transparent border-l-navy-700',
  }

  return (
    <div
      className={`fixed inset-0 z-[200] transition-opacity duration-300 ${
        isVisible ? 'opacity-100' : 'opacity-0'
      }`}
    >
      {/* Overlay with spotlight cutout via CSS mask */}
      <svg className="absolute inset-0 w-full h-full" style={{ pointerEvents: 'none' }}>
        <defs>
          <mask id="tour-spotlight-mask">
            <rect x="0" y="0" width="100%" height="100%" fill="white" />
            {targetRect && (
              <rect
                x={targetRect.left - SPOTLIGHT_PADDING}
                y={targetRect.top - SPOTLIGHT_PADDING}
                width={targetRect.width + SPOTLIGHT_PADDING * 2}
                height={targetRect.height + SPOTLIGHT_PADDING * 2}
                rx="12"
                ry="12"
                fill="black"
              />
            )}
          </mask>
        </defs>
        <rect
          x="0"
          y="0"
          width="100%"
          height="100%"
          fill="rgba(0, 0, 0, 0.7)"
          mask="url(#tour-spotlight-mask)"
          style={{ pointerEvents: 'auto' }}
          onClick={handleDismiss}
        />
      </svg>

      {/* Spotlight ring glow */}
      {targetRect && (
        <div
          className="absolute rounded-xl border-2 border-cyan-400/60 shadow-[0_0_30px_rgba(34,211,238,0.3)] pointer-events-none transition-all duration-300"
          style={{
            top: targetRect.top - SPOTLIGHT_PADDING,
            left: targetRect.left - SPOTLIGHT_PADDING,
            width: targetRect.width + SPOTLIGHT_PADDING * 2,
            height: targetRect.height + SPOTLIGHT_PADDING * 2,
          }}
        >
          <div className="absolute inset-0 rounded-xl bg-cyan-400/5 animate-pulse" />
        </div>
      )}

      {/* Loading pill — shown while we're navigating and/or polling for the
          step's anchor. Without it, slow page mounts look like the tour froze. */}
      {isResolving && !targetRect && (
        <div className="fixed top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 z-[202] flex items-center gap-2 px-4 py-2 rounded-full bg-navy-800/90 border border-navy-600/60 shadow-xl shadow-black/40 text-xs text-gray-300">
          <Loader2 className="w-3.5 h-3.5 text-cyan-400 animate-spin" />
          <span>Loading next step…</span>
        </div>
      )}

      {/* Tooltip — kept mounted so refs/dimensions stay valid, but hidden
          while we're still resolving the target (no spotlight to anchor to,
          and the loading pill is what the user should see instead). */}
      <div
        ref={tooltipRef}
        className={`fixed z-[201] w-80 max-w-[calc(100vw-24px)] transition-all duration-300 ${
          isResolving && !targetRect ? 'opacity-0 pointer-events-none' : ''
        }`}
        style={{
          ...tooltipStyle,
          transform: isVisible ? 'translateY(0)' : 'translateY(8px)',
        }}
      >
        <div className="relative bg-gradient-to-b from-navy-700 to-navy-800 border border-navy-500/50 rounded-2xl shadow-2xl shadow-black/40 overflow-hidden">
          {/* Top accent line */}
          <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/50 to-transparent" />

          {/* Header */}
          <div className="px-5 pt-4 pb-2 flex items-start justify-between">
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-cyan-500/20 to-blue-500/20 flex items-center justify-center shrink-0">
                <Compass className="w-4 h-4 text-cyan-400" />
              </div>
              <div>
                <h4 className="text-sm font-bold text-white leading-tight">{step.title}</h4>
                <span className="text-[10px] text-gray-500 font-medium">
                  Step {currentStep + 1} of {steps.length}
                </span>
              </div>
            </div>
            <button
              onClick={handleDismiss}
              className="p-1 rounded-lg text-gray-500 hover:text-gray-300 hover:bg-navy-600/50 transition-colors"
              title="Skip tour"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          {/* Content */}
          <div className="px-5 pb-3">
            <p className="text-xs text-gray-300 leading-relaxed">{step.content}</p>
            {!isResolving && !targetRect && (
              <p className="mt-2 text-[11px] text-amber-300/80 leading-relaxed">
                We couldn't find this section on the page — click Next to continue or Skip to exit.
              </p>
            )}
          </div>

          {/* Action button (optional) */}
          {step.actionLabel && step.onAction && (
            <div className="px-5 pb-3">
              <button
                onClick={() => {
                  step.onAction?.()
                  if (!isLast) handleNext()
                  else handleComplete()
                }}
                className="w-full flex items-center justify-center gap-2 px-4 py-2 bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-300 text-xs font-medium rounded-lg border border-cyan-500/30 transition-colors"
              >
                <Sparkles className="w-3.5 h-3.5" />
                {step.actionLabel}
              </button>
            </div>
          )}

          {/* Footer: step dots + nav */}
          <div className="px-5 pb-4 flex items-center justify-between">
            {/* Step indicator dots */}
            <div className="flex items-center gap-1.5">
              {steps.map((_, i) => (
                <button
                  key={i}
                  onClick={() => setCurrentStep(i)}
                  className={`rounded-full transition-all duration-200 ${
                    i === currentStep
                      ? 'w-5 h-1.5 bg-cyan-400'
                      : i < currentStep
                        ? 'w-1.5 h-1.5 bg-cyan-600'
                        : 'w-1.5 h-1.5 bg-navy-500'
                  }`}
                />
              ))}
            </div>

            {/* Navigation buttons */}
            <div className="flex items-center gap-2">
              {!isFirst && (
                <button
                  onClick={handlePrev}
                  className="flex items-center gap-1 px-2.5 py-1.5 text-xs text-gray-400 hover:text-white rounded-lg hover:bg-navy-600/50 transition-colors"
                >
                  <ChevronLeft className="w-3.5 h-3.5" />
                  Back
                </button>
              )}
              <button
                onClick={isLast ? handleComplete : handleNext}
                className={`flex items-center gap-1 px-3 py-1.5 text-xs font-medium rounded-lg transition-colors ${
                  isLast
                    ? 'bg-gradient-to-r from-cyan-500 to-blue-500 text-white hover:from-cyan-400 hover:to-blue-400 shadow-lg shadow-cyan-500/20'
                    : 'bg-cyan-500/15 text-cyan-300 hover:bg-cyan-500/25 border border-cyan-500/30'
                }`}
              >
                {isLast ? 'Finish' : 'Next'}
                {!isLast && <ChevronRight className="w-3.5 h-3.5" />}
              </button>
            </div>
          </div>
        </div>

        {/* Arrow */}
        <div
          className={`absolute w-0 h-0 border-[8px] ${arrowClasses[arrowDirection]}`}
          style={arrowStyle}
        />
      </div>
    </div>
  )
}

// =============================================================================
// Welcome Tour - single end-to-end walkthrough across the SaaS app
// =============================================================================
// Steps are linked by `route`; ProductTour navigates between them and waits
// for each anchor to mount. Anchors are wired in:
//   command-center / ai-analyst   -> McHeroV2.tsx
//   analytics-modules             -> McModulesGrid.tsx
//   analyst-*                     -> Analyst.tsx
//   connections-services          -> SaaSConnections.tsx (ConnectionsPanel)
//   settings-tab-*                -> SaaSUnifiedSettings.tsx
//   profile-button                -> ProfileDropdown.tsx (saas variant)

export const getWelcomeTourSteps = (
  _navigate?: (path: string) => void
): TourStep[] => [
  {
    target: 'command-center',
    route: '/saas/dashboard',
    title: 'Welcome to your Command Center',
    content: 'This is your home base. State-of-business chips, the Clarion asker, and your live ad insights all live here so you can tell at a glance how the business is doing today.',
    placement: 'bottom',
  },
  {
    target: 'analytics-modules',
    route: '/saas/dashboard',
    title: 'Your modules',
    content: 'Every module you have access to lives here - Meta, Google Ads, CTM, CRM, sync, and more. The status dot on each card tells you whether it is healthy and what it is reporting today.',
    placement: 'top',
  },
  {
    target: 'ai-analyst',
    route: '/saas/dashboard',
    title: 'Meet Clarion',
    content: 'Ask Clarion anything about your campaigns or leads in plain English. It pulls live data from every platform you have connected and answers in seconds.',
    placement: 'bottom',
  },
  {
    target: 'analyst-chat-area',
    route: '/saas/analyst',
    title: 'A full conversation, not one-shot answers',
    content: 'Clarion remembers the thread. Drill in, follow up, attach a CSV - it stays in context the whole way through.',
    placement: 'bottom',
  },
  {
    target: 'analyst-suggestions',
    route: '/saas/analyst',
    title: 'Starter prompts',
    content: 'Not sure what to ask? These suggestions are tuned to whatever you have connected. Click one to dive in.',
    placement: 'top',
  },
  {
    target: 'analyst-input',
    route: '/saas/analyst',
    title: 'Ask anything',
    content: 'Type a question, paste a campaign name, or drop a file. Clarion handles cross-platform comparisons, attribution math, and KPI lookups out of the box.',
    placement: 'top',
  },
  {
    target: 'connections-services',
    route: '/saas/settings?tab=connections',
    title: 'Connect your data',
    content: 'Hook up Google Ads, GA4, Meta, Salesforce, and CTM here. Each card shows live connection health - green is syncing, yellow needs attention, red is disconnected.',
    placement: 'bottom',
  },
  {
    target: 'settings-tab-team',
    route: '/saas/settings?tab=team',
    title: 'Bring your team',
    content: 'Invite teammates by email and assign roles. Owners and admins manage settings; analysts work in Clarion and dashboards; viewers get read-only access.',
    placement: 'right',
  },
  {
    target: 'settings-tab-baa',
    route: '/saas/settings?tab=baa',
    title: 'Sign your BAA',
    content: 'Behavioral health workloads touch PHI, so we run on a signed Business Associate Agreement. Owners and admins can review and accept it from this tab.',
    placement: 'right',
  },
  {
    target: 'profile-button',
    route: '/saas/dashboard',
    title: 'You can always come back',
    content: 'Re-launch this tour anytime from the profile menu. That is also where you find Settings, the audit trail, and Logout.',
    placement: 'bottom',
  },
]

// =============================================================================
// Tour Configuration Map
// =============================================================================

export const TOUR_CONFIGS: Record<string, {
  label: string
  getSteps: (navigate?: (path: string) => void) => TourStep[]
}> = {
  welcome: { label: 'Welcome Tour', getSteps: (nav) => getWelcomeTourSteps(nav) },
}
