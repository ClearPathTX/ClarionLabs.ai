import { useState, useEffect } from 'react'
import { User, Lock, Bell, Database, Save, AlertCircle, Mail, Plus, Trash2, Check, X, TrendingUp, Building2, Shield, DollarSign, Calendar, Edit2, Coins, Zap, BarChart3, Clock, ArrowRightLeft, Play, Power, RefreshCw, UserCog, Webhook } from 'lucide-react'
import { MetaFormsSettings } from './MetaFormsSettings'
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend } from 'recharts'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
// Card components removed - using styled divs for new UI
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
import { GlobalNav } from '../components/navigation/GlobalNav'
import { authApi } from '../services/authApi'
import { PasswordStrengthMeter } from '../components/ui/PasswordStrengthMeter'
import { validatePassword } from '../lib/passwordValidation'
import notificationApi, { type EmailPreference, type CampaignAlert, type CampaignOption } from '../services/notificationApi'
import * as tokenUsageApi from '../services/tokenUsageApi'
import type { TokenUsageSummary, EndpointUsage, DailyUsage } from '../services/tokenUsageApi'
import { MyGroupsPanel } from './saas/SaaSUserGroups'
import { API_URL } from '../config'
import { DataExportButton } from '../components/settings/DataExportButton'
import { TimezoneSelect } from '../components/settings/TimezoneSelect'
import { EmailVerificationBanner } from '../components/EmailVerificationBanner'
import { DEFAULT_TIMEZONE } from '../constants/timezones'
import { usePreferences } from '../hooks/usePreferences'

type TabType = 'account' | 'facility' | 'preferences' | 'notifications' | 'emails' | 'alerts' | 'usage' | 'my-groups' | 'lead-transfer' | 'meta-forms'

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
  id: string
  service_code: string
  service_name: string
  service_category: string
  daily_rate: number
  typical_stay_days: number | null
  min_stay_days: number | null
  max_stay_days: number | null
  is_active: boolean
  requires_prior_auth: boolean
}

// Service type codes for rehab/behavioral health facilities
const SERVICE_OPTIONS = [
  // Residential Treatment
  { code: 'BJ', label: 'Residential Substance Abuse', category: 'Residential' },
  { code: 'BH', label: 'Residential Psychiatric', category: 'Residential' },
  { code: '54', label: 'Long Term Care', category: 'Residential' },
  // Detox / Inpatient
  { code: 'AI', label: 'Detox / Substance Abuse Facility', category: 'Inpatient' },
  { code: 'A5', label: 'Psychiatric Inpatient', category: 'Inpatient' },
  { code: '47', label: 'Hospital Inpatient', category: 'Inpatient' },
  // Outpatient
  { code: 'AJ', label: 'Substance Abuse Outpatient', category: 'Outpatient' },
  { code: 'A7', label: 'Psychiatric Outpatient', category: 'Outpatient' },
  { code: 'A6', label: 'Psychotherapy', category: 'Outpatient' },
  { code: '48', label: 'Hospital Outpatient', category: 'Outpatient' },
  // Partial Hospitalization / IOP
  { code: '83', label: 'PHP - Substance Abuse', category: 'PHP/IOP' },
  { code: '82', label: 'PHP - Psychiatric', category: 'PHP/IOP' },
  { code: 'A8', label: 'Psychiatric Partial Hospitalization', category: 'PHP/IOP' },
  // General / Other
  { code: 'MH', label: 'Mental Health (General)', category: 'General' },
  { code: 'AK', label: 'Substance Abuse (General)', category: 'General' },
  { code: '88', label: 'Pharmacy / MAT', category: 'General' },
  { code: '84', label: 'Rehabilitation', category: 'General' },
]

