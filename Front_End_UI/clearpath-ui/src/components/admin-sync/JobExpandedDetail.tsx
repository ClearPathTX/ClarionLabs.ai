import type { AdminSyncJobSummary } from '../../services/analyticsApi'

interface Props {
  job: AdminSyncJobSummary
}

export function JobExpandedDetail({ job }: Props) {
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
        {job.worker_codebase && (
          <span>
            <span className="text-gray-400">Worker: </span>
            {job.worker_codebase}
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
