import { useState } from 'react'
import { Cog, ChevronDown, ChevronUp, CheckCircle2, AlertTriangle, HelpCircle } from 'lucide-react'
import type { WorkerStatusResponse } from '../../services/analyticsApi'
import { relativeTime } from './helpers'

interface Props {
  workerStatus: WorkerStatusResponse | null
}

const CATEGORY_ORDER = ['sync', 'health', 'monitoring', 'messaging', 'activity', 'ml']
const CATEGORY_LABELS: Record<string, string> = {
  sync: 'Data Sync',
  health: 'Health Monitoring',
  monitoring: 'Infrastructure',
  messaging: 'iMessage / SMS',
  activity: 'Activity Tracking',
  ml: 'ML & Analytics',
}

function statusIcon(status: string) {
  switch (status) {
    case 'healthy':
      return <CheckCircle2 className="w-3.5 h-3.5 text-green-400" />
    case 'stale':
      return <AlertTriangle className="w-3.5 h-3.5 text-yellow-400" />
    default:
      return <HelpCircle className="w-3.5 h-3.5 text-gray-500" />
  }
}

export function WorkerStatusPanel({ workerStatus }: Props) {
  const [expanded, setExpanded] = useState(false)

  if (!workerStatus) return null

  const { celery_workers, beat_tasks } = workerStatus

  // Group Beat tasks by category
  const grouped: Record<string, typeof beat_tasks> = {}
  for (const task of beat_tasks) {
    const cat = task.category || 'other'
    if (!grouped[cat]) grouped[cat] = []
    grouped[cat].push(task)
  }

  const staleTasks = beat_tasks.filter(t => t.status === 'stale')
  const workerNames = Object.keys(celery_workers)

  return (
    <div className="bg-navy-800/30 border border-navy-700/30 rounded-xl overflow-hidden">
      <button
        onClick={() => setExpanded(!expanded)}
        className="w-full px-5 py-3 flex items-center justify-between hover:bg-navy-700/20 transition-colors"
      >
        <div className="flex items-center gap-3">
          <Cog className="w-4 h-4 text-gray-400" />
          <span className="text-sm font-semibold text-gray-300">
            Celery Workers & Beat Tasks
          </span>
          <span className="text-xs text-gray-500">
            {workerNames.length} worker{workerNames.length !== 1 ? 's' : ''} &middot; {beat_tasks.length} tasks
          </span>
          {staleTasks.length > 0 && (
            <span className="text-xs text-yellow-400">
              ({staleTasks.length} stale)
            </span>
          )}
        </div>
        {expanded ? (
          <ChevronUp className="w-4 h-4 text-gray-500" />
        ) : (
          <ChevronDown className="w-4 h-4 text-gray-500" />
        )}
      </button>

      {expanded && (
        <div className="border-t border-navy-700/50 px-5 py-4 space-y-5">
          {/* Active Workers */}
          {workerNames.length > 0 && (
            <div>
              <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-2">
                Active Workers
              </h4>
              <div className="flex flex-wrap gap-2">
                {workerNames.map(name => {
                  const w = celery_workers[name]
                  return (
                    <div
                      key={name}
                      className="bg-navy-800/50 border border-navy-700/50 rounded-lg px-3 py-2 text-xs"
                    >
                      <span className="text-gray-300 font-medium">{name.split('@')[1] || name}</span>
                      <span className="text-gray-500 ml-2">
                        {w.active} active, {w.reserved} reserved
                      </span>
                    </div>
                  )
                })}
              </div>
            </div>
          )}

          {/* Beat Tasks by Category */}
          {CATEGORY_ORDER.filter(cat => grouped[cat]).map(cat => (
            <div key={cat}>
              <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-2">
                {CATEGORY_LABELS[cat] || cat}
              </h4>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-1.5">
                {grouped[cat].map(task => (
                  <div
                    key={task.task_name}
                    className="flex items-center gap-2 px-3 py-1.5 rounded-md bg-navy-800/40 text-xs"
                  >
                    {statusIcon(task.status)}
                    <span className="text-gray-300 truncate flex-1" title={task.task_name}>
                      {task.task_name}
                    </span>
                    <span className="text-gray-500 shrink-0">{task.schedule_display}</span>
                    {task.last_run_at && (
                      <span className="text-gray-600 shrink-0">{relativeTime(task.last_run_at)}</span>
                    )}
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
