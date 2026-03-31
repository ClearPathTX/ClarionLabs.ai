import { useState, useEffect, useCallback } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  ArrowLeft, LayoutDashboard, Users, Link2, CreditCard, Settings,
  Shield, Loader2, Check, Zap, ExternalLink, Globe, Bell,
  BellRing, Clock, CheckCircle2, Palette, Database, AlertTriangle,
} from 'lucide-react'
import { saasApi } from '../../services/saasApi'
import type { BillingEvent } from '../../services/saasApi'
import { SaaSProfileButton } from '../../components/saas/SaaSProfileButton'
import { ProductTour, getAdminTourSteps } from '../../components/saas/ProductTour'
import { ContactSupportModal } from '../../components/saas/ContactSupportModal'
import { TeamPanel } from './SaaSTeamManagement'
import { ConnectionsPanel } from './SaaSConnections'

type Tab = 'overview' | 'team' | 'connections' | 'billing' | 'settings'

interface AdminOverview {
  organization: { id: string; name: string; industry: string }
  subscription: { tier: string; status: string; current_period_end: string | null; cancel_at_period_end: boolean }
  trial: { days_remaining: number | null; is_expired: boolean; is_grace: boolean; ends_at: string | null }
  members: { count: number }
  usage: { daily: Record<string, number>; monthly: Record<string, number> }
  features: string[]
  add_ons: Record<string, boolean>
}

interface OrgSettings {
  timezone: string
  notifications: {
    email_digest: boolean
    campaign_alerts: boolean
    sync_failure_alerts: boolean
    trial_alerts: boolean
  }
  data_retention: { months: number }
  branding: { primary_color: string; logo_url: string | null }
}

const TAB_CONFIG: { key: Tab; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { key: 'overview', label: 'Overview', icon: LayoutDashboard },
  { key: 'team', label: 'Team', icon: Users },
  { key: 'connections', label: 'Connections', icon: Link2 },
  { key: 'billing', label: 'Billing', icon: CreditCard },
  { key: 'settings', label: 'Settings', icon: Settings },
]

const TIMEZONES = [
  { value: 'America/New_York', label: 'Eastern (ET)' },
  { value: 'America/Chicago', label: 'Central (CT)' },
  { value: 'America/Denver', label: 'Mountain (MT)' },
  { value: 'America/Los_Angeles', label: 'Pacific (PT)' },
  { value: 'America/Anchorage', label: 'Alaska (AKT)' },
  { value: 'Pacific/Honolulu', label: 'Hawaii (HST)' },
  { value: 'UTC', label: 'UTC' },
]

const PLAN_FEATURES = [
  'Unlimited ad accounts',
  'Unlimited facilities',
  'Unlimited team members',
  'All platform connections',
  'AI Marketing Analyst',
  'CRM & Auto Dialer',
  'Real-time data sync',
  'Marketing analytics dashboard',
]

