import { useState, useEffect, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  ClipboardCheck, Clock, CheckCircle2, XCircle, AlertTriangle,
  RefreshCw, Filter, Building2, FileText,
} from 'lucide-react'
import { CRMLayout, getCrmBase } from '../components/crm'
import { crmApi } from '../services/crmApi'
import type { VOBQueueItem, VOBQueueMetrics } from '../services/crmApi'

const STATUS_CONFIG: Record<string, { label: string; color: string; bg: string; icon: typeof ClipboardCheck }> = {
  working: { label: 'Working', color: 'text-amber-400', bg: 'bg-amber-500/10 border-amber-500/30', icon: Clock },
  pending_approval: { label: 'Pending Approval', color: 'text-orange-400', bg: 'bg-orange-500/10 border-orange-500/30', icon: AlertTriangle },
  complete: { label: 'Complete', color: 'text-emerald-400', bg: 'bg-emerald-500/10 border-emerald-500/30', icon: CheckCircle2 },
  denied: { label: 'Denied', color: 'text-red-400', bg: 'bg-red-500/10 border-red-500/30', icon: XCircle },
  expired: { label: 'Expired', color: 'text-slate-400', bg: 'bg-slate-500/10 border-slate-500/30', icon: XCircle },
}

const PRIORITY_COLORS: Record<string, string> = {
  urgent: 'bg-red-500/20 text-red-300 border-red-500/30',
  high: 'bg-orange-500/20 text-orange-300 border-orange-500/30',
  medium: 'bg-amber-500/20 text-amber-300 border-amber-500/30',
  low: 'bg-slate-500/20 text-slate-300 border-slate-500/30',
}

function timeAgo(dateStr: string | null): string {
  if (!dateStr) return '-'
  const diff = Date.now() - new Date(dateStr).getTime()
  const hours = Math.floor(diff / 3600000)
  if (hours < 1) return 'Just now'
  if (hours < 24) return `${hours}h ago`
  const days = Math.floor(hours / 24)
  return `${days}d ago`
}

