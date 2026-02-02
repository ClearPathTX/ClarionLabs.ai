import { useState, useEffect } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { List, Mail, Copy, MoreHorizontal, CheckCircle, XCircle, Phone, Calendar, MapPin, User, ExternalLink, ChevronDown, Search, X, Save, ArrowLeft, TrendingUp, Activity, Zap, FileText, UserCheck, Edit3, PhoneCall } from 'lucide-react'
import { SalesforceStageBar, SALESFORCE_STAGES } from '../components/crm'
import { Button } from '../components/ui/Button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
import { ProfileButton } from '../components/ProfileButton'
import { crmApi } from '../services/crmApi'
import { formatNumber } from '../lib/utils'
import type { LeadDetail as LeadDetailType, CallRecord, LeadListItem, LeadUpdateRequest } from '../services/crmApi'

// Edit Lead Modal Component
interface EditLeadModalProps {
  isOpen: boolean
  onClose: () => void
  lead: LeadDetailType
  onSave: (data: LeadUpdateRequest) => Promise<void>
}

const EditLeadModal = ({ isOpen, onClose, lead, onSave }: EditLeadModalProps) => {
  const [status, setStatus] = useState(lead.status || '')
  const [vobVerified, setVobVerified] = useState(lead.vob_verified)
  const [admitted, setAdmitted] = useState(lead.admitted)
  const [rate, setRate] = useState(lead.rate?.toString() || '')
  const [notes, setNotes] = useState(lead.notes || '')
  const [isSaving, setIsSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const statusOptions = ['new', 'contacted', 'vob', 'qualified', 'admitted', 'lost']

  const handleSave = async () => {
    setIsSaving(true)
    setError(null)
    try {
      await onSave({
        status: status || undefined,
        vob_verified: vobVerified,
        admitted: admitted,
        rate: rate ? parseFloat(rate) : undefined,
        notes: notes || undefined,
      })
      onClose()
    } catch (err) {
      setError('Failed to update lead')
    } finally {
      setIsSaving(false)
    }
  }

  if (!isOpen) return null

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      {/* Backdrop */}
      <div className="absolute inset-0 bg-black/70 backdrop-blur-md" onClick={onClose} />

      {/* Modal */}
      <div className="relative bg-gradient-to-br from-navy-900 via-navy-800 to-navy-900 border-2 border-cyan-500/30 rounded-2xl shadow-2xl shadow-cyan-500/10 max-w-md w-full mx-4 overflow-hidden">
        {/* Gradient top border */}
        <div className="absolute top-0 left-0 right-0 h-1 bg-gradient-to-r from-cyan-500 via-blue-500 to-purple-500" />

        {/* Header */}
        <div className="flex items-center justify-between p-5 border-b border-navy-600/50">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-cyan-500/20 to-blue-500/20 border border-cyan-500/30 flex items-center justify-center">
              <Edit3 className="w-5 h-5 text-cyan-400" />
            </div>
            <h3 className="text-lg font-bold text-white">Edit Lead</h3>
          </div>
          <button onClick={onClose} className="p-2 hover:bg-navy-700/50 rounded-xl transition-colors border border-transparent hover:border-gray-600">
            <X className="w-5 h-5 text-gray-400" />
          </button>
        </div>

        {/* Body */}
        <div className="p-4 space-y-4">
          {error && (
            <div className="p-3 bg-red-500/20 border border-red-500/50 rounded-lg text-red-400 text-sm">
              {error}
            </div>
          )}

          {/* Status */}
          <div>
            <label className="block text-xs text-gray-400 uppercase tracking-wider mb-2">Status</label>
            <Select value={status || '__none__'} onValueChange={(val: string) => setStatus(val === '__none__' ? '' : val)}>
              <SelectTrigger className="w-full px-3 py-2 bg-navy-800 border border-navy-500/50 text-white rounded-lg focus:ring-2 focus:ring-cyan-500/50 focus:border-cyan-500">
                <SelectValue placeholder="Select status..." />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="__none__">Select status...</SelectItem>
                {statusOptions.map((opt) => (
                  <SelectItem key={opt} value={opt}>
                    {opt.charAt(0).toUpperCase() + opt.slice(1)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          {/* VOB Verified */}
          <div>
            <label className="block text-xs text-gray-400 uppercase tracking-wider mb-2">VOB Verified</label>
            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => setVobVerified(true)}
                className={`flex-1 py-2 px-4 rounded-lg border transition-colors ${
                  vobVerified
                    ? 'bg-green-500/20 border-green-500 text-green-400'
                    : 'bg-navy-800 border-navy-500/50 text-gray-400 hover:border-gray-400'
                }`}
              >
                <CheckCircle className="w-4 h-4 inline mr-2" />
                Verified
              </button>
              <button
                type="button"
                onClick={() => setVobVerified(false)}
                className={`flex-1 py-2 px-4 rounded-lg border transition-colors ${
                  !vobVerified
                    ? 'bg-gray-500/20 border-gray-500 text-gray-300'
                    : 'bg-navy-800 border-navy-500/50 text-gray-400 hover:border-gray-400'
                }`}
              >
                <XCircle className="w-4 h-4 inline mr-2" />
                Not Verified
              </button>
            </div>
          </div>

          {/* Admitted */}
          <div>
            <label className="block text-xs text-gray-400 uppercase tracking-wider mb-2">Admitted</label>
            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => setAdmitted(true)}
                className={`flex-1 py-2 px-4 rounded-lg border transition-colors ${
                  admitted
                    ? 'bg-green-500/20 border-green-500 text-green-400'
                    : 'bg-navy-800 border-navy-500/50 text-gray-400 hover:border-gray-400'
                }`}
              >
                <CheckCircle className="w-4 h-4 inline mr-2" />
                Admitted
              </button>
              <button
                type="button"
                onClick={() => setAdmitted(false)}
                className={`flex-1 py-2 px-4 rounded-lg border transition-colors ${
                  !admitted
                    ? 'bg-gray-500/20 border-gray-500 text-gray-300'
                    : 'bg-navy-800 border-navy-500/50 text-gray-400 hover:border-gray-400'
                }`}
              >
                <XCircle className="w-4 h-4 inline mr-2" />
                Not Admitted
              </button>
            </div>
          </div>

          {/* Rate */}
          <div>
            <label className="block text-xs text-gray-400 uppercase tracking-wider mb-2">Rate ($/day)</label>
            <div className="relative">
              <span className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400">$</span>
              <input
                type="number"
                value={rate}
                onChange={(e) => setRate(e.target.value)}
                placeholder="0.00"
                className="w-full pl-7 pr-3 py-2 bg-navy-800 border border-navy-500/50 text-white rounded-lg focus:ring-2 focus:ring-cyan-500/50 focus:border-cyan-500"
              />
            </div>
          </div>

          {/* Notes */}
          <div>
            <label className="block text-xs text-gray-400 uppercase tracking-wider mb-2">Notes</label>
            <textarea
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Add notes about this lead..."
              rows={4}
              className="w-full px-3 py-2 bg-navy-800 border border-navy-500/50 text-white rounded-lg focus:ring-2 focus:ring-cyan-500/50 focus:border-cyan-500 resize-none"
            />
          </div>
        </div>

        {/* Footer */}
        <div className="flex justify-end gap-3 p-5 border-t border-navy-600/50 bg-navy-900/50">
          <button
            onClick={onClose}
            disabled={isSaving}
            className="px-5 py-2.5 bg-navy-700/50 hover:bg-navy-600/50 text-white text-sm font-medium rounded-xl transition-all border border-navy-500/50 hover:border-gray-500 disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            onClick={handleSave}
            disabled={isSaving}
            className="px-5 py-2.5 bg-gradient-to-r from-cyan-600 to-blue-600 hover:from-cyan-500 hover:to-blue-500 text-white text-sm font-bold rounded-xl transition-all shadow-lg shadow-cyan-500/25 hover:shadow-cyan-500/40 disabled:opacity-50 flex items-center gap-2"
          >
            {isSaving ? (
              <>
                <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-white"></div>
                Saving...
              </>
            ) : (
              <>
                <Save className="w-4 h-4" />
                Save Changes
              </>
            )}
          </button>
        </div>
      </div>
    </div>
  )
}

// CallCard component with expandable transcript and full details
const CallCard = ({ call }: { call: CallRecord }) => {
  const [isExpanded, setIsExpanded] = useState(false)

  const formatPhone = (phone: string | null) => {
    if (!phone) return null
    const digits = phone.replace(/\D/g, '')
    if (digits.length === 10) {
      return `(${digits.slice(0, 3)}) ${digits.slice(3, 6)}-${digits.slice(6)}`
    }
    if (digits.length === 11 && digits[0] === '1') {
      return `+1 (${digits.slice(1, 4)}) ${digits.slice(4, 7)}-${digits.slice(7)}`
    }
    return phone
  }

  const isAnswered = call.call_duration_seconds && call.call_duration_seconds > 60
  const hasGoodDuration = call.call_duration_seconds && call.call_duration_seconds > 0

  return (
    <div className={`
      rounded-xl p-5 transition-all border-2 relative overflow-hidden
      ${isAnswered
        ? 'bg-gradient-to-br from-green-500/10 via-emerald-500/5 to-cyan-500/10 border-green-500/30 hover:border-green-400/50 shadow-lg shadow-green-500/10'
        : 'bg-gradient-to-br from-navy-800/80 to-navy-700/50 border-navy-500/30 hover:border-cyan-500/30'
      }
    `}>
      {/* Answered indicator */}
      {isAnswered && (
        <div className="absolute top-0 right-0 px-3 py-1 bg-green-500/20 border-l border-b border-green-500/30 rounded-bl-xl">
          <span className="text-xs font-bold text-green-400 flex items-center gap-1">
            <CheckCircle className="w-3 h-3" />
            CONNECTED
          </span>
        </div>
      )}

      {/* Header Row */}
      <div className="flex items-start justify-between mb-4">
        <div className="flex items-center gap-4">
          <div className={`w-12 h-12 rounded-xl flex items-center justify-center ${
            isAnswered
              ? 'bg-gradient-to-br from-green-500/30 to-emerald-500/30 border border-green-500/50'
              : hasGoodDuration
              ? 'bg-gradient-to-br from-cyan-500/20 to-blue-500/20 border border-cyan-500/30'
              : 'bg-navy-700/50 border border-navy-500/50'
          }`}>
            <PhoneCall className={`w-6 h-6 ${isAnswered ? 'text-green-400' : hasGoodDuration ? 'text-cyan-400' : 'text-gray-400'}`} />
          </div>
          <div>
            <div className="flex items-center gap-2 mb-1">
              <span className={`px-2.5 py-1 text-xs font-bold rounded-lg ${
                call.call_outcome === 'answered' || call.call_outcome === 'connected'
                  ? 'bg-green-500/20 text-green-400 border border-green-500/30'
                  : call.call_outcome === 'voicemail'
                  ? 'bg-yellow-500/20 text-yellow-400 border border-yellow-500/30'
                  : call.call_outcome === 'no_answer'
                  ? 'bg-orange-500/20 text-orange-400 border border-orange-500/30'
                  : 'bg-gray-500/20 text-gray-400 border border-gray-500/30'
              }`}>
                {(call.call_outcome || 'Unknown').toUpperCase().replace('_', ' ')}
              </span>
              {call.call_duration_seconds !== null && call.call_duration_seconds > 0 && (
                <span className="text-sm font-mono font-bold text-white bg-navy-700/50 px-2 py-0.5 rounded">
                  {Math.floor(call.call_duration_seconds / 60)}:{(call.call_duration_seconds % 60).toString().padStart(2, '0')}
                </span>
              )}
            </div>
            {call.caller_phone && (
              <a
                href={`tel:${call.caller_phone}`}
                className="text-lg font-semibold text-cyan-400 hover:text-cyan-300 flex items-center gap-2 transition-colors"
                onClick={(e) => e.stopPropagation()}
              >
                <Phone className="w-4 h-4" />
                {formatPhone(call.caller_phone)}
              </a>
            )}
          </div>
        </div>
        <div className="text-right">
          <p className="text-xs text-gray-500 uppercase tracking-wider mb-1">Call Time</p>
          <p className="text-sm font-medium text-white">
            {call.call_datetime ? new Date(call.call_datetime).toLocaleDateString() : '-'}
          </p>
          <p className="text-xs text-gray-400">
            {call.call_datetime ? new Date(call.call_datetime).toLocaleTimeString() : ''}
          </p>
        </div>
      </div>

      {/* Demographics Grid */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4">
        <div className="bg-navy-800/50 rounded-lg p-3 border border-navy-600/30">
          <div className="flex items-center gap-2 mb-1">
            <MapPin className="w-3.5 h-3.5 text-purple-400" />
            <span className="text-xs text-gray-500 uppercase">Location</span>
          </div>
          <p className="text-sm font-medium text-white truncate">
            {[call.city, call.state].filter(Boolean).join(', ') || '-'}
          </p>
          {call.zip_code && <p className="text-xs text-gray-400">{call.zip_code}</p>}
        </div>
        <div className="bg-navy-800/50 rounded-lg p-3 border border-navy-600/30">
          <div className="flex items-center gap-2 mb-1">
            <User className="w-3.5 h-3.5 text-blue-400" />
            <span className="text-xs text-gray-500 uppercase">Age</span>
          </div>
          <p className="text-sm font-medium text-white">{call.caller_age || '-'}</p>
        </div>
        <div className="bg-navy-800/50 rounded-lg p-3 border border-navy-600/30">
          <div className="flex items-center gap-2 mb-1">
            <User className="w-3.5 h-3.5 text-pink-400" />
            <span className="text-xs text-gray-500 uppercase">Gender</span>
          </div>
          <p className="text-sm font-medium text-white">{call.caller_gender || '-'}</p>
        </div>
        {call.keyword && (
          <div className="bg-gradient-to-br from-cyan-500/10 to-blue-500/10 rounded-lg p-3 border border-cyan-500/30">
            <div className="flex items-center gap-2 mb-1">
              <Search className="w-3.5 h-3.5 text-cyan-400" />
              <span className="text-xs text-cyan-400 uppercase font-medium">Keyword</span>
            </div>
            <p className="text-sm font-bold text-cyan-300 truncate">{call.keyword}</p>
          </div>
        )}
      </div>

      {/* Landing Page */}
      {call.landing_page_url && (
        <div className="bg-navy-800/30 rounded-lg p-3 border border-navy-600/30 mb-4">
          <div className="flex items-center gap-2 mb-1">
            <ExternalLink className="w-3.5 h-3.5 text-blue-400" />
            <span className="text-xs text-gray-500 uppercase">Landing Page</span>
          </div>
          <a
            href={call.landing_page_url}
            target="_blank"
            rel="noopener noreferrer"
            className="text-sm text-blue-400 hover:text-blue-300 transition-colors truncate block"
            onClick={(e) => e.stopPropagation()}
          >
            {call.landing_page_url}
          </a>
        </div>
      )}

      {/* Transcript Section */}
      {call.transcript && (
        <div className="border-t border-navy-600/30 pt-4 mt-2">
          <button
            onClick={() => setIsExpanded(!isExpanded)}
            className="flex items-center gap-2 text-sm font-medium text-gray-300 hover:text-white mb-3 w-full transition-colors"
          >
            <div className={`p-1 rounded transition-transform ${isExpanded ? 'rotate-180' : ''}`}>
              <ChevronDown className="w-4 h-4" />
            </div>
            <span>Call Transcript</span>
            <span className="text-xs text-gray-500 bg-navy-700/50 px-2 py-0.5 rounded-full">
              {call.transcript.length} chars
            </span>
          </button>
          <div className={`text-sm text-gray-300 bg-navy-900/70 rounded-xl p-4 border border-navy-600/30 leading-relaxed ${isExpanded ? 'max-h-96 overflow-y-auto' : 'line-clamp-3'}`}>
            {call.transcript}
          </div>
          {!isExpanded && call.transcript.length > 200 && (
            <button
              onClick={() => setIsExpanded(true)}
              className="text-sm text-cyan-400 hover:text-cyan-300 mt-3 font-medium flex items-center gap-1 transition-colors"
            >
              <ChevronDown className="w-4 h-4" />
              Show full transcript
            </button>
          )}
        </div>
      )}
    </div>
  )
}

export const LeadDetail = () => {
  const navigate = useNavigate()
  const { leadId } = useParams<{ leadId: string }>()
  const [lead, setLead] = useState<LeadDetailType | null>(null)
  const [calls, setCalls] = useState<CallRecord[]>([])
  const [relatedLeads, setRelatedLeads] = useState<LeadListItem[]>([])
  const [activeTab, setActiveTab] = useState<'details' | 'related' | 'campaign' | 'vob'>('details')
  const [isLoading, setIsLoading] = useState(false)
  const [isEditModalOpen, setIsEditModalOpen] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (leadId) {
      loadLeadDetails()
    }
  }, [leadId])

  useEffect(() => {
    if (lead?.campaign_id && activeTab === 'related') {
      loadRelatedLeads()
    }
  }, [lead?.campaign_id, activeTab])

  const loadLeadDetails = async () => {
    if (!leadId) return

    setIsLoading(true)
    setError(null)

    try {
      const [leadData, callsData] = await Promise.all([
        crmApi.getLeadById(parseInt(leadId)),
        crmApi.getLeadCalls(parseInt(leadId))
      ])

      setLead(leadData)
      setCalls(callsData)
    } catch (err) {
      console.error('Error loading lead details:', err)
      setError('Failed to load lead details')
    } finally {
      setIsLoading(false)
    }
  }

  const loadRelatedLeads = async () => {
    if (!lead?.campaign_id) return

    try {
      const response = await crmApi.getLeads({
        campaign_id: lead.campaign_id,
        page_size: 10,
        page: 1
      })

      // Filter out the current lead
      const filtered = response.leads.filter(l => l.id !== lead.id)
      setRelatedLeads(filtered)
    } catch (err) {
      console.error('Error loading related leads:', err)
    }
  }

  const getVOBStatusBadge = (verified: boolean) => {
    return verified ? (
      <Badge variant="success" className="flex items-center gap-1">
        <CheckCircle className="w-3 h-3" />
        Verified
      </Badge>
    ) : (
      <Badge variant="default" className="flex items-center gap-1">
        <XCircle className="w-3 h-3" />
        Not Verified
      </Badge>
    )
  }

  const getAdmissionStatusBadge = (admitted: boolean) => {
    return admitted ? (
      <Badge variant="success" className="flex items-center gap-1">
        <CheckCircle className="w-3 h-3" />
        Admitted
      </Badge>
    ) : (
      <Badge variant="default" className="flex items-center gap-1">
        <XCircle className="w-3 h-3" />
        Not Admitted
      </Badge>
    )
  }

  const handleSaveEdit = async (data: LeadUpdateRequest) => {
    if (!leadId) return
    const updatedLead = await crmApi.updateLeadStatus(parseInt(leadId), data)
    setLead(updatedLead)
  }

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
    }
    return statusToStage[lead.status || 'new'] || 'open'
  }

  // Handle stage change from SalesforceStageBar
  const handleStageChange = async (newStage: string) => {
    if (!leadId) return

    const stageToStatus: Record<string, { status: string; vob_verified?: boolean; admitted?: boolean }> = {
      'open': { status: 'new', vob_verified: false, admitted: false },
      'pending_vob': { status: 'contacted', vob_verified: false, admitted: false },
      'viable_vob_unresponsive': { status: 'vob', vob_verified: true, admitted: false },
      'viable_vob_responsive': { status: 'vob', vob_verified: true, admitted: false },
      'pitched': { status: 'qualified', vob_verified: true, admitted: false },
      'pending_admit': { status: 'pending_admit', vob_verified: true, admitted: false },
      'admitted': { status: 'admitted', vob_verified: true, admitted: true },
    }

    const updates = stageToStatus[newStage]
    if (updates) {
      const updatedLead = await crmApi.updateLeadStatus(parseInt(leadId), updates)
      setLead(updatedLead)
    }
  }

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

  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-900 via-navy-800 to-navy-900">
      {/* Header */}
      <header className="bg-navy-900/80 border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-40 backdrop-blur-xl">
        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-4">
            {/* Logo - links to home */}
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
              <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center">
                <UserCheck className="w-5 h-5 text-white" />
              </div>
              <div>
                <h1 className="text-xl font-bold text-white">Lead Details</h1>
                <p className="text-xs text-gray-400 font-mono">{lead.lead_id}</p>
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
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={() => navigate('/crm')}
              className="flex items-center gap-2 px-3 py-2 bg-navy-700/50 hover:bg-navy-600/50 text-gray-300 rounded-lg transition-colors border border-navy-600/50"
            >
              <List className="w-4 h-4" />
              <span className="text-sm font-medium">Back to Leads</span>
            </button>
            <ProfileButton />
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-6 py-6">
        {/* Action Buttons */}
        <div className="flex items-center gap-3 mb-6">
          <button
            onClick={() => setIsEditModalOpen(true)}
            className="flex items-center gap-2 px-4 py-2.5 bg-gradient-to-r from-cyan-600 to-blue-600 hover:from-cyan-500 hover:to-blue-500 text-white font-bold rounded-xl transition-all shadow-lg shadow-cyan-500/25 hover:shadow-cyan-500/40"
          >
            <Edit3 className="w-4 h-4" />
            Edit Lead
          </button>
          <button className="flex items-center gap-2 px-4 py-2.5 bg-navy-700/50 hover:bg-navy-600/50 text-gray-300 rounded-xl transition-colors border border-navy-600/50 hover:border-cyan-500/30">
            <Mail className="w-4 h-4" />
            Email
          </button>
          <button className="flex items-center gap-2 px-4 py-2.5 bg-navy-700/50 hover:bg-navy-600/50 text-gray-300 rounded-xl transition-colors border border-navy-600/50 hover:border-cyan-500/30">
            <Copy className="w-4 h-4" />
            Clone
          </button>
          <button className="p-2.5 bg-navy-700/50 hover:bg-navy-600/50 text-gray-300 rounded-xl transition-colors border border-navy-600/50">
            <MoreHorizontal className="w-4 h-4" />
          </button>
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

        {/* Highlight Panel - KPI Cards */}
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
            {lead.vob_verified_at && (
              <p className="text-xs text-gray-500 mt-1">{new Date(lead.vob_verified_at).toLocaleDateString()}</p>
            )}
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
            {lead.admitted_at && (
              <p className="text-xs text-gray-500 mt-1">{new Date(lead.admitted_at).toLocaleDateString()}</p>
            )}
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
              {lead.rate ? `$${formatNumber(lead.rate)}` : '-'}
            </p>
            {lead.rate && <p className="text-xs text-gray-500 mt-1">per day</p>}
          </div>

          {/* Total Calls */}
          <div className="p-5 rounded-2xl border-2 bg-gradient-to-br from-cyan-500/20 via-blue-500/10 to-purple-500/10 border-cyan-500/30 shadow-lg shadow-cyan-500/10">
            <div className="flex items-center gap-2 mb-3">
              <div className="w-8 h-8 rounded-lg bg-cyan-500/30 flex items-center justify-center">
                <Activity className="w-4 h-4 text-cyan-400" />
              </div>
              <span className="text-xs text-gray-400 uppercase tracking-wider font-medium">Total Calls</span>
            </div>
            <p className="text-2xl font-bold text-cyan-400">{calls.length}</p>
            <p className="text-xs text-gray-500 mt-1">interactions</p>
          </div>
        </div>

        {/* Tabs */}
        <div className="bg-navy-900/60 border-b border-navy-700/50 rounded-t-xl mb-6">
          <div className="flex gap-1 px-2">
            {[
              { id: 'details' as const, label: 'Details', icon: FileText, color: 'cyan' },
              { id: 'related' as const, label: 'Related', icon: List, color: 'blue' },
              { id: 'campaign' as const, label: 'Campaign', icon: Zap, color: 'purple' },
              { id: 'vob' as const, label: 'VOB', icon: CheckCircle, color: 'green' },
            ].map((tab) => {
              const Icon = tab.icon
              const isActive = activeTab === tab.id
              const colorMap: Record<string, string> = {
                cyan: 'text-cyan-400',
                blue: 'text-blue-400',
                purple: 'text-purple-400',
                green: 'text-green-400',
              }
              const gradientMap: Record<string, string> = {
                cyan: 'from-cyan-500 to-blue-500',
                blue: 'from-blue-500 to-indigo-500',
                purple: 'from-purple-500 to-pink-500',
                green: 'from-green-500 to-emerald-500',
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

        {/* Tab Content */}
        {activeTab === 'details' && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Lead Information */}
            <Card>
              <CardHeader>
                <CardTitle className="text-lg">Lead Information</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="space-y-4">
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">Lead ID</label>
                    <p className="text-sm text-white font-medium">{lead.lead_id}</p>
                  </div>
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">GCLID</label>
                    <p className="text-sm text-white">{lead.gclid || '-'}</p>
                  </div>
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">Campaign</label>
                    <p className="text-sm text-white">{lead.campaign_name || '-'}</p>
                  </div>
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">Ad Group</label>
                    <p className="text-sm text-white">{lead.ad_group_name || '-'}</p>
                  </div>
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">Status</label>
                    <Badge variant="default">{lead.status || 'Unknown'}</Badge>
                  </div>
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">Lead Source</label>
                    <p className="text-sm text-white">{lead.lead_source || '-'}</p>
                  </div>
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">Created</label>
                    <p className="text-sm text-white flex items-center gap-2">
                      <Calendar className="w-4 h-4 text-gray-400" />
                      {lead.lead_created_at ? new Date(lead.lead_created_at).toLocaleString() : '-'}
                    </p>
                  </div>
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">Last Contacted</label>
                    <p className="text-sm text-white flex items-center gap-2">
                      <Calendar className="w-4 h-4 text-gray-400" />
                      {lead.last_contacted_at ? new Date(lead.last_contacted_at).toLocaleString() : '-'}
                    </p>
                  </div>
                </div>
              </CardContent>
            </Card>

            {/* VOB & Admission Details */}
            <Card>
              <CardHeader>
                <CardTitle className="text-lg">VOB & Admission Details</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="space-y-4">
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">VOB Verified</label>
                    <div>{getVOBStatusBadge(lead.vob_verified)}</div>
                  </div>
                  {lead.vob_verified_at && (
                    <div>
                      <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">VOB Verified Date</label>
                      <p className="text-sm text-white">{new Date(lead.vob_verified_at).toLocaleString()}</p>
                    </div>
                  )}
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">Admitted</label>
                    <div>{getAdmissionStatusBadge(lead.admitted)}</div>
                  </div>
                  {lead.admitted_at && (
                    <div>
                      <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">Admitted Date</label>
                      <p className="text-sm text-white">{new Date(lead.admitted_at).toLocaleString()}</p>
                    </div>
                  )}
                  {lead.admission_date && (
                    <div>
                      <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">Admission Date</label>
                      <p className="text-sm text-white">{new Date(lead.admission_date).toLocaleDateString()}</p>
                    </div>
                  )}
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">Rate</label>
                    <p className="text-2xl font-bold text-green-400">
                      {lead.rate ? `$${formatNumber(lead.rate)}` : '-'}
                    </p>
                  </div>
                  {lead.notes && (
                    <div>
                      <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">Notes</label>
                      <p className="text-sm text-white bg-navy-800/50 p-3 rounded-lg border border-navy-500/30">
                        {lead.notes}
                      </p>
                    </div>
                  )}
                </div>
              </CardContent>
            </Card>

            {/* Activity Timeline */}
            <Card className="lg:col-span-2">
              <CardHeader>
                <CardTitle className="text-lg flex items-center gap-2">
                  <Phone className="w-5 h-5" />
                  Call History ({calls.length})
                </CardTitle>
              </CardHeader>
              <CardContent>
                {calls.length > 0 ? (
                  <div className="space-y-4">
                    {calls.map((call) => (
                      <CallCard key={call.call_id} call={call} />
                    ))}
                  </div>
                ) : (
                  <p className="text-center text-gray-400 py-8">No call history available</p>
                )}
              </CardContent>
            </Card>
          </div>
        )}

        {activeTab === 'related' && (
          <Card>
            <CardHeader>
              <CardTitle className="text-lg">Related Leads from Same Campaign</CardTitle>
              <p className="text-sm text-gray-400 mt-1">
                Other leads from <span className="text-cyan-400 font-medium">{lead.campaign_name}</span>
              </p>
            </CardHeader>
            <CardContent>
              {relatedLeads.length > 0 ? (
                <div className="space-y-3">
                  {relatedLeads.map((relatedLead) => (
                    <div
                      key={relatedLead.id}
                      className="bg-navy-800/50 border border-navy-500/30 rounded-lg p-4 hover:bg-navy-800/70 transition-colors cursor-pointer"
                      onClick={() => navigate(`/lead/${relatedLead.id}`)}
                    >
                      <div className="flex items-start justify-between mb-3">
                        <div className="flex-1">
                          <div className="flex items-center gap-2 mb-1">
                            <p className="text-sm font-medium text-white">{relatedLead.lead_id}</p>
                            <Badge variant="default" className="text-xs">
                              {relatedLead.status || 'Unknown'}
                            </Badge>
                          </div>
                          <p className="text-xs text-gray-400">{relatedLead.ad_group_name || 'No ad group'}</p>
                        </div>
                        <div className="flex items-center gap-2">
                          {relatedLead.vob_verified && (
                            <Badge variant="success" className="flex items-center gap-1 text-xs">
                              <CheckCircle className="w-3 h-3" />
                              VOB
                            </Badge>
                          )}
                          {relatedLead.admitted && (
                            <Badge variant="success" className="flex items-center gap-1 text-xs">
                              <CheckCircle className="w-3 h-3" />
                              Admitted
                            </Badge>
                          )}
                        </div>
                      </div>
                      <div className="grid grid-cols-3 gap-4 text-xs">
                        <div>
                          <span className="text-gray-400">Source:</span>{' '}
                          <span className="text-gray-300">{relatedLead.lead_source || '-'}</span>
                        </div>
                        <div>
                          <span className="text-gray-400">Created:</span>{' '}
                          <span className="text-gray-300">
                            {relatedLead.lead_created_at
                              ? new Date(relatedLead.lead_created_at).toLocaleDateString()
                              : '-'}
                          </span>
                        </div>
                        <div>
                          <span className="text-gray-400">Last Contact:</span>{' '}
                          <span className="text-gray-300">
                            {relatedLead.last_contacted_at
                              ? new Date(relatedLead.last_contacted_at).toLocaleDateString()
                              : '-'}
                          </span>
                        </div>
                      </div>
                    </div>
                  ))}
                  <div className="pt-3 border-t border-navy-500/30">
                    <Button
                      variant="secondary"
                      size="sm"
                      className="w-full"
                      onClick={() => navigate(`/crm?campaign_id=${lead.campaign_id}`)}
                    >
                      View All Leads from This Campaign
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="py-12 text-center">
                  <p className="text-gray-400 mb-2">No other leads found in this campaign</p>
                  <p className="text-xs text-gray-500">This is the only lead from {lead.campaign_name}</p>
                </div>
              )}
            </CardContent>
          </Card>
        )}

        {activeTab === 'campaign' && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Campaign Information */}
            <Card>
              <CardHeader>
                <CardTitle className="text-lg">Campaign Details</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="space-y-4">
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">Campaign Name</label>
                    <p className="text-sm text-white font-medium">{lead.campaign_name || '-'}</p>
                  </div>
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">Campaign ID</label>
                    <p className="text-sm text-white">{lead.campaign_id || '-'}</p>
                  </div>
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">Ad Group Name</label>
                    <p className="text-sm text-white">{lead.ad_group_name || '-'}</p>
                  </div>
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">Ad Group ID</label>
                    <p className="text-sm text-white">{lead.ad_group_id || '-'}</p>
                  </div>
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">GCLID</label>
                    <p className="text-sm text-white font-mono text-xs break-all">{lead.gclid || '-'}</p>
                  </div>
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">Lead Source</label>
                    <Badge variant="default">{lead.lead_source || 'Unknown'}</Badge>
                  </div>
                </div>
              </CardContent>
            </Card>

            {/* Campaign Performance Context */}
            <Card>
              <CardHeader>
                <CardTitle className="text-lg">Campaign Context</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="space-y-4">
                  <div className="bg-navy-800/50 border border-navy-500/30 rounded-lg p-4">
                    <p className="text-xs text-gray-400 uppercase tracking-wider mb-2">This Lead's Journey</p>
                    <div className="space-y-2 text-sm">
                      <div className="flex items-center justify-between">
                        <span className="text-gray-300">Source:</span>
                        <span className="text-white font-medium">{lead.lead_source || 'Unknown'}</span>
                      </div>
                      <div className="flex items-center justify-between">
                        <span className="text-gray-300">Campaign:</span>
                        <span className="text-white font-medium">{lead.campaign_name || 'N/A'}</span>
                      </div>
                      <div className="flex items-center justify-between">
                        <span className="text-gray-300">Ad Group:</span>
                        <span className="text-white font-medium">{lead.ad_group_name || 'N/A'}</span>
                      </div>
                      <div className="flex items-center justify-between">
                        <span className="text-gray-300">Status:</span>
                        <Badge variant="default">{lead.status || 'Unknown'}</Badge>
                      </div>
                    </div>
                  </div>

                  <div className="bg-blue-900/20 border border-blue-500/30 rounded-lg p-4">
                    <p className="text-xs text-blue-400 uppercase tracking-wider mb-2">Campaign Tracking</p>
                    <p className="text-xs text-gray-300">
                      This lead was generated from the <span className="text-white font-medium">{lead.campaign_name || 'campaign'}</span> campaign
                      {lead.lead_created_at && (
                        <> on <span className="text-white font-medium">{new Date(lead.lead_created_at).toLocaleDateString()}</span></>
                      )}.
                    </p>
                  </div>

                  {lead.campaign_id && (
                    <Button
                      variant="secondary"
                      size="sm"
                      className="w-full"
                      onClick={() => navigate('/crm-dashboard')}
                    >
                      View Full Campaign Analytics
                    </Button>
                  )}
                </div>
              </CardContent>
            </Card>
          </div>
        )}

        {activeTab === 'vob' && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* VOB Verification Status */}
            <Card>
              <CardHeader>
                <CardTitle className="text-lg">Verification Status</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="space-y-6">
                  {/* VOB Status */}
                  <div className="bg-gradient-to-r from-blue-900/20 to-cyan-900/20 border border-blue-500/30 rounded-lg p-6 text-center">
                    <p className="text-xs text-gray-400 uppercase tracking-wider mb-3">VOB Verification</p>
                    <div className="flex justify-center mb-3">
                      {lead.vob_verified ? (
                        <div className="w-16 h-16 rounded-full bg-green-500/20 border-2 border-green-500 flex items-center justify-center">
                          <CheckCircle className="w-8 h-8 text-green-400" />
                        </div>
                      ) : (
                        <div className="w-16 h-16 rounded-full bg-gray-500/20 border-2 border-gray-500 flex items-center justify-center">
                          <XCircle className="w-8 h-8 text-gray-400" />
                        </div>
                      )}
                    </div>
                    <p className="text-2xl font-bold text-white mb-1">
                      {lead.vob_verified ? 'Verified' : 'Not Verified'}
                    </p>
                    {lead.vob_verified_at && (
                      <p className="text-xs text-gray-400">
                        Verified on {new Date(lead.vob_verified_at).toLocaleDateString()} at{' '}
                        {new Date(lead.vob_verified_at).toLocaleTimeString()}
                      </p>
                    )}
                  </div>

                  {/* Admission Status */}
                  <div className="bg-gradient-to-r from-purple-900/20 to-blue-900/20 border border-purple-500/30 rounded-lg p-6 text-center">
                    <p className="text-xs text-gray-400 uppercase tracking-wider mb-3">Admission Status</p>
                    <div className="flex justify-center mb-3">
                      {lead.admitted ? (
                        <div className="w-16 h-16 rounded-full bg-green-500/20 border-2 border-green-500 flex items-center justify-center">
                          <CheckCircle className="w-8 h-8 text-green-400" />
                        </div>
                      ) : (
                        <div className="w-16 h-16 rounded-full bg-gray-500/20 border-2 border-gray-500 flex items-center justify-center">
                          <XCircle className="w-8 h-8 text-gray-400" />
                        </div>
                      )}
                    </div>
                    <p className="text-2xl font-bold text-white mb-1">
                      {lead.admitted ? 'Admitted' : 'Not Admitted'}
                    </p>
                    {lead.admitted_at && (
                      <p className="text-xs text-gray-400">
                        Admitted on {new Date(lead.admitted_at).toLocaleDateString()} at{' '}
                        {new Date(lead.admitted_at).toLocaleTimeString()}
                      </p>
                    )}
                    {lead.admission_date && !lead.admitted_at && (
                      <p className="text-xs text-gray-400">
                        Admission date: {new Date(lead.admission_date).toLocaleDateString()}
                      </p>
                    )}
                  </div>
                </div>
              </CardContent>
            </Card>

            {/* VOB Details */}
            <Card>
              <CardHeader>
                <CardTitle className="text-lg">Verification Details</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="space-y-4">
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wider block mb-1">Rate</label>
                    <p className="text-3xl font-bold text-green-400">
                      {lead.rate ? `$${formatNumber(lead.rate)}` : '-'}
                    </p>
                    {lead.rate && (
                      <p className="text-xs text-gray-400 mt-1">Per day rate</p>
                    )}
                  </div>

                  <div className="border-t border-navy-500/30 pt-4">
                    <label className="text-xs text-gray-400 uppercase tracking-wider block mb-3">Timeline</label>
                    <div className="space-y-3">
                      {lead.lead_created_at && (
                        <div className="flex items-start gap-3">
                          <div className="w-2 h-2 rounded-full bg-blue-400 mt-1.5"></div>
                          <div className="flex-1">
                            <p className="text-sm text-white font-medium">Lead Created</p>
                            <p className="text-xs text-gray-400">
                              {new Date(lead.lead_created_at).toLocaleDateString()} at{' '}
                              {new Date(lead.lead_created_at).toLocaleTimeString()}
                            </p>
                          </div>
                        </div>
                      )}
                      {lead.last_contacted_at && (
                        <div className="flex items-start gap-3">
                          <div className="w-2 h-2 rounded-full bg-cyan-400 mt-1.5"></div>
                          <div className="flex-1">
                            <p className="text-sm text-white font-medium">Last Contacted</p>
                            <p className="text-xs text-gray-400">
                              {new Date(lead.last_contacted_at).toLocaleDateString()} at{' '}
                              {new Date(lead.last_contacted_at).toLocaleTimeString()}
                            </p>
                          </div>
                        </div>
                      )}
                      {lead.vob_verified_at && (
                        <div className="flex items-start gap-3">
                          <div className="w-2 h-2 rounded-full bg-green-400 mt-1.5"></div>
                          <div className="flex-1">
                            <p className="text-sm text-white font-medium">VOB Verified</p>
                            <p className="text-xs text-gray-400">
                              {new Date(lead.vob_verified_at).toLocaleDateString()} at{' '}
                              {new Date(lead.vob_verified_at).toLocaleTimeString()}
                            </p>
                          </div>
                        </div>
                      )}
                      {lead.admitted_at && (
                        <div className="flex items-start gap-3">
                          <div className="w-2 h-2 rounded-full bg-purple-400 mt-1.5"></div>
                          <div className="flex-1">
                            <p className="text-sm text-white font-medium">Admitted</p>
                            <p className="text-xs text-gray-400">
                              {new Date(lead.admitted_at).toLocaleDateString()} at{' '}
                              {new Date(lead.admitted_at).toLocaleTimeString()}
                            </p>
                          </div>
                        </div>
                      )}
                    </div>
                  </div>

                  {lead.notes && (
                    <div className="border-t border-navy-500/30 pt-4">
                      <label className="text-xs text-gray-400 uppercase tracking-wider block mb-2">Notes</label>
                      <div className="bg-navy-800/50 border border-navy-500/30 rounded-lg p-3">
                        <p className="text-sm text-gray-300 whitespace-pre-wrap">{lead.notes}</p>
                      </div>
                    </div>
                  )}
                </div>
              </CardContent>
            </Card>
          </div>
        )}
      </main>

      {/* Edit Lead Modal */}
      {lead && (
        <EditLeadModal
          isOpen={isEditModalOpen}
          onClose={() => setIsEditModalOpen(false)}
          lead={lead}
          onSave={handleSaveEdit}
        />
      )}
    </div>
  )
}
