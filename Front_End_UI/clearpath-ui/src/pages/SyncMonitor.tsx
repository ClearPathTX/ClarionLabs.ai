import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import {
  ArrowLeft,
  RefreshCw,
  Activity,
  AlertCircle,
  Clock,
  ChevronDown,
  ChevronRight,
  Server,
  Loader2,
  XCircle,
  BarChart3,
  LineChart,
  Database,
} from 'lucide-react'
import { analyticsApi } from '../services/analyticsApi'
import type {
  SyncMonitorOverviewResponse,
  AdminOrgStatusResponse,
  AdminSyncJobSummary,
} from '../services/analyticsApi'

type JobFilter = 'all' | 'pending' | 'running' | 'completed' | 'failed'
type PlatformFilter = 'all' | 'meta_ads' | 'google_ads'

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function relativeTime(iso: string | null): string {
  if (!iso) return 'Never'
  const diff = Date.now() - new Date(iso).getTime()
  const mins = Math.floor(diff / 60000)
  if (mins < 1) return 'Just now'
  if (mins < 60) return `${mins}m ago`
  const hrs = Math.floor(mins / 60)
  if (hrs < 24) return `${hrs}h ago`
  const days = Math.floor(hrs / 24)
  return `${days}d ago`
}

function formatPlatform(p: string) {
  if (p === 'meta_ads') return 'Meta Ads'
  if (p === 'google_ads') return 'Google Ads'
  return p
}

function platformIcon(p: string) {
  if (p === 'meta_ads') return <LineChart className="w-4 h-4 text-indigo-400" />
  if (p === 'google_ads') return <BarChart3 className="w-4 h-4 text-blue-400" />
  return <Database className="w-4 h-4 text-gray-400" />
}

function StatusBadge({ status }: { status: string }) {
  switch (status) {
    case 'healthy':
      return <Badge variant="success">Healthy</Badge>
    case 'syncing':
      return <Badge variant="success"><Loader2 className="w-3 h-3 animate-spin mr-1" />Syncing</Badge>
    case 'failing':
      return <Badge variant="error">Failing</Badge>
    case 'no_accounts':
      return <Badge variant="default">No Accounts</Badge>
    default:
      return <Badge>{status}</Badge>
  }
}

function JobStatusBadge({ status }: { status: string }) {
  switch (status) {
    case 'completed':
      return <Badge variant="success">Completed</Badge>
    case 'running':
      return <Badge variant="success"><Loader2 className="w-3 h-3 animate-spin mr-1" />Running</Badge>
    case 'pending':
      return <Badge variant="warning">Pending</Badge>
    case 'failed':
      return <Badge variant="error">Failed</Badge>
    default:
      return <Badge>{status}</Badge>
  }
}

