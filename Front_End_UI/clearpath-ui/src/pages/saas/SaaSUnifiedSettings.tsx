import { useState, useEffect } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  User, Lock, Bell, Database, Save, AlertCircle, Mail, Plus, Trash2, Check, X,
  TrendingUp, Building2, Shield, DollarSign, Calendar, Edit2, Coins, Zap,
  BarChart3, Clock, ArrowLeft, Settings as SettingsIcon, Link2, Users,
  CreditCard, Loader2, ExternalLink, Globe, BellRing, Palette, CheckCircle2,
  AlertTriangle,
  ArrowRightLeft,
  UserCog,
} from 'lucide-react'
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend } from 'recharts'
import { Button } from '../../components/ui/Button'
import { Input } from '../../components/ui/Input'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../../components/ui/Select'
import { ClarionMark } from '../../components/brand/ClarionMark'
import { SaaSProfileButton } from '../../components/saas/SaaSProfileButton'
import { ContactSupportModal } from '../../components/saas/ContactSupportModal'
import { TeamPanel } from './SaaSTeamManagement'
import { UserGroupsPanel, MyGroupsPanel } from './SaaSUserGroups'
import { ConnectionsPanel } from './SaaSConnections'
import { SalesforceMappingPanel } from './SalesforceMappingWizard'
import { saasApi } from '../../services/saasApi'
import type { BillingEvent } from '../../services/saasApi'
import notificationApi, { type EmailPreference, type CampaignAlert, type CampaignOption } from '../../services/notificationApi'
import * as tokenUsageApi from '../../services/tokenUsageApi'
import type { TokenUsageSummary, EndpointUsage, DailyUsage } from '../../services/tokenUsageApi'
import { API_URL } from '../../config'
import { DataExportButton } from '../../components/settings/DataExportButton'
import { TimezoneSelect } from '../../components/settings/TimezoneSelect'
import { EmailVerificationBanner } from '../../components/EmailVerificationBanner'
import { PasswordStrengthMeter } from '../../components/ui/PasswordStrengthMeter'
import { validatePassword } from '../../lib/passwordValidation'
import { TIMEZONES, DEFAULT_TIMEZONE } from '../../constants/timezones'
import { usePreferences } from '../../hooks/usePreferences'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

type TabType = 'account' | 'facility' | 'connections' | 'mappings' | 'preferences' | 'usage' | 'team' | 'user-groups' | 'billing' | 'organization'

interface FacilitySettings {
  facility_name: string | null
  facility_npi: string | null
  facility_taxonomy: string | null
  facility_address: string | null
  facility_phone: string | null
  facility_tax_id: string | null
  facility_service_codes: string[] | null
  is_configured: boolean
}

interface FacilityServiceRate {
  id: string; service_code: string; service_name: string; service_category: string
  daily_rate: number; typical_stay_days: number | null; min_stay_days: number | null
  max_stay_days: number | null; is_active: boolean; requires_prior_auth: boolean
}

interface OrgSettings {
  timezone: string
  notifications: { email_digest: boolean; campaign_alerts: boolean; sync_failure_alerts: boolean; trial_alerts: boolean }
  data_retention: { months: number }
  branding: { primary_color: string; logo_url: string | null }
}

interface AdminOverview {
  organization: { id: string; name: string; industry: string }
  subscription: { tier: string; status: string; current_period_end: string | null; cancel_at_period_end: boolean }
  trial: { days_remaining: number | null; is_expired: boolean; is_grace: boolean; ends_at: string | null }
  members: { count: number }
  usage: { daily: Record<string, number>; monthly: Record<string, number> }
  features: string[]
  add_ons: Record<string, boolean>
}

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const SERVICE_OPTIONS = [
  { code: 'BJ', label: 'Residential Substance Abuse', category: 'Residential' },
  { code: 'BH', label: 'Residential Psychiatric', category: 'Residential' },
  { code: '54', label: 'Long Term Care', category: 'Residential' },
  { code: 'AI', label: 'Detox / Substance Abuse Facility', category: 'Inpatient' },
  { code: 'A5', label: 'Psychiatric Inpatient', category: 'Inpatient' },
  { code: '47', label: 'Hospital Inpatient', category: 'Inpatient' },
  { code: 'AJ', label: 'Substance Abuse Outpatient', category: 'Outpatient' },
  { code: 'A7', label: 'Psychiatric Outpatient', category: 'Outpatient' },
  { code: 'A6', label: 'Psychotherapy', category: 'Outpatient' },
  { code: '48', label: 'Hospital Outpatient', category: 'Outpatient' },
  { code: '83', label: 'PHP - Substance Abuse', category: 'PHP/IOP' },
  { code: '82', label: 'PHP - Psychiatric', category: 'PHP/IOP' },
  { code: 'A8', label: 'Psychiatric Partial Hospitalization', category: 'PHP/IOP' },
  { code: 'MH', label: 'Mental Health (General)', category: 'General' },
  { code: 'AK', label: 'Substance Abuse (General)', category: 'General' },
  { code: '88', label: 'Pharmacy / MAT', category: 'General' },
  { code: '84', label: 'Rehabilitation', category: 'General' },
]