export const Settings = () => {
  const [activeTab, setActiveTab] = useState<TabType>('account')
  const [isLoading, setIsLoading] = useState(false)
  const [successMessage, setSuccessMessage] = useState<string | null>(null)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  // Account Settings State
  const user = authApi.getUser()
  const [fullName, setFullName] = useState(user?.full_name || '')
  const [email, setEmail] = useState(user?.email || '')
  const [isEmailVerified, setIsEmailVerified] = useState<boolean | undefined>(user?.is_email_verified)
  const [userTimezone, setUserTimezone] = useState<string>(user?.timezone || DEFAULT_TIMEZONE)
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')

  // Preferences are now server-synced via usePreferences (Phase 2).
  // localStorage is no longer the source of truth — opening this page from a
  // different browser will load the user's saved values.
  const { prefs: userPrefs, update: updatePrefs } = usePreferences()

  // Email Management State
  const [emailPreferences, setEmailPreferences] = useState<EmailPreference[]>([])
  const [newEmailAddress, setNewEmailAddress] = useState('')
  const [isAddingEmail, setIsAddingEmail] = useState(false)

  // Campaign Alerts State
  const [campaignAlerts, setCampaignAlerts] = useState<CampaignAlert[]>([])
  const [availableCampaigns, setAvailableCampaigns] = useState<CampaignOption[]>([])
  const [showAlertForm, setShowAlertForm] = useState(false)
  const [newAlert, setNewAlert] = useState({
    campaign_id: 0,
    campaign_name: '',
    alert_type: 'cost',
    threshold_value: 0,
    comparison_operator: '>',
    notification_method: 'both'
  })

  // Facility Settings State
  const [facilitySettings, setFacilitySettings] = useState<FacilitySettings>({
    facility_name: null,
    facility_npi: null,
    facility_taxonomy: null,
    facility_address: null,
    facility_phone: null,
    facility_tax_id: null,
    facility_service_codes: null,
    is_configured: false
  })
  const [isFacilityLoading, setIsFacilityLoading] = useState(false)

  // Facility Service Rates State
  const [serviceRates, setServiceRates] = useState<FacilityServiceRate[]>([])
  const [isServiceRatesLoading, setIsServiceRatesLoading] = useState(false)
  const [editingServiceId, setEditingServiceId] = useState<string | null>(null)
  const [editingRate, setEditingRate] = useState<number>(0)
  const [editingStayDays, setEditingStayDays] = useState<number>(30)

  // Token Usage State
  const [usageSummary, setUsageSummary] = useState<TokenUsageSummary | null>(null)
  const [usageByEndpoint, setUsageByEndpoint] = useState<EndpointUsage[]>([])
  const [dailyTrend, setDailyTrend] = useState<DailyUsage[]>([])
  const [usageDays, setUsageDays] = useState(30)
  const [isUsageLoading, setIsUsageLoading] = useState(false)

  // My Groups State

  // Lead Transfer State (admin only)
  const [transferConfigs, setTransferConfigs] = useState<any[]>([])
  const [transferStatuses, setTransferStatuses] = useState<any[]>([])
  const [availableOrgs, setAvailableOrgs] = useState<{id: string, name: string}[]>([])
  const [availableLeadSources, setAvailableLeadSources] = useState<string[]>([])
  const [isTransferLoading, setIsTransferLoading] = useState(false)
  const [showAddTransferForm, setShowAddTransferForm] = useState(false)
  const [newTransferOrgId, setNewTransferOrgId] = useState('')
  const [newTransferSources, setNewTransferSources] = useState<string[]>([])
  const [editingTransferOrgId, setEditingTransferOrgId] = useState<string | null>(null)
  const [editingTransferSources, setEditingTransferSources] = useState<string[]>([])
  const [triggeringOrgId, setTriggeringOrgId] = useState<string | null>(null)

  // Refresh user fields that aren't in the cached login payload
  // (is_email_verified, timezone, deletion_status). This is best-effort —
  // failures keep the cached values from authApi.getUser().
  useEffect(() => {
    let cancelled = false
    authApi.getCurrentUser().then((fresh) => {
      if (cancelled) return
      if (fresh.full_name !== undefined && fullName === '') setFullName(fresh.full_name || '')
      if (fresh.email && email === '') setEmail(fresh.email)
      setIsEmailVerified(fresh.is_email_verified)
      if (fresh.timezone) setUserTimezone(fresh.timezone)
    }).catch(() => { /* keep cached values */ })
    return () => { cancelled = true }
    // Run once on mount.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Fetch email preferences, campaign alerts, facility settings, and token usage
  useEffect(() => {
    if (activeTab === 'emails') {
      fetchEmailPreferences()
    } else if (activeTab === 'alerts') {
      fetchCampaignAlerts()
      fetchAvailableCampaigns()
    } else if (activeTab === 'facility') {
      fetchFacilitySettings()
      fetchServiceRates()
    } else if (activeTab === 'usage') {
      fetchTokenUsage()
    } else if (activeTab === 'lead-transfer') {
      fetchTransferData()
    }
  }, [activeTab, usageDays])

  const fetchTokenUsage = async () => {
    setIsUsageLoading(true)
    try {
      const [summary, byEndpoint, trend] = await Promise.all([
        tokenUsageApi.getUsageSummary(usageDays),
        tokenUsageApi.getUsageByEndpoint(usageDays),
        tokenUsageApi.getDailyTrend(usageDays)
      ])
      setUsageSummary(summary)
      setUsageByEndpoint(byEndpoint)
      setDailyTrend(trend)
    } catch (error) {
      console.error('Failed to fetch token usage:', error)
      setErrorMessage('Failed to load token usage data')
    } finally {
      setIsUsageLoading(false)
    }
  }

  // Lead Transfer data fetching
  const fetchTransferData = async () => {
    setIsTransferLoading(true)
    try {
      const token = authApi.getToken()
      const headers = { 'Authorization': `Bearer ${token}`, 'Content-Type': 'application/json' }

      const [configsRes, statusRes, orgsRes, sourcesRes] = await Promise.all([
        fetch(`${API_URL}/admin/sf-lead-transfer/configs`, { headers }),
        fetch(`${API_URL}/admin/sf-lead-transfer/status`, { headers }),
        fetch(`${API_URL}/admin/sf-lead-transfer/available-orgs`, { headers }),
        fetch(`${API_URL}/admin/sf-lead-transfer/available-lead-sources`, { headers }),
      ])

      if (configsRes.ok) {
        const data = await configsRes.json()
        setTransferConfigs(data.configs || [])
      }
      if (statusRes.ok) {
        const data = await statusRes.json()
        setTransferStatuses(data.statuses || [])
      }
      if (orgsRes.ok) {
        const data = await orgsRes.json()
        setAvailableOrgs(data.orgs || [])
      }
      if (sourcesRes.ok) {
        const data = await sourcesRes.json()
        setAvailableLeadSources(data.lead_sources || [])
      }
    } catch (error) {
      console.error('Failed to fetch transfer data:', error)
      setErrorMessage('Failed to load lead transfer data')
    } finally {
      setIsTransferLoading(false)
    }
  }

  const handleCreateTransferConfig = async () => {
    if (!newTransferOrgId || newTransferSources.length === 0) {
      setErrorMessage('Select a target org and at least one lead source')
      return
    }
    try {
      const token = authApi.getToken()
      const response = await fetch(`${API_URL}/admin/sf-lead-transfer/configs`, {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ target_org_id: newTransferOrgId, source_lead_sources: newTransferSources }),
      })
      if (response.ok) {
        setSuccessMessage('Transfer configuration created')
        setShowAddTransferForm(false)
        setNewTransferOrgId('')
        setNewTransferSources([])
        fetchTransferData()
      } else {
        const err = await response.json()
        setErrorMessage(err.detail || 'Failed to create config')
      }
    } catch (error) {
      setErrorMessage('Failed to create transfer config')
    }
  }

  const handleUpdateTransferConfig = async (orgId: string, sources: string[], enabled?: boolean) => {
    try {
      const token = authApi.getToken()
      const body: any = {}
      if (sources) body.source_lead_sources = sources
      if (enabled !== undefined) body.enabled = enabled
      const response = await fetch(`${API_URL}/admin/sf-lead-transfer/configs/${orgId}`, {
        method: 'PUT',
        headers: { 'Authorization': `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      if (response.ok) {
        setSuccessMessage('Transfer configuration updated')
        setEditingTransferOrgId(null)
        fetchTransferData()
      } else {
        const err = await response.json()
        setErrorMessage(err.detail || 'Failed to update config')
      }
    } catch (error) {
      setErrorMessage('Failed to update transfer config')
    }
  }

  const handleDeleteTransferConfig = async (orgId: string) => {
    if (!confirm('Remove this transfer configuration?')) return
    try {
      const token = authApi.getToken()
      const response = await fetch(`${API_URL}/admin/sf-lead-transfer/configs/${orgId}`, {
        method: 'DELETE',
        headers: { 'Authorization': `Bearer ${token}` },
      })
      if (response.ok) {
        setSuccessMessage('Transfer configuration removed')
        fetchTransferData()
      } else {
        setErrorMessage('Failed to delete config')
      }
    } catch (error) {
      setErrorMessage('Failed to delete transfer config')
    }
  }

  const handleTriggerTransfer = async (orgId?: string, dryRun: boolean = false) => {
    try {
      setTriggeringOrgId(orgId || 'all')
      const token = authApi.getToken()
      const response = await fetch(`${API_URL}/admin/sf-lead-transfer/trigger`, {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ target_org_id: orgId || null, dry_run: dryRun }),
      })
      if (response.ok) {
        const data = await response.json()
        setSuccessMessage(`Transfer ${dryRun ? 'dry run' : ''} dispatched (task: ${data.task_id?.slice(0, 8)}...)`)
        // Refresh status after a short delay
        setTimeout(() => fetchTransferData(), 3000)
      } else {
        setErrorMessage('Failed to trigger transfer')
      }
    } catch (error) {
      setErrorMessage('Failed to trigger transfer')
    } finally {
      setTriggeringOrgId(null)
    }
  }

  const toggleLeadSource = (source: string, sources: string[], setSources: (s: string[]) => void) => {
    if (sources.includes(source)) {
      setSources(sources.filter(s => s !== source))
    } else {
      setSources([...sources, source])
    }
  }

  const fetchFacilitySettings = async () => {
    setIsFacilityLoading(true)
    try {
      const token = localStorage.getItem('auth_token')
      const response = await fetch(`${API_URL}/auth/facility-settings`, {
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        }
      })
      if (response.ok) {
        const data = await response.json()
        setFacilitySettings(data)
      }
    } catch (error) {
      console.error('Failed to fetch facility settings:', error)
    } finally {
      setIsFacilityLoading(false)
    }
  }

  const fetchServiceRates = async () => {
    setIsServiceRatesLoading(true)
    try {
      const token = localStorage.getItem('auth_token')
      const response = await fetch(`${API_URL}/auth/facility-services`, {
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        }
      })
      if (response.ok) {
        const data = await response.json()
        setServiceRates(data)
      }
    } catch (error) {
      console.error('Failed to fetch service rates:', error)
    } finally {
      setIsServiceRatesLoading(false)
    }
  }

  const initializeDefaultServices = async () => {
    setIsServiceRatesLoading(true)
    setErrorMessage(null)
    try {
      const token = localStorage.getItem('auth_token')
      console.log('Initializing default services...')
      const response = await fetch(`${API_URL}/auth/facility-services/initialize-defaults`, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        }
      })
      console.log('Response status:', response.status)
      if (response.ok) {
        const data = await response.json()
        console.log('Success:', data)
        await fetchServiceRates()
        setSuccessMessage('Default services created. Please set your daily rates.')
        setTimeout(() => setSuccessMessage(null), 3000)
      } else {
        const errorData = await response.json().catch(() => ({}))
        console.error('Error response:', errorData)
        setErrorMessage(errorData.detail || `Failed to initialize services (${response.status})`)
      }
    } catch (error) {
      console.error('Failed to initialize services:', error)
      setErrorMessage('Failed to initialize services: ' + (error as Error).message)
    } finally {
      setIsServiceRatesLoading(false)
    }
  }

  const handleSaveServiceRate = async (serviceId: string) => {
    try {
      const token = localStorage.getItem('auth_token')
      const response = await fetch(`${API_URL}/auth/facility-services/${serviceId}`, {
        method: 'PUT',
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({
          daily_rate: editingRate,
          typical_stay_days: editingStayDays,
          is_active: editingRate > 0
        })
      })
      if (response.ok) {
        await fetchServiceRates()
        setEditingServiceId(null)
        setSuccessMessage('Rate saved successfully')
        setTimeout(() => setSuccessMessage(null), 3000)
      }
    } catch (error) {
      console.error('Failed to save service rate:', error)
      setErrorMessage('Failed to save rate')
    }
  }

  const handleDeleteService = async (serviceId: string) => {
    if (!confirm('Are you sure you want to delete this service?')) return
    try {
      const token = localStorage.getItem('auth_token')
      await fetch(`${API_URL}/auth/facility-services/${serviceId}`, {
        method: 'DELETE',
        headers: {
          'Authorization': `Bearer ${token}`,
        }
      })
      await fetchServiceRates()
    } catch (error) {
      console.error('Failed to delete service:', error)
    }
  }

  const fetchEmailPreferences = async () => {
    try {
      const prefs = await notificationApi.getEmailPreferences()
      setEmailPreferences(prefs)
    } catch (error) {
      console.error('Failed to fetch email preferences:', error)
    }
  }

  const fetchCampaignAlerts = async () => {
    try {
      const alerts = await notificationApi.getCampaignAlerts()
      setCampaignAlerts(alerts)
    } catch (error) {
      console.error('Failed to fetch campaign alerts:', error)
    }
  }

  const fetchAvailableCampaigns = async () => {
    try {
      const campaigns = await notificationApi.getAvailableCampaigns()
      setAvailableCampaigns(campaigns)
    } catch (error) {
      console.error('Failed to fetch campaigns:', error)
      setErrorMessage('Failed to load campaigns')
    }
  }

  const clearMessages = () => {
    setSuccessMessage(null)
    setErrorMessage(null)
  }

  const handleUpdateProfile = async () => {
    clearMessages()

    if (!fullName.trim()) {
      setErrorMessage('Full name is required')
      return
    }

    setIsLoading(true)
    try {
      await authApi.updateProfile({ full_name: fullName })
      setSuccessMessage('Profile updated successfully!')
      setTimeout(() => setSuccessMessage(null), 3000)
    } catch (error: any) {
      setErrorMessage(error.message || 'Failed to update profile')
    } finally {
      setIsLoading(false)
    }
  }

  const handleChangePassword = async () => {
    clearMessages()

    if (!currentPassword || !newPassword || !confirmPassword) {
      setErrorMessage('All password fields are required')
      return
    }

    if (!validatePassword(newPassword).allMet) {
      setErrorMessage('New password does not meet all complexity requirements')
      return
    }

    if (newPassword !== confirmPassword) {
      setErrorMessage('New passwords do not match')
      return
    }

    setIsLoading(true)
    try {
      await authApi.changePassword(currentPassword, newPassword)

      setSuccessMessage('Password changed successfully!')
      setCurrentPassword('')
      setNewPassword('')
      setConfirmPassword('')
      setTimeout(() => setSuccessMessage(null), 3000)
    } catch (error: any) {
      setErrorMessage(error.message || 'Failed to change password. Please check your current password.')
    } finally {
      setIsLoading(false)
    }
  }

  // Preferences auto-save via usePreferences.update() — no separate handler needed.

  const handleAddEmail = async () => {
    clearMessages()

    if (!newEmailAddress || !newEmailAddress.includes('@')) {
      setErrorMessage('Please enter a valid email address')
      return
    }

    setIsAddingEmail(true)
    try {
      await notificationApi.addEmailPreference(newEmailAddress, false)
      setSuccessMessage('Email added! Please check your inbox for verification link.')
      setNewEmailAddress('')
      await fetchEmailPreferences()
      setTimeout(() => setSuccessMessage(null), 5000)
    } catch (error: any) {
      setErrorMessage(error.message || 'Failed to add email')
    } finally {
      setIsAddingEmail(false)
    }
  }

  const handleDeleteEmail = async (emailId: number) => {
    clearMessages()

    try {
      await notificationApi.deleteEmailPreference(emailId)
      setSuccessMessage('Email removed successfully!')
      await fetchEmailPreferences()
      setTimeout(() => setSuccessMessage(null), 3000)
    } catch (error: any) {
      setErrorMessage(error.message || 'Failed to delete email')
    }
  }

  const handleToggleEmailPref = async (emailId: number, field: string, value: boolean) => {
    try {
      await notificationApi.updateEmailPreference(emailId, { [field]: value })
      setEmailPreferences(prev =>
        prev.map(e => e.id === emailId ? { ...e, [field]: value } : e)
      )
    } catch (error) {
      setErrorMessage('Failed to update preference')
    }
  }

  const handleCreateAlert = async () => {
    clearMessages()

    if (!newAlert.campaign_id || newAlert.campaign_id === 0) {
      setErrorMessage('Please select a campaign')
      return
    }

    if (!newAlert.threshold_value || newAlert.threshold_value <= 0) {
      setErrorMessage('Please enter a valid threshold value')
      return
    }

    setIsLoading(true)
    try {
      await notificationApi.createCampaignAlert({
        campaign_id: newAlert.campaign_id,
        campaign_name: newAlert.campaign_name,
        alert_type: newAlert.alert_type,
        threshold_value: newAlert.threshold_value,
        comparison_operator: newAlert.comparison_operator,
        notification_method: newAlert.notification_method
      })

      setSuccessMessage('Campaign alert created successfully!')
      setShowAlertForm(false)
      setNewAlert({
        campaign_id: 0,
        campaign_name: '',
        alert_type: 'cost',
        threshold_value: 0,
        comparison_operator: '>',
        notification_method: 'both'
      })
      await fetchCampaignAlerts()
      setTimeout(() => setSuccessMessage(null), 3000)
    } catch (error: any) {
      setErrorMessage(error.message || 'Failed to create alert')
    } finally {
      setIsLoading(false)
    }
  }

  const handleDeleteAlert = async (alertId: number) => {
    clearMessages()

    try {
      await notificationApi.deleteCampaignAlert(alertId)
      setSuccessMessage('Alert deleted successfully!')
      await fetchCampaignAlerts()
      setTimeout(() => setSuccessMessage(null), 3000)
    } catch (error: any) {
      setErrorMessage(error.message || 'Failed to delete alert')
    }
  }

  const handleToggleAlert = async (alertId: number, isActive: boolean) => {
    try {
      await notificationApi.updateCampaignAlert(alertId, { is_active: !isActive })
      setCampaignAlerts(prev =>
        prev.map(a => a.id === alertId ? { ...a, is_active: !isActive } : a)
      )
    } catch (error) {
      setErrorMessage('Failed to update alert')
    }
  }

  const handleSaveFacilitySettings = async () => {
    clearMessages()

    // Validate NPI is 10 digits if provided
    if (facilitySettings.facility_npi && !/^\d{10}$/.test(facilitySettings.facility_npi)) {
      setErrorMessage('NPI must be exactly 10 digits')
      return
    }

    setIsFacilityLoading(true)
    try {
      const token = localStorage.getItem('auth_token')
      const response = await fetch(`${API_URL}/auth/facility-settings`, {
        method: 'PUT',
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({
          facility_name: facilitySettings.facility_name || null,
          facility_npi: facilitySettings.facility_npi || null,
          facility_taxonomy: facilitySettings.facility_taxonomy || null,
          facility_address: facilitySettings.facility_address || null,
          facility_phone: facilitySettings.facility_phone || null,
          facility_tax_id: facilitySettings.facility_tax_id || null,
          facility_service_codes: facilitySettings.facility_service_codes || null
        })
      })

      if (response.ok) {
        const data = await response.json()
        setFacilitySettings(data)
        setSuccessMessage('Facility settings saved successfully!')
        setTimeout(() => setSuccessMessage(null), 3000)
      } else {
        const error = await response.json()
        setErrorMessage(error.detail || 'Failed to save facility settings')
      }
    } catch (error: any) {
      setErrorMessage(error.message || 'Failed to save facility settings')
    } finally {
      setIsFacilityLoading(false)
    }
  }

  const tabs = [
    { id: 'account' as TabType, label: 'Account', icon: User },
    { id: 'preferences' as TabType, label: 'Preferences', icon: Database },
    { id: 'emails' as TabType, label: 'Email Management', icon: Mail },
    { id: 'alerts' as TabType, label: 'Campaign Alerts', icon: Bell },
    { id: 'usage' as TabType, label: 'Token Usage', icon: Coins },
    { id: 'my-groups' as TabType, label: 'My Groups', icon: UserCog },
    ...(authApi.isAdmin() ? [{ id: 'lead-transfer' as TabType, label: 'Lead Transfer', icon: ArrowRightLeft }] : []),
    ...(authApi.isAdmin() ? [{ id: 'meta-forms' as TabType, label: 'Meta Forms → CTM', icon: Webhook }] : []),
  ]

  return (
    <div className="min-h-screen bg-(--canvas)">
      <GlobalNav />

      {/* Main Content */}
      <main className="max-w-6xl mx-auto px-6 py-6">
        {/* Success/Error Messages */}
        {successMessage && (
          <div className="mb-4 p-3 bg-(--ok-soft) border border-(--ok-line) rounded-xl text-(--ok) flex items-center gap-2 text-sm">
            <Check className="w-4 h-4" />
            {successMessage}
          </div>
        )}

        {errorMessage && (
          <div className="mb-4 p-3 bg-(--crit-soft) border border-(--crit-line) rounded-xl text-(--crit) flex items-center gap-2 text-sm">
            <AlertCircle className="w-4 h-4" />
            {errorMessage}
          </div>
        )}

        <style>{`
          .settings-nav-scroll::-webkit-scrollbar { display: none; }
          .settings-nav-scroll { scrollbar-width: none; }
        `}</style>
        <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
          {/* Sidebar Navigation (vertical at lg+, horizontal scroll strip below lg) */}
          <div className="lg:col-span-1">
            <div className="lg:sticky lg:top-24">
              <nav className="settings-nav-scroll flex flex-row overflow-x-auto -mx-4 px-4 gap-2 lg:flex-col lg:overflow-visible lg:mx-0 lg:px-0 lg:gap-0 lg:space-y-1">
                {tabs.map((tab) => {
                  const Icon = tab.icon
                  return (
                    <button
                      key={tab.id}
                      onClick={() => {
                        setActiveTab(tab.id)
                        clearMessages()
                      }}
                      className={`flex items-center gap-3 px-4 py-3 rounded-2xl whitespace-nowrap shrink-0 transition-all lg:w-full lg:shrink ${
                        activeTab === tab.id
                          ? 'bg-(--accent-soft) text-(--accent)'
                          : 'text-(--ink-mute) hover:text-(--ink) hover:bg-(--ink)/5'
                      }`}
                    >
                      <Icon className="w-5 h-5 shrink-0" />
                      <span className="text-sm font-medium">{tab.label}</span>
                    </button>
                  )
                })}
              </nav>
            </div>
          </div>

          {/* Content Area */}
          <div className="lg:col-span-3 space-y-4">
            {/* Account Settings */}
            {activeTab === 'account' && (
              <>
                {isEmailVerified === false && (
                  <EmailVerificationBanner email={email} isVerified={isEmailVerified} />
                )}
                <div className="bg-(--surface) rounded-3xl p-6 backdrop-blur-sm">
                  <div className="flex items-center gap-3 mb-5">
                    <div className="w-10 h-10 rounded-2xl bg-(--accent) flex items-center justify-center shadow-(--shadow-md)">
                      <User className="w-5 h-5 text-(--ink)" />
                    </div>
                    <h3 className="text-lg font-semibold text-(--ink)">Profile Information</h3>
                  </div>
                  <div className="space-y-4">
                    <Input
                      label="Full Name"
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      placeholder="Your full name"
                    />
                    <Input
                      label="Email"
                      type="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="your@email.com"
                      disabled
                    />
                    <p className="text-xs text-(--ink-mute)">
                      Email changes require contacting support
                    </p>
                    <TimezoneSelect
                      authMode="internal"
                      initialTimezone={userTimezone}
                      onChange={setUserTimezone}
                    />
                    <Button
                      onClick={handleUpdateProfile}
                      isLoading={isLoading}
                      className="w-full sm:w-auto"
                    >
                      <Save className="w-4 h-4 mr-2" />
                      Update Profile
                    </Button>
                  </div>
                </div>

                <DataExportButton authMode="internal" />

                <div className="bg-(--surface) rounded-3xl p-6 backdrop-blur-sm">
                  <div className="flex items-center gap-3 mb-5">
                    <div className="w-10 h-10 rounded-2xl bg-(--warn) flex items-center justify-center shadow-(--shadow-md)">
                      <Lock className="w-5 h-5 text-(--ink)" />
                    </div>
                    <h3 className="text-lg font-semibold text-(--ink)">Change Password</h3>
                  </div>
                  <div className="space-y-4">
                    <Input
                      label="Current Password"
                      type="password"
                      value={currentPassword}
                      onChange={(e) => setCurrentPassword(e.target.value)}
                      placeholder="Enter current password"
                    />
                    <Input
                      label="New Password"
                      type="password"
                      value={newPassword}
                      onChange={(e) => setNewPassword(e.target.value)}
                      placeholder="Create a strong password"
                    />
                    <PasswordStrengthMeter password={newPassword} />
                    <Input
                      label="Confirm New Password"
                      type="password"
                      value={confirmPassword}
                      onChange={(e) => setConfirmPassword(e.target.value)}
                      placeholder="Re-enter new password"
                    />
                    <Button
                      onClick={handleChangePassword}
                      isLoading={isLoading}
                      variant="secondary"
                      className="w-full sm:w-auto"
                    >
                      <Lock className="w-4 h-4 mr-2" />
                      Change Password
                    </Button>
                  </div>
                </div>
              </>
            )}

            {/* Facility Settings (for B.E.N. Insurance Eligibility) */}
            {activeTab === 'facility' && (
              <>
                <div className="bg-(--surface) rounded-3xl p-6 backdrop-blur-sm">
                  <div className="flex items-center gap-3 mb-6">
                    <div className="w-12 h-12 rounded-2xl bg-(--accent-2) flex items-center justify-center shadow-(--shadow-md)">
                      <Building2 className="w-6 h-6 text-(--ink)" />
                    </div>
                    <div>
                      <h3 className="text-lg font-semibold text-(--ink)">Facility Configuration</h3>
                      <p className="text-sm text-(--ink-mute)">
                        Configure your facility's information for insurance eligibility checks (B.E.N.)
                      </p>
                    </div>
                  </div>
                  <div className="space-y-6">
                    {/* Status Banner */}
                    {facilitySettings.is_configured ? (
                      <div className="p-4 bg-(--ok-soft) rounded-2xl flex items-center gap-3">
                        <div className="w-10 h-10 rounded-xl bg-(--ok-soft) flex items-center justify-center">
                          <Shield className="w-5 h-5 text-(--ok)" />
                        </div>
                        <div>
                          <p className="text-(--ok) font-medium">Facility Configured</p>
                          <p className="text-sm text-(--ink-mute)">Your facility information is set up for insurance eligibility checks.</p>
                        </div>
                      </div>
                    ) : (
                      <div className="p-4 bg-(--warn-soft) rounded-2xl flex items-center gap-3">
                        <div className="w-10 h-10 rounded-xl bg-(--warn-soft) flex items-center justify-center">
                          <AlertCircle className="w-5 h-5 text-(--warn)" />
                        </div>
                        <div>
                          <p className="text-(--warn) font-medium">Configuration Required</p>
                          <p className="text-sm text-(--ink-mute)">Enter your facility's NPI and details to enable accurate insurance eligibility checks.</p>
                        </div>
                      </div>
                    )}

                    {/* NPI Field */}
                    <div>
                      <label className="block text-sm font-medium text-(--ink-soft) mb-2">
                        National Provider Identifier (NPI) <span className="text-(--crit)">*</span>
                      </label>
                      <Input
                        value={facilitySettings.facility_npi || ''}
                        onChange={(e) => setFacilitySettings({
                          ...facilitySettings,
                          facility_npi: e.target.value.replace(/\D/g, '').slice(0, 10)
                        })}
                        placeholder="10-digit NPI (e.g., 1234567890)"
                        maxLength={10}
                      />
                      <p className="text-xs text-(--ink-mute) mt-1">
                        Your facility's 10-digit NPI number. Find it at{' '}
                        <a href="https://npiregistry.cms.hhs.gov/" target="_blank" rel="noopener noreferrer" className="text-(--accent) hover:underline">
                          NPI Registry
                        </a>
                      </p>
                    </div>

                    {/* Facility Name */}
                    <Input
                      label="Facility Name"
                      value={facilitySettings.facility_name || ''}
                      onChange={(e) => setFacilitySettings({
                        ...facilitySettings,
                        facility_name: e.target.value
                      })}
                      placeholder="Your Rehab Center Name, LLC"
                    />

                    {/* Taxonomy Code */}
                    <div>
                      <label className="block text-sm font-medium text-(--ink-soft) mb-2">
                        Provider Taxonomy Code
                      </label>
                      <Input
                        value={facilitySettings.facility_taxonomy || ''}
                        onChange={(e) => setFacilitySettings({
                          ...facilitySettings,
                          facility_taxonomy: e.target.value
                        })}
                        placeholder="e.g., 261QR0405X (Residential Substance Abuse)"
                      />
                      <p className="text-xs text-(--ink-mute) mt-1">
                        Common codes: 261QR0405X (Residential Substance Abuse), 324500000X (Substance Abuse Rehab)
                      </p>
                    </div>

                    {/* Facility Address */}
                    <div>
                      <label className="block text-sm font-medium text-(--ink-soft) mb-2">
                        Facility Address
                      </label>
                      <textarea
                        value={facilitySettings.facility_address || ''}
                        onChange={(e) => setFacilitySettings({
                          ...facilitySettings,
                          facility_address: e.target.value
                        })}
                        placeholder="123 Main Street&#10;Suite 100&#10;City, State 12345"
                        rows={3}
                        className="w-full px-4 py-2 bg-background border border-(--hairline) text-(--ink) rounded-lg focus-ring resize-none"
                      />
                    </div>

                    {/* Phone and Tax ID */}
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      <Input
                        label="Facility Phone"
                        value={facilitySettings.facility_phone || ''}
                        onChange={(e) => setFacilitySettings({
                          ...facilitySettings,
                          facility_phone: e.target.value
                        })}
                        placeholder="(555) 123-4567"
                      />
                      <Input
                        label="Tax ID / EIN (Optional)"
                        value={facilitySettings.facility_tax_id || ''}
                        onChange={(e) => setFacilitySettings({
                          ...facilitySettings,
                          facility_tax_id: e.target.value
                        })}
                        placeholder="12-3456789"
                      />
                    </div>

                    {/* Services Offered */}
                    <div className="pt-4 border-t border-(--hairline)">
                      <label className="block text-sm font-medium text-(--ink-soft) mb-3">
                        Services Offered
                      </label>
                      <p className="text-xs text-(--ink-mute) mb-4">
                        Select the services your facility provides. B.E.N. will only check coverage for these services.
                      </p>

                      {/* Group by category */}
                      {['Residential', 'Inpatient', 'Outpatient', 'PHP/IOP', 'General'].map(category => (
                        <div key={category} className="mb-4">
                          <p className="text-xs font-medium text-(--ink-mute) uppercase tracking-wider mb-2">{category}</p>
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                            {SERVICE_OPTIONS.filter(s => s.category === category).map(service => {
                              const isSelected = facilitySettings.facility_service_codes?.includes(service.code) || false
                              return (
                                <label
                                  key={service.code}
                                  className={`flex items-center gap-3 p-3 rounded-lg border cursor-pointer transition-all ${
                                    isSelected
                                      ? 'bg-(--accent-soft) border-(--accent-line) text-(--ink)'
                                      : 'bg-(--surface-2) border-(--hairline) text-(--ink-mute) hover:border-(--hairline-2)'
                                  }`}
                                >
                                  <input
                                    type="checkbox"
                                    checked={isSelected}
                                    onChange={(e) => {
                                      const currentCodes = facilitySettings.facility_service_codes || []
                                      if (e.target.checked) {
                                        setFacilitySettings({
                                          ...facilitySettings,
                                          facility_service_codes: [...currentCodes, service.code]
                                        })
                                      } else {
                                        setFacilitySettings({
                                          ...facilitySettings,
                                          facility_service_codes: currentCodes.filter(c => c !== service.code)
                                        })
                                      }
                                    }}
                                    className="w-4 h-4 rounded border-(--hairline-2) bg-(--surface-3) text-(--accent) focus:ring-(--accent) focus:ring-offset-0"
                                  />
                                  <div className="flex-1">
                                    <span className="text-sm">{service.label}</span>
                                    <span className="text-xs text-(--ink-mute) ml-2">({service.code})</span>
                                  </div>
                                </label>
                              )
                            })}
                          </div>
                        </div>
                      ))}

                      {/* Selected count */}
                      <p className="text-xs text-(--ink-mute) mt-2">
                        {facilitySettings.facility_service_codes?.length || 0} service(s) selected
                      </p>
                    </div>

                    <Button
                      onClick={handleSaveFacilitySettings}
                      isLoading={isFacilityLoading}
                      className="w-full sm:w-auto"
                    >
                      <Save className="w-4 h-4 mr-2" />
                      Save Facility Settings
                    </Button>
                  </div>
                </div>

                {/* Service Rates Card */}
                <div className="bg-(--surface) rounded-3xl p-6 backdrop-blur-sm">
                  <div className="flex items-center justify-between mb-6">
                    <div className="flex items-center gap-3">
                      <div className="w-12 h-12 rounded-2xl bg-(--ok) flex items-center justify-center shadow-(--shadow-md)">
                        <DollarSign className="w-6 h-6 text-(--ink)" />
                      </div>
                      <div>
                        <h3 className="text-lg font-semibold text-(--ink)">Service Rates</h3>
                        <p className="text-sm text-(--ink-mute)">
                          Set your daily rates to calculate patient cost estimates
                        </p>
                      </div>
                    </div>
                      {serviceRates.length === 0 && (
                        <Button
                          onClick={initializeDefaultServices}
                          isLoading={isServiceRatesLoading}
                          size="sm"
                        >
                          <Plus className="w-4 h-4 mr-2" />
                          Add Default Services
                        </Button>
                      )}
                    </div>
                  <div className="mt-5">
                    {isServiceRatesLoading ? (
                      <div className="text-center py-8 text-(--ink-mute)">
                        <div className="animate-spin w-8 h-8 border-2 border-(--accent) border-t-transparent rounded-full mx-auto mb-3"></div>
                        <p>Loading service rates...</p>
                      </div>
                    ) : serviceRates.length === 0 ? (
                      <div className="text-center py-8 text-(--ink-mute)">
                        <DollarSign className="w-12 h-12 mx-auto mb-3 opacity-50" />
                        <p>No service rates configured</p>
                        <p className="text-sm mt-1">Click "Add Default Services" to get started with common rehab services</p>
                      </div>
                    ) : (
                      <div className="space-y-3">
                        {serviceRates.map((service) => (
                          <div
                            key={service.id}
                            className={`p-4 rounded-lg border transition-all ${
                              service.is_active
                                ? 'bg-(--surface-2) border-(--hairline)'
                                : 'bg-(--surface-2) border-(--hairline) opacity-60'
                            }`}
                          >
                            <div className="flex items-center justify-between">
                              <div className="flex-1">
                                <div className="flex items-center gap-2 mb-1">
                                  <span className="font-medium text-(--ink)">{service.service_name}</span>
                                  <span className="px-2 py-0.5 text-xs bg-(--accent-soft) text-(--accent) rounded">
                                    {service.service_code}
                                  </span>
                                  <span className="px-2 py-0.5 text-xs bg-(--surface-3) text-(--ink-soft) rounded">
                                    {service.service_category}
                                  </span>
                                </div>
                                {service.requires_prior_auth && (
                                  <p className="text-xs text-(--warn)">Requires Prior Auth</p>
                                )}
                              </div>

                              {editingServiceId === service.id ? (
                                <div className="flex items-center gap-3">
                                  <div className="flex items-center gap-2">
                                    <span className="text-sm text-(--ink-mute)">$</span>
                                    <input
                                      type="number"
                                      value={editingRate}
                                      onChange={(e) => setEditingRate(parseFloat(e.target.value) || 0)}
                                      className="w-24 px-2 py-1 bg-(--surface-3) border border-(--hairline) rounded text-(--ink) text-right"
                                      placeholder="0.00"
                                    />
                                    <span className="text-sm text-(--ink-mute)">/day</span>
                                  </div>
                                  <div className="flex items-center gap-2">
                                    <Calendar className="w-4 h-4 text-(--ink-mute)" />
                                    <input
                                      type="number"
                                      value={editingStayDays}
                                      onChange={(e) => setEditingStayDays(parseInt(e.target.value) || 0)}
                                      className="w-16 px-2 py-1 bg-(--surface-3) border border-(--hairline) rounded text-(--ink) text-right"
                                      placeholder="30"
                                    />
                                    <span className="text-sm text-(--ink-mute)">days</span>
                                  </div>
                                  <button
                                    onClick={() => handleSaveServiceRate(service.id)}
                                    className="p-1 text-(--ok) hover:text-(--ok)"
                                  >
                                    <Check className="w-5 h-5" />
                                  </button>
                                  <button
                                    onClick={() => setEditingServiceId(null)}
                                    className="p-1 text-(--ink-mute) hover:text-(--ink-soft)"
                                  >
                                    <X className="w-5 h-5" />
                                  </button>
                                </div>
                              ) : (
                                <div className="flex items-center gap-4">
                                  <div className="text-right">
                                    <p className="text-lg font-semibold text-(--ink)">
                                      ${service.daily_rate.toLocaleString()}<span className="text-sm text-(--ink-mute)">/day</span>
                                    </p>
                                    {service.typical_stay_days && (
                                      <p className="text-xs text-(--ink-mute)">
                                        ~{service.typical_stay_days} day stay = ${(service.daily_rate * service.typical_stay_days).toLocaleString()}
                                      </p>
                                    )}
                                  </div>
                                  <button
                                    onClick={() => {
                                      setEditingServiceId(service.id)
                                      setEditingRate(service.daily_rate)
                                      setEditingStayDays(service.typical_stay_days || 30)
                                    }}
                                    className="p-2 text-(--ink-mute) hover:text-(--accent) hover:bg-(--accent-soft) rounded transition-colors"
                                  >
                                    <Edit2 className="w-4 h-4" />
                                  </button>
                                  <button
                                    onClick={() => handleDeleteService(service.id)}
                                    className="p-2 text-(--ink-mute) hover:text-(--crit) hover:bg-(--crit-soft) rounded transition-colors"
                                  >
                                    <Trash2 className="w-4 h-4" />
                                  </button>
                                </div>
                              )}
                            </div>
                          </div>
                        ))}

                        {/* Summary */}
                        <div className="mt-4 p-4 bg-(--ok-soft) rounded-2xl">
                          <div className="flex items-center gap-2 mb-2">
                            <div className="w-8 h-8 rounded-xl bg-(--ok-soft) flex items-center justify-center">
                              <DollarSign className="w-4 h-4 text-(--ok)" />
                            </div>
                            <span className="font-medium text-(--ok)">Cost Estimation Ready</span>
                          </div>
                          <p className="text-sm text-(--ink-soft)">
                            With rates configured, B.E.N. can now calculate estimated patient costs based on their
                            insurance benefits (deductibles, coinsurance, out-of-pocket max).
                          </p>
                        </div>
                      </div>
                    )}
                  </div>
                </div>

                {/* Info Card */}
                <div className="bg-(--surface) rounded-3xl p-6 backdrop-blur-sm">
                  <h3 className="text-base font-semibold text-(--ink) mb-4">Why is this needed?</h3>
                  <div>
                    <div className="space-y-3 text-sm text-(--ink-soft)">
                      <p>
                        When checking insurance eligibility through B.E.N., insurance companies need to know which
                        provider is requesting the information. This determines:
                      </p>
                      <ul className="list-disc list-inside space-y-1 text-(--ink-mute)">
                        <li><strong className="text-(--ink)">In-Network Status:</strong> Whether your facility is in the patient's network</li>
                        <li><strong className="text-(--ink)">Coverage Levels:</strong> Specific benefits for your facility type</li>
                        <li><strong className="text-(--ink)">Authorization Requirements:</strong> Pre-auth requirements specific to your facility</li>
                      </ul>
                      <p className="text-(--ink-mute) mt-4">
                        Without your facility's NPI, eligibility checks will use placeholder data and won't show
                        accurate in-network/out-of-network information.
                      </p>
                    </div>
                  </div>
                </div>
              </>
            )}

            {/* Preferences */}
            {activeTab === 'preferences' && (
              <div className="space-y-4">
                <div className="bg-(--surface) rounded-3xl p-6 backdrop-blur-sm">
                <div className="flex items-center gap-3 mb-6">
                  <div className="w-12 h-12 rounded-2xl bg-(--accent) flex items-center justify-center shadow-(--shadow-md)">
                    <Database className="w-6 h-6 text-(--ink)" />
                  </div>
                  <div>
                    <h3 className="text-lg font-semibold text-(--ink)">Dashboard Preferences</h3>
                    <p className="text-sm text-(--ink-mute)">Customize your dashboard experience</p>
                  </div>
                </div>
                <div className="space-y-6">
                  <div>
                    <label className="block text-sm font-medium text-(--ink-soft) mb-2">
                      Default Date Range
                    </label>
                    <Select
                      value={userPrefs?.default_date_range ?? '30'}
                      onValueChange={(v) => updatePrefs({ default_date_range: v })}
                    >
                      <SelectTrigger className="w-full px-4 py-2 bg-background border border-(--hairline) text-(--ink) rounded-lg focus-ring">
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
                    <label className="block text-sm font-medium text-(--ink-soft) mb-2">
                      Export Format
                    </label>
                    <Select
                      value={userPrefs?.export_format ?? 'csv'}
                      onValueChange={(v) => updatePrefs({ export_format: v })}
                    >
                      <SelectTrigger className="w-full px-4 py-2 bg-background border border-(--hairline) text-(--ink) rounded-lg focus-ring">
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
                    <label className="block text-sm font-medium text-(--ink-soft) mb-2">
                      Language
                    </label>
                    <Select value={userPrefs?.locale ?? 'en-US'} disabled>
                      <SelectTrigger className="w-full px-4 py-2 bg-background border border-(--hairline) text-(--ink) rounded-lg focus-ring">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="en-US">English (United States)</SelectItem>
                      </SelectContent>
                    </Select>
                    <p className="text-xs text-(--ink-mute) mt-2">More languages coming soon.</p>
                  </div>

                  <div className="flex items-center justify-between p-4 bg-(--ink)/5 rounded-2xl">
                    <div>
                      <div className="text-sm font-medium text-(--ink)">Auto-refresh Data</div>
                      <div className="text-xs text-(--ink-mute)">Automatically refresh dashboard data every 5 minutes</div>
                    </div>
                    <label className="relative inline-flex items-center cursor-pointer">
                      <input
                        type="checkbox"
                        checked={userPrefs?.auto_refresh ?? false}
                        onChange={(e) => updatePrefs({ auto_refresh: e.target.checked })}
                          className="sr-only peer"
                      />
                      <div className="w-11 h-6 bg-(--surface-3) peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-(--accent) rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-(--surface) after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-(--surface) after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-(--accent)"></div>
                    </label>
                  </div>

                  <div className="flex items-center justify-between p-4 bg-(--ink)/5 rounded-2xl">
                    <div>
                      <div className="text-sm font-medium text-(--ink)">Reduce motion</div>
                      <div className="text-xs text-(--ink-mute)">Minimize animations and transitions app-wide</div>
                    </div>
                    <label className="relative inline-flex items-center cursor-pointer">
                      <input
                        type="checkbox"
                        checked={userPrefs?.reduced_motion ?? false}
                        onChange={(e) => updatePrefs({ reduced_motion: e.target.checked })}
                          className="sr-only peer"
                      />
                      <div className="w-11 h-6 bg-(--surface-3) peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-(--accent) rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-(--surface) after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-(--surface) after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-(--accent)"></div>
                    </label>
                  </div>

                  <p className="text-xs text-(--ink-mute)">Preferences save automatically and follow you to other devices.</p>
                </div>
                </div>

                {/* Anomaly notifications */}
                <div className="bg-(--surface) rounded-3xl p-6 backdrop-blur-sm">
                  <div className="flex items-center gap-3 mb-6">
                    <div className="w-12 h-12 rounded-2xl bg-(--accent-2) flex items-center justify-center shadow-(--shadow-md)">
                      <Bell className="w-6 h-6 text-(--ink)" />
                    </div>
                    <div>
                      <h3 className="text-lg font-semibold text-(--ink)">Anomaly notifications</h3>
                      <p className="text-sm text-(--ink-mute)">
                        Clarion can alert you when key metrics shift unexpectedly. Conservative defaults keep volume low.
                      </p>
                    </div>
                  </div>

                  <div className="space-y-6">
                    {/* Master switch */}
                    <div className="flex items-center justify-between p-4 bg-(--ink)/5 rounded-2xl">
                      <div>
                        <div className="text-sm font-medium text-(--ink)">Get anomaly notifications</div>
                        {!(userPrefs?.anomaly_notifications_enabled ?? true) && (
                          <div className="text-xs text-(--ink-mute) mt-1">
                            Anomaly notifications are paused for your account.
                          </div>
                        )}
                      </div>
                      <label className="relative inline-flex items-center cursor-pointer">
                        <input
                          type="checkbox"
                          checked={userPrefs?.anomaly_notifications_enabled ?? true}
                          onChange={(e) => updatePrefs({ anomaly_notifications_enabled: e.target.checked })}
                          className="sr-only peer"
                          aria-label="Get anomaly notifications"
                        />
                        <div className="w-11 h-6 bg-(--surface-3) peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-(--accent) rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-(--surface) after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-(--surface) after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-(--accent)"></div>
                      </label>
                    </div>

                    {/* Sensitivity radio */}
                    <fieldset
                      className="space-y-2"
                      disabled={!(userPrefs?.anomaly_notifications_enabled ?? true)}
                    >
                      <legend className="block text-sm font-medium text-(--ink-soft) mb-2">
                        Sensitivity
                      </legend>
                      {([
                        { value: 'low', title: 'Low', desc: 'Only the largest shifts (recommended for noise-averse teams)' },
                        { value: 'medium', title: 'Medium', desc: 'Balanced (default — recommended for most accounts)' },
                        { value: 'high', title: 'High', desc: 'More frequent alerts (recommended if you want broader coverage)' },
                      ] as const).map((opt) => {
                        const current = userPrefs?.anomaly_sensitivity ?? 'medium'
                        const checked = current === opt.value
                        const enabled = userPrefs?.anomaly_notifications_enabled ?? true
                        return (
                          <label
                            key={opt.value}
                            className={`flex items-start gap-3 p-3 rounded-2xl border transition-colors ${
                              checked
                                ? 'border-(--accent) bg-(--accent)/10'
                                : 'border-(--hairline) bg-(--ink)/5 hover:bg-(--ink)/10'
                            } ${enabled ? 'cursor-pointer' : 'cursor-not-allowed opacity-60'}`}
                          >
                            <input
                              type="radio"
                              name="anomaly-sensitivity"
                              value={opt.value}
                              checked={checked}
                              onChange={() => updatePrefs({ anomaly_sensitivity: opt.value })}
                              className="mt-1 text-(--accent) focus:ring-(--accent)"
                            />
                            <div className="flex-1">
                              <div className="text-sm font-medium text-(--ink)">{opt.title}</div>
                              <div className="text-xs text-(--ink-mute)">{opt.desc}</div>
                            </div>
                          </label>
                        )
                      })}
                    </fieldset>

                    {/* Min confidence slider — visually subdued "advanced" treatment */}
                    <div
                      className="p-4 rounded-2xl border border-dashed border-(--hairline) opacity-80"
                      aria-disabled={!(userPrefs?.anomaly_notifications_enabled ?? true)}
                    >
                      <div className="flex items-center justify-between mb-2">
                        <label
                          htmlFor="anomaly-min-confidence"
                          className="block text-sm font-medium text-(--ink-soft)"
                        >
                          Minimum confidence
                          <span className="ml-2 text-xs italic text-(--ink-mute)">Advanced</span>
                        </label>
                        <span className="text-sm font-mono text-(--ink-soft) tabular-nums">
                          {(userPrefs?.anomaly_min_confidence ?? 0.6).toFixed(1)}
                        </span>
                      </div>
                      <input
                        id="anomaly-min-confidence"
                        type="range"
                        min={0.4}
                        max={0.9}
                        step={0.1}
                        disabled={!(userPrefs?.anomaly_notifications_enabled ?? true)}
                        value={userPrefs?.anomaly_min_confidence ?? 0.6}
                        onChange={(e) =>
                          updatePrefs({ anomaly_min_confidence: Number(e.target.value) })
                        }
                        className="w-full accent-(--accent) cursor-pointer disabled:cursor-not-allowed"
                        aria-label="Minimum confidence"
                      />
                      <p className="text-xs italic text-(--ink-mute) mt-2">
                        Lower values surface more uncertain signals. Default 0.6.
                      </p>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* Email Management */}
            {activeTab === 'emails' && (
              <div className="bg-(--surface) rounded-3xl p-6 backdrop-blur-sm">
                <div className="flex items-center gap-3 mb-6">
                  <div className="w-12 h-12 rounded-2xl bg-(--accent-2) flex items-center justify-center shadow-(--shadow-md)">
                    <Mail className="w-6 h-6 text-(--ink)" />
                  </div>
                  <div>
                    <h3 className="text-lg font-semibold text-(--ink)">Email Management</h3>
                    <p className="text-sm text-(--ink-mute)">Add and manage email addresses for receiving notifications</p>
                  </div>
                </div>
                <div className="space-y-6">
                  {/* Add New Email */}
                  <div className="p-4 bg-(--ink)/5 rounded-2xl">
                    <div className="flex gap-2">
                      <Input
                        placeholder="Enter email address"
                        type="email"
                        value={newEmailAddress}
                        onChange={(e) => setNewEmailAddress(e.target.value)}
                        className="flex-1"
                      />
                      <Button
                        onClick={handleAddEmail}
                        isLoading={isAddingEmail}
                        className="flex-shrink-0"
                      >
                        <Plus className="w-4 h-4 mr-2" />
                        Add Email
                      </Button>
                    </div>
                  </div>

                  {/* Email List */}
                  <div className="space-y-3">
                    {emailPreferences.length === 0 ? (
                      <div className="text-center py-8 text-(--ink-mute)">
                        <Mail className="w-12 h-12 mx-auto mb-3 opacity-50" />
                        <p>No email addresses added yet</p>
                        <p className="text-sm mt-1">Add an email address above to receive notifications</p>
                      </div>
                    ) : (
                      emailPreferences.map((emailPref) => (
                        <div
                          key={emailPref.id}
                          className="p-4 bg-(--ink)/5 rounded-2xl"
                        >
                          <div className="flex items-start justify-between">
                            <div className="flex-1">
                              <div className="flex items-center gap-2 mb-2">
                                <Mail className="w-4 h-4 text-(--accent-2)" />
                                <span className="font-medium text-(--ink)">{emailPref.email}</span>
                                {emailPref.is_primary && (
                                  <span className="px-2 py-0.5 text-xs bg-(--accent-2-soft) text-(--accent-2) rounded">
                                    Primary
                                  </span>
                                )}
                              </div>

                              <div className="space-y-2 ml-6">
                                  <label className="flex items-center gap-2 text-sm text-(--ink-soft) cursor-pointer">
                                    <input
                                      type="checkbox"
                                      checked={emailPref.email_notifications_enabled}
                                      onChange={(e) => handleToggleEmailPref(emailPref.id, 'email_notifications_enabled', e.target.checked)}
                                      className="rounded text-(--accent) focus:ring-(--accent)"
                                    />
                                    Email Notifications
                                  </label>
                                  <label className="flex items-center gap-2 text-sm text-(--ink-soft) cursor-pointer">
                                    <input
                                      type="checkbox"
                                      checked={emailPref.campaign_alerts_enabled}
                                      onChange={(e) => handleToggleEmailPref(emailPref.id, 'campaign_alerts_enabled', e.target.checked)}
                                      className="rounded text-(--accent) focus:ring-(--accent)"
                                    />
                                    Campaign Alerts
                                  </label>
                                  <label className="flex items-center gap-2 text-sm text-(--ink-soft) cursor-pointer">
                                    <input
                                      type="checkbox"
                                      checked={emailPref.weekly_digest_enabled}
                                      onChange={(e) => handleToggleEmailPref(emailPref.id, 'weekly_digest_enabled', e.target.checked)}
                                      className="rounded text-(--accent) focus:ring-(--accent)"
                                    />
                                    Weekly Digest
                                  </label>
                                </div>
                            </div>

                            <button
                              onClick={() => handleDeleteEmail(emailPref.id)}
                              className="text-(--ink-mute) hover:text-(--crit) transition-colors"
                            >
                              <Trash2 className="w-4 h-4" />
                            </button>
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </div>
            )}

            {/* Campaign Alerts */}
            {activeTab === 'alerts' && (
              <div className="bg-(--surface) rounded-3xl p-6 backdrop-blur-sm">
                <div className="flex items-center justify-between mb-6">
                  <div className="flex items-center gap-3">
                    <div className="w-12 h-12 rounded-2xl bg-(--warn) flex items-center justify-center shadow-(--shadow-md)">
                      <Bell className="w-6 h-6 text-(--ink)" />
                    </div>
                    <div>
                      <h3 className="text-lg font-semibold text-(--ink)">Campaign Alerts</h3>
                      <p className="text-sm text-(--ink-mute)">Set up alerts for campaign performance thresholds</p>
                    </div>
                  </div>
                  <Button
                    onClick={() => setShowAlertForm(!showAlertForm)}
                    size="sm"
                  >
                    <Plus className="w-4 h-4 mr-2" />
                    New Alert
                  </Button>
                </div>
                <div className="space-y-6">
                  {/* Alert Creation Form */}
                  {showAlertForm && (
                    <div className="p-5 bg-(--ink)/5 rounded-2xl space-y-4">
                      <h4 className="font-medium text-(--ink)">Create New Alert</h4>

                      <div>
                        <label className="block text-sm font-medium text-(--ink-soft) mb-2">
                          Campaign <span className="text-(--crit)">*</span>
                        </label>
                        <Select
                          value={newAlert.campaign_id === 0 ? '__none__' : newAlert.campaign_id.toString()}
                          onValueChange={(val) => {
                            const campaignId = val === '__none__' ? 0 : parseInt(val)
                            const campaign = availableCampaigns.find(c => c.campaign_id === campaignId)
                            setNewAlert({
                              ...newAlert,
                              campaign_id: campaignId,
                              campaign_name: campaign?.campaign_name || ''
                            })
                          }}
                        >
                          <SelectTrigger className="w-full px-4 py-2 bg-background border border-(--hairline) text-(--ink) rounded-lg focus-ring">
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
                        <p className="text-xs text-(--ink-mute) mt-1">
                          Select the campaign you want to monitor
                        </p>
                      </div>

                      <div className="grid grid-cols-2 gap-4">
                        <div>
                          <label className="block text-sm font-medium text-(--ink-soft) mb-2">
                            Metric
                          </label>
                          <Select value={newAlert.alert_type} onValueChange={(val) => setNewAlert({ ...newAlert, alert_type: val })}>
                            <SelectTrigger className="w-full px-4 py-2 bg-background border border-(--hairline) text-(--ink) rounded-lg focus-ring">
                              <SelectValue placeholder="Select metric" />
                            </SelectTrigger>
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
                          <label className="block text-sm font-medium text-(--ink-soft) mb-2">
                            Condition
                          </label>
                          <Select value={newAlert.comparison_operator} onValueChange={(val) => setNewAlert({ ...newAlert, comparison_operator: val })}>
                            <SelectTrigger className="w-full px-4 py-2 bg-background border border-(--hairline) text-(--ink) rounded-lg focus-ring">
                              <SelectValue placeholder="Select condition" />
                            </SelectTrigger>
                            <SelectContent>
                              <SelectItem value=">">Greater than</SelectItem>
                              <SelectItem value="<">Less than</SelectItem>
                              <SelectItem value=">=">Greater than or equal</SelectItem>
                              <SelectItem value="<=">Less than or equal</SelectItem>
                            </SelectContent>
                          </Select>
                        </div>
                      </div>

                      <Input
                        label="Threshold Value"
                        type="number"
                        placeholder="Enter threshold value"
                        value={newAlert.threshold_value}
                        onChange={(e) => setNewAlert({ ...newAlert, threshold_value: parseFloat(e.target.value) })}
                      />

                      <div>
                        <label className="block text-sm font-medium text-(--ink-soft) mb-2">
                          Notification Method
                        </label>
                        <Select value={newAlert.notification_method} onValueChange={(val) => setNewAlert({ ...newAlert, notification_method: val })}>
                          <SelectTrigger className="w-full px-4 py-2 bg-background border border-(--hairline) text-(--ink) rounded-lg focus-ring">
                            <SelectValue placeholder="Select method" />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="both">Email & In-App</SelectItem>
                            <SelectItem value="email">Email Only</SelectItem>
                            <SelectItem value="in_app">In-App Only</SelectItem>
                          </SelectContent>
                        </Select>
                      </div>

                      <div className="flex gap-2">
                        <Button onClick={handleCreateAlert} isLoading={isLoading}>
                          <Check className="w-4 h-4 mr-2" />
                          Create Alert
                        </Button>
                        <Button
                          variant="secondary"
                          onClick={() => setShowAlertForm(false)}
                        >
                          <X className="w-4 h-4 mr-2" />
                          Cancel
                        </Button>
                      </div>
                    </div>
                  )}

                  {/* Alerts List */}
                  <div className="space-y-3">
                    {campaignAlerts.length === 0 ? (
                      <div className="text-center py-8 text-(--ink-mute)">
                        <Bell className="w-12 h-12 mx-auto mb-3 opacity-50" />
                        <p>No campaign alerts configured</p>
                        <p className="text-sm mt-1">Create an alert to get notified about campaign performance</p>
                      </div>
                    ) : (
                      campaignAlerts.map((alert) => (
                        <div
                          key={alert.id}
                          className={`p-4 rounded-lg border transition-all ${
                            alert.is_active
                              ? 'bg-(--surface-2) border-(--hairline)'
                              : 'bg-(--surface-2) border-(--hairline) opacity-60'
                          }`}
                        >
                          <div className="flex items-start justify-between">
                            <div className="flex-1">
                              <div className="flex items-center gap-2 mb-2">
                                <TrendingUp className="w-4 h-4 text-(--accent)" />
                                <span className="font-medium text-(--ink)">
                                  {alert.campaign_name || 'All Campaigns'}
                                </span>
                                <span className="px-2 py-0.5 text-xs bg-(--accent-soft) text-(--accent) rounded">
                                  {alert.alert_type.toUpperCase()}
                                </span>
                              </div>

                              <p className="text-sm text-(--ink-soft) ml-6">
                                Alert when {alert.alert_type} is {alert.comparison_operator} {alert.threshold_value}
                              </p>

                              <div className="flex items-center gap-4 ml-6 mt-2">
                                <span className="text-xs text-(--ink-mute)">
                                  Method: {alert.notification_method}
                                </span>
                                <span className="text-xs text-(--ink-mute)">
                                  Created: {new Date(alert.created_at).toLocaleDateString()}
                                </span>
                              </div>
                            </div>

                            <div className="flex items-center gap-2">
                              <label className="relative inline-flex items-center cursor-pointer">
                                <input
                                  type="checkbox"
                                  checked={alert.is_active}
                                  onChange={() => handleToggleAlert(alert.id, alert.is_active)}
                                  className="sr-only peer"
                                />
                                <div className="w-9 h-5 bg-(--surface-3) peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-(--accent) rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-(--surface) after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-(--surface) after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-(--accent)"></div>
                              </label>
                              <button
                                onClick={() => handleDeleteAlert(alert.id)}
                                className="text-(--ink-mute) hover:text-(--crit) transition-colors"
                              >
                                <Trash2 className="w-4 h-4" />
                              </button>
                            </div>
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </div>
            )}

            {/* Token Usage */}
            {activeTab === 'usage' && (
              <>
                {/* Summary Cards */}
                <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mb-4">
                  <div className="bg-(--surface) rounded-3xl p-5 backdrop-blur-sm">
                    <div className="flex items-center gap-3">
                      <div className="w-12 h-12 rounded-2xl bg-(--accent) flex items-center justify-center shadow-(--shadow-md)">
                        <Zap className="w-6 h-6 text-(--ink)" />
                      </div>
                      <div>
                        <p className="text-xs text-(--ink-mute)">Total Tokens</p>
                        <p className="text-xl font-bold text-(--ink)">
                          {isUsageLoading ? '...' : tokenUsageApi.formatTokens(usageSummary?.total_tokens || 0)}
                        </p>
                      </div>
                    </div>
                  </div>

                  <div className="bg-(--surface) rounded-3xl p-5 backdrop-blur-sm">
                    <div className="flex items-center gap-3">
                      <div className="w-12 h-12 rounded-2xl bg-(--ok) flex items-center justify-center shadow-(--shadow-md)">
                        <DollarSign className="w-6 h-6 text-(--ink)" />
                      </div>
                      <div>
                        <p className="text-xs text-(--ink-mute)">Total Cost</p>
                        <p className="text-xl font-bold text-(--ink)">
                          {isUsageLoading ? '...' : usageSummary?.total_cost_usd || '$0.00'}
                        </p>
                      </div>
                    </div>
                  </div>

                  <div className="bg-(--surface) rounded-3xl p-5 backdrop-blur-sm">
                    <div className="flex items-center gap-3">
                      <div className="w-12 h-12 rounded-2xl bg-(--accent-2) flex items-center justify-center shadow-(--shadow-md)">
                        <BarChart3 className="w-6 h-6 text-(--ink)" />
                      </div>
                      <div>
                        <p className="text-xs text-(--ink-mute)">API Calls</p>
                        <p className="text-xl font-bold text-(--ink)">
                          {isUsageLoading ? '...' : usageSummary?.total_api_calls?.toLocaleString() || '0'}
                        </p>
                      </div>
                    </div>
                  </div>

                  <div className="bg-(--surface) rounded-3xl p-5 backdrop-blur-sm">
                    <div className="flex items-center gap-3">
                      <div className="w-12 h-12 rounded-2xl bg-(--warn) flex items-center justify-center shadow-(--shadow-md)">
                        <Clock className="w-6 h-6 text-(--ink)" />
                      </div>
                      <div>
                        <p className="text-xs text-(--ink-mute)">Avg Cost/Call</p>
                        <p className="text-xl font-bold text-(--ink)">
                          {isUsageLoading ? '...' : tokenUsageApi.formatCost(usageSummary?.avg_cost_per_call_cents || 0)}
                        </p>
                      </div>
                    </div>
                  </div>
                </div>

                {/* Date Range Selector */}
                <div className="bg-(--surface) rounded-3xl p-5 mb-4 backdrop-blur-sm">
                  <div className="flex items-center justify-between">
                    <h3 className="text-(--ink) font-medium">Time Period</h3>
                    <div className="flex gap-2">
                      {[7, 14, 30, 90].map((days) => (
                        <button
                          key={days}
                          onClick={() => setUsageDays(days)}
                          className={`px-4 py-2 rounded-xl text-sm font-medium transition-all ${
                            usageDays === days
                              ? 'bg-(--accent) text-(--accent-ink) shadow-(--shadow-md)'
                              : 'bg-(--ink)/5 text-(--ink-mute) hover:text-(--ink) hover:bg-(--ink)/10'
                          }`}
                        >
                          {days}d
                        </button>
                      ))}
                    </div>
                  </div>
                </div>

                {/* Daily Trend Chart */}
                <div className="bg-(--surface) rounded-3xl p-6 mb-4 backdrop-blur-sm">
                  <div className="flex items-center gap-3 mb-5">
                    <div className="w-10 h-10 rounded-2xl bg-(--accent) flex items-center justify-center shadow-(--shadow-md)">
                      <TrendingUp className="w-5 h-5 text-(--ink)" />
                    </div>
                    <h3 className="text-lg font-semibold text-(--ink)">Daily Token Usage</h3>
                  </div>
                  <div>
                    {isUsageLoading ? (
                      <div className="h-64 flex items-center justify-center text-(--ink-mute)">
                        <div className="animate-spin w-8 h-8 border-2 border-(--accent) border-t-transparent rounded-full"></div>
                      </div>
                    ) : dailyTrend.length === 0 ? (
                      <div className="h-64 flex items-center justify-center text-(--ink-mute)">
                        <div className="text-center">
                          <BarChart3 className="w-12 h-12 mx-auto mb-3 opacity-50" />
                          <p>No usage data available</p>
                          <p className="text-sm mt-1">Start using AI features to see your usage</p>
                        </div>
                      </div>
                    ) : (
                      <div className="h-64">
                        <ResponsiveContainer width="100%" height="100%">
                          <LineChart data={dailyTrend}>
                            <CartesianGrid strokeDasharray="3 3" stroke="var(--hairline-2)" />
                            <XAxis
                              dataKey="date"
                              stroke="var(--ink-mute)"
                              tick={{ fill: 'var(--ink-mute)', fontSize: 12 }}
                              tickFormatter={(value: string) => new Date(value).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}
                            />
                            <YAxis
                              stroke="var(--ink-mute)"
                              tick={{ fill: 'var(--ink-mute)', fontSize: 12 }}
                              tickFormatter={(value: number) => tokenUsageApi.formatTokens(value)}
                            />
                            <Tooltip
                              contentStyle={{
                                backgroundColor: 'var(--surface-2)',
                                border: '1px solid var(--hairline-2)',
                                borderRadius: '8px'
                              }}
                              labelStyle={{ color: 'var(--ink-mute)' }}
                              formatter={(value: number, name: string) => [
                                name === 'total_tokens' ? tokenUsageApi.formatTokens(value) : tokenUsageApi.formatCost(value),
                                name === 'total_tokens' ? 'Tokens' : 'Cost'
                              ]}
                            />
                            <Legend />
                            <Line
                              type="monotone"
                              dataKey="total_tokens"
                              name="Tokens"
                              stroke="var(--accent)"
                              strokeWidth={2}
                              dot={{ fill: 'var(--accent)', strokeWidth: 2 }}
                            />
                            <Line
                              type="monotone"
                              dataKey="total_cost_cents"
                              name="Cost (cents)"
                              stroke="var(--ok)"
                              strokeWidth={2}
                              dot={{ fill: 'var(--ok)', strokeWidth: 2 }}
                            />
                          </LineChart>
                        </ResponsiveContainer>
                      </div>
                    )}
                  </div>
                </div>

                {/* Usage by Feature */}
                <div className="bg-(--surface) rounded-3xl p-6 backdrop-blur-sm">
                  <div className="flex items-center gap-3 mb-5">
                    <div className="w-10 h-10 rounded-2xl bg-(--accent-2) flex items-center justify-center shadow-(--shadow-md)">
                      <Coins className="w-5 h-5 text-(--ink)" />
                    </div>
                    <h3 className="text-lg font-semibold text-(--ink)">Usage by Feature</h3>
                  </div>
                  <div>
                    {isUsageLoading ? (
                      <div className="py-8 text-center text-(--ink-mute)">
                        <div className="animate-spin w-8 h-8 border-2 border-(--accent-2) border-t-transparent rounded-full mx-auto"></div>
                      </div>
                    ) : usageByEndpoint.length === 0 ? (
                      <div className="py-8 text-center text-(--ink-mute)">
                        <Coins className="w-12 h-12 mx-auto mb-3 opacity-50" />
                        <p>No usage data yet</p>
                      </div>
                    ) : (
                      <div className="space-y-3">
                        {usageByEndpoint.map((endpoint, index) => {
                          const maxTokens = Math.max(...usageByEndpoint.map(e => e.total_tokens))
                          const percentage = (endpoint.total_tokens / maxTokens) * 100
                          return (
                            <div key={index} className="p-4 bg-(--ink)/5 rounded-2xl">
                              <div className="flex items-center justify-between mb-2">
                                <span className="text-(--ink) font-medium">
                                  {tokenUsageApi.getEndpointName(endpoint.endpoint)}
                                </span>
                                <span className="text-(--ok) font-semibold">
                                  {endpoint.total_cost_usd}
                                </span>
                              </div>
                              <div className="flex items-center gap-4 text-sm text-(--ink-mute)">
                                <span>{endpoint.total_calls} calls</span>
                                <span>{tokenUsageApi.formatTokens(endpoint.total_tokens)} tokens</span>
                                <span>{Math.round(endpoint.avg_tokens_per_call)} avg/call</span>
                              </div>
                              <div className="mt-3 h-2 bg-(--surface-3) rounded-full overflow-hidden">
                                <div
                                  className="h-full bg-(--accent) rounded-full transition-all"
                                  style={{ width: `${percentage}%` }}
                                />
                              </div>
                            </div>
                          )
                        })}
                      </div>
                    )}
                  </div>
                </div>
              </>
            )}

            {/* My Groups Tab */}
            {activeTab === 'my-groups' && <MyGroupsPanel />}

            {/* Lead Transfer Tab (Admin Only) */}
            {activeTab === 'lead-transfer' && (
              <>
                {/* Header Card */}
                <div className="bg-(--surface) rounded-3xl p-6 backdrop-blur-sm">
                  <div className="flex items-center justify-between mb-6">
                    <div className="flex items-center gap-3">
                      <div className="w-12 h-12 rounded-2xl bg-(--warn) flex items-center justify-center shadow-(--shadow-md)">
                        <ArrowRightLeft className="w-6 h-6 text-(--ink)" />
                      </div>
                      <div>
                        <h3 className="text-lg font-semibold text-(--ink)">SF Lead Transfer</h3>
                        <p className="text-sm text-(--ink-mute)">
                          Transfer Meta-originated Salesforce leads to external tenant orgs
                        </p>
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        onClick={() => fetchTransferData()}
                        className="px-3 py-2 rounded-xl text-sm text-(--ink-mute) hover:text-(--ink) hover:bg-(--ink)/5 transition-all"
                        title="Refresh"
                      >
                        <RefreshCw className="w-4 h-4" />
                      </button>
                      <button
                        onClick={() => handleTriggerTransfer(undefined, false)}
                        disabled={triggeringOrgId === 'all'}
                        className="px-4 py-2 rounded-xl text-sm bg-(--accent-soft) text-(--accent) transition-all disabled:opacity-50"
                      >
                        {triggeringOrgId === 'all' ? 'Running...' : 'Run All Now'}
                      </button>
                      <button
                        onClick={() => { setShowAddTransferForm(true); setNewTransferOrgId(''); setNewTransferSources([]) }}
                        className="px-4 py-2 rounded-xl text-sm bg-(--ok) text-white hover:brightness-110 transition-all flex items-center gap-2"
                      >
                        <Plus className="w-4 h-4" />
                        Add Configuration
                      </button>
                    </div>
                  </div>

                  {isTransferLoading ? (
                    <div className="py-8 text-center text-(--ink-mute)">
                      <div className="animate-spin w-8 h-8 border-2 border-(--warn) border-t-transparent rounded-full mx-auto"></div>
                      <p className="mt-3 text-sm">Loading transfer configurations...</p>
                    </div>
                  ) : transferConfigs.length === 0 && !showAddTransferForm ? (
                    <div className="py-8 text-center text-(--ink-mute)">
                      <ArrowRightLeft className="w-10 h-10 mx-auto mb-3 opacity-30" />
                      <p className="text-sm">No transfer configurations yet</p>
                      <p className="text-xs mt-1">Click "Add Configuration" to set up lead transfers for a tenant org</p>
                    </div>
                  ) : (
                    <div className="space-y-3">
                      {transferConfigs.map((config: any) => {
                        const status = transferStatuses.find((s: any) => s.org_id === config.org_id)
                        const isEditing = editingTransferOrgId === config.org_id
                        return (
                          <div key={config.org_id} className="bg-(--surface-3) rounded-2xl p-4">
                            <div className="flex items-center justify-between">
                              <div className="flex-1">
                                <div className="flex items-center gap-3">
                                  <h4 className="text-(--ink) font-medium">{config.org_name}</h4>
                                  <span className={`px-2 py-0.5 rounded-full text-xs ${config.enabled ? 'bg-(--ok-soft) text-(--ok)' : 'bg-(--surface-3) text-(--ink-mute)'}`}>
                                    {config.enabled ? 'Active' : 'Disabled'}
                                  </span>
                                </div>
                                {!isEditing && (
                                  <div className="mt-2 flex flex-wrap gap-1.5">
                                    {config.source_lead_sources?.map((src: string) => (
                                      <span key={src} className="px-2 py-1 rounded-lg text-xs bg-(--warn-soft) text-(--warn) border border-(--warn-line)">
                                        {src}
                                      </span>
                                    ))}
                                  </div>
                                )}
                                {isEditing && (
                                  <div className="mt-3 space-y-2">
                                    <p className="text-xs text-(--ink-mute)">Select lead sources:</p>
                                    <div className="flex flex-wrap gap-1.5">
                                      {availableLeadSources.map(source => (
                                        <button
                                          key={source}
                                          onClick={() => toggleLeadSource(source, editingTransferSources, setEditingTransferSources)}
                                          className={`px-2 py-1 rounded-lg text-xs border transition-all ${
                                            editingTransferSources.includes(source)
                                              ? 'bg-(--warn-soft) text-(--warn) border-(--warn-line)'
                                              : 'bg-(--surface-3) text-(--ink-mute) border-(--hairline) hover:border-(--hairline-2)/50'
                                          }`}
                                        >
                                          {source}
                                        </button>
                                      ))}
                                    </div>
                                    <div className="flex gap-2 mt-2">
                                      <button
                                        onClick={() => { handleUpdateTransferConfig(config.org_id, editingTransferSources); }}
                                        className="px-3 py-1.5 rounded-lg text-xs bg-(--accent-soft) text-(--accent) hover:bg-(--accent-soft)"
                                      >
                                        Save
                                      </button>
                                      <button
                                        onClick={() => setEditingTransferOrgId(null)}
                                        className="px-3 py-1.5 rounded-lg text-xs text-(--ink-mute) hover:text-(--ink) hover:bg-(--ink)/5"
                                      >
                                        Cancel
                                      </button>
                                    </div>
                                  </div>
                                )}
                                {/* Stats row */}
                                {status?.last_run && (
                                  <div className="mt-2 flex items-center gap-4 text-xs text-(--ink-mute)">
                                    <span>Last run: {new Date(status.last_run.ran_at).toLocaleString()}</span>
                                    <span>Transferred: {status.last_run.transferred}</span>
                                    <span>Skipped: {status.last_run.skipped_dup}</span>
                                    {status.pending_count > 0 && (
                                      <span className="text-(--warn)">{status.pending_count} pending</span>
                                    )}
                                  </div>
                                )}
                              </div>
                              <div className="flex items-center gap-1 ml-4">
                                <button
                                  onClick={() => handleUpdateTransferConfig(config.org_id, config.source_lead_sources, !config.enabled)}
                                  className={`p-2 rounded-xl transition-all ${config.enabled ? 'text-(--ok) hover:bg-(--ok-soft)' : 'text-(--ink-mute) hover:bg-(--ink)/5'}`}
                                  title={config.enabled ? 'Disable' : 'Enable'}
                                >
                                  <Power className="w-4 h-4" />
                                </button>
                                <button
                                  onClick={() => { setEditingTransferOrgId(config.org_id); setEditingTransferSources(config.source_lead_sources || []) }}
                                  className="p-2 rounded-xl text-(--ink-mute) hover:text-(--ink) hover:bg-(--ink)/5 transition-all"
                                  title="Edit lead sources"
                                >
                                  <Edit2 className="w-4 h-4" />
                                </button>
                                <button
                                  onClick={() => handleTriggerTransfer(config.org_id, false)}
                                  disabled={triggeringOrgId === config.org_id}
                                  className="p-2 rounded-xl text-(--accent) hover:bg-(--accent-soft) transition-all disabled:opacity-50"
                                  title="Trigger transfer now"
                                >
                                  <Play className="w-4 h-4" />
                                </button>
                                <button
                                  onClick={() => handleDeleteTransferConfig(config.org_id)}
                                  className="p-2 rounded-xl text-(--crit) hover:bg-(--crit-soft) transition-all"
                                  title="Remove configuration"
                                >
                                  <Trash2 className="w-4 h-4" />
                                </button>
                              </div>
                            </div>
                          </div>
                        )
                      })}
                    </div>
                  )}
                </div>

                {/* Add Configuration Form */}
                {showAddTransferForm && (
                  <div className="bg-(--surface) rounded-3xl p-6 backdrop-blur-sm mt-4">
                    <div className="flex items-center gap-3 mb-5">
                      <div className="w-10 h-10 rounded-2xl bg-(--ok) flex items-center justify-center shadow-(--shadow-md)">
                        <Plus className="w-5 h-5 text-(--ink)" />
                      </div>
                      <h3 className="text-lg font-semibold text-(--ink)">New Transfer Configuration</h3>
                    </div>

                    <div className="space-y-4">
                      {/* Target Org Selector */}
                      <div>
                        <label className="block text-sm text-(--ink-mute) mb-2">Target Organization</label>
                        <select
                          value={newTransferOrgId}
                          onChange={(e) => setNewTransferOrgId(e.target.value)}
                          className="w-full bg-(--surface-3) border border-(--hairline) rounded-xl px-4 py-2.5 text-(--ink) text-sm focus:outline-none focus:border-(--accent)"
                        >
                          <option value="">Select an organization...</option>
                          {availableOrgs
                            .filter(org => !transferConfigs.some((c: any) => c.org_id === org.id))
                            .map(org => (
                              <option key={org.id} value={org.id}>{org.name}</option>
                            ))
                          }
                        </select>
                      </div>

                      {/* Lead Sources Multi-select */}
                      <div>
                        <label className="block text-sm text-(--ink-mute) mb-2">Lead Sources to Transfer</label>
                        <div className="flex flex-wrap gap-2">
                          {availableLeadSources.map(source => (
                            <button
                              key={source}
                              onClick={() => toggleLeadSource(source, newTransferSources, setNewTransferSources)}
                              className={`px-3 py-1.5 rounded-xl text-sm border transition-all ${
                                newTransferSources.includes(source)
                                  ? 'bg-(--warn-soft) text-(--warn) border-(--warn-line)'
                                  : 'bg-(--surface-3) text-(--ink-mute) border-(--hairline) hover:border-(--hairline-2)/50'
                              }`}
                            >
                              {source}
                            </button>
                          ))}
                          {availableLeadSources.length === 0 && (
                            <p className="text-xs text-(--ink-mute)">No lead sources found in ClearPath's Salesforce leads</p>
                          )}
                        </div>
                        {newTransferSources.length > 0 && (
                          <p className="mt-2 text-xs text-(--ink-mute)">{newTransferSources.length} source{newTransferSources.length !== 1 ? 's' : ''} selected</p>
                        )}
                      </div>

                      {/* Actions */}
                      <div className="flex gap-3 pt-2">
                        <button
                          onClick={handleCreateTransferConfig}
                          disabled={!newTransferOrgId || newTransferSources.length === 0}
                          className="px-5 py-2.5 rounded-xl text-sm bg-(--ok) text-white hover:brightness-110 transition-all disabled:opacity-50 disabled:cursor-not-allowed"
                        >
                          Create Configuration
                        </button>
                        <button
                          onClick={() => setShowAddTransferForm(false)}
                          className="px-5 py-2.5 rounded-xl text-sm text-(--ink-mute) hover:text-(--ink) hover:bg-(--ink)/5 transition-all"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  </div>
                )}
              </>
            )}

            {/* Meta Forms → CTM Tab (Admin Only) */}
            {activeTab === 'meta-forms' && (
              <MetaFormsSettings
                onFlash={(kind, text) => {
                  if (kind === 'success') {
                    setSuccessMessage(text)
                    setErrorMessage(null)
                    setTimeout(() => setSuccessMessage(null), 4000)
                  } else {
                    setErrorMessage(text)
                    setSuccessMessage(null)
                    setTimeout(() => setErrorMessage(null), 6000)
                  }
                }}
              />
            )}
          </div>
        </div>
      </main>
    </div>
  )
}