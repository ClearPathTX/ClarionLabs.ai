import { useState } from 'react'
import { Loader2, Clock, ChevronRight } from 'lucide-react'
import { Badge } from '../ui/Badge'
import type { AdminOrgStatusResponse, AdminConnectedAccountStatus } from '../../services/analyticsApi'
import { relativeTime, formatNumber, jobDuration, getPlatform, ALL_PLATFORMS } from './helpers'
import { JobExpandedDetail } from './JobExpandedDetail'

interface Props {
  orgDetail: AdminOrgStatusResponse | null
  loading: boolean
}

function statusBadge(status: string) {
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

function accountHealthBadge(account: AdminConnectedAccountStatus) {
  if (!account.is_active) return <Badge variant="default">Inactive</Badge>
  if (!account.sync_enabled) return <Badge variant="default">Disabled</Badge>
  if (account.consecutive_failures >= 3) return <Badge variant="error">Failing</Badge>
  if (account.last_sync_at) {
    const hoursSince = (Date.now() - new Date(account.last_sync_at).getTime()) / (1000 * 60 * 60)
    if (hoursSince > 48) return <Badge variant="warning">Stale</Badge>
  } else if (account.sync_enabled) {
    return <Badge variant="warning">Never Synced</Badge>
  }
  if (account.consecutive_failures > 0) return <Badge variant="warning">Warning</Badge>
  return <Badge variant="success">Healthy</Badge>
}

export function OrgDetailPanel({ orgDetail, loading }: Props) {
  const [expandedJobId, setExpandedJobId] = useState<string | null>(null)

  if (loading) {
    return (
      <div className="flex items-center justify-center py-10">
        <Loader2 className="w-6 h-6 text-cyan-500 animate-spin" />
      </div>
    )
  }

  if (!orgDetail) return null

  // Group accounts by platform
  const grouped: Record<string, AdminConnectedAccountStatus[]> = {}
  for (const acc of orgDetail.connected_accounts) {
    if (!grouped[acc.platform]) grouped[acc.platform] = []
    grouped[acc.platform].push(acc)
  }

  const platformOrder = [...ALL_PLATFORMS, ...Object.keys(grouped).filter(k => !ALL_PLATFORMS.includes(k as any))]

  return (
    <div className="px-6 py-5 bg-navy-800/20 border-t border-navy-700/50 animate-in fade-in duration-200">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Left: Connected Accounts (grouped by platform) */}
        <div>
          <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-3">
            Connected Accounts ({orgDetail.connected_accounts.length})
          </h4>
          {orgDetail.connected_accounts.length === 0 ? (
            <p className="text-sm text-gray-500">No connected accounts.</p>
          ) : (
            <div className="space-y-4">
              {platformOrder.filter(p => grouped[p]).map(platform => {
                const plat = getPlatform(platform)
                const accounts = grouped[platform]
                return (
                  <div key={platform}>
                    <div className="flex items-center gap-2 mb-2">
                      {plat.icon}
                      <span className="text-xs font-semibold text-gray-400">{plat.name}</span>
                      <span className="text-xs text-gray-600">({accounts.length})</span>
                    </div>
                    <div className="space-y-1.5">
                      {accounts.map(acc => (
                        <div
                          key={acc.id}
                          className="bg-navy-800/50 rounded-lg p-3 border border-navy-700/50"
                        >
                          <div className="flex items-center justify-between mb-1">
                            <span className="text-sm font-medium text-white truncate">
                              {acc.account_name || acc.account_id}
                            </span>
                            {accountHealthBadge(acc)}
                          </div>
                          <div className="flex flex-wrap items-center gap-3 text-xs text-gray-500">
                            <span>ID: {acc.account_id}</span>
                            {acc.last_sync_at && (
                              <span className="flex items-center gap-1">
                                <Clock className="w-3 h-3" />
                                {relativeTime(acc.last_sync_at)}
                              </span>
                            )}
                            {acc.consecutive_failures > 0 && (
                              <span className="text-red-400">
                                {acc.consecutive_failures} failure{acc.consecutive_failures > 1 ? 's' : ''}
                              </span>
                            )}
                          </div>
                          {acc.last_sync_error && (
                            <p className="text-xs text-red-400/80 mt-1 truncate" title={acc.last_sync_error}>
                              {acc.last_sync_error}
                            </p>
                          )}
                          {acc.historical_sync_status && acc.historical_sync_status !== 'completed' && (
                            <p className="text-xs text-yellow-400 mt-1">
                              Backfill: {acc.historical_sync_status}
                            </p>
                          )}
                        </div>
                      ))}
                    </div>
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
              {orgDetail.recent_jobs.slice(0, 15).map(job => {
                const plat = getPlatform(job.platform)
                const isExpanded = expandedJobId === job.id
                return (
                  <div key={job.id}>
                    <button
                      onClick={() => setExpandedJobId(isExpanded ? null : job.id)}
                      className="w-full bg-navy-800/50 rounded-lg px-3 py-2.5 border border-navy-700/50 flex items-center gap-2 text-sm hover:bg-navy-700/30 transition-colors text-left"
                    >
                      <div className="shrink-0 flex items-center gap-1.5">
                        {plat.icon}
                        <span className={`text-xs font-medium text-${plat.color}-400`}>{plat.name}</span>
                      </div>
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
                      {job.worker_codebase && (
                        <span className="text-xs text-gray-600 bg-navy-700/50 px-1.5 py-0.5 rounded">
                          {job.worker_codebase}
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
