import { useNavigate } from 'react-router-dom'
import { Clock, AlertTriangle } from 'lucide-react'

interface TrialBannerProps {
  daysRemaining: number | null
}

type TrialBannerTone = 'info' | 'warn'

interface TrialBannerContent {
  tone: TrialBannerTone
  icon: React.ComponentType<{ className?: string; 'aria-hidden'?: boolean }>
  message: string
  ctaLabel: string
}

/* TrialBanner — in-trial countdown strip rendered via the topBanners slot.
 *
 * Owns only the `subscription_status === 'trialing'` window. Once the trial
 * ends and the worker flips the org to `grace_period` / `trial_expired`,
 * `SubscriptionStatusBanner` takes over with the dunning + lockout copy.
 *
 * Tones map to Clarion status tokens (info → --accent, warn → --warn). */
export const TrialBanner = ({ daysRemaining }: TrialBannerProps) => {
  const navigate = useNavigate()

  const content = resolveContent({ daysRemaining })
  if (!content) return null

  const Icon = content.icon

  return (
    <div className={`mc-trial-banner mc-trial-banner--${content.tone}`} role="status">
      <div className="mc-trial-banner__inner">
        <div className="mc-trial-banner__lead">
          <Icon className="mc-trial-banner__icon" aria-hidden />
          <span className="mc-trial-banner__msg">{content.message}</span>
        </div>
        <button
          type="button"
          onClick={() => navigate('/saas/settings?tab=billing')}
          className="mc-trial-banner__cta"
        >
          {content.ctaLabel}
        </button>
      </div>
    </div>
  )
}

function resolveContent({
  daysRemaining,
}: TrialBannerProps): TrialBannerContent | null {
  if (daysRemaining === null) return null

  if (daysRemaining <= 3) {
    return {
      tone: 'warn',
      icon: AlertTriangle,
      message: `Your trial expires in ${daysRemaining} day${daysRemaining !== 1 ? 's' : ''}.`,
      ctaLabel: 'Upgrade now',
    }
  }

  return {
    tone: 'info',
    icon: Clock,
    message: `${daysRemaining} day${daysRemaining !== 1 ? 's' : ''} remaining in your free trial.`,
    ctaLabel: 'View plans',
  }
}