export const VOBDashboard = () => {
  const navigate = useNavigate()
  const crmBase = getCrmBase()

  const [vobs, setVobs] = useState<VOBQueueItem[]>([])
  const [metrics, setMetrics] = useState<VOBQueueMetrics | null>(null)
  const [total, setTotal] = useState(0)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // Filters
  const [statusFilter, setStatusFilter] = useState<string>('')
  const [facilityFilter, setFacilityFilter] = useState('')
  const [priorityFilter, setPriorityFilter] = useState('')
  const [page, setPage] = useState(1)
  const [viewMode, setViewMode] = useState<'kanban' | 'table'>('kanban')

  const fetchData = useCallback(async () => {
    setIsLoading(true)
    setError(null)
    try {
      const data = await crmApi.getVOBQueue({
        status: statusFilter || undefined,
        facility_name: facilityFilter || undefined,
        file_priority: priorityFilter || undefined,
        page,
        page_size: 100,
      })
      setVobs(data.vobs)
      setTotal(data.total)
      setMetrics(data.metrics)
    } catch (err: any) {
      console.error('Failed to fetch VOB queue:', err)
      setError(err?.message || 'Failed to load VOB queue')
    } finally {
      setIsLoading(false)
    }
  }, [statusFilter, facilityFilter, priorityFilter, page])

  useEffect(() => { fetchData() }, [fetchData])

  const kanbanStatuses = ['working', 'pending_approval', 'complete', 'denied']

  return (
    <CRMLayout title="VOB Queue" subtitle="Verification of Benefits pipeline">
      {/* ── Metrics Bar ───────────────────────────────────────── */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3 mb-6">
        <div className="bg-navy-800/60 border border-navy-700/50 rounded-xl p-4 text-center">
          <p className="text-2xl font-bold text-white">{metrics?.total ?? '-'}</p>
          <p className="text-xs text-slate-400 mt-1">Total VOBs</p>
        </div>
        {kanbanStatuses.map(s => {
          const cfg = STATUS_CONFIG[s]
          return (
            <div key={s} className="bg-navy-800/60 border border-navy-700/50 rounded-xl p-4 text-center">
              <p className={`text-2xl font-bold ${cfg?.color || 'text-white'}`}>
                {metrics?.by_status?.[s] ?? 0}
              </p>
              <p className="text-xs text-slate-400 mt-1">{cfg?.label || s}</p>
            </div>
          )
        })}
      </div>

      {/* ── Filters Row ───────────────────────────────────────── */}
      <div className="flex items-center gap-3 mb-4 flex-wrap">
        <div className="flex items-center gap-2">
          <Filter className="w-4 h-4 text-slate-400" />
          <select
            value={statusFilter}
            onChange={e => { setStatusFilter(e.target.value); setPage(1) }}
            className="bg-navy-800 border border-navy-700 rounded-lg px-3 py-1.5 text-sm text-white"
          >
            <option value="">All Statuses</option>
            {Object.entries(STATUS_CONFIG).map(([k, v]) => (
              <option key={k} value={k}>{v.label}</option>
            ))}
          </select>
        </div>

        <input
          type="text"
          placeholder="Filter by facility..."
          value={facilityFilter}
          onChange={e => { setFacilityFilter(e.target.value); setPage(1) }}
          className="bg-navy-800 border border-navy-700 rounded-lg px-3 py-1.5 text-sm text-white placeholder-slate-500 w-48"
        />

        <select
          value={priorityFilter}
          onChange={e => { setPriorityFilter(e.target.value); setPage(1) }}
          className="bg-navy-800 border border-navy-700 rounded-lg px-3 py-1.5 text-sm text-white"
        >
          <option value="">All Priorities</option>
          <option value="urgent">Urgent</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
        </select>

        <div className="ml-auto flex items-center gap-2">
          <button
            onClick={() => setViewMode(viewMode === 'kanban' ? 'table' : 'kanban')}
            className="text-xs text-cyan-400 hover:text-cyan-300 px-3 py-1.5 border border-cyan-500/30 rounded-lg"
          >
            {viewMode === 'kanban' ? 'Table View' : 'Kanban View'}
          </button>
          <button
            onClick={fetchData}
            className="text-cyan-400 hover:text-cyan-300 p-1.5"
            title="Refresh"
          >
            <RefreshCw className={`w-4 h-4 ${isLoading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* ── Avg Completion Time ────────────────────────────────── */}
      {metrics?.avg_completion_hours != null && (
        <div className="mb-4 text-xs text-slate-400">
          Avg completion time: <span className="text-cyan-400 font-medium">{metrics.avg_completion_hours}h</span>
        </div>
      )}

      {/* ── Error Banner ─────────────────────────────────────── */}
      {error && (
        <div className="mb-4 px-4 py-3 bg-red-500/10 border border-red-500/30 rounded-lg text-sm text-red-300">
          {error}
        </div>
      )}

      {/* ── Content ───────────────────────────────────────────── */}
      {isLoading ? (
        <div className="flex items-center justify-center py-20">
          <RefreshCw className="w-6 h-6 text-cyan-400 animate-spin" />
        </div>
      ) : viewMode === 'kanban' ? (
        /* ── Kanban View ──────────────────────────────────────── */
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
          {kanbanStatuses.map(status => {
            const cfg = STATUS_CONFIG[status]
            const StatusIcon = cfg?.icon || ClipboardCheck
            const columnVobs = vobs.filter(v => v.status === status)

            return (
              <div key={status} className="flex flex-col">
                <div className={`flex items-center gap-2 px-3 py-2 rounded-t-xl border ${cfg?.bg || 'bg-navy-800/60 border-navy-700/50'}`}>
                  <StatusIcon className={`w-4 h-4 ${cfg?.color || 'text-white'}`} />
                  <span className={`text-sm font-medium ${cfg?.color || 'text-white'}`}>{cfg?.label || status}</span>
                  <span className="text-xs text-slate-500 ml-auto">{columnVobs.length}</span>
                </div>
                <div className="bg-navy-900/40 border border-t-0 border-navy-700/30 rounded-b-xl p-2 space-y-2 min-h-[200px]">
                  {columnVobs.length === 0 ? (
                    <p className="text-xs text-slate-600 text-center py-8">No VOBs</p>
                  ) : (
                    columnVobs.map(vob => (
                      <div
                        key={vob.id}
                        onClick={() => navigate(`${crmBase}/opportunities/${vob.lead_id}`)}
                        className="bg-navy-800/80 border border-navy-700/40 rounded-lg p-3 cursor-pointer hover:border-cyan-500/40 transition-colors"
                      >
                        <div className="flex items-start justify-between mb-1.5">
                          <p className="text-sm font-medium text-white truncate max-w-[160px]">
                            {vob.lead_name || `Lead #${vob.lead_id}`}
                          </p>
                          {vob.file_priority && (
                            <span className={`text-[10px] px-1.5 py-0.5 rounded border ${PRIORITY_COLORS[vob.file_priority] || PRIORITY_COLORS.low}`}>
                              {vob.file_priority}
                            </span>
                          )}
                        </div>

                        {vob.insurance_provider && (
                          <div className="flex items-center gap-1 text-xs text-slate-400 mb-1">
                            <FileText className="w-3 h-3" />
                            <span className="truncate">{vob.insurance_provider}</span>
                          </div>
                        )}

                        {vob.facility_name && (
                          <div className="flex items-center gap-1 text-xs text-slate-400 mb-1">
                            <Building2 className="w-3 h-3" />
                            <span className="truncate">{vob.facility_name}</span>
                          </div>
                        )}

                        <div className="flex items-center justify-between mt-2 text-[10px] text-slate-500">
                          <span>{timeAgo(vob.pulled_at || vob.created_at)}</span>
                          {vob.program && <span className="truncate max-w-[80px]">{vob.program}</span>}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>
            )
          })}
        </div>
      ) : (
        /* ── Table View ───────────────────────────────────────── */
        <div className="bg-navy-800/40 border border-navy-700/40 rounded-xl overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-navy-700/40 text-left">
                <th className="px-4 py-3 text-xs font-medium text-slate-400">Lead</th>
                <th className="px-4 py-3 text-xs font-medium text-slate-400">Insurance</th>
                <th className="px-4 py-3 text-xs font-medium text-slate-400">Facility</th>
                <th className="px-4 py-3 text-xs font-medium text-slate-400">Status</th>
                <th className="px-4 py-3 text-xs font-medium text-slate-400">Priority</th>
                <th className="px-4 py-3 text-xs font-medium text-slate-400">Pulled</th>
              </tr>
            </thead>
            <tbody>
              {vobs.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-12 text-center text-slate-500">No VOB records found</td>
                </tr>
              ) : (
                vobs.map(vob => {
                  const cfg = STATUS_CONFIG[vob.status]
                  return (
                    <tr
                      key={vob.id}
                      onClick={() => navigate(`${crmBase}/opportunities/${vob.lead_id}`)}
                      className="border-b border-navy-700/20 hover:bg-navy-700/20 cursor-pointer"
                    >
                      <td className="px-4 py-3">
                        <p className="text-white font-medium">{vob.lead_name || `Lead #${vob.lead_id}`}</p>
                        {vob.lead_phone && <p className="text-xs text-slate-500">{vob.lead_phone}</p>}
                      </td>
                      <td className="px-4 py-3 text-slate-300">{vob.insurance_provider || '-'}</td>
                      <td className="px-4 py-3 text-slate-300">{vob.facility_name || '-'}</td>
                      <td className="px-4 py-3">
                        <span className={`text-xs px-2 py-1 rounded border ${cfg?.bg || ''} ${cfg?.color || 'text-white'}`}>
                          {cfg?.label || vob.status}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        {vob.file_priority ? (
                          <span className={`text-xs px-2 py-0.5 rounded border ${PRIORITY_COLORS[vob.file_priority] || ''}`}>
                            {vob.file_priority}
                          </span>
                        ) : '-'}
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-400">{timeAgo(vob.pulled_at)}</td>
                    </tr>
                  )
                })
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* ── Pagination ────────────────────────────────────────── */}
      {total > 100 && (
        <div className="flex justify-center gap-2 mt-4">
          <button
            disabled={page <= 1}
            onClick={() => setPage(p => p - 1)}
            className="px-3 py-1 text-sm text-slate-400 hover:text-white disabled:opacity-30"
          >
            Previous
          </button>
          <span className="text-sm text-slate-400 py-1">Page {page}</span>
          <button
            disabled={page * 100 >= total}
            onClick={() => setPage(p => p + 1)}
            className="px-3 py-1 text-sm text-slate-400 hover:text-white disabled:opacity-30"
          >
            Next
          </button>
        </div>
      )}
    </CRMLayout>
  )
}
