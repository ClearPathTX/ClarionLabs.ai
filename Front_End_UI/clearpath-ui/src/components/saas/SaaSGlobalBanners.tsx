import { useEffect, useState } from 'react'

import { saasApi } from '../../services/saasApi'
import type { SaaSUser } from '../../services/saasApi'

import { SubscriptionStatusBanner } from './SubscriptionStatusBanner'
import { TrialBanner } from './TrialBanner'

/* SaaSGlobalBanners — banner stack for non-MissionControl SaaS pages.
 *
 * The MissionControl shell mounts these via its `topBanners` slot
 * (see SaaSDashboard.tsx). Pages that render outside the shell (settings,
 * analyst, meta connect, help, usage, etc.) drop this component at the top
 * so users in `read_only` / `locked` see the dunning banner everywhere
 * they can navigate to.
 *
 * Fetches the profile on mount and refreshes when the tab regains focus —
 * cheap polling so a user who just paid sees the banner clear without a
 * hard reload. */
export const SaaSGlobalBanners = () => {
  const [user, setUser] = useState<SaaSUser | null>(null)

  useEffect(() => {
    let cancelled = false
    const load = () => {
      saasApi
        .getProfile()
        .then((profile) => {
          if (!cancelled) setUser(profile)
        })
        .catch(() => {
          // Anonymous / unauthenticated routes (e.g. /saas/login) — no banner.
          if (!cancelled) setUser(null)
        })
    }
    load()

    const onVisibility = () => {
      if (document.visibilityState === 'visible') load()
    }
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      cancelled = true
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [])

  if (!user) return null

  // Order matches the MissionControl shell: in-trial countdown above
  // dunning. Each banner self-suppresses when its state doesn't apply,
  // so only one ever renders at a time in practice.
  return (
    <>
      <TrialBanner
        daysRemaining={
          user.subscription_status === 'trialing'
            ? (user.trial_days_remaining ?? null)
            : null
        }
      />
      <SubscriptionStatusBanner user={user} />
    </>
  )
}
