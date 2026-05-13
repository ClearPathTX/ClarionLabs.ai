import { useState, useEffect } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { List, Mail, Copy, MoreHorizontal, CheckCircle, XCircle, Phone, Calendar, MapPin, User, ExternalLink, ChevronDown, Search, X, Save, TrendingUp, Activity, Zap, FileText, Edit3, PhoneCall } from 'lucide-react'
import { Button } from '../components/ui/Button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
import { GlobalNav } from '../components/navigation/GlobalNav'
import { crmApi } from '../services/crmApi'
import { authApi } from '../services/authApi'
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
      setError('Failed to update prospect')
    } finally {
      setIsSaving(false)
    }
  }

  if (!isOpen) return null

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      {/* Backdrop */}
      <div className="absolute inset-0 bg-black/70 -md" onClick={onClose} />

      {/* Modal */}
      <div className="relative bg-(--canvas) border-2 border-(--accent-line) rounded-2xl shadow-2xl shadow-(--shadow-sm) max-w-md w-full mx-4 overflow-hidden">
        {/* Gradient top border */}
        <div className="absolute top-0 left-0 right-0 h-1 bg-(--accent)" />

        {/* Header */}
        <div className="flex items-center justify-between p-5 border-b border-(--hairline-2)/50">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-(--accent-soft) border border-(--accent-line) flex items-center justify-center">
              <Edit3 className="w-5 h-5 text-(--accent)" />
            </div>
            <h3 className="text-lg font-bold text-(--ink)">Edit Prospect</h3>
          </div>
          <button onClick={onClose} className="p-2 hover:bg-(--surface-3) rounded-xl transition-colors border border-transparent hover:border-(--hairline-2)">
            <X className="w-5 h-5 text-(--ink-soft)" />
          </button>
        </div>

        {/* Body */}
        <div className="p-4 space-y-4">
          {error && (
            <div className="p-3 bg-(--crit-soft) border border-(--crit)/50 rounded-lg text-(--crit) text-sm">
              {error}
            </div>
          )}

          {/* Status */}
          <div>
            <label className="block text-xs text-(--ink-soft) uppercase tracking-wider mb-2">Status</label>
            <Select value={status || '__none__'} onValueChange={(val) => setStatus(val === '__none__' ? '' : val)}>
              <SelectTrigger className="w-full px-3 py-2 bg-(--surface-2) border border-(--hairline) text-(--ink) rounded-lg focus:ring-2 focus:ring-(--accent)/50 focus:border-(--accent)">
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
            <label className="block text-xs text-(--ink-soft) uppercase tracking-wider mb-2">VOB Verified</label>
            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => setVobVerified(true)}
                className={`flex-1 py-2 px-4 rounded-lg border transition-colors ${
                  vobVerified
                    ? 'bg-(--ok-soft) border-(--ok) text-(--ok)'
                    : 'bg-(--surface-2) border-(--hairline) text-(--ink-soft) hover:border-(--hairline-2)'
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
                    ? 'bg-gray-500/20 border-(--hairline-2) text-(--ink-soft)'
                    : 'bg-(--surface-2) border-(--hairline) text-(--ink-soft) hover:border-(--hairline-2)'
                }`}
              >
                <XCircle className="w-4 h-4 inline mr-2" />
                Not Verified
              </button>
            </div>
          </div>

          {/* Admitted */}
          <div>
            <label className="block text-xs text-(--ink-soft) uppercase tracking-wider mb-2">Admitted</label>
            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => setAdmitted(true)}
                className={`flex-1 py-2 px-4 rounded-lg border transition-colors ${
                  admitted
                    ? 'bg-(--ok-soft) border-(--ok) text-(--ok)'
                    : 'bg-(--surface-2) border-(--hairline) text-(--ink-soft) hover:border-(--hairline-2)'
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
                    ? 'bg-gray-500/20 border-(--hairline-2) text-(--ink-soft)'
                    : 'bg-(--surface-2) border-(--hairline) text-(--ink-soft) hover:border-(--hairline-2)'
                }`}
              >
                <XCircle className="w-4 h-4 inline mr-2" />
                Not Admitted
              </button>
            </div>
          </div>

          {/* Rate */}
          <div>
            <label className="block text-xs text-(--ink-soft) uppercase tracking-wider mb-2">Rate ($/day)</label>
            <div className="relative">
              <span className="absolute left-3 top-1/2 -translate-y-1/2 text-(--ink-soft)">$</span>
              <input
                type="number"
                value={rate}
                onChange={(e) => setRate(e.target.value)}
                placeholder="0.00"
                className="w-full pl-7 pr-3 py-2 bg-(--surface-2) border border-(--hairline) text-(--ink) rounded-lg focus:ring-2 focus:ring-(--accent)/50 focus:border-(--accent)"
              />
            </div>
          </div>

          {/* Notes */}
          <div>
            <label className="block text-xs text-(--ink-soft) uppercase tracking-wider mb-2">Notes</label>
            <textarea
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Add notes about this prospect..."
              rows={4}
              className="w-full px-3 py-2 bg-(--surface-2) border border-(--hairline) text-(--ink) rounded-lg focus:ring-2 focus:ring-(--accent)/50 focus:border-(--accent) resize-none"
            />
          </div>
        </div>

        {/* Footer */}
        <div className="flex justify-end gap-3 p-5 border-t border-(--hairline-2)/50 bg-(--surface)">
          <button
            onClick={onClose}
            disabled={isSaving}
            className="px-5 py-2.5 bg-(--surface-3) hover:bg-(--surface-3)/50 text-(--ink) text-sm font-medium rounded-xl transition-all border border-(--hairline) hover:border-(--hairline-2) disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            onClick={handleSave}
            disabled={isSaving}
            className="px-5 py-2.5 bg-gradient-to-r from-cyan-600 to-blue-600 hover:from-cyan-500 hover:to-blue-500 text-(--ink) text-sm font-bold rounded-xl transition-all shadow-lg shadow-cyan-500/25 hover:shadow-cyan-500/40 disabled:opacity-50 flex items-center gap-2"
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
        ? 'bg-gradient-to-br from-green-500/10 via-emerald-500/5 to-cyan-500/10 border-(--ok-line) hover:border-(--ok) shadow-lg shadow-(--shadow-sm)'
        : 'bg-(--surface-2) border-(--hairline-2)/30 hover:border-(--accent-line)'
      }
    `}>
      {/* Answered indicator */}
      {isAnswered && (
        <div className="absolute top-0 right-0 px-3 py-1 bg-(--ok-soft) border-l border-b border-(--ok-line) rounded-bl-xl">
          <span className="text-xs font-bold text-(--ok) flex items-center gap-1">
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
              ? 'bg-gradient-to-br from-green-500/30 to-emerald-500/30 border border-(--ok)/50'
              : hasGoodDuration
              ? 'bg-(--accent-soft) border border-(--accent-line)'
              : 'bg-(--surface-3) border border-(--hairline)'
          }`}>
            <PhoneCall className={`w-6 h-6 ${isAnswered ? 'text-(--ok)' : hasGoodDuration ? 'text-(--accent)' : 'text-(--ink-soft)'}`} />
          </div>
          <div>
            <div className="flex items-center gap-2 mb-1">
              <span className={`px-2.5 py-1 text-xs font-bold rounded-lg ${
                call.call_outcome === 'answered' || call.call_outcome === 'connected'
                  ? 'bg-(--ok-soft) text-(--ok) border border-(--ok-line)'
                  : call.call_outcome === 'voicemail'
                  ? 'bg-(--warn-soft) text-(--warn) border border-(--warn)/30'
                  : call.call_outcome === 'no_answer'
                  ? 'bg-(--warn-soft) text-(--warn) border border-(--warn-line)'
                  : 'bg-gray-500/20 text-(--ink-soft) border border-(--hairline-2)/30'
              }`}>
                {(call.call_outcome || 'Unknown').toUpperCase().replace('_', ' ')}
              </span>
              {call.call_duration_seconds !== null && call.call_duration_seconds > 0 && (
                <span className="text-sm font-mono font-bold text-(--ink) bg-(--surface-3) px-2 py-0.5 rounded">
                  {Math.floor(call.call_duration_seconds / 60)}:{(call.call_duration_seconds % 60).toString().padStart(2, '0')}
                </span>
              )}
            </div>
            {call.caller_phone && (
              <a
                href={`tel:${call.caller_phone}`}
                className="text-lg font-semibold text-(--accent) hover:text-(--accent) flex items-center gap-2 transition-colors"
                onClick={(e) => e.stopPropagation()}
              >
                <Phone className="w-4 h-4" />
                {formatPhone(call.caller_phone)}
              </a>
            )}
          </div>
        </div>
        <div className="text-right">
          <p className="text-xs text-(--ink-mute) uppercase tracking-wider mb-1">Call Time</p>
          <p className="text-sm font-medium text-(--ink)">
            {call.call_datetime ? new Date(call.call_datetime).toLocaleDateString() : '-'}
          </p>
          <p className="text-xs text-(--ink-soft)">
            {call.call_datetime ? new Date(call.call_datetime).toLocaleTimeString() : ''}
          </p>
        </div>
      </div>

      {/* Demographics Grid */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4">
        <div className="bg-(--surface-2) rounded-lg p-3 border border-(--hairline-2)/30">
          <div className="flex items-center gap-2 mb-1">
            <MapPin className="w-3.5 h-3.5 text-(--accent-2)" />
            <span className="text-xs text-(--ink-mute) uppercase">Location</span>
          </div>
          <p className="text-sm font-medium text-(--ink) truncate">
            {[call.city, call.state].filter(Boolean).join(', ') || '-'}
          </p>
          {call.zip_code && <p className="text-xs text-(--ink-soft)">{call.zip_code}</p>}
        </div>
        <div className="bg-(--surface-2) rounded-lg p-3 border border-(--hairline-2)/30">
          <div className="flex items-center gap-2 mb-1">
            <User className="w-3.5 h-3.5 text-(--accent)" />
            <span className="text-xs text-(--ink-mute) uppercase">Age</span>
          </div>
          <p className="text-sm font-medium text-(--ink)">{call.caller_age || '-'}</p>
        </div>
        <div className="bg-(--surface-2) rounded-lg p-3 border border-(--hairline-2)/30">
          <div className="flex items-center gap-2 mb-1">
            <User className="w-3.5 h-3.5 text-(--accent-2)" />
            <span className="text-xs text-(--ink-mute) uppercase">Gender</span>
          </div>
          <p className="text-sm font-medium text-(--ink)">{call.caller_gender || '-'}</p>
        </div>
        {call.keyword && (
          <div className="bg-gradient-to-br from-cyan-500/10 to-blue-500/10 rounded-lg p-3 border border-(--accent-line)">
            <div className="flex items-center gap-2 mb-1">
              <Search className="w-3.5 h-3.5 text-(--accent)" />
              <span className="text-xs text-(--accent) uppercase font-medium">Keyword</span>
            </div>
            <p className="text-sm font-bold text-(--accent) truncate">{call.keyword}</p>
          </div>
        )}
      </div>

      {/* Landing Page */}
      {call.landing_page_url && (
        <div className="bg-(--surface-2) rounded-lg p-3 border border-(--hairline-2)/30 mb-4">
          <div className="flex items-center gap-2 mb-1">
            <ExternalLink className="w-3.5 h-3.5 text-(--accent)" />
            <span className="text-xs text-(--ink-mute) uppercase">Landing Page</span>
          </div>
          <a
            href={call.landing_page_url}
            target="_blank"
            rel="noopener noreferrer"
            className="text-sm text-(--accent) hover:text-(--accent) transition-colors truncate block"
            onClick={(e) => e.stopPropagation()}
          >
            {call.landing_page_url}
          </a>
        </div>
      )}

      {/* Transcript Section */}
      {call.transcript && (
        <div className="border-t border-(--hairline-2)/30 pt-4 mt-2">
          <button
            onClick={() => setIsExpanded(!isExpanded)}
            className="flex items-center gap-2 text-sm font-medium text-(--ink-soft) hover:text-(--ink) mb-3 w-full transition-colors"
          >
            <div className={`p-1 rounded transition-transform ${isExpanded ? 'rotate-180' : ''}`}>
              <ChevronDown className="w-4 h-4" />
            </div>
            <span>Call Transcript</span>
            <span className="text-xs text-(--ink-mute) bg-(--surface-3) px-2 py-0.5 rounded-full">
              {call.transcript.length} chars
            </span>
          </button>
          <div className={`text-sm text-(--ink-soft) bg-(--surface) rounded-xl p-4 border border-(--hairline-2)/30 leading-relaxed ${isExpanded ? 'max-h-96 overflow-y-auto' : 'line-clamp-3'}`}>
            {call.transcript}
          </div>
          {!isExpanded && call.transcript.length > 200 && (
            <button
              onClick={() => setIsExpanded(true)}
              className="text-sm text-(--accent) hover:text-(--accent) mt-3 font-medium flex items-center gap-1 transition-colors"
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
  const crmBase = authApi.isSaaS() ? '/saas/crm' : '/crm'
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
      setError('Failed to load prospect details')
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

  if (isLoading) {
    return (
      <div className="min-h-screen bg-(--canvas) flex items-center justify-center">
        <div className="text-center">
          <div className="inline-block animate-spin rounded-full h-8 w-8 border-b-2 border-(--accent) mb-3"></div>
          <p className="text-(--ink-soft)">Loading prospect details...</p>
        </div>
      </div>
    )
  }

  if (error || !lead) {
    return (
      <div className="min-h-screen bg-(--canvas) flex items-center justify-center">
        <div className="text-center">
          <p className="text-(--crit) mb-4">{error || 'Prospect not found'}</p>
          <Button onClick={() => navigate(`${crmBase}/leads`)}>Back to Prospects</Button>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-(--canvas)">
      {/* Header */}
      <GlobalNav
        module={{ title: 'CRM', path: crmBase }}
        trailing={[
          { label: 'Prospects', path: `${crmBase}/leads` },
          { label: lead.lead_id ?? 'Prospect' },
        ]}
        actions={
          <>
            <span className={`px-3 py-1 text-xs font-bold rounded-full border ${
              lead.admitted
                ? 'bg-(--ok-soft) text-(--ok) border-(--ok-line)'
                : lead.vob_verified
                ? 'bg-(--accent-soft) text-(--accent) border-(--accent-line)'
                : lead.status === 'new'
                ? 'bg-(--accent-soft) text-(--accent) border-(--accent-line)'
                : 'bg-gray-500/20 text-(--ink-soft) border-(--hairline-2)/30'
            }`}>
              {lead.admitted ? 'ADMITTED' : lead.vob_verified ? 'VOB VERIFIED' : (lead.status || 'NEW').toUpperCase()}
            </span>
            <button
              onClick={() => navigate(`${crmBase}/leads`)}
              className="flex items-center gap-2 px-3 py-2 bg-(--surface-3) hover:bg-(--surface-3)/50 text-(--ink-soft) rounded-lg transition-colors border border-(--hairline-2)/50"
            >
              <List className="w-4 h-4" />
              <span className="text-sm font-medium">Back to Prospects</span>
            </button>
          </>
        }
      />

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-6 py-6">
        {/* Action Buttons */}
        <div className="flex items-center gap-3 mb-6">
          <button
            onClick={() => setIsEditModalOpen(true)}
            className="flex items-center gap-2 px-4 py-2.5 bg-gradient-to-r from-cyan-600 to-blue-600 hover:from-cyan-500 hover:to-blue-500 text-(--ink) font-bold rounded-xl transition-all shadow-lg shadow-cyan-500/25 hover:shadow-cyan-500/40"
          >
            <Edit3 className="w-4 h-4" />
            Edit Prospect
          </button>
          <button className="flex items-center gap-2 px-4 py-2.5 bg-(--surface-3) hover:bg-(--surface-3)/50 text-(--ink-soft) rounded-xl transition-colors border border-(--hairline-2)/50 hover:border-(--accent-line)">
            <Mail className="w-4 h-4" />
            Email
          </button>
          <button className="flex items-center gap-2 px-4 py-2.5 bg-(--surface-3) hover:bg-(--surface-3)/50 text-(--ink-soft) rounded-xl transition-colors border border-(--hairline-2)/50 hover:border-(--accent-line)">
            <Copy className="w-4 h-4" />
            Clone
          </button>
          <button className="p-2.5 bg-(--surface-3) hover:bg-(--surface-3)/50 text-(--ink-soft) rounded-xl transition-colors border border-(--hairline-2)/50">
            <MoreHorizontal className="w-4 h-4" />
          </button>
        </div>

        {/* Highlight Panel - KPI Cards */}
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mb-6">
          {/* VOB Status */}
          <div className={`p-5 rounded-2xl border-2 transition-all ${
            lead.vob_verified
              ? 'bg-gradient-to-br from-green-500/20 via-emerald-500/10 to-cyan-500/10 border-(--ok-line) shadow-lg shadow-(--shadow-sm)'
              : 'bg-(--surface-2) border-(--hairline-2)/30'
          }`}>
            <div className="flex items-center gap-2 mb-3">
              <div className={`w-8 h-8 rounded-lg flex items-center justify-center ${
                lead.vob_verified ? 'bg-(--ok)/30' : 'bg-gray-500/30'
              }`}>
                {lead.vob_verified ? <CheckCircle className="w-4 h-4 text-(--ok)" /> : <XCircle className="w-4 h-4 text-(--ink-soft)" />}
              </div>
              <span className="text-xs text-(--ink-soft) uppercase tracking-wider font-medium">VOB Status</span>
            </div>
            <p className={`text-xl font-bold ${lead.vob_verified ? 'text-(--ok)' : 'text-(--ink-soft)'}`}>
              {lead.vob_verified ? 'Verified' : 'Not Verified'}
            </p>
            {lead.vob_verified_at && (
              <p className="text-xs text-(--ink-mute) mt-1">{new Date(lead.vob_verified_at).toLocaleDateString()}</p>
            )}
          </div>

          {/* Admission Status */}
          <div className={`p-5 rounded-2xl border-2 transition-all ${
            lead.admitted
              ? 'bg-gradient-to-br from-purple-500/20 via-pink-500/10 to-blue-500/10 border-(--accent-2-line) shadow-lg shadow-(--shadow-sm)'
              : 'bg-(--surface-2) border-(--hairline-2)/30'
          }`}>
            <div className="flex items-center gap-2 mb-3">
              <div className={`w-8 h-8 rounded-lg flex items-center justify-center ${
                lead.admitted ? 'bg-(--accent-2)/30' : 'bg-gray-500/30'
              }`}>
                {lead.admitted ? <CheckCircle className="w-4 h-4 text-(--accent-2)" /> : <XCircle className="w-4 h-4 text-(--ink-soft)" />}
              </div>
              <span className="text-xs text-(--ink-soft) uppercase tracking-wider font-medium">Admission</span>
            </div>
            <p className={`text-xl font-bold ${lead.admitted ? 'text-(--accent-2)' : 'text-(--ink-soft)'}`}>
              {lead.admitted ? 'Admitted' : 'Not Admitted'}
            </p>
            {lead.admitted_at && (
              <p className="text-xs text-(--ink-mute) mt-1">{new Date(lead.admitted_at).toLocaleDateString()}</p>
            )}
          </div>

          {/* Rate */}
          <div className={`p-5 rounded-2xl border-2 transition-all ${
            lead.rate
              ? 'bg-gradient-to-br from-emerald-500/20 via-green-500/10 to-teal-500/10 border-(--ok-line) shadow-lg shadow-(--shadow-sm)'
              : 'bg-(--surface-2) border-(--hairline-2)/30'
          }`}>
            <div className="flex items-center gap-2 mb-3">
              <div className="w-8 h-8 rounded-lg bg-(--ok)/30 flex items-center justify-center">
                <TrendingUp className="w-4 h-4 text-(--ok)" />
              </div>
              <span className="text-xs text-(--ink-soft) uppercase tracking-wider font-medium">Daily Rate</span>
            </div>
            <p className={`text-2xl font-bold ${lead.rate ? 'text-(--ok)' : 'text-(--ink-mute)'}`}>
              {lead.rate ? `$${formatNumber(lead.rate)}` : '-'}
            </p>
            {lead.rate && <p className="text-xs text-(--ink-mute) mt-1">per day</p>}
          </div>

          {/* Total Calls */}
          <div className="p-5 rounded-2xl border-2 bg-gradient-to-br from-cyan-500/20 via-blue-500/10 to-purple-500/10 border-(--accent-line) shadow-lg shadow-(--shadow-sm)">
            <div className="flex items-center gap-2 mb-3">
              <div className="w-8 h-8 rounded-lg bg-(--accent-soft) flex items-center justify-center">
                <Activity className="w-4 h-4 text-(--accent)" />
              </div>
              <span className="text-xs text-(--ink-soft) uppercase tracking-wider font-medium">Total Calls</span>
            </div>
            <p className="text-2xl font-bold text-(--accent)">{calls.length}</p>
            <p className="text-xs text-(--ink-mute) mt-1">interactions</p>
          </div>
        </div>

        {/* Tabs */}
        <div className="bg-(--surface) border-b border-(--hairline-2) rounded-t-xl mb-6">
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
                cyan: 'text-(--accent)',
                blue: 'text-(--accent)',
                purple: 'text-(--accent-2)',
                green: 'text-(--ok)',
              }
              const gradientMap: Record<string, string> = {
                cyan: '',
                blue: 'from-blue-500 to-indigo-500',
                purple: 'from-purple-500 to-pink-500',
                green: 'from-green-500 to-emerald-500',
              }
              return (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id)}
                  className={`px-6 py-3 font-medium text-sm transition-all relative ${
                    isActive ? colorMap[tab.color] : 'text-(--ink-soft) hover:text-(--ink)'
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
                <CardTitle className="text-lg">Prospect Information</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="space-y-4">
                  <div>
                    <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">Prospect ID</label>
                    <p className="text-sm text-(--ink) font-medium">{lead.lead_id}</p>
                  </div>
                  <div>
                    <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">GCLID</label>
                    <p className="text-sm text-(--ink)">{lead.gclid || '-'}</p>
                  </div>
                  <div>
                    <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">Campaign</label>
                    <p className="text-sm text-(--ink)">{lead.campaign_name || '-'}</p>
                  </div>
                  <div>
                    <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">Ad Group</label>
                    <p className="text-sm text-(--ink)">{lead.ad_group_name || '-'}</p>
                  </div>
                  <div>
                    <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">Status</label>
                    <Badge variant="default">{lead.status || 'Unknown'}</Badge>
                  </div>
                  <div>
                    <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">Prospect Source</label>
                    <p className="text-sm text-(--ink)">{lead.lead_source || '-'}</p>
                  </div>
                  <div>
                    <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">Created</label>
                    <p className="text-sm text-(--ink) flex items-center gap-2">
                      <Calendar className="w-4 h-4 text-(--ink-soft)" />
                      {lead.lead_created_at ? new Date(lead.lead_created_at).toLocaleString() : '-'}
                    </p>
                  </div>
                  <div>
                    <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">Last Contacted</label>
                    <p className="text-sm text-(--ink) flex items-center gap-2">
                      <Calendar className="w-4 h-4 text-(--ink-soft)" />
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
                    <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">VOB Verified</label>
                    <div>{getVOBStatusBadge(lead.vob_verified)}</div>
                  </div>
                  {lead.vob_verified_at && (
                    <div>
                      <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">VOB Verified Date</label>
                      <p className="text-sm text-(--ink)">{new Date(lead.vob_verified_at).toLocaleString()}</p>
                    </div>
                  )}
                  <div>
                    <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">Admitted</label>
                    <div>{getAdmissionStatusBadge(lead.admitted)}</div>
                  </div>
                  {lead.admitted_at && (
                    <div>
                      <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">Admitted Date</label>
                      <p className="text-sm text-(--ink)">{new Date(lead.admitted_at).toLocaleString()}</p>
                    </div>
                  )}
                  {lead.admission_date && (
                    <div>
                      <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">Admission Date</label>
                      <p className="text-sm text-(--ink)">{new Date(lead.admission_date).toLocaleDateString()}</p>
                    </div>
                  )}
                  <div>
                    <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">Rate</label>
                    <p className="text-2xl font-bold text-(--ok)">
                      {lead.rate ? `$${formatNumber(lead.rate)}` : '-'}
                    </p>
                  </div>
                  {lead.notes && (
                    <div>
                      <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">Notes</label>
                      <p className="text-sm text-(--ink) bg-(--surface-2) p-3 rounded-lg border border-(--hairline-2)/30">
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
                  <p className="text-center text-(--ink-soft) py-8">No call history available</p>
                )}
              </CardContent>
            </Card>
          </div>
        )}

        {activeTab === 'related' && (
          <Card>
            <CardHeader>
              <CardTitle className="text-lg">Related Prospects from Same Campaign</CardTitle>
              <p className="text-sm text-(--ink-soft) mt-1">
                Other prospects from <span className="text-(--accent) font-medium">{lead.campaign_name}</span>
              </p>
            </CardHeader>
            <CardContent>
              {relatedLeads.length > 0 ? (
                <div className="space-y-3">
                  {relatedLeads.map((relatedLead) => (
                    <div
                      key={relatedLead.id}
                      className="bg-(--surface-2) border border-(--hairline-2)/30 rounded-lg p-4 hover:bg-(--surface-2)/70 transition-colors cursor-pointer"
                      onClick={() => navigate(`/lead/${relatedLead.id}`)}
                    >
                      <div className="flex items-start justify-between mb-3">
                        <div className="flex-1">
                          <div className="flex items-center gap-2 mb-1">
                            <p className="text-sm font-medium text-(--ink)">{relatedLead.lead_id}</p>
                            <Badge variant="default" className="text-xs">
                              {relatedLead.status || 'Unknown'}
                            </Badge>
                          </div>
                          <p className="text-xs text-(--ink-soft)">{relatedLead.ad_group_name || 'No ad group'}</p>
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
                          <span className="text-(--ink-soft)">Source:</span>{' '}
                          <span className="text-(--ink-soft)">{relatedLead.lead_source || '-'}</span>
                        </div>
                        <div>
                          <span className="text-(--ink-soft)">Created:</span>{' '}
                          <span className="text-(--ink-soft)">
                            {relatedLead.lead_created_at
                              ? new Date(relatedLead.lead_created_at).toLocaleDateString()
                              : '-'}
                          </span>
                        </div>
                        <div>
                          <span className="text-(--ink-soft)">Last Contact:</span>{' '}
                          <span className="text-(--ink-soft)">
                            {relatedLead.last_contacted_at
                              ? new Date(relatedLead.last_contacted_at).toLocaleDateString()
                              : '-'}
                          </span>
                        </div>
                      </div>
                    </div>
                  ))}
                  <div className="pt-3 border-t border-(--hairline-2)/30">
                    <Button
                      variant="secondary"
                      size="sm"
                      className="w-full"
                      onClick={() => navigate(`${crmBase}?campaign_id=${lead.campaign_id}`)}
                    >
                      View All Prospects from This Campaign
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="py-12 text-center">
                  <p className="text-(--ink-soft) mb-2">No other prospects found in this campaign</p>
                  <p className="text-xs text-(--ink-mute)">This is the only prospect from {lead.campaign_name}</p>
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
                    <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">Campaign Name</label>
                    <p className="text-sm text-(--ink) font-medium">{lead.campaign_name || '-'}</p>
                  </div>
                  <div>
                    <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">Campaign ID</label>
                    <p className="text-sm text-(--ink)">{lead.campaign_id || '-'}</p>
                  </div>
                  <div>
                    <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">Ad Group Name</label>
                    <p className="text-sm text-(--ink)">{lead.ad_group_name || '-'}</p>
                  </div>
                  <div>
                    <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">Ad Group ID</label>
                    <p className="text-sm text-(--ink)">{lead.ad_group_id || '-'}</p>
                  </div>
                  <div>
                    <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">GCLID</label>
                    <p className="text-sm text-(--ink) font-mono text-xs break-all">{lead.gclid || '-'}</p>
                  </div>
                  <div>
                    <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">Prospect Source</label>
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
                  <div className="bg-(--surface-2) border border-(--hairline-2)/30 rounded-lg p-4">
                    <p className="text-xs text-(--ink-soft) uppercase tracking-wider mb-2">This Prospect's Journey</p>
                    <div className="space-y-2 text-sm">
                      <div className="flex items-center justify-between">
                        <span className="text-(--ink-soft)">Source:</span>
                        <span className="text-(--ink) font-medium">{lead.lead_source || 'Unknown'}</span>
                      </div>
                      <div className="flex items-center justify-between">
                        <span className="text-(--ink-soft)">Campaign:</span>
                        <span className="text-(--ink) font-medium">{lead.campaign_name || 'N/A'}</span>
                      </div>
                      <div className="flex items-center justify-between">
                        <span className="text-(--ink-soft)">Ad Group:</span>
                        <span className="text-(--ink) font-medium">{lead.ad_group_name || 'N/A'}</span>
                      </div>
                      <div className="flex items-center justify-between">
                        <span className="text-(--ink-soft)">Status:</span>
                        <Badge variant="default">{lead.status || 'Unknown'}</Badge>
                      </div>
                    </div>
                  </div>

                  <div className="bg-(--accent-soft) border border-(--accent-line) rounded-lg p-4">
                    <p className="text-xs text-(--accent) uppercase tracking-wider mb-2">Campaign Tracking</p>
                    <p className="text-xs text-(--ink-soft)">
                      This prospect was generated from the <span className="text-(--ink) font-medium">{lead.campaign_name || 'campaign'}</span> campaign
                      {lead.lead_created_at && (
                        <> on <span className="text-(--ink) font-medium">{new Date(lead.lead_created_at).toLocaleDateString()}</span></>
                      )}.
                    </p>
                  </div>

                  {lead.campaign_id && (
                    <Button
                      variant="secondary"
                      size="sm"
                      className="w-full"
                      onClick={() => navigate(`${crmBase}/dashboard`)}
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
                  <div className="bg-gradient-to-r from-blue-900/20 to-cyan-900/20 border border-(--accent-line) rounded-lg p-6 text-center">
                    <p className="text-xs text-(--ink-soft) uppercase tracking-wider mb-3">VOB Verification</p>
                    <div className="flex justify-center mb-3">
                      {lead.vob_verified ? (
                        <div className="w-16 h-16 rounded-full bg-(--ok-soft) border-2 border-(--ok) flex items-center justify-center">
                          <CheckCircle className="w-8 h-8 text-(--ok)" />
                        </div>
                      ) : (
                        <div className="w-16 h-16 rounded-full bg-gray-500/20 border-2 border-(--hairline-2) flex items-center justify-center">
                          <XCircle className="w-8 h-8 text-(--ink-soft)" />
                        </div>
                      )}
                    </div>
                    <p className="text-2xl font-bold text-(--ink) mb-1">
                      {lead.vob_verified ? 'Verified' : 'Not Verified'}
                    </p>
                    {lead.vob_verified_at && (
                      <p className="text-xs text-(--ink-soft)">
                        Verified on {new Date(lead.vob_verified_at).toLocaleDateString()} at{' '}
                        {new Date(lead.vob_verified_at).toLocaleTimeString()}
                      </p>
                    )}
                  </div>

                  {/* Admission Status */}
                  <div className="bg-gradient-to-r from-purple-900/20 to-blue-900/20 border border-(--accent-2-line) rounded-lg p-6 text-center">
                    <p className="text-xs text-(--ink-soft) uppercase tracking-wider mb-3">Admission Status</p>
                    <div className="flex justify-center mb-3">
                      {lead.admitted ? (
                        <div className="w-16 h-16 rounded-full bg-(--ok-soft) border-2 border-(--ok) flex items-center justify-center">
                          <CheckCircle className="w-8 h-8 text-(--ok)" />
                        </div>
                      ) : (
                        <div className="w-16 h-16 rounded-full bg-gray-500/20 border-2 border-(--hairline-2) flex items-center justify-center">
                          <XCircle className="w-8 h-8 text-(--ink-soft)" />
                        </div>
                      )}
                    </div>
                    <p className="text-2xl font-bold text-(--ink) mb-1">
                      {lead.admitted ? 'Admitted' : 'Not Admitted'}
                    </p>
                    {lead.admitted_at && (
                      <p className="text-xs text-(--ink-soft)">
                        Admitted on {new Date(lead.admitted_at).toLocaleDateString()} at{' '}
                        {new Date(lead.admitted_at).toLocaleTimeString()}
                      </p>
                    )}
                    {lead.admission_date && !lead.admitted_at && (
                      <p className="text-xs text-(--ink-soft)">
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
                    <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-1">Rate</label>
                    <p className="text-3xl font-bold text-(--ok)">
                      {lead.rate ? `$${formatNumber(lead.rate)}` : '-'}
                    </p>
                    {lead.rate && (
                      <p className="text-xs text-(--ink-soft) mt-1">Per day rate</p>
                    )}
                  </div>

                  <div className="border-t border-(--hairline-2)/30 pt-4">
                    <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-3">Timeline</label>
                    <div className="space-y-3">
                      {lead.lead_created_at && (
                        <div className="flex items-start gap-3">
                          <div className="w-2 h-2 rounded-full bg-(--accent) mt-1.5"></div>
                          <div className="flex-1">
                            <p className="text-sm text-(--ink) font-medium">Prospect Created</p>
                            <p className="text-xs text-(--ink-soft)">
                              {new Date(lead.lead_created_at).toLocaleDateString()} at{' '}
                              {new Date(lead.lead_created_at).toLocaleTimeString()}
                            </p>
                          </div>
                        </div>
                      )}
                      {lead.last_contacted_at && (
                        <div className="flex items-start gap-3">
                          <div className="w-2 h-2 rounded-full bg-(--accent) mt-1.5"></div>
                          <div className="flex-1">
                            <p className="text-sm text-(--ink) font-medium">Last Contacted</p>
                            <p className="text-xs text-(--ink-soft)">
                              {new Date(lead.last_contacted_at).toLocaleDateString()} at{' '}
                              {new Date(lead.last_contacted_at).toLocaleTimeString()}
                            </p>
                          </div>
                        </div>
                      )}
                      {lead.vob_verified_at && (
                        <div className="flex items-start gap-3">
                          <div className="w-2 h-2 rounded-full bg-(--ok) mt-1.5"></div>
                          <div className="flex-1">
                            <p className="text-sm text-(--ink) font-medium">VOB Verified</p>
                            <p className="text-xs text-(--ink-soft)">
                              {new Date(lead.vob_verified_at).toLocaleDateString()} at{' '}
                              {new Date(lead.vob_verified_at).toLocaleTimeString()}
                            </p>
                          </div>
                        </div>
                      )}
                      {lead.admitted_at && (
                        <div className="flex items-start gap-3">
                          <div className="w-2 h-2 rounded-full bg-(--accent-2) mt-1.5"></div>
                          <div className="flex-1">
                            <p className="text-sm text-(--ink) font-medium">Admitted</p>
                            <p className="text-xs text-(--ink-soft)">
                              {new Date(lead.admitted_at).toLocaleDateString()} at{' '}
                              {new Date(lead.admitted_at).toLocaleTimeString()}
                            </p>
                          </div>
                        </div>
                      )}
                    </div>
                  </div>

                  {lead.notes && (
                    <div className="border-t border-(--hairline-2)/30 pt-4">
                      <label className="text-xs text-(--ink-soft) uppercase tracking-wider block mb-2">Notes</label>
                      <div className="bg-(--surface-2) border border-(--hairline-2)/30 rounded-lg p-3">
                        <p className="text-sm text-(--ink-soft) whitespace-pre-wrap">{lead.notes}</p>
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
