import { useState, useEffect, useCallback, useRef, useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  ArrowLeft,
  RefreshCw,
  Activity,
  AlertTriangle,
  TrendingUp,
  Database,
  Clock,
  ChevronDown,
  ChevronUp,
  ChevronRight,
  Loader2,
  LineChart,
  BarChart3,
} from 'lucide-react'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { analyticsApi } from '../services/analyticsApi'
import type {
  OrgSyncOverview,
  SyncMonitorOverviewResponse,
  AdminSyncJobSummary,
  AdminConnectedAccountStatus,
  AdminOrgStatusResponse,
  AdminSyncMetrics,
  ConnectionHealthResponse,
} from '../services/analyticsApi'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

type SortField =
  | 'organization_name'
  | 'platforms'
  | 'accounts'
  | 'active_jobs'
  | 'failing_accounts'
  | 'last_activity'
  | 'status'
type SortOrder = 'asc' | 'desc'
type JobStatusFilter = 'all' | 'pending' | 'running' | 'completed' | 'failed'
type PlatformFilter = 'all' | 'meta_ads' | 'google_ads'

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function relativeTime(iso: string | null): string {
  if (!iso) return 'Never'
  const diff = Date.now() - new Date(iso).getTime()
  if (diff < 0) return 'Just now'
  const secs = Math.floor(diff / 1000)
  if (secs < 60) return 'Just now'
  const mins = Math.floor(secs / 60)
  if (mins < 60) return `${mins}m ago`
  const hrs = Math.floor(mins / 60)
  if (hrs < 24) return `${hrs}h ago`
  const days = Math.floor(hrs / 24)
  return `${days}d ago`
}

function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null || seconds <= 0) return '--'
  const s = Math.round(seconds)
  if (s < 60) return `${s}s`
  const m = Math.floor(s / 60)
  const remainder = s % 60
  if (m < 60) return `${m}m ${remainder}s`
  const h = Math.floor(m / 60)
  const mRem = m % 60
  return `${h}h ${mRem}m`
}

function formatNumber(n: number | null | undefined): string {
  if (n == null) return '0'
  return n.toLocaleString()
}

function jobDuration(startedAt: string | null, completedAt: string | null): string {
  if (!startedAt) return '--'
  const start = new Date(startedAt).getTime()
  const end = completedAt ? new Date(completedAt).getTime() : Date.now()
  const diffSec = Math.max(0, Math.floor((end - start) / 1000))
  return formatDuration(diffSec)
}

interface PlatformInfo {
  name: string
  icon: React.ReactNode
  color: string
}

function getPlatform(key: string): PlatformInfo {
  if (key === 'meta_ads') {
    return { name: 'Meta Ads', icon: <LineChart className="w-4 h-4 text-indigo-400" />, color: 'indigo' }
  }
  if (key === 'google_ads') {
    return { name: 'Google Ads', icon: <BarChart3 className="w-4 h-4 text-blue-400" />, color: 'blue' }
  }
  return { name: key, icon: <Database className="w-4 h-4 text-gray-400" />, color: 'gray' }
}

function statusBadge(status: string) {
  switch (status) {
    case 'completed':
      return <Badge variant="success">Completed</Badge>
    case 'running':
      return (
        <Badge variant="success">
          <Loader2 className="w-3 h-3 animate-spin mr-1" />
          Running
        </Badge>
      )
    case 'pending':
      return <Badge variant="warning">Pending</Badge>
    case 'failed':
      return <Badge variant="error">Failed</Badge>
    default:
      return <Badge>{status}</Badge>
  }
}

function orgStatusBadge(status: string) {
  switch (status) {
    case 'healthy':
      return <Badge variant="success">Healthy</Badge>
    case 'syncing':
      return (
        <Badge variant="success">
          <span className="relative flex h-2 w-2 mr-1.5">
            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-green-400 opacity-75" />
            <span className="relative inline-flex rounded-full h-2 w-2 bg-green-500" />
          </span>
          Syncing
        </Badge>
      )
    case 'failing':
      return <Badge variant="error">Failing</Badge>
    case 'stale':
      return <Badge variant="warning">Stale</Badge>
    case 'warning':
      return <Badge variant="warning">Warning</Badge>
    case 'no_accounts':
      return <Badge variant="default">No Accounts</Badge>
    default:
      return <Badge>{status}</Badge>
  }
}

function accountHealthBadge(account: AdminConnectedAccountStatus) {
  if (!account.is_active) return <Badge variant="default">Inactive</Badge>
  if (!account.sync_enabled) return <Badge variant="default">Disabled</Badge>
  if (account.consecutive_failures >= 3) return <Badge variant="error">Failing</Badge>
  // Stale: no sync in 48h (or never synced while enabled)
  if (account.last_sync_at) {
    const hoursSince = (Date.now() - new Date(account.last_sync_at).getTime()) / (1000 * 60 * 60)
    if (hoursSince > 48) return <Badge variant="warning">Stale</Badge>
  } else if (account.sync_enabled) {
    return <Badge variant="warning">Awaiting Sync</Badge>
  }
  // Warning: 1-2 failures
  if (account.consecutive_failures > 0) return <Badge variant="warning">Warning</Badge>
  return <Badge variant="success">Healthy</Badge>
}

// ---------------------------------------------------------------------------
// Sub-components
// ---------------------------------------------------------------------------

