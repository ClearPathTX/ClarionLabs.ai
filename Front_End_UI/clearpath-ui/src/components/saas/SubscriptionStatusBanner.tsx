import { useNavigate } from 'react-router-dom'
import { AlertTriangle, XCircle } from 'lucide-react'

import type { SaaSUser } from '../../services/saasApi'

interface SubscriptionStatusBannerProps {
  user: Pick<
    SaaSUser,
    'access_level' | 'subscription_status' | 'days_until_next_deadline' | 'next_deadline_at'
  > | null
}

type BannerTone = 'warn' | 'crit'

interface BannerContent {
  tone: BannerTone
  icon: React.ComponentType<{ className?: string; 'aria-hidden'?: boolean }>
  message: string
  ctaLabel: string
}

/* SubscriptionStatusBanner — renders post-trial dunning + lockout states.
 *
 * Pairs with `TrialBanner` (which handles the in-trial countdown). The two
 * are mutually exclusive at the data layer: the worker flips the org through
 * trialing → grace_period → trial_expired, so only one banner ever has a
 * non-null state at a time.
 *
 * States, mapping to `app/core/access.py`:
 *   banner_only (grace days 0–3) → amber, "trial ended, add billing"
 *   read_only   (grace days 4–7) → red, "final warning, N days to lockout"
 *   locked      (post-grace etc.) → red, "access locked"
 *   full        → renders nothing (TrialBanner handles trialing).
 *
 * Tone classes reuse the `mc-trial-banner--warn|crit` tokens already wired
 * in mission-control.css so the visual treatment matches `TrialBanner`. */
export const SubscriptionStatusBanner = ({ user }: SubscriptionStatusBannerProps) => {
  const navigate = useNavigate()

  const content = resolveContent(user)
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

function resolveContent(
  user: SubscriptionStatusBannerProps['user'],
): BannerContent | null {
  if (!user) return null

  const level = user.access_level ?? 'full'
  const days = user.days_until_next_deadline

  if (level === 'banner_only') {
    return {
      tone: 'warn',
      icon: AlertTriangle,
      message:
        days != null
          ? `Your trial has ended. Add billing in the next ${days} day${days === 1 ? '' : 's'} to keep using Clarion.`
          : 'Your trial has ended. Add billing to keep using Clarion.',
      ctaLabel: 'Add billing',
    }
  }

  if (level === 'read_only') {
    return {
      tone: 'crit',
      icon: AlertTriangle,
      message:
        days != null
          ? `Final warning — ${days} day${days === 1 ? '' : 's'} until your account locks. Add billing now to avoid interruption.`
          : 'Final warning — your account is about to lock. Add billing now to avoid interruption.',
      ctaLabel: 'Add billing',
    }
  }

  if (level === 'locked') {
    const reason =
      user.subscription_status === 'canceled'
        ? 'Your subscription was canceled.'
        : user.subscription_status === 'past_due'
          ? 'Your last payment failed.'
          : 'Access is locked.'
    return {
      tone: 'crit',
      icon: XCircle,
      message: `${reason} Add billing to restore your account.`,
      ctaLabel: 'Restore access',
    }
  }

  return null
}
