import { useEffect, useState, useCallback } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { Badge } from '../../components/ui/Badge'
import { saasApi } from '../../services/saasApi'
import type { MetaLead } from '../../services/saasApi'
import {
  Loader2,
  AlertCircle,
  Users,
  UserPlus,
  TrendingUp,
  ChevronLeft,
  ChevronRight,
  Phone,
  Mail,
  MapPin,
  ArrowUpRight,
  ArrowLeft,
  Search,
  X,
  RefreshCw,
  Download,
  CheckCircle2,
  Globe,
  Settings,
} from 'lucide-react'

const STATUS_TABS = [
  { value: '', label: 'All' },
  { value: 'new', label: 'New' },
  { value: 'contacted', label: 'Contacted' },
  { value: 'qualified', label: 'Qualified' },
  { value: 'promoted', label: 'Promoted' },
  { value: 'archived', label: 'Archived' },
]

const STATUS_COLORS: Record<string, string> = {
  new: 'bg-blue-500/10 text-blue-400 border-blue-500/20',
  contacted: 'bg-yellow-500/10 text-yellow-400 border-yellow-500/20',
  qualified: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20',
  promoted: 'bg-purple-500/10 text-purple-400 border-purple-500/20',
  archived: 'bg-gray-500/10 text-gray-400 border-gray-500/20',
}

interface ConnectedPage {
  id: string
  page_id: string
  page_name: string | null
  is_active: boolean
  is_subscribed: boolean
  subscription_error: string | null
  connected_at: string | null
  last_lead_received_at: string | null
  leads_count: number
}

