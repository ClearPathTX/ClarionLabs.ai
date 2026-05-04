import { useState } from 'react'
import { BarChart3, Download, Play } from 'lucide-react'
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  PieChart, Pie, Cell, LineChart, Line, Legend,
} from 'recharts'
import { CRMLayout } from '../components/crm'
import { crmApi } from '../services/crmApi'

const COLORS = ['#06b6d4', '#10b981', '#f59e0b', '#ef4444', '#8b5cf6', '#ec4899', '#64748b', '#22d3ee']

type ReportType = 'leads_by_status' | 'leads_by_source' | 'conversion_funnel' | 'geographic' | 'team_performance' | 'activity_summary'

const REPORTS: { key: ReportType; label: string; description: string }[] = [
  { key: 'leads_by_status', label: 'Leads by Status', description: 'Distribution of leads across pipeline stages' },
  { key: 'leads_by_source', label: 'Leads by Source', description: 'Where your leads are coming from' },
  { key: 'conversion_funnel', label: 'Conversion Funnel', description: 'Lead progression: Total → Contacted → VOB → Admitted' },
  { key: 'geographic', label: 'Geographic Breakdown', description: 'Leads and admissions by state' },
  { key: 'team_performance', label: 'Team Performance', description: 'Notes created, tasks completed, leads touched per user' },
  { key: 'activity_summary', label: 'Activity Summary', description: 'Notes, tasks, and activity volume breakdown' },
]

