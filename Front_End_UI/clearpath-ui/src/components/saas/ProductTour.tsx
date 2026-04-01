import { useState, useEffect, useCallback, useRef } from 'react'
import { X, ChevronLeft, ChevronRight, Compass, Sparkles } from 'lucide-react'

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

export const ProductTour = ({ steps, tourId = 'dashboard', onComplete, onDismiss, onTourCompleted }: ProductTourProps) => {
  const [currentStep, setCurrentStep] = useState(0)
  const [targetRect, setTargetRect] = useState<DOMRect | null>(null)
  const [tooltipStyle, setTooltipStyle] = useState<React.CSSProperties>({})
  const [arrowStyle, setArrowStyle] = useState<React.CSSProperties>({})
  const [arrowDirection, setArrowDirection] = useState<'top' | 'bottom' | 'left' | 'right'>('top')
  const [isVisible, setIsVisible] = useState(false)
  const tooltipRef = useRef<HTMLDivElement>(null)

  const step = steps[currentStep]
  const isFirst = currentStep === 0
  const isLast = currentStep === steps.length - 1

  // Find target element and compute position
  const computePosition = useCallback(() => {
    if (!step) return

    const el = document.querySelector(`[data-tour="${step.target}"]`) as HTMLElement
    if (!el) {
      // Element not found — skip to next step or finish
      if (!isLast) {
        setCurrentStep(prev => prev + 1)
      } else {
        handleComplete()
      }
      return
    }

    // Scroll element into view
    el.scrollIntoView({ behavior: 'smooth', block: 'center' })

    // Small delay to let scroll settle
    requestAnimationFrame(() => {
      const rect = el.getBoundingClientRect()
      setTargetRect(rect)
    })
  }, [step, currentStep])

  // Position the tooltip relative to target
  useEffect(() => {
    if (!targetRect || !tooltipRef.current) return

    const tooltip = tooltipRef.current
    const tooltipRect = tooltip.getBoundingClientRect()
    const vw = window.innerWidth
    const vh = window.innerHeight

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

  // Recompute on step change
  useEffect(() => {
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

      {/* Tooltip */}
      <div
        ref={tooltipRef}
        className="fixed z-[201] w-80 max-w-[calc(100vw-24px)] transition-all duration-300"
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
// Default Tour Steps for SaaS Dashboard
// =============================================================================

export const getDashboardTourSteps = (navigate: (path: string) => void): TourStep[] => [
  {
    target: 'command-center',
    title: 'Welcome to Your Command Center',
    content: 'This is your home base. From here you can access all of your marketing analytics tools, manage integrations, and get AI-powered insights.',
    placement: 'bottom',
  },
  {
    target: 'ai-analyst',
    title: 'AI Analyst — Your Data Partner',
    content: 'Ask questions about your campaigns in plain English. The AI Analyst uses Claude to analyze your Google Ads, Meta Ads, and CRM data in real-time.',
    placement: 'bottom',
    actionLabel: 'Try AI Analyst',
    onAction: () => navigate('/saas/analyst'),
  },
  {
    target: 'analytics-modules',
    title: 'Analytics & Data Modules',
    content: 'View real-time dashboards, Meta Ads performance, and data sync status. Each module gives you deep insights into a specific part of your marketing stack.',
    placement: 'top',
  },
  {
    target: 'profile-button',
    title: 'Admin Console & Settings',
    content: 'Access your admin console to manage team members, connect ad platforms (Google Ads, Meta, Salesforce), set up billing, and configure your workspace.',
    placement: 'bottom',
    actionLabel: 'Open Admin Console',
    onAction: () => navigate('/saas/settings'),
  },
]

// =============================================================================
// AI Analyst Tour Steps
// =============================================================================

export const getAnalystTourSteps = (): TourStep[] => [
  {
    target: 'analyst-chat-area',
    title: 'Conversational Analytics',
    content: 'Ask questions about your marketing data in plain English. Claude analyzes Google Ads, Meta Ads, and CRM data to give you actionable insights instantly.',
    placement: 'bottom',
  },
  {
    target: 'analyst-suggestions',
    title: 'Suggested Queries',
    content: 'Not sure where to start? Click any suggested query to jump right in. These are tailored to common questions about your connected platforms.',
    placement: 'top',
  },
  {
    target: 'analyst-input',
    title: 'Ask Anything',
    content: 'Type your question here — campaign performance, keyword analysis, lead metrics, cross-platform comparisons. You can also attach files for deeper analysis.',
    placement: 'top',
  },
]

// =============================================================================
// Admin Console Tour Steps
// =============================================================================

export const getAdminTourSteps = (): TourStep[] => [
  {
    target: 'admin-overview',
    title: 'Admin Overview',
    content: 'See your subscription plan, team member count, usage stats, and add-on modules at a glance. This is your organization\'s control panel.',
    placement: 'bottom',
  },
  {
    target: 'admin-tab-team',
    title: 'Team Management',
    content: 'Invite team members by email, assign roles (Admin, Analyst, Viewer), and manage pending invitations. Each member gets their own login.',
    placement: 'bottom',
  },
  {
    target: 'admin-tab-connections',
    title: 'Data Connections',
    content: 'Connect your Google Ads, Meta Ads, Salesforce, and other platforms. Once connected, data syncs automatically for real-time analytics.',
    placement: 'bottom',
  },
  {
    target: 'admin-tab-settings',
    title: 'Workspace Settings',
    content: 'Configure your timezone, notification preferences, and email digest settings. Changes apply to your entire organization.',
    placement: 'bottom',
  },
]

// =============================================================================
// Connections Tour Steps
// =============================================================================

export const getConnectionsTourSteps = (): TourStep[] => [
  {
    target: 'connections-services',
    title: 'Your Data Sources',
    content: 'Connect your marketing platforms here. Each service card shows its connection status — green means active and syncing, gray means not yet connected.',
    placement: 'bottom',
  },
  {
    target: 'connections-connect-btn',
    title: 'Connect a Platform',
    content: 'Click "Connect" to start connecting. Google Ads, GA4, Salesforce, and Meta Ads use OAuth \u2014 just sign in and authorize. For CTM, you\'ll enter API credentials directly.',
    placement: 'left',
  },
  {
    target: 'connections-health',
    title: 'Connection Health',
    content: 'Once connected, monitor each account\'s health status. Green = healthy, yellow = needs attention, red = connection lost. You can reconnect or disconnect at any time.',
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
  dashboard: { label: 'Dashboard Tour', getSteps: (nav) => getDashboardTourSteps(nav!) },
  analyst: { label: 'AI Analyst Tour', getSteps: () => getAnalystTourSteps() },
  admin: { label: 'Admin Console Tour', getSteps: () => getAdminTourSteps() },
  connections: { label: 'Connections Tour', getSteps: () => getConnectionsTourSteps() },
}
