import { useState } from 'react'
import { Database, ChevronRight, Loader2 } from 'lucide-react'
import { Badge } from '../ui/Badge'
import { Button } from '../ui/Button'
import type { AdminSyncJobSummary } from '../../services/analyticsApi'
import { relativeTime, formatNumber, jobDuration, getPlatform } from './helpers'
import type { JobStatusFilter, PlatformFilter } from './types'
import { JobExpandedDetail } from './JobExpandedDetail'

interface Props {
  jobs: AdminSyncJobSummary[]
  loading: boolean
  hasMore: boolean
  jobStatusFilter: JobStatusFilter
  platformFilter: PlatformFilter
  onStatusFilterChange: (filter: JobStatusFilter) => void
  onPlatformFilterChange: (filter: PlatformFilter) => void
  onLoadMore: () => void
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

function WorkerCodebaseBadge({ codebase }: { codebase: string | null }) {
  if (!codebase) return null
  const colors: Record<string, string> = {
    cpts: 'text-blue-400 bg-blue-500/10',
    meta_pipeline: 'text-indigo-400 bg-indigo-500/10',
    clarionlabs: 'text-cyan-400 bg-cyan-500/10',
  }
  return (
    <span className={`text-xs px-1.5 py-0.5 rounded ${colors[codebase] || 'text-gray-400 bg-gray-500/10'}`}>
      {codebase === 'meta_pipeline' ? 'meta' : codebase}
    </span>
  )
}

export function JobFeed({
  jobs,
  loading,
  hasMore,
  jobStatusFilter,
  platformFilter,
  onStatusFilterChange,
  onPlatformFilterChange,
  onLoadMore,
}: Props) {
  const [expandedJobId, setExpandedJobId] = useState<string | null>(null)

  return (
    <div>
      <h2 className="text-lg font-semibold text-white mb-4 flex items-center gap-2">
        <Database className="w-5 h-5 text-gray-400" />
        Recent Jobs &mdash; All Organizations
      </h2>

      {/* Filters */}
      <div className="flex flex-wrap gap-2 mb-4">
        <div className="flex gap-1 bg-navy-800 rounded-lg p-1">
          <FilterPill active={platformFilter === 'all'} onClick={() => onPlatformFilterChange('all')}>
            All
          </FilterPill>
          <FilterPill active={platformFilter === 'meta_ads'} onClick={() => onPlatformFilterChange('meta_ads')}>
            Meta
          </FilterPill>
          <FilterPill active={platformFilter === 'google_ads'} onClick={() => onPlatformFilterChange('google_ads')}>
            Google
          </FilterPill>
          <FilterPill active={platformFilter === 'ga4'} onClick={() => onPlatformFilterChange('ga4')}>
            GA4
          </FilterPill>
          <FilterPill active={platformFilter === 'salesforce'} onClick={() => onPlatformFilterChange('salesforce')}>
            SF
          </FilterPill>
          <FilterPill active={platformFilter === 'ctm'} onClick={() => onPlatformFilterChange('ctm')}>
            CTM
          </FilterPill>
        </div>
        <div className="flex gap-1 bg-navy-800 rounded-lg p-1">
          <FilterPill active={jobStatusFilter === 'all'} onClick={() => onStatusFilterChange('all')}>
            All
          </FilterPill>
          <FilterPill active={jobStatusFilter === 'running'} onClick={() => onStatusFilterChange('running')}>
            Running
          </FilterPill>
          <FilterPill active={jobStatusFilter === 'pending'} onClick={() => onStatusFilterChange('pending')}>
            Pending
          </FilterPill>
          <FilterPill active={jobStatusFilter === 'completed'} onClick={() => onStatusFilterChange('completed')}>
            Completed
          </FilterPill>
          <FilterPill active={jobStatusFilter === 'failed'} onClick={() => onStatusFilterChange('failed')}>
            Failed
          </FilterPill>
        </div>
      </div>

      {/* Job list */}
      <div className="bg-surface/50 border border-navy-600/30 rounded-xl overflow-hidden">
        {loading && jobs.length === 0 ? (
          <div className="px-6 py-12 flex items-center justify-center text-gray-400">
            <Loader2 className="w-5 h-5 animate-spin mr-2" />
            Loading jobs...
          </div>
        ) : jobs.length === 0 ? (
          <div className="px-6 py-12 text-center text-gray-500">No sync jobs found.</div>
        ) : (
          <div className="divide-y divide-navy-700/50">
            {jobs.map(job => {
              const plat = getPlatform(job.platform)
              const isExpanded = expandedJobId === job.id
              return (
                <div key={job.id}>
                  <button
                    onClick={() => setExpandedJobId(isExpanded ? null : job.id)}
                    className="w-full px-4 py-3 flex items-center gap-3 hover:bg-navy-700/30 transition-colors text-left text-sm"
                  >
                    <div className="shrink-0">{plat.icon}</div>
                    <span
                      className="text-xs text-gray-300 w-28 shrink-0 truncate font-medium"
                      title={job.organization_name || job.organization_id}
                    >
                      {job.organization_name || job.organization_id.slice(0, 8)}
                    </span>
                    <span className="text-xs text-gray-500 w-16 shrink-0">{plat.name}</span>
                    <span className="text-xs text-gray-400 w-24 shrink-0 truncate">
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
                    <WorkerCodebaseBadge codebase={job.worker_codebase} />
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

        {hasMore && (
          <div className="px-4 py-3 border-t border-navy-700/50 text-center">
            <Button
              variant="tertiary"
              size="sm"
              onClick={onLoadMore}
              disabled={loading}
              className="text-xs"
            >
              {loading ? (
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
  )
}
