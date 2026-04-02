import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { X, Check, ChevronRight, Building2, Link2, Users, BarChart3, Upload } from 'lucide-react'
import { saasApi } from '../../services/saasApi'

interface OnboardingStep {
  id: string
  title: string
  description: string
  icon: React.ComponentType<{ className?: string }>
  action?: string
}

const STEPS: OnboardingStep[] = [
  {
    id: 'org_profile',
    title: 'Complete Your Profile',
    description: 'Add your organization name and basic details',
    icon: Building2,
    action: '/saas/settings?tab=account',
  },
  {
    id: 'connect_platforms',
    title: 'Connect Your Platforms',
    description: 'Link Google Ads, Meta Ads, or other data sources',
    icon: Link2,
    action: '/saas/settings?tab=connections',
  },
  {
    id: 'import_leads',
    title: 'Import Leads',
    description: 'Upload your existing leads or let them sync automatically',
    icon: Upload,
  },
  {
    id: 'invite_team',
    title: 'Invite Your Team',
    description: 'Add team members to collaborate on your data',
    icon: Users,
    action: '/saas/settings?tab=team',
  },
  {
    id: 'explore_dashboard',
    title: 'Explore Your Dashboard',
    description: 'See your data in action with AI-powered insights',
    icon: BarChart3,
    action: '/saas/analyst',
  },
]

interface OnboardingWizardProps {
  onDismiss: () => void
}

export const OnboardingWizard = ({ onDismiss }: OnboardingWizardProps) => {
  const navigate = useNavigate()
  const [completedSteps, setCompletedSteps] = useState<string[]>([])
  const [skippedSteps, setSkippedSteps] = useState<string[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    loadOnboardingStatus()
  }, [])

  const loadOnboardingStatus = async () => {
    try {
      const status = await saasApi.getOnboardingStatus()
      setCompletedSteps(status.completed_steps || [])
      setSkippedSteps(status.skipped_steps || [])
    } catch {
      // If endpoint doesn't exist yet, just show empty
    } finally {
      setLoading(false)
    }
  }

  const handleCompleteStep = async (stepId: string) => {
    try {
      await saasApi.completeOnboardingStep(stepId)
      setCompletedSteps(prev => [...prev, stepId])
    } catch {
      // Silently fail
    }
  }

  const handleSkipStep = async (stepId: string) => {
    try {
      await saasApi.skipOnboardingStep(stepId)
      setSkippedSteps(prev => [...prev, stepId])
    } catch {
      // Silently fail
    }
  }

  const handleDismiss = async () => {
    try {
      await saasApi.dismissOnboarding()
    } catch {
      // Silently fail
    }
    onDismiss()
  }

  const handleStepAction = (step: OnboardingStep) => {
    handleCompleteStep(step.id)
    if (step.action) {
      navigate(step.action)
    }
  }

  const totalSteps = STEPS.length
  const doneSteps = completedSteps.length + skippedSteps.length
  const progress = totalSteps > 0 ? Math.round((doneSteps / totalSteps) * 100) : 0

  if (loading) return null

  // Don't show if all steps done
  if (doneSteps >= totalSteps) return null

  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-black/60 backdrop-blur-sm">
      <div className="w-full max-w-lg mx-4 bg-gradient-to-b from-navy-800 to-navy-900 rounded-2xl border border-navy-600/50 shadow-2xl overflow-hidden">
        {/* Header */}
        <div className="relative px-6 py-5 bg-gradient-to-r from-cyan-500/10 to-blue-500/10 border-b border-navy-600/50">
          <button
            onClick={handleDismiss}
            className="absolute top-4 right-4 p-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-navy-700/50 transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
          <h2 className="text-xl font-bold text-white">Welcome to ClarionLabs.AI</h2>
          <p className="text-sm text-gray-400 mt-1">Complete these steps to get the most out of your platform</p>

          {/* Progress bar */}
          <div className="mt-4 flex items-center gap-3">
            <div className="flex-1 h-2 bg-navy-700 rounded-full overflow-hidden">
              <div
                className="h-full bg-gradient-to-r from-cyan-500 to-blue-500 rounded-full transition-all duration-500"
                style={{ width: `${progress}%` }}
              />
            </div>
            <span className="text-xs font-medium text-gray-400">{progress}%</span>
          </div>
        </div>

        {/* Steps */}
        <div className="p-4 space-y-2 max-h-[400px] overflow-y-auto">
          {STEPS.map((step) => {
            const isDone = completedSteps.includes(step.id)
            const isSkipped = skippedSteps.includes(step.id)
            const Icon = step.icon

            if (isDone || isSkipped) {
              return (
                <div key={step.id} className="flex items-center gap-3 px-4 py-3 rounded-xl bg-navy-800/30 opacity-60">
                  <div className="w-10 h-10 rounded-xl bg-emerald-500/20 flex items-center justify-center shrink-0">
                    <Check className="w-5 h-5 text-emerald-400" />
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="text-sm font-medium text-gray-400 line-through">{step.title}</div>
                  </div>
                  <span className="text-xs text-gray-500">{isSkipped ? 'Skipped' : 'Done'}</span>
                </div>
              )
            }

            return (
              <div key={step.id} className="flex items-center gap-3 px-4 py-3 rounded-xl bg-navy-800/50 border border-navy-600/30 hover:border-cyan-500/30 transition-colors">
                <div className="w-10 h-10 rounded-xl bg-cyan-500/10 flex items-center justify-center shrink-0">
                  <Icon className="w-5 h-5 text-cyan-400" />
                </div>
                <div className="flex-1 min-w-0">
                  <div className="text-sm font-semibold text-white">{step.title}</div>
                  <div className="text-xs text-gray-400">{step.description}</div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    onClick={() => handleSkipStep(step.id)}
                    className="text-xs text-gray-500 hover:text-gray-300 transition-colors px-2 py-1"
                  >
                    Skip
                  </button>
                  <button
                    onClick={() => handleStepAction(step)}
                    className="flex items-center gap-1 px-3 py-1.5 bg-cyan-500/20 hover:bg-cyan-500/30 text-cyan-300 text-xs font-medium rounded-lg border border-cyan-500/30 transition-colors"
                  >
                    Start <ChevronRight className="w-3 h-3" />
                  </button>
                </div>
              </div>
            )
          })}
        </div>

        {/* Footer */}
        <div className="px-6 py-4 border-t border-navy-600/30 flex justify-end">
          <button
            onClick={handleDismiss}
            className="text-sm text-gray-400 hover:text-white transition-colors"
          >
            I'll set up later
          </button>
        </div>
      </div>
    </div>
  )
}
