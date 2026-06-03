import { useCallback, useEffect, useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'
import { SettingsShell, type SettingsTabId } from './settings/SettingsShell'
import { AccountPage } from './settings/pages/AccountPage'
import { ConnectionsPage } from './settings/pages/ConnectionsPage'
import { SalesforceMappingPage } from './settings/pages/SalesforceMappingPage'
import { UsagePage } from './settings/pages/UsagePage'
import { TeamPage } from './settings/pages/TeamPage'
import { UserGroupsPage } from './settings/pages/UserGroupsPage'
import { BillingPage } from './settings/pages/BillingPage'
import { BAAPage } from './settings/pages/BAAPage'
import { OrganizationPage } from './settings/pages/OrganizationPage'
import { FacilitiesPage } from './settings/pages/FacilitiesPage'
import { BenchmarksPage } from './settings/pages/BenchmarksPage'
import { LeadTransferPage } from './settings/pages/LeadTransferPage'
import { EmailVerificationBanner } from '../components/EmailVerificationBanner'
import { authApi } from '../services/authApi'
import { useState } from 'react'

/**
 * Settings — unified shell for internal + SaaS users.
 *
 * Tab state is URL-driven via `?tab=` so deep links like `/saas/settings?tab=mappings`
 * keep working. We accept the redesigned tab ids and a small remap table for the
 * legacy ones used by `App.tsx` redirects.
 *
 * Each page is self-contained and owns its own data fetching. This file is the
 * router only.
 */

const VALID_TABS: SettingsTabId[] = [
  'account', 'connections', 'salesforce', 'usage', 'team',
  'groups', 'billing', 'baa', 'org', 'facilities', 'benchmarks', 'lead-transfer',
]

/** Map legacy tab ids (used by /saas/settings?tab=... redirects in App.tsx and elsewhere)
 *  to the redesigned ids. New code should use the canonical ids directly. */
const LEGACY_TAB_ALIASES: Record<string, SettingsTabId> = {
  mappings: 'salesforce',
  'salesforce-mapping': 'salesforce',
  'user-groups': 'groups',
  organization: 'org',
  // 'notifications' used to be its own tab — fold into Account where the
  // preview notification UI lives now.
  notifications: 'account',
  facility: 'account',
  // The Data Setup parent isn't a page itself — landing on it opens its
  // root child (Connections). Children keep their own canonical ids so
  // deep links like ?tab=benchmarks still resolve directly.
  'data-setup': 'connections',
  setup: 'connections',
}

function resolveTab(raw: string | null): SettingsTabId {
  if (!raw) return 'account'
  if (VALID_TABS.includes(raw as SettingsTabId)) return raw as SettingsTabId
  return LEGACY_TAB_ALIASES[raw] ?? 'account'
}

export const Settings = () => {
  const [searchParams, setSearchParams] = useSearchParams()
  const activeTab = useMemo(() => resolveTab(searchParams.get('tab')), [searchParams])

  const setActiveTab = useCallback((next: SettingsTabId) => {
    setSearchParams((prev) => {
      const params = new URLSearchParams(prev)
      params.set('tab', next)
      return params
    }, { replace: false })
  }, [setSearchParams])

  // Pull user identity for the Account hero + email-verification banner.
  const cachedUser = authApi.getUser()
  const [fullName, setFullName] = useState(cachedUser?.full_name || '')
  const [email, setEmail] = useState(cachedUser?.email || '')
  const [isEmailVerified, setIsEmailVerified] = useState<boolean | undefined>(
    cachedUser?.is_email_verified,
  )

  useEffect(() => {
    let cancelled = false
    authApi
      .getCurrentUser()
      .then((fresh) => {
        if (cancelled) return
        if (fresh.full_name !== undefined && !fullName) setFullName(fresh.full_name || '')
        if (fresh.email && !email) setEmail(fresh.email)
        setIsEmailVerified(fresh.is_email_verified)
      })
      .catch(() => { /* keep cached values */ })
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  return (
    <SettingsShell active={activeTab} onSelect={setActiveTab}>
      {isEmailVerified === false && activeTab === 'account' && (
        <EmailVerificationBanner email={email} isVerified={isEmailVerified} />
      )}

      {activeTab === 'account' && (
        <AccountPage
          initialFullName={fullName}
          initialEmail={email}
          isEmailVerified={isEmailVerified}
        />
      )}
      {activeTab === 'connections' && (
        <ConnectionsPage
          onGoToMapping={() => setActiveTab('salesforce')}
        />
      )}
      {activeTab === 'salesforce' && (
        <SalesforceMappingPage onGoToConnections={() => setActiveTab('connections')} />
      )}
      {activeTab === 'usage' && <UsagePage />}
      {activeTab === 'team' && <TeamPage />}
      {activeTab === 'groups' && <UserGroupsPage />}
      {activeTab === 'billing' && <BillingPage />}
      {activeTab === 'baa' && <BAAPage />}
      {activeTab === 'org' && <OrganizationPage />}
      {activeTab === 'facilities' && (
        <FacilitiesPage onGoToConnections={() => setActiveTab('connections')} />
      )}
      {activeTab === 'benchmarks' && (
        <BenchmarksPage onGoToConnections={() => setActiveTab('connections')} />
      )}
      {activeTab === 'lead-transfer' && <LeadTransferPage />}
    </SettingsShell>
  )
}

export default Settings