export const SaaSMetaLeads = () => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const [leads, setLeads] = useState<MetaLead[]>([])
  const [total, setTotal] = useState(0)
  const [totalPages, setTotalPages] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [statusFilter, setStatusFilter] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [page, setPage] = useState(1)
  const [expandedLeadId, setExpandedLeadId] = useState<number | null>(null)
  const [stats, setStats] = useState<{
    total: number
    today: number
    this_week: number
    by_status: Record<string, number>
  } | null>(null)

  // Connected pages
  const [connectedPages, setConnectedPages] = useState<ConnectedPage[]>([])
  const [pagesLoading, setPagesLoading] = useState(true)

  // Promote modal
  const [promoteLeadId, setPromoteLeadId] = useState<number | null>(null)
  const [promoteFacility, setPromoteFacility] = useState('')
  const [promoting, setPromoting] = useState(false)

  // Backfill state
  const [showBackfill, setShowBackfill] = useState(false)
  const [backfillSince, setBackfillSince] = useState('')
  const [backfillUntil, setBackfillUntil] = useState('')
  const [backfillPageId, setBackfillPageId] = useState('')
  const [backfilling, setBackfilling] = useState(false)
  const [backfillSuccess, setBackfillSuccess] = useState(false)

  // Show backfill banner when redirected from page picker
  const justConnected = searchParams.get('just_connected') === 'true'
  const [showBackfillBanner, setShowBackfillBanner] = useState(justConnected)

  const PER_PAGE = 25

  const loadConnectedPages = useCallback(async () => {
    try {
      setPagesLoading(true)
      const pages = await saasApi.getConnectedPages()
      const activePages = pages.filter((p: ConnectedPage) => p.is_active)
      setConnectedPages(activePages)
      if (activePages.length > 0 && !backfillPageId) {
        setBackfillPageId(activePages[0].page_id)
      }
    } catch {
      // Non-critical
    } finally {
      setPagesLoading(false)
    }
  }, [backfillPageId])

  const loadLeads = useCallback(async () => {
    try {
      setError(null)
      setLoading(true)
      const data = await saasApi.getMetaLeads({
        status: statusFilter || undefined,
        search: searchQuery || undefined,
        page,
        per_page: PER_PAGE,
        sort: 'created_time',
        order: 'desc',
      })
      setLeads(data.leads)
      setTotal(data.total)
      setTotalPages(data.pages)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load leads')
    } finally {
      setLoading(false)
    }
  }, [statusFilter, searchQuery, page])

  const loadStats = useCallback(async () => {
    try {
      const data = await saasApi.getMetaLeadStats()
      setStats(data)
    } catch {
      // Stats are non-critical
    }
  }, [])

  useEffect(() => {
    loadConnectedPages()
  }, [loadConnectedPages])

  useEffect(() => {
    loadLeads()
  }, [loadLeads])

  useEffect(() => {
    loadStats()
  }, [loadStats])

  const handleBackfill = async () => {
    if (!backfillPageId) return
    setBackfilling(true)
    setBackfillSuccess(false)
    try {
      await saasApi.backfillMetaLeads(
        backfillPageId,
        backfillSince || undefined,
        backfillUntil || undefined,
      )
      setBackfillSuccess(true)
      setShowBackfillBanner(true)
      setTimeout(() => {
        setShowBackfill(false)
        setBackfillSuccess(false)
        setBackfillSince('')
        setBackfillUntil('')
      }, 2000)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start backfill')
    } finally {
      setBackfilling(false)
    }
  }

  const handleStatusChange = (status: string) => {
    setStatusFilter(status)
    setPage(1)
  }

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault()
    setPage(1)
    loadLeads()
  }

  const handleUpdateStatus = async (leadId: number, newStatus: string) => {
    try {
      await saasApi.updateMetaLead(leadId, { status: newStatus })
      setLeads(prev => prev.map(l => l.id === leadId ? { ...l, status: newStatus as MetaLead['status'] } : l))
      loadStats()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update status')
    }
  }

  const handlePromote = async () => {
    if (!promoteLeadId) return
    setPromoting(true)
    try {
      await saasApi.promoteMetaLead(promoteLeadId, {
        facility_name: promoteFacility || undefined,
      })
      setLeads(prev => prev.map(l =>
        l.id === promoteLeadId ? { ...l, status: 'promoted' as const } : l
      ))
      setPromoteLeadId(null)
      setPromoteFacility('')
      loadStats()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to promote lead')
    } finally {
      setPromoting(false)
    }
  }

  const formatDate = (dateStr: string | null) => {
    if (!dateStr) return '-'
    return new Date(dateStr).toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
    })
  }

  const hasConnectedPages = connectedPages.length > 0

  return (
    <div className="min-h-screen bg-navy-900">
      {/* Header */}
      <div className="border-b border-navy-700 bg-surface/50 backdrop-blur-sm">
        <div className="max-w-6xl mx-auto px-6 py-6">
          {/* Back nav */}
          <button
            onClick={() => navigate('/saas/settings?tab=connections')}
            className="flex items-center gap-1.5 text-sm text-gray-400 hover:text-white transition-colors mb-4"
          >
            <ArrowLeft className="w-4 h-4" />
            Back to Connections
          </button>

          <div className="flex items-center justify-between">
            <div>
              <h1 className="text-2xl font-bold text-white">Meta Leads</h1>
              <p className="text-gray-400 text-sm mt-1">
                Leads from your connected Facebook Pages
              </p>
            </div>
            <div className="flex gap-3">
              {hasConnectedPages && (
                <Button
                  variant="secondary"
                  onClick={() => {
                    setShowBackfill(true)
                  }}
                >
                  <Download className="w-4 h-4 mr-1.5" />
                  Backfill Leads
                </Button>
              )}
              <Button variant="tertiary" onClick={loadLeads}>
                <RefreshCw className="w-4 h-4" />
              </Button>
            </div>
          </div>
        </div>
      </div>

      <div className="max-w-6xl mx-auto px-6 py-6">
        {/* Connected Pages Status */}
        {!pagesLoading && (
          <div className="mb-6">
            {hasConnectedPages ? (
              <div className="p-4 bg-navy-800/50 border border-navy-700 rounded-lg">
                <div className="flex items-center justify-between mb-3">
                  <h3 className="text-sm font-medium text-gray-300">Connected Pages</h3>
                  <button
                    onClick={() => navigate('/saas/meta-pages')}
                    className="flex items-center gap-1.5 text-xs text-gray-400 hover:text-cyan-400 transition-colors"
                  >
                    <Settings className="w-3.5 h-3.5" />
                    Manage Pages
                  </button>
                </div>
                <div className="flex flex-wrap gap-3">
                  {connectedPages.map(p => (
                    <div
                      key={p.page_id}
                      className="flex items-center gap-2.5 px-3 py-2 bg-navy-700/50 border border-navy-600 rounded-lg"
                    >
                      <Globe className="w-4 h-4 text-cyan-400" />
                      <span className="text-sm text-white font-medium">{p.page_name || p.page_id}</span>
                      {p.is_subscribed ? (
                        <Badge variant="success">Subscribed</Badge>
                      ) : p.subscription_error ? (
                        <Badge variant="error">Error</Badge>
                      ) : (
                        <Badge variant="warning">Pending</Badge>
                      )}
                      {p.leads_count > 0 && (
                        <span className="text-xs text-gray-500">{p.leads_count} leads</span>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <div className="p-6 bg-navy-800/50 border border-navy-700 rounded-lg text-center">
                <Globe className="w-10 h-10 text-gray-600 mx-auto mb-3" />
                <h3 className="text-white font-medium mb-1">No Pages Connected</h3>
                <p className="text-gray-400 text-sm mb-4">
                  Connect a Facebook Page with lead forms to start receiving leads.
                </p>
                <Button variant="glow" onClick={() => navigate('/saas/meta-pages')}>
                  Connect Pages
                </Button>
              </div>
            )}
          </div>
        )}

        {/* Backfill Banner */}
        {showBackfillBanner && hasConnectedPages && (
          <div className="mb-6 p-4 bg-cyan-500/10 border border-cyan-500/20 rounded-lg flex items-start gap-3">
            <Loader2 className="w-5 h-5 text-cyan-400 animate-spin shrink-0 mt-0.5" />
            <div className="flex-1">
              <p className="text-cyan-300 font-medium text-sm">Importing historical leads</p>
              <p className="text-cyan-400/70 text-xs mt-0.5">
                We're fetching existing leads from your connected pages. This may take a few minutes — new leads will appear as they are imported.
              </p>
            </div>
            <button
              onClick={() => setShowBackfillBanner(false)}
              className="text-cyan-400/50 hover:text-cyan-400 transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        )}

        {/* Stats Cards */}
        {stats && hasConnectedPages && (
          <div className="grid grid-cols-3 gap-4 mb-6">
            <Card className="p-4">
              <div className="flex items-center gap-3">
                <div className="p-2 rounded-lg bg-blue-500/10">
                  <Users className="w-5 h-5 text-blue-400" />
                </div>
                <div>
                  <p className="text-2xl font-bold text-white">{stats.total}</p>
                  <p className="text-xs text-gray-500">Total Leads</p>
                </div>
              </div>
            </Card>
            <Card className="p-4">
              <div className="flex items-center gap-3">
                <div className="p-2 rounded-lg bg-emerald-500/10">
                  <UserPlus className="w-5 h-5 text-emerald-400" />
                </div>
                <div>
                  <p className="text-2xl font-bold text-white">{stats.today}</p>
                  <p className="text-xs text-gray-500">Today</p>
                </div>
              </div>
            </Card>
            <Card className="p-4">
              <div className="flex items-center gap-3">
                <div className="p-2 rounded-lg bg-purple-500/10">
                  <TrendingUp className="w-5 h-5 text-purple-400" />
                </div>
                <div>
                  <p className="text-2xl font-bold text-white">{stats.this_week}</p>
                  <p className="text-xs text-gray-500">This Week</p>
                </div>
              </div>
            </Card>
          </div>
        )}

        {/* Only show filters + table if pages are connected */}
        {hasConnectedPages && (
          <>
            {/* Filters */}
            <div className="flex items-center gap-4 mb-6">
              {/* Status Tabs */}
              <div className="flex gap-1 bg-navy-800 rounded-lg p-1">
                {STATUS_TABS.map(tab => (
                  <button
                    key={tab.value}
                    onClick={() => handleStatusChange(tab.value)}
                    className={`px-3 py-1.5 rounded-md text-sm font-medium transition-colors ${
                      statusFilter === tab.value
                        ? 'bg-cyan-500/20 text-cyan-400'
                        : 'text-gray-400 hover:text-white'
                    }`}
                  >
                    {tab.label}
                    {stats?.by_status[tab.value] !== undefined && (
                      <span className="ml-1 text-xs opacity-60">
                        ({stats.by_status[tab.value]})
                      </span>
                    )}
                  </button>
                ))}
              </div>

              {/* Search */}
              <form onSubmit={handleSearch} className="flex-1 flex gap-2">
                <div className="relative flex-1">
                  <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-500" />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={e => setSearchQuery(e.target.value)}
                    placeholder="Search by name..."
                    className="w-full pl-10 pr-8 py-2 bg-navy-800 border border-navy-600 rounded-lg text-white text-sm placeholder-gray-500 focus:outline-none focus:ring-1 focus:ring-cyan-500"
                  />
                  {searchQuery && (
                    <button
                      type="button"
                      onClick={() => { setSearchQuery(''); setPage(1) }}
                      className="absolute right-3 top-1/2 -translate-y-1/2"
                    >
                      <X className="w-4 h-4 text-gray-500 hover:text-white" />
                    </button>
                  )}
                </div>
              </form>
            </div>

            {/* Error */}
            {error && (
              <div className="mb-4 p-3 bg-red-500/10 border border-red-500/30 rounded-lg flex items-center gap-2">
                <AlertCircle className="w-4 h-4 text-red-400" />
                <span className="text-red-400 text-sm">{error}</span>
                <button onClick={() => setError(null)} className="ml-auto">
                  <X className="w-4 h-4 text-red-400" />
                </button>
              </div>
            )}

            {/* Table */}
            {loading ? (
              <div className="flex items-center justify-center py-16">
                <Loader2 className="w-8 h-8 text-cyan-500 animate-spin" />
              </div>
            ) : leads.length === 0 ? (
              <Card className="p-12 text-center">
                <Users className="w-12 h-12 text-gray-600 mx-auto mb-4" />
                <h3 className="text-lg font-semibold text-white mb-2">No Leads Yet</h3>
                <p className="text-gray-400 mb-4">
                  {statusFilter
                    ? 'No leads match the current filter.'
                    : 'No leads have been received yet. Leads will appear here as they come in from your connected pages.'}
                </p>
                {!statusFilter && (
                  <Button
                    variant="secondary"
                    onClick={() => {
                      setShowBackfill(true)
                    }}
                  >
                    <Download className="w-4 h-4 mr-1.5" />
                    Backfill Historical Leads
                  </Button>
                )}
              </Card>
            ) : (
              <>
                <div className="bg-navy-800/50 border border-navy-700 rounded-lg overflow-hidden">
                  <table className="w-full">
                    <thead>
                      <tr className="border-b border-navy-700">
                        <th className="text-left px-4 py-3 text-xs font-medium text-gray-500 uppercase">Name</th>
                        <th className="text-left px-4 py-3 text-xs font-medium text-gray-500 uppercase">Contact</th>
                        <th className="text-left px-4 py-3 text-xs font-medium text-gray-500 uppercase">Form</th>
                        <th className="text-left px-4 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                        <th className="text-left px-4 py-3 text-xs font-medium text-gray-500 uppercase">Created</th>
                        <th className="text-right px-4 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {leads.map(lead => (
                        <>
                          <tr
                            key={lead.id}
                            className="border-b border-navy-700/50 hover:bg-navy-700/30 cursor-pointer transition-colors"
                            onClick={() => setExpandedLeadId(expandedLeadId === lead.id ? null : lead.id)}
                          >
                            <td className="px-4 py-3">
                              <span className="text-white font-medium">
                                {lead.full_name || `${lead.first_name || ''} ${lead.last_name || ''}`.trim() || '-'}
                              </span>
                            </td>
                            <td className="px-4 py-3">
                              <div className="flex flex-col gap-0.5">
                                {lead.phone_number && (
                                  <span className="text-sm text-gray-300 flex items-center gap-1">
                                    <Phone className="w-3 h-3" />
                                    {lead.phone_number}
                                  </span>
                                )}
                                {lead.email && (
                                  <span className="text-sm text-gray-400 flex items-center gap-1">
                                    <Mail className="w-3 h-3" />
                                    {lead.email}
                                  </span>
                                )}
                              </div>
                            </td>
                            <td className="px-4 py-3">
                              <span className="text-sm text-gray-400">{lead.form_name || '-'}</span>
                            </td>
                            <td className="px-4 py-3">
                              <span className={`inline-flex px-2 py-0.5 rounded text-xs font-medium border ${STATUS_COLORS[lead.status] || STATUS_COLORS.new}`}>
                                {lead.status}
                              </span>
                            </td>
                            <td className="px-4 py-3">
                              <span className="text-sm text-gray-400">{formatDate(lead.created_time)}</span>
                            </td>
                            <td className="px-4 py-3 text-right">
                              <div className="flex items-center justify-end gap-1">
                                {lead.status !== 'promoted' && lead.status !== 'archived' && (
                                  <button
                                    onClick={e => { e.stopPropagation(); setPromoteLeadId(lead.id) }}
                                    className="p-1.5 rounded hover:bg-navy-600 transition-colors"
                                    title="Promote to Dialer"
                                  >
                                    <ArrowUpRight className="w-4 h-4 text-cyan-400" />
                                  </button>
                                )}
                              </div>
                            </td>
                          </tr>

                          {/* Expanded Detail */}
                          {expandedLeadId === lead.id && (
                            <tr key={`${lead.id}-detail`}>
                              <td colSpan={6} className="px-4 py-4 bg-navy-800/30">
                                <div className="grid grid-cols-3 gap-4 text-sm">
                                  <div>
                                    <h4 className="text-gray-500 font-medium mb-2">Location</h4>
                                    {(lead.city || lead.state || lead.zip_code) ? (
                                      <span className="text-gray-300 flex items-center gap-1">
                                        <MapPin className="w-3 h-3" />
                                        {[lead.city, lead.state, lead.zip_code].filter(Boolean).join(', ')}
                                      </span>
                                    ) : (
                                      <span className="text-gray-600">-</span>
                                    )}
                                  </div>
                                  <div>
                                    <h4 className="text-gray-500 font-medium mb-2">Campaign</h4>
                                    <p className="text-gray-300">{lead.campaign_name || '-'}</p>
                                    <p className="text-gray-500 text-xs mt-0.5">
                                      {lead.platform === 'ig' ? 'Instagram' : 'Facebook'}
                                      {lead.is_organic && ' (Organic)'}
                                    </p>
                                  </div>
                                  <div>
                                    <h4 className="text-gray-500 font-medium mb-2">Update Status</h4>
                                    <div className="flex gap-1 flex-wrap">
                                      {['contacted', 'qualified', 'archived'].map(s => (
                                        <button
                                          key={s}
                                          onClick={() => handleUpdateStatus(lead.id, s)}
                                          disabled={lead.status === s}
                                          className={`px-2 py-1 rounded text-xs font-medium border transition-colors ${
                                            lead.status === s
                                              ? 'opacity-50 cursor-not-allowed'
                                              : 'hover:opacity-80 cursor-pointer'
                                          } ${STATUS_COLORS[s]}`}
                                        >
                                          {s}
                                        </button>
                                      ))}
                                    </div>
                                  </div>
                                  {lead.form_responses && Object.keys(lead.form_responses).length > 0 && (
                                    <div className="col-span-3">
                                      <h4 className="text-gray-500 font-medium mb-2">Form Responses</h4>
                                      <div className="grid grid-cols-2 gap-2">
                                        {Object.entries(lead.form_responses).map(([key, value]) => (
                                          <div key={key} className="bg-navy-800 rounded px-3 py-2">
                                            <span className="text-gray-500 text-xs">{key.replace(/_/g, ' ')}</span>
                                            <p className="text-gray-300 text-sm">{String(value)}</p>
                                          </div>
                                        ))}
                                      </div>
                                    </div>
                                  )}
                                </div>
                              </td>
                            </tr>
                          )}
                        </>
                      ))}
                    </tbody>
                  </table>
                </div>

                {/* Pagination */}
                {totalPages > 1 && (
                  <div className="flex items-center justify-between mt-4">
                    <span className="text-sm text-gray-500">
                      Showing {(page - 1) * PER_PAGE + 1}–{Math.min(page * PER_PAGE, total)} of {total}
                    </span>
                    <div className="flex gap-2">
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => setPage(p => Math.max(1, p - 1))}
                        disabled={page <= 1}
                      >
                        <ChevronLeft className="w-4 h-4" />
                      </Button>
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => setPage(p => Math.min(totalPages, p + 1))}
                        disabled={page >= totalPages}
                      >
                        <ChevronRight className="w-4 h-4" />
                      </Button>
                    </div>
                  </div>
                )}
              </>
            )}
          </>
        )}
      </div>

      {/* Promote Modal */}
      {promoteLeadId && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
          <Card className="w-full max-w-md p-6">
            <h3 className="text-lg font-semibold text-white mb-4">Promote to Power Dialer</h3>
            <div className="mb-4">
              <label className="block text-sm text-gray-400 mb-1">Facility Name (optional)</label>
              <input
                type="text"
                value={promoteFacility}
                onChange={e => setPromoteFacility(e.target.value)}
                placeholder="e.g., Wellness Haven Recovery"
                className="w-full px-3 py-2 bg-navy-800 border border-navy-600 rounded-lg text-white text-sm placeholder-gray-500 focus:outline-none focus:ring-1 focus:ring-cyan-500"
              />
            </div>
            <div className="flex gap-3">
              <Button
                variant="tertiary"
                className="flex-1"
                onClick={() => { setPromoteLeadId(null); setPromoteFacility('') }}
              >
                Cancel
              </Button>
              <Button
                variant="glow"
                className="flex-1"
                onClick={handlePromote}
                isLoading={promoting}
              >
                Promote
              </Button>
            </div>
          </Card>
        </div>
      )}

      {/* Backfill Modal */}
      {showBackfill && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm">
          <Card className="w-full max-w-md mx-4 p-6">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-semibold text-white">Backfill Historical Leads</h3>
              <button
                onClick={() => { setShowBackfill(false); setBackfillSuccess(false) }}
                className="p-1 rounded-lg text-gray-400 hover:text-white hover:bg-navy-700/50"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {backfillSuccess ? (
              <div className="text-center py-6">
                <CheckCircle2 className="w-12 h-12 text-emerald-400 mx-auto mb-3" />
                <p className="text-white font-medium">Backfill Started</p>
                <p className="text-gray-400 text-sm mt-1">Leads will appear shortly as they are imported.</p>
              </div>
            ) : (
              <>
                <p className="text-gray-400 text-sm mb-4">
                  Import historical leads from a connected page. Leave dates empty to fetch all available leads.
                </p>

                <div className="space-y-3 mb-5">
                  <div>
                    <label className="block text-xs text-gray-500 mb-1">Page</label>
                    <select
                      value={backfillPageId}
                      onChange={e => setBackfillPageId(e.target.value)}
                      className="w-full px-3 py-2 bg-navy-800 border border-navy-600 rounded-lg text-white text-sm focus:outline-none focus:ring-1 focus:ring-cyan-500"
                    >
                      {connectedPages.length === 0 && (
                        <option value="">No pages connected</option>
                      )}
                      {connectedPages.map(p => (
                        <option key={p.page_id} value={p.page_id}>
                          {p.page_name || p.page_id}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs text-gray-500 mb-1">Since Date (optional)</label>
                      <input
                        type="date"
                        value={backfillSince}
                        onChange={e => setBackfillSince(e.target.value)}
                        className="w-full px-3 py-2 bg-navy-800 border border-navy-600 rounded-lg text-white text-sm focus:outline-none focus:ring-1 focus:ring-cyan-500"
                      />
                    </div>
                    <div>
                      <label className="block text-xs text-gray-500 mb-1">Until Date (optional)</label>
                      <input
                        type="date"
                        value={backfillUntil}
                        onChange={e => setBackfillUntil(e.target.value)}
                        className="w-full px-3 py-2 bg-navy-800 border border-navy-600 rounded-lg text-white text-sm focus:outline-none focus:ring-1 focus:ring-cyan-500"
                      />
                    </div>
                  </div>
                </div>

                <div className="flex gap-3">
                  <Button
                    variant="tertiary"
                    className="flex-1"
                    onClick={() => setShowBackfill(false)}
                  >
                    Cancel
                  </Button>
                  <Button
                    variant="glow"
                    className="flex-1 flex items-center justify-center gap-2"
                    onClick={handleBackfill}
                    disabled={!backfillPageId || backfilling}
                    isLoading={backfilling}
                  >
                    {!backfilling && (
                      <>
                        <Download className="w-4 h-4" />
                        Start Backfill
                      </>
                    )}
                  </Button>
                </div>
              </>
            )}
          </Card>
        </div>
      )}
    </div>
  )
}
