import { useEffect, useState } from 'react'

import { MissionControl } from '../../components/mission-control/MissionControl'
import { SaaSProfileButton } from '../../components/saas/SaaSProfileButton'
import { TrialBanner } from '../../components/saas/TrialBanner'
import { SubscriptionStatusBanner } from '../../components/saas/SubscriptionStatusBanner'
import { OnboardingWizard } from '../../components/saas/OnboardingWizard'
import { OnboardingChecklist } from '../../components/saas/OnboardingChecklist'
import { ChangeWindowPicker } from '../../components/dashboard/ChangeWindowPicker'
import {
  isTourCompleted,
  syncTourStatus,
} from '../../components/saas/ProductTour'
import { useTour } from '../../contexts/TourContext'
import { saasApi } from '../../services/saasApi'
import type { SaaSUser } from '../../services/saasApi'
import { getSaasVisibleCategories } from '../../config/modules'

/* ============================================================
 * SaaSDashboard — customer-facing Command Center
 * ------------------------------------------------------------
 * Thin wrapper around MissionControl. The SaaS module config
 * and SaaSProfileButton (Settings → /saas/settings,
 * Logout → /saas/login, Audit Trail for admins, Take a Tour)
 * are bound here. SaaS-specific overlays (TrialBanner,
 * OnboardingWizard, OnboardingChecklist, ProductTour) are
 * mounted as children inside the MissionControl shell so they
 * keep their existing positioning + behavior.
 * ============================================================ */
export interface SaaSDashboardProps {
  initialView?: 'command' | 'pulse' | 'synth'
}

export const SaaSDashboard = ({ initialView = 'command' }: SaaSDashboardProps = {}) => {
  const tour = useTour()
  const [user, setUser] = useState<SaaSUser | null>(null)
  const [showOnboarding, setShowOnboarding] = useState(false)
  const [showChecklist, setShowChecklist] = useState(false)

  useEffect(() => {
    const loadData = async () => {
      try {
        const profileData = await saasApi.getProfile()
        setUser(profileData)

        const toursCompleted = await syncTourStatus(() => saasApi.getTourStatus())
        if (!toursCompleted.welcome && !isTourCompleted('welcome')) {
          setTimeout(() => tour.start('welcome'), 1500)
        }

        try {
          const dashboardStatus = await saasApi.getOnboardingDashboardStatus()
          if (dashboardStatus.show_onboarding) {
            setShowChecklist(true)
          }
        } catch {
          // Endpoint may not exist yet
        }

        try {
          const onboarding = await saasApi.getOnboardingStatus()
          if (!onboarding.wizard_dismissed && onboarding.percent_complete < 100) {
            setShowOnboarding(true)
          }
        } catch {
          // Endpoint may not exist yet
        }
      } catch (error) {
        console.error('Failed to load dashboard data:', error)
      }
    }
    loadData()
    // tour identity is stable through context; only run on mount.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const categories = getSaasVisibleCategories()
  const firstName = user?.first_name ?? user?.email?.split('@')[0] ?? 'there'

  return (
    <MissionControl
      userFirstName={firstName}
      categories={categories}
      profileSlot={<SaaSProfileButton />}
      analystPath="/saas/analyst"
      initialView={initialView}
      topBanners={
        <>
          {user && (
            <TrialBanner
              daysRemaining={
                user.subscription_status === 'trialing'
                  ? (user.trial_days_remaining ?? null)
                  : null
              }
            />
          )}
          {user && <SubscriptionStatusBanner user={user} />}
          {showChecklist && !showOnboarding && (
            <OnboardingChecklist
              onDismiss={() => setShowChecklist(false)}
            />
          )}
          {/* Phase 7 Track B3 — paired-period entry point. Sits in the
           *  banners slot above the hero so it reads as part of the page
           *  chrome alongside Trial/Onboarding banners. */}
          <ChangeWindowPicker analystPath="/saas/analyst" />
        </>
      }
    >
      {/* Modal/overlay-style children. The product tour is mounted globally
          by TourProvider in App.tsx so it can survive cross-route navigation. */}
      {showOnboarding && (
        <OnboardingWizard onDismiss={() => setShowOnboarding(false)} />
      )}
    </MissionControl>
  )
}

export default SaaSDashboard
