import { useState, useEffect, useCallback } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import {
  ArrowLeft,
  Phone,
  User,
  MapPin,
  FileText,
  Megaphone,
  Tag,
  Building2,
  Eye,
  Loader2,
  AlertCircle,
  CheckCircle,
  XCircle,
  Activity,
  Shield,
  Clock,
  Mail,
  Heart,
  DollarSign,
  Settings
} from 'lucide-react'
import { ProfileButton } from '../components/ProfileButton'
import { CollapsibleSection, EditableField, FacilityCheckboxGrid, RunVobCheckModal, AdDetailModal, SalesforceStageBar, SALESFORCE_STAGES } from '../components/crm'
import { powerDialerLeadsApi, type MetaLead } from '../services/powerDialerLeadsApi'
import type { BenEligibilityData, LeadDetail } from '../services/crmApi'

// Status options for Meta leads
const STATUS_OPTIONS = [
  { value: 'new', label: 'New' },
  { value: 'in_progress', label: 'In Progress' },
  { value: 'attempted', label: 'Attempted' },
  { value: 'connected', label: 'Connected' },
  { value: 'qualified', label: 'Qualified' },
  { value: 'not_qualified', label: 'Not Qualified' },
  { value: 'callback', label: 'Callback' },
  { value: 'do_not_call', label: 'Do Not Call' },
]

const DISPOSITION_OPTIONS = [
  { value: 'admitted', label: 'Admitted' },
  { value: 'no_answer', label: 'No Answer' },
  { value: 'left_voicemail', label: 'Left Voicemail' },
  { value: 'callback_scheduled', label: 'Callback Scheduled' },
  { value: 'not_interested', label: 'Not Interested' },
  { value: 'insurance_issue', label: 'Insurance Issue' },
  { value: 'referred_out', label: 'Referred Out' },
]

const GENDER_OPTIONS = [
  { value: 'male', label: 'Male' },
  { value: 'female', label: 'Female' },
  { value: 'other', label: 'Other' },
  { value: 'prefer_not_to_say', label: 'Prefer not to say' },
]

const RELATIONSHIP_OPTIONS = [
  { value: 'family', label: 'Family' },
  { value: 'spouse', label: 'Spouse' },
  { value: 'friend', label: 'Friend' },
  { value: 'other', label: 'Other' },
]

const SUBSCRIBER_OPTIONS = [
  { value: 'self', label: 'Self' },
  { value: 'spouse', label: 'Spouse' },
  { value: 'parent', label: 'Parent' },
  { value: 'other', label: 'Other' },
]

const DISCHARGE_PLAN_OPTIONS = [
  { value: 'full_continuum', label: 'Full Continuum' },
  { value: 'detox_only', label: 'Detox Only' },
  { value: 'residential', label: 'Residential' },
  { value: 'php', label: 'PHP' },
  { value: 'iop', label: 'IOP' },
]

const INSURANCE_OPTIONS = [
  { value: 'employer', label: 'Employer' },
  { value: 'cobra', label: 'COBRA' },
  { value: 'marketplace', label: 'Marketplace' },
  { value: 'medicaid', label: 'Medicaid' },
  { value: 'medicare', label: 'Medicare' },
  { value: 'self_pay', label: 'Self Pay' },
]

const FMLA_COBRA_OPTIONS = [
  { value: 'yes', label: 'Yes' },
  { value: 'no', label: 'No' },
  { value: 'na', label: 'N/A' },
]

// Facility list for VOB and Admit Alert checkboxes
const FACILITIES = [
  { key: 'maple_moon', label: 'Maple Moon' },
  { key: 'momentous', label: 'Momentous Recovery Group' },
  { key: 'quest2recovery', label: 'Quest2Recovery' },
  { key: 'spark_to_recovery', label: 'Spark To Recovery' },
  { key: 'simonds', label: 'Simonds Recovery Centers' },
  { key: 'quest_bh', label: 'Quest BH' },
  { key: 'forward_recovery', label: 'Forward Recovery' },
  { key: 'new_beginnings', label: 'New Beginnings' },
  { key: 'bright_mission', label: 'Bright Mission Recovery' },
  { key: 'golden_road', label: 'Golden Road Recovery' },
  { key: 'nectar', label: 'Nectar Recovery' },
  { key: 'pathways', label: 'Pathways Recovery Center' },
  { key: 'wellness_haven', label: 'Wellness Haven Recovery' },
  { key: 'flagler', label: 'Flagler Health & Wellness' },
  { key: 'prism', label: 'PRISM' },
]

const ADMIT_ALERT_FACILITIES = [
  ...FACILITIES,
  { key: 'west_hollywood', label: 'West Hollywood ATC' },
  { key: 'mindfree', label: 'Mindfree Therapy Center' },
]

// Extended lead data type that includes CRM fields
interface ExtendedLeadData {
  // Core Meta lead fields
  id: number
  meta_lead_id: string | null
  form_id: string | null
  ad_id: string | null
  adset_id: string | null
  campaign_id: string | null
  ad_name: string | null
  adset_name: string | null
  campaign_name: string | null
  form_name: string | null
  full_name: string | null
  phone_number: string
  state: string | null
  created_time: string | null
  platform: string | null
  facility_name: string | null
  dialer_status: string
  form_responses: Record<string, unknown> | null
  created_at: string
  updated_at: string

