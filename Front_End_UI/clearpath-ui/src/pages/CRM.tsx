import { useState, useEffect, useCallback, useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import { Search, Phone, CheckCircle, XCircle, Users, BarChart3, X, Filter, Calendar } from 'lucide-react'
import { Button } from '../components/ui/Button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { Input } from '../components/ui/Input'
import { ProfileButton } from '../components/ProfileButton'
import { crmApi } from '../services/crmApi'
import { formatNumber, formatPercent, getStatusBadgeVariant, getStatusColor } from '../lib/utils'
import type { LeadListItem, CRMAnalytics } from '../services/crmApi'

export const CRM = () => {
  const navigate = useNavigate()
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

  const pageSize = 50

  // Debounce search query
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearchQuery(searchQuery)
      setCurrentPage(1)
    }, 300)
    return () => clearTimeout(timer)
  }, [searchQuery])

  // Load data on mount and when filters change
  useEffect(() => {
    loadData()
  }, [currentPage, debouncedSearchQuery, statusFilter, campaignFilter, vobFilter, admittedFilter, sourceFilter, dateRange])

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

  // Calculate active filters count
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

  // Clear all filters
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
        {/* Analytics KPI Cards */}
        {analytics && (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
            <Card className="hover:shadow-glow transition-shadow">
              <CardHeader>
                <CardTitle className="text-sm font-medium text-gray-400 flex items-center gap-2">
                  <Users className="w-4 h-4" />
                  Total Leads
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold text-white">{formatNumber(analytics.total_leads)}</div>
                <p className="text-xs text-gray-500 mt-1">All time</p>
              </CardContent>
            </Card>

            <Card className="hover:shadow-glow transition-shadow">
              <CardHeader>
                <CardTitle className="text-sm font-medium text-gray-400 flex items-center gap-2">
                  <CheckCircle className="w-4 h-4" />
                  VOB Rate
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold text-cyan-400">{formatPercent(analytics.vob_rate)}</div>
                <p className="text-xs text-gray-500 mt-1">{formatNumber(analytics.vob_verified_count)} verified</p>
              </CardContent>
            </Card>

            <Card className="hover:shadow-glow transition-shadow">
              <CardHeader>
                <CardTitle className="text-sm font-medium text-gray-400 flex items-center gap-2">
                  <CheckCircle className="w-4 h-4" />
                  Admission Rate
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold text-green-400">{formatPercent(analytics.admission_rate)}</div>
                <p className="text-xs text-gray-500 mt-1">{formatNumber(analytics.admitted_count)} admitted</p>
              </CardContent>
            </Card>

            <Card className="hover:shadow-glow transition-shadow">
              <CardHeader>
                <CardTitle className="text-sm font-medium text-gray-400 flex items-center gap-2">
                  <Phone className="w-4 h-4" />
                  Conversion Rate
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold text-purple-400">{formatPercent(analytics.conversion_rate)}</div>
                <p className="text-xs text-gray-500 mt-1">Lead to admission</p>
              </CardContent>
            </Card>
          </div>
        )}

        {/* Filters and Search */}
        <Card className="mb-6">
          <CardContent className="pt-6">
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4 mb-4">
              <div className="lg:col-span-2">
                <div className="relative">
                  <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                  <Input
                    placeholder="Search leads..."
                    value={searchQuery}
                    onChange={(e) => {
                      setSearchQuery(e.target.value)
                    }}
                    className="pl-10"
                  />
                </div>
              </div>

              <select
                value={campaignFilter || ''}
                onChange={(e) => {
                  setCampaignFilter(e.target.value ? parseInt(e.target.value) : undefined)
                  setCurrentPage(1)
                }}
                className="px-4 py-2 bg-background border border-navy-500/50 text-white rounded-brand focus-ring"
              >
                <option value="">All Campaigns</option>
                {campaigns.map((campaign) => (
                  <option key={campaign.campaign_id} value={campaign.campaign_id}>
                    {campaign.campaign_name}
                  </option>
                ))}
              </select>

              <select
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value)
                  setCurrentPage(1)
                }}
                className="px-4 py-2 bg-background border border-navy-500/50 text-white rounded-brand focus-ring"
              >
                <option value="">All Statuses</option>
                <option value="new">New</option>
                <option value="contacted">Contacted</option>
                <option value="vob">VOB</option>
                <option value="qualified">Qualified</option>
                <option value="admitted">Admitted</option>
                <option value="lost">Lost</option>
              </select>

              <select
                value={vobFilter === undefined ? '' : vobFilter.toString()}
                onChange={(e) => {
                  setVobFilter(e.target.value === '' ? undefined : e.target.value === 'true')
                  setCurrentPage(1)
                }}
                className="px-4 py-2 bg-background border border-navy-500/50 text-white rounded-brand focus-ring"
              >
                <option value="">All VOB</option>
                <option value="true">VOB Verified</option>
                <option value="false">Not Verified</option>
              </select>

              <select
                value={admittedFilter === undefined ? '' : admittedFilter.toString()}
                onChange={(e) => {
                  setAdmittedFilter(e.target.value === '' ? undefined : e.target.value === 'true')
                  setCurrentPage(1)
                }}
                className="px-4 py-2 bg-background border border-navy-500/50 text-white rounded-brand focus-ring"
              >
                <option value="">All Admission</option>
                <option value="true">Admitted</option>
                <option value="false">Not Admitted</option>
              </select>

              <select
                value={dateRange}
                onChange={(e) => {
                  setDateRange(Number(e.target.value))
                  setCurrentPage(1)
                }}
                className="px-4 py-2 bg-background border border-navy-500/50 text-white rounded-brand focus-ring"
              >
                <option value={0}>All Time</option>
                <option value={7}>Last 7 days</option>
                <option value={30}>Last 30 days</option>
                <option value={90}>Last 90 days</option>
                <option value={365}>Last year</option>
              </select>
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
                    <Badge variant="default" className="flex items-center gap-1">
                      Search: "{debouncedSearchQuery.substring(0, 20)}{debouncedSearchQuery.length > 20 ? '...' : ''}"
                      <button
                        onClick={() => {
                          setSearchQuery('')
                          setDebouncedSearchQuery('')
                        }}
                        className="ml-1 hover:text-red-400"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </Badge>
                  )}
                  {campaignFilter && (
                    <Badge variant="default" className="flex items-center gap-1">
                      Campaign: {campaigns.find(c => c.campaign_id === campaignFilter)?.campaign_name}
                      <button
                        onClick={() => setCampaignFilter(undefined)}
                        className="ml-1 hover:text-red-400"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </Badge>
                  )}
                  {statusFilter && (
                    <Badge variant="default" className="flex items-center gap-1">
                      Status: {statusFilter}
                      <button
                        onClick={() => setStatusFilter('')}
                        className="ml-1 hover:text-red-400"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </Badge>
                  )}
                  {vobFilter !== undefined && (
                    <Badge variant="default" className="flex items-center gap-1">
                      VOB: {vobFilter ? 'Verified' : 'Not Verified'}
                      <button
                        onClick={() => setVobFilter(undefined)}
                        className="ml-1 hover:text-red-400"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </Badge>
                  )}
                  {admittedFilter !== undefined && (
                    <Badge variant="default" className="flex items-center gap-1">
                      Admission: {admittedFilter ? 'Admitted' : 'Not Admitted'}
                      <button
                        onClick={() => setAdmittedFilter(undefined)}
                        className="ml-1 hover:text-red-400"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </Badge>
                  )}
                  {dateRange !== 0 && (
                    <Badge variant="default" className="flex items-center gap-1">
                      <Calendar className="w-3 h-3" />
                      Last {dateRange} days
                      <button
                        onClick={() => setDateRange(0)}
                        className="ml-1 hover:text-red-400"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </Badge>
                  )}
                </div>
                <Button
                  variant="tertiary"
                  size="sm"
                  onClick={clearAllFilters}
                  className="ml-4"
                >
                  Clear All
                </Button>
              </div>
            )}
          </CardContent>
        </Card>

        {/* Error State */}
        {error && (
          <Card className="mb-6 border-red-500/50 bg-red-500/10">
            <CardContent className="pt-6">
              <p className="text-red-400">{error}</p>
            </CardContent>
          </Card>
        )}

        {/* Loading State */}
        {isLoading && (
          <Card className="mb-6">
            <CardContent className="py-12 text-center">
              <div className="inline-block animate-spin rounded-full h-8 w-8 border-b-2 border-cyan-500 mb-3"></div>
              <p className="text-gray-400">Loading leads...</p>
            </CardContent>
          </Card>
        )}

        {/* Leads Table */}
        {!isLoading && leads.length > 0 && (
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div>
                  <CardTitle>Leads</CardTitle>
                  <p className="text-xs text-gray-400 mt-1">
                    Showing {formatNumber((currentPage - 1) * pageSize + 1)}-{formatNumber(Math.min(currentPage * pageSize, totalLeads))} of {formatNumber(totalLeads)} leads
                  </p>
                </div>
                <p className="text-sm text-gray-400">
                  Page {currentPage} of {totalPages}
                </p>
              </div>
            </CardHeader>
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <table className="w-full">
                  <thead className="bg-navy-700/50 border-b border-navy-500/50">
                    <tr>
                      <th className="px-6 py-4 text-left text-xs font-semibold text-cyan-400 uppercase tracking-wider">Lead ID</th>
                      <th className="px-6 py-4 text-left text-xs font-semibold text-cyan-400 uppercase tracking-wider">Campaign</th>
                      <th className="px-6 py-4 text-left text-xs font-semibold text-cyan-400 uppercase tracking-wider">Status</th>
                      <th className="px-6 py-4 text-left text-xs font-semibold text-cyan-400 uppercase tracking-wider">Source</th>
                      <th className="px-6 py-4 text-center text-xs font-semibold text-cyan-400 uppercase tracking-wider">VOB</th>
                      <th className="px-6 py-4 text-center text-xs font-semibold text-cyan-400 uppercase tracking-wider">Admitted</th>
                      <th className="px-6 py-4 text-left text-xs font-semibold text-cyan-400 uppercase tracking-wider">Created</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-navy-500/30">
                    {leads.map((lead) => (
                      <tr
                        key={lead.id}
                        onClick={() => navigate(`/crm/leads/${lead.id}`)}
                        className="hover:bg-navy-700/30 cursor-pointer transition-colors border-l-4 border-transparent hover:border-cyan-500/50 relative"
                      >
                          <td className="px-6 py-4 text-sm font-medium text-white">{lead.lead_id}</td>
                          <td className="px-6 py-4 text-sm text-gray-300">{lead.campaign_name || '-'}</td>
                          <td className="px-6 py-4">
                            <Badge variant={getStatusBadgeVariant(lead.status)}>
                              <span className={getStatusColor(lead.status)}>{lead.status || 'Unknown'}</span>
                            </Badge>
                          </td>
                          <td className="px-6 py-4 text-sm text-gray-300">{lead.lead_source || '-'}</td>
                          <td className="px-6 py-4 text-center">
                            {lead.vob_verified ? (
                              <CheckCircle className="w-5 h-5 text-green-400 mx-auto" />
                            ) : (
                              <XCircle className="w-5 h-5 text-gray-600 mx-auto" />
                            )}
                          </td>
                          <td className="px-6 py-4 text-center">
                            {lead.admitted ? (
                              <CheckCircle className="w-5 h-5 text-green-400 mx-auto" />
                            ) : (
                              <XCircle className="w-5 h-5 text-gray-600 mx-auto" />
                            )}
                          </td>
                          <td className="px-6 py-4 text-sm text-gray-300">
                            {lead.lead_created_at ? new Date(lead.lead_created_at).toLocaleDateString() : '-'}
                          </td>
                        </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Pagination */}
              {totalPages > 1 && (
                <div className="px-6 py-4 border-t border-navy-500/30 flex items-center justify-between">
                  <Button
                    variant="tertiary"
                    size="sm"
                    onClick={() => setCurrentPage(Math.max(1, currentPage - 1))}
                    disabled={currentPage === 1 || isLoading}
                  >
                    Previous
                  </Button>
                  <span className="text-sm text-gray-400">
                    Page {currentPage} of {totalPages}
                  </span>
                  <Button
                    variant="tertiary"
                    size="sm"
                    onClick={() => setCurrentPage(Math.min(totalPages, currentPage + 1))}
                    disabled={currentPage === totalPages || isLoading}
                  >
                    Next
                  </Button>
                </div>
              )}
            </CardContent>
          </Card>
        )}

        {/* Empty State */}
        {!isLoading && leads.length === 0 && (
          <Card>
            <CardContent className="py-12 text-center">
              <Users className="w-12 h-12 text-gray-600 mx-auto mb-3" />
              <p className="text-gray-400">No leads found</p>
              <p className="text-gray-500 text-sm mt-1">
                {searchQuery || statusFilter || vobFilter !== undefined || admittedFilter !== undefined
                  ? 'Try adjusting your filters'
                  : 'Leads will appear here once they are created'}
              </p>
            </CardContent>
          </Card>
        )}
      </main>
    </div>
  )
}
