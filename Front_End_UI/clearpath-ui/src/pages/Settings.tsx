import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowLeft, User, Lock, Bell, Save, AlertCircle, Mail, Plus, Trash2, Check, X, TrendingUp, Building2, Shield, DollarSign, Calendar, Edit2, Sliders } from 'lucide-react'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/Card'
import { ProfileButton } from '../components/ProfileButton'
import { authApi } from '../services/authApi'
import notificationApi, { type EmailPreference, type CampaignAlert, type CampaignOption } from '../services/notificationApi'
import { API_URL } from '../config'

type TabType = 'account' | 'facility' | 'preferences' | 'notifications' | 'emails' | 'alerts'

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
  const navigate = useNavigate()
  const [activeTab, setActiveTab] = useState<TabType>('account')
  const [isLoading, setIsLoading] = useState(false)
  const [successMessage, setSuccessMessage] = useState<string | null>(null)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  // Account Settings State
  const user = authApi.getUser()
  const [fullName, setFullName] = useState(user?.full_name || '')
  const [email, setEmail] = useState(user?.email || '')
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')

  // Preferences State
  const [defaultDateRange, setDefaultDateRange] = useState(
    localStorage.getItem('defaultDateRange') || '30'
  )
  const [autoRefresh, setAutoRefresh] = useState(
    localStorage.getItem('autoRefresh') === 'true'
  )
  const [exportFormat, setExportFormat] = useState(
    localStorage.getItem('exportFormat') || 'csv'
  )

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

  // Fetch email preferences, campaign alerts, and facility settings
  useEffect(() => {
    if (activeTab === 'emails') {
      fetchEmailPreferences()
    } else if (activeTab === 'alerts') {
      fetchCampaignAlerts()
      fetchAvailableCampaigns()
    } else if (activeTab === 'facility') {
      fetchFacilitySettings()
      fetchServiceRates()
    }
  }, [activeTab])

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
      await authApi.updateProfile(fullName)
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

    if (newPassword.length < 8) {
      setErrorMessage('New password must be at least 8 characters')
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

  const handleSavePreferences = () => {
    clearMessages()

    localStorage.setItem('defaultDateRange', defaultDateRange)
    localStorage.setItem('autoRefresh', String(autoRefresh))
    localStorage.setItem('exportFormat', exportFormat)

    setSuccessMessage('Preferences saved successfully!')
    setTimeout(() => setSuccessMessage(null), 3000)
  }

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
    { id: 'facility' as TabType, label: 'Facility / B.E.N.', icon: Building2 },
    { id: 'preferences' as TabType, label: 'Preferences', icon: Sliders },
    { id: 'emails' as TabType, label: 'Email Management', icon: Mail },
    { id: 'alerts' as TabType, label: 'Campaign Alerts', icon: Bell },
  ]

  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-900 via-navy-800 to-navy-900">
      {/* Header */}
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-50 relative shadow-lg shadow-cyan-500/5">
        {/* Subtle top glow line */}
        <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/30 to-transparent"></div>

        <div className="flex items-center justify-between">
          <div className="flex items-center gap-6">
            {/* Logo */}
            <div className="relative group">
              <div className="absolute -inset-1 bg-gradient-to-r from-cyan-500 to-blue-600 rounded-xl opacity-30 group-hover:opacity-50 blur transition duration-300"></div>
              <img src="/clearpath-logo.png" alt="ClarionLabs.AI Logo" className="relative h-11 w-11 object-contain" />
            </div>

            {/* Back Button */}
            <Button
              variant="tertiary"
              size="sm"
              onClick={() => navigate('/home')}
              className="hover:bg-cyan-500/10 hover:border-cyan-500/30 transition-all duration-200"
            >
              <ArrowLeft className="w-4 h-4 mr-2" />
              Back to Home
            </Button>

            {/* Title */}
            <div className="h-8 w-px bg-gradient-to-b from-transparent via-cyan-500/30 to-transparent"></div>
            <h1 className="text-2xl font-bold bg-gradient-to-r from-white via-cyan-100 to-blue-100 bg-clip-text text-transparent">
              Settings
            </h1>
          </div>

          <ProfileButton />
        </div>

        {/* Bottom subtle glow line */}
        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent"></div>
      </header>

      {/* Main Content */}
      <main className="max-w-6xl mx-auto px-6 py-8">
        {/* Success/Error Messages */}
        {successMessage && (
          <div className="mb-6 p-4 bg-green-500/10 border border-green-500/30 rounded-brand text-green-400 flex items-center gap-3 shadow-lg shadow-green-500/5">
            <Check className="w-5 h-5 flex-shrink-0" />
            {successMessage}
          </div>
        )}

        {errorMessage && (
          <div className="mb-6 p-4 bg-red-500/10 border border-red-500/30 rounded-brand text-red-400 flex items-center gap-3 shadow-lg shadow-red-500/5">
            <AlertCircle className="w-5 h-5 flex-shrink-0" />
            {errorMessage}
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
          {/* Sidebar Navigation */}
          <div className="lg:col-span-1">
            <Card>
              <CardContent className="p-4">
                <nav className="space-y-2">
                  {tabs.map((tab) => {
                    const Icon = tab.icon
                    return (
                      <button
                        key={tab.id}
                        onClick={() => {
                          setActiveTab(tab.id)
                          clearMessages()
                        }}
                        className={`w-full flex items-center gap-3 px-4 py-3 rounded-brand transition-all duration-200 ${
                          activeTab === tab.id
                            ? 'bg-gradient-to-r from-cyan-500/20 to-blue-500/10 text-cyan-400 border border-cyan-500/30 shadow-lg shadow-cyan-500/10'
                            : 'text-gray-400 hover:text-white hover:bg-navy-700/50 border border-transparent hover:border-navy-500/30'
                        }`}
                      >
                        <Icon className="w-5 h-5" />
                        <span className="font-medium">{tab.label}</span>
                      </button>
                    )
                  })}
                </nav>
              </CardContent>
            </Card>
          </div>

          {/* Content Area */}
          <div className="lg:col-span-3 space-y-6">
            {/* Account Settings */}
            {activeTab === 'account' && (
              <>
                <Card>
                  <CardHeader>
                    <div className="flex items-center gap-3">
                      <div className="p-2.5 bg-gradient-to-br from-cyan-500/20 to-blue-500/10 rounded-brand border border-cyan-500/20">
                        <User className="w-6 h-6 text-cyan-400" />
                      </div>
                      <div>
                        <CardTitle>Profile Information</CardTitle>
                        <p className="text-sm text-gray-400 mt-1">Manage your account details and preferences</p>
                      </div>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-4">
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
                    <p className="text-xs text-gray-400">
                      Email changes require contacting support
                    </p>
                    <Button
                      onClick={handleUpdateProfile}
                      isLoading={isLoading}
                      className="w-full sm:w-auto"
                    >
                      <Save className="w-4 h-4 mr-2" />
                      Update Profile
                    </Button>
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader>
                    <div className="flex items-center gap-3">
                      <div className="p-2.5 bg-gradient-to-br from-cyan-500/20 to-blue-500/10 rounded-brand border border-cyan-500/20">
                        <Lock className="w-6 h-6 text-cyan-400" />
                      </div>
                      <div>
                        <CardTitle>Change Password</CardTitle>
                        <p className="text-sm text-gray-400 mt-1">Update your password to keep your account secure</p>
                      </div>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-4">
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
                      placeholder="Enter new password (min 8 characters)"
                    />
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
                  </CardContent>
                </Card>
              </>
            )}

            {/* Facility Settings (for B.E.N. Insurance Eligibility) */}
            {activeTab === 'facility' && (
              <>
                <Card>
                  <CardHeader>
                    <div className="flex items-center gap-3">
                      <div className="p-2.5 bg-gradient-to-br from-cyan-500/20 to-blue-500/10 rounded-brand border border-cyan-500/20">
                        <Building2 className="w-6 h-6 text-cyan-400" />
                      </div>
                      <div>
                        <CardTitle>Facility Configuration</CardTitle>
                        <p className="text-sm text-gray-400 mt-1">
                          Configure your facility's information for insurance eligibility checks (B.E.N.)
                        </p>
                      </div>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-6">
                    {/* Status Banner */}
                    {facilitySettings.is_configured ? (
                      <div className="p-4 bg-green-500/10 border border-green-500/30 rounded-brand flex items-center gap-3 shadow-lg shadow-green-500/5">
                        <Shield className="w-5 h-5 text-green-400 flex-shrink-0" />
                        <div>
                          <p className="text-green-400 font-medium">Facility Configured</p>
                          <p className="text-sm text-gray-400">Your facility information is set up for insurance eligibility checks.</p>
                        </div>
                      </div>
                    ) : (
                      <div className="p-4 bg-yellow-500/10 border border-yellow-500/30 rounded-brand flex items-center gap-3 shadow-lg shadow-yellow-500/5">
                        <AlertCircle className="w-5 h-5 text-yellow-400 flex-shrink-0" />
                        <div>
                          <p className="text-yellow-400 font-medium">Configuration Required</p>
                          <p className="text-sm text-gray-400">Enter your facility's NPI and details to enable accurate insurance eligibility checks.</p>
                        </div>
                      </div>
                    )}

                    {/* NPI Field */}
                    <div>
                      <label className="block text-sm font-medium text-gray-300 mb-2">
                        National Provider Identifier (NPI) <span className="text-red-400">*</span>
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
                      <p className="text-xs text-gray-400 mt-1">
                        Your facility's 10-digit NPI number. Find it at{' '}
                        <a href="https://npiregistry.cms.hhs.gov/" target="_blank" rel="noopener noreferrer" className="text-cyan-400 hover:text-cyan-300 hover:underline transition-colors">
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
                      <label className="block text-sm font-medium text-gray-300 mb-2">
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
                      <p className="text-xs text-gray-400 mt-1">
                        Common codes: 261QR0405X (Residential Substance Abuse), 324500000X (Substance Abuse Rehab)
                      </p>
                    </div>

                    {/* Facility Address */}
                    <div>
                      <label className="block text-sm font-medium text-gray-300 mb-2">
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
                        className="w-full px-4 py-3 bg-surface border border-navy-500/30 text-white rounded-brand focus:outline-none focus:ring-2 focus:ring-cyan-500/50 focus:border-cyan-500/50 transition-all duration-200 hover:border-navy-400/50 resize-none placeholder:text-gray-500"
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
                    <div className="pt-4 border-t border-navy-500/30">
                      <label className="block text-sm font-medium text-gray-300 mb-3">
                        Services Offered
                      </label>
                      <p className="text-xs text-gray-400 mb-4">
                        Select the services your facility provides. B.E.N. will only check coverage for these services.
                      </p>

                      {/* Group by category */}
                      {['Residential', 'Inpatient', 'Outpatient', 'PHP/IOP', 'General'].map(category => (
                        <div key={category} className="mb-4">
                          <p className="text-xs font-medium text-gray-500 uppercase tracking-wider mb-2">{category}</p>
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                            {SERVICE_OPTIONS.filter(s => s.category === category).map(service => {
                              const isSelected = facilitySettings.facility_service_codes?.includes(service.code) || false
                              return (
                                <label
                                  key={service.code}
                                  className={`flex items-center gap-3 p-3 rounded-brand border cursor-pointer transition-all duration-200 ${
                                    isSelected
                                      ? 'bg-gradient-to-r from-cyan-500/15 to-blue-500/10 border-cyan-500/40 text-white shadow-lg shadow-cyan-500/5'
                                      : 'bg-surface border-navy-500/30 text-gray-400 hover:border-cyan-500/30 hover:bg-navy-800/50'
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
                                    className="w-4 h-4 rounded border-navy-500 bg-navy-700 text-cyan-500 focus:ring-cyan-500 focus:ring-offset-0 focus:ring-offset-transparent"
                                  />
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

                      {/* Selected count */}
                      <p className="text-xs text-gray-400 mt-2">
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
                  </CardContent>
                </Card>

                {/* Service Rates Card */}
                <Card>
                  <CardHeader>
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-3">
                        <div className="p-2.5 bg-gradient-to-br from-green-500/20 to-emerald-500/10 rounded-brand border border-green-500/20">
                          <DollarSign className="w-6 h-6 text-green-400" />
                        </div>
                        <div>
                          <CardTitle>Service Rates</CardTitle>
                          <p className="text-sm text-gray-400 mt-1">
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
                  </CardHeader>
                  <CardContent>
                    {isServiceRatesLoading ? (
                      <div className="text-center py-8 text-gray-400">
                        <div className="animate-spin w-8 h-8 border-2 border-primary-500 border-t-transparent rounded-full mx-auto mb-3"></div>
                        <p>Loading service rates...</p>
                      </div>
                    ) : serviceRates.length === 0 ? (
                      <div className="text-center py-8 text-gray-400">
                        <DollarSign className="w-12 h-12 mx-auto mb-3 opacity-50" />
                        <p>No service rates configured</p>
                        <p className="text-sm mt-1">Click "Add Default Services" to get started with common rehab services</p>
                      </div>
                    ) : (
                      <div className="space-y-3">
                        {serviceRates.map((service) => (
                          <div
                            key={service.id}
                            className={`p-4 rounded-brand border transition-all duration-200 ${
                              service.is_active
                                ? 'bg-surface border-navy-500/30 hover:border-navy-400/50'
                                : 'bg-navy-800/30 border-navy-500/20 opacity-60'
                            }`}
                          >
                            <div className="flex items-center justify-between">
                              <div className="flex-1">
                                <div className="flex items-center gap-2 mb-1">
                                  <span className="font-medium text-white">{service.service_name}</span>
                                  <span className="px-2 py-0.5 text-xs bg-cyan-500/20 text-cyan-400 rounded-md">
                                    {service.service_code}
                                  </span>
                                  <span className="px-2 py-0.5 text-xs bg-navy-600 text-gray-300 rounded-md">
                                    {service.service_category}
                                  </span>
                                </div>
                                {service.requires_prior_auth && (
                                  <p className="text-xs text-yellow-400">Requires Prior Auth</p>
                                )}
                              </div>

                              {editingServiceId === service.id ? (
                                <div className="flex items-center gap-3">
                                  <div className="flex items-center gap-2">
                                    <span className="text-sm text-gray-400">$</span>
                                    <input
                                      type="number"
                                      value={editingRate}
                                      onChange={(e) => setEditingRate(parseFloat(e.target.value) || 0)}
                                      className="w-24 px-3 py-1.5 bg-surface border border-navy-500/30 rounded-brand text-white text-right focus:outline-none focus:ring-2 focus:ring-cyan-500/50 focus:border-cyan-500/50"
                                      placeholder="0.00"
                                    />
                                    <span className="text-sm text-gray-400">/day</span>
                                  </div>
                                  <div className="flex items-center gap-2">
                                    <Calendar className="w-4 h-4 text-gray-400" />
                                    <input
                                      type="number"
                                      value={editingStayDays}
                                      onChange={(e) => setEditingStayDays(parseInt(e.target.value) || 0)}
                                      className="w-16 px-3 py-1.5 bg-surface border border-navy-500/30 rounded-brand text-white text-right focus:outline-none focus:ring-2 focus:ring-cyan-500/50 focus:border-cyan-500/50"
                                      placeholder="30"
                                    />
                                    <span className="text-sm text-gray-400">days</span>
                                  </div>
                                  <button
                                    onClick={() => handleSaveServiceRate(service.id)}
                                    className="p-2 text-green-400 hover:text-green-300 hover:bg-green-500/10 rounded-brand transition-colors"
                                  >
                                    <Check className="w-5 h-5" />
                                  </button>
                                  <button
                                    onClick={() => setEditingServiceId(null)}
                                    className="p-2 text-gray-400 hover:text-gray-300 hover:bg-navy-700 rounded-brand transition-colors"
                                  >
                                    <X className="w-5 h-5" />
                                  </button>
                                </div>
                              ) : (
                                <div className="flex items-center gap-4">
                                  <div className="text-right">
                                    <p className="text-lg font-semibold text-white">
                                      ${service.daily_rate.toLocaleString()}<span className="text-sm text-gray-400">/day</span>
                                    </p>
                                    {service.typical_stay_days && (
                                      <p className="text-xs text-gray-400">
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
                                    className="p-2 text-gray-400 hover:text-cyan-400 hover:bg-cyan-500/10 rounded-brand transition-colors"
                                  >
                                    <Edit2 className="w-4 h-4" />
                                  </button>
                                  <button
                                    onClick={() => handleDeleteService(service.id)}
                                    className="p-2 text-gray-400 hover:text-red-400 hover:bg-red-500/10 rounded-brand transition-colors"
                                  >
                                    <Trash2 className="w-4 h-4" />
                                  </button>
                                </div>
                              )}
                            </div>
                          </div>
                        ))}

                        {/* Summary */}
                        <div className="mt-4 p-4 bg-green-500/10 border border-green-500/30 rounded-brand shadow-lg shadow-green-500/5">
                          <div className="flex items-center gap-2 mb-2">
                            <DollarSign className="w-5 h-5 text-green-400" />
                            <span className="font-medium text-green-400">Cost Estimation Ready</span>
                          </div>
                          <p className="text-sm text-gray-300">
                            With rates configured, B.E.N. can now calculate estimated patient costs based on their
                            insurance benefits (deductibles, coinsurance, out-of-pocket max).
                          </p>
                        </div>
                      </div>
                    )}
                  </CardContent>
                </Card>

                {/* Info Card */}
                <Card>
                  <CardHeader>
                    <div className="flex items-center gap-3">
                      <div className="p-2 bg-gradient-to-br from-blue-500/20 to-indigo-500/10 rounded-brand border border-blue-500/20">
                        <AlertCircle className="w-5 h-5 text-blue-400" />
                      </div>
                      <CardTitle className="text-base">Why is this needed?</CardTitle>
                    </div>
                  </CardHeader>
                  <CardContent>
                    <div className="space-y-3 text-sm text-gray-300">
                      <p>
                        When checking insurance eligibility through B.E.N., insurance companies need to know which
                        provider is requesting the information. This determines:
                      </p>
                      <ul className="list-disc list-inside space-y-1 text-gray-400">
                        <li><strong className="text-white">In-Network Status:</strong> Whether your facility is in the patient's network</li>
                        <li><strong className="text-white">Coverage Levels:</strong> Specific benefits for your facility type</li>
                        <li><strong className="text-white">Authorization Requirements:</strong> Pre-auth requirements specific to your facility</li>
                      </ul>
                      <p className="text-gray-400 mt-4">
                        Without your facility's NPI, eligibility checks will use placeholder data and won't show
                        accurate in-network/out-of-network information.
                      </p>
                    </div>
                  </CardContent>
                </Card>
              </>
            )}

            {/* Preferences */}
            {activeTab === 'preferences' && (
              <Card>
                <CardHeader>
                  <div className="flex items-center gap-3">
                    <div className="p-2.5 bg-gradient-to-br from-cyan-500/20 to-blue-500/10 rounded-brand border border-cyan-500/20">
                      <Sliders className="w-6 h-6 text-cyan-400" />
                    </div>
                    <div>
                      <CardTitle>Dashboard Preferences</CardTitle>
                      <p className="text-sm text-gray-400 mt-1">Customize your dashboard experience and default settings</p>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="space-y-6">
                  <div>
                    <label className="block text-sm font-medium text-gray-300 mb-2">
                      Default Date Range
                    </label>
                    <select
                      value={defaultDateRange}
                      onChange={(e) => setDefaultDateRange(e.target.value)}
                      className="w-full px-4 py-3 bg-surface border border-navy-500/30 text-white rounded-brand focus:outline-none focus:ring-2 focus:ring-cyan-500/50 focus:border-cyan-500/50 transition-all duration-200 hover:border-navy-400/50 cursor-pointer appearance-none bg-[url('data:image/svg+xml;charset=UTF-8,%3csvg%20xmlns%3d%22http%3a%2f%2fwww.w3.org%2f2000%2fsvg%22%20width%3d%2224%22%20height%3d%2224%22%20viewBox%3d%220%200%2024%2024%22%20fill%3d%22none%22%20stroke%3d%22%239ca3af%22%20stroke-width%3d%222%22%20stroke-linecap%3d%22round%22%20stroke-linejoin%3d%22round%22%3e%3cpolyline%20points%3d%226%209%2012%2015%2018%209%22%3e%3c%2fpolyline%3e%3c%2fsvg%3e')] bg-[length:1.25rem] bg-[right_1rem_center] bg-no-repeat"
                    >
                      <option value="7">Last 7 days</option>
                      <option value="30">Last 30 days</option>
                      <option value="90">Last 90 days</option>
                      <option value="365">Last year</option>
                    </select>
                  </div>

                  <div>
                    <label className="block text-sm font-medium text-gray-300 mb-2">
                      Export Format
                    </label>
                    <select
                      value={exportFormat}
                      onChange={(e) => setExportFormat(e.target.value)}
                      className="w-full px-4 py-3 bg-surface border border-navy-500/30 text-white rounded-brand focus:outline-none focus:ring-2 focus:ring-cyan-500/50 focus:border-cyan-500/50 transition-all duration-200 hover:border-navy-400/50 cursor-pointer appearance-none bg-[url('data:image/svg+xml;charset=UTF-8,%3csvg%20xmlns%3d%22http%3a%2f%2fwww.w3.org%2f2000%2fsvg%22%20width%3d%2224%22%20height%3d%2224%22%20viewBox%3d%220%200%2024%2024%22%20fill%3d%22none%22%20stroke%3d%22%239ca3af%22%20stroke-width%3d%222%22%20stroke-linecap%3d%22round%22%20stroke-linejoin%3d%22round%22%3e%3cpolyline%20points%3d%226%209%2012%2015%2018%209%22%3e%3c%2fpolyline%3e%3c%2fsvg%3e')] bg-[length:1.25rem] bg-[right_1rem_center] bg-no-repeat"
                    >
                      <option value="csv">CSV</option>
                      <option value="excel">Excel</option>
                      <option value="json">JSON</option>
                    </select>
                  </div>

                  <div className="flex items-center justify-between p-4 bg-surface rounded-brand border border-navy-500/30 hover:border-navy-400/50 transition-all duration-200">
                    <div>
                      <div className="text-sm font-medium text-white">Auto-refresh Data</div>
                      <div className="text-xs text-gray-400">Automatically refresh dashboard data every 5 minutes</div>
                    </div>
                    <label className="relative inline-flex items-center cursor-pointer">
                      <input
                        type="checkbox"
                        checked={autoRefresh}
                        onChange={(e) => setAutoRefresh(e.target.checked)}
                        className="sr-only peer"
                      />
                      <div className="w-11 h-6 bg-navy-700 peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-cyan-500/50 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-gradient-to-r peer-checked:from-cyan-500 peer-checked:to-blue-500"></div>
                    </label>
                  </div>

                  <Button
                    onClick={handleSavePreferences}
                    className="w-full sm:w-auto"
                  >
                    <Save className="w-4 h-4 mr-2" />
                    Save Preferences
                  </Button>
                </CardContent>
              </Card>
            )}

            {/* Email Management */}
            {activeTab === 'emails' && (
              <Card>
                <CardHeader>
                  <div className="flex items-center gap-3">
                    <div className="p-2.5 bg-gradient-to-br from-cyan-500/20 to-blue-500/10 rounded-brand border border-cyan-500/20">
                      <Mail className="w-6 h-6 text-cyan-400" />
                    </div>
                    <div>
                      <CardTitle>Email Management</CardTitle>
                      <p className="text-sm text-gray-400 mt-1">Add and manage email addresses for receiving notifications</p>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="space-y-6">
                  {/* Add New Email */}
                  <div className="p-4 bg-surface rounded-brand border border-navy-500/30 hover:border-navy-400/50 transition-all duration-200">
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
                      <div className="text-center py-8 text-gray-400">
                        <Mail className="w-12 h-12 mx-auto mb-3 opacity-50" />
                        <p>No email addresses added yet</p>
                        <p className="text-sm mt-1">Add an email address above to receive notifications</p>
                      </div>
                    ) : (
                      emailPreferences.map((emailPref) => (
                        <div
                          key={emailPref.id}
                          className="p-4 bg-surface rounded-brand border border-navy-500/30 hover:border-navy-400/50 transition-all duration-200"
                        >
                          <div className="flex items-start justify-between">
                            <div className="flex-1">
                              <div className="flex items-center gap-2 mb-2">
                                <Mail className="w-4 h-4 text-cyan-400" />
                                <span className="font-medium text-white">{emailPref.email}</span>
                                {emailPref.is_primary && (
                                  <span className="px-2 py-0.5 text-xs bg-cyan-500/20 text-cyan-400 rounded-md">
                                    Primary
                                  </span>
                                )}
                              </div>

                              <div className="space-y-2 ml-6">
                                  <label className="flex items-center gap-2 text-sm text-gray-300 cursor-pointer hover:text-white transition-colors">
                                    <input
                                      type="checkbox"
                                      checked={emailPref.email_notifications_enabled}
                                      onChange={(e) => handleToggleEmailPref(emailPref.id, 'email_notifications_enabled', e.target.checked)}
                                      className="rounded border-navy-500 bg-navy-700 text-cyan-500 focus:ring-cyan-500 focus:ring-offset-0"
                                    />
                                    Email Notifications
                                  </label>
                                  <label className="flex items-center gap-2 text-sm text-gray-300 cursor-pointer hover:text-white transition-colors">
                                    <input
                                      type="checkbox"
                                      checked={emailPref.campaign_alerts_enabled}
                                      onChange={(e) => handleToggleEmailPref(emailPref.id, 'campaign_alerts_enabled', e.target.checked)}
                                      className="rounded border-navy-500 bg-navy-700 text-cyan-500 focus:ring-cyan-500 focus:ring-offset-0"
                                    />
                                    Campaign Alerts
                                  </label>
                                  <label className="flex items-center gap-2 text-sm text-gray-300 cursor-pointer hover:text-white transition-colors">
                                    <input
                                      type="checkbox"
                                      checked={emailPref.weekly_digest_enabled}
                                      onChange={(e) => handleToggleEmailPref(emailPref.id, 'weekly_digest_enabled', e.target.checked)}
                                      className="rounded border-navy-500 bg-navy-700 text-cyan-500 focus:ring-cyan-500 focus:ring-offset-0"
                                    />
                                    Weekly Digest
                                  </label>
                                </div>
                            </div>

                            <button
                              onClick={() => handleDeleteEmail(emailPref.id)}
                              className="text-gray-400 hover:text-red-400 transition-colors p-2 hover:bg-red-500/10 rounded-brand"
                            >
                              <Trash2 className="w-4 h-4" />
                            </button>
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </CardContent>
              </Card>
            )}

            {/* Campaign Alerts */}
            {activeTab === 'alerts' && (
              <Card>
                <CardHeader>
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-3">
                      <div className="p-2.5 bg-gradient-to-br from-cyan-500/20 to-blue-500/10 rounded-brand border border-cyan-500/20">
                        <Bell className="w-6 h-6 text-cyan-400" />
                      </div>
                      <div>
                        <CardTitle>Campaign Alerts</CardTitle>
                        <p className="text-sm text-gray-400 mt-1">Set up alerts for campaign performance thresholds</p>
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
                </CardHeader>
                <CardContent className="space-y-6">
                  {/* Alert Creation Form */}
                  {showAlertForm && (
                    <div className="p-5 bg-gradient-to-br from-cyan-500/10 to-blue-500/5 rounded-brand border border-cyan-500/30 space-y-4 shadow-lg shadow-cyan-500/5">
                      <h4 className="font-medium text-white">Create New Alert</h4>

                      <div>
                        <label className="block text-sm font-medium text-gray-300 mb-2">
                          Campaign <span className="text-red-400">*</span>
                        </label>
                        <select
                          value={newAlert.campaign_id}
                          onChange={(e) => {
                            const campaignId = parseInt(e.target.value)
                            const campaign = availableCampaigns.find(c => c.campaign_id === campaignId)
                            setNewAlert({
                              ...newAlert,
                              campaign_id: campaignId,
                              campaign_name: campaign?.campaign_name || ''
                            })
                          }}
                          className="w-full px-4 py-3 bg-surface border border-navy-500/30 text-white rounded-brand focus:outline-none focus:ring-2 focus:ring-cyan-500/50 focus:border-cyan-500/50 transition-all duration-200 hover:border-navy-400/50 cursor-pointer appearance-none bg-[url('data:image/svg+xml;charset=UTF-8,%3csvg%20xmlns%3d%22http%3a%2f%2fwww.w3.org%2f2000%2fsvg%22%20width%3d%2224%22%20height%3d%2224%22%20viewBox%3d%220%200%2024%2024%22%20fill%3d%22none%22%20stroke%3d%22%239ca3af%22%20stroke-width%3d%222%22%20stroke-linecap%3d%22round%22%20stroke-linejoin%3d%22round%22%3e%3cpolyline%20points%3d%226%209%2012%2015%2018%209%22%3e%3c%2fpolyline%3e%3c%2fsvg%3e')] bg-[length:1.25rem] bg-[right_1rem_center] bg-no-repeat"
                        >
                          <option value={0}>Select a campaign</option>
                          {availableCampaigns.map((campaign) => (
                            <option key={campaign.campaign_id} value={campaign.campaign_id}>
                              {campaign.campaign_name} ({campaign.total_records} records)
                            </option>
                          ))}
                        </select>
                        <p className="text-xs text-gray-400 mt-1">
                          Select the campaign you want to monitor
                        </p>
                      </div>

                      <div className="grid grid-cols-2 gap-4">
                        <div>
                          <label className="block text-sm font-medium text-gray-300 mb-2">
                            Metric
                          </label>
                          <select
                            value={newAlert.alert_type}
                            onChange={(e) => setNewAlert({ ...newAlert, alert_type: e.target.value })}
                            className="w-full px-4 py-3 bg-surface border border-navy-500/30 text-white rounded-brand focus:outline-none focus:ring-2 focus:ring-cyan-500/50 focus:border-cyan-500/50 transition-all duration-200 hover:border-navy-400/50 cursor-pointer appearance-none bg-[url('data:image/svg+xml;charset=UTF-8,%3csvg%20xmlns%3d%22http%3a%2f%2fwww.w3.org%2f2000%2fsvg%22%20width%3d%2224%22%20height%3d%2224%22%20viewBox%3d%220%200%2024%2024%22%20fill%3d%22none%22%20stroke%3d%22%239ca3af%22%20stroke-width%3d%222%22%20stroke-linecap%3d%22round%22%20stroke-linejoin%3d%22round%22%3e%3cpolyline%20points%3d%226%209%2012%2015%2018%209%22%3e%3c%2fpolyline%3e%3c%2fsvg%3e')] bg-[length:1.25rem] bg-[right_1rem_center] bg-no-repeat"
                          >
                            <option value="cost">Cost</option>
                            <option value="conversions">Conversions</option>
                            <option value="ctr">CTR</option>
                            <option value="roas">ROAS</option>
                            <option value="clicks">Clicks</option>
                            <option value="impressions">Impressions</option>
                            <option value="cpc">CPC</option>
                          </select>
                        </div>

                        <div>
                          <label className="block text-sm font-medium text-gray-300 mb-2">
                            Condition
                          </label>
                          <select
                            value={newAlert.comparison_operator}
                            onChange={(e) => setNewAlert({ ...newAlert, comparison_operator: e.target.value })}
                            className="w-full px-4 py-3 bg-surface border border-navy-500/30 text-white rounded-brand focus:outline-none focus:ring-2 focus:ring-cyan-500/50 focus:border-cyan-500/50 transition-all duration-200 hover:border-navy-400/50 cursor-pointer appearance-none bg-[url('data:image/svg+xml;charset=UTF-8,%3csvg%20xmlns%3d%22http%3a%2f%2fwww.w3.org%2f2000%2fsvg%22%20width%3d%2224%22%20height%3d%2224%22%20viewBox%3d%220%200%2024%2024%22%20fill%3d%22none%22%20stroke%3d%22%239ca3af%22%20stroke-width%3d%222%22%20stroke-linecap%3d%22round%22%20stroke-linejoin%3d%22round%22%3e%3cpolyline%20points%3d%226%209%2012%2015%2018%209%22%3e%3c%2fpolyline%3e%3c%2fsvg%3e')] bg-[length:1.25rem] bg-[right_1rem_center] bg-no-repeat"
                          >
                            <option value=">">Greater than</option>
                            <option value="<">Less than</option>
                            <option value=">=">Greater than or equal</option>
                            <option value="<=">Less than or equal</option>
                          </select>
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
                        <label className="block text-sm font-medium text-gray-300 mb-2">
                          Notification Method
                        </label>
                        <select
                          value={newAlert.notification_method}
                          onChange={(e) => setNewAlert({ ...newAlert, notification_method: e.target.value })}
                          className="w-full px-4 py-3 bg-surface border border-navy-500/30 text-white rounded-brand focus:outline-none focus:ring-2 focus:ring-cyan-500/50 focus:border-cyan-500/50 transition-all duration-200 hover:border-navy-400/50 cursor-pointer appearance-none bg-[url('data:image/svg+xml;charset=UTF-8,%3csvg%20xmlns%3d%22http%3a%2f%2fwww.w3.org%2f2000%2fsvg%22%20width%3d%2224%22%20height%3d%2224%22%20viewBox%3d%220%200%2024%2024%22%20fill%3d%22none%22%20stroke%3d%22%239ca3af%22%20stroke-width%3d%222%22%20stroke-linecap%3d%22round%22%20stroke-linejoin%3d%22round%22%3e%3cpolyline%20points%3d%226%209%2012%2015%2018%209%22%3e%3c%2fpolyline%3e%3c%2fsvg%3e')] bg-[length:1.25rem] bg-[right_1rem_center] bg-no-repeat"
                        >
                          <option value="both">Email & In-App</option>
                          <option value="email">Email Only</option>
                          <option value="in_app">In-App Only</option>
                        </select>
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
                      <div className="text-center py-8 text-gray-400">
                        <Bell className="w-12 h-12 mx-auto mb-3 opacity-50" />
                        <p>No campaign alerts configured</p>
                        <p className="text-sm mt-1">Create an alert to get notified about campaign performance</p>
                      </div>
                    ) : (
                      campaignAlerts.map((alert) => (
                        <div
                          key={alert.id}
                          className={`p-4 rounded-brand border transition-all duration-200 ${
                            alert.is_active
                              ? 'bg-surface border-navy-500/30 hover:border-navy-400/50'
                              : 'bg-navy-800/30 border-navy-500/20 opacity-60'
                          }`}
                        >
                          <div className="flex items-start justify-between">
                            <div className="flex-1">
                              <div className="flex items-center gap-2 mb-2">
                                <TrendingUp className="w-4 h-4 text-cyan-400" />
                                <span className="font-medium text-white">
                                  {alert.campaign_name || 'All Campaigns'}
                                </span>
                                <span className="px-2 py-0.5 text-xs bg-cyan-500/20 text-cyan-400 rounded-md">
                                  {alert.alert_type.toUpperCase()}
                                </span>
                              </div>

                              <p className="text-sm text-gray-300 ml-6">
                                Alert when {alert.alert_type} is {alert.comparison_operator} {alert.threshold_value}
                              </p>

                              <div className="flex items-center gap-4 ml-6 mt-2">
                                <span className="text-xs text-gray-400">
                                  Method: {alert.notification_method}
                                </span>
                                <span className="text-xs text-gray-400">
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
                                <div className="w-9 h-5 bg-navy-700 peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-cyan-500/50 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-gradient-to-r peer-checked:from-cyan-500 peer-checked:to-blue-500"></div>
                              </label>
                              <button
                                onClick={() => handleDeleteAlert(alert.id)}
                                className="text-gray-400 hover:text-red-400 transition-colors p-2 hover:bg-red-500/10 rounded-brand"
                              >
                                <Trash2 className="w-4 h-4" />
                              </button>
                            </div>
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </CardContent>
              </Card>
            )}
          </div>
        </div>
      </main>
    </div>
  )
}