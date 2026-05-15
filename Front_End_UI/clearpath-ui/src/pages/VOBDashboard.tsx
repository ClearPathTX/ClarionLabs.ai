import { useState, useEffect, useCallback } from 'react'
import {
  ClipboardCheck, Clock, CheckCircle2, XCircle, AlertTriangle, Send, DollarSign,
  RefreshCw, Filter, Building2, FileText, Shield,
} from 'lucide-react'
import { CRMLayout, VOBDetailDrawer } from '../components/crm'
import { crmApi } from '../services/crmApi'
import type { VOBQueueItem, VOBQueueMetrics } from '../services/crmApi'

const STATUS_CONFIG: Record<string, { label: string; color: string; bg: string; icon: typeof ClipboardCheck }> = {
  sent:                { label: 'Sent',                color: 'text-blue-400',    bg: 'bg-blue-500/10 border-blue-500/20',    icon: Send },
  in_progress:         { label: 'In Progress',         color: 'text-(--warn)',    bg: 'bg-(--warn-soft) border-(--warn-line)', icon: Clock },
  pending_approval:    { label: 'Pending Approval',    color: 'text-orange-400',  bg: 'bg-orange-500/10 border-orange-500/20', icon: AlertTriangle },
  approved:            { label: 'Approved',             color: 'text-(--ok)',      bg: 'bg-(--ok-soft) border-(--ok-line)',     icon: CheckCircle2 },
  approved_with_funds: { label: 'Approved w/ Funds',   color: 'text-emerald-400', bg: 'bg-emerald-500/10 border-emerald-500/20', icon: DollarSign },
  denied:              { label: 'Denied',               color: 'text-(--crit)',    bg: 'bg-(--crit-soft) border-(--crit-line)', icon: XCircle },
  expired:             { label: 'Expired',              color: 'text-(--ink-soft)', bg: 'bg-(--surface-2)/10 border-(--hairline-2)', icon: XCircle },
}