function FilterPill({
  active,
  onClick,
  children,
}: {
  active: boolean
  onClick: () => void
  children: React.ReactNode
}) {
  return (
    <button
      onClick={onClick}
      className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors ${
        active
          ? 'bg-cyan-500/20 text-cyan-400 border border-cyan-500/30'
          : 'text-gray-400 hover:text-white hover:bg-navy-700'
      }`}
    >
      {children}
    </button>
  )
}

function SortHeader({
  field,
  label,
  currentField,
  currentOrder,
  onSort,
  align = 'left',
}: {
  field: SortField
  label: string
  currentField: SortField
  currentOrder: SortOrder
  onSort: (field: SortField) => void
  align?: 'left' | 'right' | 'center'
}) {
  const isActive = currentField === field
  const alignClass =
    align === 'right' ? 'justify-end' : align === 'center' ? 'justify-center' : 'justify-start'

  return (
    <th className={`px-4 py-3 text-${align}`}>
      <button
        onClick={() => onSort(field)}
        className={`flex items-center gap-1 ${alignClass} w-full text-xs uppercase tracking-wider font-semibold transition-colors ${
          isActive ? 'text-cyan-400' : 'text-gray-400 hover:text-gray-200'
        }`}
      >
        {label}
        {isActive ? (
          currentOrder === 'asc' ? (
            <ChevronUp className="w-3 h-3" />
          ) : (
            <ChevronDown className="w-3 h-3" />
          )
        ) : (
          <ChevronDown className="w-3 h-3 opacity-30" />
        )}
      </button>
    </th>
  )
}

// ---------------------------------------------------------------------------
// Expanded Job Detail Row
// ---------------------------------------------------------------------------

function JobExpandedDetail({ job }: { job: AdminSyncJobSummary }) {
  return (
    <div className="px-4 py-3 bg-navy-800/30 border-t border-navy-700/50 text-xs space-y-2">
      {job.error_message && (
        <div>
          <span className="text-red-400 font-semibold">Error: </span>
          <span className="text-red-300">{job.error_message}</span>
        </div>
      )}
      {job.error_details && Object.keys(job.error_details).length > 0 && (
        <div>
          <span className="text-gray-400 font-semibold">Error Details:</span>
          <pre className="mt-1 text-gray-500 bg-navy-900/50 rounded p-2 overflow-x-auto max-h-32">
            {JSON.stringify(job.error_details, null, 2)}
          </pre>
        </div>
      )}
      <div className="flex flex-wrap gap-x-6 gap-y-1 text-gray-500">
        {job.date_start && (
          <span>
            <span className="text-gray-400">Date Range: </span>
            {job.date_start} to {job.date_end || 'now'}
          </span>
        )}
        <span>
          <span className="text-gray-400">Retries: </span>
          {job.retry_count}/{job.max_retries}
        </span>
        {job.account_id && (
          <span>
            <span className="text-gray-400">Account: </span>
            {job.account_id}
          </span>
        )}
        <span>
          <span className="text-gray-400">Job ID: </span>
          {job.id.slice(0, 8)}...
        </span>
        {job.started_at && (
          <span>
            <span className="text-gray-400">Started: </span>
            {new Date(job.started_at).toLocaleString()}
          </span>
        )}
        {job.completed_at && (
          <span>
            <span className="text-gray-400">Completed: </span>
            {new Date(job.completed_at).toLocaleString()}
          </span>
        )}
      </div>
      {job.progress_details && Object.keys(job.progress_details).length > 0 && (
        <div>
          <span className="text-gray-400 font-semibold">Progress Details:</span>
          <div className="mt-1 flex flex-wrap gap-x-5 gap-y-1">
            {Object.entries(job.progress_details).map(([k, v]) => (
              <span key={k} className="text-gray-500">
                <span className="text-gray-400">{k.replace(/_/g, ' ')}: </span>
                {typeof v === 'object' ? JSON.stringify(v) : String(v)}
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Expanded Org Detail
// ---------------------------------------------------------------------------

function OrgDetailPanel({
  orgDetail,
  loading,
}: {
  orgDetail: AdminOrgStatusResponse | null
  loading: boolean
}) {
  const [expandedJobId, setExpandedJobId] = useState<string | null>(null)

  if (loading) {
    return (
      <div className="flex items-center justify-center py-10">
        <Loader2 className="w-6 h-6 text-cyan-500 animate-spin" />
      </div>
    )
  }

  if (!orgDetail) return null

  return (
    <div className="px-6 py-5 bg-navy-800/20 border-t border-navy-700/50 animate-in fade-in duration-200">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Left: Connected Accounts */}
        <div>
          <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-3">
            Connected Accounts ({orgDetail.connected_accounts.length})
          </h4>
          {orgDetail.connected_accounts.length === 0 ? (
            <p className="text-sm text-gray-500">No connected accounts.</p>
          ) : (
            <div className="space-y-2">
              {orgDetail.connected_accounts.map((acc) => {
                const plat = getPlatform(acc.platform)
                return (
                  <div
                    key={acc.id}
                    className="bg-navy-800/50 rounded-lg p-4 border border-navy-700/50"
                  >
                    <div className="flex items-center justify-between mb-2">
                      <div className="flex items-center gap-2">
                        {plat.icon}
                        <span className="text-sm font-medium text-white">
                          {acc.account_name || acc.account_id}
                        </span>
                      </div>
                      {accountHealthBadge(acc)}
                    </div>
                    <div className="flex flex-wrap items-center gap-3 text-xs text-gray-500">
                      <span>{plat.name}</span>
                      <span>ID: {acc.account_id}</span>
                      {acc.last_sync_at && (
                        <span className="flex items-center gap-1">
                          <Clock className="w-3 h-3" />
                          {relativeTime(acc.last_sync_at)}
                        </span>
                      )}
                      {acc.consecutive_failures > 0 && (
                        <span className="text-red-400">
                          {acc.consecutive_failures} consecutive failure{acc.consecutive_failures > 1 ? 's' : ''}
                        </span>
                      )}
                    </div>
                    {acc.last_sync_error && (
                      <p className="text-xs text-red-400/80 mt-2 truncate" title={acc.last_sync_error}>
                        {acc.last_sync_error}
                      </p>
                    )}
                    {acc.last_sync_at && (() => {
                      const hoursSince = Math.floor((Date.now() - new Date(acc.last_sync_at!).getTime()) / (1000 * 60 * 60))
                      if (hoursSince > 48) {
                        return (
                          <p className="text-xs text-yellow-400/80 mt-1">
                            Last sync was {hoursSince}h ago (stale)
                          </p>
                        )
                      }
                      return null
                    })()}
                    {acc.historical_sync_status && acc.historical_sync_status !== 'completed' && (
                      <p className="text-xs text-yellow-400 mt-1">
                        Backfill: {acc.historical_sync_status}
                        {acc.historical_sync_completed_at && ` (${relativeTime(acc.historical_sync_completed_at)})`}
                      </p>
                    )}
                  </div>
                )
              })}
            </div>
          )}
        </div>

        {/* Right: Recent Jobs */}
        <div>
          <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-3">
            Recent Jobs ({orgDetail.recent_jobs.length})
          </h4>
          {orgDetail.recent_jobs.length === 0 ? (
            <p className="text-sm text-gray-500">No recent jobs.</p>
          ) : (
            <div className="space-y-1">
              {orgDetail.recent_jobs.slice(0, 10).map((job) => {
                const plat = getPlatform(job.platform)
                const isExpanded = expandedJobId === job.id
                return (
                  <div key={job.id}>
                    <button
                      onClick={() => setExpandedJobId(isExpanded ? null : job.id)}
                      className="w-full bg-navy-800/50 rounded-lg px-3 py-2.5 border border-navy-700/50 flex items-center gap-2 text-sm hover:bg-navy-700/30 transition-colors text-left"
                    >
                      <div className="shrink-0">{plat.icon}</div>
                      <span className="text-xs text-gray-400 w-24 shrink-0 truncate">
                        {job.job_type.replace(/_/g, ' ')}
                      </span>
                      <div className="shrink-0">{statusBadge(job.status)}</div>
                      {job.processed_items > 0 && (
                        <span className="text-xs text-gray-500">
                          {formatNumber(job.processed_items)}
                          {job.total_items ? `/${formatNumber(job.total_items)}` : ''} items
                        </span>
                      )}
                      <span className="text-xs text-gray-500 ml-auto shrink-0">
                        {jobDuration(job.started_at, job.completed_at)}
                      </span>
                      <span className="text-xs text-gray-500 shrink-0 w-16 text-right">
                        {relativeTime(job.created_at)}
                      </span>
                      <ChevronRight
                        className={`w-3 h-3 text-gray-600 shrink-0 transition-transform ${isExpanded ? 'rotate-90' : ''}`}
                      />
                    </button>
                    {isExpanded && <JobExpandedDetail job={job} />}
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </div>

      {orgDetail.connected_accounts.length === 0 && orgDetail.recent_jobs.length === 0 && (
        <p className="text-sm text-gray-500 py-4 text-center">
          No accounts or jobs found for this organization.
        </p>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Main Component
// ---------------------------------------------------------------------------

export const AdminSyncDashboard = () => {
  const navigate = useNavigate()

  // Data state
  const [overview, setOverview] = useState<SyncMonitorOverviewResponse | null>(null)
  const [metrics, setMetrics] = useState<AdminSyncMetrics | null>(null)
  const [jobFeed, setJobFeed] = useState<AdminSyncJobSummary[]>([])
  const [healthData, setHealthData] = useState<ConnectionHealthResponse | null>(null)

  // Loading
  const [initialLoading, setInitialLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [jobFeedLoading, setJobFeedLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Org expansion
  const [expandedOrgId, setExpandedOrgId] = useState<string | null>(null)
  const [orgDetailCache, setOrgDetailCache] = useState<Record<string, AdminOrgStatusResponse>>({})
  const [orgDetailLoading, setOrgDetailLoading] = useState(false)

  // Sort
  const [sortField, setSortField] = useState<SortField>('failing_accounts')
  const [sortOrder, setSortOrder] = useState<SortOrder>('desc')

  // Filters
  const [jobStatusFilter, setJobStatusFilter] = useState<JobStatusFilter>('all')
  const [platformFilter, setPlatformFilter] = useState<PlatformFilter>('all')

  // Job feed expansion
  const [expandedFeedJobId, setExpandedFeedJobId] = useState<string | null>(null)
  const [jobFeedLimit, setJobFeedLimit] = useState(50)

  // Auto-refresh
  const [autoRefresh, setAutoRefresh] = useState(true)
  const [lastUpdated, setLastUpdated] = useState<Date>(new Date())

  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null)

  // -------------------------------------------------------------------------
  // Data fetching
  // -------------------------------------------------------------------------

  const fetchOverviewAndMetrics = useCallback(async () => {
    try {
      const [overviewData, metricsData, healthResult] = await Promise.all([
        analyticsApi.getSyncMonitorOverview(),
        analyticsApi.getSyncMonitorMetrics(),
        analyticsApi.getConnectionHealth().catch(() => null),
      ])
      setOverview(overviewData)
      setMetrics(metricsData)
      if (healthResult) setHealthData(healthResult)
      setLastUpdated(new Date())
      setError(null)
    } catch (err) {
      console.error('Failed to fetch sync overview/metrics:', err)
      setError('Failed to load sync monitor data. Check your connection and permissions.')
    }
  }, [])

  const fetchJobFeed = useCallback(async (limit?: number) => {
    try {
      setJobFeedLoading(true)
      const data = await analyticsApi.getSyncMonitorJobs(
        undefined,
        platformFilter === 'all' ? undefined : platformFilter,
        jobStatusFilter === 'all' ? undefined : jobStatusFilter,
        limit ?? jobFeedLimit
      )
      setJobFeed(data)
    } catch (err) {
      console.error('Failed to fetch job feed:', err)
    } finally {
      setJobFeedLoading(false)
    }
  }, [platformFilter, jobStatusFilter, jobFeedLimit])

  const fetchOrgDetail = useCallback(async (orgId: string, forceRefresh = false) => {
    if (!forceRefresh && orgDetailCache[orgId]) return
    setOrgDetailLoading(true)
    try {
      const data = await analyticsApi.getSyncMonitorOrgStatus(orgId)
      setOrgDetailCache((prev) => ({ ...prev, [orgId]: data }))
    } catch (err) {
      console.error('Failed to fetch org detail:', err)
    } finally {
      setOrgDetailLoading(false)
    }
  }, [orgDetailCache])

  // Initial load
  useEffect(() => {
    const init = async () => {
      await Promise.all([fetchOverviewAndMetrics(), fetchJobFeed()])
      setInitialLoading(false)
    }
    init()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Re-fetch job feed when filters change
  useEffect(() => {
    if (!initialLoading) {
      setJobFeedLimit(50)
      fetchJobFeed(50)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobStatusFilter, platformFilter])

  // Auto-refresh interval
  useEffect(() => {
    if (intervalRef.current) {
      clearInterval(intervalRef.current)
      intervalRef.current = null
    }

    if (autoRefresh) {
      intervalRef.current = setInterval(async () => {
        await fetchOverviewAndMetrics()
        await fetchJobFeed()
        // Refresh expanded org detail if one is open
        if (expandedOrgId) {
          const data = await analyticsApi.getSyncMonitorOrgStatus(expandedOrgId)
          setOrgDetailCache((prev) => ({ ...prev, [expandedOrgId]: data }))
        }
      }, 30000)
    }

    return () => {
      if (intervalRef.current) {
        clearInterval(intervalRef.current)
      }
    }
  }, [autoRefresh, expandedOrgId, fetchOverviewAndMetrics, fetchJobFeed])

  // Manual refresh
  const handleRefresh = async () => {
    setRefreshing(true)
    // Clear org detail cache so expanded orgs re-fetch fresh data
    setOrgDetailCache({})
    await Promise.all([fetchOverviewAndMetrics(), fetchJobFeed()])
    if (expandedOrgId) {
      await fetchOrgDetail(expandedOrgId, true)
    }
    setRefreshing(false)
  }

  // Load more jobs
  const handleLoadMore = async () => {
    const newLimit = jobFeedLimit + 50
    setJobFeedLimit(newLimit)
    await fetchJobFeed(newLimit)
  }

  // -------------------------------------------------------------------------
  // Org expand/collapse
  // -------------------------------------------------------------------------

  const handleExpandOrg = (orgId: string) => {
    if (expandedOrgId === orgId) {
      setExpandedOrgId(null)
      return
    }
    setExpandedOrgId(orgId)
    fetchOrgDetail(orgId)
  }

  // -------------------------------------------------------------------------
  // Sort
  // -------------------------------------------------------------------------

  const handleSort = (field: SortField) => {
    if (sortField === field) {
      setSortOrder((prev) => (prev === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortField(field)
      setSortOrder(field === 'failing_accounts' ? 'desc' : 'asc')
    }
  }

  const sortedOrgs = useMemo(() => {
    if (!overview) return []
    const orgs = [...overview.organizations]
    orgs.sort((a, b) => {
      let aVal: string | number
      let bVal: string | number

      switch (sortField) {
        case 'organization_name':
          aVal = a.organization_name.toLowerCase()
          bVal = b.organization_name.toLowerCase()
          break
        case 'platforms': {
          const aPlatforms = (a.meta_accounts_count > 0 ? 1 : 0) + (a.google_accounts_count > 0 ? 1 : 0)
          const bPlatforms = (b.meta_accounts_count > 0 ? 1 : 0) + (b.google_accounts_count > 0 ? 1 : 0)
          aVal = aPlatforms
          bVal = bPlatforms
          break
        }
        case 'accounts':
          aVal = a.meta_accounts_count + a.google_accounts_count
          bVal = b.meta_accounts_count + b.google_accounts_count
          break
        case 'active_jobs':
          aVal = a.active_jobs
          bVal = b.active_jobs
          break
        case 'failing_accounts':
          aVal = a.failing_accounts
          bVal = b.failing_accounts
          break
        case 'last_activity':
          aVal = a.last_activity ? new Date(a.last_activity).getTime() : 0
          bVal = b.last_activity ? new Date(b.last_activity).getTime() : 0
          break
        case 'status': {
          const statusOrder: Record<string, number> = { failing: 0, stale: 1, warning: 2, syncing: 3, healthy: 4, no_accounts: 5 }
          aVal = statusOrder[a.status] ?? 6
          bVal = statusOrder[b.status] ?? 6
          break
        }
        default:
          aVal = 0
          bVal = 0
      }

      if (typeof aVal === 'string') {
        return sortOrder === 'asc' ? aVal.localeCompare(bVal as string) : (bVal as string).localeCompare(aVal)
      }
      return sortOrder === 'asc' ? (aVal as number) - (bVal as number) : (bVal as number) - (aVal as number)
    })
    return orgs
  }, [overview, sortField, sortOrder])

  // -------------------------------------------------------------------------
  // KPI derived values
  // -------------------------------------------------------------------------

  const successRate = metrics?.sync_success_rate_7d
  const successRateColor =
    successRate == null
      ? 'text-gray-400'
      : successRate >= 95
        ? 'text-green-400'
        : successRate >= 85
          ? 'text-yellow-400'
          : 'text-red-400'

  const successRateBorderHover =
    successRate == null
      ? 'hover:border-gray-500/50'
      : successRate >= 95
        ? 'hover:border-green-500/50'
        : successRate >= 85
          ? 'hover:border-yellow-500/50'
          : 'hover:border-red-500/50'

  // -------------------------------------------------------------------------
  // Loading state
  // -------------------------------------------------------------------------

  if (initialLoading) {
    return (
      <div className="min-h-screen bg-navy-900 flex items-center justify-center">
        <div className="text-center">
          <Loader2 className="w-12 h-12 text-cyan-500 animate-spin mx-auto mb-4" />
          <p className="text-gray-400">Loading sync monitor...</p>
        </div>
      </div>
    )
  }

  // -------------------------------------------------------------------------
  // Render
  // -------------------------------------------------------------------------

  return (
    <div className="min-h-screen bg-navy-900 text-white">
      {/* ----------------------------------------------------------------- */}
      {/* Header */}
      {/* ----------------------------------------------------------------- */}
      <div className="border-b border-navy-700 bg-surface/50 backdrop-blur-sm sticky top-0 z-20">
        <div className="max-w-7xl mx-auto px-6 py-4">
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
                <p className="text-sm text-gray-400">Cross-organization sync health</p>
              </div>
            </div>
            <div className="flex items-center gap-4">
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
              <span className="text-xs text-gray-500 hidden sm:inline">
                Last updated: {lastUpdated.toLocaleTimeString()}
              </span>
            </div>
          </div>
        </div>
      </div>

      <div className="max-w-7xl mx-auto px-6 py-8 space-y-8">
        {/* Error */}
        {error && (
          <div className="p-4 bg-red-500/10 border border-red-500/30 rounded-lg flex items-start gap-3">
            <AlertTriangle className="w-5 h-5 text-red-400 flex-shrink-0 mt-0.5" />
            <div>
              <p className="text-red-400 font-medium">Error</p>
              <p className="text-red-300/80 text-sm">{error}</p>
            </div>
          </div>
        )}

        {/* --------------------------------------------------------------- */}
        {/* Section 1: Global KPIs */}
        {/* --------------------------------------------------------------- */}
        {metrics && overview && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
            {/* Success Rate (7d) */}
            <div
              className={`bg-navy-800/50 border border-navy-600/30 rounded-xl p-5 transition-colors ${successRateBorderHover}`}
            >
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-gray-400 text-sm">Success Rate (7d)</p>
                  <p className={`text-3xl font-bold mt-1 ${successRateColor}`}>
                    {successRate != null ? `${successRate.toFixed(1)}%` : '--'}
                  </p>
                  <p className="text-xs text-gray-500 mt-1">
                    {formatNumber(metrics.jobs_completed_24h)} completed / {formatNumber(metrics.jobs_failed_24h)} failed (24h)
                  </p>
                </div>
                <div className="p-3 rounded-xl bg-green-500/20">
                  <TrendingUp className="w-6 h-6 text-green-400" />
                </div>
              </div>
            </div>

            {/* Active Syncs */}
            <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-5 hover:border-blue-500/50 transition-colors">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-gray-400 text-sm">Active Syncs</p>
                  <div className="flex items-center gap-2 mt-1">
                    <p className="text-3xl font-bold text-blue-400">
                      {overview.total_active_jobs}
                    </p>
                    {overview.total_active_jobs > 0 && (
                      <span className="relative flex h-3 w-3">
                        <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-blue-400 opacity-75" />
                        <span className="relative inline-flex rounded-full h-3 w-3 bg-blue-500" />
                      </span>
                    )}
                  </div>
                  {metrics.oldest_pending_job_minutes != null && metrics.oldest_pending_job_minutes > 0 && (
                    <p className="text-xs text-gray-500 mt-1">
                      Oldest pending: {formatDuration(metrics.oldest_pending_job_minutes * 60)}
                    </p>
                  )}
                </div>
                <div className="p-3 rounded-xl bg-blue-500/20">
                  <Activity className="w-6 h-6 text-blue-400" />
                </div>
              </div>
            </div>

            {/* Items Synced (24h) */}
            <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-5 hover:border-cyan-500/50 transition-colors">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-gray-400 text-sm">Items Synced (24h)</p>
                  <p className="text-3xl font-bold text-cyan-400 mt-1">
                    {formatNumber(metrics.total_items_synced_24h)}
                  </p>
                  <p className="text-xs text-gray-500 mt-1">
                    {formatNumber(metrics.total_items_synced_7d)} (7d)
                    {metrics.avg_sync_duration_seconds != null && (
                      <> &middot; Avg {formatDuration(metrics.avg_sync_duration_seconds)}</>
                    )}
                  </p>
                </div>
                <div className="p-3 rounded-xl bg-cyan-500/20">
                  <Database className="w-6 h-6 text-cyan-400" />
                </div>
              </div>
            </div>

            {/* Failing Accounts */}
            <div
              className={`bg-navy-800/50 border border-navy-600/30 rounded-xl p-5 transition-colors ${
                overview.total_failing_accounts > 0 ? 'hover:border-red-500/50' : 'hover:border-gray-500/50'
              }`}
            >
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-gray-400 text-sm">Failing</p>
                  <p
                    className={`text-3xl font-bold mt-1 ${
                      overview.total_failing_accounts > 0 ? 'text-red-400' : 'text-gray-500'
                    }`}
                  >
                    {overview.total_failing_accounts}
                  </p>
                  <p className="text-xs text-gray-500 mt-1">3+ consecutive failures</p>
                </div>
                <div className={`p-3 rounded-xl ${overview.total_failing_accounts > 0 ? 'bg-red-500/20' : 'bg-gray-500/20'}`}>
                  <AlertTriangle
                    className={`w-6 h-6 ${overview.total_failing_accounts > 0 ? 'text-red-400' : 'text-gray-500'}`}
                  />
                </div>
              </div>
            </div>

            {/* Stale + Warning */}
            <div
              className={`bg-navy-800/50 border border-navy-600/30 rounded-xl p-5 transition-colors ${
                (overview.total_stale_accounts ?? 0) > 0 ? 'hover:border-yellow-500/50' : 'hover:border-gray-500/50'
              }`}
            >
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-gray-400 text-sm">Stale / Warning</p>
                  <div className="flex items-center gap-3 mt-1">
                    <p className={`text-3xl font-bold ${(overview.total_stale_accounts ?? 0) > 0 ? 'text-yellow-400' : 'text-gray-500'}`}>
                      {overview.total_stale_accounts ?? 0}
                    </p>
                    {(overview.total_warning_accounts ?? 0) > 0 && (
                      <span className="text-sm text-orange-400 font-medium">
                        +{overview.total_warning_accounts} warn
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-gray-500 mt-1">no sync in 48h+</p>
                </div>
                <div className={`p-3 rounded-xl ${(overview.total_stale_accounts ?? 0) > 0 ? 'bg-yellow-500/20' : 'bg-gray-500/20'}`}>
                  <Clock
                    className={`w-6 h-6 ${(overview.total_stale_accounts ?? 0) > 0 ? 'text-yellow-400' : 'text-gray-500'}`}
                  />
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Connection Health Breakdown */}
        {healthData && healthData.total_accounts > 0 && (
          <div className="bg-navy-800/30 border border-navy-700/30 rounded-xl p-5">
            <h3 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-3">
              Connection Health
            </h3>
            <div className="flex items-center gap-6 flex-wrap">
              <div className="flex items-center gap-2">
                <div className="w-3 h-3 rounded-full bg-green-400" />
                <span className="text-sm text-gray-300">{healthData.healthy} Healthy</span>
              </div>
              {healthData.warning > 0 && (
                <div className="flex items-center gap-2">
                  <div className="w-3 h-3 rounded-full bg-orange-400" />
                  <span className="text-sm text-orange-300">{healthData.warning} Warning</span>
                </div>
              )}
              {healthData.stale > 0 && (
                <div className="flex items-center gap-2">
                  <div className="w-3 h-3 rounded-full bg-yellow-400" />
                  <span className="text-sm text-yellow-300">{healthData.stale} Stale</span>
                </div>
              )}
              {healthData.failing > 0 && (
                <div className="flex items-center gap-2">
                  <div className="w-3 h-3 rounded-full bg-red-400" />
                  <span className="text-sm text-red-300">{healthData.failing} Failing</span>
                </div>
              )}
              {healthData.inactive > 0 && (
                <div className="flex items-center gap-2">
                  <div className="w-3 h-3 rounded-full bg-gray-500" />
                  <span className="text-sm text-gray-400">{healthData.inactive} Inactive</span>
                </div>
              )}
              {/* Visual bar */}
              <div className="flex-1 min-w-[200px]">
                <div className="flex h-2.5 rounded-full overflow-hidden bg-navy-700">
                  {healthData.healthy > 0 && (
                    <div
                      className="bg-green-400 transition-all"
                      style={{ width: `${(healthData.healthy / healthData.total_accounts) * 100}%` }}
                    />
                  )}
                  {healthData.warning > 0 && (
                    <div
                      className="bg-orange-400 transition-all"
                      style={{ width: `${(healthData.warning / healthData.total_accounts) * 100}%` }}
                    />
                  )}
                  {healthData.stale > 0 && (
                    <div
                      className="bg-yellow-400 transition-all"
                      style={{ width: `${(healthData.stale / healthData.total_accounts) * 100}%` }}
                    />
                  )}
                  {healthData.failing > 0 && (
                    <div
                      className="bg-red-400 transition-all"
                      style={{ width: `${(healthData.failing / healthData.total_accounts) * 100}%` }}
                    />
                  )}
                  {healthData.inactive > 0 && (
                    <div
                      className="bg-gray-500 transition-all"
                      style={{ width: `${(healthData.inactive / healthData.total_accounts) * 100}%` }}
                    />
                  )}
                </div>
              </div>
              <span className="text-xs text-gray-500">{healthData.total_accounts} total</span>
            </div>
          </div>
        )}

        {/* Platform breakdown */}
        {metrics && metrics.platform_breakdown && Object.keys(metrics.platform_breakdown).length > 0 && (
          <div className="flex flex-wrap gap-4">
            {Object.entries(metrics.platform_breakdown).map(([platform, stats]) => {
              const plat = getPlatform(platform)
              return (
                <div
                  key={platform}
                  className="bg-navy-800/30 border border-navy-700/30 rounded-lg px-4 py-3 flex items-center gap-3 text-sm"
                >
                  {plat.icon}
                  <span className="text-gray-300 font-medium">{plat.name}</span>
                  <span className="text-gray-500">|</span>
                  <span className="text-gray-400">
                    {stats.success_rate != null ? `${stats.success_rate.toFixed(0)}%` : '--'} success
                  </span>
                  <span className="text-gray-500">|</span>
                  <span className="text-gray-400">
                    {formatNumber(stats.items_synced_24h)} items/24h
                  </span>
                  {stats.avg_duration_seconds != null && (
                    <>
                      <span className="text-gray-500">|</span>
                      <span className="text-gray-400">
                        avg {formatDuration(stats.avg_duration_seconds)}
                      </span>
                    </>
                  )}
                </div>
              )
            })}
          </div>
        )}

        {/* --------------------------------------------------------------- */}
        {/* Section 2: Organizations Table */}
        {/* --------------------------------------------------------------- */}
        {overview && (
          <div>
            <h2 className="text-lg font-semibold text-white mb-4 flex items-center gap-2">
              <Activity className="w-5 h-5 text-gray-400" />
              Organizations ({overview.organizations.length})
            </h2>
            <div className="bg-surface/50 border border-navy-600/30 rounded-xl overflow-hidden">
              {sortedOrgs.length === 0 ? (
                <div className="px-6 py-16 text-center text-gray-500">
                  No organizations found.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full">
                    <thead>
                      <tr className="bg-surface/50 border-b border-navy-700">
                        <th className="w-8 px-4 py-3" />
                        <SortHeader
                          field="organization_name"
                          label="Organization"
                          currentField={sortField}
                          currentOrder={sortOrder}
                          onSort={handleSort}
                        />
                        <SortHeader
                          field="platforms"
                          label="Platforms"
                          currentField={sortField}
                          currentOrder={sortOrder}
                          onSort={handleSort}
                          align="center"
                        />
                        <SortHeader
                          field="accounts"
                          label="Accounts"
                          currentField={sortField}
                          currentOrder={sortOrder}
                          onSort={handleSort}
                          align="right"
                        />
                        <SortHeader
                          field="active_jobs"
                          label="Active Jobs"
                          currentField={sortField}
                          currentOrder={sortOrder}
                          onSort={handleSort}
                          align="right"
                        />
                        <SortHeader
                          field="failing_accounts"
                          label="Failing"
                          currentField={sortField}
                          currentOrder={sortOrder}
                          onSort={handleSort}
                          align="right"
                        />
                        <th className="px-4 py-3 text-right">
                          <span className="text-xs uppercase tracking-wider font-semibold text-gray-400">
                            Stale
                          </span>
                        </th>
                        <SortHeader
                          field="last_activity"
                          label="Last Activity"
                          currentField={sortField}
                          currentOrder={sortOrder}
                          onSort={handleSort}
                        />
                        <SortHeader
                          field="status"
                          label="Status"
                          currentField={sortField}
                          currentOrder={sortOrder}
                          onSort={handleSort}
                          align="center"
                        />
                      </tr>
                    </thead>
                    <tbody>
                      {sortedOrgs.map((org) => {
                        const isExpanded = expandedOrgId === org.organization_id
                        const totalAccounts = org.meta_accounts_count + org.google_accounts_count
                        return (
                          <OrgTableRow
                            key={org.organization_id}
                            org={org}
                            isExpanded={isExpanded}
                            totalAccounts={totalAccounts}
                            onToggle={() => handleExpandOrg(org.organization_id)}
                            orgDetail={orgDetailCache[org.organization_id] ?? null}
                            orgDetailLoading={isExpanded && orgDetailLoading && !orgDetailCache[org.organization_id]}
                          />
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        )}

        {/* --------------------------------------------------------------- */}
        {/* Section 4: Cross-Org Job Feed */}
        {/* --------------------------------------------------------------- */}
        <div>
          <h2 className="text-lg font-semibold text-white mb-4 flex items-center gap-2">
            <Database className="w-5 h-5 text-gray-400" />
            Recent Jobs &mdash; All Organizations
          </h2>

          {/* Filters */}
          <div className="flex flex-wrap gap-2 mb-4">
            <div className="flex gap-1 bg-navy-800 rounded-lg p-1">
              <FilterPill active={platformFilter === 'all'} onClick={() => setPlatformFilter('all')}>
                All Platforms
              </FilterPill>
              <FilterPill active={platformFilter === 'meta_ads'} onClick={() => setPlatformFilter('meta_ads')}>
                Meta Ads
              </FilterPill>
              <FilterPill active={platformFilter === 'google_ads'} onClick={() => setPlatformFilter('google_ads')}>
                Google Ads
              </FilterPill>
            </div>
            <div className="flex gap-1 bg-navy-800 rounded-lg p-1">
              <FilterPill active={jobStatusFilter === 'all'} onClick={() => setJobStatusFilter('all')}>
                All
              </FilterPill>
              <FilterPill active={jobStatusFilter === 'running'} onClick={() => setJobStatusFilter('running')}>
                Running
              </FilterPill>
              <FilterPill active={jobStatusFilter === 'pending'} onClick={() => setJobStatusFilter('pending')}>
                Pending
              </FilterPill>
              <FilterPill active={jobStatusFilter === 'completed'} onClick={() => setJobStatusFilter('completed')}>
                Completed
              </FilterPill>
              <FilterPill active={jobStatusFilter === 'failed'} onClick={() => setJobStatusFilter('failed')}>
                Failed
              </FilterPill>
            </div>
          </div>

          {/* Job list */}
          <div className="bg-surface/50 border border-navy-600/30 rounded-xl overflow-hidden">
            {jobFeedLoading && jobFeed.length === 0 ? (
              <div className="px-6 py-12 flex items-center justify-center text-gray-400">
                <Loader2 className="w-5 h-5 animate-spin mr-2" />
                Loading jobs...
              </div>
            ) : jobFeed.length === 0 ? (
              <div className="px-6 py-12 text-center text-gray-500">No sync jobs found.</div>
            ) : (
              <div className="divide-y divide-navy-700/50">
                {jobFeed.map((job) => {
                  const plat = getPlatform(job.platform)
                  const isExpanded = expandedFeedJobId === job.id
                  return (
                    <div key={job.id}>
                      <button
                        onClick={() => setExpandedFeedJobId(isExpanded ? null : job.id)}
                        className="w-full px-4 py-3 flex items-center gap-3 hover:bg-navy-700/30 transition-colors text-left text-sm"
                      >
                        <div className="shrink-0">{plat.icon}</div>
                        <span
                          className="text-xs text-gray-300 w-28 shrink-0 truncate font-medium"
                          title={job.organization_name || job.organization_id}
                        >
                          {job.organization_name || job.organization_id.slice(0, 8)}
                        </span>
                        <span className="text-xs text-gray-500 w-20 shrink-0">{plat.name}</span>
                        <span className="text-xs text-gray-400 w-28 shrink-0 truncate">
                          {job.job_type.replace(/_/g, ' ')}
                        </span>
                        <div className="shrink-0">{statusBadge(job.status)}</div>
                        {(job.processed_items > 0 || job.failed_items > 0) && (
                          <span className="text-xs text-gray-500 shrink-0">
                            {formatNumber(job.processed_items)}
                            {job.total_items ? `/${formatNumber(job.total_items)}` : ''} items
                            {job.failed_items > 0 && (
                              <span className="text-red-400 ml-1">({job.failed_items} failed)</span>
                            )}
                          </span>
                        )}
                        <span className="text-xs text-gray-500 shrink-0">
                          {jobDuration(job.started_at, job.completed_at)}
                        </span>
                        <span className="text-xs text-gray-500 ml-auto shrink-0">
                          {relativeTime(job.created_at)}
                        </span>
                        <ChevronRight
                          className={`w-3 h-3 text-gray-600 shrink-0 transition-transform ${isExpanded ? 'rotate-90' : ''}`}
                        />
                      </button>
                      {isExpanded && <JobExpandedDetail job={job} />}
                    </div>
                  )
                })}
              </div>
            )}

            {/* Load more */}
            {jobFeed.length >= jobFeedLimit && (
              <div className="px-4 py-3 border-t border-navy-700/50 text-center">
                <Button
                  variant="tertiary"
                  size="sm"
                  onClick={handleLoadMore}
                  disabled={jobFeedLoading}
                  className="text-xs"
                >
                  {jobFeedLoading ? (
                    <>
                      <Loader2 className="w-3 h-3 animate-spin mr-1" />
                      Loading...
                    </>
                  ) : (
                    'Load more'
                  )}
                </Button>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Org Table Row (with expanded detail)
// ---------------------------------------------------------------------------

function OrgTableRow({
  org,
  isExpanded,
  totalAccounts,
  onToggle,
  orgDetail,
  orgDetailLoading,
}: {
  org: OrgSyncOverview
  isExpanded: boolean
  totalAccounts: number
  onToggle: () => void
  orgDetail: AdminOrgStatusResponse | null
  orgDetailLoading: boolean
}) {
  return (
    <>
      <tr
        onClick={onToggle}
        className="border-b border-navy-700/50 hover:bg-navy-700/30 transition-colors cursor-pointer"
      >
        <td className="px-4 py-3">
          {isExpanded ? (
            <ChevronDown className="w-4 h-4 text-cyan-400" />
          ) : (
            <ChevronRight className="w-4 h-4 text-gray-500" />
          )}
        </td>
        <td className="px-4 py-3">
          <span className="text-sm font-medium text-white">{org.organization_name}</span>
        </td>
        <td className="px-4 py-3 text-center">
          <div className="flex items-center justify-center gap-2">
            {org.meta_accounts_count > 0 && (
              <span className="flex items-center gap-1 text-xs text-indigo-400" title={`${org.meta_accounts_count} Meta`}>
                <LineChart className="w-3.5 h-3.5" />
              </span>
            )}
            {org.google_accounts_count > 0 && (
              <span className="flex items-center gap-1 text-xs text-blue-400" title={`${org.google_accounts_count} Google`}>
                <BarChart3 className="w-3.5 h-3.5" />
              </span>
            )}
            {org.meta_accounts_count === 0 && org.google_accounts_count === 0 && (
              <span className="text-xs text-gray-600">--</span>
            )}
          </div>
        </td>
        <td className="px-4 py-3 text-right">
          <span className="text-sm text-gray-300 font-mono">{totalAccounts}</span>
        </td>
        <td className="px-4 py-3 text-right">
          <span className={`text-sm font-mono ${org.active_jobs > 0 ? 'text-blue-400' : 'text-gray-500'}`}>
            {org.active_jobs}
          </span>
        </td>
        <td className="px-4 py-3 text-right">
          <span className={`text-sm font-mono ${org.failing_accounts > 0 ? 'text-red-400 font-semibold' : 'text-gray-500'}`}>
            {org.failing_accounts}
          </span>
        </td>
        <td className="px-4 py-3 text-right">
          <span className={`text-sm font-mono ${(org.stale_accounts ?? 0) > 0 ? 'text-yellow-400' : 'text-gray-500'}`}>
            {(org.stale_accounts ?? 0) + (org.warning_accounts ?? 0)}
          </span>
        </td>
        <td className="px-4 py-3">
          <span className="text-xs text-gray-500">{relativeTime(org.last_activity)}</span>
        </td>
        <td className="px-4 py-3 text-center">{orgStatusBadge(org.status)}</td>
      </tr>
      {isExpanded && (
        <tr>
          <td colSpan={9} className="p-0">
            <OrgDetailPanel orgDetail={orgDetail} loading={orgDetailLoading} />
          </td>
        </tr>
      )}
    </>
  )
}
