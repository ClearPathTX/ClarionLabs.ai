import { useState, useEffect, useCallback } from 'react'
import {
  ArrowLeft, Shield, Download, ChevronLeft, ChevronRight,
  Loader2, Search, Calendar, Filter,
} from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { saasApi } from '../services/saasApi'

interface AuditLogItem {
  id: number
  user_id: number | null
  user_email: string | null
  user_name: string | null
  action: string
  resource_type: string
  resource_id: string | null
  ip_address: string | null
  changes: Record<string, any> | null
  created_at: string
}

interface AuditSummary {
  total_events: number
  by_action: Record<string, number>
  by_resource_type: Record<string, number>
  top_users: { user_id: number; email: string | null; name: string | null; count: number }[]
}

const ACTION_COLORS: Record<string, string> = {
  login_success: 'badge-success',
  login_failure: 'badge-error',
  view: 'badge-info',
  create: 'badge-primary',
  update: 'badge-warning',
  delete: 'badge-error',
  export: 'badge-accent',
  api_key_access: 'badge-ghost',
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleString()
}

function getDefaultDateRange() {
  const to = new Date()
  const from = new Date()
  from.setDate(from.getDate() - 7)
  return {
    from: from.toISOString().slice(0, 16),
    to: to.toISOString().slice(0, 16),
  }
}

