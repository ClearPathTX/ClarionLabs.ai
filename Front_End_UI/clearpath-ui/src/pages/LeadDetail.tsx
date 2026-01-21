import { useState, useEffect } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { List, Mail, Copy, MoreHorizontal, CheckCircle, XCircle, Phone, Calendar } from 'lucide-react'
import { Button } from '../components/ui/Button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { ProfileButton } from '../components/ProfileButton'
import { crmApi } from '../services/crmApi'
import { formatNumber } from '../lib/utils'
import type { LeadDetail as LeadDetailType, CallRecord, LeadListItem } from '../services/crmApi'

export const LeadDetail = () => {
  const navigate = useNavigate()
  const { leadId } = useParams<{ leadId: string }>()
  const [lead, setLead] = useState<LeadDetailType | null>(null)
  const [calls, setCalls] = useState<CallRecord[]>([])
  const [relatedLeads, setRelatedLeads] = useState<LeadListItem[]>([])
  const [activeTab, setActiveTab] = useState<'details' | 'related' | 'campaign' | 'vob'>('details')
  const [isLoading, setIsLoading] = useState(false)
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
    <div className="min-h-screen bg-gradient-to-br from-navy-950 via-navy-900 to-navy-950">
      {/* Header */}
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-50 relative shadow-lg shadow-cyan-500/5">
        <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/30 to-transparent"></div>

        <div className="max-w-7xl mx-auto">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-4">
              <div
                className="relative group cursor-pointer"
                onClick={() => navigate('/home')}
              >
                <div className="absolute -inset-1 bg-gradient-to-r from-cyan-500 to-blue-600 rounded-xl opacity-30 group-hover:opacity-50 blur transition duration-300"></div>
                <img src="/clearpath-logo.png" alt="ClarionLabs.AI Logo" className="relative h-11 w-11 object-contain" />
              </div>
              <div className="flex flex-col">
                <h1 className="text-2xl font-bold bg-gradient-to-r from-white via-cyan-100 to-blue-100 bg-clip-text text-transparent">
                  Lead Details
                </h1>
                <p className="text-xs text-cyan-500/70 font-medium">{lead.lead_id}</p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Button
                variant="tertiary"
                size="sm"
                onClick={() => navigate('/crm')}
              >
                <List className="w-4 h-4 mr-2" />
                Back to Leads
              </Button>
              <ProfileButton />
            </div>
          </div>
        </div>

        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent"></div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-6 py-6">
        {/* Action Buttons */}
        <div className="flex items-center gap-3 mb-6">
          <Button variant="primary" size="sm">
            Edit
          </Button>
          <Button variant="secondary" size="sm">
            <Mail className="w-4 h-4 mr-2" />
            Email
          </Button>
          <Button variant="secondary" size="sm">
            <Copy className="w-4 h-4 mr-2" />
            Clone
          </Button>
          <Button variant="secondary" size="sm">
            <MoreHorizontal className="w-4 h-4" />
          </Button>
        </div>

        {/* Highlight Panel */}
        <Card className="mb-6 bg-gradient-to-r from-blue-900/20 to-cyan-900/20 border-blue-500/30">
          <CardContent className="pt-6">
            <div className="grid grid-cols-1 md:grid-cols-4 gap-6">
              <div>
                <p className="text-xs text-gray-400 uppercase tracking-wider mb-2">VOB Status</p>
                <div>{getVOBStatusBadge(lead.vob_verified)}</div>
                {lead.vob_verified_at && (
                  <p className="text-xs text-gray-500 mt-1">
                    {new Date(lead.vob_verified_at).toLocaleDateString()}
                  </p>
                )}
              </div>
              <div>
                <p className="text-xs text-gray-400 uppercase tracking-wider mb-2">Admission Status</p>
                <div>{getAdmissionStatusBadge(lead.admitted)}</div>
                {lead.admitted_at && (
                  <p className="text-xs text-gray-500 mt-1">
                    {new Date(lead.admitted_at).toLocaleDateString()}
                  </p>
                )}
              </div>
              <div>
                <p className="text-xs text-gray-400 uppercase tracking-wider mb-2">Rate</p>
                <p className="text-2xl font-bold text-white">
                  {lead.rate ? `$${formatNumber(lead.rate)}` : '-'}
                </p>
              </div>
              <div>
                <p className="text-xs text-gray-400 uppercase tracking-wider mb-2">Total Calls</p>
                <p className="text-2xl font-bold text-cyan-400">{calls.length}</p>
              </div>
            </div>
          </CardContent>
        </Card>

        {/* Tabs */}
        <div className="border-b border-navy-500/30 mb-6">
          <div className="flex gap-6">
            {(['details', 'related', 'campaign', 'vob'] as const).map((tab) => (
              <button
                key={tab}
                onClick={() => setActiveTab(tab)}
                className={`px-4 py-3 text-sm font-medium transition-colors border-b-2 ${
                  activeTab === tab
                    ? 'text-blue-400 border-blue-400'
                    : 'text-gray-400 border-transparent hover:text-gray-300'
                }`}
              >
                {tab.charAt(0).toUpperCase() + tab.slice(1)}
              </button>
            ))}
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
                  <div className="space-y-3">
                    {calls.map((call) => (
                      <div
                        key={call.id}
                        className="bg-navy-800/50 border border-navy-500/30 rounded-lg p-4 hover:bg-navy-800/70 transition-colors"
                      >
                        <div className="flex items-start justify-between mb-2">
                          <div className="flex items-center gap-2">
                            <Phone className="w-4 h-4 text-cyan-400" />
                            <span className="text-sm font-medium text-white">
                              {call.call_outcome || 'Unknown Outcome'}
                            </span>
                          </div>
                          <span className="text-xs text-gray-400">
                            {call.call_date ? new Date(call.call_date).toLocaleString() : '-'}
                          </span>
                        </div>
                        <div className="grid grid-cols-3 gap-4 text-xs">
                          <div>
                            <span className="text-gray-400">Duration:</span>{' '}
                            <span className="text-gray-300">
                              {call.call_duration_seconds
                                ? `${Math.floor(call.call_duration_seconds / 60)}m ${call.call_duration_seconds % 60}s`
                                : '-'}
                            </span>
                          </div>
                          <div>
                            <span className="text-gray-400">State:</span>{' '}
                            <span className="text-gray-300">{call.caller_state || '-'}</span>
                          </div>
                          <div>
                            <span className="text-gray-400">Gender:</span>{' '}
                            <span className="text-gray-300">{call.caller_gender || '-'}</span>
                          </div>
                        </div>
                        {call.transcript && (
                          <div className="mt-3 pt-3 border-t border-navy-500/30">
                            <p className="text-xs text-gray-400 mb-1">Transcript:</p>
                            <p className="text-xs text-gray-300 line-clamp-3">{call.transcript}</p>
                          </div>
                        )}
                      </div>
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
    </div>
  )
}