export const CRMReportBuilder = () => {
  const [reportType, setReportType] = useState<ReportType>('leads_by_status')
  const [chartType, setChartType] = useState<'bar' | 'pie' | 'line'>('bar')
  const [dateRange, setDateRange] = useState(30)
  const [data, setData] = useState<any[] | null>(null)
  const [loading, setLoading] = useState(false)

  const dateTo = new Date().toISOString().split('T')[0]
  const dateFrom = new Date(Date.now() - dateRange * 86400000).toISOString().split('T')[0]

  const runReport = async () => {
    setLoading(true)
    setData(null)
    try {
      let result: any[] = []

      if (reportType === 'leads_by_status') {
        const ov = await crmApi.getAnalytics(dateFrom, dateTo)
        const statuses = (ov as any).leads_by_status || {}
        result = Object.entries(statuses).map(([k, v]) => ({ name: k.replace(/_/g, ' '), value: v as number })).sort((a, b) => b.value - a.value)
      } else if (reportType === 'leads_by_source') {
        const ov = await crmApi.getAnalytics(dateFrom, dateTo)
        const sources = (ov as any).leads_by_source || {}
        result = Object.entries(sources).map(([k, v]) => ({ name: k || '(none)', value: v as number })).sort((a, b) => b.value - a.value).slice(0, 15)
      } else if (reportType === 'conversion_funnel') {
        const fn = await crmApi.getConversionFunnel(dateFrom, dateTo) as any
        result = [
          { name: 'Total', value: fn.total_leads ?? 0 },
          { name: 'Contacted', value: fn.contacted ?? 0 },
          { name: 'VOB Verified', value: fn.vob_verified ?? 0 },
          { name: 'Admitted', value: fn.admitted ?? 0 },
        ]
      } else if (reportType === 'geographic') {
        const geo = await crmApi.getLeadGeographic(dateFrom, dateTo)
        result = ((geo as any)?.states || []).map((s: any) => ({
          name: s.state_name || s.state,
          leads: s.total_leads,
          admitted: s.admitted_count,
          vob_rate: Math.round((s.vob_rate || 0) * 100) / 100,
        })).slice(0, 20)
      } else if (reportType === 'team_performance') {
        const tp = await crmApi.getTeamPerformance(dateFrom, dateTo)
        result = ((tp as any)?.members || []).map((m: any) => ({
          name: m.user_name || `User ${m.user_id}`,
          notes: m.notes_created || 0,
          tasks: m.tasks_completed || 0,
          leads: m.leads_touched || 0,
        }))
      } else if (reportType === 'activity_summary') {
        const as_ = await crmApi.getActivitySummary(dateFrom, dateTo) as any
        const notesByType = as_?.notes_by_type || {}
        result = Object.entries(notesByType).map(([k, v]) => ({ name: k.replace(/_/g, ' '), value: v as number }))
        const tasksByStatus = as_?.tasks_by_status || {}
        Object.entries(tasksByStatus).forEach(([k, v]) => result.push({ name: `Task: ${k}`, value: v as number }))
      }

      setData(result)
    } catch {
      setData([])
    }
    setLoading(false)
  }

  const exportCsv = () => {
    if (!data?.length) return
    const keys = Object.keys(data[0])
    const csv = [keys.join(','), ...data.map((r) => keys.map((k) => r[k]).join(','))].join('\n')
    const blob = new Blob([csv], { type: 'text/csv' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${reportType}_${dateFrom}_${dateTo}.csv`
    a.click()
    URL.revokeObjectURL(url)
  }

  const renderChart = () => {
    if (!data || data.length === 0) return <p className="text-sm text-gray-500 text-center py-12">No data. Run the report to see results.</p>

    if (chartType === 'pie') {
      return (
        <ResponsiveContainer width="100%" height={350}>
          <PieChart>
            <Pie data={data} dataKey="value" nameKey="name" cx="50%" cy="50%" outerRadius={130} label={(e) => `${e.name}: ${e.value}`} labelLine={false}>
              {data.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
            </Pie>
            <Tooltip contentStyle={{ backgroundColor: '#1e293b', border: '1px solid #334155', borderRadius: '8px' }} />
          </PieChart>
        </ResponsiveContainer>
      )
    }

    if (chartType === 'line') {
      const keys = Object.keys(data[0]).filter((k) => k !== 'name')
      return (
        <ResponsiveContainer width="100%" height={350}>
          <LineChart data={data}>
            <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
            <XAxis dataKey="name" stroke="#94a3b8" tick={{ fontSize: 11 }} />
            <YAxis stroke="#94a3b8" tick={{ fontSize: 11 }} />
            <Tooltip contentStyle={{ backgroundColor: '#1e293b', border: '1px solid #334155', borderRadius: '8px' }} />
            <Legend />
            {keys.map((k, i) => <Line key={k} type="monotone" dataKey={k} stroke={COLORS[i % COLORS.length]} strokeWidth={2} dot={{ r: 3 }} />)}
          </LineChart>
        </ResponsiveContainer>
      )
    }

    // Default: bar
    const keys = Object.keys(data[0]).filter((k) => k !== 'name')
    return (
      <ResponsiveContainer width="100%" height={350}>
        <BarChart data={data}>
          <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
          <XAxis dataKey="name" stroke="#94a3b8" tick={{ fontSize: 10 }} angle={-30} textAnchor="end" height={60} />
          <YAxis stroke="#94a3b8" tick={{ fontSize: 11 }} />
          <Tooltip contentStyle={{ backgroundColor: '#1e293b', border: '1px solid #334155', borderRadius: '8px' }} />
          <Legend />
          {keys.map((k, i) => <Bar key={k} dataKey={k} fill={COLORS[i % COLORS.length]} radius={[4, 4, 0, 0]} />)}
        </BarChart>
      </ResponsiveContainer>
    )
  }

  return (
    <CRMLayout title="Report Builder" subtitle="Build custom reports from CRM data">
      <div className="p-6 max-w-6xl mx-auto space-y-6">
        {/* Config bar */}
        <div className="rounded-lg border border-navy-700/40 bg-navy-800/40 p-4">
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
            {/* Report type */}
            <div>
              <label className="text-[10px] uppercase tracking-wider text-gray-400">Report</label>
              <select value={reportType} onChange={(e) => setReportType(e.target.value as ReportType)}
                className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm focus:outline-none focus:border-cyan-500/50">
                {REPORTS.map((r) => <option key={r.key} value={r.key}>{r.label}</option>)}
              </select>
            </div>

            {/* Date range */}
            <div>
              <label className="text-[10px] uppercase tracking-wider text-gray-400">Date Range</label>
              <select value={dateRange} onChange={(e) => setDateRange(Number(e.target.value))}
                className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm focus:outline-none focus:border-cyan-500/50">
                <option value={7}>Last 7 days</option>
                <option value={30}>Last 30 days</option>
                <option value={90}>Last 90 days</option>
                <option value={365}>Last year</option>
              </select>
            </div>

            {/* Chart type */}
            <div>
              <label className="text-[10px] uppercase tracking-wider text-gray-400">Chart Type</label>
              <select value={chartType} onChange={(e) => setChartType(e.target.value as any)}
                className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm focus:outline-none focus:border-cyan-500/50">
                <option value="bar">Bar Chart</option>
                <option value="pie">Pie Chart</option>
                <option value="line">Line Chart</option>
              </select>
            </div>

            {/* Run button */}
            <div className="flex items-end gap-2">
              <button onClick={runReport} disabled={loading}
                className="flex-1 px-4 py-2 rounded-lg bg-cyan-500 text-white text-sm font-medium hover:bg-cyan-600 disabled:opacity-40 flex items-center justify-center gap-1.5">
                <Play className="w-3.5 h-3.5" /> {loading ? 'Running…' : 'Run Report'}
              </button>
              {data && data.length > 0 && (
                <button onClick={exportCsv} className="px-3 py-2 rounded-lg bg-navy-700/50 border border-navy-700/50 text-gray-300 hover:text-white text-sm flex items-center gap-1.5">
                  <Download className="w-3.5 h-3.5" /> CSV
                </button>
              )}
            </div>
          </div>
          <p className="text-[10px] text-gray-500 mt-2">{REPORTS.find((r) => r.key === reportType)?.description}</p>
        </div>

        {/* Chart */}
        <div className="rounded-lg border border-navy-700/40 bg-navy-800/40 p-4">
          {loading ? (
            <div className="flex items-center justify-center py-16">
              <div className="text-cyan-400 animate-pulse text-sm">Running report…</div>
            </div>
          ) : (
            renderChart()
          )}
        </div>

        {/* Data table */}
        {data && data.length > 0 && (
          <div className="rounded-lg border border-navy-700/40 bg-navy-800/40 overflow-hidden">
            <div className="px-4 py-3 border-b border-navy-700/30 flex items-center gap-2">
              <BarChart3 className="w-4 h-4 text-cyan-400" />
              <span className="text-sm font-semibold text-white">Data ({data.length} rows)</span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-navy-700/30">
                    {Object.keys(data[0]).map((k) => (
                      <th key={k} className="px-4 py-2 text-left text-gray-400 uppercase tracking-wider font-medium">{k}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.map((row, i) => (
                    <tr key={i} className="border-b border-navy-700/20 hover:bg-navy-700/20">
                      {Object.values(row).map((v, j) => (
                        <td key={j} className="px-4 py-2 text-white">{String(v ?? '—')}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </CRMLayout>
  )
}