export function AuditLog() {
  const navigate = useNavigate()
  const defaults = getDefaultDateRange()

  const [dateFrom, setDateFrom] = useState(defaults.from)
  const [dateTo, setDateTo] = useState(defaults.to)
  const [actionFilter, setActionFilter] = useState('')
  const [resourceTypeFilter, setResourceTypeFilter] = useState('')
  const [page, setPage] = useState(1)
  const [pageSize] = useState(50)

  const [logs, setLogs] = useState<AuditLogItem[]>([])
  const [total, setTotal] = useState(0)
  const [summary, setSummary] = useState<AuditSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const fetchData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [logsRes, summaryRes] = await Promise.all([
        saasApi.getAuditLogs({
          date_from: new Date(dateFrom).toISOString(),
          date_to: new Date(dateTo).toISOString(),
          action: actionFilter || undefined,
          resource_type: resourceTypeFilter || undefined,
          page,
          page_size: pageSize,
        }),
        saasApi.getAuditSummary({
          date_from: new Date(dateFrom).toISOString(),
          date_to: new Date(dateTo).toISOString(),
        }),
      ])
      setLogs(logsRes.items)
      setTotal(logsRes.total)
      setSummary(summaryRes)
    } catch (e: any) {
      setError(e.message || 'Failed to load audit logs')
    } finally {
      setLoading(false)
    }
  }, [dateFrom, dateTo, actionFilter, resourceTypeFilter, page, pageSize])

  useEffect(() => { fetchData() }, [fetchData])

  const totalPages = Math.ceil(total / pageSize)

  const handleExport = async () => {
    try {
      await saasApi.downloadAuditExport({
        date_from: new Date(dateFrom).toISOString(),
        date_to: new Date(dateTo).toISOString(),
        format: 'csv',
      })
    } catch (e: any) {
      setError(e.message || 'Failed to export audit logs')
    }
  }

  return (
    <div className="min-h-screen bg-base-200 p-4 md:p-8">
      {/* Header */}
      <div className="flex items-center gap-3 mb-6">
        <button className="btn btn-ghost btn-sm" onClick={() => navigate(-1)}>
          <ArrowLeft className="w-4 h-4" />
        </button>
        <Shield className="w-6 h-6 text-primary" />
        <h1 className="text-2xl font-bold">Audit Trail</h1>
        <span className="badge badge-outline ml-2">HIPAA Compliance</span>
      </div>

      {/* Summary Cards */}
      {summary && (
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mb-6">
          <div className="stat bg-base-100 rounded-box shadow-sm">
            <div className="stat-title">Total Events</div>
            <div className="stat-value text-primary">{summary.total_events.toLocaleString()}</div>
          </div>
          <div className="stat bg-base-100 rounded-box shadow-sm">
            <div className="stat-title">Logins</div>
            <div className="stat-value text-success">
              {(summary.by_action['login_success'] || 0).toLocaleString()}
            </div>
            <div className="stat-desc text-error">
              {summary.by_action['login_failure'] || 0} failures
            </div>
          </div>
          <div className="stat bg-base-100 rounded-box shadow-sm">
            <div className="stat-title">Data Views</div>
            <div className="stat-value text-info">
              {(summary.by_action['view'] || 0).toLocaleString()}
            </div>
          </div>
          <div className="stat bg-base-100 rounded-box shadow-sm">
            <div className="stat-title">Unique Users</div>
            <div className="stat-value">{summary.top_users.length}</div>
          </div>
        </div>
      )}

      {/* Filters */}
      <div className="bg-base-100 rounded-box shadow-sm p-4 mb-6">
        <div className="flex flex-wrap gap-3 items-end">
          <div className="form-control">
            <label className="label label-text text-xs"><Calendar className="w-3 h-3 inline mr-1" />From</label>
            <input type="datetime-local" className="input input-bordered input-sm w-52"
              value={dateFrom} onChange={e => { setDateFrom(e.target.value); setPage(1) }} />
          </div>
          <div className="form-control">
            <label className="label label-text text-xs"><Calendar className="w-3 h-3 inline mr-1" />To</label>
            <input type="datetime-local" className="input input-bordered input-sm w-52"
              value={dateTo} onChange={e => { setDateTo(e.target.value); setPage(1) }} />
          </div>
          <div className="form-control">
            <label className="label label-text text-xs"><Filter className="w-3 h-3 inline mr-1" />Action</label>
            <select className="select select-bordered select-sm w-44"
              value={actionFilter} onChange={e => { setActionFilter(e.target.value); setPage(1) }}>
              <option value="">All Actions</option>
              <option value="login_success">Login Success</option>
              <option value="login_failure">Login Failure</option>
              <option value="view">View</option>
              <option value="create">Create</option>
              <option value="update">Update</option>
              <option value="delete">Delete</option>
              <option value="export">Export</option>
              <option value="api_key_access">API Key Access</option>
            </select>
          </div>
          <div className="form-control">
            <label className="label label-text text-xs"><Search className="w-3 h-3 inline mr-1" />Resource Type</label>
            <input type="text" className="input input-bordered input-sm w-40" placeholder="e.g. lead, auth"
              value={resourceTypeFilter} onChange={e => { setResourceTypeFilter(e.target.value); setPage(1) }} />
          </div>
          <button className="btn btn-primary btn-sm" onClick={fetchData}>
            <Search className="w-4 h-4" /> Search
          </button>
          <button className="btn btn-outline btn-sm" onClick={handleExport}>
            <Download className="w-4 h-4" /> Export CSV
          </button>
        </div>
      </div>

      {/* Error */}
      {error && (
        <div className="alert alert-error mb-4">
          <span>{error}</span>
          <button className="btn btn-sm btn-ghost" onClick={fetchData}>Retry</button>
        </div>
      )}

      {/* Table */}
      <div className="bg-base-100 rounded-box shadow-sm overflow-x-auto">
        {loading ? (
          <div className="flex justify-center p-12"><Loader2 className="w-8 h-8 animate-spin text-primary" /></div>
        ) : logs.length === 0 ? (
          <div className="text-center p-12 text-base-content/60">No audit events found for the selected filters.</div>
        ) : (
          <table className="table table-sm">
            <thead>
              <tr>
                <th>Timestamp</th>
                <th>User</th>
                <th>Action</th>
                <th>Resource Type</th>
                <th>Resource ID</th>
                <th>IP Address</th>
              </tr>
            </thead>
            <tbody>
              {logs.map(log => (
                <tr key={log.id} className="hover">
                  <td className="whitespace-nowrap text-xs">{formatDate(log.created_at)}</td>
                  <td>
                    <div className="text-sm">{log.user_name || log.user_email || '—'}</div>
                    {log.user_name && log.user_email && (
                      <div className="text-xs opacity-60">{log.user_email}</div>
                    )}
                  </td>
                  <td>
                    <span className={`badge badge-sm ${ACTION_COLORS[log.action] || 'badge-ghost'}`}>
                      {log.action}
                    </span>
                  </td>
                  <td className="text-sm">{log.resource_type}</td>
                  <td className="text-xs font-mono max-w-32 truncate">{log.resource_id || '—'}</td>
                  <td className="text-xs font-mono">{log.ip_address || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="flex justify-between items-center mt-4">
          <span className="text-sm text-base-content/60">
            {total.toLocaleString()} events — page {page} of {totalPages}
          </span>
          <div className="join">
            <button className="join-item btn btn-sm" disabled={page <= 1} onClick={() => setPage(p => p - 1)}>
              <ChevronLeft className="w-4 h-4" />
            </button>
            <button className="join-item btn btn-sm" disabled={page >= totalPages} onClick={() => setPage(p => p + 1)}>
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
