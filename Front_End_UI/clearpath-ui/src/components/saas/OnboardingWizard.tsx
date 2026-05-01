import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { X, Check, ChevronRight, Building2, Link2, Users, BarChart3 } from 'lucide-react'
import { saasApi } from '../../services/saasApi'

interface OnboardingStep {
  id: string
  title: string
  description: string
  icon: React.ComponentType<{ className?: string; 'aria-hidden'?: boolean }>
  action?: string
}

const STEPS: OnboardingStep[] = [
  {
    id: 'org_profile',
    title: 'Complete your profile',
    description: 'Add your organization name and basic details.',
    icon: Building2,
    action: '/saas/settings?tab=account',
  },
  {
    id: 'connect_platforms',
    title: 'Connect your platforms',
    description: 'Link Google Ads, Meta Ads, or other data sources.',
    icon: Link2,
    action: '/saas/settings?tab=connections',
  },
  {
    id: 'invite_team',
    title: 'Invite your team',
    description: 'Add team members to collaborate on your data.',
    icon: Users,
    action: '/saas/settings?tab=team',
  },
  {
    id: 'explore_dashboard',
    title: 'Explore your dashboard',
    description: 'See your data in action with AI-powered insights.',
    icon: BarChart3,
    action: '/saas/analyst',
  },
]

interface OnboardingWizardProps {
  onDismiss: () => void
}

/* OnboardingWizard — modal welcome flow shown on first dashboard visit.
 * Centered overlay with a single panel; styled with Clarion tokens so it
 * works in both dark and light modes. */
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
  if (doneSteps >= totalSteps) return null

  return (
    <div
      className="mc-onboard-wizard__scrim"
      role="dialog"
      aria-modal="true"
      aria-labelledby="mc-onboard-wizard-title"
    >
      <div className="mc-onboard-wizard">
        <header className="mc-onboard-wizard__head">
          <button
            type="button"
            onClick={handleDismiss}
            className="mc-onboard-wizard__close"
            aria-label="Dismiss onboarding"
          >
            <X className="mc-onboard-wizard__close-glyph" aria-hidden />
          </button>
          <h2 id="mc-onboard-wizard-title" className="mc-onboard-wizard__title">
            Welcome to ClarionLabs.AI
          </h2>
          <p className="mc-onboard-wizard__sub">
            Complete these steps to get the most out of your platform.
          </p>

          <div className="mc-onboard-wizard__progress-row">
            <div className="mc-onboard-wizard__progress" aria-hidden>
              <div
                className="mc-onboard-wizard__progress-fill"
                style={{ width: `${progress}%` }}
              />
            </div>
            <span className="mc-onboard-wizard__progress-pct">{progress}%</span>
          </div>
        </header>

        <ul className="mc-onboard-wizard__steps">
          {STEPS.map((step) => {
            const isDone = completedSteps.includes(step.id)
            const isSkipped = skippedSteps.includes(step.id)
            const Icon = step.icon

            if (isDone || isSkipped) {
              return (
                <li key={step.id} className="mc-onboard-wizard__step mc-onboard-wizard__step--done">
                  <div className="mc-onboard-wizard__step-icon">
                    <Check className="mc-onboard-wizard__step-glyph" aria-hidden />
                  </div>
                  <div className="mc-onboard-wizard__step-body">
                    <div className="mc-onboard-wizard__step-title">{step.title}</div>
                  </div>
                  <span className="mc-onboard-wizard__step-status">
                    {isSkipped ? 'Skipped' : 'Done'}
                  </span>
                </li>
              )
            }

            return (
              <li key={step.id} className="mc-onboard-wizard__step">
                <div className="mc-onboard-wizard__step-icon">
                  <Icon className="mc-onboard-wizard__step-glyph" aria-hidden />
                </div>
                <div className="mc-onboard-wizard__step-body">
                  <div className="mc-onboard-wizard__step-title">{step.title}</div>
                  <div className="mc-onboard-wizard__step-desc">{step.description}</div>
                </div>
                <div className="mc-onboard-wizard__step-actions">
                  <button
                    type="button"
                    onClick={() => handleSkipStep(step.id)}
                    className="mc-onboard-wizard__skip"
                  >
                    Skip
                  </button>
                  <button
                    type="button"
                    onClick={() => handleStepAction(step)}
                    className="mc-onboard-wizard__start"
                  >
                    Start <ChevronRight className="mc-onboard-wizard__start-glyph" aria-hidden />
                  </button>
                </div>
              </li>
            )
          })}
        </ul>

        <footer className="mc-onboard-wizard__foot">
          <button
            type="button"
            onClick={handleDismiss}
            className="mc-onboard-wizard__later"
          >
            I'll set up later
          </button>
        </footer>
      </div>
    </div>
  )
}
