import { useEffect, useState } from 'react'
import { CheckCircle2, Activity, Cog } from 'lucide-react'
import type { SyncMonitorOverviewResponse, WorkerStatusResponse } from '../../services/analyticsApi'

interface Props {
  overview: SyncMonitorOverviewResponse | null
  workerStatus: WorkerStatusResponse | null
  lastUpdated: Date
}

export function SystemPulseBar({ overview, workerStatus, lastUpdated }: Props) {
  const [secondsAgo, setSecondsAgo] = useState(0)

  useEffect(() => {
    const tick = () => setSecondsAgo(Math.floor((Date.now() - lastUpdated.getTime()) / 1000))
    tick()
    const id = setInterval(tick, 1000)
    return () => clearInterval(id)
  }, [lastUpdated])

  if (!overview) return null

  const { total_failing_accounts, total_stale_accounts, total_warning_accounts } = overview
  const allClear = total_failing_accounts === 0 && total_stale_accounts === 0 && total_warning_accounts === 0

  // Count total accounts across all orgs
  const totalAccounts = overview.organizations.reduce((sum, org) =>
    sum + org.meta_accounts_count + org.google_accounts_count + org.ga4_accounts_count +
    (org.salesforce_connected ? 1 : 0) + (org.ctm_connected ? 1 : 0), 0)

  const workerCount = workerStatus?.worker_count ?? 0
  const activeTasks = workerStatus?.total_active_tasks ?? 0

  return (
    <div className={`rounded-xl border px-5 py-3 flex items-center justify-between flex-wrap gap-3 transition-colors ${
      allClear
        ? 'bg-green-500/5 border-green-500/20'
        : total_failing_accounts > 0
          ? 'bg-red-500/5 border-red-500/20'
          : 'bg-yellow-500/5 border-yellow-500/20'
    }`}>
      {/* Left: Health summary */}
      <div className="flex items-center gap-4 flex-wrap">
        {allClear ? (
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-5 h-5 text-green-400" />
            <span className="text-sm font-medium text-green-400">
              All {totalAccounts} connections healthy
            </span>
          </div>
        ) : (
          <>
            {total_failing_accounts > 0 && (
              <div className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full bg-red-400" />
                <span className="text-sm font-medium text-red-400">
                  {total_failing_accounts} failing
                </span>
              </div>
            )}
            {total_stale_accounts > 0 && (
              <div className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full bg-yellow-400" />
                <span className="text-sm font-medium text-yellow-400">
                  {total_stale_accounts} stale
                </span>
              </div>
            )}
            {total_warning_accounts > 0 && (
              <div className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full bg-orange-400" />
                <span className="text-sm font-medium text-orange-400">
                  {total_warning_accounts} warning
                </span>
              </div>
            )}
          </>
        )}

        <span className="text-gray-600">|</span>

        <div className="flex items-center gap-1.5 text-sm text-gray-400">
          <Activity className="w-3.5 h-3.5" />
          <span>{overview.total_active_jobs} active syncs</span>
        </div>
      </div>

      {/* Right: Worker count + updated */}
      <div className="flex items-center gap-4 text-xs text-gray-500">
        <div className="flex items-center gap-1.5">
          <Cog className="w-3.5 h-3.5" />
          <span>
            {workerCount} worker{workerCount !== 1 ? 's' : ''}
            {activeTasks > 0 && <span className="text-blue-400 ml-1">({activeTasks} active)</span>}
          </span>
        </div>
        <span>Updated {secondsAgo}s ago</span>
      </div>
    </div>
  )
}