const PLAN_FEATURES = [
  'Unlimited ad accounts', 'Unlimited facilities', 'Unlimited team members',
  'All platform connections', 'Clarion AI Analyst', 'CRM & Auto Dialer',
  'Real-time data sync', 'Marketing analytics dashboard',
]

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export const SaaSUnifiedSettings = () => {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()

  // Role-based tab config
  const [userRole, setUserRole] = useState<string | null>(null)
  const isAdmin = userRole === 'owner' || userRole === 'admin'
  const isViewer = userRole === 'viewer'

  const ALL_TABS: { id: TabType; label: string; icon: React.ComponentType<{ className?: string }>; adminOnly?: boolean; hideForViewer?: boolean }[] = [
    { id: 'account', label: 'Account', icon: User },
    { id: 'connections', label: 'Connections', icon: Link2, hideForViewer: true },
    { id: 'mappings', label: 'Salesforce Mapping', icon: ArrowRightLeft, hideForViewer: true },
    { id: 'preferences', label: 'Preferences', icon: Database, hideForViewer: true },
    { id: 'usage', label: 'Usage', icon: Coins, hideForViewer: true },
    { id: 'team', label: 'Team', icon: Users, adminOnly: true },
    { id: 'user-groups', label: 'User Groups', icon: UserCog },
    { id: 'billing', label: 'Billing', icon: CreditCard, adminOnly: true },
    { id: 'organization', label: 'Organization', icon: SettingsIcon, adminOnly: true },
  ]

  const visibleTabs = ALL_TABS.filter(t => {
    if (t.adminOnly && !isAdmin) return false
    if (t.hideForViewer && isViewer) return false
    return true
  })

  // Resolve initial tab from URL
  const tabParam = searchParams.get('tab') as TabType | null
  const resolvedInitialTab = tabParam && ALL_TABS.some(t => t.id === tabParam) ? tabParam : 'account'
  const [activeTab, setActiveTab] = useState<TabType>(resolvedInitialTab)

  // Shared message state
  const [successMessage, setSuccessMessage] = useState<string | null>(null)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const clearMessages = () => { setSuccessMessage(null); setErrorMessage(null) }

  // ── Account State ──
  const [firstName, setFirstName] = useState('')
  const [lastName, setLastName] = useState('')
  const [email, setEmail] = useState('')
  const [isEmailVerified, setIsEmailVerified] = useState<boolean | undefined>(undefined)
  const [userTimezone, setUserTimezone] = useState<string>(DEFAULT_TIMEZONE)
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [isLoading, setIsLoading] = useState(false)

  // ── Preferences State — server-synced via usePreferences (Phase 2) ──
  const { prefs: userPrefs, update: updatePrefs } = usePreferences()

  // ── Email Management State ──
  const [emailPreferences, setEmailPreferences] = useState<EmailPreference[]>([])
  const [newEmailAddress, setNewEmailAddress] = useState('')
  const [isAddingEmail, setIsAddingEmail] = useState(false)

  // ── Campaign Alerts State ──
  const [campaignAlerts, setCampaignAlerts] = useState<CampaignAlert[]>([])
  const [availableCampaigns, setAvailableCampaigns] = useState<CampaignOption[]>([])
  const [showAlertForm, setShowAlertForm] = useState(false)
  const [newAlert, setNewAlert] = useState({ campaign_id: 0, campaign_name: '', alert_type: 'cost', threshold_value: 0, comparison_operator: '>', notification_method: 'both' })

  // ── Facility State ──
  const [facilitySettings, setFacilitySettings] = useState<FacilitySettings>({
    facility_name: null, facility_npi: null, facility_taxonomy: null,
    facility_address: null, facility_phone: null, facility_tax_id: null,
    facility_service_codes: null, is_configured: false,
  })
  const [isFacilityLoading, setIsFacilityLoading] = useState(false)
  const [serviceRates, setServiceRates] = useState<FacilityServiceRate[]>([])
  const [isServiceRatesLoading, setIsServiceRatesLoading] = useState(false)
  const [editingServiceId, setEditingServiceId] = useState<string | null>(null)
  const [editingRate, setEditingRate] = useState<number>(0)
  const [editingStayDays, setEditingStayDays] = useState<number>(30)

  // ── Token Usage State ──
  const [usageSummary, setUsageSummary] = useState<TokenUsageSummary | null>(null)
  const [usageByEndpoint, setUsageByEndpoint] = useState<EndpointUsage[]>([])
  const [dailyTrend, setDailyTrend] = useState<DailyUsage[]>([])
  const [usageDays, setUsageDays] = useState(30)
  const [isUsageLoading, setIsUsageLoading] = useState(false)

  // ── Admin: Billing State ──
  const [overview, setOverview] = useState<AdminOverview | null>(null)
  const [, setAdminLoading] = useState(true)
  const [billingHistory, setBillingHistory] = useState<BillingEvent[]>([])
  const [billingLoading, setBillingLoading] = useState(false)
  const [checkoutLoading, setCheckoutLoading] = useState(false)
  const [portalLoading, setPortalLoading] = useState(false)

  // ── Admin: Org Settings State ──
  const [orgSettings, setOrgSettings] = useState<OrgSettings | null>(null)
  const [, setOriginalSettings] = useState<OrgSettings | null>(null)
  const [settingsLoading, setSettingsLoading] = useState(false)
  const [settingsSaving, setSettingsSaving] = useState(false)
  const [settingsSaved, setSettingsSaved] = useState(false)
  const [settingsError, setSettingsError] = useState<string | null>(null)

  // ── Contact Sales modal ──
  const [showContactSales, setShowContactSales] = useState(false)
  const [contactSalesAddon, setContactSalesAddon] = useState('')

  // ===========================================================================
  // Effects
  // ===========================================================================

  useEffect(() => {
    saasApi.getProfile().then((profile) => {
      setFirstName(profile.first_name || '')
      setLastName(profile.last_name || '')
      setEmail(profile.email || '')
      setUserRole(profile.role || null)
      setIsEmailVerified(profile.is_email_verified)
      setUserTimezone(profile.timezone || DEFAULT_TIMEZONE)
    })
  }, [])

  // Load admin overview for billing/org tabs
  useEffect(() => {
    if (isAdmin && overview === null) {
      saasApi.getAdminOverview().then(setOverview).catch(() => {}).finally(() => setAdminLoading(false))
    } else if (!isAdmin) {
      setAdminLoading(false)
    }
  }, [isAdmin])

  // Tab-specific data loading
  useEffect(() => {
    if (activeTab === 'preferences') {
      fetchEmailPreferences()
      fetchCampaignAlerts()
      fetchAvailableCampaigns()
    } else if (activeTab === 'facility') {
      fetchFacilitySettings()
      fetchServiceRates()
    } else if (activeTab === 'usage') {
      fetchTokenUsage()
    } else if (activeTab === 'billing' && billingHistory.length === 0 && !billingLoading) {
      loadBillingHistory()
    } else if (activeTab === 'organization' && !orgSettings && !settingsLoading) {
      loadOrgSettings()
    }
  }, [activeTab, usageDays])

  // Sync tab to URL
  const handleTabChange = (tab: TabType) => {
    setActiveTab(tab)
    clearMessages()
    setSearchParams({ tab })
  }

  // ===========================================================================
  // Token Usage
  // ===========================================================================
  const fetchTokenUsage = async () => {
    setIsUsageLoading(true)
    try {
      const [summary, byEndpoint, trend] = await Promise.all([
        tokenUsageApi.getUsageSummary(usageDays),
        tokenUsageApi.getUsageByEndpoint(usageDays),
        tokenUsageApi.getDailyTrend(usageDays),
      ])
      setUsageSummary(summary)
      setUsageByEndpoint(byEndpoint)
      setDailyTrend(trend)
    } catch { setErrorMessage('Failed to load token usage data') }
    finally { setIsUsageLoading(false) }
  }

  // ===========================================================================
  // Facility
  // ===========================================================================
  const fetchFacilitySettings = async () => {
    setIsFacilityLoading(true)
    try {
      const token = localStorage.getItem('auth_token')
      const response = await fetch(`${API_URL}/auth/facility-settings`, {
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      })
      if (response.ok) setFacilitySettings(await response.json())
    } catch { /* skip */ } finally { setIsFacilityLoading(false) }
  }

  const fetchServiceRates = async () => {
    setIsServiceRatesLoading(true)
    try {
      const token = localStorage.getItem('auth_token')
      const response = await fetch(`${API_URL}/auth/facility-services`, {
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      })
      if (response.ok) setServiceRates(await response.json())
    } catch { /* skip */ } finally { setIsServiceRatesLoading(false) }
  }

  const initializeDefaultServices = async () => {
    setIsServiceRatesLoading(true); setErrorMessage(null)
    try {
      const token = localStorage.getItem('auth_token')
      const response = await fetch(`${API_URL}/auth/facility-services/initialize-defaults`, {
        method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      })
      if (response.ok) {
        await fetchServiceRates()
        setSuccessMessage('Default services created. Please set your daily rates.')
        setTimeout(() => setSuccessMessage(null), 3000)
      } else {
        const errorData = await response.json().catch(() => ({}))
        setErrorMessage(errorData.detail || `Failed to initialize services (${response.status})`)
      }
    } catch (error) { setErrorMessage('Failed to initialize services: ' + (error as Error).message) }
    finally { setIsServiceRatesLoading(false) }
  }

  const handleSaveServiceRate = async (serviceId: string) => {
    try {
      const token = localStorage.getItem('auth_token')
      const response = await fetch(`${API_URL}/auth/facility-services/${serviceId}`, {
        method: 'PUT', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ daily_rate: editingRate, typical_stay_days: editingStayDays, is_active: editingRate > 0 }),
      })
      if (response.ok) {
        await fetchServiceRates(); setEditingServiceId(null)
        setSuccessMessage('Rate saved successfully'); setTimeout(() => setSuccessMessage(null), 3000)
      }
    } catch { setErrorMessage('Failed to save rate') }
  }

  const handleDeleteService = async (serviceId: string) => {
    if (!confirm('Are you sure you want to delete this service?')) return
    try {
      const token = localStorage.getItem('auth_token')
      await fetch(`${API_URL}/auth/facility-services/${serviceId}`, { method: 'DELETE', headers: { Authorization: `Bearer ${token}` } })
      await fetchServiceRates()
    } catch { /* skip */ }
  }

  const handleSaveFacilitySettings = async () => {
    clearMessages()
    if (facilitySettings.facility_npi && !/^\d{10}$/.test(facilitySettings.facility_npi)) {
      setErrorMessage('NPI must be exactly 10 digits'); return
    }
    setIsFacilityLoading(true)
    try {
      const token = localStorage.getItem('auth_token')
      const response = await fetch(`${API_URL}/auth/facility-settings`, {
        method: 'PUT', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({
          facility_name: facilitySettings.facility_name || null,
          facility_npi: facilitySettings.facility_npi || null,
          facility_taxonomy: facilitySettings.facility_taxonomy || null,
          facility_address: facilitySettings.facility_address || null,
          facility_phone: facilitySettings.facility_phone || null,
          facility_tax_id: facilitySettings.facility_tax_id || null,
          facility_service_codes: facilitySettings.facility_service_codes || null,
        }),
      })
      if (response.ok) {
        setFacilitySettings(await response.json())
        setSuccessMessage('Facility settings saved successfully!'); setTimeout(() => setSuccessMessage(null), 3000)
      } else {
        const error = await response.json()
        setErrorMessage(error.detail || 'Failed to save facility settings')
      }
    } catch (error: any) { setErrorMessage(error.message || 'Failed to save facility settings') }
    finally { setIsFacilityLoading(false) }
  }

  // ===========================================================================
  // Email Management
  // ===========================================================================
  const fetchEmailPreferences = async () => {
    try { setEmailPreferences(await notificationApi.getEmailPreferences()) } catch { /* skip */ }
  }

  const handleAddEmail = async () => {
    clearMessages()
    if (!newEmailAddress || !newEmailAddress.includes('@')) { setErrorMessage('Please enter a valid email address'); return }
    setIsAddingEmail(true)
    try {
      await notificationApi.addEmailPreference(newEmailAddress, false)
      setSuccessMessage('Email added! Please check your inbox for verification link.')
      setNewEmailAddress(''); await fetchEmailPreferences()
      setTimeout(() => setSuccessMessage(null), 5000)
    } catch (error: any) { setErrorMessage(error.message || 'Failed to add email') }
    finally { setIsAddingEmail(false) }
  }

  const handleDeleteEmail = async (emailId: number) => {
    clearMessages()
    try {
      await notificationApi.deleteEmailPreference(emailId)
      setSuccessMessage('Email removed successfully!'); await fetchEmailPreferences()
      setTimeout(() => setSuccessMessage(null), 3000)
    } catch (error: any) { setErrorMessage(error.message || 'Failed to delete email') }
  }

  const handleToggleEmailPref = async (emailId: number, field: string, value: boolean) => {
    try {
      await notificationApi.updateEmailPreference(emailId, { [field]: value })
      setEmailPreferences(prev => prev.map(e => e.id === emailId ? { ...e, [field]: value } : e))
    } catch { setErrorMessage('Failed to update preference') }
  }

  // ===========================================================================
  // Campaign Alerts
  // ===========================================================================
  const fetchCampaignAlerts = async () => {
    try { setCampaignAlerts(await notificationApi.getCampaignAlerts()) } catch { /* skip */ }
  }
  const fetchAvailableCampaigns = async () => {
    try { setAvailableCampaigns(await notificationApi.getAvailableCampaigns()) } catch { setErrorMessage('Failed to load campaigns') }
  }

  const handleCreateAlert = async () => {
    clearMessages()
    if (!newAlert.campaign_id || newAlert.campaign_id === 0) { setErrorMessage('Please select a campaign'); return }
    if (!newAlert.threshold_value || newAlert.threshold_value <= 0) { setErrorMessage('Please enter a valid threshold value'); return }
    setIsLoading(true)
    try {
      await notificationApi.createCampaignAlert({
        campaign_id: newAlert.campaign_id, campaign_name: newAlert.campaign_name,
        alert_type: newAlert.alert_type, threshold_value: newAlert.threshold_value,
        comparison_operator: newAlert.comparison_operator, notification_method: newAlert.notification_method,
      })
      setSuccessMessage('Campaign alert created successfully!')
      setShowAlertForm(false)
      setNewAlert({ campaign_id: 0, campaign_name: '', alert_type: 'cost', threshold_value: 0, comparison_operator: '>', notification_method: 'both' })
      await fetchCampaignAlerts(); setTimeout(() => setSuccessMessage(null), 3000)
    } catch (error: any) { setErrorMessage(error.message || 'Failed to create alert') }
    finally { setIsLoading(false) }
  }

  const handleDeleteAlert = async (alertId: number) => {
    clearMessages()
    try {
      await notificationApi.deleteCampaignAlert(alertId)
      setSuccessMessage('Alert deleted successfully!'); await fetchCampaignAlerts()
      setTimeout(() => setSuccessMessage(null), 3000)
    } catch (error: any) { setErrorMessage(error.message || 'Failed to delete alert') }
  }

  const handleToggleAlert = async (alertId: number, isActive: boolean) => {
    try {
      await notificationApi.updateCampaignAlert(alertId, { is_active: !isActive })
      setCampaignAlerts(prev => prev.map(a => a.id === alertId ? { ...a, is_active: !isActive } : a))
    } catch { setErrorMessage('Failed to update alert') }
  }

  // ===========================================================================
  // Account
  // ===========================================================================
  const handleChangePassword = async () => {
    clearMessages()
    if (!currentPassword || !newPassword || !confirmPassword) { setErrorMessage('All password fields are required'); return }
    if (!validatePassword(newPassword).allMet) { setErrorMessage('New password does not meet all complexity requirements'); return }
    if (newPassword !== confirmPassword) { setErrorMessage('New passwords do not match'); return }
    setIsLoading(true)
    try {
      await saasApi.changePassword(currentPassword, newPassword)
      setSuccessMessage('Password changed successfully!')
      setCurrentPassword(''); setNewPassword(''); setConfirmPassword('')
      setTimeout(() => setSuccessMessage(null), 3000)
    } catch (error: any) { setErrorMessage(error.message || 'Failed to change password. Please check your current password.') }
    finally { setIsLoading(false) }
  }

  // Preferences auto-save via usePreferences.update() — no separate handler needed.

  // ===========================================================================
  // Admin: Billing
  // ===========================================================================
  const loadBillingHistory = async () => {
    setBillingLoading(true)
    try { setBillingHistory(await saasApi.getBillingHistory()) } catch { /* skip */ }
    finally { setBillingLoading(false) }
  }

  const handleUpgrade = async () => {
    setCheckoutLoading(true)
    try {
      const { checkout_url } = await saasApi.createCheckoutSession(
        `${window.location.origin}/saas/settings?tab=billing`,
        `${window.location.origin}/saas/settings?tab=billing`,
      )
      window.location.href = checkout_url
    } catch (err: any) { setErrorMessage(err.message || 'Failed to start checkout'); setCheckoutLoading(false) }
  }

  const handleManageSubscription = async () => {
    setPortalLoading(true)
    try {
      const { portal_url } = await saasApi.createPortalSession(
        `${window.location.origin}/saas/settings?tab=billing`
      )
      window.location.href = portal_url
    } catch (err: any) { setErrorMessage(err.message || 'Failed to open billing portal'); setPortalLoading(false) }
  }

  // ===========================================================================
  // Admin: Org Settings
  // ===========================================================================
  const loadOrgSettings = async () => {
    setSettingsLoading(true); setSettingsError(null)
    try {
      const data = await saasApi.getOrgSettings()
      const s = data.settings || data
      setOrgSettings(s); setOriginalSettings(JSON.parse(JSON.stringify(s)))
    } catch {
      setSettingsError('Failed to load organization settings. Showing defaults.')
      const defaults: OrgSettings = {
        timezone: 'America/New_York',
        notifications: { email_digest: true, campaign_alerts: true, sync_failure_alerts: true, trial_alerts: true },
        data_retention: { months: 24 },
        branding: { primary_color: '#06b6d4', logo_url: null },
      }
      setOrgSettings(defaults); setOriginalSettings(JSON.parse(JSON.stringify(defaults)))
    } finally { setSettingsLoading(false) }
  }

  const handleSaveOrgSettings = async () => {
    if (!orgSettings) return
    setSettingsSaving(true); setSettingsSaved(false)
    try {
      await saasApi.updateOrgSettings({ settings: orgSettings })
      setOriginalSettings(JSON.parse(JSON.stringify(orgSettings)))
      setSettingsSaved(true); setTimeout(() => setSettingsSaved(false), 3000)
    } catch (err: any) { setErrorMessage(err.message || 'Failed to save settings') }
    finally { setSettingsSaving(false) }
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

  const isTrialingOrFree = overview?.subscription.tier === 'free' || overview?.subscription.status === 'trialing'
  const isActive = overview?.subscription.status === 'active'

  // ===========================================================================
  // Render
  // ===========================================================================

  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-900 via-navy-800 to-navy-900">
      {/* Header */}
      <header className="bg-navy-900/80 border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-40 backdrop-blur-xl">
        <div className="max-w-6xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-4">
            <button
              onClick={() => navigate('/saas/dashboard')}
              className="flex items-center gap-3 p-2 -ml-2 hover:bg-navy-700/50 rounded-xl transition-colors group"
              title="Back to Dashboard"
            >
              <div className="relative">
                <div className="absolute -inset-1 bg-clarion-rose-soft rounded-xl opacity-30 group-hover:opacity-60 blur transition duration-300" />
                <span className="relative inline-flex"><ClarionMark size={36} /></span>
              </div>
              <ArrowLeft className="w-4 h-4 text-gray-400 group-hover:text-cyan-400 transition-colors" />
            </button>
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center">
                <SettingsIcon className="w-5 h-5 text-white" />
              </div>
              <div>
                <h1 className="text-xl font-bold text-white">Settings</h1>
                <p className="text-xs text-gray-400">Manage your account, connections & organization</p>
              </div>
            </div>
          </div>
          <SaaSProfileButton />
        </div>
      </header>

      {/* Main Content */}
      <main className="max-w-6xl mx-auto px-6 py-6">
        {successMessage && (
          <div className="mb-4 p-3 bg-emerald-500/10 border border-emerald-500/30 rounded-xl text-emerald-400 flex items-center gap-2 text-sm">
            <Check className="w-4 h-4" />
            {successMessage}
          </div>
        )}
        {errorMessage && (
          <div className="mb-4 p-3 bg-red-500/10 border border-red-500/30 rounded-xl text-red-400 flex items-center gap-2 text-sm">
            <AlertCircle className="w-4 h-4" />
            {errorMessage}
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
          {/* Sidebar Navigation */}
          <div className="lg:col-span-1">
            <div className="sticky top-24">
              <nav className="space-y-1">
                {visibleTabs.map((tab) => {
                  const Icon = tab.icon
                  return (
                    <button
                      key={tab.id}
                      onClick={() => handleTabChange(tab.id)}
                      className={`w-full flex items-center gap-3 px-4 py-3 rounded-2xl transition-all ${
                        activeTab === tab.id
                          ? 'bg-gradient-to-r from-cyan-500/20 to-blue-500/10 text-cyan-400'
                          : 'text-gray-400 hover:text-white hover:bg-white/5'
                      }`}
                    >
                      <Icon className="w-5 h-5" />
                      <span className="text-sm font-medium">{tab.label}</span>
                      {tab.adminOnly && (
                        <Shield className="w-3 h-3 text-amber-500/60 ml-auto" />
                      )}
                    </button>
                  )
                })}
              </nav>
            </div>
          </div>

          {/* Content Area */}
          <div className="lg:col-span-3 space-y-4">

            {/* ═══════════════ Account ═══════════════ */}
            {activeTab === 'account' && (
              <>
                {isEmailVerified === false && (
                  <EmailVerificationBanner email={email} isVerified={isEmailVerified} />
                )}
                <div className="bg-gradient-to-br from-navy-800/80 to-navy-900/50 rounded-3xl p-6 backdrop-blur-sm">
                  <div className="flex items-center gap-3 mb-5">
                    <div className="w-10 h-10 rounded-2xl bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center shadow-lg shadow-cyan-500/20">
                      <User className="w-5 h-5 text-white" />
                    </div>
                    <h3 className="text-lg font-semibold text-white">Profile Information</h3>
                  </div>
                  <div className="space-y-4">
                    <div className="grid grid-cols-2 gap-4">
                      <Input label="First Name" value={firstName} onChange={(e) => setFirstName(e.target.value)} placeholder="First name" />
                      <Input label="Last Name" value={lastName} onChange={(e) => setLastName(e.target.value)} placeholder="Last name" />
                    </div>
                    <Input label="Email" type="email" value={email} disabled placeholder="your@email.com" />
                    <p className="text-xs text-gray-500">Email changes require contacting support</p>
                    <TimezoneSelect
                      authMode="saas"
                      initialTimezone={userTimezone}
                      onChange={setUserTimezone}
                    />
                  </div>
                </div>

                <DataExportButton authMode="saas" />

                <div className="bg-gradient-to-br from-navy-800/80 to-navy-900/50 rounded-3xl p-6 backdrop-blur-sm">
                  <div className="flex items-center gap-3 mb-5">
                    <div className="w-10 h-10 rounded-2xl bg-gradient-to-br from-amber-500 to-orange-600 flex items-center justify-center shadow-lg shadow-amber-500/20">
                      <Lock className="w-5 h-5 text-white" />
                    </div>
                    <h3 className="text-lg font-semibold text-white">Change Password</h3>
                  </div>
                  <div className="space-y-4">
                    <Input label="Current Password" type="password" value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} placeholder="Enter current password" />
                    <Input label="New Password" type="password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} placeholder="Create a strong password" />
                    <PasswordStrengthMeter password={newPassword} />
                    <Input label="Confirm New Password" type="password" value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} placeholder="Re-enter new password" />
                    <Button onClick={handleChangePassword} isLoading={isLoading} variant="secondary" className="w-full sm:w-auto">
                      <Lock className="w-4 h-4 mr-2" />
                      Change Password
                    </Button>
                  </div>
                </div>
              </>
            )}

            {/* ═══════════════ Facility / B.E.N. ═══════════════ */}
            {activeTab === 'facility' && (
              <>
                <div className="bg-gradient-to-br from-navy-800/80 to-navy-900/50 rounded-3xl p-6 backdrop-blur-sm">
                  <div className="flex items-center gap-3 mb-6">
                    <div className="w-12 h-12 rounded-2xl bg-gradient-to-br from-purple-500 to-pink-600 flex items-center justify-center shadow-lg shadow-purple-500/20">
                      <Building2 className="w-6 h-6 text-white" />
                    </div>
                    <div>
                      <h3 className="text-lg font-semibold text-white">Facility Configuration</h3>
                      <p className="text-sm text-gray-400">Configure your facility's information for insurance eligibility checks (B.E.N.)</p>
                    </div>
                  </div>
                  <div className="space-y-6">
                    {facilitySettings.is_configured ? (
                      <div className="p-4 bg-emerald-500/10 rounded-2xl flex items-center gap-3">
                        <div className="w-10 h-10 rounded-xl bg-emerald-500/20 flex items-center justify-center">
                          <Shield className="w-5 h-5 text-emerald-400" />
                        </div>
                        <div>
                          <p className="text-emerald-400 font-medium">Facility Configured</p>
                          <p className="text-sm text-gray-400">Your facility information is set up for insurance eligibility checks.</p>
                        </div>
                      </div>
                    ) : (
                      <div className="p-4 bg-amber-500/10 rounded-2xl flex items-center gap-3">
                        <div className="w-10 h-10 rounded-xl bg-amber-500/20 flex items-center justify-center">
                          <AlertCircle className="w-5 h-5 text-amber-400" />
                        </div>
                        <div>
                          <p className="text-amber-400 font-medium">Configuration Required</p>
                          <p className="text-sm text-gray-400">Enter your facility's NPI and details to enable accurate insurance eligibility checks.</p>
                        </div>
                      </div>
                    )}

                    <div>
                      <label className="block text-sm font-medium text-gray-300 mb-2">
                        National Provider Identifier (NPI) <span className="text-red-400">*</span>
                      </label>
                      <Input
                        value={facilitySettings.facility_npi || ''}
                        onChange={(e) => setFacilitySettings({ ...facilitySettings, facility_npi: e.target.value.replace(/\D/g, '').slice(0, 10) })}
                        placeholder="10-digit NPI (e.g., 1234567890)"
                        maxLength={10}
                      />
                      <p className="text-xs text-gray-400 mt-1">
                        Your facility's 10-digit NPI number. Find it at{' '}
                        <a href="https://npiregistry.cms.hhs.gov/" target="_blank" rel="noopener noreferrer" className="text-primary-400 hover:underline">NPI Registry</a>
                      </p>
                    </div>

                    <Input label="Facility Name" value={facilitySettings.facility_name || ''} onChange={(e) => setFacilitySettings({ ...facilitySettings, facility_name: e.target.value })} placeholder="Your Rehab Center Name, LLC" />

                    <div>
                      <label className="block text-sm font-medium text-gray-300 mb-2">Provider Taxonomy Code</label>
                      <Input value={facilitySettings.facility_taxonomy || ''} onChange={(e) => setFacilitySettings({ ...facilitySettings, facility_taxonomy: e.target.value })} placeholder="e.g., 261QR0405X (Residential Substance Abuse)" />
                      <p className="text-xs text-gray-400 mt-1">Common codes: 261QR0405X (Residential Substance Abuse), 324500000X (Substance Abuse Rehab)</p>
                    </div>

                    <div>
                      <label className="block text-sm font-medium text-gray-300 mb-2">Facility Address</label>
                      <textarea value={facilitySettings.facility_address || ''} onChange={(e) => setFacilitySettings({ ...facilitySettings, facility_address: e.target.value })} placeholder={'123 Main Street\nSuite 100\nCity, State 12345'} rows={3} className="w-full px-4 py-2 bg-background border border-navy-500/50 text-white rounded-lg focus-ring resize-none" />
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      <Input label="Facility Phone" value={facilitySettings.facility_phone || ''} onChange={(e) => setFacilitySettings({ ...facilitySettings, facility_phone: e.target.value })} placeholder="(555) 123-4567" />
                      <Input label="Tax ID / EIN (Optional)" value={facilitySettings.facility_tax_id || ''} onChange={(e) => setFacilitySettings({ ...facilitySettings, facility_tax_id: e.target.value })} placeholder="12-3456789" />
                    </div>

                    <div className="pt-4 border-t border-navy-500/30">
                      <label className="block text-sm font-medium text-gray-300 mb-3">Services Offered</label>
                      <p className="text-xs text-gray-400 mb-4">Select the services your facility provides. B.E.N. will only check coverage for these services.</p>
                      {['Residential', 'Inpatient', 'Outpatient', 'PHP/IOP', 'General'].map((category) => (
                        <div key={category} className="mb-4">
                          <p className="text-xs font-medium text-gray-500 uppercase tracking-wider mb-2">{category}</p>
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                            {SERVICE_OPTIONS.filter((s) => s.category === category).map((service) => {
                              const isSelected = facilitySettings.facility_service_codes?.includes(service.code) || false
                              return (
                                <label key={service.code} className={`flex items-center gap-3 p-3 rounded-lg border cursor-pointer transition-all ${isSelected ? 'bg-primary-500/10 border-primary-500/50 text-white' : 'bg-navy-800/50 border-navy-500/30 text-gray-400 hover:border-navy-400/50'}`}>
                                  <input type="checkbox" checked={isSelected} onChange={(e) => {
                                    const currentCodes = facilitySettings.facility_service_codes || []
                                    setFacilitySettings({ ...facilitySettings, facility_service_codes: e.target.checked ? [...currentCodes, service.code] : currentCodes.filter((c) => c !== service.code) })
                                  }} className="w-4 h-4 rounded border-gray-500 bg-navy-700 text-primary-500 focus:ring-primary-500 focus:ring-offset-0" />
                                  <div className="flex-1">
                                    <span className="text-sm">{service.label}</span>
                                    <span className="text-xs text-gray-500 ml-2">({service.code})</span>
                                  </div>
                                </label>
                              )
                            })}
                          </div>
                        </div>
                      ))}
                      <p className="text-xs text-gray-400 mt-2">{facilitySettings.facility_service_codes?.length || 0} service(s) selected</p>
                    </div>

                    <Button onClick={handleSaveFacilitySettings} isLoading={isFacilityLoading} className="w-full sm:w-auto">
                      <Save className="w-4 h-4 mr-2" />
                      Save Facility Settings
                    </Button>
                  </div>
                </div>

                {/* Service Rates */}
                <div className="bg-gradient-to-br from-navy-800/80 to-navy-900/50 rounded-3xl p-6 backdrop-blur-sm">
                  <div className="flex items-center justify-between mb-6">
                    <div className="flex items-center gap-3">
                      <div className="w-12 h-12 rounded-2xl bg-gradient-to-br from-emerald-500 to-green-600 flex items-center justify-center shadow-lg shadow-emerald-500/20">
                        <DollarSign className="w-6 h-6 text-white" />
                      </div>
                      <div>
                        <h3 className="text-lg font-semibold text-white">Service Rates</h3>
                        <p className="text-sm text-gray-400">Set your daily rates to calculate patient cost estimates</p>
                      </div>
                    </div>
                    {serviceRates.length === 0 && (
                      <Button onClick={initializeDefaultServices} isLoading={isServiceRatesLoading} size="sm">
                        <Plus className="w-4 h-4 mr-2" />
                        Add Default Services
                      </Button>
                    )}
                  </div>
                  <div className="mt-5">
                    {isServiceRatesLoading ? (
                      <div className="text-center py-8 text-gray-400">
                        <div className="animate-spin w-8 h-8 border-2 border-primary-500 border-t-transparent rounded-full mx-auto mb-3"></div>
                        <p>Loading service rates...</p>
                      </div>
                    ) : serviceRates.length === 0 ? (
                      <div className="text-center py-8 text-gray-400">
                        <DollarSign className="w-12 h-12 mx-auto mb-3 opacity-50" />
                        <p>No service rates configured</p>
                        <p className="text-sm mt-1">Click "Add Default Services" to get started</p>
                      </div>
                    ) : (
                      <div className="space-y-3">
                        {serviceRates.map((service) => (
                          <div key={service.id} className={`p-4 rounded-lg border transition-all ${service.is_active ? 'bg-navy-800/50 border-navy-500/30' : 'bg-navy-800/30 border-navy-500/20 opacity-60'}`}>
                            <div className="flex items-center justify-between">
                              <div className="flex-1">
                                <div className="flex items-center gap-2 mb-1">
                                  <span className="font-medium text-white">{service.service_name}</span>
                                  <span className="px-2 py-0.5 text-xs bg-primary-500/20 text-primary-400 rounded">{service.service_code}</span>
                                  <span className="px-2 py-0.5 text-xs bg-navy-600 text-gray-300 rounded">{service.service_category}</span>
                                </div>
                                {service.requires_prior_auth && <p className="text-xs text-yellow-400">Requires Prior Auth</p>}
                              </div>
                              {editingServiceId === service.id ? (
                                <div className="flex items-center gap-3">
                                  <div className="flex items-center gap-2">
                                    <span className="text-sm text-gray-400">$</span>
                                    <input type="number" value={editingRate} onChange={(e) => setEditingRate(parseFloat(e.target.value) || 0)} className="w-24 px-2 py-1 bg-navy-700 border border-navy-500 rounded text-white text-right" placeholder="0.00" />
                                    <span className="text-sm text-gray-400">/day</span>
                                  </div>
                                  <div className="flex items-center gap-2">
                                    <Calendar className="w-4 h-4 text-gray-400" />
                                    <input type="number" value={editingStayDays} onChange={(e) => setEditingStayDays(parseInt(e.target.value) || 0)} className="w-16 px-2 py-1 bg-navy-700 border border-navy-500 rounded text-white text-right" placeholder="30" />
                                    <span className="text-sm text-gray-400">days</span>
                                  </div>
                                  <button onClick={() => handleSaveServiceRate(service.id)} className="p-1 text-green-400 hover:text-green-300"><Check className="w-5 h-5" /></button>
                                  <button onClick={() => setEditingServiceId(null)} className="p-1 text-gray-400 hover:text-gray-300"><X className="w-5 h-5" /></button>
                                </div>
                              ) : (
                                <div className="flex items-center gap-4">
                                  <div className="text-right">
                                    <p className="text-lg font-semibold text-white">${service.daily_rate.toLocaleString()}<span className="text-sm text-gray-400">/day</span></p>
                                    {service.typical_stay_days && <p className="text-xs text-gray-400">~{service.typical_stay_days} day stay = ${(service.daily_rate * service.typical_stay_days).toLocaleString()}</p>}
                                  </div>
                                  <button onClick={() => { setEditingServiceId(service.id); setEditingRate(service.daily_rate); setEditingStayDays(service.typical_stay_days || 30) }} className="p-2 text-gray-400 hover:text-primary-400 hover:bg-primary-500/10 rounded transition-colors"><Edit2 className="w-4 h-4" /></button>
                                  <button onClick={() => handleDeleteService(service.id)} className="p-2 text-gray-400 hover:text-red-400 hover:bg-red-500/10 rounded transition-colors"><Trash2 className="w-4 h-4" /></button>
                                </div>
                              )}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </>
            )}

            {/* ═══════════════ Connections ═══════════════ */}
            {activeTab === 'connections' && <ConnectionsPanel />}

            {/* ═══════════════ Salesforce Mapping ═══════════════ */}
            {activeTab === 'mappings' && <SalesforceMappingPanel />}

            {/* ═══════════════ Preferences ═══════════════ */}
            {activeTab === 'preferences' && (
              <div className="space-y-4">
                {/* Dashboard Preferences */}
                <div className="bg-gradient-to-br from-navy-800/80 to-navy-900/50 rounded-3xl p-6 backdrop-blur-sm">
                  <div className="flex items-center gap-3 mb-6">
                    <div className="w-12 h-12 rounded-2xl bg-gradient-to-br from-blue-500 to-indigo-600 flex items-center justify-center shadow-lg shadow-blue-500/20">
                      <Database className="w-6 h-6 text-white" />
                    </div>
                    <div>
                      <h3 className="text-lg font-semibold text-white">Dashboard Preferences</h3>
                      <p className="text-sm text-gray-400">Customize your dashboard experience</p>
                    </div>
                  </div>
                  <div className="space-y-6">
                    <div>
                      <label className="block text-sm font-medium text-gray-300 mb-2">Default Date Range</label>
                      <Select
                        value={userPrefs?.default_date_range ?? '30'}
                        onValueChange={(v) => updatePrefs({ default_date_range: v })}
                      >
                        <SelectTrigger className="w-full px-4 py-2 bg-background border border-navy-500/50 text-white rounded-lg focus-ring">
                          <SelectValue placeholder="Select date range" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="7">Last 7 days</SelectItem>
                          <SelectItem value="30">Last 30 days</SelectItem>
                          <SelectItem value="90">Last 90 days</SelectItem>
                          <SelectItem value="365">Last year</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                    <div>
                      <label className="block text-sm font-medium text-gray-300 mb-2">Export Format</label>
                      <Select
                        value={userPrefs?.export_format ?? 'csv'}
                        onValueChange={(v) => updatePrefs({ export_format: v })}
                      >
                        <SelectTrigger className="w-full px-4 py-2 bg-background border border-navy-500/50 text-white rounded-lg focus-ring">
                          <SelectValue placeholder="Select format" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="csv">CSV</SelectItem>
                          <SelectItem value="excel">Excel</SelectItem>
                          <SelectItem value="json">JSON</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                    <div>
                      <label className="block text-sm font-medium text-gray-300 mb-2">Language</label>
                      <Select value={userPrefs?.locale ?? 'en-US'} disabled>
                        <SelectTrigger className="w-full px-4 py-2 bg-background border border-navy-500/50 text-white rounded-lg focus-ring">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="en-US">English (United States)</SelectItem>
                        </SelectContent>
                      </Select>
                      <p className="text-xs text-gray-500 mt-2">More languages coming soon.</p>
                    </div>
                    <div className="flex items-center justify-between p-4 bg-white/5 rounded-2xl">
                      <div>
                        <div className="text-sm font-medium text-white">Auto-refresh Data</div>
                        <div className="text-xs text-gray-400">Automatically refresh dashboard data every 5 minutes</div>
                      </div>
                      <label className="relative inline-flex items-center cursor-pointer">
                        <input
                          type="checkbox"
                          checked={userPrefs?.auto_refresh ?? false}
                          onChange={(e) => updatePrefs({ auto_refresh: e.target.checked })}
                          className="sr-only peer"
                        />
                        <div className="w-11 h-6 bg-gray-700 peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-primary-500 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-primary-500"></div>
                      </label>
                    </div>
                    <div className="flex items-center justify-between p-4 bg-white/5 rounded-2xl">
                      <div>
                        <div className="text-sm font-medium text-white">Reduce motion</div>
                        <div className="text-xs text-gray-400">Minimize animations and transitions app-wide</div>
                      </div>
                      <label className="relative inline-flex items-center cursor-pointer">
                        <input
                          type="checkbox"
                          checked={userPrefs?.reduced_motion ?? false}
                          onChange={(e) => updatePrefs({ reduced_motion: e.target.checked })}
                          className="sr-only peer"
                        />
                        <div className="w-11 h-6 bg-gray-700 peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-primary-500 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-primary-500"></div>
                      </label>
                    </div>
                    <p className="text-xs text-gray-500">Preferences save automatically and follow you to other devices.</p>
                  </div>
                </div>

                {/* Email Management */}
                <div className="bg-gradient-to-br from-navy-800/80 to-navy-900/50 rounded-3xl p-6 backdrop-blur-sm">
                  <div className="flex items-center gap-3 mb-6">
                    <div className="w-12 h-12 rounded-2xl bg-gradient-to-br from-pink-500 to-rose-600 flex items-center justify-center shadow-lg shadow-pink-500/20">
                      <Mail className="w-6 h-6 text-white" />
                    </div>
                    <div>
                      <h3 className="text-lg font-semibold text-white">Email Management</h3>
                      <p className="text-sm text-gray-400">Add and manage email addresses for receiving notifications</p>
                    </div>
                  </div>
                  <div className="space-y-6">
                    <div className="p-4 bg-white/5 rounded-2xl">
                      <div className="flex gap-2">
                        <Input placeholder="Enter email address" type="email" value={newEmailAddress} onChange={(e) => setNewEmailAddress(e.target.value)} className="flex-1" />
                        <Button onClick={handleAddEmail} isLoading={isAddingEmail} className="flex-shrink-0">
                          <Plus className="w-4 h-4 mr-2" />
                          Add Email
                        </Button>
                      </div>
                    </div>
                    <div className="space-y-3">
                      {emailPreferences.length === 0 ? (
                        <div className="text-center py-8 text-gray-400">
                          <Mail className="w-12 h-12 mx-auto mb-3 opacity-50" />
                          <p>No email addresses added yet</p>
                          <p className="text-sm mt-1">Add an email address above to receive notifications</p>
                        </div>
                      ) : (
                        emailPreferences.map((emailPref) => (
                          <div key={emailPref.id} className="p-4 bg-white/5 rounded-2xl">
                            <div className="flex items-start justify-between">
                              <div className="flex-1">
                                <div className="flex items-center gap-2 mb-2">
                                  <Mail className="w-4 h-4 text-pink-400" />
                                  <span className="font-medium text-white">{emailPref.email}</span>
                                  {emailPref.is_primary && <span className="px-2 py-0.5 text-xs bg-pink-500/20 text-pink-400 rounded">Primary</span>}
                                </div>
                                <div className="space-y-2 ml-6">
                                  <label className="flex items-center gap-2 text-sm text-gray-300 cursor-pointer">
                                    <input type="checkbox" checked={emailPref.email_notifications_enabled} onChange={(e) => handleToggleEmailPref(emailPref.id, 'email_notifications_enabled', e.target.checked)} className="rounded text-primary-500 focus:ring-primary-500" />
                                    Email Notifications
                                  </label>
                                  <label className="flex items-center gap-2 text-sm text-gray-300 cursor-pointer">
                                    <input type="checkbox" checked={emailPref.campaign_alerts_enabled} onChange={(e) => handleToggleEmailPref(emailPref.id, 'campaign_alerts_enabled', e.target.checked)} className="rounded text-primary-500 focus:ring-primary-500" />
                                    Campaign Alerts
                                  </label>
                                  <label className="flex items-center gap-2 text-sm text-gray-300 cursor-pointer">
                                    <input type="checkbox" checked={emailPref.weekly_digest_enabled} onChange={(e) => handleToggleEmailPref(emailPref.id, 'weekly_digest_enabled', e.target.checked)} className="rounded text-primary-500 focus:ring-primary-500" />
                                    Weekly Digest
                                  </label>
                                </div>
                              </div>
                              <button onClick={() => handleDeleteEmail(emailPref.id)} className="text-gray-400 hover:text-red-400 transition-colors">
                                <Trash2 className="w-4 h-4" />
                              </button>
                            </div>
                          </div>
                        ))
                      )}
                    </div>
                  </div>
                </div>

                {/* Campaign Alerts */}
                <div className="bg-gradient-to-br from-navy-800/80 to-navy-900/50 rounded-3xl p-6 backdrop-blur-sm">
                  <div className="flex items-center justify-between mb-6">
                    <div className="flex items-center gap-3">
                      <div className="w-12 h-12 rounded-2xl bg-gradient-to-br from-amber-500 to-orange-600 flex items-center justify-center shadow-lg shadow-amber-500/20">
                        <Bell className="w-6 h-6 text-white" />
                      </div>
                      <div>
                        <h3 className="text-lg font-semibold text-white">Campaign Alerts</h3>
                        <p className="text-sm text-gray-400">Set up alerts for campaign performance thresholds</p>
                      </div>
                    </div>
                    <Button onClick={() => setShowAlertForm(!showAlertForm)} size="sm">
                      <Plus className="w-4 h-4 mr-2" />
                      New Alert
                    </Button>
                  </div>
                  <div className="space-y-6">
                    {showAlertForm && (
                      <div className="p-5 bg-white/5 rounded-2xl space-y-4">
                        <h4 className="font-medium text-white">Create New Alert</h4>
                        <div>
                          <label className="block text-sm font-medium text-gray-300 mb-2">Campaign <span className="text-red-400">*</span></label>
                          <Select value={newAlert.campaign_id === 0 ? '__none__' : newAlert.campaign_id.toString()} onValueChange={(val) => {
                            const campaignId = val === '__none__' ? 0 : parseInt(val)
                            const campaign = availableCampaigns.find((c) => c.campaign_id === campaignId)
                            setNewAlert({ ...newAlert, campaign_id: campaignId, campaign_name: campaign?.campaign_name || '' })
                          }}>
                            <SelectTrigger className="w-full px-4 py-2 bg-background border border-navy-500/50 text-white rounded-lg focus-ring">
                              <SelectValue placeholder="Select a campaign" />
                            </SelectTrigger>
                            <SelectContent>
                              <SelectItem value="__none__">Select a campaign</SelectItem>
                              {availableCampaigns.map((campaign) => (
                                <SelectItem key={campaign.campaign_id} value={campaign.campaign_id.toString()}>
                                  {campaign.campaign_name} ({campaign.total_records} records)
                                </SelectItem>
                              ))}
                            </SelectContent>
                          </Select>
                        </div>
                        <div className="grid grid-cols-2 gap-4">
                          <div>
                            <label className="block text-sm font-medium text-gray-300 mb-2">Metric</label>
                            <Select value={newAlert.alert_type} onValueChange={(val) => setNewAlert({ ...newAlert, alert_type: val })}>
                              <SelectTrigger className="w-full px-4 py-2 bg-background border border-navy-500/50 text-white rounded-lg focus-ring"><SelectValue placeholder="Select metric" /></SelectTrigger>
                              <SelectContent>
                                <SelectItem value="cost">Cost</SelectItem>
                                <SelectItem value="conversions">Conversions</SelectItem>
                                <SelectItem value="ctr">CTR</SelectItem>
                                <SelectItem value="roas">ROAS</SelectItem>
                                <SelectItem value="clicks">Clicks</SelectItem>
                                <SelectItem value="impressions">Impressions</SelectItem>
                                <SelectItem value="cpc">CPC</SelectItem>
                              </SelectContent>
                            </Select>
                          </div>
                          <div>
                            <label className="block text-sm font-medium text-gray-300 mb-2">Condition</label>
                            <Select value={newAlert.comparison_operator} onValueChange={(val) => setNewAlert({ ...newAlert, comparison_operator: val })}>
                              <SelectTrigger className="w-full px-4 py-2 bg-background border border-navy-500/50 text-white rounded-lg focus-ring"><SelectValue placeholder="Select condition" /></SelectTrigger>
                              <SelectContent>
                                <SelectItem value=">">Greater than</SelectItem>
                                <SelectItem value="<">Less than</SelectItem>
                                <SelectItem value=">=">Greater than or equal</SelectItem>
                                <SelectItem value="<=">Less than or equal</SelectItem>
                              </SelectContent>
                            </Select>
                          </div>
                        </div>
                        <Input label="Threshold Value" type="number" placeholder="Enter threshold value" value={newAlert.threshold_value} onChange={(e) => setNewAlert({ ...newAlert, threshold_value: parseFloat(e.target.value) })} />
                        <div>
                          <label className="block text-sm font-medium text-gray-300 mb-2">Notification Method</label>
                          <Select value={newAlert.notification_method} onValueChange={(val) => setNewAlert({ ...newAlert, notification_method: val })}>
                            <SelectTrigger className="w-full px-4 py-2 bg-background border border-navy-500/50 text-white rounded-lg focus-ring"><SelectValue placeholder="Select method" /></SelectTrigger>
                            <SelectContent>
                              <SelectItem value="both">Email & In-App</SelectItem>
                              <SelectItem value="email">Email Only</SelectItem>
                              <SelectItem value="in_app">In-App Only</SelectItem>
                            </SelectContent>
                          </Select>
                        </div>
                        <div className="flex gap-2">
                          <Button onClick={handleCreateAlert} isLoading={isLoading}><Check className="w-4 h-4 mr-2" />Create Alert</Button>
                          <Button variant="secondary" onClick={() => setShowAlertForm(false)}><X className="w-4 h-4 mr-2" />Cancel</Button>
                        </div>
                      </div>
                    )}
                    <div className="space-y-3">
                      {campaignAlerts.length === 0 ? (
                        <div className="text-center py-8 text-gray-400">
                          <Bell className="w-12 h-12 mx-auto mb-3 opacity-50" />
                          <p>No campaign alerts configured</p>
                          <p className="text-sm mt-1">Create an alert to get notified about campaign performance</p>
                        </div>
                      ) : (
                        campaignAlerts.map((alert) => (
                          <div key={alert.id} className={`p-4 rounded-lg border transition-all ${alert.is_active ? 'bg-navy-800/50 border-navy-500/30' : 'bg-navy-800/30 border-navy-500/20 opacity-60'}`}>
                            <div className="flex items-start justify-between">
                              <div className="flex-1">
                                <div className="flex items-center gap-2 mb-2">
                                  <TrendingUp className="w-4 h-4 text-primary-400" />
                                  <span className="font-medium text-white">{alert.campaign_name || 'All Campaigns'}</span>
                                  <span className="px-2 py-0.5 text-xs bg-primary-500/20 text-primary-400 rounded">{alert.alert_type.toUpperCase()}</span>
                                </div>
                                <p className="text-sm text-gray-300 ml-6">Alert when {alert.alert_type} is {alert.comparison_operator} {alert.threshold_value}</p>
                                <div className="flex items-center gap-4 ml-6 mt-2">
                                  <span className="text-xs text-gray-400">Method: {alert.notification_method}</span>
                                  <span className="text-xs text-gray-400">Created: {new Date(alert.created_at).toLocaleDateString()}</span>
                                </div>
                              </div>
                              <div className="flex items-center gap-2">
                                <label className="relative inline-flex items-center cursor-pointer">
                                  <input type="checkbox" checked={alert.is_active} onChange={() => handleToggleAlert(alert.id, alert.is_active)} className="sr-only peer" />
                                  <div className="w-9 h-5 bg-gray-700 peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-primary-500 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-primary-500"></div>
                                </label>
                                <button onClick={() => handleDeleteAlert(alert.id)} className="text-gray-400 hover:text-red-400 transition-colors"><Trash2 className="w-4 h-4" /></button>
                              </div>
                            </div>
                          </div>
                        ))
                      )}
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* ═══════════════ Token Usage ═══════════════ */}
            {activeTab === 'usage' && (
              <>
                <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mb-4">
                  {[
                    { label: 'Total Tokens', value: tokenUsageApi.formatTokens(usageSummary?.total_tokens || 0), icon: Zap, gradient: 'from-cyan-500 to-blue-600', shadow: 'shadow-cyan-500/20' },
                    { label: 'Total Cost', value: usageSummary?.total_cost_usd || '$0.00', icon: DollarSign, gradient: 'from-emerald-500 to-green-600', shadow: 'shadow-emerald-500/20' },
                    { label: 'API Calls', value: usageSummary?.total_api_calls?.toLocaleString() || '0', icon: BarChart3, gradient: 'from-violet-500 to-purple-600', shadow: 'shadow-violet-500/20' },
                    { label: 'Avg Cost/Call', value: tokenUsageApi.formatCost(usageSummary?.avg_cost_per_call_cents || 0), icon: Clock, gradient: 'from-amber-500 to-orange-600', shadow: 'shadow-amber-500/20' },
                  ].map(({ label, value, icon: Icon, gradient, shadow }) => (
                    <div key={label} className="bg-gradient-to-br from-navy-800/80 to-navy-900/50 rounded-3xl p-5 backdrop-blur-sm">
                      <div className="flex items-center gap-3">
                        <div className={`w-12 h-12 rounded-2xl bg-gradient-to-br ${gradient} flex items-center justify-center shadow-lg ${shadow}`}>
                          <Icon className="w-6 h-6 text-white" />
                        </div>
                        <div>
                          <p className="text-xs text-gray-400">{label}</p>
                          <p className="text-xl font-bold text-white">{isUsageLoading ? '...' : value}</p>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>

                <div className="bg-gradient-to-br from-navy-800/60 to-navy-900/40 rounded-3xl p-5 mb-4 backdrop-blur-sm">
                  <div className="flex items-center justify-between">
                    <h3 className="text-white font-medium">Time Period</h3>
                    <div className="flex gap-2">
                      {[7, 14, 30, 90].map((days) => (
                        <button key={days} onClick={() => setUsageDays(days)} className={`px-4 py-2 rounded-xl text-sm font-medium transition-all ${usageDays === days ? 'bg-gradient-to-r from-cyan-500 to-blue-500 text-white shadow-lg shadow-cyan-500/25' : 'bg-white/5 text-gray-400 hover:text-white hover:bg-white/10'}`}>
                          {days}d
                        </button>
                      ))}
                    </div>
                  </div>
                </div>

                <div className="bg-gradient-to-br from-navy-800/80 to-navy-900/50 rounded-3xl p-6 mb-4 backdrop-blur-sm">
                  <div className="flex items-center gap-3 mb-5">
                    <div className="w-10 h-10 rounded-2xl bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center shadow-lg shadow-cyan-500/20">
                      <TrendingUp className="w-5 h-5 text-white" />
                    </div>
                    <h3 className="text-lg font-semibold text-white">Daily Token Usage</h3>
                  </div>
                  {isUsageLoading ? (
                    <div className="h-64 flex items-center justify-center text-gray-400">
                      <div className="animate-spin w-8 h-8 border-2 border-cyan-500 border-t-transparent rounded-full"></div>
                    </div>
                  ) : dailyTrend.length === 0 ? (
                    <div className="h-64 flex items-center justify-center text-gray-400 text-center">
                      <div>
                        <BarChart3 className="w-12 h-12 mx-auto mb-3 opacity-50" />
                        <p>No usage data available</p>
                        <p className="text-sm mt-1">Start using AI features to see your usage</p>
                      </div>
                    </div>
                  ) : (
                    <div className="h-64">
                      <ResponsiveContainer width="100%" height="100%">
                        <LineChart data={dailyTrend}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
                          <XAxis dataKey="date" stroke="#9CA3AF" tick={{ fill: '#9CA3AF', fontSize: 12 }} tickFormatter={(value: string) => new Date(value).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })} />
                          <YAxis stroke="#9CA3AF" tick={{ fill: '#9CA3AF', fontSize: 12 }} tickFormatter={(value: number) => tokenUsageApi.formatTokens(value)} />
                          <Tooltip contentStyle={{ backgroundColor: '#1F2937', border: '1px solid #374151', borderRadius: '8px' }} labelStyle={{ color: '#9CA3AF' }} formatter={(value: number, name: string) => [name === 'total_tokens' ? tokenUsageApi.formatTokens(value) : tokenUsageApi.formatCost(value), name === 'total_tokens' ? 'Tokens' : 'Cost']} />
                          <Legend />
                          <Line type="monotone" dataKey="total_tokens" name="Tokens" stroke="#06B6D4" strokeWidth={2} dot={{ fill: '#06B6D4', strokeWidth: 2 }} />
                          <Line type="monotone" dataKey="total_cost_cents" name="Cost (cents)" stroke="#10B981" strokeWidth={2} dot={{ fill: '#10B981', strokeWidth: 2 }} />
                        </LineChart>
                      </ResponsiveContainer>
                    </div>
                  )}
                </div>

                <div className="bg-gradient-to-br from-navy-800/80 to-navy-900/50 rounded-3xl p-6 backdrop-blur-sm">
                  <div className="flex items-center gap-3 mb-5">
                    <div className="w-10 h-10 rounded-2xl bg-gradient-to-br from-purple-500 to-pink-600 flex items-center justify-center shadow-lg shadow-purple-500/20">
                      <Coins className="w-5 h-5 text-white" />
                    </div>
                    <h3 className="text-lg font-semibold text-white">Usage by Feature</h3>
                  </div>
                  {isUsageLoading ? (
                    <div className="py-8 text-center text-gray-400">
                      <div className="animate-spin w-8 h-8 border-2 border-purple-500 border-t-transparent rounded-full mx-auto"></div>
                    </div>
                  ) : usageByEndpoint.length === 0 ? (
                    <div className="py-8 text-center text-gray-400">
                      <Coins className="w-12 h-12 mx-auto mb-3 opacity-50" />
                      <p>No usage data yet</p>
                    </div>
                  ) : (
                    <div className="space-y-3">
                      {usageByEndpoint.map((endpoint, index) => {
                        const maxTokens = Math.max(...usageByEndpoint.map((e) => e.total_tokens))
                        const percentage = (endpoint.total_tokens / maxTokens) * 100
                        return (
                          <div key={index} className="p-4 bg-white/5 rounded-2xl">
                            <div className="flex items-center justify-between mb-2">
                              <span className="text-white font-medium">{tokenUsageApi.getEndpointName(endpoint.endpoint)}</span>
                              <span className="text-emerald-400 font-semibold">{endpoint.total_cost_usd}</span>
                            </div>
                            <div className="flex items-center gap-4 text-sm text-gray-400">
                              <span>{endpoint.total_calls} calls</span>
                              <span>{tokenUsageApi.formatTokens(endpoint.total_tokens)} tokens</span>
                              <span>{Math.round(endpoint.avg_tokens_per_call)} avg/call</span>
                            </div>
                            <div className="mt-3 h-2 bg-navy-700 rounded-full overflow-hidden">
                              <div className="h-full bg-gradient-to-r from-cyan-500 to-purple-500 rounded-full transition-all" style={{ width: `${percentage}%` }} />
                            </div>
                          </div>
                        )
                      })}
                    </div>
                  )}
                </div>
              </>
            )}

            {/* ═══════════════ Team (Admin Only) ═══════════════ */}
            {activeTab === 'team' && isAdmin && <TeamPanel />}

            {/* ═══════════════ User Groups ═══════════════ */}
            {/* Admins get the management panel; everyone else gets a read-only view */}
            {activeTab === 'user-groups' && (isAdmin ? <UserGroupsPanel /> : <MyGroupsPanel />)}

            {/* ═══════════════ Billing (Admin Only) ═══════════════ */}
            {activeTab === 'billing' && isAdmin && overview && (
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
                        <span className="text-sm text-gray-400">{overview.subscription.cancel_at_period_end ? 'Access Until' : 'Next Billing'}</span>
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

                  {isActive && !isTrialingOrFree && (
                    <div className="mt-6">
                      <button onClick={handleManageSubscription} disabled={portalLoading} className="flex items-center gap-2 px-5 py-2.5 bg-cyan-500/20 text-cyan-300 text-sm font-medium rounded-lg border border-cyan-500/30 hover:bg-cyan-500/30 transition-colors disabled:opacity-50">
                        {portalLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <ExternalLink className="w-4 h-4" />}
                        Manage Subscription
                      </button>
                      <p className="text-xs text-gray-500 mt-2">Update payment method, view invoices, or cancel</p>
                    </div>
                  )}
                </div>

                {/* Upgrade Card */}
                {isTrialingOrFree && (
                  <div className="bg-gradient-to-br from-cyan-500/5 to-blue-500/5 border border-cyan-500/20 rounded-xl p-6">
                    <div className="flex items-center gap-3 mb-4">
                      <div className="p-2 rounded-lg bg-cyan-500/10"><Zap className="w-5 h-5 text-cyan-400" /></div>
                      <div>
                        <h3 className="text-lg font-bold text-white">Standard Plan</h3>
                        <p className="text-sm text-gray-400">$500/month</p>
                      </div>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 mb-6">
                      {PLAN_FEATURES.map((feature, i) => (
                        <div key={i} className="flex items-center gap-2 text-sm text-gray-300">
                          <CheckCircle2 className="w-4 h-4 text-cyan-400 shrink-0" />{feature}
                        </div>
                      ))}
                    </div>
                    <button onClick={handleUpgrade} disabled={checkoutLoading} className="w-full sm:w-auto px-8 py-3 bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-white text-sm font-bold rounded-lg transition-all disabled:opacity-50 flex items-center justify-center gap-2">
                      {checkoutLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Zap className="w-4 h-4" />}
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
                        <div key={key} className={`flex items-center justify-between px-4 py-4 rounded-lg border ${active ? 'bg-emerald-500/5 border-emerald-500/20' : 'bg-navy-900/30 border-navy-600/20'}`}>
                          <div>
                            <div className="text-sm font-medium text-white">{name}</div>
                            <div className="text-xs text-gray-500 mt-0.5">{desc}</div>
                          </div>
                          {active ? (
                            <span className="text-xs font-medium text-emerald-400 bg-emerald-500/20 px-2.5 py-0.5 rounded-full">Active</span>
                          ) : (
                            <button onClick={() => { setContactSalesAddon(name); setShowContactSales(true) }} className="text-xs text-cyan-400 hover:text-cyan-300 px-3 py-1.5 rounded-lg border border-cyan-500/20 hover:bg-cyan-500/10 transition-colors">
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
                    <div className="flex items-center justify-center py-8"><Loader2 className="w-5 h-5 text-gray-500 animate-spin" /></div>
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
                            <span className="text-sm font-medium text-white">${(event.amount_cents / 100).toFixed(2)} {event.currency?.toUpperCase()}</span>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* ═══════════════ Organization (Admin Only) ═══════════════ */}
            {activeTab === 'organization' && isAdmin && (
              <div className="space-y-6">
                {settingsLoading ? (
                  <div className="flex items-center justify-center py-16"><Loader2 className="w-8 h-8 text-gray-500 animate-spin" /></div>
                ) : orgSettings && (
                  <>
                    {settingsError && (
                      <div className="mb-4 flex items-center gap-2 p-3 bg-amber-500/10 border border-amber-500/30 rounded-lg">
                        <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
                        <span className="text-sm text-amber-300">{settingsError}</span>
                        <button onClick={() => { setSettingsError(null); loadOrgSettings() }} className="ml-auto text-xs text-cyan-400 hover:text-cyan-300">Retry</button>
                      </div>
                    )}

                    {/* Timezone */}
                    <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-6">
                      <h3 className="text-sm font-semibold text-white mb-4 flex items-center gap-2">
                        <Globe className="w-4 h-4 text-cyan-400" />Timezone
                      </h3>
                      <select value={orgSettings.timezone} onChange={(e) => setOrgSettings({ ...orgSettings, timezone: e.target.value })} className="w-full max-w-xs px-4 py-2.5 bg-navy-900/50 border border-navy-600/50 rounded-lg text-white text-sm focus:border-cyan-500/50 focus:outline-none">
                        {TIMEZONES.map(tz => <option key={tz.value} value={tz.value}>{tz.label}</option>)}
                      </select>
                      <p className="text-xs text-gray-500 mt-2">Used for report scheduling and data display</p>
                    </div>

                    {/* Notifications */}
                    <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-6">
                      <h3 className="text-sm font-semibold text-white mb-4 flex items-center gap-2">
                        <Bell className="w-4 h-4 text-cyan-400" />Notifications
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
                                className={`w-10 h-6 rounded-full transition-colors relative cursor-pointer ${orgSettings.notifications[key] ? 'bg-cyan-500' : 'bg-navy-600'}`}
                                onClick={() => setOrgSettings({ ...orgSettings, notifications: { ...orgSettings.notifications, [key]: !orgSettings.notifications[key] } })}
                              >
                                <div className={`absolute top-1 w-4 h-4 rounded-full bg-white transition-transform ${orgSettings.notifications[key] ? 'translate-x-5' : 'translate-x-1'}`} />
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
                        <Palette className="w-4 h-4 text-cyan-400" />Branding
                      </h3>
                      <div className="space-y-4">
                        <div>
                          <label className="block text-xs font-medium text-gray-400 mb-1.5">Primary Color</label>
                          <div className="flex items-center gap-3">
                            <input type="color" value={orgSettings.branding.primary_color} onChange={(e) => setOrgSettings({ ...orgSettings, branding: { ...orgSettings.branding, primary_color: e.target.value } })} className="w-10 h-10 rounded-lg border border-navy-600/50 bg-navy-900/50 cursor-pointer" />
                            <input type="text" value={orgSettings.branding.primary_color} onChange={(e) => setOrgSettings({ ...orgSettings, branding: { ...orgSettings.branding, primary_color: e.target.value } })} placeholder="#06b6d4" className="w-32 px-3 py-2 bg-navy-900/50 border border-navy-600/50 rounded-lg text-white text-sm focus:border-cyan-500/50 focus:outline-none" />
                          </div>
                          <p className="text-xs text-gray-500 mt-1.5">Used for branded reports and client-facing pages</p>
                        </div>
                        <div>
                          <label className="block text-xs font-medium text-gray-400 mb-1.5">Logo URL</label>
                          <input type="url" value={orgSettings.branding.logo_url || ''} onChange={(e) => setOrgSettings({ ...orgSettings, branding: { ...orgSettings.branding, logo_url: e.target.value || null } })} placeholder="https://example.com/logo.png" className="w-full max-w-md px-4 py-2.5 bg-navy-900/50 border border-navy-600/50 rounded-lg text-white text-sm focus:border-cyan-500/50 focus:outline-none" />
                          <p className="text-xs text-gray-500 mt-1.5">URL to your company logo (PNG, SVG, or JPG)</p>
                        </div>
                      </div>
                    </div>

                    {/* Data Retention */}
                    <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-6">
                      <h3 className="text-sm font-semibold text-white mb-4 flex items-center gap-2">
                        <Database className="w-4 h-4 text-cyan-400" />Data Retention
                      </h3>
                      <select value={orgSettings.data_retention.months} onChange={(e) => setOrgSettings({ ...orgSettings, data_retention: { months: parseInt(e.target.value) } })} className="w-full max-w-xs px-4 py-2.5 bg-navy-900/50 border border-navy-600/50 rounded-lg text-white text-sm focus:border-cyan-500/50 focus:outline-none">
                        <option value={6}>6 months</option>
                        <option value={12}>12 months</option>
                        <option value={24}>24 months</option>
                        <option value={36}>36 months</option>
                      </select>
                      <p className="text-xs text-gray-500 mt-2">How long historical data is retained before automatic cleanup</p>
                    </div>

                    {/* Save */}
                    <div className="flex items-center gap-3">
                      <button onClick={handleSaveOrgSettings} disabled={settingsSaving} className="px-6 py-2.5 bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-white text-sm font-semibold rounded-lg transition-all disabled:opacity-50 flex items-center gap-2">
                        {settingsSaving ? <Loader2 className="w-4 h-4 animate-spin" /> : settingsSaved ? <Check className="w-4 h-4" /> : null}
                        {settingsSaving ? 'Saving...' : settingsSaved ? 'Saved!' : 'Save Settings'}
                      </button>
                      {settingsSaved && <span className="text-sm text-emerald-400">Settings saved successfully</span>}
                    </div>
                  </>
                )}
              </div>
            )}

          </div>
        </div>
      </main>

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
