import { useEffect, useState, useCallback, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { Badge } from '../../components/ui/Badge'
import { useToast } from '../../components/ui/Toast'
import { saasApi } from '../../services/saasApi'
import type {
  SyncStatusResponse,
  SyncMetricsResponse,
  ConnectedAccountStatus,
  SyncJobSummary,
  TriggerSyncRequest,
  TenantConnectionHealthResponse,
} from '../../services/saasApi'
import {
  ArrowLeft,
  RefreshCw,
  AlertCircle,
  AlertTriangle,
  Loader2,
  BarChart3,
  LineChart,
  Clock,
  Play,
  ChevronDown,
  ChevronUp,
  Activity,
  Database,
  XCircle,
  TrendingUp,
  Timer,
  Zap,
  Calendar,
  RotateCcw,
  ExternalLink,
} from 'lucide-react'
import { SaaSProfileButton } from '../../components/saas/SaaSProfileButton'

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

function formatDuration(seconds: number | null): string {
  if (seconds === null || seconds === undefined) return '--'
  const totalSecs = Math.round(seconds)
  if (totalSecs < 60) return `${totalSecs}s`
  const mins = Math.floor(totalSecs / 60)
  const remSecs = totalSecs % 60
  if (mins < 60) return `${mins}m ${remSecs}s`
  const hrs = Math.floor(mins / 60)
  const remMins = mins % 60
  return `${hrs}h ${remMins}m`
}

function formatNumber(n: number | null | undefined): string {
  if (n === null || n === undefined) return '0'
  return n.toLocaleString('en-US')
}

function jobDuration(startedAt: string | null, completedAt: string | null): string {
  if (!startedAt) return '--'
  const start = new Date(startedAt).getTime()
  const end = completedAt ? new Date(completedAt).getTime() : Date.now()
  const secs = Math.floor((end - start) / 1000)
  return formatDuration(secs)
}

const platformConfig: Record<string, { name: string; icon: React.ReactNode; color: string }> = {
  meta_ads: {
    name: 'Meta Ads',
    icon: <LineChart className="w-5 h-5 text-indigo-400" />,
    color: 'indigo',
  },
  google_ads: {
    name: 'Google Ads',
    icon: <BarChart3 className="w-5 h-5 text-blue-400" />,
    color: 'blue',
  },
  ga4: {
    name: 'GA4',
    icon: <BarChart3 className="w-5 h-5 text-orange-400" />,
    color: 'orange',
  },
  salesforce: {
    name: 'Salesforce',
    icon: <Database className="w-5 h-5 text-cyan-400" />,
    color: 'cyan',
  },
  ctm: {
    name: 'CTM',
    icon: <Activity className="w-5 h-5 text-green-400" />,
    color: 'green',
  },
}

function getPlatform(key: string) {
  return (
    platformConfig[key] ?? {
      name: key,
      icon: <Database className="w-5 h-5 text-gray-400" />,
      color: 'gray',
    }
  )
}

function statusBadge(s: string) {
  switch (s) {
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
    case 'cancelled':
      return <Badge variant="default">Cancelled</Badge>
    case 'rate_limited':
      return <Badge variant="warning">Rate Limited</Badge>
    default:
      return <Badge>{s}</Badge>
  }
}

function jobTypeBadge(jt: string) {
  switch (jt) {
    case 'historical_backfill':
      return <Badge variant="warning">Backfill</Badge>
    case 'daily_incremental':
      return <Badge>Daily</Badge>
    case 'manual':
      return <Badge variant="default">Manual</Badge>
    default:
      return <Badge>{jt.replace(/_/g, ' ')}</Badge>
  }
}

function accountHealthBadge(acct: ConnectedAccountStatus) {
  if (!acct.is_active) return <Badge variant="default">Inactive</Badge>
  if (acct.consecutive_failures >= 3) return <Badge variant="error">Failing</Badge>
  if (acct.historical_sync_status === 'running')
    return (
      <Badge variant="success">
        <Loader2 className="w-3 h-3 animate-spin mr-1" />
        Syncing
      </Badge>
    )
  if (acct.historical_sync_status === 'pending')
    return <Badge variant="warning">Pending Setup</Badge>
  // Stale: no sync in 48h
  if (acct.last_sync_at) {
    const hoursSince = (Date.now() - new Date(acct.last_sync_at).getTime()) / (1000 * 60 * 60)
    if (hoursSince > 48) return <Badge variant="warning">Stale</Badge>
  } else if (acct.sync_enabled) {
    return <Badge variant="warning">Never Synced</Badge>
  }
  // Warning: 1-2 consecutive failures
  if (acct.consecutive_failures > 0) return <Badge variant="warning">Warning</Badge>
  if (acct.last_sync_status === 'completed' || acct.last_sync_status === 'success')
    return <Badge variant="success">Healthy</Badge>
  if (acct.last_sync_at) return <Badge variant="success">Connected</Badge>
  return <Badge variant="default">Never Synced</Badge>
}

function timelineDotColor(status: string): string {
  switch (status) {
    case 'completed':
      return 'bg-green-400'
    case 'failed':
      return 'bg-red-400'
    case 'rate_limited':
      return 'bg-yellow-400'
    case 'running':
      return 'bg-cyan-400 animate-pulse'
    case 'pending':
      return 'bg-blue-400'
    default:
      return 'bg-gray-500'
  }
}

function formatProgressDetails(details: Record<string, any>): { key: string; value: string }[] {
  const rows: { key: string; value: string }[] = []
  for (const [key, value] of Object.entries(details)) {
    const label = key
      .replace(/_/g, ' ')
      .replace(/\b\w/g, (c) => c.toUpperCase())
    const formatted =
      typeof value === 'object' && value !== null
        ? JSON.stringify(value)
        : String(value)
    rows.push({ key: label, value: formatted })
  }
  return rows
}

// ---------------------------------------------------------------------------
// Sub-components
// ---------------------------------------------------------------------------

function FilterButton({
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
          : 'text-gray-400 hover:text-white hover:bg-navy-700 border border-transparent'
      }`}
    >
      {children}
    </button>
  )
}

function SyncTimeline({
  accountId,
}: {
  accountId: string
}) {
  const [jobs, setJobs] = useState<SyncJobSummary[]>([])
  const [loaded, setLoaded] = useState(false)
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null)

  useEffect(() => {
    let cancelled = false
    const load = async () => {
      try {
        const data = await saasApi.getAccountSyncHistory(accountId, 10)
        if (!cancelled) {
          setJobs(data)
          setLoaded(true)
        }
      } catch {
        if (!cancelled) setLoaded(true)
      }
    }
    load()
    return () => {
      cancelled = true
    }
  }, [accountId])

  if (!loaded) {
    return (
      <div className="flex items-center gap-1.5 mt-3">
        {Array.from({ length: 10 }).map((_, i) => (
          <div
            key={i}
            className="w-2.5 h-2.5 rounded-full bg-navy-700 animate-pulse"
          />
        ))}
      </div>
    )
  }

  if (jobs.length === 0) return null

  return (
    <div className="flex items-center gap-1.5 mt-3">
      <span className="text-xs text-gray-500 mr-1">Recent:</span>
      {jobs.map((job, idx) => (
        <div key={job.id} className="relative">
          <div
            className={`w-2.5 h-2.5 rounded-full cursor-pointer transition-transform ${timelineDotColor(job.status)} ${
              hoveredIdx === idx ? 'scale-150' : ''
            }`}
            onMouseEnter={() => setHoveredIdx(idx)}
            onMouseLeave={() => setHoveredIdx(null)}
          />
          {hoveredIdx === idx && (
            <div className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 px-2.5 py-1.5 bg-navy-800 border border-navy-600 rounded-lg shadow-lg text-xs whitespace-nowrap z-20">
              <p className="text-white font-medium">{job.status}</p>
              <p className="text-gray-400">
                {job.started_at
                  ? new Date(job.started_at).toLocaleDateString('en-US', {
                      month: 'short',
                      day: 'numeric',
                      hour: '2-digit',
                      minute: '2-digit',
                    })
                  : new Date(job.created_at).toLocaleDateString('en-US', {
                      month: 'short',
                      day: 'numeric',
                      hour: '2-digit',
                      minute: '2-digit',
                    })}
              </p>
              {job.processed_items > 0 && (
                <p className="text-gray-500">{formatNumber(job.processed_items)} items</p>
              )}
            </div>
          )}
        </div>
      ))}
    </div>
  )
}

function BackfillProgress({ jobs }: { jobs: SyncJobSummary[] }) {
  const job = jobs[0]
  if (!job) return null

  const pct =
    job.total_items && job.total_items > 0
      ? Math.min((job.processed_items / job.total_items) * 100, 100)
      : null

  return (
    <div className="mt-3">
      <div className="flex items-center justify-between text-xs text-gray-400 mb-1">
        <span className="flex items-center gap-1.5">
          <Loader2 className="w-3 h-3 animate-spin text-cyan-400" />
          Historical backfill in progress
        </span>
        <span>
          {pct !== null ? (
            <>
              {Math.round(pct)}% &middot; {formatNumber(job.processed_items)}/
              {formatNumber(job.total_items)} items
            </>
          ) : (
            <>{formatNumber(job.processed_items)} items processed</>
          )}
        </span>
      </div>
      <div className="w-full bg-navy-700 rounded-full h-2">
        {pct !== null ? (
          <div
            className="bg-gradient-to-r from-cyan-500 to-blue-500 h-2 rounded-full transition-all duration-500"
            style={{ width: `${pct}%` }}
          />
        ) : (
          <div className="bg-cyan-500/50 h-2 rounded-full animate-pulse w-full" />
        )}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Main Component
// ---------------------------------------------------------------------------

export const SaaSSyncDashboard = () => {
  const navigate = useNavigate()
  const { success: toastSuccess, error: toastError } = useToast()

  // Data state
  const [syncStatus, setSyncStatus] = useState<SyncStatusResponse | null>(null)
  const [metrics, setMetrics] = useState<SyncMetricsResponse | null>(null)
  const [jobsList, setJobsList] = useState<SyncJobSummary[]>([])
  const [healthData, setHealthData] = useState<TenantConnectionHealthResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [refreshing, setRefreshing] = useState(false)

  // Interaction state
  const [triggeringAccount, setTriggeringAccount] = useState<string | null>(null)
  const [retryingJob, setRetryingJob] = useState<string | null>(null)
  const [expandedJob, setExpandedJob] = useState<string | null>(null)

  // Filters
  const [platformFilter, setPlatformFilter] = useState<string | null>(null)
  const [statusFilter, setStatusFilter] = useState<string | null>(null)
  const [dateFilter, setDateFilter] = useState<string>('7d')
  const [jobsLimit, setJobsLimit] = useState(20)
  const [loadingMore, setLoadingMore] = useState(false)

  // Ref for auto-refresh
  const activeJobsRef = useRef(0)

  // -------------------------------------------------------------------------
  // Data Loading
  // -------------------------------------------------------------------------

  const loadCoreData = useCallback(async (showRefresh = false) => {
    try {
      if (showRefresh) setRefreshing(true)
      setError(null)

      const [statusData, metricsData, healthResult] = await Promise.all([
        saasApi.getSyncStatus(),
        saasApi.getSyncMetrics(),
        saasApi.getConnectionHealth().catch(() => null),
      ])

      setSyncStatus(statusData)
      setMetrics(metricsData)
      if (healthResult) setHealthData(healthResult)
      activeJobsRef.current = statusData.active_jobs_count
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load sync data')
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [])

  const loadJobs = useCallback(async (limit: number) => {
    try {
      const data = await saasApi.getSyncJobs(
        platformFilter ?? undefined,
        statusFilter ?? undefined,
        limit,
      )
      setJobsList(data)
    } catch {
      // Non-critical: jobs list fail does not block the dashboard
    }
  }, [platformFilter, statusFilter])

  // Initial load
  useEffect(() => {
    loadCoreData()
  }, [loadCoreData])

  // Load jobs when filters change
  useEffect(() => {
    loadJobs(jobsLimit)
  }, [loadJobs, jobsLimit])

  // Auto-refresh when active jobs exist
  useEffect(() => {
    if (!syncStatus || syncStatus.active_jobs_count === 0) return
    const interval = setInterval(() => {
      loadCoreData()
      loadJobs(jobsLimit)
    }, 30000)
    return () => clearInterval(interval)
  }, [syncStatus, loadCoreData, loadJobs, jobsLimit])

  // -------------------------------------------------------------------------
  // Actions
  // -------------------------------------------------------------------------

  const handleRefresh = () => {
    loadCoreData(true)
    loadJobs(jobsLimit)
  }

  const handleTriggerSync = async (account: ConnectedAccountStatus) => {
    setTriggeringAccount(account.id)
    try {
      const request: TriggerSyncRequest = {
        platform: account.platform,
        account_id: account.account_id,
        job_type: 'manual',
      }
      await saasApi.triggerSync(request)
      toastSuccess('Sync triggered -- pipeline will pick it up within 5 minutes')
      await loadCoreData()
      await loadJobs(jobsLimit)
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to trigger sync'
      toastError(msg)
    } finally {
      setTriggeringAccount(null)
    }
  }

  const handleRetryJob = async (job: SyncJobSummary) => {
    if (!job.account_id) return
    setRetryingJob(job.id)
    try {
      const request: TriggerSyncRequest = {
        platform: job.platform,
        account_id: job.account_id,
        job_type: job.job_type,
        date_start: job.date_start ?? undefined,
        date_end: job.date_end ?? undefined,
      }
      await saasApi.triggerSync(request)
      toastSuccess('Retry triggered successfully')
      await loadCoreData()
      await loadJobs(jobsLimit)
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to retry job'
      toastError(msg)
    } finally {
      setRetryingJob(null)
    }
  }

  const handleLoadMore = async () => {
    setLoadingMore(true)
    const newLimit = jobsLimit + 20
    setJobsLimit(newLimit)
    try {
      await loadJobs(newLimit)
    } finally {
      setLoadingMore(false)
    }
  }

  // -------------------------------------------------------------------------
  // Derived data
  // -------------------------------------------------------------------------

  const failingAccounts = (syncStatus?.connected_accounts ?? []).filter(
    (a) => a.consecutive_failures >= 3,
  )

  const staleAccounts = (syncStatus?.connected_accounts ?? []).filter((a) => {
    if (!a.is_active || !a.sync_enabled || a.consecutive_failures >= 3) return false
    if (!a.last_sync_at) return a.sync_enabled
    const hoursSince = (Date.now() - new Date(a.last_sync_at).getTime()) / (1000 * 60 * 60)
    return hoursSince > 48
  })

  // Apply date filter to jobs list for display
  const filteredJobs = jobsList.filter((j) => {
    if (dateFilter === '24h') {
      const cutoff = Date.now() - 24 * 60 * 60 * 1000
      return new Date(j.created_at).getTime() >= cutoff
    }
    if (dateFilter === '7d') {
      const cutoff = Date.now() - 7 * 24 * 60 * 60 * 1000
      return new Date(j.created_at).getTime() >= cutoff
    }
    if (dateFilter === '30d') {
      const cutoff = Date.now() - 30 * 24 * 60 * 60 * 1000
      return new Date(j.created_at).getTime() >= cutoff
    }
    return true
  })

  const successRate = metrics?.sync_success_rate_7d
  const successRateColor =
    successRate === null || successRate === undefined
      ? 'text-gray-400'
      : successRate >= 95
        ? 'text-green-400'
        : successRate >= 85
          ? 'text-yellow-400'
          : 'text-red-400'
  const successRateGradient =
    successRate === null || successRate === undefined
      ? 'from-gray-500/10 to-navy-800/50'
      : successRate >= 95
        ? 'from-green-500/10 to-navy-800/50'
        : successRate >= 85
          ? 'from-yellow-500/10 to-navy-800/50'
          : 'from-red-500/10 to-navy-800/50'

  // -------------------------------------------------------------------------
  // Loading State
  // -------------------------------------------------------------------------

  if (loading) {
    return (
      <div className="min-h-screen bg-navy-900 flex items-center justify-center">
        <div className="text-center">
          <Loader2 className="w-12 h-12 text-cyan-500 animate-spin mx-auto mb-4" />
          <p className="text-gray-400">Loading sync dashboard...</p>
        </div>
      </div>
    )
  }

  // -------------------------------------------------------------------------
  // Render
  // -------------------------------------------------------------------------

  return (
    <div className="min-h-screen bg-navy-900">
      {/* ================================================================= */}
      {/* Section 1: Sticky Header                                          */}
      {/* ================================================================= */}
      <div className="border-b border-navy-700 bg-surface/50 backdrop-blur-sm sticky top-0 z-10">
        <div className="max-w-6xl mx-auto px-6 py-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-4">
              <button
                onClick={() => navigate('/saas/dashboard')}
                className="p-2 rounded-lg hover:bg-navy-700 transition-colors"
              >
                <ArrowLeft className="w-5 h-5 text-gray-400" />
              </button>
              <div>
                <h1 className="text-2xl font-bold text-white">Data Sync</h1>
                <p className="text-sm text-gray-400">
                  Monitor sync health &amp; manage jobs
                </p>
              </div>
            </div>
            <div className="flex items-center gap-3">
              <Button
                variant="tertiary"
                size="sm"
                onClick={handleRefresh}
                disabled={refreshing}
                className="flex items-center gap-2"
              >
                <RefreshCw
                  className={`w-4 h-4 ${refreshing ? 'animate-spin' : ''}`}
                />
                Refresh
              </Button>
              <SaaSProfileButton />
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
              <p className="text-red-400 font-medium">Error loading sync data</p>
              <p className="text-red-300/80 text-sm">{error}</p>
            </div>
          </div>
        )}

        {/* ================================================================= */}
        {/* Section 2: Health Overview KPIs                                    */}
        {/* ================================================================= */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {/* Success Rate */}
          <Card className={`p-4 bg-gradient-to-br ${successRateGradient}`}>
            <div className="flex items-start gap-3">
              <div className="p-2 rounded-lg bg-white/5">
                <TrendingUp className={`w-5 h-5 ${successRateColor}`} />
              </div>
              <div>
                <p className="text-xs text-gray-400 uppercase tracking-wide">
                  Success Rate (7d)
                </p>
                <p className={`text-2xl font-bold mt-0.5 ${successRateColor}`}>
                  {successRate !== null && successRate !== undefined
                    ? `${Math.round(successRate)}%`
                    : 'No data'}
                </p>
              </div>
            </div>
          </Card>

          {/* Active Syncs */}
          <Card className="p-4 bg-gradient-to-br from-cyan-500/10 to-navy-800/50">
            <div className="flex items-start gap-3">
              <div className="p-2 rounded-lg bg-white/5">
                <Activity className="w-5 h-5 text-cyan-400" />
              </div>
              <div>
                <p className="text-xs text-gray-400 uppercase tracking-wide">
                  Active Syncs
                </p>
                <div className="flex items-center gap-2 mt-0.5">
                  <p className="text-2xl font-bold text-white">
                    {syncStatus?.active_jobs_count ?? 0}
                  </p>
                  {(syncStatus?.active_jobs_count ?? 0) > 0 && (
                    <span className="relative flex h-2.5 w-2.5">
                      <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-cyan-400 opacity-75" />
                      <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-cyan-500" />
                    </span>
                  )}
                </div>
              </div>
            </div>
          </Card>

          {/* Items Synced Today */}
          <Card className="p-4 bg-gradient-to-br from-blue-500/10 to-navy-800/50">
            <div className="flex items-start gap-3">
              <div className="p-2 rounded-lg bg-white/5">
                <Zap className="w-5 h-5 text-blue-400" />
              </div>
              <div>
                <p className="text-xs text-gray-400 uppercase tracking-wide">
                  Items Synced Today
                </p>
                <p className="text-2xl font-bold text-white mt-0.5">
                  {formatNumber(metrics?.total_items_synced_24h)}
                </p>
              </div>
            </div>
          </Card>

          {/* Avg Duration */}
          <Card className="p-4 bg-gradient-to-br from-purple-500/10 to-navy-800/50">
            <div className="flex items-start gap-3">
              <div className="p-2 rounded-lg bg-white/5">
                <Timer className="w-5 h-5 text-purple-400" />
              </div>
              <div>
                <p className="text-xs text-gray-400 uppercase tracking-wide">
                  Avg Duration
                </p>
                <p className="text-2xl font-bold text-white mt-0.5">
                  {formatDuration(metrics?.avg_sync_duration_seconds ?? null)}
                </p>
              </div>
            </div>
          </Card>
        </div>

        {/* ================================================================= */}
        {/* Section 3: Accounts Needing Attention (conditional)                */}
        {/* ================================================================= */}
        {failingAccounts.length > 0 && (
          <div className="p-4 bg-red-500/10 border border-red-500/30 rounded-lg">
            <div className="flex items-start gap-3 mb-3">
              <AlertTriangle className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
              <div>
                <p className="text-red-400 font-semibold">
                  {failingAccounts.length} account
                  {failingAccounts.length > 1 ? 's' : ''} need
                  {failingAccounts.length === 1 ? 's' : ''} attention
                </p>
                <p className="text-red-300/70 text-sm">
                  These accounts have 3+ consecutive sync failures
                </p>
              </div>
            </div>
            <div className="space-y-2 ml-8">
              {failingAccounts.map((acct) => {
                const platform = getPlatform(acct.platform)
                const isRetrying = triggeringAccount === acct.id
                return (
                  <div
                    key={acct.id}
                    className="flex items-center justify-between bg-red-500/5 border border-red-500/20 rounded-lg px-3 py-2"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <div className="shrink-0">{platform.icon}</div>
                      <div className="min-w-0">
                        <p className="text-sm text-white font-medium truncate">
                          {acct.account_name || acct.account_id}
                        </p>
                        <p className="text-xs text-red-400/80 truncate">
                          {acct.consecutive_failures} failures
                          {acct.last_sync_error && (
                            <> &middot; {acct.last_sync_error.slice(0, 80)}{acct.last_sync_error.length > 80 ? '...' : ''}</>
                          )}
                        </p>
                      </div>
                    </div>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => handleTriggerSync(acct)}
                      disabled={isRetrying || !acct.is_active}
                      className="flex items-center gap-1.5 ml-3 shrink-0"
                    >
                      {isRetrying ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <RotateCcw className="w-3.5 h-3.5" />
                      )}
                      Retry
                    </Button>
                  </div>
                )
              })}
            </div>
          </div>
        )}

        {staleAccounts.length > 0 && (
          <div className="p-4 bg-yellow-500/10 border border-yellow-500/30 rounded-lg">
            <div className="flex items-start gap-3 mb-3">
              <Clock className="w-5 h-5 text-yellow-400 shrink-0 mt-0.5" />
              <div>
                <p className="text-yellow-400 font-semibold">
                  {staleAccounts.length} account
                  {staleAccounts.length > 1 ? 's' : ''} {staleAccounts.length === 1 ? 'has' : 'have'} stale data
                </p>
                <p className="text-yellow-300/70 text-sm">
                  No successful sync in over 48 hours
                </p>
              </div>
            </div>
            <div className="space-y-2 ml-8">
              {staleAccounts.map((acct) => {
                const platform = getPlatform(acct.platform)
                const isRetrying = triggeringAccount === acct.id
                const hoursSince = acct.last_sync_at
                  ? Math.floor((Date.now() - new Date(acct.last_sync_at).getTime()) / (1000 * 60 * 60))
                  : null
                return (
                  <div
                    key={acct.id}
                    className="flex items-center justify-between bg-yellow-500/5 border border-yellow-500/20 rounded-lg px-3 py-2"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <div className="shrink-0">{platform.icon}</div>
                      <div className="min-w-0">
                        <p className="text-sm text-white font-medium truncate">
                          {acct.account_name || acct.account_id}
                        </p>
                        <p className="text-xs text-yellow-400/80 truncate">
                          {hoursSince != null ? `Last sync ${hoursSince}h ago` : 'Never synced'}
                        </p>
                      </div>
                    </div>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => handleTriggerSync(acct)}
                      disabled={isRetrying || !acct.is_active}
                      className="flex items-center gap-1.5 ml-3 shrink-0"
                    >
                      {isRetrying ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <Play className="w-3.5 h-3.5" />
                      )}
                      Sync Now
                    </Button>
                  </div>
                )
              })}
            </div>
          </div>
        )}

        {/* Connection Health Summary */}
        {healthData && healthData.total_accounts > 0 && (
          <div className="bg-navy-800/30 border border-navy-700/30 rounded-xl p-4">
            <div className="flex items-center gap-4 flex-wrap">
              <span className="text-sm font-medium text-gray-400">Connection Health</span>
              <div className="flex items-center gap-4 flex-wrap">
                <div className="flex items-center gap-1.5">
                  <div className="w-2.5 h-2.5 rounded-full bg-green-400" />
                  <span className="text-xs text-gray-300">{healthData.healthy} healthy</span>
                </div>
                {healthData.warning > 0 && (
                  <div className="flex items-center gap-1.5">
                    <div className="w-2.5 h-2.5 rounded-full bg-orange-400" />
                    <span className="text-xs text-orange-300">{healthData.warning} warning</span>
                  </div>
                )}
                {healthData.stale > 0 && (
                  <div className="flex items-center gap-1.5">
                    <div className="w-2.5 h-2.5 rounded-full bg-yellow-400" />
                    <span className="text-xs text-yellow-300">{healthData.stale} stale</span>
                  </div>
                )}
                {healthData.failing > 0 && (
                  <div className="flex items-center gap-1.5">
                    <div className="w-2.5 h-2.5 rounded-full bg-red-400" />
                    <span className="text-xs text-red-300">{healthData.failing} failing</span>
                  </div>
                )}
              </div>
              {/* Mini bar */}
              <div className="flex-1 min-w-[120px]">
                <div className="flex h-2 rounded-full overflow-hidden bg-navy-700">
                  {healthData.healthy > 0 && (
                    <div className="bg-green-400" style={{ width: `${(healthData.healthy / healthData.total_accounts) * 100}%` }} />
                  )}
                  {healthData.warning > 0 && (
                    <div className="bg-orange-400" style={{ width: `${(healthData.warning / healthData.total_accounts) * 100}%` }} />
                  )}
                  {healthData.stale > 0 && (
                    <div className="bg-yellow-400" style={{ width: `${(healthData.stale / healthData.total_accounts) * 100}%` }} />
                  )}
                  {healthData.failing > 0 && (
                    <div className="bg-red-400" style={{ width: `${(healthData.failing / healthData.total_accounts) * 100}%` }} />
                  )}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* ================================================================= */}
        {/* Section 4: Connected Accounts                                      */}
        {/* ================================================================= */}
        <div>
          <h2 className="text-lg font-semibold text-white mb-4">
            Connected Accounts
          </h2>
          {!syncStatus || syncStatus.connected_accounts.length === 0 ? (
            <Card className="p-10 text-center">
              <Database className="w-12 h-12 text-gray-600 mx-auto mb-4" />
              <p className="text-gray-400 text-lg mb-1">
                No accounts connected
              </p>
              <p className="text-gray-500 text-sm mb-4">
                Connect an advertising platform to start syncing data.
              </p>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => navigate('/saas/settings?tab=connections')}
                className="inline-flex items-center gap-2"
              >
                <ExternalLink className="w-4 h-4" />
                Go to Connections
              </Button>
            </Card>
          ) : (
            <div className="grid gap-4">
              {syncStatus.connected_accounts.map((account) => {
                const platform = getPlatform(account.platform)
                const isSyncing =
                  account.historical_sync_status === 'running'
                const isTriggering = triggeringAccount === account.id
                const hasPendingJob = (
                  syncStatus.recent_jobs ?? []
                ).some(
                  (j) =>
                    j.account_id === account.account_id &&
                    (j.status === 'pending' || j.status === 'running'),
                )

                return (
                  <Card key={account.id} className="p-5">
                    {/* Header row */}
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-4 min-w-0">
                        <div className="p-3 rounded-xl bg-navy-700/50 flex-shrink-0">
                          {platform.icon}
                        </div>
                        <div className="min-w-0">
                          <div className="flex items-center gap-3 flex-wrap">
                            <h3 className="font-semibold text-white">
                              {account.account_name || account.account_id}
                            </h3>
                            {accountHealthBadge(account)}
                          </div>
                          <p className="text-sm text-gray-400 mt-0.5">
                            {platform.name} &middot; {account.account_id}
                          </p>
                        </div>
                      </div>
                      <div className="flex items-center gap-2 flex-shrink-0 ml-4">
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => handleTriggerSync(account)}
                          disabled={
                            isTriggering ||
                            hasPendingJob ||
                            !account.is_active
                          }
                          className="flex items-center gap-2"
                        >
                          {isTriggering ? (
                            <Loader2 className="w-4 h-4 animate-spin" />
                          ) : (
                            <Play className="w-4 h-4" />
                          )}
                          {hasPendingJob ? 'Syncing...' : 'Sync Now'}
                        </Button>
                      </div>
                    </div>

                    {/* Stats row */}
                    <div className="flex items-center gap-5 mt-3 text-xs text-gray-500 flex-wrap">
                      {account.last_sync_at && (
                        <span className="flex items-center gap-1">
                          <Clock className="w-3 h-3" />
                          Last sync: {relativeTime(account.last_sync_at)}
                        </span>
                      )}
                      {account.connected_at && (
                        <span className="flex items-center gap-1">
                          <Calendar className="w-3 h-3" />
                          Connected:{' '}
                          {new Date(account.connected_at).toLocaleDateString(
                            'en-US',
                            { month: 'short', day: 'numeric', year: 'numeric' },
                          )}
                        </span>
                      )}
                      {account.consecutive_failures > 0 && (
                        <span className="flex items-center gap-1 text-red-400">
                          <XCircle className="w-3 h-3" />
                          {account.consecutive_failures} consecutive failure
                          {account.consecutive_failures !== 1 ? 's' : ''}
                        </span>
                      )}
                      {account.last_sync_at && (() => {
                        const hrs = Math.floor((Date.now() - new Date(account.last_sync_at!).getTime()) / (1000 * 60 * 60))
                        if (hrs > 48) {
                          return (
                            <span className="flex items-center gap-1 text-yellow-400">
                              <AlertTriangle className="w-3 h-3" />
                              Stale ({hrs}h since last sync)
                            </span>
                          )
                        }
                        return null
                      })()}
                    </div>

                    {/* Mini sync timeline */}
                    <SyncTimeline accountId={account.account_id} />

                    {/* Progress bar for running backfill */}
                    {isSyncing && (
                      <BackfillProgress
                        jobs={(syncStatus.recent_jobs ?? []).filter(
                          (j) =>
                            j.account_id === account.account_id &&
                            j.status === 'running',
                        )}
                      />
                    )}

                    {/* Last sync error */}
                    {account.last_sync_error && !isSyncing && (
                      <div className="mt-3 p-2.5 bg-red-500/5 border border-red-500/20 rounded-lg">
                        <p className="text-xs text-red-400/90">
                          <span className="font-medium">Last error:</span>{' '}
                          {account.last_sync_error}
                        </p>
                      </div>
                    )}
                  </Card>
                )
              })}
            </div>
          )}
        </div>

        {/* ================================================================= */}
        {/* Section 5: Sync Job History                                        */}
        {/* ================================================================= */}
        <div>
          <h2 className="text-lg font-semibold text-white mb-4">
            Sync Job History
          </h2>

          {/* Filter row */}
          <div className="flex flex-wrap gap-3 mb-4">
            {/* Platform pills */}
            <div className="flex gap-1 bg-navy-800 rounded-lg p-1">
              <FilterButton
                active={platformFilter === null}
                onClick={() => setPlatformFilter(null)}
              >
                All
              </FilterButton>
              <FilterButton
                active={platformFilter === 'meta_ads'}
                onClick={() =>
                  setPlatformFilter(
                    platformFilter === 'meta_ads' ? null : 'meta_ads',
                  )
                }
              >
                Meta Ads
              </FilterButton>
              <FilterButton
                active={platformFilter === 'google_ads'}
                onClick={() =>
                  setPlatformFilter(
                    platformFilter === 'google_ads' ? null : 'google_ads',
                  )
                }
              >
                Google Ads
              </FilterButton>
            </div>

            {/* Status pills */}
            <div className="flex gap-1 bg-navy-800 rounded-lg p-1">
              <FilterButton
                active={statusFilter === null}
                onClick={() => setStatusFilter(null)}
              >
                All
              </FilterButton>
              <FilterButton
                active={statusFilter === 'running'}
                onClick={() =>
                  setStatusFilter(
                    statusFilter === 'running' ? null : 'running',
                  )
                }
              >
                Running
              </FilterButton>
              <FilterButton
                active={statusFilter === 'completed'}
                onClick={() =>
                  setStatusFilter(
                    statusFilter === 'completed' ? null : 'completed',
                  )
                }
              >
                Completed
              </FilterButton>
              <FilterButton
                active={statusFilter === 'failed'}
                onClick={() =>
                  setStatusFilter(
                    statusFilter === 'failed' ? null : 'failed',
                  )
                }
              >
                Failed
              </FilterButton>
            </div>

            {/* Date range pills */}
            <div className="flex gap-1 bg-navy-800 rounded-lg p-1">
              <FilterButton
                active={dateFilter === '24h'}
                onClick={() => setDateFilter('24h')}
              >
                24h
              </FilterButton>
              <FilterButton
                active={dateFilter === '7d'}
                onClick={() => setDateFilter('7d')}
              >
                7d
              </FilterButton>
              <FilterButton
                active={dateFilter === '30d'}
                onClick={() => setDateFilter('30d')}
              >
                30d
              </FilterButton>
              <FilterButton
                active={dateFilter === 'all'}
                onClick={() => setDateFilter('all')}
              >
                All
              </FilterButton>
            </div>
          </div>

          {/* Job list */}
          {filteredJobs.length === 0 ? (
            <Card className="p-8 text-center">
              <Activity className="w-10 h-10 text-gray-600 mx-auto mb-3" />
              <p className="text-gray-400">No sync jobs found for this filter</p>
              <p className="text-gray-500 text-sm mt-1">
                Try adjusting the filters or trigger a manual sync above.
              </p>
            </Card>
          ) : (
            <div className="space-y-2">
              {filteredJobs.map((job) => {
                const platform = getPlatform(job.platform)
                const isExpanded = expandedJob === job.id
                const isRetrying = retryingJob === job.id

                return (
                  <Card key={job.id} className="p-0 overflow-hidden">
                    {/* Collapsed row */}
                    <button
                      className="w-full text-left p-4"
                      onClick={() =>
                        setExpandedJob(isExpanded ? null : job.id)
                      }
                    >
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-3 min-w-0">
                          <div className="flex-shrink-0">{platform.icon}</div>
                          <div className="min-w-0">
                            <div className="flex items-center gap-2 flex-wrap">
                              <span className="text-sm font-medium text-white">
                                {platform.name}
                              </span>
                              {jobTypeBadge(job.job_type)}
                              {statusBadge(job.status)}
                            </div>
                            <div className="flex items-center gap-3 mt-1 text-xs text-gray-500">
                              <span>{relativeTime(job.created_at)}</span>
                              {(job.status === 'running' ||
                                job.status === 'completed') && (
                                <span className="flex items-center gap-1">
                                  <Timer className="w-3 h-3" />
                                  {jobDuration(
                                    job.started_at,
                                    job.completed_at,
                                  )}
                                </span>
                              )}
                              {(job.processed_items > 0 || job.total_items) && (
                                <span>
                                  {formatNumber(job.processed_items)}
                                  {job.total_items
                                    ? `/${formatNumber(job.total_items)}`
                                    : ''}{' '}
                                  items
                                </span>
                              )}
                            </div>
                          </div>
                        </div>
                        <div className="flex items-center gap-3 flex-shrink-0 ml-4">
                          {/* Inline progress for running jobs */}
                          {job.status === 'running' &&
                            job.total_items &&
                            job.total_items > 0 && (
                              <div className="w-20 bg-navy-700 rounded-full h-1.5 hidden sm:block">
                                <div
                                  className="bg-gradient-to-r from-cyan-500 to-blue-500 h-1.5 rounded-full transition-all"
                                  style={{
                                    width: `${Math.min(
                                      (job.processed_items / job.total_items) *
                                        100,
                                      100,
                                    )}%`,
                                  }}
                                />
                              </div>
                            )}
                          {isExpanded ? (
                            <ChevronUp className="w-4 h-4 text-gray-400" />
                          ) : (
                            <ChevronDown className="w-4 h-4 text-gray-400" />
                          )}
                        </div>
                      </div>
                    </button>

                    {/* Expanded detail */}
                    {isExpanded && (
                      <div className="px-4 pb-4 border-t border-navy-700">
                        <div className="pt-4 space-y-3">
                          {/* Timestamps + metadata */}
                          <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-2 text-sm">
                            <div>
                              <span className="text-gray-500">Job ID:</span>{' '}
                              <span className="text-gray-300 font-mono text-xs">
                                {job.id}
                              </span>
                            </div>
                            <div>
                              <span className="text-gray-500">Account:</span>{' '}
                              <span className="text-gray-300">
                                {job.account_id || '--'}
                              </span>
                            </div>
                            <div>
                              <span className="text-gray-500">Type:</span>{' '}
                              <span className="text-gray-300">
                                {job.job_type.replace(/_/g, ' ')}
                              </span>
                            </div>
                            <div>
                              <span className="text-gray-500">Created:</span>{' '}
                              <span className="text-gray-300">
                                {new Date(job.created_at).toLocaleString()}
                              </span>
                            </div>
                            {job.started_at && (
                              <div>
                                <span className="text-gray-500">Started:</span>{' '}
                                <span className="text-gray-300">
                                  {new Date(job.started_at).toLocaleString()}
                                </span>
                              </div>
                            )}
                            {job.completed_at && (
                              <div>
                                <span className="text-gray-500">
                                  Completed:
                                </span>{' '}
                                <span className="text-gray-300">
                                  {new Date(
                                    job.completed_at,
                                  ).toLocaleString()}
                                </span>
                              </div>
                            )}
                            {(job.date_start || job.date_end) && (
                              <div>
                                <span className="text-gray-500">
                                  Date Range:
                                </span>{' '}
                                <span className="text-gray-300">
                                  {job.date_start || '?'} to{' '}
                                  {job.date_end || '?'}
                                </span>
                              </div>
                            )}
                            <div>
                              <span className="text-gray-500">Duration:</span>{' '}
                              <span className="text-gray-300">
                                {jobDuration(job.started_at, job.completed_at)}
                              </span>
                            </div>
                          </div>

                          {/* Items breakdown */}
                          <div className="p-3 bg-navy-800/50 rounded-lg">
                            <p className="text-xs text-gray-500 mb-2 uppercase tracking-wide">
                              Items
                            </p>
                            <div className="flex items-center gap-6 text-sm">
                              <div>
                                <span className="text-gray-400">
                                  Processed:
                                </span>{' '}
                                <span className="text-white font-medium">
                                  {formatNumber(job.processed_items)}
                                </span>
                              </div>
                              {job.failed_items > 0 && (
                                <div>
                                  <span className="text-gray-400">
                                    Failed:
                                  </span>{' '}
                                  <span className="text-red-400 font-medium">
                                    {formatNumber(job.failed_items)}
                                  </span>
                                </div>
                              )}
                              {job.total_items !== null && (
                                <div>
                                  <span className="text-gray-400">Total:</span>{' '}
                                  <span className="text-white font-medium">
                                    {formatNumber(job.total_items)}
                                  </span>
                                </div>
                              )}
                              <div>
                                <span className="text-gray-400">Retries:</span>{' '}
                                <span className="text-gray-300">
                                  {job.retry_count}/{job.max_retries}
                                </span>
                              </div>
                            </div>
                          </div>

                          {/* Progress details as key-value table */}
                          {job.progress_details &&
                            Object.keys(job.progress_details).length > 0 && (
                              <div className="p-3 bg-navy-800/50 rounded-lg">
                                <p className="text-xs text-gray-500 mb-2 uppercase tracking-wide">
                                  Progress Details
                                </p>
                                <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-1.5 text-sm">
                                  {formatProgressDetails(
                                    job.progress_details,
                                  ).map(({ key, value }) => (
                                    <div key={key}>
                                      <span className="text-gray-500">
                                        {key}:
                                      </span>{' '}
                                      <span className="text-gray-300">
                                        {value}
                                      </span>
                                    </div>
                                  ))}
                                </div>
                              </div>
                            )}

                          {/* Error message */}
                          {job.error_message && (
                            <div className="p-3 bg-red-500/10 border border-red-500/30 rounded-lg">
                              <p className="text-xs text-red-400/70 mb-1 uppercase tracking-wide">
                                Error
                              </p>
                              <p className="text-sm text-red-400">
                                {job.error_message}
                              </p>
                            </div>
                          )}

                          {/* Error details */}
                          {job.error_details &&
                            Object.keys(job.error_details).length > 0 && (
                              <div className="p-3 bg-red-500/5 border border-red-500/20 rounded-lg">
                                <p className="text-xs text-red-400/70 mb-2 uppercase tracking-wide">
                                  Error Details
                                </p>
                                <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-1.5 text-sm">
                                  {formatProgressDetails(
                                    job.error_details,
                                  ).map(({ key, value }) => (
                                    <div key={key}>
                                      <span className="text-gray-500">
                                        {key}:
                                      </span>{' '}
                                      <span className="text-red-300">
                                        {value}
                                      </span>
                                    </div>
                                  ))}
                                </div>
                              </div>
                            )}

                          {/* Retry button for failed jobs */}
                          {job.status === 'failed' && job.account_id && (
                            <div className="flex justify-end pt-1">
                              <Button
                                variant="secondary"
                                size="sm"
                                onClick={() => handleRetryJob(job)}
                                disabled={isRetrying}
                                className="flex items-center gap-2"
                              >
                                {isRetrying ? (
                                  <Loader2 className="w-4 h-4 animate-spin" />
                                ) : (
                                  <RotateCcw className="w-4 h-4" />
                                )}
                                Retry This Job
                              </Button>
                            </div>
                          )}
                        </div>
                      </div>
                    )}
                  </Card>
                )
              })}

              {/* Load more */}
              {filteredJobs.length >= 20 && (
                <div className="text-center pt-4">
                  <Button
                    variant="tertiary"
                    size="sm"
                    onClick={handleLoadMore}
                    disabled={loadingMore}
                    className="flex items-center gap-2 mx-auto"
                  >
                    {loadingMore ? (
                      <Loader2 className="w-4 h-4 animate-spin" />
                    ) : (
                      <ChevronDown className="w-4 h-4" />
                    )}
                    Load More Jobs
                  </Button>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
