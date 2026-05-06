import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { MissionControl } from '../../components/mission-control/MissionControl'
import { SaaSProfileButton } from '../../components/saas/SaaSProfileButton'
import { TrialBanner } from '../../components/saas/TrialBanner'
import { OnboardingWizard } from '../../components/saas/OnboardingWizard'
import { OnboardingChecklist } from '../../components/saas/OnboardingChecklist'
import { ChangeWindowPicker } from '../../components/dashboard/ChangeWindowPicker'
import {
  ProductTour,
  getDashboardTourSteps,
  isTourCompleted,
  syncTourStatus,
} from '../../components/saas/ProductTour'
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
  const navigate = useNavigate()
  const [user, setUser] = useState<SaaSUser | null>(null)
  const [showOnboarding, setShowOnboarding] = useState(false)
  const [showChecklist, setShowChecklist] = useState(false)
  const [showTour, setShowTour] = useState(false)

  const handleTourCompleted = useCallback((tourId: string) => {
    saasApi.markTourCompleted(tourId).catch(() => {})
  }, [])

  useEffect(() => {
    const loadData = async () => {
      try {
        const profileData = await saasApi.getProfile()
        setUser(profileData)

        const toursCompleted = await syncTourStatus(() => saasApi.getTourStatus())
        if (!toursCompleted.dashboard && !isTourCompleted('dashboard')) {
          setTimeout(() => setShowTour(true), 1500)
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
  }, [])

  const categories = getSaasVisibleCategories()
  const firstName = user?.first_name ?? user?.email?.split('@')[0] ?? 'there'

  return (
    <MissionControl
      userFirstName={firstName}
      categories={categories}
      profileSlot={
        <SaaSProfileButton
          onStartTour={() => setShowTour(true)}
          onShowChecklist={() => setShowChecklist(true)}
        />
      }
      analystPath="/saas/analyst"
      initialView={initialView}
      topBanners={
        <>
          {user && (
            <TrialBanner
              daysRemaining={user.trial_days_remaining ?? null}
              isExpired={user.is_trial_expired ?? false}
            />
          )}
          {showChecklist && !showOnboarding && (
            <OnboardingChecklist
              onDismiss={() => setShowChecklist(false)}
              onStartTour={() => setShowTour(true)}
            />
          )}
          {/* Phase 7 Track B3 — paired-period entry point. Sits in the
           *  banners slot above the hero so it reads as part of the page
           *  chrome alongside Trial/Onboarding banners. */}
          <ChangeWindowPicker analystPath="/saas/analyst" />
        </>
      }
    >
      {/* Modal/overlay-style children — wizard + tour float over the page. */}
      {showOnboarding && (
        <OnboardingWizard onDismiss={() => setShowOnboarding(false)} />
      )}

      {showTour && (
        <ProductTour
          steps={getDashboardTourSteps(navigate)}
          tourId="dashboard"
          onComplete={() => setShowTour(false)}
          onDismiss={() => setShowTour(false)}
          onTourCompleted={handleTourCompleted}
        />
      )}
    </MissionControl>
  )
}

export default SaaSDashboard