function FilterButton({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      onClick={onClick}
      className={`px-3 py-1 text-xs font-medium rounded-md transition-colors ${
        active
          ? 'bg-cyan-500/20 text-cyan-400 border border-cyan-500/30'
          : 'text-gray-400 hover:text-white hover:bg-navy-700'
      }`}
    >
      {children}
    </button>
  )
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export const SyncMonitor = () => {
  const navigate = useNavigate()
  const [overview, setOverview] = useState<SyncMonitorOverviewResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [expandedOrgId, setExpandedOrgId] = useState<string | null>(null)
  const [orgDetail, setOrgDetail] = useState<AdminOrgStatusResponse | null>(null)
  const [orgDetailLoading, setOrgDetailLoading] = useState(false)
  const [jobFeed, setJobFeed] = useState<AdminSyncJobSummary[]>([])
  const [jobFeedLoading, setJobFeedLoading] = useState(false)
  const [jobFilter, setJobFilter] = useState<JobFilter>('all')
  const [platformFilter, setPlatformFilter] = useState<PlatformFilter>('all')
  const [autoRefresh, setAutoRefresh] = useState(true)
  const [lastUpdated, setLastUpdated] = useState<Date>(new Date())
  const [refreshing, setRefreshing] = useState(false)

  const fetchOverview = async () => {
    try {
      const data = await analyticsApi.getSyncMonitorOverview()
      setOverview(data)
      setLastUpdated(new Date())
      setError(null)
    } catch (err) {
      console.error('Failed to load sync monitor:', err)
      setError('Failed to load sync monitor data')
    } finally {
      setLoading(false)
    }
  }

  const fetchJobFeed = async () => {
    try {
      setJobFeedLoading(true)
      const data = await analyticsApi.getSyncMonitorJobs(
        undefined,
        platformFilter === 'all' ? undefined : platformFilter,
        jobFilter === 'all' ? undefined : jobFilter,
        50
      )
      setJobFeed(data)
    } catch (err) {
      console.error('Failed to load job feed:', err)
    } finally {
      setJobFeedLoading(false)
    }
  }

  const handleRefresh = async () => {
    setRefreshing(true)
    await Promise.all([fetchOverview(), fetchJobFeed()])
    setRefreshing(false)
  }

  useEffect(() => {
    fetchOverview()
    fetchJobFeed()
  }, [])

  useEffect(() => {
    fetchJobFeed()
  }, [jobFilter, platformFilter])

  useEffect(() => {
    if (autoRefresh) {
      const interval = setInterval(() => {
        fetchOverview()
        fetchJobFeed()
      }, 30000)
      return () => clearInterval(interval)
    }
  }, [autoRefresh, jobFilter, platformFilter])

  const handleExpandOrg = async (orgId: string) => {
    if (expandedOrgId === orgId) {
      setExpandedOrgId(null)
      setOrgDetail(null)
      return
    }
    setExpandedOrgId(orgId)
    setOrgDetailLoading(true)
    try {
      const data = await analyticsApi.getSyncMonitorOrgStatus(orgId)
      setOrgDetail(data)
    } catch (err) {
      console.error('Failed to load org detail:', err)
    } finally {
      setOrgDetailLoading(false)
    }
  }

  // ---------------------------------------------------------------------------
  // Loading State
  // ---------------------------------------------------------------------------

  if (loading) {
    return (
      <div className="min-h-screen bg-navy-900 flex items-center justify-center">
        <div className="text-center">
          <Loader2 className="w-12 h-12 text-cyan-500 animate-spin mx-auto mb-4" />
          <p className="text-gray-400">Loading sync monitor...</p>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-navy-900">
      {/* Header */}
      <div className="border-b border-navy-700 bg-surface/50 backdrop-blur-sm sticky top-0 z-10">
        <div className="max-w-6xl mx-auto px-6 py-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-4">
              <button
                onClick={() => navigate('/home')}
                className="p-2 rounded-lg hover:bg-navy-700 transition-colors"
              >
                <ArrowLeft className="w-5 h-5 text-gray-400" />
              </button>
              <div>
                <h1 className="text-2xl font-bold text-white">Sync Monitor</h1>
                <p className="text-sm text-gray-400">
                  All Organizations &middot; Updated {lastUpdated.toLocaleTimeString()}
                </p>
              </div>
            </div>
            <div className="flex items-center gap-3">
              <label className="flex items-center gap-2 text-xs text-gray-500 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={autoRefresh}
                  onChange={(e) => setAutoRefresh(e.target.checked)}
                  className="w-3.5 h-3.5 rounded bg-navy-700 border-navy-600 text-cyan-500 focus:ring-cyan-500/30"
                />
                Auto-refresh
              </label>
              <Button
                variant="tertiary"
                size="sm"
                onClick={handleRefresh}
                disabled={refreshing}
                className="flex items-center gap-2"
              >
                <RefreshCw className={`w-4 h-4 ${refreshing ? 'animate-spin' : ''}`} />
                Refresh
              </Button>
            </div>
          </div>
        </div>
      </div>

      {/* Content */}
      <div className="max-w-6xl mx-auto px-6 py-8 space-y-8">
        {/* Error Alert */}
        {error && (
          <div className="p-4 bg-red-500/10 border border-red-500/30 rounded-lg flex items-start gap-3">
            <AlertCircle className="w-5 h-5 text-red-400 flex-shrink-0 mt-0.5" />
            <div>
              <p className="text-red-400 font-medium">Error</p>
              <p className="text-red-300/80 text-sm">{error}</p>
            </div>
          </div>
        )}

        {/* Summary Stats */}
        {overview && (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <Card className="p-4">
              <div className="flex items-center gap-3">
                <div className="p-2 rounded-lg bg-cyan-500/20">
                  <Server className="w-5 h-5 text-cyan-400" />
                </div>
                <div>
                  <p className="text-sm text-gray-400">Organizations</p>
                  <p className="text-2xl font-bold text-white">{overview.organizations.length}</p>
                </div>
              </div>
            </Card>
            <Card className="p-4">
              <div className="flex items-center gap-3">
                <div className="p-2 rounded-lg bg-blue-500/20">
                  <Activity className="w-5 h-5 text-blue-400" />
                </div>
                <div>
                  <p className="text-sm text-gray-400">Active Syncs</p>
                  <p className="text-2xl font-bold text-white">{overview.total_active_jobs}</p>
                </div>
              </div>
            </Card>
            <Card className="p-4">
              <div className="flex items-center gap-3">
                <div className="p-2 rounded-lg bg-red-500/20">
                  <XCircle className="w-5 h-5 text-red-400" />
                </div>
                <div>
                  <p className="text-sm text-gray-400">Failing Accounts</p>
                  <p className={`text-2xl font-bold ${overview.total_failing_accounts > 0 ? 'text-red-400' : 'text-white'}`}>
                    {overview.total_failing_accounts}
                  </p>
                </div>
              </div>
            </Card>
          </div>
        )}

        {/* Organization Health Table */}
        {overview && (
          <div>
            <h2 className="text-lg font-semibold text-white mb-4 flex items-center gap-2">
              <Server className="w-5 h-5 text-gray-400" />
              Organization Sync Health
            </h2>
            <Card className="overflow-hidden">
              <div className="divide-y divide-navy-700">
                {overview.organizations.map((org) => (
                  <div key={org.organization_id}>
                    <button
                      onClick={() => handleExpandOrg(org.organization_id)}
                      className="w-full px-5 py-4 flex items-center gap-4 hover:bg-navy-800/50 transition-colors text-left"
                    >
                      {expandedOrgId === org.organization_id ? (
                        <ChevronDown className="w-4 h-4 text-gray-500 shrink-0" />
                      ) : (
                        <ChevronRight className="w-4 h-4 text-gray-500 shrink-0" />
                      )}
                      <div className="flex-1 min-w-0">
                        <div className="text-sm font-medium text-white truncate">{org.organization_name}</div>
                        <div className="text-xs text-gray-500 mt-0.5">
                          {org.meta_accounts_count > 0 && `${org.meta_accounts_count} Meta`}
                          {org.meta_accounts_count > 0 && org.google_accounts_count > 0 && ' · '}
                          {org.google_accounts_count > 0 && `${org.google_accounts_count} Google`}
                          {org.meta_accounts_count === 0 && org.google_accounts_count === 0 && 'No accounts connected'}
                        </div>
                      </div>
                      <div className="flex items-center gap-4 shrink-0">
                        {org.active_jobs > 0 && (
                          <span className="text-xs text-blue-400 font-medium">{org.active_jobs} active</span>
                        )}
                        {org.failing_accounts > 0 && (
                          <span className="text-xs text-red-400 font-medium">{org.failing_accounts} failing</span>
                        )}
                        {org.last_activity && (
                          <span className="text-xs text-gray-500 hidden sm:inline">{relativeTime(org.last_activity)}</span>
                        )}
                        <StatusBadge status={org.status} />
                      </div>
                    </button>

                    {/* Expanded org detail */}
                    {expandedOrgId === org.organization_id && (
                      <div className="px-5 pb-5 pl-14 space-y-5 border-t border-navy-700 bg-navy-800/30">
                        {orgDetailLoading ? (
                          <div className="flex items-center gap-2 py-6 text-gray-400 text-sm">
                            <Loader2 className="w-4 h-4 animate-spin" /> Loading organization details...
                          </div>
                        ) : orgDetail ? (
                          <>
                            {/* Connected Accounts */}
                            {orgDetail.connected_accounts.length > 0 && (
                              <div className="pt-4">
                                <h3 className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3">Connected Accounts</h3>
                                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                                  {orgDetail.connected_accounts.map((acc) => (
                                    <div key={acc.id} className="bg-navy-800/50 rounded-lg p-4 border border-navy-700">
                                      <div className="flex items-center justify-between mb-2">
                                        <div className="flex items-center gap-2">
                                          {platformIcon(acc.platform)}
                                          <span className="text-sm font-medium text-white">
                                            {acc.account_name || acc.account_id}
                                          </span>
                                        </div>
                                        {acc.consecutive_failures >= 3 ? (
                                          <Badge variant="error">Failing</Badge>
                                        ) : acc.sync_enabled ? (
                                          <Badge variant="success">Active</Badge>
                                        ) : (
                                          <Badge variant="default">Disabled</Badge>
                                        )}
                                      </div>
                                      <div className="flex flex-wrap items-center gap-3 text-xs text-gray-500">
                                        <span>{formatPlatform(acc.platform)}</span>
                                        <span>ID: {acc.account_id}</span>
                                        {acc.last_sync_at && (
                                          <span className="flex items-center gap-1">
                                            <Clock className="w-3 h-3" />
                                            {relativeTime(acc.last_sync_at)}
                                          </span>
                                        )}
                                        {acc.consecutive_failures > 0 && (
                                          <span className="text-red-400">{acc.consecutive_failures} failures</span>
                                        )}
                                      </div>
                                      {acc.historical_sync_status && acc.historical_sync_status !== 'completed' && (
                                        <p className="text-xs text-yellow-400 mt-1.5">Backfill: {acc.historical_sync_status}</p>
                                      )}
                                    </div>
                                  ))}
                                </div>
                              </div>
                            )}

                            {/* Recent Jobs for this org */}
                            {orgDetail.recent_jobs.length > 0 && (
                              <div>
                                <h3 className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3">
                                  Recent Jobs ({orgDetail.recent_jobs.length})
                                </h3>
                                <div className="space-y-1.5">
                                  {orgDetail.recent_jobs.slice(0, 10).map((job) => (
                                    <div key={job.id} className="bg-navy-800/50 rounded-lg px-4 py-2.5 border border-navy-700 flex items-center gap-3 text-sm">
                                      <div className="shrink-0">{platformIcon(job.platform)}</div>
                                      <span className="text-xs text-gray-400 w-28 shrink-0">{job.job_type.replace(/_/g, ' ')}</span>
                                      <JobStatusBadge status={job.status} />
                                      {job.processed_items > 0 && (
                                        <span className="text-xs text-gray-500">
                                          {job.processed_items}{job.total_items ? `/${job.total_items}` : ''} items
                                        </span>
                                      )}
                                      {job.error_message && (
                                        <span className="text-xs text-red-400 truncate max-w-48" title={job.error_message}>
                                          {job.error_message}
                                        </span>
                                      )}
                                      <span className="text-xs text-gray-500 ml-auto shrink-0">{relativeTime(job.created_at)}</span>
                                    </div>
                                  ))}
                                </div>
                              </div>
                            )}

                            {orgDetail.connected_accounts.length === 0 && orgDetail.recent_jobs.length === 0 && (
                              <p className="text-sm text-gray-500 py-4">No accounts or jobs found for this organization.</p>
                            )}
                          </>
                        ) : null}
                      </div>
                    )}
                  </div>
                ))}
                {overview.organizations.length === 0 && (
                  <div className="px-5 py-12 text-center text-gray-500 text-sm">
                    No active organizations found
                  </div>
                )}
              </div>
            </Card>
          </div>
        )}

        {/* Cross-Org Job Feed */}
        <div>
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-lg font-semibold text-white flex items-center gap-2">
              <Activity className="w-5 h-5 text-gray-400" />
              Cross-Org Job Feed
            </h2>
          </div>

          {/* Filters */}
          <div className="flex flex-wrap gap-2 mb-4">
            <div className="flex gap-1 bg-navy-800 rounded-lg p-1">
              <FilterButton active={platformFilter === 'all'} onClick={() => setPlatformFilter('all')}>All</FilterButton>
              <FilterButton active={platformFilter === 'meta_ads'} onClick={() => setPlatformFilter('meta_ads')}>Meta Ads</FilterButton>
              <FilterButton active={platformFilter === 'google_ads'} onClick={() => setPlatformFilter('google_ads')}>Google Ads</FilterButton>
            </div>
            <div className="flex gap-1 bg-navy-800 rounded-lg p-1">
              <FilterButton active={jobFilter === 'all'} onClick={() => setJobFilter('all')}>All</FilterButton>
              <FilterButton active={jobFilter === 'running'} onClick={() => setJobFilter('running')}>Running</FilterButton>
              <FilterButton active={jobFilter === 'completed'} onClick={() => setJobFilter('completed')}>Completed</FilterButton>
              <FilterButton active={jobFilter === 'failed'} onClick={() => setJobFilter('failed')}>Failed</FilterButton>
            </div>
          </div>

          <Card className="overflow-hidden">
            <div className="divide-y divide-navy-700">
              {jobFeedLoading && jobFeed.length === 0 ? (
                <div className="px-5 py-12 flex items-center justify-center text-gray-400">
                  <Loader2 className="w-4 h-4 animate-spin mr-2" /> Loading jobs...
                </div>
              ) : jobFeed.length > 0 ? (
                jobFeed.map((job) => (
                  <div key={job.id} className="px-5 py-3 flex items-center gap-3 hover:bg-navy-800/50 transition-colors text-sm">
                    <div className="shrink-0">{platformIcon(job.platform)}</div>
                    <span className="text-xs text-gray-400 w-28 shrink-0 truncate" title={job.organization_name || ''}>
                      {job.organization_name || job.organization_id.slice(0, 8)}
                    </span>
                    <span className="text-xs text-gray-500 w-20 shrink-0">{formatPlatform(job.platform)}</span>
                    <span className="text-xs text-gray-400 w-28 shrink-0">{job.job_type.replace(/_/g, ' ')}</span>
                    <JobStatusBadge status={job.status} />
                    {job.processed_items > 0 && (
                      <span className="text-xs text-gray-500">
                        {job.processed_items}{job.total_items ? `/${job.total_items}` : ''} items
                      </span>
                    )}
                    {job.error_message && (
                      <span className="text-xs text-red-400 truncate max-w-48" title={job.error_message}>
                        {job.error_message}
                      </span>
                    )}
                    <span className="text-xs text-gray-500 ml-auto shrink-0">{relativeTime(job.created_at)}</span>
                  </div>
                ))
              ) : (
                <div className="px-5 py-12 text-center text-gray-500 text-sm">
                  No sync jobs found
                </div>
              )}
            </div>
          </Card>
        </div>
      </div>
    </div>
  )
}