  // CRM enhancement fields (editable)
  disposition?: string | null
  call_note?: string | null
  caller_is_patient?: boolean
  patient_name?: string | null
  patient_email?: string | null
  patient_gender?: string | null
  patient_dob?: string | null
  patient_age?: number | null
  contact_address?: string | null
  contact_city?: string | null
  contact_state?: string | null
  contact_zip?: string | null
  ec1_name?: string | null
  ec1_phone?: string | null
  ec1_email?: string | null
  ec1_relationship?: string | null
  ec2_name?: string | null
  ec2_phone?: string | null
  ec2_email?: string | null
  ec2_relationship?: string | null
  insurance_name?: string | null
  policy_number?: string | null
  group_id?: string | null
  primary_subscriber?: string | null
  subscriber_dob?: string | null
  subscriber_employer?: string | null
  rate?: number | null
  vob_verified?: boolean
  admitted?: boolean
  deductible?: number | null
  out_of_pocket_max?: number | null
  deductible_met?: number | null
  oop_met?: number | null
  deductible_remaining?: number | null
  oop_remaining?: number | null
  coinsurance_percent?: number | null
  copay?: number | null
  funds_collected?: number | null
  financial_notes?: string | null
  first_name_last_initial?: string | null
  substance_usage?: string | null
  projected_admit_datetime?: string | null
  prior_treatment?: string | null
  projected_discharge_plan?: string | null
  medical_issues?: string | null
  discussed_treatment_plan?: string | null
  psych_issues?: string | null
  how_pt_remaining_insured?: string | null
  current_medications?: string | null
  needs_fmla_cobra?: string | null
  current_legal_issues?: string | null
  special_notes?: string | null
  hotlist_note?: string | null
  [key: string]: unknown
}

