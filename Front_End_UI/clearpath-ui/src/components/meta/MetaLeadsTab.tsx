/**
 * MetaLeadsTab — Leads tab for the Meta Ads Dashboard
 *
 * Self-contained component that manages its own state and API calls via saasApi.
 * Styled to match the Meta Ads dashboard design language (gradient cards, cyan accents, etc.)
 */
import { useEffect, useState, useCallback, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button } from '../ui/Button'
import { saasApi } from '../../services/saasApi'
import type { MetaLead } from '../../services/saasApi'
import {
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
  Search,
  X,
  RefreshCw,
  Download,
  CheckCircle2,
  Globe,
  Settings,
  UserCheck,
  Clock,
  FileText,
} from 'lucide-react'

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const STATUS_TABS = [
  { value: '', label: 'All' },
  { value: 'new', label: 'New' },
  { value: 'contacted', label: 'Contacted' },
  { value: 'qualified', label: 'Qualified' },
  { value: 'promoted', label: 'Promoted' },
  { value: 'archived', label: 'Archived' },
]

const STATUS_COLORS: Record<string, string> = {
  new: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30',
  contacted: 'bg-yellow-500/15 text-yellow-300 border-yellow-500/30',
  qualified: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  promoted: 'bg-purple-500/15 text-purple-300 border-purple-500/30',
  archived: 'bg-gray-500/15 text-gray-400 border-gray-500/30',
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

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export const MetaLeadsTab = () => {
  const navigate = useNavigate()

  // Core state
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

  // Backfill modal
  const [showBackfill, setShowBackfill] = useState(false)
  const [backfillSince, setBackfillSince] = useState('')
  const [backfillUntil, setBackfillUntil] = useState('')
  const [backfillPageId, setBackfillPageId] = useState('')
  const [backfilling, setBackfilling] = useState(false)
  const [backfillSuccess, setBackfillSuccess] = useState(false)

  // Auto-refresh
  const [lastRefresh, setLastRefresh] = useState<Date>(new Date())
  const [newLeadsAvailable, setNewLeadsAvailable] = useState(false)
  const prevTotalRef = useRef<number | null>(null)

  const PER_PAGE = 25

  // -------------------------------------------------------------------------
  // Data fetching
  // -------------------------------------------------------------------------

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
      setLastRefresh(new Date())
      setNewLeadsAvailable(false)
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
      // Check for new leads (auto-refresh detection)
      if (prevTotalRef.current !== null && data.total > prevTotalRef.current) {
        setNewLeadsAvailable(true)
      }
      prevTotalRef.current = data.total
    } catch {
      // Stats are non-critical
    }
  }, [])

  useEffect(() => { loadConnectedPages() }, [loadConnectedPages])
  useEffect(() => { loadLeads() }, [loadLeads])
  useEffect(() => { loadStats() }, [loadStats])

  // Poll for new leads every 60 seconds
  useEffect(() => {
    const interval = setInterval(loadStats, 60_000)
    return () => clearInterval(interval)
  }, [loadStats])

  // -------------------------------------------------------------------------
  // Handlers
  // -------------------------------------------------------------------------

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

  // -------------------------------------------------------------------------
  // Helpers
  // -------------------------------------------------------------------------

  const formatDate = (dateStr: string | null) => {
    if (!dateStr) return '-'
    return new Date(dateStr).toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
    })
  }

  const timeSince = (date: Date) => {
    const seconds = Math.floor((new Date().getTime() - date.getTime()) / 1000)
    if (seconds < 60) return 'just now'
    const minutes = Math.floor(seconds / 60)
    if (minutes < 60) return `${minutes}m ago`
    const hours = Math.floor(minutes / 60)
    return `${hours}h ago`
  }

  const conversionRate = stats && stats.total > 0
    ? ((stats.by_status?.promoted || 0) / stats.total * 100).toFixed(1)
    : '0.0'

  const hasConnectedPages = connectedPages.length > 0

  // -------------------------------------------------------------------------
  // Render
  // -------------------------------------------------------------------------

  return (
    <div className="space-y-6">

      {/* ── Connected Pages Bar ──────────────────────────────────────────── */}
      {!pagesLoading && (
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/10 p-5 shadow-lg shadow-cyan-500/5">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-cyan-500/20 to-blue-500/20 flex items-center justify-center border border-cyan-500/30">
                <Globe className="w-5 h-5 text-cyan-400" />
              </div>
              <div>
                <h3 className="text-lg font-bold text-white">Connected Pages</h3>
                <p className="text-xs text-gray-500">{connectedPages.length} page{connectedPages.length !== 1 ? 's' : ''} active</p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              {hasConnectedPages && (
                <button
                  onClick={() => setShowBackfill(true)}
                  className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-cyan-400 bg-cyan-500/10 hover:bg-cyan-500/20 border border-cyan-500/20 rounded-xl transition-colors"
                >
                  <Download className="w-3.5 h-3.5" />
                  Backfill
                </button>
              )}
              <button
                onClick={() => navigate('/saas/meta-pages')}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-gray-400 hover:text-white bg-navy-700/50 hover:bg-navy-700 border border-navy-600/50 rounded-xl transition-colors"
              >
                <Settings className="w-3.5 h-3.5" />
                Manage
              </button>
            </div>
          </div>

          {hasConnectedPages ? (
            <div className="flex flex-wrap gap-3">
              {connectedPages.map(p => (
                <div
                  key={p.page_id}
                  className="flex items-center gap-2.5 px-4 py-2.5 bg-navy-700/40 border border-navy-600/50 rounded-xl hover:border-cyan-500/20 transition-colors"
                >
                  <div className="w-7 h-7 rounded-lg bg-gradient-to-br from-cyan-500/20 to-blue-500/20 flex items-center justify-center border border-cyan-500/20">
                    <Globe className="w-3.5 h-3.5 text-cyan-400" />
                  </div>
                  <span className="text-sm text-white font-medium">{p.page_name || p.page_id}</span>
                  {p.is_subscribed ? (
                    <span className="px-2 py-0.5 text-[10px] font-semibold rounded-full bg-emerald-500/15 text-emerald-400 border border-emerald-500/30">Live</span>
                  ) : p.subscription_error ? (
                    <span className="px-2 py-0.5 text-[10px] font-semibold rounded-full bg-red-500/15 text-red-400 border border-red-500/30">Error</span>
                  ) : (
                    <span className="px-2 py-0.5 text-[10px] font-semibold rounded-full bg-yellow-500/15 text-yellow-400 border border-yellow-500/30">Pending</span>
                  )}
                  {p.leads_count > 0 && (
                    <span className="text-xs text-gray-500">{p.leads_count.toLocaleString()}</span>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <div className="text-center py-6">
              <Globe className="w-10 h-10 text-gray-600 mx-auto mb-3" />
              <h3 className="text-white font-medium mb-1">No Pages Connected</h3>
              <p className="text-gray-400 text-sm mb-4">Connect a Facebook Page with lead forms to start receiving leads.</p>
              <Button variant="glow" size="sm" onClick={() => navigate('/saas/meta-pages')}>
                Connect Pages
              </Button>
            </div>
          )}
        </div>
      )}

      {/* ── KPI Stat Cards ───────────────────────────────────────────────── */}
      {stats && hasConnectedPages && (
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-4">
          {/* Total Leads */}
          <div className="bg-gradient-to-br from-navy-800/80 to-navy-900/80 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/20 p-5 shadow-lg shadow-cyan-500/5">
            <div className="flex items-center gap-3 mb-3">
              <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-cyan-500/20 to-blue-500/20 flex items-center justify-center border border-cyan-500/30">
                <Users className="w-5 h-5 text-cyan-400" />
              </div>
              <span className="text-xs font-bold text-cyan-400 uppercase tracking-wider">Total</span>
            </div>
            <p className="text-2xl font-bold bg-gradient-to-r from-white via-cyan-100 to-blue-100 bg-clip-text text-transparent">
              {stats.total.toLocaleString()}
            </p>
          </div>

          {/* New (unworked) */}
          <div className="bg-gradient-to-br from-navy-800/80 to-navy-900/80 backdrop-blur-xl rounded-2xl border-2 border-blue-500/20 p-5 shadow-lg shadow-blue-500/5">
            <div className="flex items-center gap-3 mb-3">
              <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-blue-500/20 to-indigo-500/20 flex items-center justify-center border border-blue-500/30">
                <UserPlus className="w-5 h-5 text-blue-400" />
              </div>
              <span className="text-xs font-bold text-blue-400 uppercase tracking-wider">New</span>
            </div>
            <p className="text-2xl font-bold text-white">
              {(stats.by_status?.new || 0).toLocaleString()}
            </p>
          </div>

          {/* Today */}
          <div className="bg-gradient-to-br from-navy-800/80 to-navy-900/80 backdrop-blur-xl rounded-2xl border-2 border-emerald-500/20 p-5 shadow-lg shadow-emerald-500/5">
            <div className="flex items-center gap-3 mb-3">
              <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-emerald-500/20 to-green-500/20 flex items-center justify-center border border-emerald-500/30">
                <Clock className="w-5 h-5 text-emerald-400" />
              </div>
              <span className="text-xs font-bold text-emerald-400 uppercase tracking-wider">Today</span>
            </div>
            <p className="text-2xl font-bold text-white">{stats.today.toLocaleString()}</p>
          </div>

          {/* This Week */}
          <div className="bg-gradient-to-br from-navy-800/80 to-navy-900/80 backdrop-blur-xl rounded-2xl border-2 border-purple-500/20 p-5 shadow-lg shadow-purple-500/5">
            <div className="flex items-center gap-3 mb-3">
              <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-purple-500/20 to-fuchsia-500/20 flex items-center justify-center border border-purple-500/30">
                <TrendingUp className="w-5 h-5 text-purple-400" />
              </div>
              <span className="text-xs font-bold text-purple-400 uppercase tracking-wider">This Week</span>
            </div>
            <p className="text-2xl font-bold text-white">{stats.this_week.toLocaleString()}</p>
          </div>

          {/* Conversion Rate */}
          <div className="bg-gradient-to-br from-navy-800/80 to-navy-900/80 backdrop-blur-xl rounded-2xl border-2 border-amber-500/20 p-5 shadow-lg shadow-amber-500/5">
            <div className="flex items-center gap-3 mb-3">
              <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-amber-500/20 to-orange-500/20 flex items-center justify-center border border-amber-500/30">
                <UserCheck className="w-5 h-5 text-amber-400" />
              </div>
              <span className="text-xs font-bold text-amber-400 uppercase tracking-wider">Promoted</span>
            </div>
            <p className="text-2xl font-bold text-white">{conversionRate}%</p>
          </div>
        </div>
      )}

      {/* ── Filters & Search ─────────────────────────────────────────────── */}
      {hasConnectedPages && (
        <div className="flex items-center gap-4 flex-wrap">
          {/* Status filter tabs */}
          <div className="flex gap-1 bg-navy-800/50 p-1 rounded-2xl border border-cyan-500/20">
            {STATUS_TABS.map(tab => (
              <button
                key={tab.value}
                onClick={() => handleStatusChange(tab.value)}
                className={`px-4 py-2 rounded-xl text-sm font-semibold transition-all ${
                  statusFilter === tab.value
                    ? 'bg-gradient-to-r from-cyan-500/30 to-blue-500/30 text-cyan-300 border border-cyan-500/40 shadow-lg shadow-cyan-500/10'
                    : 'text-gray-400 hover:text-white hover:bg-navy-700/50 border border-transparent'
                }`}
              >
                {tab.label}
                {stats?.by_status[tab.value] !== undefined && (
                  <span className="ml-1.5 text-xs opacity-60">
                    {stats.by_status[tab.value]}
                  </span>
                )}
              </button>
            ))}
          </div>

          {/* Search */}
          <form onSubmit={handleSearch} className="flex-1 min-w-[200px]">
            <div className="relative">
              <Search className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-500" />
              <input
                type="text"
                value={searchQuery}
                onChange={e => setSearchQuery(e.target.value)}
                placeholder="Search by name..."
                className="w-full pl-10 pr-8 py-2.5 bg-navy-800/50 border border-cyan-500/20 rounded-2xl text-white text-sm placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-cyan-500/30 focus:border-cyan-500/40 transition-all"
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => { setSearchQuery(''); setPage(1) }}
                  className="absolute right-3.5 top-1/2 -translate-y-1/2"
                >
                  <X className="w-4 h-4 text-gray-500 hover:text-white transition-colors" />
                </button>
              )}
            </div>
          </form>

          {/* Refresh button with auto-refresh indicator */}
          <div className="flex items-center gap-2">
            {newLeadsAvailable && (
              <button
                onClick={() => { loadLeads(); loadStats() }}
                className="flex items-center gap-1.5 px-3 py-2 text-xs font-semibold text-cyan-300 bg-cyan-500/15 border border-cyan-500/30 rounded-xl animate-pulse hover:animate-none hover:bg-cyan-500/25 transition-colors"
              >
                <UserPlus className="w-3.5 h-3.5" />
                New leads
              </button>
            )}
            <button
              onClick={() => { loadLeads(); loadStats() }}
              className="p-2.5 rounded-xl text-gray-400 hover:text-white hover:bg-navy-700/50 border border-transparent hover:border-navy-600/50 transition-all"
              title={`Last updated ${timeSince(lastRefresh)}`}
            >
              <RefreshCw className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}

      {/* ── Error ────────────────────────────────────────────────────────── */}
      {error && (
        <div className="p-4 bg-red-500/10 border border-red-500/30 rounded-2xl flex items-center gap-3">
          <AlertCircle className="w-5 h-5 text-red-400 shrink-0" />
          <span className="text-red-400 text-sm flex-1">{error}</span>
          <button onClick={() => setError(null)} className="p-1 rounded-lg hover:bg-red-500/10 transition-colors">
            <X className="w-4 h-4 text-red-400" />
          </button>
        </div>
      )}

      {/* ── Leads Table ──────────────────────────────────────────────────── */}
      {hasConnectedPages && (
        <>
          {loading ? (
            <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 rounded-2xl border-2 border-cyan-500/10 p-16 text-center">
              <div className="inline-block animate-spin rounded-full h-8 w-8 border-b-2 border-cyan-500 mb-3"></div>
              <p className="text-gray-400 text-sm">Loading leads...</p>
            </div>
          ) : leads.length === 0 ? (
            <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 rounded-2xl border-2 border-cyan-500/10 p-16 text-center">
              <div className="w-16 h-16 rounded-2xl bg-gradient-to-br from-cyan-500/10 to-blue-500/10 flex items-center justify-center border border-cyan-500/20 mx-auto mb-4">
                <Users className="w-8 h-8 text-gray-500" />
              </div>
              <h3 className="text-lg font-bold text-white mb-2">
                {statusFilter ? 'No Matching Leads' : 'No Leads Yet'}
              </h3>
              <p className="text-gray-400 text-sm mb-5 max-w-sm mx-auto">
                {statusFilter
                  ? 'No leads match the current filter. Try a different status or clear the search.'
                  : 'Your lead forms are active — leads will appear here as they come in from your connected pages.'}
              </p>
              {!statusFilter && (
                <button
                  onClick={() => setShowBackfill(true)}
                  className="inline-flex items-center gap-2 px-5 py-2.5 text-sm font-semibold text-cyan-300 bg-cyan-500/15 border border-cyan-500/30 rounded-xl hover:bg-cyan-500/25 transition-colors"
                >
                  <Download className="w-4 h-4" />
                  Backfill Historical Leads
                </button>
              )}
            </div>
          ) : (
            <>
              {/* Section header */}
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-cyan-500/20 to-blue-500/20 flex items-center justify-center border border-cyan-500/30">
                    <FileText className="w-5 h-5 text-cyan-400" />
                  </div>
                  <div>
                    <h3 className="text-lg font-bold text-white">Lead Records</h3>
                    <p className="text-xs text-gray-500">{total.toLocaleString()} total</p>
                  </div>
                </div>
              </div>

              {/* Table */}
              <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/10 overflow-hidden shadow-lg shadow-cyan-500/5">
                <table className="w-full">
                  <thead>
                    <tr className="bg-gradient-to-r from-cyan-500/10 to-blue-500/10 border-b border-cyan-500/20">
                      <th className="text-left px-5 py-3.5 text-xs font-bold text-cyan-400 uppercase tracking-wider">Name</th>
                      <th className="text-left px-5 py-3.5 text-xs font-bold text-cyan-400 uppercase tracking-wider">Contact</th>
                      <th className="text-left px-5 py-3.5 text-xs font-bold text-cyan-400 uppercase tracking-wider">Form</th>
                      <th className="text-left px-5 py-3.5 text-xs font-bold text-cyan-400 uppercase tracking-wider">Status</th>
                      <th className="text-left px-5 py-3.5 text-xs font-bold text-cyan-400 uppercase tracking-wider">Created</th>
                      <th className="text-right px-5 py-3.5 text-xs font-bold text-cyan-400 uppercase tracking-wider">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-navy-500/20">
                    {leads.map(lead => (
                      <LeadRow
                        key={lead.id}
                        lead={lead}
                        isExpanded={expandedLeadId === lead.id}
                        onToggle={() => setExpandedLeadId(expandedLeadId === lead.id ? null : lead.id)}
                        onPromote={() => setPromoteLeadId(lead.id)}
                        onStatusChange={handleUpdateStatus}
                        formatDate={formatDate}
                      />
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Pagination */}
              {totalPages > 1 && (
                <div className="flex items-center justify-between">
                  <span className="text-sm text-gray-500">
                    Showing {((page - 1) * PER_PAGE + 1).toLocaleString()}–{Math.min(page * PER_PAGE, total).toLocaleString()} of {total.toLocaleString()}
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => setPage(p => Math.max(1, p - 1))}
                      disabled={page <= 1}
                      className="p-2 rounded-xl border border-navy-600/50 text-gray-400 hover:text-white hover:bg-navy-700/50 disabled:opacity-30 disabled:cursor-not-allowed transition-all"
                    >
                      <ChevronLeft className="w-4 h-4" />
                    </button>
                    <span className="text-sm text-gray-400 px-2">
                      {page} / {totalPages}
                    </span>
                    <button
                      onClick={() => setPage(p => Math.min(totalPages, p + 1))}
                      disabled={page >= totalPages}
                      className="p-2 rounded-xl border border-navy-600/50 text-gray-400 hover:text-white hover:bg-navy-700/50 disabled:opacity-30 disabled:cursor-not-allowed transition-all"
                    >
                      <ChevronRight className="w-4 h-4" />
                    </button>
                  </div>
                </div>
              )}
            </>
          )}
        </>
      )}

      {/* ── Promote Modal ────────────────────────────────────────────────── */}
      {promoteLeadId && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-sm flex items-center justify-center z-50">
          <div className="bg-gradient-to-br from-navy-800 to-navy-900 border-2 border-cyan-500/20 rounded-2xl w-full max-w-md mx-4 p-6 shadow-2xl shadow-cyan-500/10">
            <h3 className="text-lg font-bold text-white mb-4">Promote to Power Dialer</h3>
            <div className="mb-5">
              <label className="block text-xs font-bold text-cyan-400 uppercase tracking-wider mb-1.5">Facility Name (optional)</label>
              <input
                type="text"
                value={promoteFacility}
                onChange={e => setPromoteFacility(e.target.value)}
                placeholder="e.g., Wellness Haven Recovery"
                className="w-full px-4 py-2.5 bg-navy-700/50 border border-cyan-500/20 rounded-xl text-white text-sm placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-cyan-500/30 focus:border-cyan-500/40 transition-all"
              />
            </div>
            <div className="flex gap-3">
              <button
                onClick={() => { setPromoteLeadId(null); setPromoteFacility('') }}
                className="flex-1 px-4 py-2.5 text-sm font-semibold text-gray-400 hover:text-white bg-navy-700/50 border border-navy-600/50 rounded-xl hover:bg-navy-700 transition-colors"
              >
                Cancel
              </button>
              <Button
                variant="glow"
                className="flex-1"
                onClick={handlePromote}
                isLoading={promoting}
              >
                Promote
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* ── Backfill Modal ───────────────────────────────────────────────── */}
      {showBackfill && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm">
          <div className="bg-gradient-to-br from-navy-800 to-navy-900 border-2 border-cyan-500/20 rounded-2xl w-full max-w-md mx-4 p-6 shadow-2xl shadow-cyan-500/10">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-bold text-white">Backfill Historical Leads</h3>
              <button
                onClick={() => { setShowBackfill(false); setBackfillSuccess(false) }}
                className="p-1.5 rounded-xl text-gray-400 hover:text-white hover:bg-navy-700/50 transition-colors"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {backfillSuccess ? (
              <div className="text-center py-8">
                <div className="w-16 h-16 rounded-2xl bg-gradient-to-br from-emerald-500/20 to-green-500/20 flex items-center justify-center border border-emerald-500/30 mx-auto mb-4">
                  <CheckCircle2 className="w-8 h-8 text-emerald-400" />
                </div>
                <p className="text-white font-bold text-lg">Backfill Started</p>
                <p className="text-gray-400 text-sm mt-1">Leads will appear as they are imported.</p>
              </div>
            ) : (
              <>
                <p className="text-gray-400 text-sm mb-5">
                  Import historical leads from a connected page. Leave dates empty to fetch all available leads (up to 90 days).
                </p>

                <div className="space-y-4 mb-6">
                  <div>
                    <label className="block text-xs font-bold text-cyan-400 uppercase tracking-wider mb-1.5">Page</label>
                    <select
                      value={backfillPageId}
                      onChange={e => setBackfillPageId(e.target.value)}
                      className="w-full px-4 py-2.5 bg-navy-700/50 border border-cyan-500/20 rounded-xl text-white text-sm focus:outline-none focus:ring-2 focus:ring-cyan-500/30 focus:border-cyan-500/40 transition-all"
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
                      <label className="block text-xs font-bold text-cyan-400 uppercase tracking-wider mb-1.5">Since Date</label>
                      <input
                        type="date"
                        value={backfillSince}
                        onChange={e => setBackfillSince(e.target.value)}
                        className="w-full px-4 py-2.5 bg-navy-700/50 border border-cyan-500/20 rounded-xl text-white text-sm focus:outline-none focus:ring-2 focus:ring-cyan-500/30 focus:border-cyan-500/40 transition-all"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-bold text-cyan-400 uppercase tracking-wider mb-1.5">Until Date</label>
                      <input
                        type="date"
                        value={backfillUntil}
                        onChange={e => setBackfillUntil(e.target.value)}
                        className="w-full px-4 py-2.5 bg-navy-700/50 border border-cyan-500/20 rounded-xl text-white text-sm focus:outline-none focus:ring-2 focus:ring-cyan-500/30 focus:border-cyan-500/40 transition-all"
                      />
                    </div>
                  </div>
                </div>

                <div className="flex gap-3">
                  <button
                    onClick={() => setShowBackfill(false)}
                    className="flex-1 px-4 py-2.5 text-sm font-semibold text-gray-400 hover:text-white bg-navy-700/50 border border-navy-600/50 rounded-xl hover:bg-navy-700 transition-colors"
                  >
                    Cancel
                  </button>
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
          </div>
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// LeadRow sub-component
// ---------------------------------------------------------------------------

interface LeadRowProps {
  lead: MetaLead
  isExpanded: boolean
  onToggle: () => void
  onPromote: () => void
  onStatusChange: (leadId: number, status: string) => void
  formatDate: (d: string | null) => string
}

const LeadRow = ({ lead, isExpanded, onToggle, onPromote, onStatusChange, formatDate }: LeadRowProps) => {
  const name = lead.full_name || `${lead.first_name || ''} ${lead.last_name || ''}`.trim() || '-'

  return (
    <>
      <tr
        className="hover:bg-cyan-500/5 cursor-pointer transition-colors"
        onClick={onToggle}
      >
        <td className="px-5 py-3.5">
          <span className="text-white font-medium">{name}</span>
        </td>
        <td className="px-5 py-3.5">
          <div className="flex flex-col gap-0.5">
            {lead.phone_number && (
              <a
                href={`tel:${lead.phone_number}`}
                onClick={e => e.stopPropagation()}
                className="text-sm text-gray-300 hover:text-cyan-400 flex items-center gap-1.5 transition-colors"
              >
                <Phone className="w-3 h-3" />
                {lead.phone_number}
              </a>
            )}
            {lead.email && (
              <a
                href={`mailto:${lead.email}`}
                onClick={e => e.stopPropagation()}
                className="text-sm text-gray-400 hover:text-cyan-400 flex items-center gap-1.5 transition-colors"
              >
                <Mail className="w-3 h-3" />
                {lead.email}
              </a>
            )}
          </div>
        </td>
        <td className="px-5 py-3.5">
          <span className="text-sm text-gray-400">{lead.form_name || '-'}</span>
        </td>
        <td className="px-5 py-3.5">
          <span className={`inline-flex px-3 py-1 rounded-full text-xs font-semibold border ${STATUS_COLORS[lead.status] || STATUS_COLORS.new}`}>
            {lead.status}
          </span>
        </td>
        <td className="px-5 py-3.5">
          <span className="text-sm text-gray-400">{formatDate(lead.created_time)}</span>
        </td>
        <td className="px-5 py-3.5 text-right">
          {lead.status !== 'promoted' && lead.status !== 'archived' && (
            <button
              onClick={e => { e.stopPropagation(); onPromote() }}
              className="p-2 rounded-xl hover:bg-cyan-500/10 border border-transparent hover:border-cyan-500/20 transition-all"
              title="Promote to Dialer"
            >
              <ArrowUpRight className="w-4 h-4 text-cyan-400" />
            </button>
          )}
        </td>
      </tr>

      {/* Expanded Detail */}
      {isExpanded && (
        <tr>
          <td colSpan={6} className="px-5 py-5 bg-navy-800/40 border-t border-navy-600/30">
            <div className="grid grid-cols-3 gap-6 text-sm">
              <div>
                <h4 className="text-xs font-bold text-cyan-400 uppercase tracking-wider mb-2">Location</h4>
                {(lead.city || lead.state || lead.zip_code) ? (
                  <span className="text-gray-300 flex items-center gap-1.5">
                    <MapPin className="w-3.5 h-3.5 text-cyan-500/50" />
                    {[lead.city, lead.state, lead.zip_code].filter(Boolean).join(', ')}
                  </span>
                ) : (
                  <span className="text-gray-600">No location data</span>
                )}
              </div>
              <div>
                <h4 className="text-xs font-bold text-cyan-400 uppercase tracking-wider mb-2">Campaign</h4>
                <p className="text-gray-300">{lead.campaign_name || '-'}</p>
                <p className="text-gray-500 text-xs mt-1">
                  {lead.platform === 'ig' ? 'Instagram' : 'Facebook'}
                  {lead.is_organic && ' (Organic)'}
                </p>
              </div>
              <div>
                <h4 className="text-xs font-bold text-cyan-400 uppercase tracking-wider mb-2">Update Status</h4>
                <div className="flex gap-1.5 flex-wrap">
                  {['contacted', 'qualified', 'archived'].map(s => (
                    <button
                      key={s}
                      onClick={() => onStatusChange(lead.id, s)}
                      disabled={lead.status === s}
                      className={`px-2.5 py-1 rounded-lg text-xs font-semibold border transition-all ${
                        lead.status === s
                          ? 'opacity-40 cursor-not-allowed'
                          : 'hover:opacity-80 cursor-pointer active:scale-95'
                      } ${STATUS_COLORS[s]}`}
                    >
                      {s}
                    </button>
                  ))}
                </div>
              </div>
              {lead.form_responses && Object.keys(lead.form_responses).length > 0 && (
                <div className="col-span-3">
                  <h4 className="text-xs font-bold text-cyan-400 uppercase tracking-wider mb-2">Form Responses</h4>
                  <div className="grid grid-cols-2 gap-2">
                    {Object.entries(lead.form_responses).map(([key, value]) => (
                      <div key={key} className="bg-navy-700/40 border border-navy-600/30 rounded-xl px-3.5 py-2.5">
                        <span className="text-gray-500 text-xs capitalize">{key.replace(/_/g, ' ')}</span>
                        <p className="text-gray-300 text-sm mt-0.5">{String(value)}</p>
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
  )
}
