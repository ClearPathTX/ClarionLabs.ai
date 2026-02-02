import { useState, useEffect, useCallback, useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import { Search, Phone, CheckCircle, XCircle, Users, BarChart3, X, Filter, Calendar, Globe, Megaphone, UserPlus, Eye } from 'lucide-react'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
import { ProfileButton } from '../components/ProfileButton'
import { CreateLeadModal, BulkSelectToolbar, BulkEditModal, LeadPipelineBar, DEFAULT_STAGES } from '../components/crm'
import type { PipelineStage } from '../components/crm'
import { crmApi } from '../services/crmApi'
import { powerDialerLeadsApi } from '../services/powerDialerLeadsApi'
import { formatNumber, formatPercent } from '../lib/utils'
import type { LeadListItem, CRMAnalytics, LeadDetail, BulkUpdateResponse } from '../services/crmApi'
import type { MetaLead, MetaLeadsStats } from '../services/powerDialerLeadsApi'

export const CRM = () => {
  const navigate = useNavigate()

  // Tab state
  const [activeTab, setActiveTab] = useState<'google' | 'meta'>('google')

  // Google Ads Leads state
  const [leads, setLeads] = useState<LeadListItem[]>([])
  const [analytics, setAnalytics] = useState<CRMAnalytics | null>(null)
  const [campaigns, setCampaigns] = useState<{ campaign_id: number; campaign_name: string }[]>([])
  const [searchQuery, setSearchQuery] = useState('')
  const [debouncedSearchQuery, setDebouncedSearchQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState<string>('')
  const [campaignFilter, setCampaignFilter] = useState<number | undefined>(undefined)
  const [vobFilter, setVobFilter] = useState<boolean | undefined>(undefined)
  const [admittedFilter, setAdmittedFilter] = useState<boolean | undefined>(undefined)
  const [dateRange, setDateRange] = useState<number>(0) // 0 = All Time (default)
  const [sourceFilter] = useState<string>('')
  const [currentPage, setCurrentPage] = useState(1)
  const [totalPages, setTotalPages] = useState(1)
  const [totalLeads, setTotalLeads] = useState(0)
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Meta Ads Leads state
  const [metaLeads, setMetaLeads] = useState<MetaLead[]>([])
  const [metaStats, setMetaStats] = useState<MetaLeadsStats | null>(null)
  const [metaSearchQuery, setMetaSearchQuery] = useState('')
  const [debouncedMetaSearchQuery, setDebouncedMetaSearchQuery] = useState('')
  const [metaStatusFilter, setMetaStatusFilter] = useState<string>('')
  const [metaStateFilter, setMetaStateFilter] = useState<string>('')
  const [metaCampaignFilter, setMetaCampaignFilter] = useState<string>('')
  const [metaDateRange, setMetaDateRange] = useState<number>(0)
  const [metaCurrentPage, setMetaCurrentPage] = useState(1)
  const [metaTotalPages, setMetaTotalPages] = useState(1)
  const [metaTotalLeads, setMetaTotalLeads] = useState(0)
  const [isMetaLoading, setIsMetaLoading] = useState(false)
  const [metaError, setMetaError] = useState<string | null>(null)

  // Bulk selection & modals state
  const [selectedLeadIds, setSelectedLeadIds] = useState<Set<number>>(new Set())
  const [showCreateModal, setShowCreateModal] = useState(false)
  const [showBulkEditModal, setShowBulkEditModal] = useState(false)

  // Pipeline stage filter
  const [pipelineStageFilter, setPipelineStageFilter] = useState<string | null>(null)
  const [metaPipelineStageFilter, setMetaPipelineStageFilter] = useState<string | null>(null)


  const pageSize = 50

  // Debounce search query for Google Ads
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearchQuery(searchQuery)
      setCurrentPage(1)
    }, 300)
    return () => clearTimeout(timer)
  }, [searchQuery])

  // Debounce search query for Meta Ads
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedMetaSearchQuery(metaSearchQuery)
      setMetaCurrentPage(1)
    }, 300)
    return () => clearTimeout(timer)
  }, [metaSearchQuery])

  // Load data on mount and when filters change
  useEffect(() => {
    if (activeTab === 'google') {
      loadData()
    }
  }, [activeTab, currentPage, debouncedSearchQuery, statusFilter, campaignFilter, vobFilter, admittedFilter, sourceFilter, dateRange])

  // Load Meta leads when tab is active or filters change
  useEffect(() => {
    if (activeTab === 'meta') {
      loadMetaData()
    }
  }, [activeTab, metaCurrentPage, debouncedMetaSearchQuery, metaStatusFilter, metaStateFilter, metaCampaignFilter, metaDateRange])

  // Load campaigns on mount
  useEffect(() => {
    loadCampaigns()
  }, [])

  const loadCampaigns = async () => {
    try {
      const campaignData = await crmApi.getCampaignROI()
      // Extract unique campaigns with their IDs and names
      const uniqueCampaigns = campaignData.map(c => ({
        campaign_id: c.campaign_id,
        campaign_name: c.campaign_name
      }))
      setCampaigns(uniqueCampaigns)
    } catch (err) {
      console.error('Error loading campaigns:', err)
    }
  }

  const loadData = async () => {
    setIsLoading(true)
    setError(null)

    try {
      // Calculate date filters (0 = All Time, no filter)
      let dateFrom: string | undefined
      let dateTo: string | undefined

      if (dateRange > 0) {
        dateTo = new Date().toISOString()
        dateFrom = new Date(Date.now() - dateRange * 24 * 60 * 60 * 1000).toISOString()
      }

      // Load analytics and leads in parallel
      const [analyticsData, leadsData] = await Promise.all([
        crmApi.getAnalytics(dateFrom, dateTo),
        crmApi.getLeads({
          page: currentPage,
          page_size: pageSize,
          search: debouncedSearchQuery || undefined,
          status: statusFilter || undefined,
          campaign_id: campaignFilter,
          vob_verified: vobFilter,
          admitted: admittedFilter,
          lead_source: sourceFilter || undefined,
          date_from: dateFrom,
          date_to: dateTo,
        })
      ])

      setAnalytics(analyticsData)
      setLeads(leadsData.leads)
      setTotalPages(leadsData.total_pages)
      setTotalLeads(leadsData.total)
    } catch (err) {
      console.error('Error loading CRM data:', err)
      setError('Failed to load CRM data')
    } finally {
      setIsLoading(false)
    }
  }

  const loadMetaData = async () => {
    setIsMetaLoading(true)
    setMetaError(null)

    try {
      // Calculate date filters (0 = All Time, no filter)
      let dateFrom: string | undefined
      let dateTo: string | undefined

      if (metaDateRange > 0) {
        dateTo = new Date().toISOString()
        dateFrom = new Date(Date.now() - metaDateRange * 24 * 60 * 60 * 1000).toISOString()
      }

      // Load stats and leads in parallel
      const [statsData, leadsData] = await Promise.all([
        powerDialerLeadsApi.getStats().catch(() => null),
        powerDialerLeadsApi.getLeads({
          page: metaCurrentPage,
          page_size: pageSize,
          search: debouncedMetaSearchQuery || undefined,
          dialer_status: metaStatusFilter || undefined,
          state: metaStateFilter || undefined,
          campaign_id: metaCampaignFilter || undefined,
          date_from: dateFrom,
          date_to: dateTo,
        })
      ])

      setMetaStats(statsData)
      setMetaLeads(leadsData.leads)
      setMetaTotalPages(leadsData.total_pages)
      setMetaTotalLeads(leadsData.total)
    } catch (err) {
      console.error('Error loading Meta leads data:', err)
      setMetaError('Failed to load Meta Ads leads')
    } finally {
      setIsMetaLoading(false)
    }
  }

  // Calculate active filters count for Google Ads
  const activeFiltersCount = useMemo(() => {
    let count = 0
    if (debouncedSearchQuery) count++
    if (statusFilter) count++
    if (campaignFilter) count++
    if (vobFilter !== undefined) count++
    if (admittedFilter !== undefined) count++
    if (dateRange !== 0) count++ // Count date range if not "All Time"
    return count
  }, [debouncedSearchQuery, statusFilter, campaignFilter, vobFilter, admittedFilter, dateRange])

  // Calculate active filters count for Meta Ads
  const metaActiveFiltersCount = useMemo(() => {
    let count = 0
    if (debouncedMetaSearchQuery) count++
    if (metaStatusFilter) count++
    if (metaStateFilter) count++
    if (metaCampaignFilter) count++
    if (metaDateRange !== 0) count++
    return count
  }, [debouncedMetaSearchQuery, metaStatusFilter, metaStateFilter, metaCampaignFilter, metaDateRange])

  // Calculate pipeline stages for Google Ads leads
  const pipelineStages: PipelineStage[] = useMemo(() => {
    // Map status values to pipeline stages
    const statusMapping: Record<string, string> = {
      'new': 'open',
      'open': 'open',
      'contacted': 'pending_vob',
      'pending_vob': 'pending_vob',
      'vob': 'viable_vob',
      'viable_vob': 'viable_vob',
      'qualified': 'pitched',
      'pitched': 'pitched',
      'pending_admit': 'pending_admit',
      'admitted': 'admitted',
    }

    // Count leads by pipeline stage from loaded leads
    const stageCounts: Record<string, number> = {
      open: 0,
      pending_vob: 0,
      viable_vob: 0,
      pitched: 0,
      pending_admit: 0,
      admitted: 0,
    }

    leads.forEach(lead => {
      const status = (lead.status || 'new').toLowerCase()
      const pipelineStage = statusMapping[status] || 'open'
      stageCounts[pipelineStage]++
    })

    return DEFAULT_STAGES.map(stage => ({
      ...stage,
      count: stageCounts[stage.key] || 0,
    }))
  }, [leads])

  // Calculate pipeline stages for Meta Ads leads
  const metaPipelineStages: PipelineStage[] = useMemo(() => {
    const statusMapping: Record<string, string> = {
      'new': 'open',
      'in_progress': 'pending_vob',
      'attempted': 'pending_vob',
      'connected': 'viable_vob',
      'qualified': 'pitched',
      'not_qualified': 'open',
      'callback': 'pending_vob',
      'do_not_call': 'open',
    }

    const stageCounts: Record<string, number> = {
      open: 0,
      pending_vob: 0,
      viable_vob: 0,
      pitched: 0,
      pending_admit: 0,
      admitted: 0,
    }

    metaLeads.forEach(lead => {
      const status = (lead.dialer_status || 'new').toLowerCase()
      const pipelineStage = statusMapping[status] || 'open'
      stageCounts[pipelineStage]++

      // Check admitted flag
      if (lead.admitted) {
        stageCounts['admitted']++
        stageCounts[pipelineStage]-- // Remove from previous stage if admitted
      }
    })

    return DEFAULT_STAGES.map(stage => ({
      ...stage,
      count: Math.max(0, stageCounts[stage.key] || 0),
    }))
  }, [metaLeads])

  // Clear all filters for Google Ads
  const clearAllFilters = useCallback(() => {
    setSearchQuery('')
    setDebouncedSearchQuery('')
    setStatusFilter('')
    setCampaignFilter(undefined)
    setVobFilter(undefined)
    setAdmittedFilter(undefined)
    setDateRange(0) // Reset to All Time
    setCurrentPage(1)
  }, [])

  // Clear all filters for Meta Ads
  const clearAllMetaFilters = useCallback(() => {
    setMetaSearchQuery('')
    setDebouncedMetaSearchQuery('')
    setMetaStatusFilter('')
    setMetaStateFilter('')
    setMetaCampaignFilter('')
    setMetaDateRange(0)
    setMetaCurrentPage(1)
  }, [])

  // Bulk selection handlers
  const handleSelectLead = useCallback((leadId: number, checked: boolean) => {
    setSelectedLeadIds(prev => {
      const next = new Set(prev)
      if (checked) {
        next.add(leadId)
      } else {
        next.delete(leadId)
      }
      return next
    })
  }, [])

  const handleSelectAll = useCallback((checked: boolean) => {
    if (checked) {
      setSelectedLeadIds(new Set(leads.map(l => l.id)))
    } else {
      setSelectedLeadIds(new Set())
    }
  }, [leads])

  const handleClearSelection = useCallback(() => {
    setSelectedLeadIds(new Set())
  }, [])

  // Lead creation success handler
  const handleLeadCreated = useCallback((lead: LeadDetail) => {
    console.log('Lead created:', lead)
    loadData() // Refresh the list
    setShowCreateModal(false)
  }, [])

  // Bulk edit success handler
  const handleBulkEditSuccess = useCallback((result: BulkUpdateResponse) => {
    console.log('Bulk update result:', result)
    loadData() // Refresh the list
    setSelectedLeadIds(new Set())
    setShowBulkEditModal(false)
  }, [])

  // Bulk status change handler
  const handleBulkStatusChange = useCallback(async (status: string) => {
    if (selectedLeadIds.size === 0) return
    try {
      await crmApi.bulkUpdate({
        lead_ids: Array.from(selectedLeadIds),
        updates: { status }
      })
      loadData()
      setSelectedLeadIds(new Set())
    } catch (err) {
      console.error('Bulk status change failed:', err)
    }
  }, [selectedLeadIds])

  // Bulk VOB mark handler
  const handleBulkVobMark = useCallback(async () => {
    if (selectedLeadIds.size === 0) return
    try {
      await crmApi.bulkUpdate({
        lead_ids: Array.from(selectedLeadIds),
        updates: { vob_verified: true }
      })
      loadData()
      setSelectedLeadIds(new Set())
    } catch (err) {
      console.error('Bulk VOB mark failed:', err)
    }
  }, [selectedLeadIds])

  // Bulk delete handler
  const handleBulkDelete = useCallback(async () => {
    if (selectedLeadIds.size === 0) return
    if (!window.confirm(`Are you sure you want to delete ${selectedLeadIds.size} lead(s)?`)) return
    try {
      await crmApi.bulkDelete(Array.from(selectedLeadIds))
      loadData()
      setSelectedLeadIds(new Set())
    } catch (err) {
      console.error('Bulk delete failed:', err)
    }
  }, [selectedLeadIds])

  // Pipeline stage click handlers
  const handlePipelineStageClick = useCallback((stageKey: string | null) => {
    setPipelineStageFilter(stageKey)
    // Map pipeline stage to status filter
    if (stageKey) {
      const stageToStatus: Record<string, string> = {
        'open': 'new',
        'pending_vob': 'contacted',
        'viable_vob': 'vob',
        'pitched': 'qualified',
        'pending_admit': 'pending_admit',
        'admitted': 'admitted',
      }
      setStatusFilter(stageToStatus[stageKey] || '')
    } else {
      setStatusFilter('')
    }
    setCurrentPage(1)
  }, [])

  const handleMetaPipelineStageClick = useCallback((stageKey: string | null) => {
    setMetaPipelineStageFilter(stageKey)
    // Map pipeline stage to dialer status filter
    if (stageKey) {
      const stageToStatus: Record<string, string> = {
        'open': 'new',
        'pending_vob': 'in_progress',
        'viable_vob': 'connected',
        'pitched': 'qualified',
        'pending_admit': '',
        'admitted': '',
      }
      setMetaStatusFilter(stageToStatus[stageKey] || '')
    } else {
      setMetaStatusFilter('')
    }
    setMetaCurrentPage(1)
  }, [])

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
                  CRM - Lead Management
                </h1>
                <p className="text-xs text-cyan-500/70 font-medium">Track and manage your leads</p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              {activeTab === 'google' && (
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => setShowCreateModal(true)}
                >
                  <UserPlus className="w-4 h-4 mr-2" />
                  Create Lead
                </Button>
              )}
              <Button
                variant="secondary"
                size="sm"
                onClick={() => navigate('/crm/dashboard')}
              >
                <BarChart3 className="w-4 h-4 mr-2" />
                Dashboard & Analytics
              </Button>
              <ProfileButton />
            </div>
          </div>
        </div>

        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent"></div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-6 py-6">
        {/* Tab Selector */}
        <div className="rounded-2xl border-2 border-navy-500/40 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 p-2 mb-6 shadow-lg">
          <div className="flex gap-2">
            <button
              onClick={() => setActiveTab('google')}
              className={`flex-1 flex items-center justify-center gap-2 px-6 py-3 rounded-xl text-sm font-semibold transition-all ${
                activeTab === 'google'
                  ? 'bg-gradient-to-r from-blue-500/30 to-cyan-500/30 text-cyan-300 border-2 border-cyan-500/40 shadow-lg shadow-cyan-500/10'
                  : 'text-gray-400 hover:text-white hover:bg-navy-700/50 border-2 border-transparent'
              }`}
            >
              <Globe className="w-5 h-5" />
              Google Ads Leads
              {analytics && (
                <span className="ml-2 px-2 py-0.5 rounded-full bg-cyan-500/20 text-cyan-400 text-xs font-medium border border-cyan-500/30">
                  {formatNumber(analytics.total_leads)}
                </span>
              )}
            </button>
            <button
              onClick={() => setActiveTab('meta')}
              className={`flex-1 flex items-center justify-center gap-2 px-6 py-3 rounded-xl text-sm font-semibold transition-all ${
                activeTab === 'meta'
                  ? 'bg-gradient-to-r from-purple-500/30 to-pink-500/30 text-purple-300 border-2 border-purple-500/40 shadow-lg shadow-purple-500/10'
                  : 'text-gray-400 hover:text-white hover:bg-navy-700/50 border-2 border-transparent'
              }`}
            >
              <Megaphone className="w-5 h-5" />
              Meta Ads Leads
              {metaStats && (
                <span className="ml-2 px-2 py-0.5 rounded-full bg-purple-500/20 text-purple-400 text-xs font-medium border border-purple-500/30">
                  {formatNumber(metaStats.total)}
                </span>
              )}
            </button>
          </div>
        </div>

        {/* Google Ads Content */}
        {activeTab === 'google' && (
          <>
        {/* Analytics KPI Cards */}
        {analytics && (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
            {/* Total Leads Card */}
            <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-cyan-500/20 via-blue-500/10 to-navy-800/50 border-cyan-500/30 shadow-lg shadow-cyan-500/10 hover:border-cyan-400/50 hover:shadow-cyan-500/20">
              <div className="flex items-center gap-3 mb-3">
                <div className="p-2.5 rounded-xl bg-cyan-500/20 border border-cyan-500/30">
                  <Users className="w-5 h-5 text-cyan-400" />
                </div>
                <span className="text-sm font-medium text-cyan-300/80">Total Leads</span>
              </div>
              <div className="text-3xl font-bold text-white mb-1">{formatNumber(analytics.total_leads)}</div>
              <p className="text-xs text-cyan-400/60">All time</p>
            </div>

            {/* VOB Rate Card */}
            <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-blue-500/20 via-indigo-500/10 to-navy-800/50 border-blue-500/30 shadow-lg shadow-blue-500/10 hover:border-blue-400/50 hover:shadow-blue-500/20">
              <div className="flex items-center gap-3 mb-3">
                <div className="p-2.5 rounded-xl bg-blue-500/20 border border-blue-500/30">
                  <CheckCircle className="w-5 h-5 text-blue-400" />
                </div>
                <span className="text-sm font-medium text-blue-300/80">VOB Rate</span>
              </div>
              <div className="text-3xl font-bold text-blue-400 mb-1">{formatPercent(analytics.vob_rate)}</div>
              <p className="text-xs text-blue-400/60">{formatNumber(analytics.vob_verified_count)} verified</p>
            </div>

            {/* Admission Rate Card */}
            <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-green-500/20 via-emerald-500/10 to-navy-800/50 border-green-500/30 shadow-lg shadow-green-500/10 hover:border-green-400/50 hover:shadow-green-500/20">
              <div className="flex items-center gap-3 mb-3">
                <div className="p-2.5 rounded-xl bg-green-500/20 border border-green-500/30">
                  <CheckCircle className="w-5 h-5 text-green-400" />
                </div>
                <span className="text-sm font-medium text-green-300/80">Admission Rate</span>
              </div>
              <div className="text-3xl font-bold text-green-400 mb-1">{formatPercent(analytics.admission_rate)}</div>
              <p className="text-xs text-green-400/60">{formatNumber(analytics.admitted_count)} admitted</p>
            </div>

            {/* Conversion Rate Card */}
            <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-purple-500/20 via-violet-500/10 to-navy-800/50 border-purple-500/30 shadow-lg shadow-purple-500/10 hover:border-purple-400/50 hover:shadow-purple-500/20">
              <div className="flex items-center gap-3 mb-3">
                <div className="p-2.5 rounded-xl bg-purple-500/20 border border-purple-500/30">
                  <Phone className="w-5 h-5 text-purple-400" />
                </div>
                <span className="text-sm font-medium text-purple-300/80">Conversion Rate</span>
              </div>
              <div className="text-3xl font-bold text-purple-400 mb-1">{formatPercent(analytics.conversion_rate)}</div>
              <p className="text-xs text-purple-400/60">Lead to admission</p>
            </div>
          </div>
        )}

        {/* Lead Pipeline Status Bar */}
        <LeadPipelineBar
          stages={pipelineStages}
          selectedStage={pipelineStageFilter}
          onStageClick={handlePipelineStageClick}
        />

        {/* Filters and Search */}
        <div className="rounded-2xl border-2 border-navy-500/40 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 p-6 mb-6 shadow-lg relative overflow-hidden">
          <div className="absolute top-0 left-0 right-0 h-1 bg-gradient-to-r from-cyan-500/50 via-blue-500/50 to-purple-500/50"></div>

          <div className="flex items-center gap-2 mb-4">
            <div className="p-2 rounded-lg bg-cyan-500/20 border border-cyan-500/30">
              <Filter className="w-4 h-4 text-cyan-400" />
            </div>
            <span className="text-sm font-semibold text-white">Search & Filter</span>
            {activeFiltersCount > 0 && (
              <span className="px-2 py-0.5 rounded-full bg-cyan-500/20 text-cyan-400 text-xs font-medium border border-cyan-500/30">
                {activeFiltersCount} active
              </span>
            )}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4 mb-4">
            <div className="lg:col-span-2">
              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-cyan-400" />
                <Input
                  placeholder="Search leads by name, phone, or ID..."
                  value={searchQuery}
                  onChange={(e) => {
                    setSearchQuery(e.target.value)
                  }}
                  className="pl-10 bg-navy-900/50 border-navy-500/50 focus:border-cyan-500/50 focus:ring-cyan-500/20"
                />
              </div>
            </div>

            <Select
              value={campaignFilter?.toString() || '__all__'}
              onValueChange={(val: string) => {
                setCampaignFilter(val === '__all__' ? undefined : parseInt(val))
                setCurrentPage(1)
              }}
            >
              <SelectTrigger className="px-4 py-2.5 bg-navy-900/50 border-2 border-navy-500/40 text-white rounded-xl focus:border-cyan-500/50 focus:outline-none focus:ring-2 focus:ring-cyan-500/20 transition-all">
                <SelectValue placeholder="All Campaigns" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="__all__">All Campaigns</SelectItem>
                {campaigns.map((campaign) => (
                  <SelectItem key={campaign.campaign_id} value={campaign.campaign_id.toString()}>
                    {campaign.campaign_name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>

            <Select
              value={statusFilter || '__all__'}
              onValueChange={(val: string) => {
                setStatusFilter(val === '__all__' ? '' : val)
                setCurrentPage(1)
              }}
            >
              <SelectTrigger className="px-4 py-2.5 bg-navy-900/50 border-2 border-navy-500/40 text-white rounded-xl focus:border-cyan-500/50 focus:outline-none focus:ring-2 focus:ring-cyan-500/20 transition-all">
                <SelectValue placeholder="All Statuses" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="__all__">All Statuses</SelectItem>
                <SelectItem value="new">New</SelectItem>
                <SelectItem value="contacted">Contacted</SelectItem>
                <SelectItem value="vob">VOB</SelectItem>
                <SelectItem value="qualified">Qualified</SelectItem>
                <SelectItem value="admitted">Admitted</SelectItem>
                <SelectItem value="lost">Lost</SelectItem>
              </SelectContent>
            </Select>

            <Select
              value={vobFilter === undefined ? '__all__' : vobFilter.toString()}
              onValueChange={(val: string) => {
                setVobFilter(val === '__all__' ? undefined : val === 'true')
                setCurrentPage(1)
              }}
            >
              <SelectTrigger className="px-4 py-2.5 bg-navy-900/50 border-2 border-navy-500/40 text-white rounded-xl focus:border-cyan-500/50 focus:outline-none focus:ring-2 focus:ring-cyan-500/20 transition-all">
                <SelectValue placeholder="All VOB" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="__all__">All VOB</SelectItem>
                <SelectItem value="true">VOB Verified</SelectItem>
                <SelectItem value="false">Not Verified</SelectItem>
              </SelectContent>
            </Select>

            <Select
              value={admittedFilter === undefined ? '__all__' : admittedFilter.toString()}
              onValueChange={(val: string) => {
                setAdmittedFilter(val === '__all__' ? undefined : val === 'true')
                setCurrentPage(1)
              }}
            >
              <SelectTrigger className="px-4 py-2.5 bg-navy-900/50 border-2 border-navy-500/40 text-white rounded-xl focus:border-cyan-500/50 focus:outline-none focus:ring-2 focus:ring-cyan-500/20 transition-all">
                <SelectValue placeholder="All Admission" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="__all__">All Admission</SelectItem>
                <SelectItem value="true">Admitted</SelectItem>
                <SelectItem value="false">Not Admitted</SelectItem>
              </SelectContent>
            </Select>

            <Select
              value={dateRange.toString()}
              onValueChange={(val: string) => {
                setDateRange(Number(val))
                setCurrentPage(1)
              }}
            >
              <SelectTrigger className="px-4 py-2.5 bg-navy-900/50 border-2 border-navy-500/40 text-white rounded-xl focus:border-cyan-500/50 focus:outline-none focus:ring-2 focus:ring-cyan-500/20 transition-all">
                <SelectValue placeholder="All Time" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="0">All Time</SelectItem>
                <SelectItem value="7">Last 7 days</SelectItem>
                <SelectItem value="30">Last 30 days</SelectItem>
                <SelectItem value="90">Last 90 days</SelectItem>
                <SelectItem value="365">Last year</SelectItem>
              </SelectContent>
            </Select>
          </div>

          {/* Active Filters & Results */}
          {activeFiltersCount > 0 && (
            <div className="flex items-center justify-between pt-4 border-t border-navy-500/30">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-xs text-gray-400 flex items-center gap-1">
                  <Filter className="w-3 h-3" />
                  Active filters:
                </span>
                {debouncedSearchQuery && (
                  <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-cyan-500/20 text-cyan-300 text-xs font-medium border border-cyan-500/30">
                    Search: "{debouncedSearchQuery.substring(0, 20)}{debouncedSearchQuery.length > 20 ? '...' : ''}"
                    <button
                      onClick={() => {
                        setSearchQuery('')
                        setDebouncedSearchQuery('')
                      }}
                      className="ml-1 hover:text-red-400 transition-colors"
                    >
                      <X className="w-3 h-3" />
                    </button>
                  </span>
                )}
                {campaignFilter && (
                  <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-blue-500/20 text-blue-300 text-xs font-medium border border-blue-500/30">
                    Campaign: {campaigns.find(c => c.campaign_id === campaignFilter)?.campaign_name}
                    <button
                      onClick={() => setCampaignFilter(undefined)}
                      className="ml-1 hover:text-red-400 transition-colors"
                    >
                      <X className="w-3 h-3" />
                    </button>
                  </span>
                )}
                {statusFilter && (
                  <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-purple-500/20 text-purple-300 text-xs font-medium border border-purple-500/30">
                    Status: {statusFilter}
                    <button
                      onClick={() => setStatusFilter('')}
                      className="ml-1 hover:text-red-400 transition-colors"
                    >
                      <X className="w-3 h-3" />
                    </button>
                  </span>
                )}
                {vobFilter !== undefined && (
                  <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-green-500/20 text-green-300 text-xs font-medium border border-green-500/30">
                    VOB: {vobFilter ? 'Verified' : 'Not Verified'}
                    <button
                      onClick={() => setVobFilter(undefined)}
                      className="ml-1 hover:text-red-400 transition-colors"
                    >
                      <X className="w-3 h-3" />
                    </button>
                  </span>
                )}
                {admittedFilter !== undefined && (
                  <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-500/20 text-emerald-300 text-xs font-medium border border-emerald-500/30">
                    Admission: {admittedFilter ? 'Admitted' : 'Not Admitted'}
                    <button
                      onClick={() => setAdmittedFilter(undefined)}
                      className="ml-1 hover:text-red-400 transition-colors"
                    >
                      <X className="w-3 h-3" />
                    </button>
                  </span>
                )}
                {dateRange !== 0 && (
                  <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-amber-500/20 text-amber-300 text-xs font-medium border border-amber-500/30">
                    <Calendar className="w-3 h-3" />
                    Last {dateRange} days
                    <button
                      onClick={() => setDateRange(0)}
                      className="ml-1 hover:text-red-400 transition-colors"
                    >
                      <X className="w-3 h-3" />
                    </button>
                  </span>
                )}
              </div>
              <button
                onClick={clearAllFilters}
                className="px-3 py-1.5 rounded-lg bg-red-500/20 text-red-300 text-xs font-medium border border-red-500/30 hover:bg-red-500/30 transition-all"
              >
                Clear All
              </button>
            </div>
          )}
        </div>

        {/* Error State */}
        {error && (
          <div className="mb-6 rounded-2xl border-2 border-red-500/40 bg-gradient-to-br from-red-500/20 via-red-500/10 to-navy-900/80 p-6 shadow-lg shadow-red-500/10">
            <div className="flex items-center gap-3">
              <div className="p-2 rounded-lg bg-red-500/20 border border-red-500/30">
                <XCircle className="w-5 h-5 text-red-400" />
              </div>
              <div>
                <p className="text-red-400 font-medium">Error loading data</p>
                <p className="text-red-400/70 text-sm">{error}</p>
              </div>
            </div>
          </div>
        )}

        {/* Loading State */}
        {isLoading && (
          <div className="mb-6 rounded-2xl border-2 border-cyan-500/30 bg-gradient-to-br from-cyan-500/10 via-blue-500/5 to-navy-900/80 p-12 shadow-lg shadow-cyan-500/10">
            <div className="text-center">
              <div className="relative inline-block mb-4">
                <div className="w-12 h-12 rounded-full border-4 border-cyan-500/30 border-t-cyan-400 animate-spin"></div>
                <div className="absolute inset-0 w-12 h-12 rounded-full border-4 border-transparent border-b-blue-500/50 animate-spin" style={{ animationDirection: 'reverse', animationDuration: '1.5s' }}></div>
              </div>
              <p className="text-cyan-300 font-medium">Loading leads...</p>
              <p className="text-cyan-400/50 text-sm mt-1">Please wait while we fetch your data</p>
            </div>
          </div>
        )}

        {/* Leads Table */}
        {!isLoading && leads.length > 0 && (
          <div className="rounded-2xl border-2 border-navy-500/40 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 shadow-lg overflow-hidden">
            {/* Table Header */}
            <div className="px-6 py-4 border-b border-navy-500/30 bg-gradient-to-r from-navy-800/50 to-navy-700/50">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="p-2 rounded-lg bg-cyan-500/20 border border-cyan-500/30">
                    <Users className="w-4 h-4 text-cyan-400" />
                  </div>
                  <div>
                    <h3 className="text-lg font-semibold text-white">Leads</h3>
                    <p className="text-xs text-cyan-400/70">
                      Showing {formatNumber((currentPage - 1) * pageSize + 1)}-{formatNumber(Math.min(currentPage * pageSize, totalLeads))} of {formatNumber(totalLeads)} leads
                    </p>
                  </div>
                </div>
                <div className="px-3 py-1.5 rounded-lg bg-navy-700/50 border border-navy-500/40">
                  <span className="text-sm text-gray-300">
                    Page <span className="text-cyan-400 font-medium">{currentPage}</span> of <span className="text-cyan-400 font-medium">{totalPages}</span>
                  </span>
                </div>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full">
                <thead className="bg-gradient-to-r from-navy-800/80 to-navy-700/80 border-b border-navy-500/40">
                  <tr>
                    <th className="px-4 py-4 text-center">
                      <input
                        type="checkbox"
                        checked={leads.length > 0 && selectedLeadIds.size === leads.length}
                        onChange={(e) => handleSelectAll(e.target.checked)}
                        className="h-4 w-4 rounded border-gray-500 text-cyan-500 focus:ring-cyan-500 cursor-pointer"
                      />
                    </th>
                    <th className="px-6 py-4 text-left text-xs font-bold text-cyan-400 uppercase tracking-wider">Lead ID</th>
                    <th className="px-6 py-4 text-left text-xs font-bold text-cyan-400 uppercase tracking-wider">Campaign</th>
                    <th className="px-6 py-4 text-left text-xs font-bold text-cyan-400 uppercase tracking-wider">Status</th>
                    <th className="px-6 py-4 text-left text-xs font-bold text-cyan-400 uppercase tracking-wider">Source</th>
                    <th className="px-6 py-4 text-center text-xs font-bold text-cyan-400 uppercase tracking-wider">VOB</th>
                    <th className="px-6 py-4 text-center text-xs font-bold text-cyan-400 uppercase tracking-wider">Admitted</th>
                    <th className="px-6 py-4 text-left text-xs font-bold text-cyan-400 uppercase tracking-wider">Created</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-navy-500/20">
                  {leads.map((lead, index) => {
                    const statusColors: Record<string, { bg: string; text: string; border: string }> = {
                      new: { bg: 'bg-blue-500/20', text: 'text-blue-300', border: 'border-blue-500/30' },
                      contacted: { bg: 'bg-cyan-500/20', text: 'text-cyan-300', border: 'border-cyan-500/30' },
                      vob: { bg: 'bg-purple-500/20', text: 'text-purple-300', border: 'border-purple-500/30' },
                      qualified: { bg: 'bg-amber-500/20', text: 'text-amber-300', border: 'border-amber-500/30' },
                      admitted: { bg: 'bg-green-500/20', text: 'text-green-300', border: 'border-green-500/30' },
                      lost: { bg: 'bg-red-500/20', text: 'text-red-300', border: 'border-red-500/30' },
                    }
                    const statusStyle = statusColors[lead.status?.toLowerCase() || ''] || { bg: 'bg-gray-500/20', text: 'text-gray-300', border: 'border-gray-500/30' }

                    return (
                      <tr
                        key={`${lead.id}-${index}`}
                        className={`
                          transition-all duration-200
                          ${index % 2 === 0 ? 'bg-navy-800/30' : 'bg-navy-800/10'}
                          ${selectedLeadIds.has(lead.id) ? 'bg-cyan-500/10 border-l-4 border-cyan-500' : 'border-l-4 border-transparent'}
                          hover:bg-gradient-to-r hover:from-cyan-500/10 hover:to-blue-500/10
                          hover:border-cyan-500/70
                          group
                        `}
                      >
                        <td className="px-4 py-4 text-center" onClick={(e) => e.stopPropagation()}>
                          <input
                            type="checkbox"
                            checked={selectedLeadIds.has(lead.id)}
                            onChange={(e) => handleSelectLead(lead.id, e.target.checked)}
                            className="h-4 w-4 rounded border-gray-500 text-cyan-500 focus:ring-cyan-500 cursor-pointer"
                          />
                        </td>
                        <td className="px-6 py-4 cursor-pointer" onClick={() => navigate(`/crm/leads/${lead.id}`)}>
                          <span className="text-sm font-semibold text-white group-hover:text-cyan-300 transition-colors">
                            {lead.lead_id}
                          </span>
                        </td>
                        <td className="px-6 py-4 cursor-pointer" onClick={() => navigate(`/crm/leads/${lead.id}`)}>
                          <span className="text-sm text-gray-300">{lead.campaign_name || '-'}</span>
                        </td>
                        <td className="px-6 py-4 cursor-pointer" onClick={() => navigate(`/crm/leads/${lead.id}`)}>
                          <span className={`inline-flex items-center px-2.5 py-1 rounded-lg text-xs font-medium border ${statusStyle.bg} ${statusStyle.text} ${statusStyle.border}`}>
                            {lead.status || 'Unknown'}
                          </span>
                        </td>
                        <td className="px-6 py-4 cursor-pointer" onClick={() => navigate(`/crm/leads/${lead.id}`)}>
                          <span className="text-sm text-gray-300">{lead.lead_source || '-'}</span>
                        </td>
                        <td className="px-6 py-4 text-center cursor-pointer" onClick={() => navigate(`/crm/leads/${lead.id}`)}>
                          {lead.vob_verified ? (
                            <div className="inline-flex items-center justify-center w-8 h-8 rounded-lg bg-green-500/20 border border-green-500/30">
                              <CheckCircle className="w-4 h-4 text-green-400" />
                            </div>
                          ) : (
                            <div className="inline-flex items-center justify-center w-8 h-8 rounded-lg bg-gray-500/10 border border-gray-500/20">
                              <XCircle className="w-4 h-4 text-gray-600" />
                            </div>
                          )}
                        </td>
                        <td className="px-6 py-4 text-center cursor-pointer" onClick={() => navigate(`/crm/leads/${lead.id}`)}>
                          {lead.admitted ? (
                            <div className="inline-flex items-center justify-center w-8 h-8 rounded-lg bg-green-500/20 border border-green-500/30">
                              <CheckCircle className="w-4 h-4 text-green-400" />
                            </div>
                          ) : (
                            <div className="inline-flex items-center justify-center w-8 h-8 rounded-lg bg-gray-500/10 border border-gray-500/20">
                              <XCircle className="w-4 h-4 text-gray-600" />
                            </div>
                          )}
                        </td>
                        <td className="px-6 py-4 cursor-pointer" onClick={() => navigate(`/crm/leads/${lead.id}`)}>
                          <span className="text-sm text-gray-400">
                            {lead.lead_created_at ? new Date(lead.lead_created_at).toLocaleDateString() : '-'}
                          </span>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>

            {/* Pagination */}
            {totalPages > 1 && (
              <div className="px-6 py-4 border-t border-navy-500/30 bg-gradient-to-r from-navy-800/50 to-navy-700/50 flex items-center justify-between">
                <button
                  onClick={() => setCurrentPage(Math.max(1, currentPage - 1))}
                  disabled={currentPage === 1 || isLoading}
                  className={`
                    px-4 py-2 rounded-xl text-sm font-medium transition-all
                    ${currentPage === 1 || isLoading
                      ? 'bg-navy-700/30 text-gray-500 cursor-not-allowed border border-navy-500/30'
                      : 'bg-gradient-to-r from-cyan-500/20 to-blue-500/20 text-cyan-300 border border-cyan-500/30 hover:border-cyan-400/50 hover:shadow-lg hover:shadow-cyan-500/10'
                    }
                  `}
                >
                  ← Previous
                </button>
                <div className="flex items-center gap-2">
                  {Array.from({ length: Math.min(5, totalPages) }, (_, i) => {
                    let pageNum
                    if (totalPages <= 5) {
                      pageNum = i + 1
                    } else if (currentPage <= 3) {
                      pageNum = i + 1
                    } else if (currentPage >= totalPages - 2) {
                      pageNum = totalPages - 4 + i
                    } else {
                      pageNum = currentPage - 2 + i
                    }
                    return (
                      <button
                        key={pageNum}
                        onClick={() => setCurrentPage(pageNum)}
                        disabled={isLoading}
                        className={`
                          w-10 h-10 rounded-xl text-sm font-medium transition-all
                          ${currentPage === pageNum
                            ? 'bg-gradient-to-r from-cyan-500 to-blue-500 text-white shadow-lg shadow-cyan-500/20'
                            : 'bg-navy-700/30 text-gray-400 border border-navy-500/30 hover:border-cyan-500/30 hover:text-cyan-300'
                          }
                        `}
                      >
                        {pageNum}
                      </button>
                    )
                  })}
                </div>
                <button
                  onClick={() => setCurrentPage(Math.min(totalPages, currentPage + 1))}
                  disabled={currentPage === totalPages || isLoading}
                  className={`
                    px-4 py-2 rounded-xl text-sm font-medium transition-all
                    ${currentPage === totalPages || isLoading
                      ? 'bg-navy-700/30 text-gray-500 cursor-not-allowed border border-navy-500/30'
                      : 'bg-gradient-to-r from-cyan-500/20 to-blue-500/20 text-cyan-300 border border-cyan-500/30 hover:border-cyan-400/50 hover:shadow-lg hover:shadow-cyan-500/10'
                    }
                  `}
                >
                  Next →
                </button>
              </div>
            )}
          </div>
        )}

        {/* Empty State */}
        {!isLoading && leads.length === 0 && (
          <div className="rounded-2xl border-2 border-navy-500/40 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 p-12 shadow-lg">
            <div className="text-center">
              <div className="inline-flex items-center justify-center w-16 h-16 rounded-2xl bg-gradient-to-br from-cyan-500/20 to-blue-500/20 border-2 border-cyan-500/30 mb-4">
                <Users className="w-8 h-8 text-cyan-400" />
              </div>
              <p className="text-white text-lg font-medium mb-1">No leads found</p>
              <p className="text-gray-400 text-sm">
                {searchQuery || statusFilter || vobFilter !== undefined || admittedFilter !== undefined
                  ? 'Try adjusting your filters to see more results'
                  : 'Leads will appear here once they are created'}
              </p>
              {activeFiltersCount > 0 && (
                <button
                  onClick={clearAllFilters}
                  className="mt-4 px-4 py-2 rounded-xl bg-gradient-to-r from-cyan-500/20 to-blue-500/20 text-cyan-300 text-sm font-medium border border-cyan-500/30 hover:border-cyan-400/50 transition-all"
                >
                  Clear all filters
                </button>
              )}
            </div>
          </div>
        )}
          </>
        )}

        {/* Meta Ads Content */}
        {activeTab === 'meta' && (
          <>
            {/* Meta Stats KPI Cards */}
            {metaStats && (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
                {/* Total Meta Leads */}
                <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-purple-500/20 via-pink-500/10 to-navy-800/50 border-purple-500/30 shadow-lg shadow-purple-500/10 hover:border-purple-400/50 hover:shadow-purple-500/20">
                  <div className="flex items-center gap-3 mb-3">
                    <div className="p-2.5 rounded-xl bg-purple-500/20 border border-purple-500/30">
                      <Users className="w-5 h-5 text-purple-400" />
                    </div>
                    <span className="text-sm font-medium text-purple-300/80">Total Meta Leads</span>
                  </div>
                  <div className="text-3xl font-bold text-white mb-1">{formatNumber(metaStats.total)}</div>
                  <p className="text-xs text-purple-400/60">From Meta Ads</p>
                </div>

                {/* New Leads */}
                <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-blue-500/20 via-indigo-500/10 to-navy-800/50 border-blue-500/30 shadow-lg shadow-blue-500/10 hover:border-blue-400/50 hover:shadow-blue-500/20">
                  <div className="flex items-center gap-3 mb-3">
                    <div className="p-2.5 rounded-xl bg-blue-500/20 border border-blue-500/30">
                      <Phone className="w-5 h-5 text-blue-400" />
                    </div>
                    <span className="text-sm font-medium text-blue-300/80">New Leads</span>
                  </div>
                  <div className="text-3xl font-bold text-blue-400 mb-1">{formatNumber(metaStats.by_status?.new || 0)}</div>
                  <p className="text-xs text-blue-400/60">Pending contact</p>
                </div>

                {/* Connected */}
                <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-green-500/20 via-emerald-500/10 to-navy-800/50 border-green-500/30 shadow-lg shadow-green-500/10 hover:border-green-400/50 hover:shadow-green-500/20">
                  <div className="flex items-center gap-3 mb-3">
                    <div className="p-2.5 rounded-xl bg-green-500/20 border border-green-500/30">
                      <CheckCircle className="w-5 h-5 text-green-400" />
                    </div>
                    <span className="text-sm font-medium text-green-300/80">Connected</span>
                  </div>
                  <div className="text-3xl font-bold text-green-400 mb-1">{formatNumber(metaStats.by_status?.connected || 0)}</div>
                  <p className="text-xs text-green-400/60">Successfully reached</p>
                </div>

                {/* Qualified */}
                <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-cyan-500/20 via-teal-500/10 to-navy-800/50 border-cyan-500/30 shadow-lg shadow-cyan-500/10 hover:border-cyan-400/50 hover:shadow-cyan-500/20">
                  <div className="flex items-center gap-3 mb-3">
                    <div className="p-2.5 rounded-xl bg-cyan-500/20 border border-cyan-500/30">
                      <BarChart3 className="w-5 h-5 text-cyan-400" />
                    </div>
                    <span className="text-sm font-medium text-cyan-300/80">Qualified</span>
                  </div>
                  <div className="text-3xl font-bold text-cyan-400 mb-1">{formatNumber(metaStats.by_status?.qualified || 0)}</div>
                  <p className="text-xs text-cyan-400/60">Ready to convert</p>
                </div>
              </div>
            )}

            {/* Meta Lead Pipeline Status Bar */}
            <LeadPipelineBar
              stages={metaPipelineStages}
              selectedStage={metaPipelineStageFilter}
              onStageClick={handleMetaPipelineStageClick}
            />

            {/* Meta Filters */}
            <div className="rounded-2xl border-2 border-navy-500/40 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 p-6 mb-6 shadow-lg relative overflow-hidden">
              <div className="absolute top-0 left-0 right-0 h-1 bg-gradient-to-r from-purple-500/50 via-pink-500/50 to-fuchsia-500/50"></div>

              <div className="flex items-center gap-2 mb-4">
                <div className="p-2 rounded-lg bg-purple-500/20 border border-purple-500/30">
                  <Filter className="w-4 h-4 text-purple-400" />
                </div>
                <span className="text-sm font-semibold text-white">Search & Filter</span>
                {metaActiveFiltersCount > 0 && (
                  <span className="px-2 py-0.5 rounded-full bg-purple-500/20 text-purple-400 text-xs font-medium border border-purple-500/30">
                    {metaActiveFiltersCount} active
                  </span>
                )}
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-4 mb-4">
                <div className="lg:col-span-2">
                  <div className="relative">
                    <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-purple-400" />
                    <Input
                      placeholder="Search by name or phone..."
                      value={metaSearchQuery}
                      onChange={(e) => setMetaSearchQuery(e.target.value)}
                      className="pl-10 bg-navy-900/50 border-navy-500/50 focus:border-purple-500/50 focus:ring-purple-500/20"
                    />
                  </div>
                </div>

                <Select
                  value={metaStatusFilter || '__all__'}
                  onValueChange={(val: string) => {
                    setMetaStatusFilter(val === '__all__' ? '' : val)
                    setMetaCurrentPage(1)
                  }}
                >
                  <SelectTrigger className="px-4 py-2.5 bg-navy-900/50 border-2 border-navy-500/40 text-white rounded-xl focus:border-purple-500/50 focus:outline-none focus:ring-2 focus:ring-purple-500/20 transition-all">
                    <SelectValue placeholder="All Statuses" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="__all__">All Statuses</SelectItem>
                    <SelectItem value="new">New</SelectItem>
                    <SelectItem value="in_progress">In Progress</SelectItem>
                    <SelectItem value="attempted">Attempted</SelectItem>
                    <SelectItem value="connected">Connected</SelectItem>
                    <SelectItem value="qualified">Qualified</SelectItem>
                    <SelectItem value="not_qualified">Not Qualified</SelectItem>
                    <SelectItem value="callback">Callback</SelectItem>
                    <SelectItem value="do_not_call">Do Not Call</SelectItem>
                  </SelectContent>
                </Select>

                <Select
                  value={metaStateFilter || '__all__'}
                  onValueChange={(val: string) => {
                    setMetaStateFilter(val === '__all__' ? '' : val)
                    setMetaCurrentPage(1)
                  }}
                >
                  <SelectTrigger className="px-4 py-2.5 bg-navy-900/50 border-2 border-navy-500/40 text-white rounded-xl focus:border-purple-500/50 focus:outline-none focus:ring-2 focus:ring-purple-500/20 transition-all">
                    <SelectValue placeholder="All States" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="__all__">All States</SelectItem>
                    {metaStats?.by_facility && Object.keys(metaStats.by_facility).map((facility) => (
                      <SelectItem key={facility} value={facility}>
                        {facility}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>

                <Select
                  value={metaDateRange.toString()}
                  onValueChange={(val: string) => {
                    setMetaDateRange(Number(val))
                    setMetaCurrentPage(1)
                  }}
                >
                  <SelectTrigger className="px-4 py-2.5 bg-navy-900/50 border-2 border-navy-500/40 text-white rounded-xl focus:border-purple-500/50 focus:outline-none focus:ring-2 focus:ring-purple-500/20 transition-all">
                    <SelectValue placeholder="All Time" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="0">All Time</SelectItem>
                    <SelectItem value="7">Last 7 days</SelectItem>
                    <SelectItem value="30">Last 30 days</SelectItem>
                    <SelectItem value="90">Last 90 days</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              {metaActiveFiltersCount > 0 && (
                <div className="flex items-center justify-between pt-4 border-t border-navy-500/30">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-xs text-gray-400 flex items-center gap-1">
                      <Filter className="w-3 h-3" />
                      Active filters:
                    </span>
                    {debouncedMetaSearchQuery && (
                      <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-purple-500/20 text-purple-300 text-xs font-medium border border-purple-500/30">
                        Search: "{debouncedMetaSearchQuery.substring(0, 20)}{debouncedMetaSearchQuery.length > 20 ? '...' : ''}"
                        <button
                          onClick={() => {
                            setMetaSearchQuery('')
                            setDebouncedMetaSearchQuery('')
                          }}
                          className="ml-1 hover:text-red-400 transition-colors"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </span>
                    )}
                    {metaStatusFilter && (
                      <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-pink-500/20 text-pink-300 text-xs font-medium border border-pink-500/30">
                        Status: {metaStatusFilter}
                        <button
                          onClick={() => setMetaStatusFilter('')}
                          className="ml-1 hover:text-red-400 transition-colors"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </span>
                    )}
                    {metaStateFilter && (
                      <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-fuchsia-500/20 text-fuchsia-300 text-xs font-medium border border-fuchsia-500/30">
                        State: {metaStateFilter}
                        <button
                          onClick={() => setMetaStateFilter('')}
                          className="ml-1 hover:text-red-400 transition-colors"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </span>
                    )}
                    {metaDateRange !== 0 && (
                      <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-amber-500/20 text-amber-300 text-xs font-medium border border-amber-500/30">
                        <Calendar className="w-3 h-3" />
                        Last {metaDateRange} days
                        <button
                          onClick={() => setMetaDateRange(0)}
                          className="ml-1 hover:text-red-400 transition-colors"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </span>
                    )}
                  </div>
                  <button
                    onClick={clearAllMetaFilters}
                    className="px-3 py-1.5 rounded-lg bg-red-500/20 text-red-300 text-xs font-medium border border-red-500/30 hover:bg-red-500/30 transition-all"
                  >
                    Clear All
                  </button>
                </div>
              )}
            </div>

            {/* Meta Error State */}
            {metaError && (
              <div className="mb-6 rounded-2xl border-2 border-red-500/40 bg-gradient-to-br from-red-500/20 via-red-500/10 to-navy-900/80 p-6 shadow-lg shadow-red-500/10">
                <div className="flex items-center gap-3">
                  <div className="p-2 rounded-lg bg-red-500/20 border border-red-500/30">
                    <XCircle className="w-5 h-5 text-red-400" />
                  </div>
                  <div>
                    <p className="text-red-400 font-medium">Error loading data</p>
                    <p className="text-red-400/70 text-sm">{metaError}</p>
                  </div>
                </div>
              </div>
            )}

            {/* Meta Loading State */}
            {isMetaLoading && (
              <div className="mb-6 rounded-2xl border-2 border-purple-500/30 bg-gradient-to-br from-purple-500/10 via-pink-500/5 to-navy-900/80 p-12 shadow-lg shadow-purple-500/10">
                <div className="text-center">
                  <div className="relative inline-block mb-4">
                    <div className="w-12 h-12 rounded-full border-4 border-purple-500/30 border-t-purple-400 animate-spin"></div>
                    <div className="absolute inset-0 w-12 h-12 rounded-full border-4 border-transparent border-b-pink-500/50 animate-spin" style={{ animationDirection: 'reverse', animationDuration: '1.5s' }}></div>
                  </div>
                  <p className="text-purple-300 font-medium">Loading Meta leads...</p>
                  <p className="text-purple-400/50 text-sm mt-1">Please wait while we fetch your data</p>
                </div>
              </div>
            )}

            {/* Meta Leads Table */}
            {!isMetaLoading && metaLeads.length > 0 && (
              <div className="rounded-2xl border-2 border-navy-500/40 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 shadow-lg overflow-hidden">
                {/* Table Header */}
                <div className="px-6 py-4 border-b border-navy-500/30 bg-gradient-to-r from-navy-800/50 to-navy-700/50">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-3">
                      <div className="p-2 rounded-lg bg-purple-500/20 border border-purple-500/30">
                        <Megaphone className="w-4 h-4 text-purple-400" />
                      </div>
                      <div>
                        <h3 className="text-lg font-semibold text-white">Meta Ads Leads</h3>
                        <p className="text-xs text-purple-400/70">
                          Showing {formatNumber((metaCurrentPage - 1) * pageSize + 1)}-{formatNumber(Math.min(metaCurrentPage * pageSize, metaTotalLeads))} of {formatNumber(metaTotalLeads)} leads
                        </p>
                      </div>
                    </div>
                    <div className="px-3 py-1.5 rounded-lg bg-navy-700/50 border border-navy-500/40">
                      <span className="text-sm text-gray-300">
                        Page <span className="text-purple-400 font-medium">{metaCurrentPage}</span> of <span className="text-purple-400 font-medium">{metaTotalPages}</span>
                      </span>
                    </div>
                  </div>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full">
                    <thead className="bg-gradient-to-r from-navy-800/80 to-navy-700/80 border-b border-navy-500/40">
                      <tr>
                        <th className="px-6 py-4 text-left text-xs font-bold text-purple-400 uppercase tracking-wider">Name</th>
                        <th className="px-6 py-4 text-left text-xs font-bold text-purple-400 uppercase tracking-wider">Phone</th>
                        <th className="px-6 py-4 text-left text-xs font-bold text-purple-400 uppercase tracking-wider">Campaign</th>
                        <th className="px-6 py-4 text-left text-xs font-bold text-purple-400 uppercase tracking-wider">Status</th>
                        <th className="px-6 py-4 text-left text-xs font-bold text-purple-400 uppercase tracking-wider">State</th>
                        <th className="px-6 py-4 text-left text-xs font-bold text-purple-400 uppercase tracking-wider">Created</th>
                        <th className="px-6 py-4 text-center text-xs font-bold text-purple-400 uppercase tracking-wider">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-navy-500/20">
                      {metaLeads.map((lead, index) => {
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
                        const statusStyle = statusColors[lead.dialer_status?.toLowerCase() || ''] || { bg: 'bg-gray-500/20', text: 'text-gray-300', border: 'border-gray-500/30' }

                        return (
                          <tr
                            key={`${lead.id}-${index}`}
                            className={`
                              transition-all duration-200
                              ${index % 2 === 0 ? 'bg-navy-800/30' : 'bg-navy-800/10'}
                              hover:bg-gradient-to-r hover:from-purple-500/10 hover:to-pink-500/10
                              border-l-4 border-transparent hover:border-purple-500/70
                              group
                            `}
                          >
                            <td className="px-6 py-4">
                              <button
                                onClick={() => navigate(`/crm/meta-leads/${lead.id}`)}
                                className="text-sm font-semibold text-white group-hover:text-purple-300 transition-colors hover:underline text-left"
                              >
                                {lead.full_name || 'Unknown'}
                              </button>
                            </td>
                            <td className="px-6 py-4">
                              <span className="text-sm text-gray-300 font-mono">{lead.phone_number}</span>
                            </td>
                            <td className="px-6 py-4">
                              <span className="text-sm text-gray-300">{lead.campaign_name || lead.form_name || '-'}</span>
                            </td>
                            <td className="px-6 py-4">
                              <span className={`inline-flex items-center px-2.5 py-1 rounded-lg text-xs font-medium border ${statusStyle.bg} ${statusStyle.text} ${statusStyle.border}`}>
                                {lead.dialer_status?.replace(/_/g, ' ') || 'Unknown'}
                              </span>
                            </td>
                            <td className="px-6 py-4">
                              <span className="text-sm text-gray-300">{lead.state || '-'}</span>
                            </td>
                            <td className="px-6 py-4">
                              <span className="text-sm text-gray-400">
                                {lead.created_time ? new Date(lead.created_time).toLocaleDateString() : '-'}
                              </span>
                            </td>
                            <td className="px-6 py-4 text-center">
                              <button
                                onClick={() => navigate(`/crm/meta-leads/${lead.id}`)}
                                className="p-2 bg-cyan-500/20 hover:bg-cyan-500/30 text-cyan-400 rounded-lg transition-colors"
                                title="View Lead Details"
                              >
                                <Eye className="w-4 h-4" />
                              </button>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>

                {/* Meta Pagination */}
                {metaTotalPages > 1 && (
                  <div className="px-6 py-4 border-t border-navy-500/30 bg-gradient-to-r from-navy-800/50 to-navy-700/50 flex items-center justify-between">
                    <button
                      onClick={() => setMetaCurrentPage(Math.max(1, metaCurrentPage - 1))}
                      disabled={metaCurrentPage === 1 || isMetaLoading}
                      className={`
                        px-4 py-2 rounded-xl text-sm font-medium transition-all
                        ${metaCurrentPage === 1 || isMetaLoading
                          ? 'bg-navy-700/30 text-gray-500 cursor-not-allowed border border-navy-500/30'
                          : 'bg-gradient-to-r from-purple-500/20 to-pink-500/20 text-purple-300 border border-purple-500/30 hover:border-purple-400/50 hover:shadow-lg hover:shadow-purple-500/10'
                        }
                      `}
                    >
                      ← Previous
                    </button>
                    <div className="flex items-center gap-2">
                      {Array.from({ length: Math.min(5, metaTotalPages) }, (_, i) => {
                        let pageNum
                        if (metaTotalPages <= 5) {
                          pageNum = i + 1
                        } else if (metaCurrentPage <= 3) {
                          pageNum = i + 1
                        } else if (metaCurrentPage >= metaTotalPages - 2) {
                          pageNum = metaTotalPages - 4 + i
                        } else {
                          pageNum = metaCurrentPage - 2 + i
                        }
                        return (
                          <button
                            key={pageNum}
                            onClick={() => setMetaCurrentPage(pageNum)}
                            disabled={isMetaLoading}
                            className={`
                              w-10 h-10 rounded-xl text-sm font-medium transition-all
                              ${metaCurrentPage === pageNum
                                ? 'bg-gradient-to-r from-purple-500 to-pink-500 text-white shadow-lg shadow-purple-500/20'
                                : 'bg-navy-700/30 text-gray-400 border border-navy-500/30 hover:border-purple-500/30 hover:text-purple-300'
                              }
                            `}
                          >
                            {pageNum}
                          </button>
                        )
                      })}
                    </div>
                    <button
                      onClick={() => setMetaCurrentPage(Math.min(metaTotalPages, metaCurrentPage + 1))}
                      disabled={metaCurrentPage === metaTotalPages || isMetaLoading}
                      className={`
                        px-4 py-2 rounded-xl text-sm font-medium transition-all
                        ${metaCurrentPage === metaTotalPages || isMetaLoading
                          ? 'bg-navy-700/30 text-gray-500 cursor-not-allowed border border-navy-500/30'
                          : 'bg-gradient-to-r from-purple-500/20 to-pink-500/20 text-purple-300 border border-purple-500/30 hover:border-purple-400/50 hover:shadow-lg hover:shadow-purple-500/10'
                        }
                      `}
                    >
                      Next →
                    </button>
                  </div>
                )}
              </div>
            )}

            {/* Meta Empty State */}
            {!isMetaLoading && metaLeads.length === 0 && (
              <div className="rounded-2xl border-2 border-navy-500/40 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 p-12 shadow-lg">
                <div className="text-center">
                  <div className="inline-flex items-center justify-center w-16 h-16 rounded-2xl bg-gradient-to-br from-purple-500/20 to-pink-500/20 border-2 border-purple-500/30 mb-4">
                    <Megaphone className="w-8 h-8 text-purple-400" />
                  </div>
                  <p className="text-white text-lg font-medium mb-1">No Meta leads found</p>
                  <p className="text-gray-400 text-sm">
                    {metaSearchQuery || metaStatusFilter || metaStateFilter
                      ? 'Try adjusting your filters to see more results'
                      : 'Meta Ads leads will appear here once received via Zapier'}
                  </p>
                  {metaActiveFiltersCount > 0 && (
                    <button
                      onClick={clearAllMetaFilters}
                      className="mt-4 px-4 py-2 rounded-xl bg-gradient-to-r from-purple-500/20 to-pink-500/20 text-purple-300 text-sm font-medium border border-purple-500/30 hover:border-purple-400/50 transition-all"
                    >
                      Clear all filters
                    </button>
                  )}
                </div>
              </div>
            )}
          </>
        )}
      </main>

      {/* Create Lead Modal */}
      <CreateLeadModal
        isOpen={showCreateModal}
        onClose={() => setShowCreateModal(false)}
        onSuccess={handleLeadCreated}
        campaigns={campaigns.map(c => ({ id: c.campaign_id, name: c.campaign_name }))}
      />

      {/* Bulk Edit Modal */}
      <BulkEditModal
        isOpen={showBulkEditModal}
        selectedLeadIds={Array.from(selectedLeadIds)}
        onClose={() => setShowBulkEditModal(false)}
        onSuccess={handleBulkEditSuccess}
      />

      {/* Bulk Select Toolbar */}
      <BulkSelectToolbar
        selectedCount={selectedLeadIds.size}
        onClearSelection={handleClearSelection}
        onBulkEdit={() => setShowBulkEditModal(true)}
        onBulkStatusChange={handleBulkStatusChange}
        onBulkVobMark={handleBulkVobMark}
        onBulkDelete={handleBulkDelete}
      />

    </div>
  )
}
