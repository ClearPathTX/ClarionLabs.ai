import { useNavigate } from 'react-router-dom'
import { Clock, AlertTriangle, XCircle } from 'lucide-react'

interface TrialBannerProps {
  daysRemaining: number | null
  isExpired: boolean
  isGrace?: boolean
}

type TrialBannerTone = 'info' | 'warn' | 'crit'

interface TrialBannerContent {
  tone: TrialBannerTone
  icon: React.ComponentType<{ className?: string; 'aria-hidden'?: boolean }>
  message: string
  ctaLabel: string
}

/* TrialBanner — page-chrome strip rendered above the Mission Control hero
 * via the topBanners slot. Three tones map to the Clarion status tokens
 * (info → --accent, warn → --warn, crit → --crit), so colors flip cleanly
 * with the dark/light theme. The banner is dismissable only by upgrading
 * or by the trial state changing on the server. */
export const TrialBanner = ({ daysRemaining, isExpired, isGrace }: TrialBannerProps) => {
  const navigate = useNavigate()

  const content = resolveContent({ daysRemaining, isExpired, isGrace })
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
  isExpired,
  isGrace,
}: TrialBannerProps): TrialBannerContent | null {
  if (daysRemaining === null && !isExpired) return null

  if (isExpired) {
    return {
      tone: 'crit',
      icon: XCircle,
      message: 'Your free trial has expired. Upgrade to continue using ClarionLabs.AI.',
      ctaLabel: 'Upgrade now',
    }
  }

  if (isGrace) {
    return {
      tone: 'warn',
      icon: AlertTriangle,
      message: 'Your trial has ended — you have a few days of grace access remaining.',
      ctaLabel: 'Upgrade now',
    }
  }

  if (daysRemaining !== null && daysRemaining <= 3) {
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