export const MetaLeadDetail = () => {
  const { leadId } = useParams<{ leadId: string }>()
  const navigate = useNavigate()

  const [lead, setLead] = useState<ExtendedLeadData | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [activeTab, setActiveTab] = useState<'details' | 'activity' | 'chatter'>('details')

  // VOB Modal state
  const [showVobModal, setShowVobModal] = useState(false)
  const [_benEligibility, _setBenEligibility] = useState<BenEligibilityData | null>(null)
  const [_benLoading, _setBenLoading] = useState(false)
  const [_isSaving, setIsSaving] = useState(false)

  // Ad Detail Modal state
  const [showAdModal, setShowAdModal] = useState(false)
  const [adImageUrl, setAdImageUrl] = useState<string | null>(null)
  const [adImageLoading, setAdImageLoading] = useState(false)
  const [adImageDebug, setAdImageDebug] = useState<string | null>(null)

  // Convert MetaLead to LeadDetail format for VOB modal
  const getLeadDetailForVob = (): Partial<LeadDetail> | null => {
    if (!lead) return null

    const nameParts = (lead.full_name || '').trim().split(' ')
    const firstName = nameParts[0] || ''
    const lastName = nameParts.slice(1).join(' ') || ''

    return {
      id: lead.id,
      lead_id: lead.meta_lead_id || `META-${lead.id}`,
      contact_name: lead.full_name,
      patient_name: lead.patient_name || lead.full_name,
      contact_phone: lead.phone_number,
      contact_state: lead.state,
      facility_name: lead.facility_name,
      first_name_last_initial: firstName + (lastName ? ` ${lastName.charAt(0)}` : ''),
      patient_dob: lead.patient_dob,
      patient_gender: lead.patient_gender,
      insurance_name: lead.insurance_name,
      policy_number: lead.policy_number,
      group_id: lead.group_id,
      primary_subscriber: lead.primary_subscriber,
      subscriber_dob: lead.subscriber_dob,
      ...(lead.form_responses?.insurance_name ? { insurance_name: String(lead.form_responses.insurance_name) } : {}),
      ...(lead.form_responses?.policy_number ? { policy_number: String(lead.form_responses.policy_number) } : {}),
      ...(lead.form_responses?.date_of_birth ? { patient_dob: String(lead.form_responses.date_of_birth) } : {}),
      ...(lead.form_responses?.dob ? { patient_dob: String(lead.form_responses.dob) } : {}),
    }
  }

  useEffect(() => {
    const loadLead = async () => {
      if (!leadId) return
      setIsLoading(true)
      setError(null)

      try {
        const data = await powerDialerLeadsApi.getLeadById(parseInt(leadId))
        setLead(data as ExtendedLeadData)
      } catch (err) {
        console.error('Error loading lead:', err)
        setError('Failed to load lead details')
      } finally {
        setIsLoading(false)
      }
    }

    loadLead()
  }, [leadId])

  const handleFieldSave = useCallback(async (key: string, value: string | number | boolean | null) => {
    if (!leadId || !lead) return

    setIsSaving(true)
    try {
      // Use the new updateLead API for all field updates
      const updatedLead = await powerDialerLeadsApi.updateLead(parseInt(leadId), { [key]: value })
      setLead(prev => prev ? { ...prev, ...updatedLead } as ExtendedLeadData : null)
    } catch (err) {
      console.error('Failed to update field:', err)
      throw err
    } finally {
      setIsSaving(false)
    }
  }, [leadId, lead])

  // Handler to open Ad Detail modal and fetch image URL
  const handleOpenAdModal = useCallback(async () => {
    if (!leadId) return
    setShowAdModal(true)
    setAdImageUrl(null)
    setAdImageDebug(null)
    setAdImageLoading(true)

    try {
      const result = await powerDialerLeadsApi.getAdImageUrl(parseInt(leadId))
      setAdImageUrl(result.image_url)
      if (!result.image_url && result.message) {
        setAdImageDebug(result.message)
      }
    } catch (err) {
      console.error('Failed to fetch ad image URL:', err)
      setAdImageDebug('Failed to fetch ad image')
    } finally {
      setAdImageLoading(false)
    }
  }, [leadId])

  const handleVobToggle = useCallback(async (facilityKey: string, checked: boolean) => {
    if (!leadId) return
    const fieldKey = `live_vob_${facilityKey}` as keyof MetaLead

    setIsSaving(true)
    try {
      const updatedLead = await powerDialerLeadsApi.updateLead(parseInt(leadId), { [fieldKey]: checked })
      setLead(prev => prev ? { ...prev, ...updatedLead } as ExtendedLeadData : null)
    } catch (err) {
      console.error('Failed to update VOB toggle:', err)
    } finally {
      setIsSaving(false)
    }
  }, [leadId])

  const handleAdmitAlertToggle = useCallback(async (facilityKey: string, checked: boolean) => {
    if (!leadId) return
    const fieldKey = `admit_alert_${facilityKey}` as keyof MetaLead

    setIsSaving(true)
    try {
      const updatedLead = await powerDialerLeadsApi.updateLead(parseInt(leadId), { [fieldKey]: checked })
      setLead(prev => prev ? { ...prev, ...updatedLead } as ExtendedLeadData : null)
    } catch (err) {
      console.error('Failed to update Admit Alert toggle:', err)
    } finally {
      setIsSaving(false)
    }
  }, [leadId])

  const handleVobCheckSuccess = () => {
    // Reload data after successful VOB check
  }

  // Map lead status to Salesforce stage
  const getCurrentStage = (): string => {
    if (!lead) return 'open'
    if (lead.admitted) return 'admitted'

    const statusToStage: Record<string, string> = {
      'new': 'open',
      'in_progress': 'pending_vob',
      'attempted': 'pending_vob',
      'connected': 'viable_vob_responsive',
      'qualified': 'pitched',
      'not_qualified': 'open',
      'callback': 'pending_vob',
      'do_not_call': 'open',
    }
    return statusToStage[lead.dialer_status || 'new'] || 'open'
  }

  // Handle stage change from SalesforceStageBar
  const handleStageChange = useCallback(async (newStage: string) => {
    if (!leadId || !lead) return

    const stageToUpdates: Record<string, { dialer_status: string; vob_verified?: boolean; admitted?: boolean }> = {
      'open': { dialer_status: 'new', vob_verified: false, admitted: false },
      'pending_vob': { dialer_status: 'in_progress', vob_verified: false, admitted: false },
      'viable_vob_unresponsive': { dialer_status: 'connected', vob_verified: true, admitted: false },
      'viable_vob_responsive': { dialer_status: 'connected', vob_verified: true, admitted: false },
      'pitched': { dialer_status: 'qualified', vob_verified: true, admitted: false },
      'pending_admit': { dialer_status: 'qualified', vob_verified: true, admitted: false },
      'admitted': { dialer_status: 'qualified', vob_verified: true, admitted: true },
    }

    const updates = stageToUpdates[newStage]
    if (updates) {
      setIsSaving(true)
      try {
        const updatedLead = await powerDialerLeadsApi.updateLead(parseInt(leadId), updates)
        setLead(prev => prev ? { ...prev, ...updatedLead } as ExtendedLeadData : null)
      } catch (err) {
        console.error('Failed to update stage:', err)
      } finally {
        setIsSaving(false)
      }
    }
  }, [leadId, lead])

  if (isLoading) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-navy-950 via-navy-900 to-navy-950 flex items-center justify-center">
        <div className="text-center">
          <Loader2 className="w-12 h-12 text-purple-400 animate-spin mx-auto mb-4" />
          <p className="text-gray-400">Loading lead details...</p>
        </div>
      </div>
    )
  }

  if (error || !lead) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-navy-950 via-navy-900 to-navy-950 flex items-center justify-center">
        <div className="text-center">
          <AlertCircle className="w-12 h-12 text-red-400 mx-auto mb-4" />
          <p className="text-red-400 mb-4">{error || 'Lead not found'}</p>
          <button
            onClick={() => navigate('/crm')}
            className="px-4 py-2 bg-purple-500/20 text-purple-400 rounded-xl border border-purple-500/30 hover:bg-purple-500/30 transition-colors"
          >
            Back to CRM
          </button>
        </div>
      </div>
    )
  }

  const statusColors: Record<string, { bg: string; text: string; border: string }> = {
    new: { bg: 'bg-blue-500/20', text: 'text-blue-300', border: 'border-blue-500/30' },
    in_progress: { bg: 'bg-cyan-500/20', text: 'text-cyan-300', border: 'border-cyan-500/30' },
    attempted: { bg: 'bg-amber-500/20', text: 'text-amber-300', border: 'border-amber-500/30' },
    connected: { bg: 'bg-green-500/20', text: 'text-green-300', border: 'border-green-500/30' },
    qualified: { bg: 'bg-emerald-500/20', text: 'text-emerald-300', border: 'border-emerald-500/30' },
    not_qualified: { bg: 'bg-red-500/20', text: 'text-red-300', border: 'border-red-500/30' },
    callback: { bg: 'bg-purple-500/20', text: 'text-purple-300', border: 'border-purple-500/30' },
    do_not_call: { bg: 'bg-gray-500/20', text: 'text-gray-300', border: 'border-gray-500/30' },
  }
  const statusStyle = statusColors[lead.dialer_status?.toLowerCase() || ''] || statusColors.new

  const isQualified = lead.dialer_status === 'qualified' || lead.dialer_status === 'connected'

  // Build VOB facilities list
  const vobFacilities = FACILITIES.map(f => ({
    key: f.key,
    label: f.label,
    checked: Boolean(lead[`live_vob_${f.key}` as keyof ExtendedLeadData])
  }))

  // Build Admit Alert facilities list
  const admitAlertFacilities = ADMIT_ALERT_FACILITIES.map(f => ({
    key: f.key,
    label: f.label,
    checked: Boolean(lead[`admit_alert_${f.key}` as keyof ExtendedLeadData])
  }))

  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-950 via-navy-900 to-navy-950">
      {/* Header */}
      <header className="bg-navy-900/80 border-b border-purple-500/20 px-6 py-4 sticky top-0 z-40 backdrop-blur-xl">
        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-4">
            <button
              onClick={() => navigate('/home')}
              className="flex items-center gap-3 p-2 -ml-2 hover:bg-navy-700/50 rounded-xl transition-colors group"
              title="Back to Command Center"
            >
              <div className="relative">
                <div className="absolute -inset-1 bg-gradient-to-r from-purple-500 to-pink-600 rounded-xl opacity-20 group-hover:opacity-40 blur transition duration-300" />
                <img src="/clearpath-logo.png" alt="ClarionLabs.AI Logo" className="relative h-9 w-9 object-contain" />
              </div>
              <ArrowLeft className="w-4 h-4 text-gray-400 group-hover:text-purple-400 transition-colors" />
            </button>

            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-purple-500 to-pink-600 flex items-center justify-center shadow-lg shadow-purple-500/25">
                <User className="w-5 h-5 text-white" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-xs text-gray-400 uppercase font-medium">Meta Lead</span>
                  {isQualified && <CheckCircle className="w-4 h-4 text-green-500" />}
                </div>
                <h1 className="text-xl font-bold text-white">{lead.full_name || 'Unknown Lead'}</h1>
              </div>
            </div>

            <span className={`ml-4 px-3 py-1 text-xs font-bold rounded-full border ${statusStyle.bg} ${statusStyle.text} ${statusStyle.border}`}>
              {lead.dialer_status?.replace(/_/g, ' ').toUpperCase() || 'NEW'}
            </span>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={() => navigate('/crm')}
              className="flex items-center gap-2 px-3 py-2 bg-navy-700/50 hover:bg-navy-600/50 text-gray-300 rounded-lg transition-colors border border-navy-600/50"
            >
              <span className="text-sm font-medium">Back to Leads</span>
            </button>
            <ProfileButton />
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-6 py-6">
        {/* KPI Cards */}
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mb-6">
          {/* VOB Status */}
          <div className={`p-5 rounded-2xl border-2 transition-all ${
            lead.vob_verified
              ? 'bg-gradient-to-br from-green-500/20 via-emerald-500/10 to-cyan-500/10 border-green-500/30 shadow-lg shadow-green-500/10'
              : 'bg-gradient-to-br from-navy-800/80 to-navy-700/50 border-navy-500/30'
          }`}>
            <div className="flex items-center gap-2 mb-3">
              <div className={`w-8 h-8 rounded-lg flex items-center justify-center ${lead.vob_verified ? 'bg-green-500/30' : 'bg-gray-500/30'}`}>
                {lead.vob_verified ? <CheckCircle className="w-4 h-4 text-green-400" /> : <XCircle className="w-4 h-4 text-gray-400" />}
              </div>
              <span className="text-xs text-gray-400 uppercase tracking-wider font-medium">VOB Status</span>
            </div>
            <p className={`text-xl font-bold ${lead.vob_verified ? 'text-green-400' : 'text-gray-400'}`}>
              {lead.vob_verified ? 'Verified' : 'Not Verified'}
            </p>
          </div>

          {/* Admission Status */}
          <div className={`p-5 rounded-2xl border-2 transition-all ${
            lead.admitted
              ? 'bg-gradient-to-br from-purple-500/20 via-pink-500/10 to-blue-500/10 border-purple-500/30 shadow-lg shadow-purple-500/10'
              : 'bg-gradient-to-br from-navy-800/80 to-navy-700/50 border-navy-500/30'
          }`}>
            <div className="flex items-center gap-2 mb-3">
              <div className={`w-8 h-8 rounded-lg flex items-center justify-center ${lead.admitted ? 'bg-purple-500/30' : 'bg-gray-500/30'}`}>
                {lead.admitted ? <CheckCircle className="w-4 h-4 text-purple-400" /> : <XCircle className="w-4 h-4 text-gray-400" />}
              </div>
              <span className="text-xs text-gray-400 uppercase tracking-wider font-medium">Admission</span>
            </div>
            <p className={`text-xl font-bold ${lead.admitted ? 'text-purple-400' : 'text-gray-400'}`}>
              {lead.admitted ? 'Admitted' : 'Not Admitted'}
            </p>
          </div>

          {/* Rate */}
          <div className={`p-5 rounded-2xl border-2 transition-all ${
            lead.rate
              ? 'bg-gradient-to-br from-emerald-500/20 via-green-500/10 to-teal-500/10 border-emerald-500/30 shadow-lg shadow-emerald-500/10'
              : 'bg-gradient-to-br from-navy-800/80 to-navy-700/50 border-navy-500/30'
          }`}>
            <div className="flex items-center gap-2 mb-3">
              <div className="w-8 h-8 rounded-lg bg-emerald-500/30 flex items-center justify-center">
                <DollarSign className="w-4 h-4 text-emerald-400" />
              </div>
              <span className="text-xs text-gray-400 uppercase tracking-wider font-medium">Daily Rate</span>
            </div>
            <p className={`text-2xl font-bold ${lead.rate ? 'text-emerald-400' : 'text-gray-500'}`}>
              {lead.rate ? `$${lead.rate.toLocaleString()}` : '—'}
            </p>
          </div>

          {/* Status */}
          <div className={`p-5 rounded-2xl border-2 ${statusStyle.bg} ${statusStyle.border} shadow-lg`}>
            <div className="flex items-center gap-2 mb-3">
              <div className="w-8 h-8 rounded-lg bg-purple-500/30 flex items-center justify-center">
                <Tag className="w-4 h-4 text-purple-400" />
              </div>
              <span className="text-xs text-gray-400 uppercase tracking-wider font-medium">Status</span>
            </div>
            <p className="text-xl font-bold text-white capitalize">{lead.dialer_status?.replace(/_/g, ' ') || 'New'}</p>
          </div>
        </div>

        {/* Salesforce-style Stage Progress Bar */}
        <div className="mb-6">
          <SalesforceStageBar
            stages={SALESFORCE_STAGES}
            currentStage={getCurrentStage()}
            onStageChange={handleStageChange}
            isLoading={isLoading}
          />
        </div>

        {/* Tabs */}
        <div className="bg-navy-900/60 border-b border-navy-700/50 rounded-t-xl mb-6">
          <div className="flex gap-1 px-2">
            {[
              { id: 'details' as const, label: 'Details', icon: FileText, color: 'cyan' },
              { id: 'activity' as const, label: 'Activity', icon: Activity, color: 'blue' },
              { id: 'chatter' as const, label: 'Chatter', icon: Mail, color: 'purple' },
            ].map((tab) => {
              const Icon = tab.icon
              const isActive = activeTab === tab.id
              const colorMap: Record<string, string> = { cyan: 'text-cyan-400', blue: 'text-blue-400', purple: 'text-purple-400' }
              const gradientMap: Record<string, string> = { cyan: 'from-cyan-500 to-blue-500', blue: 'from-blue-500 to-indigo-500', purple: 'from-purple-500 to-pink-500' }
              return (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id)}
                  className={`px-6 py-3 font-medium text-sm transition-all relative ${isActive ? colorMap[tab.color] : 'text-gray-400 hover:text-white'}`}
                >
                  <div className="flex items-center gap-2">
                    <Icon className="w-4 h-4" />
                    {tab.label}
                  </div>
                  {isActive && <div className={`absolute bottom-0 left-0 right-0 h-0.5 bg-gradient-to-r ${gradientMap[tab.color]}`} />}
                </button>
              )
            })}
          </div>
        </div>

        {activeTab === 'details' && (
          <div className="space-y-6">
            {/* Lead Information */}
            <CollapsibleSection title="Lead Information" icon={<User className="w-5 h-5" />} accentColor="cyan">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="Status" value={lead.dialer_status} fieldKey="dialer_status" onSave={handleFieldSave} type="select" options={STATUS_OPTIONS} />
                <EditableField label="Disposition" value={lead.disposition} fieldKey="disposition" onSave={handleFieldSave} type="select" options={DISPOSITION_OPTIONS} />
                <EditableField label="Lead ID" value={lead.meta_lead_id || `META-${lead.id}`} fieldKey="meta_lead_id" onSave={handleFieldSave} disabled />
                <EditableField label="Facility" value={lead.facility_name} fieldKey="facility_name" onSave={handleFieldSave} />
                <EditableField label="Call Note" value={lead.call_note} fieldKey="call_note" onSave={handleFieldSave} type="textarea" />
                <EditableField label="Hotlist Note" value={lead.hotlist_note} fieldKey="hotlist_note" onSave={handleFieldSave} type="textarea" />
              </div>
            </CollapsibleSection>

            {/* Patient Information */}
            <CollapsibleSection title="Patient Information" icon={<Heart className="w-5 h-5" />} accentColor="purple">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="Caller is Patient" value={lead.caller_is_patient} fieldKey="caller_is_patient" onSave={handleFieldSave} type="checkbox" />
                <EditableField label="Phone Number" value={lead.phone_number} fieldKey="phone_number" onSave={handleFieldSave} type="phone" disabled />
                <EditableField label="Name" value={lead.patient_name || lead.full_name} fieldKey="patient_name" onSave={handleFieldSave} />
                <EditableField label="Email" value={lead.patient_email} fieldKey="patient_email" onSave={handleFieldSave} type="email" />
                <EditableField label="Gender" value={lead.patient_gender} fieldKey="patient_gender" onSave={handleFieldSave} type="select" options={GENDER_OPTIONS} />
                <EditableField label="DOB" value={lead.patient_dob} fieldKey="patient_dob" onSave={handleFieldSave} type="date" />
                <EditableField label="Age" value={lead.patient_age} fieldKey="patient_age" onSave={handleFieldSave} type="number" />
                <EditableField label="State" value={lead.state} fieldKey="state" onSave={handleFieldSave} />
              </div>
            </CollapsibleSection>

            {/* Address Information */}
            <CollapsibleSection title="Address Information" icon={<MapPin className="w-5 h-5" />} accentColor="blue">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <div className="md:col-span-2">
                  <EditableField label="Address" value={lead.contact_address} fieldKey="contact_address" onSave={handleFieldSave} />
                </div>
                <EditableField label="City" value={lead.contact_city} fieldKey="contact_city" onSave={handleFieldSave} />
                <EditableField label="State" value={lead.contact_state || lead.state} fieldKey="contact_state" onSave={handleFieldSave} />
                <EditableField label="ZIP" value={lead.contact_zip} fieldKey="contact_zip" onSave={handleFieldSave} />
              </div>
            </CollapsibleSection>

            {/* Emergency Contacts */}
            <CollapsibleSection title="Emergency Contacts" icon={<Phone className="w-5 h-5" />} accentColor="orange">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
                <div className="space-y-4">
                  <h4 className="font-semibold text-orange-400 border-b border-orange-500/30 pb-2">Emergency Contact 1</h4>
                  <EditableField label="Name" value={lead.ec1_name} fieldKey="ec1_name" onSave={handleFieldSave} />
                  <EditableField label="Phone" value={lead.ec1_phone} fieldKey="ec1_phone" onSave={handleFieldSave} type="phone" />
                  <EditableField label="Email" value={lead.ec1_email} fieldKey="ec1_email" onSave={handleFieldSave} type="email" />
                  <EditableField label="Relationship" value={lead.ec1_relationship} fieldKey="ec1_relationship" onSave={handleFieldSave} type="select" options={RELATIONSHIP_OPTIONS} />
                </div>
                <div className="space-y-4">
                  <h4 className="font-semibold text-orange-400 border-b border-orange-500/30 pb-2">Emergency Contact 2</h4>
                  <EditableField label="Name" value={lead.ec2_name} fieldKey="ec2_name" onSave={handleFieldSave} />
                  <EditableField label="Phone" value={lead.ec2_phone} fieldKey="ec2_phone" onSave={handleFieldSave} type="phone" />
                  <EditableField label="Email" value={lead.ec2_email} fieldKey="ec2_email" onSave={handleFieldSave} type="email" />
                  <EditableField label="Relationship" value={lead.ec2_relationship} fieldKey="ec2_relationship" onSave={handleFieldSave} type="select" options={RELATIONSHIP_OPTIONS} />
                </div>
              </div>
            </CollapsibleSection>

            {/* Insurance Information */}
            <CollapsibleSection title="Insurance Information" icon={<Building2 className="w-5 h-5" />} accentColor="cyan">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="Primary Subscriber" value={lead.primary_subscriber} fieldKey="primary_subscriber" onSave={handleFieldSave} type="select" options={SUBSCRIBER_OPTIONS} />
                <EditableField label="Subscriber DOB" value={lead.subscriber_dob} fieldKey="subscriber_dob" onSave={handleFieldSave} type="date" />
                <EditableField label="Insurance" value={lead.insurance_name} fieldKey="insurance_name" onSave={handleFieldSave} />
                <EditableField label="Subscriber Employer" value={lead.subscriber_employer} fieldKey="subscriber_employer" onSave={handleFieldSave} />
                <EditableField label="Policy Number" value={lead.policy_number} fieldKey="policy_number" onSave={handleFieldSave} />
                <EditableField label="Rate" value={lead.rate} fieldKey="rate" onSave={handleFieldSave} type="currency" />
                <EditableField label="Group ID" value={lead.group_id} fieldKey="group_id" onSave={handleFieldSave} />
              </div>
            </CollapsibleSection>

            {/* VOB */}
            <CollapsibleSection title="VOB" icon={<CheckCircle className="w-5 h-5" />} accentColor="green">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
                <FacilityCheckboxGrid title="Live VOB by Facility" facilities={vobFacilities} onToggle={handleVobToggle} />
                <div className="space-y-4">
                  <EditableField label="VOB Verified" value={lead.vob_verified} fieldKey="vob_verified" onSave={handleFieldSave} type="checkbox" />
                  <EditableField label="Admitted" value={lead.admitted} fieldKey="admitted" onSave={handleFieldSave} type="checkbox" />
                </div>
              </div>
            </CollapsibleSection>

            {/* B.E.N. Eligibility Verification */}
            <CollapsibleSection title="B.E.N. Eligibility Verification" icon={<Shield className="w-5 h-5" />} accentColor="green">
              <div className="text-center py-8">
                <Shield className="w-12 h-12 text-gray-600 mx-auto mb-3" />
                <p className="text-gray-400 mb-2">No eligibility data available</p>
                <p className="text-xs text-gray-500 mb-4">Run a VOB check to verify insurance eligibility</p>
                <button
                  onClick={() => setShowVobModal(true)}
                  className="inline-flex items-center gap-2 px-4 py-2 bg-gradient-to-r from-green-500 to-emerald-500 hover:from-green-400 hover:to-emerald-400 text-white text-sm font-semibold rounded-xl shadow-lg shadow-green-500/25 transition-all"
                >
                  <Shield className="w-4 h-4" />
                  Run VOB Check
                </button>
              </div>
            </CollapsibleSection>

            {/* Financials */}
            <CollapsibleSection title="Financials" icon={<DollarSign className="w-5 h-5" />} accentColor="green">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="Deductible" value={lead.deductible} fieldKey="deductible" onSave={handleFieldSave} type="currency" />
                <EditableField label="Out of Pocket" value={lead.out_of_pocket_max} fieldKey="out_of_pocket_max" onSave={handleFieldSave} type="currency" />
                <EditableField label="Ded Met" value={lead.deductible_met} fieldKey="deductible_met" onSave={handleFieldSave} type="currency" />
                <EditableField label="OOP Met" value={lead.oop_met} fieldKey="oop_met" onSave={handleFieldSave} type="currency" />
                <EditableField label="Ded Remaining" value={lead.deductible_remaining} fieldKey="deductible_remaining" onSave={handleFieldSave} type="currency" />
                <EditableField label="OOP Remaining" value={lead.oop_remaining} fieldKey="oop_remaining" onSave={handleFieldSave} type="currency" />
                <EditableField label="Co-Insurance %" value={lead.coinsurance_percent} fieldKey="coinsurance_percent" onSave={handleFieldSave} type="number" />
                <EditableField label="Co-Pay" value={lead.copay} fieldKey="copay" onSave={handleFieldSave} type="currency" />
                <EditableField label="Funds Collected" value={lead.funds_collected} fieldKey="funds_collected" onSave={handleFieldSave} type="currency" />
                <EditableField label="Financial Notes" value={lead.financial_notes} fieldKey="financial_notes" onSave={handleFieldSave} type="textarea" />
              </div>
            </CollapsibleSection>

            {/* Admit Alert */}
            <CollapsibleSection title="Admit Alert" icon={<AlertCircle className="w-5 h-5" />} accentColor="orange">
              <div className="space-y-6">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                  <EditableField label="First Name Last Initial" value={lead.first_name_last_initial} fieldKey="first_name_last_initial" onSave={handleFieldSave} />
                  <EditableField label="Substance Usage" value={lead.substance_usage} fieldKey="substance_usage" onSave={handleFieldSave} />
                  <EditableField label="Projected Admit Date/Time" value={lead.projected_admit_datetime} fieldKey="projected_admit_datetime" onSave={handleFieldSave} type="datetime" />
                  <EditableField label="Prior Treatment" value={lead.prior_treatment} fieldKey="prior_treatment" onSave={handleFieldSave} type="textarea" />
                  <EditableField label="Projected Discharge Plan" value={lead.projected_discharge_plan} fieldKey="projected_discharge_plan" onSave={handleFieldSave} type="select" options={DISCHARGE_PLAN_OPTIONS} />
                  <EditableField label="Medical Issues" value={lead.medical_issues} fieldKey="medical_issues" onSave={handleFieldSave} type="textarea" />
                  <EditableField label="Discussed Treatment Plan" value={lead.discussed_treatment_plan} fieldKey="discussed_treatment_plan" onSave={handleFieldSave} />
                  <EditableField label="Psych Issues" value={lead.psych_issues} fieldKey="psych_issues" onSave={handleFieldSave} type="textarea" />
                  <EditableField label="How Pt Remaining Insured" value={lead.how_pt_remaining_insured} fieldKey="how_pt_remaining_insured" onSave={handleFieldSave} type="select" options={INSURANCE_OPTIONS} />
                  <EditableField label="Current Medications" value={lead.current_medications} fieldKey="current_medications" onSave={handleFieldSave} type="textarea" />
                  <EditableField label="Needs FMLA/COBRA" value={lead.needs_fmla_cobra} fieldKey="needs_fmla_cobra" onSave={handleFieldSave} type="select" options={FMLA_COBRA_OPTIONS} />
                  <EditableField label="Current Legal Issues" value={lead.current_legal_issues} fieldKey="current_legal_issues" onSave={handleFieldSave} type="textarea" />
                  <div className="md:col-span-2">
                    <EditableField label="Special Notes" value={lead.special_notes} fieldKey="special_notes" onSave={handleFieldSave} type="textarea" />
                  </div>
                </div>
                <FacilityCheckboxGrid title="Admit Alert by Facility" facilities={admitAlertFacilities} onToggle={handleAdmitAlertToggle} />
              </div>
            </CollapsibleSection>

            {/* Form Responses */}
            <CollapsibleSection title="Form Responses" icon={<Eye className="w-5 h-5" />} accentColor="green">
              {lead.form_responses && Object.keys(lead.form_responses).length > 0 ? (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                  {Object.entries(lead.form_responses).map(([key, value]) => {
                    const label = key.split('_').map(word => word.charAt(0).toUpperCase() + word.slice(1)).join(' ')
                    return <EditableField key={key} label={label} value={String(value) || ''} fieldKey={key} onSave={async () => {}} disabled />
                  })}
                </div>
              ) : (
                <div className="text-center py-8 text-gray-500">
                  <FileText className="w-12 h-12 mx-auto mb-3 opacity-50" />
                  <p>No form responses available</p>
                </div>
              )}
            </CollapsibleSection>

            {/* Campaign Information */}
            <CollapsibleSection title="Campaign Information" icon={<Megaphone className="w-5 h-5" />} accentColor="purple">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="Campaign" value={lead.campaign_name} fieldKey="campaign_name" onSave={async () => {}} disabled />
                <EditableField label="Campaign ID" value={lead.campaign_id} fieldKey="campaign_id" onSave={async () => {}} disabled />
                <EditableField label="Ad Set" value={lead.adset_name} fieldKey="adset_name" onSave={async () => {}} disabled />
                <EditableField label="Ad Set ID" value={lead.adset_id} fieldKey="adset_id" onSave={async () => {}} disabled />
                {/* Clickable Ad Name - Opens Ad Detail Modal */}
                <div className="space-y-1">
                  <label className="text-xs font-medium text-gray-400 uppercase tracking-wider">Ad</label>
                  <button
                    onClick={handleOpenAdModal}
                    className="w-full text-left px-3 py-2 bg-navy-800/50 border border-navy-600/50 rounded-lg text-white hover:bg-purple-500/20 hover:border-purple-500/30 transition-colors group"
                  >
                    <span className="group-hover:text-purple-300 transition-colors">
                      {lead.ad_name || '—'}
                    </span>
                    <span className="ml-2 text-xs text-purple-400 opacity-0 group-hover:opacity-100 transition-opacity">
                      (click to view ad)
                    </span>
                  </button>
                </div>
                <EditableField label="Ad ID" value={lead.ad_id} fieldKey="ad_id" onSave={async () => {}} disabled />
                <EditableField label="Form Name" value={lead.form_name} fieldKey="form_name" onSave={async () => {}} disabled />
                <EditableField label="Form ID" value={lead.form_id} fieldKey="form_id" onSave={async () => {}} disabled />
              </div>
            </CollapsibleSection>

            {/* System Information */}
            <CollapsibleSection title="System Information" icon={<Settings className="w-5 h-5" />} accentColor="blue" defaultOpen={false}>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="Internal ID" value={lead.id} fieldKey="id" onSave={async () => {}} type="number" disabled />
                <EditableField label="Meta Lead ID" value={lead.meta_lead_id} fieldKey="meta_lead_id" onSave={async () => {}} disabled />
                <EditableField label="Platform" value={lead.platform || 'Facebook'} fieldKey="platform" onSave={async () => {}} disabled />
                <EditableField label="Created At" value={lead.created_at} fieldKey="created_at" onSave={async () => {}} type="datetime" disabled />
                <EditableField label="Updated At" value={lead.updated_at} fieldKey="updated_at" onSave={async () => {}} type="datetime" disabled />
                <EditableField label="Form Submitted" value={lead.created_time} fieldKey="created_time" onSave={async () => {}} type="datetime" disabled />
              </div>
            </CollapsibleSection>
          </div>
        )}

        {activeTab === 'activity' && (
          <div className="p-8 rounded-2xl border-2 border-blue-500/30 bg-gradient-to-br from-blue-500/20 via-indigo-500/10 to-purple-500/5 shadow-lg shadow-blue-500/10 text-center">
            <Clock className="w-12 h-12 text-blue-400 mx-auto mb-4" />
            <h3 className="text-lg font-bold text-white mb-2">Activity Timeline</h3>
            <p className="text-gray-400">Activity tracking coming soon...</p>
          </div>
        )}

        {activeTab === 'chatter' && (
          <div className="p-8 rounded-2xl border-2 border-purple-500/30 bg-gradient-to-br from-purple-500/20 via-pink-500/10 to-blue-500/5 shadow-lg shadow-purple-500/10 text-center">
            <Mail className="w-12 h-12 text-purple-400 mx-auto mb-4" />
            <h3 className="text-lg font-bold text-white mb-2">Chatter</h3>
            <p className="text-gray-400">Team collaboration coming soon...</p>
          </div>
        )}
      </main>

      {/* VOB Check Modal */}
      {lead && (
        <RunVobCheckModal
          isOpen={showVobModal}
          onClose={() => setShowVobModal(false)}
          lead={getLeadDetailForVob() as LeadDetail}
          onSuccess={handleVobCheckSuccess}
        />
      )}

      {/* Ad Detail Modal */}
      {lead && (
        <AdDetailModal
          isOpen={showAdModal}
          onClose={() => setShowAdModal(false)}
          adDetails={{
            ad_name: lead.ad_name,
            ad_id: lead.ad_id,
            campaign_name: lead.campaign_name,
            campaign_id: lead.campaign_id,
            adset_name: lead.adset_name,
            adset_id: lead.adset_id,
            form_name: lead.form_name,
            form_id: lead.form_id,
            ad_image_url: adImageUrl,
          }}
          isLoading={adImageLoading}
          debugMessage={adImageDebug}
        />
      )}
    </div>
  )
}

export default MetaLeadDetail