const PRIORITY_COLORS: Record<string, string> = {
  urgent: 'bg-(--crit-soft) text-(--crit) border-(--crit-line)',
  high: 'bg-(--warn-soft) text-(--warn) border-(--warn-line)',
  medium: 'bg-(--warn-soft) text-(--warn) border-(--warn-line)',
  low: 'bg-(--surface-2)/20 text-(--ink-soft) border-(--hairline-2)',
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
  const [vobs, setVobs] = useState<VOBQueueItem[]>([])
  const [metrics, setMetrics] = useState<VOBQueueMetrics | null>(null)
  const [total, setTotal] = useState(0)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedVob, setSelectedVob] = useState<VOBQueueItem | null>(null)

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

  const kanbanStatuses = ['sent', 'in_progress', 'pending_approval', 'approved', 'approved_with_funds', 'denied']

  return (
    <CRMLayout title="VOB Queue" subtitle="Verification of Benefits pipeline">
      {/* ── Metrics Bar ───────────────────────────────────────── */}
      <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-7 gap-3 mb-6">
        <div className="bg-(--surface-2) border border-(--hairline-2) rounded-xl p-4 text-center">
          <p className="text-2xl font-bold text-(--ink)">{metrics?.total ?? '-'}</p>
          <p className="text-xs text-(--ink-soft) mt-1">Total VOBs</p>
        </div>
        {kanbanStatuses.map(s => {
          const cfg = STATUS_CONFIG[s]
          return (
            <div key={s} className="bg-(--surface-2) border border-(--hairline-2) rounded-xl p-4 text-center">
              <p className={`text-2xl font-bold ${cfg?.color || 'text-(--ink)'}`}>
                {metrics?.by_status?.[s] ?? 0}
              </p>
              <p className="text-xs text-(--ink-soft) mt-1">{cfg?.label || s}</p>
            </div>
          )
        })}
      </div>

      {/* ── Filters Row ───────────────────────────────────────── */}
      <div className="flex items-center gap-3 mb-4 flex-wrap">
        <div className="flex items-center gap-2">
          <Filter className="w-4 h-4 text-(--ink-soft)" />
          <select
            value={statusFilter}
            onChange={e => { setStatusFilter(e.target.value); setPage(1) }}
            className="bg-(--surface-2) border border-(--hairline-2) rounded-lg px-3 py-1.5 text-sm text-(--ink)"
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
          className="bg-(--surface-2) border border-(--hairline-2) rounded-lg px-3 py-1.5 text-sm text-(--ink) placeholder-slate-500 w-48"
        />

        <select
          value={priorityFilter}
          onChange={e => { setPriorityFilter(e.target.value); setPage(1) }}
          className="bg-(--surface-2) border border-(--hairline-2) rounded-lg px-3 py-1.5 text-sm text-(--ink)"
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
            className="text-xs text-(--accent) hover:text-(--accent) px-3 py-1.5 border border-(--accent-line) rounded-lg"
          >
            {viewMode === 'kanban' ? 'Table View' : 'Kanban View'}
          </button>
          <button
            onClick={fetchData}
            className="text-(--accent) hover:text-(--accent) p-1.5"
            title="Refresh"
          >
            <RefreshCw className={`w-4 h-4 ${isLoading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* ── Avg Completion Time ────────────────────────────────── */}
      {metrics?.avg_completion_hours != null && (
        <div className="mb-4 text-xs text-(--ink-soft)">
          Avg completion time: <span className="text-(--accent) font-medium">{metrics.avg_completion_hours}h</span>
        </div>
      )}

      {/* ── Error Banner ─────────────────────────────────────── */}
      {error && (
        <div className="mb-4 px-4 py-3 bg-(--crit-soft) border border-(--crit-line) rounded-lg text-sm text-(--crit)">
          {error}
        </div>
      )}

      {/* ── Content ───────────────────────────────────────────── */}
      {isLoading ? (
        <div className="flex items-center justify-center py-20">
          <RefreshCw className="w-6 h-6 text-(--accent) animate-spin" />
        </div>
      ) : viewMode === 'kanban' ? (
        /* ── Kanban View ──────────────────────────────────────── */
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4">
          {kanbanStatuses.map(status => {
            const cfg = STATUS_CONFIG[status]
            const StatusIcon = cfg?.icon || ClipboardCheck
            const columnVobs = vobs.filter(v => v.status === status)

            return (
              <div key={status} className="flex flex-col">
                <div className={`flex items-center gap-2 px-3 py-2 rounded-t-xl border ${cfg?.bg || 'bg-(--surface-2) border-(--hairline-2)'}`}>
                  <StatusIcon className={`w-4 h-4 ${cfg?.color || 'text-(--ink)'}`} />
                  <span className={`text-sm font-medium ${cfg?.color || 'text-(--ink)'}`}>{cfg?.label || status}</span>
                  <span className="text-xs text-(--ink-mute) ml-auto">{columnVobs.length}</span>
                </div>
                <div className="bg-(--surface) border border-t-0 border-(--hairline) rounded-b-xl p-2 space-y-2 min-h-[200px]">
                  {columnVobs.length === 0 ? (
                    <p className="text-xs text-(--ink-mute) text-center py-8">No VOBs</p>
                  ) : (
                    columnVobs.map(vob => (
                      <div
                        key={vob.id}
                        onClick={() => setSelectedVob(vob)}
                        className="bg-(--surface-2)/80 border border-(--hairline) rounded-lg p-3 cursor-pointer hover:border-(--accent-line) transition-colors"
                      >
                        <div className="flex items-start justify-between mb-1.5">
                          <p className="text-sm font-medium text-(--ink) truncate max-w-[160px]">
                            {vob.lead_name || `Prospect #${vob.lead_id}`}
                          </p>
                          <div className="flex items-center gap-1 shrink-0">
                            {vob.is_active != null && (
                              <span className={`text-[10px] px-1.5 py-0.5 rounded ${vob.is_active ? 'bg-(--ok-soft) text-(--ok)' : 'bg-(--crit-soft) text-(--crit)'}`}>
                                {vob.is_active ? 'Active' : 'Inactive'}
                              </span>
                            )}
                            {vob.file_priority && (
                              <span className={`text-[10px] px-1.5 py-0.5 rounded border ${PRIORITY_COLORS[vob.file_priority] || PRIORITY_COLORS.low}`}>
                                {vob.file_priority}
                              </span>
                            )}
                          </div>
                        </div>

                        {vob.insurance_provider && (
                          <div className="flex items-center gap-1 text-xs text-(--ink-soft) mb-1">
                            <FileText className="w-3 h-3" />
                            <span className="truncate">{vob.insurance_provider}</span>
                          </div>
                        )}

                        {vob.facility_name && (
                          <div className="flex items-center gap-1 text-xs text-(--ink-soft) mb-1">
                            <Building2 className="w-3 h-3" />
                            <span className="truncate">{vob.facility_name}</span>
                          </div>
                        )}

                        {(vob.deductible != null || vob.out_of_pocket_max != null) && (
                          <div className="flex items-center gap-3 text-[10px] text-(--ink-mute) mt-1">
                            {vob.deductible != null && <span>Ded: ${vob.deductible.toLocaleString()}</span>}
                            {vob.out_of_pocket_max != null && <span>OOP: ${vob.out_of_pocket_max.toLocaleString()}</span>}
                          </div>
                        )}

                        <div className="flex items-center justify-between mt-2 text-[10px] text-(--ink-mute)">
                          <div className="flex items-center gap-2">
                            <span>{timeAgo(vob.pulled_at || vob.created_at)}</span>
                            {vob.ben_eligibility_check_id && (
                              <span className="text-(--ok) flex items-center gap-0.5">
                                <Shield className="w-2.5 h-2.5" /> B.E.N.
                              </span>
                            )}
                          </div>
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
        <div className="bg-(--surface-2) border border-(--hairline) rounded-xl overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-(--hairline) text-left">
                <th className="px-4 py-3 text-xs font-medium text-(--ink-soft)">Prospect</th>
                <th className="px-4 py-3 text-xs font-medium text-(--ink-soft)">Insurance</th>
                <th className="px-4 py-3 text-xs font-medium text-(--ink-soft)">Facility</th>
                <th className="px-4 py-3 text-xs font-medium text-(--ink-soft)">Coverage</th>
                <th className="px-4 py-3 text-xs font-medium text-(--ink-soft)">Deductible</th>
                <th className="px-4 py-3 text-xs font-medium text-(--ink-soft)">OOP</th>
                <th className="px-4 py-3 text-xs font-medium text-(--ink-soft)">Status</th>
                <th className="px-4 py-3 text-xs font-medium text-(--ink-soft)">Priority</th>
                <th className="px-4 py-3 text-xs font-medium text-(--ink-soft)">Pulled</th>
              </tr>
            </thead>
            <tbody>
              {vobs.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-12 text-center text-(--ink-mute)">No VOB records found</td>
                </tr>
              ) : (
                vobs.map(vob => {
                  const cfg = STATUS_CONFIG[vob.status]
                  return (
                    <tr
                      key={vob.id}
                      onClick={() => setSelectedVob(vob)}
                      className="border-b border-(--hairline-2)/20 hover:bg-(--surface-3)/20 cursor-pointer"
                    >
                      <td className="px-4 py-3">
                        <p className="text-(--ink) font-medium">{vob.lead_name || `Prospect #${vob.lead_id}`}</p>
                        {vob.lead_phone && <p className="text-xs text-(--ink-mute)">{vob.lead_phone}</p>}
                      </td>
                      <td className="px-4 py-3 text-(--ink-soft)">{vob.insurance_provider || '-'}</td>
                      <td className="px-4 py-3 text-(--ink-soft)">{vob.facility_name || '-'}</td>
                      <td className="px-4 py-3">
                        {vob.is_active != null ? (
                          <span className={`text-xs px-2 py-0.5 rounded ${vob.is_active ? 'bg-(--ok-soft) text-(--ok)' : 'bg-(--crit-soft) text-(--crit)'}`}>
                            {vob.is_active ? 'Active' : 'Inactive'}
                          </span>
                        ) : '-'}
                      </td>
                      <td className="px-4 py-3 text-xs text-(--ink-soft)">
                        {vob.deductible != null ? `$${vob.deductible.toLocaleString()}` : '-'}
                      </td>
                      <td className="px-4 py-3 text-xs text-(--ink-soft)">
                        {vob.out_of_pocket_max != null ? `$${vob.out_of_pocket_max.toLocaleString()}` : '-'}
                      </td>
                      <td className="px-4 py-3">
                        <span className={`text-xs px-2 py-1 rounded border ${cfg?.bg || ''} ${cfg?.color || 'text-(--ink)'}`}>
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
                      <td className="px-4 py-3 text-xs text-(--ink-soft)">{timeAgo(vob.pulled_at)}</td>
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
            className="px-3 py-1 text-sm text-(--ink-soft) hover:text-(--ink) disabled:opacity-30"
          >
            Previous
          </button>
          <span className="text-sm text-(--ink-soft) py-1">Page {page}</span>
          <button
            disabled={page * 100 >= total}
            onClick={() => setPage(p => p + 1)}
            className="px-3 py-1 text-sm text-(--ink-soft) hover:text-(--ink) disabled:opacity-30"
          >
            Next
          </button>
        </div>
      )}
      {/* ── VOB Detail Drawer ─────────────────────────────────── */}
      <VOBDetailDrawer
        open={!!selectedVob}
        onClose={() => setSelectedVob(null)}
        vobId={selectedVob?.id ?? null}
        leadId={selectedVob?.lead_id ?? null}
        onUpdate={() => { fetchData(); setSelectedVob(null) }}
      />
    </CRMLayout>
  )
}
