import { useState, useEffect, useCallback } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  ArrowLeft, User, Phone, Mail, MapPin, Building2, Heart,
  DollarSign, Plane, AlertCircle, Briefcase, BarChart3, Settings,
  CheckCircle, Star, Clock, XCircle, TrendingUp, Activity, FileText,
  Shield, ExternalLink, RefreshCw
} from 'lucide-react'
import { Button } from '../components/ui/Button'
import { ProfileButton } from '../components/ProfileButton'
import { CollapsibleSection, EditableField, FacilityCheckboxGrid, RunVobCheckModal, SalesforceStageBar, SALESFORCE_STAGES } from '../components/crm'
import { crmApi } from '../services/crmApi'
import type { LeadDetail, LeadUpdateRequest, BenEligibilityData } from '../services/crmApi'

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

// Status options
const STATUS_OPTIONS = [
  { value: 'new', label: 'New' },
  { value: 'contacted', label: 'Contacted' },
  { value: 'vob', label: 'VOB' },
  { value: 'qualified', label: 'Qualified' },
  { value: 'admitted', label: 'Admitted' },
  { value: 'lost', label: 'Lost' },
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

const LEAD_STATUS_FLAG_OPTIONS = [
  { value: 'none', label: 'None' },
  { value: 'red', label: 'Red' },
  { value: 'yellow', label: 'Yellow' },
  { value: 'green', label: 'Green' },
]

export const LeadDetailSalesforce = () => {
  const navigate = useNavigate()
  const { leadId } = useParams<{ leadId: string }>()
  const [lead, setLead] = useState<LeadDetail | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [activeTab, setActiveTab] = useState<'details' | 'activity' | 'chatter'>('details')
  const [benEligibility, setBenEligibility] = useState<BenEligibilityData | null>(null)
  const [benLoading, setBenLoading] = useState(false)
  const [showVobModal, setShowVobModal] = useState(false)

  useEffect(() => {
    if (leadId) {
      loadLeadDetails()
      loadBenEligibility()
    }
  }, [leadId])

  const loadLeadDetails = async () => {
    if (!leadId) return

    setIsLoading(true)
    setError(null)

    try {
      const leadData = await crmApi.getLeadById(parseInt(leadId))
      setLead(leadData)
    } catch (err) {
      console.error('Error loading lead details:', err)
      setError('Failed to load lead details')
    } finally {
      setIsLoading(false)
    }
  }

  const loadBenEligibility = async () => {
    if (!leadId) return

    setBenLoading(true)
    try {
      const eligibilityData = await crmApi.getLeadBenEligibility(parseInt(leadId))
      setBenEligibility(eligibilityData)
    } catch (err) {
      console.error('Error loading B.E.N. eligibility:', err)
      // Don't set error - this is optional data
    } finally {
      setBenLoading(false)
    }
  }

  const handleVobCheckSuccess = () => {
    // Reload both lead and eligibility data after successful VOB check
    loadLeadDetails()
    loadBenEligibility()
  }

  const handleFieldSave = useCallback(async (key: string, value: string | number | boolean | null) => {
    if (!leadId || !lead) return

    const updateData: LeadUpdateRequest = { [key]: value }

    try {
      const updatedLead = await crmApi.updateLeadStatus(parseInt(leadId), updateData)
      setLead(updatedLead)
    } catch (err) {
      console.error('Failed to update field:', err)
      throw err
    }
  }, [leadId, lead])

  const handleVobToggle = useCallback(async (facilityKey: string, checked: boolean) => {
    const fieldKey = `live_vob_${facilityKey}` as keyof LeadUpdateRequest
    await handleFieldSave(fieldKey, checked)
  }, [handleFieldSave])

  const handleAdmitAlertToggle = useCallback(async (facilityKey: string, checked: boolean) => {
    const fieldKey = `admit_alert_${facilityKey}` as keyof LeadUpdateRequest
    await handleFieldSave(fieldKey, checked)
  }, [handleFieldSave])

  // Map lead status to Salesforce stage
  const getCurrentStage = (): string => {
    if (!lead) return 'open'
    if (lead.admitted) return 'admitted'

    const statusToStage: Record<string, string> = {
      'new': 'open',
      'contacted': 'pending_vob',
      'vob': 'viable_vob_responsive',
      'qualified': 'pitched',
      'pending_admit': 'pending_admit',
      'admitted': 'admitted',
      'lost': 'open',
    }
    return statusToStage[lead.status || 'new'] || 'open'
  }

  // Handle stage change from SalesforceStageBar
  const handleStageChange = useCallback(async (newStage: string) => {
    if (!leadId || !lead) return

    const stageToUpdates: Record<string, LeadUpdateRequest> = {
      'open': { status: 'new', vob_verified: false, admitted: false },
      'pending_vob': { status: 'contacted', vob_verified: false, admitted: false },
      'viable_vob_unresponsive': { status: 'vob', vob_verified: true, admitted: false },
      'viable_vob_responsive': { status: 'vob', vob_verified: true, admitted: false },
      'pitched': { status: 'qualified', vob_verified: true, admitted: false },
      'pending_admit': { status: 'qualified', vob_verified: true, admitted: false },
      'admitted': { status: 'admitted', vob_verified: true, admitted: true },
    }

    const updates = stageToUpdates[newStage]
    if (updates) {
      try {
        const updatedLead = await crmApi.updateLeadStatus(parseInt(leadId), updates)
        setLead(updatedLead)
      } catch (err) {
        console.error('Failed to update stage:', err)
      }
    }
  }, [leadId, lead])

  if (isLoading) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-navy-950 via-navy-900 to-navy-950 flex items-center justify-center">
        <div className="text-center">
          <div className="inline-block animate-spin rounded-full h-8 w-8 border-b-2 border-cyan-500 mb-3"></div>
          <p className="text-gray-400">Loading lead details...</p>
        </div>
      </div>
    )
  }

  if (error || !lead) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-navy-950 via-navy-900 to-navy-950 flex items-center justify-center">
        <div className="text-center">
          <p className="text-red-400 mb-4">{error || 'Lead not found'}</p>
          <Button onClick={() => navigate('/crm')}>Back to Leads</Button>
        </div>
      </div>
    )
  }

  // Build VOB facilities list
  const vobFacilities = FACILITIES.map(f => ({
    key: f.key,
    label: f.label,
    checked: Boolean(lead[`live_vob_${f.key}` as keyof LeadDetail])
  }))

  // Build Admit Alert facilities list
  const admitAlertFacilities = ADMIT_ALERT_FACILITIES.map(f => ({
    key: f.key,
    label: f.label,
    checked: Boolean(lead[`admit_alert_${f.key}` as keyof LeadDetail])
  }))

  // Status flag color
  const getFlagColor = (flag: string | null) => {
    switch (flag) {
      case 'red': return 'bg-red-500 shadow-red-500/50'
      case 'yellow': return 'bg-yellow-500 shadow-yellow-500/50'
      case 'green': return 'bg-green-500 shadow-green-500/50'
      default: return 'bg-gray-500'
    }
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-950 via-navy-900 to-navy-950">
      {/* Header */}
      <header className="bg-navy-900/80 border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-40 backdrop-blur-xl">
        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-4">
            {/* Logo */}
            <button
              onClick={() => navigate('/home')}
              className="flex items-center gap-3 p-2 -ml-2 hover:bg-navy-700/50 rounded-xl transition-colors group"
              title="Back to Command Center"
            >
              <div className="relative">
                <div className="absolute -inset-1 bg-gradient-to-r from-cyan-500 to-blue-600 rounded-xl opacity-20 group-hover:opacity-40 blur transition duration-300" />
                <img src="/clearpath-logo.png" alt="ClarionLabs.AI Logo" className="relative h-9 w-9 object-contain" />
              </div>
              <ArrowLeft className="w-4 h-4 text-gray-400 group-hover:text-cyan-400 transition-colors" />
            </button>

            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center shadow-lg shadow-cyan-500/25">
                <User className="w-5 h-5 text-white" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-xs text-gray-400 uppercase font-medium">Lead</span>
                  {lead.is_hotlist && (
                    <Star className="w-4 h-4 text-yellow-500 fill-yellow-500" />
                  )}
                </div>
                <h1 className="text-xl font-bold text-white">
                  {lead.contact_name || lead.patient_name || lead.lead_id}
                </h1>
              </div>
            </div>

            {/* Status Badge */}
            <span className={`ml-4 px-3 py-1 text-xs font-bold rounded-full border ${
              lead.admitted
                ? 'bg-green-500/20 text-green-400 border-green-500/30'
                : lead.vob_verified
                ? 'bg-cyan-500/20 text-cyan-400 border-cyan-500/30'
                : lead.status === 'new'
                ? 'bg-blue-500/20 text-blue-400 border-blue-500/30'
                : 'bg-gray-500/20 text-gray-400 border-gray-500/30'
            }`}>
              {lead.admitted ? 'ADMITTED' : lead.vob_verified ? 'VOB VERIFIED' : (lead.status || 'NEW').toUpperCase()}
            </span>

            {/* Status Flag */}
            {lead.lead_status_flag && lead.lead_status_flag !== 'none' && (
              <div className={`w-4 h-4 rounded-full ${getFlagColor(lead.lead_status_flag)} shadow-lg`} title={`Flag: ${lead.lead_status_flag}`} />
            )}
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

      {/* Main Content */}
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
              <div className={`w-8 h-8 rounded-lg flex items-center justify-center ${
                lead.vob_verified ? 'bg-green-500/30' : 'bg-gray-500/30'
              }`}>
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
              <div className={`w-8 h-8 rounded-lg flex items-center justify-center ${
                lead.admitted ? 'bg-purple-500/30' : 'bg-gray-500/30'
              }`}>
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
                <TrendingUp className="w-4 h-4 text-emerald-400" />
              </div>
              <span className="text-xs text-gray-400 uppercase tracking-wider font-medium">Daily Rate</span>
            </div>
            <p className={`text-2xl font-bold ${lead.rate ? 'text-emerald-400' : 'text-gray-500'}`}>
              {lead.rate ? `$${lead.rate.toLocaleString()}` : '—'}
            </p>
          </div>

          {/* Lead Score */}
          <div className="p-5 rounded-2xl border-2 bg-gradient-to-br from-cyan-500/20 via-blue-500/10 to-purple-500/10 border-cyan-500/30 shadow-lg shadow-cyan-500/10">
            <div className="flex items-center gap-2 mb-3">
              <div className="w-8 h-8 rounded-lg bg-cyan-500/30 flex items-center justify-center">
                <Activity className="w-4 h-4 text-cyan-400" />
              </div>
              <span className="text-xs text-gray-400 uppercase tracking-wider font-medium">Lead Score</span>
            </div>
            <p className="text-2xl font-bold text-cyan-400">{lead.lead_score || 0}</p>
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
              const colorMap: Record<string, string> = {
                cyan: 'text-cyan-400',
                blue: 'text-blue-400',
                purple: 'text-purple-400',
              }
              const gradientMap: Record<string, string> = {
                cyan: 'from-cyan-500 to-blue-500',
                blue: 'from-blue-500 to-indigo-500',
                purple: 'from-purple-500 to-pink-500',
              }
              return (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id)}
                  className={`px-6 py-3 font-medium text-sm transition-all relative ${
                    isActive ? colorMap[tab.color] : 'text-gray-400 hover:text-white'
                  }`}
                >
                  <div className="flex items-center gap-2">
                    <Icon className="w-4 h-4" />
                    {tab.label}
                  </div>
                  {isActive && (
                    <div className={`absolute bottom-0 left-0 right-0 h-0.5 bg-gradient-to-r ${gradientMap[tab.color]}`} />
                  )}
                </button>
              )
            })}
          </div>
        </div>

        {activeTab === 'details' && (
          <div className="space-y-6">
            {/* Section 1: Lead Information */}
            <CollapsibleSection title="Lead Information" icon={<User className="w-5 h-5" />} accentColor="cyan">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="Lead Owner" value={lead.lead_owner_user_id} fieldKey="lead_owner_user_id" onSave={handleFieldSave} type="number" placeholder="User ID" />
                <EditableField label="Lead Source" value={lead.lead_source} fieldKey="lead_source" onSave={handleFieldSave} />
                <EditableField label="Closer" value={lead.closer_user_id} fieldKey="closer_user_id" onSave={handleFieldSave} type="number" placeholder="User ID" />
                <EditableField label="Is Form" value={lead.is_form} fieldKey="is_form" onSave={handleFieldSave} type="checkbox" />
                <EditableField label="Create Date/Time" value={lead.lead_created_at} fieldKey="lead_created_at" onSave={handleFieldSave} type="datetime" disabled />
                <EditableField label="Referred By" value={lead.referred_by} fieldKey="referred_by" onSave={handleFieldSave} />
                <EditableField label="Lead ID" value={lead.lead_id} fieldKey="lead_id" onSave={handleFieldSave} disabled />
                <EditableField label="Lead Status" value={lead.status} fieldKey="status" onSave={handleFieldSave} type="select" options={STATUS_OPTIONS} />
                <EditableField label="Call Note" value={lead.call_note} fieldKey="call_note" onSave={handleFieldSave} type="textarea" />
                <EditableField label="Disposition" value={lead.disposition} fieldKey="disposition" onSave={handleFieldSave} type="select" options={DISPOSITION_OPTIONS} />
                <EditableField label="Chat ID" value={lead.chat_id} fieldKey="chat_id" onSave={handleFieldSave} />
                <EditableField label="Facility" value={lead.facility_name} fieldKey="facility_name" onSave={handleFieldSave} />
                <EditableField label="Last Activity" value={lead.last_activity_at} fieldKey="last_activity_at" onSave={handleFieldSave} type="datetime" />
                <EditableField label="Admit Date" value={lead.admitted_at} fieldKey="admitted_at" onSave={handleFieldSave} type="date" />
                <EditableField label="Lead Status Flag" value={lead.lead_status_flag} fieldKey="lead_status_flag" onSave={handleFieldSave} type="select" options={LEAD_STATUS_FLAG_OPTIONS} />
                <EditableField label="Hotlist Note" value={lead.hotlist_note} fieldKey="hotlist_note" onSave={handleFieldSave} type="textarea" />
                <EditableField label="Email Opt-in" value={lead.email_opt_in} fieldKey="email_opt_in" onSave={handleFieldSave} type="checkbox" />
                <EditableField label="Alumni F/U Stage" value={lead.alumni_followup_stage} fieldKey="alumni_followup_stage" onSave={handleFieldSave} />
              </div>
            </CollapsibleSection>

            {/* Section 2: Patient Information */}
            <CollapsibleSection title="Patient Information" icon={<Heart className="w-5 h-5" />} accentColor="purple">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="Caller is Patient" value={lead.caller_is_patient} fieldKey="caller_is_patient" onSave={handleFieldSave} type="checkbox" />
                <EditableField label="Phone Number" value={lead.contact_phone} fieldKey="contact_phone" onSave={handleFieldSave} type="phone" />
                <EditableField label="Name" value={lead.patient_name || lead.contact_name} fieldKey="patient_name" onSave={handleFieldSave} />
                <EditableField label="Email" value={lead.contact_email} fieldKey="contact_email" onSave={handleFieldSave} type="email" />
                <EditableField label="Gender" value={lead.patient_gender} fieldKey="patient_gender" onSave={handleFieldSave} type="select" options={GENDER_OPTIONS} />
                <EditableField label="Patient Email Opt-in" value={lead.patient_email_opt_in} fieldKey="patient_email_opt_in" onSave={handleFieldSave} type="checkbox" />
                <EditableField label="DOB" value={lead.patient_dob} fieldKey="patient_dob" onSave={handleFieldSave} type="date" />
                <EditableField label="Age" value={lead.patient_age} fieldKey="patient_age" onSave={handleFieldSave} type="number" />
              </div>
            </CollapsibleSection>

            {/* Section 3: Address Information */}
            <CollapsibleSection title="Address Information" icon={<MapPin className="w-5 h-5" />} accentColor="blue">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <div className="md:col-span-2">
                  <EditableField label="Address" value={lead.contact_address} fieldKey="contact_address" onSave={handleFieldSave} />
                </div>
                <EditableField label="City" value={lead.contact_city} fieldKey="contact_city" onSave={handleFieldSave} />
                <EditableField label="State" value={lead.contact_state} fieldKey="contact_state" onSave={handleFieldSave} />
                <EditableField label="ZIP" value={lead.contact_zip} fieldKey="contact_zip" onSave={handleFieldSave} />
              </div>
            </CollapsibleSection>

            {/* Section 4: Emergency Contacts */}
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

            {/* Section 5: Insurance Information */}
            <CollapsibleSection title="Insurance Information" icon={<Building2 className="w-5 h-5" />} accentColor="cyan">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="Verify TX Link" value={lead.verify_tx_link} fieldKey="verify_tx_link" onSave={handleFieldSave} type="url" />
                <EditableField label="Primary Subscriber" value={lead.primary_subscriber} fieldKey="primary_subscriber" onSave={handleFieldSave} type="select" options={SUBSCRIBER_OPTIONS} />
                <EditableField label="Insurance" value={lead.insurance_name} fieldKey="insurance_name" onSave={handleFieldSave} />
                <EditableField label="Subscriber DOB" value={lead.subscriber_dob} fieldKey="subscriber_dob" onSave={handleFieldSave} type="date" />
                <EditableField label="Policy Number" value={lead.policy_number} fieldKey="policy_number" onSave={handleFieldSave} />
                <EditableField label="Subscriber Employer" value={lead.subscriber_employer} fieldKey="subscriber_employer" onSave={handleFieldSave} />
                <EditableField label="Group ID" value={lead.group_id} fieldKey="group_id" onSave={handleFieldSave} />
                <EditableField label="Rate" value={lead.rate} fieldKey="rate" onSave={handleFieldSave} type="currency" />
              </div>
            </CollapsibleSection>

            {/* Section 6: VOB */}
            <CollapsibleSection title="VOB" icon={<CheckCircle className="w-5 h-5" />} accentColor="green">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
                <FacilityCheckboxGrid title="Live VOB by Facility" facilities={vobFacilities} onToggle={handleVobToggle} />
                <div className="space-y-4">
                  <EditableField label="VOB Status" value={lead.vob_status} fieldKey="vob_status" onSave={handleFieldSave} />
                  <EditableField label="Assessment" value={lead.assessment_status} fieldKey="assessment_status" onSave={handleFieldSave} />
                  <EditableField label="VOB Verified" value={lead.vob_verified} fieldKey="vob_verified" onSave={handleFieldSave} type="checkbox" />
                </div>
              </div>
            </CollapsibleSection>

            {/* B.E.N. Eligibility Verification */}
            <CollapsibleSection title="B.E.N. Eligibility Verification" icon={<Shield className="w-5 h-5" />} accentColor="green">
              {benLoading ? (
                <div className="flex items-center justify-center py-8">
                  <RefreshCw className="w-5 h-5 text-cyan-500 animate-spin mr-2" />
                  <span className="text-gray-400">Loading eligibility data...</span>
                </div>
              ) : benEligibility?.has_eligibility ? (
                <div className="space-y-6">
                  {/* Status Banner */}
                  <div className={`rounded-xl p-4 border-2 ${
                    benEligibility.is_active
                      ? 'bg-gradient-to-r from-green-500/20 to-emerald-500/10 border-green-500/30'
                      : 'bg-gradient-to-r from-red-500/20 to-orange-500/10 border-red-500/30'
                  }`}>
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-3">
                        {benEligibility.is_active ? (
                          <CheckCircle className="w-6 h-6 text-green-400" />
                        ) : (
                          <XCircle className="w-6 h-6 text-red-400" />
                        )}
                        <div>
                          <p className={`text-lg font-bold ${benEligibility.is_active ? 'text-green-400' : 'text-red-400'}`}>
                            {benEligibility.is_active ? 'Active Coverage' : 'Inactive Coverage'}
                          </p>
                          <p className="text-sm text-gray-400">
                            {benEligibility.payer_name} • {benEligibility.plan_name || benEligibility.plan_type || 'Plan'}
                          </p>
                        </div>
                      </div>
                      <div className="text-right">
                        <p className="text-xs text-gray-500">Last Verified</p>
                        <p className="text-sm text-gray-300">
                          {benEligibility.latest_check_date
                            ? new Date(benEligibility.latest_check_date).toLocaleDateString()
                            : 'N/A'}
                        </p>
                      </div>
                    </div>
                  </div>

                  {/* Key Benefits Grid */}
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                    {/* Deductible */}
                    <div className="bg-navy-800/60 rounded-xl p-4 border border-navy-600/30">
                      <p className="text-xs text-gray-500 uppercase tracking-wider mb-1">Deductible Remaining</p>
                      <p className="text-xl font-bold text-cyan-400">
                        {benEligibility.ind_deductible_remaining != null
                          ? `$${benEligibility.ind_deductible_remaining.toLocaleString()}`
                          : '—'}
                      </p>
                      {benEligibility.ind_deductible_total != null && (
                        <p className="text-xs text-gray-500">of ${benEligibility.ind_deductible_total.toLocaleString()}</p>
                      )}
                    </div>

                    {/* OOP */}
                    <div className="bg-navy-800/60 rounded-xl p-4 border border-navy-600/30">
                      <p className="text-xs text-gray-500 uppercase tracking-wider mb-1">OOP Remaining</p>
                      <p className="text-xl font-bold text-purple-400">
                        {benEligibility.ind_oop_remaining != null
                          ? `$${benEligibility.ind_oop_remaining.toLocaleString()}`
                          : '—'}
                      </p>
                      {benEligibility.ind_oop_max != null && (
                        <p className="text-xs text-gray-500">of ${benEligibility.ind_oop_max.toLocaleString()}</p>
                      )}
                    </div>

                    {/* Copay */}
                    <div className="bg-navy-800/60 rounded-xl p-4 border border-navy-600/30">
                      <p className="text-xs text-gray-500 uppercase tracking-wider mb-1">Copay</p>
                      <p className="text-xl font-bold text-green-400">
                        {benEligibility.copay_amount != null
                          ? `$${benEligibility.copay_amount.toLocaleString()}`
                          : benEligibility.mh_copay != null
                          ? `$${benEligibility.mh_copay.toLocaleString()}`
                          : '—'}
                      </p>
                    </div>

                    {/* Coinsurance */}
                    <div className="bg-navy-800/60 rounded-xl p-4 border border-navy-600/30">
                      <p className="text-xs text-gray-500 uppercase tracking-wider mb-1">Coinsurance</p>
                      <p className="text-xl font-bold text-amber-400">
                        {benEligibility.coinsurance_percent != null
                          ? `${benEligibility.coinsurance_percent}%`
                          : benEligibility.mh_coinsurance_percent != null
                          ? `${benEligibility.mh_coinsurance_percent}%`
                          : '—'}
                      </p>
                    </div>
                  </div>

                  {/* Treatment-Specific Benefits */}
                  {(benEligibility.mh_inpatient_days_remaining != null ||
                    benEligibility.sa_detox_days_remaining != null ||
                    benEligibility.residential_days_remaining != null) && (
                    <div className="space-y-3">
                      <h4 className="text-xs text-gray-400 uppercase tracking-wider font-semibold">Treatment Benefits</h4>
                      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                        {benEligibility.mh_inpatient_days_remaining != null && (
                          <div className="bg-navy-800/40 rounded-lg p-3 flex items-center justify-between">
                            <span className="text-sm text-gray-400">MH Inpatient Days</span>
                            <span className="text-sm font-bold text-cyan-400">{benEligibility.mh_inpatient_days_remaining} remaining</span>
                          </div>
                        )}
                        {benEligibility.sa_detox_days_remaining != null && (
                          <div className="bg-navy-800/40 rounded-lg p-3 flex items-center justify-between">
                            <span className="text-sm text-gray-400">SA Detox Days</span>
                            <span className="text-sm font-bold text-purple-400">{benEligibility.sa_detox_days_remaining} remaining</span>
                          </div>
                        )}
                        {benEligibility.residential_days_remaining != null && (
                          <div className="bg-navy-800/40 rounded-lg p-3 flex items-center justify-between">
                            <span className="text-sm text-gray-400">Residential Days</span>
                            <span className="text-sm font-bold text-green-400">{benEligibility.residential_days_remaining} remaining</span>
                          </div>
                        )}
                      </div>
                    </div>
                  )}

                  {/* Prior Auth & Contact */}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    {/* Prior Auth */}
                    <div className="bg-navy-800/40 rounded-xl p-4 border border-navy-600/30">
                      <div className="flex items-center gap-2 mb-2">
                        <AlertCircle className="w-4 h-4 text-amber-400" />
                        <span className="text-sm font-semibold text-gray-300">Prior Authorization</span>
                      </div>
                      <p className={`text-lg font-bold ${benEligibility.prior_auth_required ? 'text-amber-400' : 'text-green-400'}`}>
                        {benEligibility.prior_auth_required ? 'Required' : 'Not Required'}
                      </p>
                      {benEligibility.prior_auth_phone && (
                        <p className="text-xs text-gray-500 mt-1">Phone: {benEligibility.prior_auth_phone}</p>
                      )}
                    </div>

                    {/* Policy Info */}
                    <div className="bg-navy-800/40 rounded-xl p-4 border border-navy-600/30">
                      <div className="flex items-center gap-2 mb-2">
                        <FileText className="w-4 h-4 text-cyan-400" />
                        <span className="text-sm font-semibold text-gray-300">Policy Details</span>
                      </div>
                      <div className="space-y-1">
                        {benEligibility.member_id && (
                          <p className="text-xs text-gray-400">Member ID: <span className="text-gray-200">{benEligibility.member_id}</span></p>
                        )}
                        {benEligibility.group_number && (
                          <p className="text-xs text-gray-400">Group #: <span className="text-gray-200">{benEligibility.group_number}</span></p>
                        )}
                        {benEligibility.total_checks > 0 && (
                          <p className="text-xs text-gray-500 mt-2">{benEligibility.total_checks} verification{benEligibility.total_checks > 1 ? 's' : ''} on file</p>
                        )}
                      </div>
                    </div>
                  </div>

                  {/* Actions */}
                  <div className="flex items-center justify-between pt-2 border-t border-navy-700/50">
                    <p className="text-xs text-gray-500">
                      Data from B.E.N. (Benefits Eligibility Navigator) via Stedi
                    </p>
                    <div className="flex items-center gap-3">
                      <button
                        onClick={() => setShowVobModal(true)}
                        className="inline-flex items-center gap-1 px-3 py-1.5 bg-gradient-to-r from-green-500/20 to-emerald-500/20
                          border border-green-500/30 rounded-lg text-green-400 text-xs font-medium
                          hover:border-green-400/50 hover:shadow-lg hover:shadow-green-500/10 transition-all"
                      >
                        <RefreshCw className="w-3 h-3" />
                        Re-verify
                      </button>
                      <button
                        onClick={() => navigate('/ben')}
                        className="flex items-center gap-1 text-xs text-cyan-400 hover:text-cyan-300 transition-colors"
                      >
                        View in B.E.N. <ExternalLink className="w-3 h-3" />
                      </button>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="text-center py-8">
                  <Shield className="w-12 h-12 text-gray-600 mx-auto mb-3" />
                  <p className="text-gray-400 mb-2">No eligibility data available</p>
                  <p className="text-xs text-gray-500 mb-4">
                    {benEligibility?.patient_name
                      ? `Patient: ${benEligibility.patient_name} - No successful checks yet`
                      : 'Run a VOB check to verify insurance eligibility'}
                  </p>
                  <button
                    onClick={() => setShowVobModal(true)}
                    className="inline-flex items-center gap-2 px-4 py-2 bg-gradient-to-r from-green-500 to-emerald-500
                      hover:from-green-400 hover:to-emerald-400 text-white text-sm font-semibold
                      rounded-xl shadow-lg shadow-green-500/25 transition-all"
                  >
                    <Shield className="w-4 h-4" />
                    Run VOB Check
                  </button>
                </div>
              )}
            </CollapsibleSection>

            {/* Section 7: Financials */}
            <CollapsibleSection title="Financials" icon={<DollarSign className="w-5 h-5" />} accentColor="green">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="Deductible" value={lead.deductible} fieldKey="deductible" onSave={handleFieldSave} type="currency" />
                <EditableField label="Out of Pocket" value={lead.out_of_pocket_max} fieldKey="out_of_pocket_max" onSave={handleFieldSave} type="currency" />
                <EditableField label="Ded Met" value={lead.deductible_met} fieldKey="deductible_met" onSave={handleFieldSave} type="currency" />
                <EditableField label="OOP Met" value={lead.oop_met} fieldKey="oop_met" onSave={handleFieldSave} type="currency" />
                <EditableField label="Ded Remaining" value={lead.deductible_remaining} fieldKey="deductible_remaining" onSave={handleFieldSave} type="currency" />
                <EditableField label="OOP Remaining" value={lead.oop_remaining} fieldKey="oop_remaining" onSave={handleFieldSave} type="currency" />
                <EditableField label="Co-Insurance %" value={lead.coinsurance_percent} fieldKey="coinsurance_percent" onSave={handleFieldSave} type="number" />
                <EditableField label="Funds Collected" value={lead.funds_collected} fieldKey="funds_collected" onSave={handleFieldSave} type="currency" />
                <EditableField label="Co-Pay" value={lead.copay} fieldKey="copay" onSave={handleFieldSave} type="currency" />
                <EditableField label="Financial Notes" value={lead.financial_notes} fieldKey="financial_notes" onSave={handleFieldSave} type="textarea" />
              </div>
            </CollapsibleSection>

            {/* Section 8: Travel Information */}
            <CollapsibleSection title="Travel Information" icon={<Plane className="w-5 h-5" />} accentColor="blue">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="Pick-Up / Drop-Off" value={lead.travel_type} fieldKey="travel_type" onSave={handleFieldSave} type="select" options={[{ value: 'pick_up', label: 'Pick-Up' }, { value: 'drop_off', label: 'Drop-Off' }]} />
                <EditableField label="Airline / Flight" value={lead.airline_flight} fieldKey="airline_flight" onSave={handleFieldSave} />
                <EditableField label="Airport" value={lead.airport_location} fieldKey="airport_location" onSave={handleFieldSave} />
                <EditableField label="Flight Route" value={lead.flight_route} fieldKey="flight_route" onSave={handleFieldSave} />
                <EditableField label="Departure Date/Time" value={lead.departure_datetime} fieldKey="departure_datetime" onSave={handleFieldSave} type="datetime" />
                <EditableField label="Appearance" value={lead.appearance_description} fieldKey="appearance_description" onSave={handleFieldSave} type="textarea" />
                <EditableField label="Arrival Date/Time" value={lead.arrival_datetime} fieldKey="arrival_datetime" onSave={handleFieldSave} type="datetime" />
                <EditableField label="Travel Notes" value={lead.travel_notes} fieldKey="travel_notes" onSave={handleFieldSave} type="textarea" />
                <EditableField label="Flight Cost" value={lead.flight_cost} fieldKey="flight_cost" onSave={handleFieldSave} type="currency" />
              </div>
            </CollapsibleSection>

            {/* Section 9: Admit Alert */}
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

            {/* Section 10: Business Development */}
            <CollapsibleSection title="Business Development" icon={<Briefcase className="w-5 h-5" />} accentColor="purple">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="Reason for Refer Out" value={lead.reason_for_refer_out} fieldKey="reason_for_refer_out" onSave={handleFieldSave} type="textarea" />
                <EditableField label="Referred To" value={lead.referred_to} fieldKey="referred_to" onSave={handleFieldSave} />
                <EditableField label="Facility Buckets" value={lead.facility_buckets} fieldKey="facility_buckets" onSave={handleFieldSave} />
                <EditableField label="Did Pt Admit?" value={lead.did_pt_admit} fieldKey="did_pt_admit" onSave={handleFieldSave} type="checkbox" />
              </div>
            </CollapsibleSection>

            {/* Section 11: Marketing Data */}
            <CollapsibleSection title="Marketing Data" icon={<BarChart3 className="w-5 h-5" />} accentColor="cyan">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="Phone" value={lead.marketing_phone} fieldKey="marketing_phone" onSave={handleFieldSave} type="phone" />
                <EditableField label="GCLID" value={lead.gclid} fieldKey="gclid" onSave={handleFieldSave} disabled />
                <EditableField label="Conversion Time" value={lead.conversion_time} fieldKey="conversion_time" onSave={handleFieldSave} type="datetime" disabled />
                <EditableField label="GBRAID" value={lead.gbraid} fieldKey="gbraid" onSave={handleFieldSave} disabled />
                <EditableField label="utm_source" value={lead.utm_source} fieldKey="utm_source" onSave={handleFieldSave} />
                <EditableField label="WBRAID" value={lead.wbraid} fieldKey="wbraid" onSave={handleFieldSave} disabled />
                <EditableField label="utm_medium" value={lead.utm_medium} fieldKey="utm_medium" onSave={handleFieldSave} />
                <EditableField label="Missed Call" value={lead.missed_call} fieldKey="missed_call" onSave={handleFieldSave} type="checkbox" />
                <EditableField label="utm_campaign" value={lead.utm_campaign} fieldKey="utm_campaign" onSave={handleFieldSave} />
                <EditableField label="Last Missed Call" value={lead.last_missed_call_datetime} fieldKey="last_missed_call_datetime" onSave={handleFieldSave} type="datetime" />
                <EditableField label="campid" value={lead.campid} fieldKey="campid" onSave={handleFieldSave} />
                <EditableField label="Facebook Lead ID" value={lead.facebook_lead_id} fieldKey="facebook_lead_id" onSave={handleFieldSave} disabled />
                <EditableField label="adgid" value={lead.adgid} fieldKey="adgid" onSave={handleFieldSave} />
                <EditableField label="Facebook Click ID" value={lead.facebook_click_id} fieldKey="facebook_click_id" onSave={handleFieldSave} disabled />
                <EditableField label="utm_term" value={lead.utm_term} fieldKey="utm_term" onSave={handleFieldSave} />
                <EditableField label="Landing URL CTM" value={lead.landing_url_ctm} fieldKey="landing_url_ctm" onSave={handleFieldSave} type="url" />
                <EditableField label="utm_content" value={lead.utm_content} fieldKey="utm_content" onSave={handleFieldSave} />
                <EditableField label="Meta Chat URL" value={lead.meta_chat_url} fieldKey="meta_chat_url" onSave={handleFieldSave} type="url" />
              </div>
            </CollapsibleSection>

            {/* Section 12: System Information */}
            <CollapsibleSection title="System Information" icon={<Settings className="w-5 h-5" />} accentColor="blue" defaultOpen={false}>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="Created By" value={lead.created_by_user_id} fieldKey="created_by_user_id" onSave={handleFieldSave} type="number" disabled />
                <EditableField label="Last Modified By" value={lead.last_modified_by_user_id} fieldKey="last_modified_by_user_id" onSave={handleFieldSave} type="number" disabled />
                <EditableField label="Created At" value={lead.created_at} fieldKey="created_at" onSave={handleFieldSave} type="datetime" disabled />
                <EditableField label="Last Modified At" value={lead.last_modified_at} fieldKey="last_modified_at" onSave={handleFieldSave} type="datetime" disabled />
                <EditableField label="Company" value={lead.company} fieldKey="company" onSave={handleFieldSave} />
                <EditableField label="Ad Campaign" value={lead.ad_campaign_name} fieldKey="ad_campaign_name" onSave={handleFieldSave} />
                <EditableField label="Lead Record Type" value={lead.lead_record_type} fieldKey="lead_record_type" onSave={handleFieldSave} />
                <EditableField label="Ad Group" value={lead.ad_group_assignment} fieldKey="ad_group_assignment" onSave={handleFieldSave} />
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
          lead={lead}
          onSuccess={handleVobCheckSuccess}
        />
      )}
    </div>
  )
}

export default LeadDetailSalesforce
