import { useState, useEffect, useCallback, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  ArrowLeft,
  RefreshCw,
  AlertTriangle,
  Loader2,
} from 'lucide-react'
import { Button } from '../components/ui/Button'
import { analyticsApi } from '../services/analyticsApi'
import type {
  SyncMonitorOverviewResponse,
  AdminSyncJobSummary,
  AdminOrgStatusResponse,
  AdminSyncMetrics,
  ConnectionHealthResponse,
  WorkerStatusResponse,
} from '../services/analyticsApi'
import type { JobStatusFilter, PlatformFilter } from '../components/admin-sync/types'
import { formatDuration, formatNumber } from '../components/admin-sync/helpers'

// Components
import { SystemPulseBar } from '../components/admin-sync/SystemPulseBar'
import { ServiceGrid } from '../components/admin-sync/ServiceGrid'
import { ConnectionHealthBar } from '../components/admin-sync/ConnectionHealthBar'
import { WorkerStatusPanel } from '../components/admin-sync/WorkerStatusPanel'
import { OrgTable } from '../components/admin-sync/OrgTable'
import { JobFeed } from '../components/admin-sync/JobFeed'

export const AdminSyncDashboard = () => {
  const navigate = useNavigate()

  // Data state
  const [overview, setOverview] = useState<SyncMonitorOverviewResponse | null>(null)
  const [metrics, setMetrics] = useState<AdminSyncMetrics | null>(null)
  const [jobFeed, setJobFeed] = useState<AdminSyncJobSummary[]>([])
  const [healthData, setHealthData] = useState<ConnectionHealthResponse | null>(null)
  const [workerStatus, setWorkerStatus] = useState<WorkerStatusResponse | null>(null)

  // Loading
  const [initialLoading, setInitialLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [jobFeedLoading, setJobFeedLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Org expansion
  const [expandedOrgId, setExpandedOrgId] = useState<string | null>(null)
  const [orgDetailCache, setOrgDetailCache] = useState<Record<string, AdminOrgStatusResponse>>({})
  const [orgDetailLoading, setOrgDetailLoading] = useState(false)

  // Filters
  const [jobStatusFilter, setJobStatusFilter] = useState<JobStatusFilter>('all')
  const [platformFilter, setPlatformFilter] = useState<PlatformFilter>('all')
  const [jobFeedPlatformFilter, setJobFeedPlatformFilter] = useState<PlatformFilter>('all')

  // Job feed pagination
  const [jobFeedLimit, setJobFeedLimit] = useState(50)

  // Auto-refresh
  const [autoRefresh, setAutoRefresh] = useState(true)
  const [lastUpdated, setLastUpdated] = useState<Date>(new Date())
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null)

  // -------------------------------------------------------------------------
  // Data fetching
  // -------------------------------------------------------------------------

  const fetchCoreData = useCallback(async () => {
    try {
      const [overviewData, metricsData, healthResult, workerResult] = await Promise.all([
        analyticsApi.getSyncMonitorOverview(),
        analyticsApi.getSyncMonitorMetrics(),
        analyticsApi.getConnectionHealth().catch(() => null),
        analyticsApi.getWorkerStatus().catch(() => null),
      ])
      setOverview(overviewData)
      setMetrics(metricsData)
      if (healthResult) setHealthData(healthResult)
      if (workerResult) setWorkerStatus(workerResult)
      setLastUpdated(new Date())
      setError(null)
    } catch (err) {
      console.error('Failed to fetch sync overview:', err)
      setError('Failed to load sync monitor data. Check your connection and permissions.')
    }
  }, [])

  const fetchJobFeed = useCallback(async (limit?: number) => {
    try {
      setJobFeedLoading(true)
      const data = await analyticsApi.getSyncMonitorJobs(
        undefined,
        jobFeedPlatformFilter === 'all' ? undefined : jobFeedPlatformFilter,
        jobStatusFilter === 'all' ? undefined : jobStatusFilter,
        limit ?? jobFeedLimit
      )
      setJobFeed(data)
    } catch (err) {
      console.error('Failed to fetch job feed:', err)
    } finally {
      setJobFeedLoading(false)
    }
  }, [jobFeedPlatformFilter, jobStatusFilter, jobFeedLimit])

  const fetchOrgDetail = useCallback(async (orgId: string, forceRefresh = false) => {
    if (!forceRefresh && orgDetailCache[orgId]) return
    setOrgDetailLoading(true)
    try {
      const data = await analyticsApi.getSyncMonitorOrgStatus(orgId)
      setOrgDetailCache(prev => ({ ...prev, [orgId]: data }))
    } catch (err) {
      console.error('Failed to fetch org detail:', err)
    } finally {
      setOrgDetailLoading(false)
    }
  }, [orgDetailCache])

  // Initial load
  useEffect(() => {
    const init = async () => {
      await Promise.all([fetchCoreData(), fetchJobFeed()])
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
  }, [jobStatusFilter, jobFeedPlatformFilter])

  // Auto-refresh interval
  useEffect(() => {
    if (intervalRef.current) {
      clearInterval(intervalRef.current)
      intervalRef.current = null
    }
    if (autoRefresh) {
      intervalRef.current = setInterval(async () => {
        await fetchCoreData()
        await fetchJobFeed()
        if (expandedOrgId) {
          const data = await analyticsApi.getSyncMonitorOrgStatus(expandedOrgId)
          setOrgDetailCache(prev => ({ ...prev, [expandedOrgId]: data }))
        }
      }, 30000)
    }
    return () => {
      if (intervalRef.current) clearInterval(intervalRef.current)
    }
  }, [autoRefresh, expandedOrgId, fetchCoreData, fetchJobFeed])

  // Manual refresh
  const handleRefresh = async () => {
    setRefreshing(true)
    setOrgDetailCache({})
    await Promise.all([fetchCoreData(), fetchJobFeed()])
    if (expandedOrgId) {
      await fetchOrgDetail(expandedOrgId, true)
    }
    setRefreshing(false)
  }

  // Org expand
  const handleExpandOrg = (orgId: string) => {
    if (expandedOrgId === orgId) {
      setExpandedOrgId(null)
      return
    }
    setExpandedOrgId(orgId)
    fetchOrgDetail(orgId)
  }

  // Load more jobs
  const handleLoadMore = async () => {
    const newLimit = jobFeedLimit + 50
    setJobFeedLimit(newLimit)
    await fetchJobFeed(newLimit)
  }

  // -------------------------------------------------------------------------
  // KPI derived values
  // -------------------------------------------------------------------------

  const successRate = metrics?.sync_success_rate_7d
  const successRateColor =
    successRate == null ? 'text-gray-400'
      : successRate >= 95 ? 'text-green-400'
        : successRate >= 85 ? 'text-yellow-400'
          : 'text-red-400'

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
      {/* Header */}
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
                  onChange={e => setAutoRefresh(e.target.checked)}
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

      <div className="max-w-7xl mx-auto px-6 py-6 space-y-6">
        {/* Error */}
        {error && (
          <div className="p-4 bg-red-500/10 border border-red-500/30 rounded-lg flex items-start gap-3">
            <AlertTriangle className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
            <div>
              <p className="text-red-400 font-medium">Error</p>
              <p className="text-red-300/80 text-sm">{error}</p>
            </div>
          </div>
        )}

        {/* [A] System Pulse Bar */}
        <SystemPulseBar
          overview={overview}
          workerStatus={workerStatus}
          lastUpdated={lastUpdated}
        />

        {/* [B] Service Grid */}
        <ServiceGrid
          overview={overview}
          metrics={metrics}
          workerStatus={workerStatus}
          activeFilter={platformFilter}
          onFilterChange={setPlatformFilter}
        />

        {/* KPI Row */}
        {metrics && (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-4">
              <p className="text-gray-400 text-xs">Success Rate (7d)</p>
              <p className={`text-2xl font-bold mt-1 ${successRateColor}`}>
                {successRate != null ? `${successRate.toFixed(1)}%` : '--'}
              </p>
              <p className="text-xs text-gray-500 mt-1">
                {formatNumber(metrics.jobs_completed_24h)} ok / {formatNumber(metrics.jobs_failed_24h)} failed (24h)
              </p>
            </div>
            <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-4">
              <p className="text-gray-400 text-xs">Items Synced (24h)</p>
              <p className="text-2xl font-bold text-cyan-400 mt-1">
                {formatNumber(metrics.total_items_synced_24h)}
              </p>
              <p className="text-xs text-gray-500 mt-1">
                {formatNumber(metrics.total_items_synced_7d)} (7d)
              </p>
            </div>
            <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-4">
              <p className="text-gray-400 text-xs">Avg Duration</p>
              <p className="text-2xl font-bold text-gray-300 mt-1">
                {formatDuration(metrics.avg_sync_duration_seconds)}
              </p>
            </div>
            <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-4">
              <p className="text-gray-400 text-xs">Oldest Pending</p>
              <p className="text-2xl font-bold text-gray-300 mt-1">
                {metrics.oldest_pending_job_minutes != null && metrics.oldest_pending_job_minutes > 0
                  ? formatDuration(metrics.oldest_pending_job_minutes * 60)
                  : '--'}
              </p>
            </div>
          </div>
        )}

        {/* [C] Connection Health Bar */}
        {healthData && healthData.total_accounts > 0 && (
          <ConnectionHealthBar healthData={healthData} />
        )}

        {/* Worker Status Panel */}
        <WorkerStatusPanel workerStatus={workerStatus} />

        {/* [D] Organizations Table */}
        {overview && (
          <OrgTable
            organizations={overview.organizations}
            platformFilter={platformFilter}
            expandedOrgId={expandedOrgId}
            orgDetailCache={orgDetailCache}
            orgDetailLoading={orgDetailLoading}
            onExpandOrg={handleExpandOrg}
          />
        )}

        {/* [E] Job Feed */}
        <JobFeed
          jobs={jobFeed}
          loading={jobFeedLoading}
          hasMore={jobFeed.length >= jobFeedLimit}
          jobStatusFilter={jobStatusFilter}
          platformFilter={jobFeedPlatformFilter}
          onStatusFilterChange={setJobStatusFilter}
          onPlatformFilterChange={setJobFeedPlatformFilter}
          onLoadMore={handleLoadMore}
        />
      </div>
    </div>
  )
}