export const SaaSAdminConsole = () => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()

  // Support ?tab=billing from TrialBanner navigation
  const tabParam = searchParams.get('tab') as Tab | null
  const validTab = tabParam && TAB_CONFIG.some(t => t.key === tabParam) ? tabParam : 'overview'

  const [activeTab, setActiveTab] = useState<Tab>(validTab)
  const [overview, setOverview] = useState<AdminOverview | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [showTour, setShowTour] = useState(false)

  const handleTourCompleted = useCallback((tourId: string) => {
    saasApi.markTourCompleted(tourId).catch(() => {})
  }, [])

  // Billing state
  const [billingHistory, setBillingHistory] = useState<BillingEvent[]>([])
  const [billingLoading, setBillingLoading] = useState(false)
  const [checkoutLoading, setCheckoutLoading] = useState(false)
  const [portalLoading, setPortalLoading] = useState(false)

  // Settings state
  const [orgSettings, setOrgSettings] = useState<OrgSettings | null>(null)
  const [originalSettings, setOriginalSettings] = useState<OrgSettings | null>(null)
  const [settingsLoading, setSettingsLoading] = useState(false)
  const [settingsSaving, setSettingsSaving] = useState(false)
  const [settingsSaved, setSettingsSaved] = useState(false)
  const [settingsError, setSettingsError] = useState<string | null>(null)

  // Contact Sales modal
  const [showContactSales, setShowContactSales] = useState(false)
  const [contactSalesAddon, setContactSalesAddon] = useState('')

  // Unsaved changes dialog
  const [pendingTab, setPendingTab] = useState<Tab | null>(null)

  useEffect(() => {
    loadOverview()
  }, [])

  // Load billing data when billing tab is first opened
  useEffect(() => {
    if (activeTab === 'billing' && billingHistory.length === 0 && !billingLoading) {
      loadBillingHistory()
    }
  }, [activeTab])

  // Load settings when settings tab is first opened
  useEffect(() => {
    if (activeTab === 'settings' && !orgSettings && !settingsLoading) {
      loadSettings()
    }
  }, [activeTab])

  const loadOverview = async () => {
    try {
      const data = await saasApi.getAdminOverview()
      setOverview(data)
    } catch (err: any) {
      setError(err.message || 'Failed to load admin data')
    } finally {
      setLoading(false)
    }
  }

  const loadBillingHistory = async () => {
    setBillingLoading(true)
    try {
      const history = await saasApi.getBillingHistory()
      setBillingHistory(history)
    } catch {
      // Non-critical — just show empty
    } finally {
      setBillingLoading(false)
    }
  }

  const loadSettings = async () => {
    setSettingsLoading(true)
    setSettingsError(null)
    try {
      const data = await saasApi.getOrgSettings()
      const s = data.settings || data
      setOrgSettings(s)
      setOriginalSettings(JSON.parse(JSON.stringify(s)))
    } catch {
      setSettingsError('Failed to load organization settings. Showing defaults.')
      const defaults: OrgSettings = {
        timezone: 'America/New_York',
        notifications: { email_digest: true, campaign_alerts: true, sync_failure_alerts: true, trial_alerts: true },
        data_retention: { months: 24 },
        branding: { primary_color: '#06b6d4', logo_url: null },
      }
      setOrgSettings(defaults)
      setOriginalSettings(JSON.parse(JSON.stringify(defaults)))
    } finally {
      setSettingsLoading(false)
    }
  }

  const handleUpgrade = async () => {
    setCheckoutLoading(true)
    try {
      const { checkout_url } = await saasApi.createCheckoutSession(
        `${window.location.origin}/saas/settings?tab=billing`,
        `${window.location.origin}/saas/settings?tab=billing`,
      )
      window.location.href = checkout_url
    } catch (err: any) {
      setError(err.message || 'Failed to start checkout')
      setCheckoutLoading(false)
    }
  }

  const handleManageSubscription = async () => {
    setPortalLoading(true)
    try {
      const { portal_url } = await saasApi.createPortalSession(
        `${window.location.origin}/saas/settings?tab=billing`
      )
      window.location.href = portal_url
    } catch (err: any) {
      setError(err.message || 'Failed to open billing portal')
      setPortalLoading(false)
    }
  }

  const handleSaveSettings = async () => {
    if (!orgSettings) return
    setSettingsSaving(true)
    setSettingsSaved(false)
    try {
      await saasApi.updateOrgSettings({ settings: orgSettings })
      setOriginalSettings(JSON.parse(JSON.stringify(orgSettings)))
      setSettingsSaved(true)
      setTimeout(() => setSettingsSaved(false), 3000)
    } catch (err: any) {
      setError(err.message || 'Failed to save settings')
    } finally {
      setSettingsSaving(false)
    }
  }

  if (loading) {
    return (
      <div className="min-h-screen hexagon-bg flex items-center justify-center">
        <div className="w-12 h-12 border-4 border-cyan-500 border-t-transparent rounded-full animate-spin" />
      </div>
    )
  }

  const statusColor = (status: string) => {
    switch (status) {
      case 'active': return 'text-emerald-400 bg-emerald-500/10 border-emerald-500/30'
      case 'trialing': return 'text-cyan-400 bg-cyan-500/10 border-cyan-500/30'
      case 'trial_expired': case 'canceled': return 'text-red-400 bg-red-500/10 border-red-500/30'
      case 'past_due': return 'text-amber-400 bg-amber-500/10 border-amber-500/30'
      default: return 'text-gray-400 bg-gray-500/10 border-gray-500/30'
    }
  }

  const isSettingsDirty = orgSettings && originalSettings
    ? JSON.stringify(orgSettings) !== JSON.stringify(originalSettings)
    : false

  const isTrialingOrFree = overview?.subscription.tier === 'free' || overview?.subscription.status === 'trialing'
  const isActive = overview?.subscription.status === 'active'

  return (
    <div className="min-h-screen hexagon-bg">
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-50">
        <div className="max-w-6xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-4">
            <button onClick={() => navigate('/saas/dashboard')} className="p-2 rounded-lg hover:bg-navy-800 transition-colors">
              <ArrowLeft className="w-5 h-5 text-gray-400" />
            </button>
            <div>
              <h1 className="text-xl font-bold text-white flex items-center gap-2">
                <Shield className="w-5 h-5 text-cyan-400" />
                Admin Console
              </h1>
              <p className="text-sm text-gray-400">{overview?.organization.name}</p>
            </div>
          </div>
          <SaaSProfileButton onStartTour={() => setShowTour(true)} />
        </div>
      </header>

      {/* Product Tour */}
      {showTour && (
        <ProductTour
          steps={getAdminTourSteps()}
          tourId="admin"
          onComplete={() => setShowTour(false)}
          onDismiss={() => setShowTour(false)}
          onTourCompleted={handleTourCompleted}
        />
      )}

      <div className="max-w-6xl mx-auto px-6 py-6">
        {error && (
          <div className="mb-6 p-3 bg-red-500/10 border border-red-500/30 rounded-lg text-sm text-red-300">{error}</div>
        )}

        {/* Tab bar */}
        <div className="flex gap-1 mb-8 bg-navy-800/30 rounded-xl p-1.5 border border-navy-600/20 overflow-x-auto">
          {TAB_CONFIG.map(({ key, label, icon: Icon }) => (
            <button
              key={key}
              onClick={() => {
                if (activeTab === 'settings' && isSettingsDirty && key !== 'settings') {
                  setPendingTab(key)
                } else {
                  setActiveTab(key)
                }
              }}
              data-tour={`admin-tab-${key}`}
              className={`flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-all whitespace-nowrap ${
                activeTab === key
                  ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/30'
                  : 'text-gray-400 hover:text-white hover:bg-navy-800/50'
              }`}
            >
              <Icon className="w-4 h-4" />
              {label}
            </button>
          ))}
        </div>

        {/* ================================================================ */}
        {/* Overview Tab                                                     */}
        {/* ================================================================ */}
        {activeTab === 'overview' && overview && (
          <div className="space-y-6" data-tour="admin-overview">
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
              {/* Subscription Card */}
              <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-5">
                <div className="text-xs font-medium text-gray-400 uppercase tracking-wider mb-2">Subscription</div>
                <div className="text-lg font-bold text-white capitalize mb-1">{overview.subscription.tier}</div>
                <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium border ${statusColor(overview.subscription.status)}`}>
                  {overview.subscription.status.replace('_', ' ')}
                </span>
              </div>

              {/* Members Card */}
              <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-5">
                <div className="text-xs font-medium text-gray-400 uppercase tracking-wider mb-2">Team</div>
                <div className="text-lg font-bold text-white mb-1">{overview.members.count} members</div>
                <button onClick={() => setActiveTab('team')} className="text-xs text-cyan-400 hover:text-cyan-300">
                  Manage team
                </button>
              </div>

              {/* Trial Card */}
              {overview.trial.days_remaining !== null && (
                <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-5">
                  <div className="text-xs font-medium text-gray-400 uppercase tracking-wider mb-2">Trial</div>
                  <div className="text-lg font-bold text-white mb-1">
                    {overview.trial.is_expired ? 'Expired' : `${overview.trial.days_remaining} days left`}
                  </div>
                  <button onClick={() => setActiveTab('billing')} className="text-xs text-cyan-400 hover:text-cyan-300">
                    {overview.trial.is_expired ? 'Upgrade now' : 'View plans'}
                  </button>
                </div>
              )}

              {/* Usage Card */}
              <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-5">
                <div className="text-xs font-medium text-gray-400 uppercase tracking-wider mb-2">Monthly Usage</div>
                <div className="text-lg font-bold text-white mb-1">
                  {Object.values(overview.usage.monthly).reduce((a, b) => a + b, 0).toLocaleString()}
                </div>
                <button onClick={() => navigate('/saas/usage')} className="text-xs text-cyan-400 hover:text-cyan-300">
                  View details
                </button>
              </div>
            </div>

            {/* Add-ons */}
            <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-6">
              <h3 className="text-sm font-semibold text-white mb-4">Add-On Modules</h3>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {Object.entries(overview.add_ons).map(([key, active]) => (
                  <div key={key} className={`flex items-center justify-between px-4 py-3 rounded-lg border ${
                    active ? 'bg-emerald-500/5 border-emerald-500/20' : 'bg-navy-900/30 border-navy-600/20'
                  }`}>
                    <span className="text-sm text-white capitalize">{key.replace('_', ' ')}</span>
                    <span className={`text-xs font-medium px-2.5 py-0.5 rounded-full ${
                      active ? 'text-emerald-400 bg-emerald-500/20' : 'text-gray-500 bg-gray-500/10'
                    }`}>
                      {active ? 'Active' : 'Not Active'}
                    </span>
                  </div>
                ))}
                {Object.keys(overview.add_ons).length === 0 && (
                  <p className="text-sm text-gray-500 col-span-2">No add-on modules configured</p>
                )}
              </div>
            </div>
          </div>
        )}

        {/* ================================================================ */}
        {/* Team Tab (embedded)                                              */}
        {/* ================================================================ */}
        {activeTab === 'team' && <TeamPanel />}

        {/* ================================================================ */}
        {/* Connections Tab (embedded)                                        */}
        {/* ================================================================ */}
        {activeTab === 'connections' && <ConnectionsPanel />}

        {/* ================================================================ */}
        {/* Billing Tab                                                      */}
        {/* ================================================================ */}
        {activeTab === 'billing' && overview && (
          <div className="space-y-6">
            {/* Current Plan */}
            <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-6">
              <h3 className="text-lg font-bold text-white mb-4">Current Plan</h3>
              <div className="space-y-3">
                <div className="flex justify-between">
                  <span className="text-sm text-gray-400">Plan</span>
                  <span className="text-sm text-white font-medium capitalize">{overview.subscription.tier}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-sm text-gray-400">Status</span>
                  <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium border ${statusColor(overview.subscription.status)}`}>
                    {overview.subscription.status.replace('_', ' ')}
                  </span>
                </div>
                {overview.subscription.current_period_end && (
                  <div className="flex justify-between">
                    <span className="text-sm text-gray-400">
                      {overview.subscription.cancel_at_period_end ? 'Access Until' : 'Next Billing'}
                    </span>
                    <span className="text-sm text-white">{new Date(overview.subscription.current_period_end).toLocaleDateString()}</span>
                  </div>
                )}
                {overview.trial.days_remaining !== null && (
                  <div className="flex justify-between">
                    <span className="text-sm text-gray-400">Trial</span>
                    <span className={`text-sm font-medium ${overview.trial.is_expired ? 'text-red-400' : 'text-cyan-400'}`}>
                      {overview.trial.is_expired ? 'Expired' : `${overview.trial.days_remaining} days remaining`}
                    </span>
                  </div>
                )}
              </div>

              {/* Active subscriber — manage via Stripe portal */}
              {isActive && !isTrialingOrFree && (
                <div className="mt-6">
                  <button
                    onClick={handleManageSubscription}
                    disabled={portalLoading}
                    className="flex items-center gap-2 px-5 py-2.5 bg-cyan-500/20 text-cyan-300 text-sm font-medium rounded-lg border border-cyan-500/30 hover:bg-cyan-500/30 transition-colors disabled:opacity-50"
                  >
                    {portalLoading ? (
                      <Loader2 className="w-4 h-4 animate-spin" />
                    ) : (
                      <ExternalLink className="w-4 h-4" />
                    )}
                    Manage Subscription
                  </button>
                  <p className="text-xs text-gray-500 mt-2">Update payment method, view invoices, or cancel</p>
                </div>
              )}
            </div>

            {/* Upgrade Card (for free/trialing users) */}
            {isTrialingOrFree && (
              <div className="bg-gradient-to-br from-cyan-500/5 to-blue-500/5 border border-cyan-500/20 rounded-xl p-6">
                <div className="flex items-center gap-3 mb-4">
                  <div className="p-2 rounded-lg bg-cyan-500/10">
                    <Zap className="w-5 h-5 text-cyan-400" />
                  </div>
                  <div>
                    <h3 className="text-lg font-bold text-white">Standard Plan</h3>
                    <p className="text-sm text-gray-400">$500/month</p>
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 mb-6">
                  {PLAN_FEATURES.map((feature, i) => (
                    <div key={i} className="flex items-center gap-2 text-sm text-gray-300">
                      <CheckCircle2 className="w-4 h-4 text-cyan-400 shrink-0" />
                      {feature}
                    </div>
                  ))}
                </div>

                <button
                  onClick={handleUpgrade}
                  disabled={checkoutLoading}
                  className="w-full sm:w-auto px-8 py-3 bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-white text-sm font-bold rounded-lg transition-all disabled:opacity-50 flex items-center justify-center gap-2"
                >
                  {checkoutLoading ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <Zap className="w-4 h-4" />
                  )}
                  {checkoutLoading ? 'Redirecting to checkout...' : 'Upgrade to Standard'}
                </button>
              </div>
            )}

            {/* Add-on Modules */}
            <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-6">
              <h3 className="text-sm font-semibold text-white mb-4">Add-On Modules</h3>
              <div className="space-y-3">
                {[
                  { key: 'ben', name: 'B.E.N. (Benefits Eligibility Navigator)', desc: 'Automated insurance verification' },
                  { key: 'media_generator', name: 'Media Generator', desc: 'AI-powered ad creative generation' },
                ].map(({ key, name, desc }) => {
                  const active = overview.add_ons[key]
                  return (
                    <div key={key} className={`flex items-center justify-between px-4 py-4 rounded-lg border ${
                      active ? 'bg-emerald-500/5 border-emerald-500/20' : 'bg-navy-900/30 border-navy-600/20'
                    }`}>
                      <div>
                        <div className="text-sm font-medium text-white">{name}</div>
                        <div className="text-xs text-gray-500 mt-0.5">{desc}</div>
                      </div>
                      {active ? (
                        <span className="text-xs font-medium text-emerald-400 bg-emerald-500/20 px-2.5 py-0.5 rounded-full">Active</span>
                      ) : (
                        <button
                          onClick={() => { setContactSalesAddon(name); setShowContactSales(true) }}
                          className="text-xs text-cyan-400 hover:text-cyan-300 px-3 py-1.5 rounded-lg border border-cyan-500/20 hover:bg-cyan-500/10 transition-colors"
                        >
                          Contact Sales
                        </button>
                      )}
                    </div>
                  )
                })}
              </div>
            </div>

            {/* Billing History */}
            <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-6">
              <h3 className="text-sm font-semibold text-white mb-4">Billing History</h3>
              {billingLoading ? (
                <div className="flex items-center justify-center py-8">
                  <Loader2 className="w-5 h-5 text-gray-500 animate-spin" />
                </div>
              ) : billingHistory.length === 0 ? (
                <p className="text-sm text-gray-500 text-center py-6">No billing events yet</p>
              ) : (
                <div className="space-y-2">
                  {billingHistory.map((event) => (
                    <div key={event.id} className="flex items-center justify-between px-4 py-3 rounded-lg bg-navy-900/30 border border-navy-700/20">
                      <div>
                        <div className="text-sm text-white capitalize">{event.event_type.replace('_', ' ')}</div>
                        <div className="text-xs text-gray-500">{new Date(event.created_at).toLocaleDateString()}</div>
                      </div>
                      {event.amount_cents != null && (
                        <span className="text-sm font-medium text-white">
                          ${(event.amount_cents / 100).toFixed(2)} {event.currency?.toUpperCase()}
                        </span>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {/* ================================================================ */}
        {/* Settings Tab                                                     */}
        {/* ================================================================ */}
        {activeTab === 'settings' && (
          <div className="space-y-6">
            {settingsLoading ? (
              <div className="flex items-center justify-center py-16">
                <Loader2 className="w-8 h-8 text-gray-500 animate-spin" />
              </div>
            ) : orgSettings && (
              <>
                {/* Settings error banner */}
                {settingsError && (
                  <div className="mb-4 flex items-center gap-2 p-3 bg-amber-500/10 border border-amber-500/30 rounded-lg">
                    <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
                    <span className="text-sm text-amber-300">{settingsError}</span>
                    <button
                      onClick={() => { setSettingsError(null); loadSettings() }}
                      className="ml-auto text-xs text-cyan-400 hover:text-cyan-300"
                    >
                      Retry
                    </button>
                  </div>
                )}

                {/* Timezone */}
                <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-6">
                  <h3 className="text-sm font-semibold text-white mb-4 flex items-center gap-2">
                    <Globe className="w-4 h-4 text-cyan-400" />
                    Timezone
                  </h3>
                  <select
                    value={orgSettings.timezone}
                    onChange={(e) => setOrgSettings({ ...orgSettings, timezone: e.target.value })}
                    className="w-full max-w-xs px-4 py-2.5 bg-navy-900/50 border border-navy-600/50 rounded-lg text-white text-sm focus:border-cyan-500/50 focus:outline-none"
                  >
                    {TIMEZONES.map(tz => (
                      <option key={tz.value} value={tz.value}>{tz.label}</option>
                    ))}
                  </select>
                  <p className="text-xs text-gray-500 mt-2">Used for report scheduling and data display</p>
                </div>

                {/* Notifications */}
                <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-6">
                  <h3 className="text-sm font-semibold text-white mb-4 flex items-center gap-2">
                    <Bell className="w-4 h-4 text-cyan-400" />
                    Notifications
                  </h3>
                  <div className="space-y-4">
                    {[
                      { key: 'email_digest' as const, label: 'Email Digest', desc: 'Weekly summary of campaign performance', icon: BellRing },
                      { key: 'campaign_alerts' as const, label: 'Campaign Alerts', desc: 'Notifications when campaigns need attention', icon: Bell },
                      { key: 'sync_failure_alerts' as const, label: 'Sync Failure Alerts', desc: 'Get notified when data sync fails', icon: Clock },
                      { key: 'trial_alerts' as const, label: 'Trial Reminders', desc: 'Reminders about trial expiration', icon: Clock },
                    ].map(({ key, label, desc, icon: NotifIcon }) => (
                      <label key={key} className="flex items-start gap-4 cursor-pointer group">
                        <div className="pt-0.5">
                          <div
                            className={`w-10 h-6 rounded-full transition-colors relative cursor-pointer ${
                              orgSettings.notifications[key] ? 'bg-cyan-500' : 'bg-navy-600'
                            }`}
                            onClick={() => setOrgSettings({
                              ...orgSettings,
                              notifications: {
                                ...orgSettings.notifications,
                                [key]: !orgSettings.notifications[key],
                              },
                            })}
                          >
                            <div className={`absolute top-1 w-4 h-4 rounded-full bg-white transition-transform ${
                              orgSettings.notifications[key] ? 'translate-x-5' : 'translate-x-1'
                            }`} />
                          </div>
                        </div>
                        <div className="flex-1">
                          <div className="flex items-center gap-2">
                            <NotifIcon className="w-4 h-4 text-gray-400" />
                            <span className="text-sm font-medium text-white">{label}</span>
                          </div>
                          <p className="text-xs text-gray-500 mt-0.5">{desc}</p>
                        </div>
                      </label>
                    ))}
                  </div>
                </div>

                {/* Branding */}
                <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-6">
                  <h3 className="text-sm font-semibold text-white mb-4 flex items-center gap-2">
                    <Palette className="w-4 h-4 text-cyan-400" />
                    Branding
                  </h3>
                  <div className="space-y-4">
                    <div>
                      <label className="block text-xs font-medium text-gray-400 mb-1.5">Primary Color</label>
                      <div className="flex items-center gap-3">
                        <input
                          type="color"
                          value={orgSettings.branding.primary_color}
                          onChange={(e) => setOrgSettings({
                            ...orgSettings,
                            branding: { ...orgSettings.branding, primary_color: e.target.value },
                          })}
                          className="w-10 h-10 rounded-lg border border-navy-600/50 bg-navy-900/50 cursor-pointer"
                        />
                        <input
                          type="text"
                          value={orgSettings.branding.primary_color}
                          onChange={(e) => setOrgSettings({
                            ...orgSettings,
                            branding: { ...orgSettings.branding, primary_color: e.target.value },
                          })}
                          placeholder="#06b6d4"
                          className="w-32 px-3 py-2 bg-navy-900/50 border border-navy-600/50 rounded-lg text-white text-sm focus:border-cyan-500/50 focus:outline-none"
                        />
                      </div>
                      <p className="text-xs text-gray-500 mt-1.5">Used for branded reports and client-facing pages</p>
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-gray-400 mb-1.5">Logo URL</label>
                      <input
                        type="url"
                        value={orgSettings.branding.logo_url || ''}
                        onChange={(e) => setOrgSettings({
                          ...orgSettings,
                          branding: { ...orgSettings.branding, logo_url: e.target.value || null },
                        })}
                        placeholder="https://example.com/logo.png"
                        className="w-full max-w-md px-4 py-2.5 bg-navy-900/50 border border-navy-600/50 rounded-lg text-white text-sm focus:border-cyan-500/50 focus:outline-none"
                      />
                      <p className="text-xs text-gray-500 mt-1.5">URL to your company logo (PNG, SVG, or JPG)</p>
                    </div>
                  </div>
                </div>

                {/* Data Retention */}
                <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-6">
                  <h3 className="text-sm font-semibold text-white mb-4 flex items-center gap-2">
                    <Database className="w-4 h-4 text-cyan-400" />
                    Data Retention
                  </h3>
                  <select
                    value={orgSettings.data_retention.months}
                    onChange={(e) => setOrgSettings({
                      ...orgSettings,
                      data_retention: { months: parseInt(e.target.value) },
                    })}
                    className="w-full max-w-xs px-4 py-2.5 bg-navy-900/50 border border-navy-600/50 rounded-lg text-white text-sm focus:border-cyan-500/50 focus:outline-none"
                  >
                    <option value={6}>6 months</option>
                    <option value={12}>12 months</option>
                    <option value={24}>24 months</option>
                    <option value={36}>36 months</option>
                  </select>
                  <p className="text-xs text-gray-500 mt-2">How long historical data is retained before automatic cleanup</p>
                </div>

                {/* Save */}
                <div className="flex items-center gap-3">
                  <button
                    onClick={handleSaveSettings}
                    disabled={settingsSaving}
                    className="px-6 py-2.5 bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-white text-sm font-semibold rounded-lg transition-all disabled:opacity-50 flex items-center gap-2"
                  >
                    {settingsSaving ? (
                      <Loader2 className="w-4 h-4 animate-spin" />
                    ) : settingsSaved ? (
                      <Check className="w-4 h-4" />
                    ) : null}
                    {settingsSaving ? 'Saving...' : settingsSaved ? 'Saved!' : 'Save Settings'}
                  </button>
                  {settingsSaved && (
                    <span className="text-sm text-emerald-400">Settings saved successfully</span>
                  )}
                </div>
              </>
            )}
          </div>
        )}
      </div>

      {/* Unsaved changes dialog */}
      {pendingTab && (
        <div className="fixed inset-0 z-[100] flex items-center justify-center bg-black/50 backdrop-blur-sm">
          <div className="w-full max-w-sm mx-4 bg-navy-900 border border-navy-600/50 rounded-xl p-6 shadow-2xl">
            <h3 className="text-white font-semibold mb-2">Unsaved Changes</h3>
            <p className="text-sm text-gray-400 mb-5">
              You have unsaved settings changes. Do you want to discard them?
            </p>
            <div className="flex items-center gap-3 justify-end">
              <button
                onClick={() => setPendingTab(null)}
                className="px-4 py-2 text-sm text-gray-400 hover:text-white rounded-lg hover:bg-navy-800 transition-colors"
              >
                Stay
              </button>
              <button
                onClick={() => {
                  if (originalSettings) setOrgSettings(JSON.parse(JSON.stringify(originalSettings)))
                  setActiveTab(pendingTab)
                  setPendingTab(null)
                }}
                className="px-4 py-2 text-sm font-medium text-white bg-red-500/20 border border-red-500/30 rounded-lg hover:bg-red-500/30 transition-colors"
              >
                Discard Changes
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Contact Sales modal */}
      {showContactSales && (
        <ContactSupportModal
          onClose={() => setShowContactSales(false)}
          initialSubject={`Add-on inquiry: ${contactSalesAddon}`}
          initialCategory="Billing Question"
        />
      )}
    </div>
  )
}
