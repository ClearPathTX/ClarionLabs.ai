import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  X, Check, ChevronRight, Shield, Link2, Users,
  RefreshCw, CreditCard, UserCheck, Activity, Sparkles,
} from 'lucide-react'
import { saasApi } from '../../services/saasApi'
import type { OnboardingDashboardStatus, OnboardingChecklistItem } from '../../services/saasApi'

const STEP_ICONS: Record<string, React.ComponentType<{ className?: string; 'aria-hidden'?: boolean }>> = {
  account_created: UserCheck,
  baa_accepted: Shield,
  platform_connected: Link2,
  team_invited: Users,
  first_sync_completed: RefreshCw,
  subscription_active: CreditCard,
}

interface OnboardingChecklistProps {
  onDismiss: () => void
  onStartTour?: () => void
}

/* OnboardingChecklist — page-chrome card rendered above the Mission Control
 * hero via the topBanners slot. All colors come from Clarion tokens so the
 * card adapts to dark/light mode without per-rule overrides. */
export const OnboardingChecklist = ({ onDismiss, onStartTour }: OnboardingChecklistProps) => {
  const navigate = useNavigate()
  const [data, setData] = useState<OnboardingDashboardStatus | null>(null)
  const [loading, setLoading] = useState(true)
  const [dismissing, setDismissing] = useState(false)

  useEffect(() => {
    loadStatus()
  }, [])

  const loadStatus = async () => {
    try {
      const status = await saasApi.getOnboardingDashboardStatus()
      setData(status)
    } catch {
      // Endpoint may not exist yet
    } finally {
      setLoading(false)
    }
  }

  const handleDismiss = async () => {
    setDismissing(true)
    try {
      await saasApi.dismissOnboardingDashboard()
    } catch {
      // Silently fail
    }
    onDismiss()
  }

  if (loading || !data) return null

  const { checklist, progress_percent, all_complete, integration_health } = data
  const completedCount = checklist.filter(i => i.completed).length
  const hasHealth = integration_health.total_accounts > 0

  return (
    <section className={`mc-onboard${all_complete ? ' mc-onboard--complete' : ''}`}>
      <header className="mc-onboard__head">
        <div className="mc-onboard__title">
          <div className="mc-onboard__title-icon">
            {all_complete
              ? <Sparkles className="mc-onboard__title-glyph" aria-hidden />
              : <Activity className="mc-onboard__title-glyph" aria-hidden />
            }
          </div>
          <div>
            <h3 className="mc-onboard__heading">
              {all_complete ? 'Setup complete' : 'Welcome to ClarionLabs.AI'}
            </h3>
            <p className="mc-onboard__sub">
              {all_complete
                ? 'Your workspace is ready to go.'
                : `Complete these steps to get the most out of your platform — ${completedCount} of ${checklist.length} done.`
              }
            </p>
          </div>
        </div>

        <div className="mc-onboard__head-meta">
          <span className="mc-onboard__pct">{progress_percent}%</span>
          <button
            type="button"
            onClick={handleDismiss}
            disabled={dismissing}
            className="mc-onboard__dismiss"
            title="Dismiss"
            aria-label="Dismiss onboarding checklist"
          >
            <X className="mc-onboard__dismiss-glyph" aria-hidden />
          </button>
        </div>
      </header>

      <div className="mc-onboard__progress" aria-hidden>
        <div
          className="mc-onboard__progress-fill"
          style={{ width: `${progress_percent}%` }}
        />
      </div>

      <ul className="mc-onboard__items">
        {checklist.map((item) => (
          <ChecklistItem
            key={item.id}
            item={item}
            onNavigate={(url) => {
              if (item.id === 'explore_dashboard' && onStartTour) {
                onStartTour()
                return
              }
              navigate(url)
            }}
          />
        ))}
      </ul>

      {hasHealth && (
        <footer className="mc-onboard__health">
          <div className="mc-onboard__health-l">
            <span className="mc-onboard__health-eyebrow">Integration health</span>
            <div className="mc-onboard__health-dots">
              {integration_health.healthy > 0 && (
                <HealthDot tone="ok" count={integration_health.healthy} label="Healthy" />
              )}
              {integration_health.warning > 0 && (
                <HealthDot tone="warn" count={integration_health.warning} label="Warning" />
              )}
              {integration_health.stale > 0 && (
                <HealthDot tone="warn" count={integration_health.stale} label="Stale" />
              )}
              {integration_health.failing > 0 && (
                <HealthDot tone="crit" count={integration_health.failing} label="Failing" />
              )}
            </div>
          </div>
          <button
            type="button"
            onClick={() => navigate('/saas/sync')}
            className="mc-onboard__health-link"
          >
            View details <ChevronRight className="mc-onboard__health-link-glyph" aria-hidden />
          </button>
        </footer>
      )}
    </section>
  )
}


const ChecklistItem = ({
  item,
  onNavigate,
}: {
  item: OnboardingChecklistItem
  onNavigate: (url: string) => void
}) => {
  const Icon = STEP_ICONS[item.id] || Check
  const completed = item.completed

  return (
    <li
      className={`mc-onboard__item${completed ? ' mc-onboard__item--done' : ''}`}
      onClick={() => !completed && item.action_url && onNavigate(item.action_url)}
      role={completed || !item.action_url ? undefined : 'button'}
      tabIndex={completed || !item.action_url ? undefined : 0}
      onKeyDown={(e) => {
        if (completed || !item.action_url) return
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          onNavigate(item.action_url)
        }
      }}
    >
      <div className="mc-onboard__item-icon">
        {completed
          ? <Check className="mc-onboard__item-glyph" aria-hidden />
          : <Icon className="mc-onboard__item-glyph" aria-hidden />
        }
      </div>
      <div className="mc-onboard__item-body">
        <div className="mc-onboard__item-title">{item.title}</div>
        <div className="mc-onboard__item-desc">{item.description}</div>
      </div>
      {!completed && item.action_url && (
        <span className="mc-onboard__item-cta">
          Start <ChevronRight className="mc-onboard__item-cta-glyph" aria-hidden />
        </span>
      )}
    </li>
  )
}


const HealthDot = ({
  tone,
  count,
  label,
}: {
  tone: 'ok' | 'warn' | 'crit'
  count: number
  label: string
}) => (
  <div className="mc-onboard__health-dot" data-tone={tone} title={label}>
    <span className="mc-onboard__health-dot-mark" />
    <span className="mc-onboard__health-dot-count">{count}</span>
  </div>
)
