import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Calendar, TrendingUp, CheckCircle2, AlertTriangle, ListTodo, ArrowRight,
  BarChart3, Globe, MapPin, Target, Shield,
} from 'lucide-react'
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  Legend, LineChart, Line,
} from 'recharts'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
import { CRMLayout, getCrmBase, GlassCard, GlassCardFooterLink, StatCard } from '../components/crm'
import { crmApi } from '../services/crmApi'
import { formatNumber, formatPercent } from '../lib/utils'
import type {
  CRMAnalytics, ConversionFunnel, TaskStats, CRMTask,
  ConversionTimeseries, LeadGeographicAnalytics,
} from '../services/crmApi'

const CHART_COLORS = {
  total: '#06b6d4',
  contacted: '#3b82f6',
  vob: '#8b5cf6',
  admitted: '#10b981',
}

const TOOLTIP_STYLE = {
  backgroundColor: '#1e293b',
  border: '1px solid rgba(51,65,85,0.6)',
  borderRadius: '8px',
  fontSize: 12,
}

export const CRMDashboard = () => {
  const navigate = useNavigate()
  const crmBase = getCrmBase()

  const [dateRange, setDateRange] = useState(30)
  const [activeTab, setActiveTab] = useState<'pipeline' | 'geographic'>('pipeline')
  const [isLoading, setIsLoading] = useState(true)

  const [taskStats, setTaskStats] = useState<TaskStats | null>(null)
  const [overdueTasks, setOverdueTasks] = useState<CRMTask[]>([])
  const [overview, setOverview] = useState<CRMAnalytics | null>(null)
  const [funnel, setFunnel] = useState<ConversionFunnel | null>(null)
  const [convTimeseries, setConvTimeseries] = useState<ConversionTimeseries | null>(null)
  const [leadGeo, setLeadGeo] = useState<LeadGeographicAnalytics | null>(null)

  const dateTo = new Date().toISOString().split('T')[0]
  const dateFrom = new Date(Date.now() - dateRange * 86400000).toISOString().split('T')[0]

  useEffect(() => { loadAll() }, [dateRange])

  const loadAll = async () => {
    setIsLoading(true)
    try {
      const [ov, fn, ct, geo] = await Promise.all([
        crmApi.getAnalytics(dateFrom, dateTo).catch(() => null),
        crmApi.getConversionFunnel(dateFrom, dateTo).catch(() => null),
        crmApi.getConversionTimeseries(dateFrom, dateTo, dateRange > 90 ? 'month' : 'week').catch(() => null),
        crmApi.getLeadGeographic(dateFrom, dateTo).catch(() => null),
      ])
      setOverview(ov)
      setFunnel(fn as ConversionFunnel | null)
      setConvTimeseries(ct)
      setLeadGeo(geo)
    } finally {
      setIsLoading(false)
    }
    Promise.allSettled([
      crmApi.getTaskStats(),
      crmApi.getMyTasks({ overdueOnly: true, pageSize: 5 }),
    ]).then(([stats, tasks]) => {
      if (stats.status === 'fulfilled') setTaskStats(stats.value)
      if (tasks.status === 'fulfilled') setOverdueTasks(tasks.value.tasks)
    })
  }

  const funnelData = funnel
    ? [
        { stage: 'Total Leads', value: (funnel as any).total_leads ?? 0, fill: CHART_COLORS.total },
        { stage: 'Contacted', value: (funnel as any).contacted ?? 0, fill: CHART_COLORS.contacted },
        { stage: 'VOB Verified', value: (funnel as any).vob_verified ?? 0, fill: CHART_COLORS.vob },
        { stage: 'Admitted', value: (funnel as any).admitted ?? 0, fill: CHART_COLORS.admitted },
      ]
    : []

  const sourceData = overview?.leads_by_source
    ? Object.entries(overview.leads_by_source)
        .map(([source, count]) => ({ source: source || 'Unknown', count }))
        .sort((a, b) => b.count - a.count)
        .slice(0, 10)
    : []

  const dateRangeFilter = (
    <div className="flex items-center gap-2">
      <Calendar className="w-3.5 h-3.5 text-gray-400" />
      <Select value={dateRange.toString()} onValueChange={(v) => setDateRange(Number(v))} disabled={isLoading}>
        <SelectTrigger className="px-3 py-1.5 bg-navy-800/40 border border-navy-700/40 text-white rounded-lg text-xs">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="7">Last 7 days</SelectItem>
          <SelectItem value="30">Last 30 days</SelectItem>
          <SelectItem value="90">Last 90 days</SelectItem>
          <SelectItem value="365">Last 365 days</SelectItem>
        </SelectContent>
      </Select>
    </div>
  )

  return (
    <CRMLayout
      title="Dashboards"
      subtitle="Pipeline performance and geographic insights"
      headerActions={dateRangeFilter}
      loading={isLoading && !overview}
      loadingMessage="Loading dashboard..."
    >
      {/* ── KPI Row ──────────────────────────────────────────────── */}
      <div className="px-6 pt-4 grid grid-cols-2 lg:grid-cols-4 gap-3">
        <StatCard label="My Tasks" value={taskStats?.due_today ?? '—'} icon={ListTodo} accent="amber" subtext={`${taskStats?.total_open ?? 0} open total`} />
        <StatCard label="Overdue" value={taskStats?.overdue ?? '—'} icon={AlertTriangle} accent={((taskStats?.overdue ?? 0) > 0) ? 'rose' : 'emerald'} subtext={`${taskStats?.due_this_week ?? 0} due this week`} />
        <StatCard label="Pipeline" value={overview?.total_leads ?? '—'} icon={TrendingUp} accent="cyan" subtext={`${overview?.vob_verified_count ?? 0} VOB · ${overview?.admitted_count ?? 0} admitted`} />
        <StatCard
          label="Admit Rate"
          value={overview?.admission_rate != null ? `${(overview.admission_rate * 100).toFixed(1)}%` : '—'}
          icon={CheckCircle2}
          accent="purple"
          subtext={`VOB rate: ${overview?.vob_rate != null ? `${(overview.vob_rate * 100).toFixed(1)}%` : '—'}`}
        />
      </div>

      {/* ── Overdue Tasks ────────────────────────────────────────── */}
      {overdueTasks.length > 0 && (
        <div className="px-6 pt-4">
          <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 px-4 py-2.5">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-medium text-amber-400 flex items-center gap-1.5">
                <AlertTriangle className="w-3.5 h-3.5" /> Overdue Tasks
              </span>
              <button onClick={() => navigate(`${crmBase}/my-opportunities`)} className="text-[10px] text-gray-400 hover:text-white flex items-center gap-1">
                View all <ArrowRight className="w-3 h-3" />
              </button>
            </div>
            <div className="space-y-1.5">
              {overdueTasks.map((task) => (
                <div key={task.id} className="flex items-center justify-between px-2.5 py-2 rounded-md bg-navy-900/40 border border-navy-700/30">
                  <div className="flex-1 min-w-0">
                    <span className="text-xs text-white">{task.task_text}</span>
                    {task.lead_name && <span className="ml-2 text-[10px] text-gray-500">&middot; {task.lead_name}</span>}
                  </div>
                  <div className="flex items-center gap-2 ml-3 shrink-0">
                    {task.due_date && (
                      <span className="text-[10px] text-rose-400">{new Date(task.due_date + 'T00:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}</span>
                    )}
                    {task.lead_id && (
                      <button onClick={() => navigate(`${crmBase}/opportunities/${task.lead_id}`)} className="text-[10px] text-cyan-400 hover:text-cyan-300">Open</button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* ── Tab Toggle ───────────────────────────────────────────── */}
      <div className="px-6 pt-5 flex items-center gap-1.5">
        {[
          { key: 'pipeline' as const, label: 'Lead Pipeline', icon: BarChart3 },
          { key: 'geographic' as const, label: 'Geographic', icon: Globe },
        ].map(tab => (
          <button
            key={tab.key}
            onClick={() => setActiveTab(tab.key)}
            className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-medium transition-colors ${
              activeTab === tab.key
                ? 'bg-navy-700/60 text-white border border-navy-600/50'
                : 'text-gray-400 hover:text-white hover:bg-navy-800/40 border border-transparent'
            }`}
          >
            <tab.icon className="w-3.5 h-3.5" /> {tab.label}
          </button>
        ))}
      </div>

      {/* ── Pipeline Tab ─────────────────────────────────────────── */}
      {activeTab === 'pipeline' && (
        <div className="px-6 py-4 space-y-4">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {/* Conversion Funnel */}
            <GlassCard title="Conversion Funnel" subtitle="Lead progression through pipeline stages" icon={Target} accent="cyan">
              {funnelData.length > 0 ? (
                <>
                  <ResponsiveContainer width="100%" height={200}>
                    <BarChart data={funnelData} layout="vertical" margin={{ left: 10 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" horizontal={false} />
                      <XAxis type="number" stroke="#6b7280" fontSize={10} />
                      <YAxis type="category" dataKey="stage" stroke="#6b7280" width={90} fontSize={10} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v: number) => [formatNumber(v), 'Leads']} />
                      <Bar dataKey="value" radius={[0, 4, 4, 0]}>
                        {funnelData.map((entry, i) => (
                          <rect key={i} fill={entry.fill} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                  {funnel && (
                    <div className="flex items-center gap-4 mt-3 pt-3 border-t border-navy-700/30">
                      {Object.entries((funnel as any).conversion_rates || {}).filter(([k]) => k !== 'lead_to_admit').map(([key, val]) => (
                        <div key={key} className="text-center flex-1">
                          <p className="text-[10px] text-gray-500">{key.replace(/_/g, ' → ').replace('lead to', 'Lead →').replace('contact to', 'Contact →').replace('vob to', 'VOB →')}</p>
                          <p className="text-xs font-bold text-cyan-400">{(val as number).toFixed(1)}%</p>
                        </div>
                      ))}
                    </div>
                  )}
                </>
              ) : (
                <p className="text-xs text-gray-500 text-center py-8">No funnel data available</p>
              )}
            </GlassCard>

            {/* Lead Source Breakdown */}
            <GlassCard title="Leads by Source" subtitle="Where your leads are coming from" icon={TrendingUp} accent="blue">
              {sourceData.length > 0 ? (
                <ResponsiveContainer width="100%" height={200}>
                  <BarChart data={sourceData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" />
                    <XAxis dataKey="source" stroke="#6b7280" angle={-30} textAnchor="end" height={60} fontSize={10} />
                    <YAxis stroke="#6b7280" fontSize={10} />
                    <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v: number) => [formatNumber(v), 'Leads']} />
                    <Bar dataKey="count" fill="#3b82f6" name="Leads" radius={[3, 3, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              ) : (
                <p className="text-xs text-gray-500 text-center py-8">No source data available</p>
              )}
            </GlassCard>
          </div>

          {/* Conversion Over Time */}
          {convTimeseries && convTimeseries.series.length > 0 && (
            <GlassCard
              title="Conversion Trends"
              subtitle={`Pipeline progression over the last ${dateRange} days`}
              icon={TrendingUp}
              accent="emerald"
            >
              <ResponsiveContainer width="100%" height={260}>
                <LineChart data={convTimeseries.series.map(p => ({
                  ...p,
                  period: new Date(p.period).toLocaleDateString('en-US', { month: 'short', day: 'numeric' }),
                }))}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" />
                  <XAxis dataKey="period" stroke="#6b7280" fontSize={10} />
                  <YAxis stroke="#6b7280" fontSize={10} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Line type="monotone" dataKey="total_leads" stroke={CHART_COLORS.total} strokeWidth={2} name="Total" dot={false} />
                  <Line type="monotone" dataKey="contacted" stroke={CHART_COLORS.contacted} strokeWidth={2} name="Contacted" dot={false} />
                  <Line type="monotone" dataKey="vob_verified" stroke={CHART_COLORS.vob} strokeWidth={2} name="VOB" dot={false} />
                  <Line type="monotone" dataKey="admitted" stroke={CHART_COLORS.admitted} strokeWidth={2} name="Admitted" dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </GlassCard>
          )}
        </div>
      )}

      {/* ── Geographic Tab ───────────────────────────────────────── */}
      {activeTab === 'geographic' && (
        <div className="px-6 py-4 space-y-4">
          {leadGeo && leadGeo.states.length > 0 ? (
            <>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <StatCard label="States" value={leadGeo.total_states} icon={MapPin} accent="purple" subtext="with leads" />
                <StatCard label="Total Leads" value={formatNumber(leadGeo.total_leads_with_state)} icon={TrendingUp} accent="cyan" subtext="with state data" />
                <StatCard label="Top State" value={leadGeo.states[0]?.state || '—'} icon={Shield} accent="emerald" subtext={`${formatNumber(leadGeo.states[0]?.total_leads || 0)} leads`} />
              </div>

              <GlassCard title="Lead Metrics by State" subtitle="Volume, VOB, and admission rates by location" icon={MapPin} accent="purple">
                <div className="overflow-x-auto -mx-5">
                  <table className="w-full min-w-[600px]">
                    <thead>
                      <tr className="border-b border-navy-700/30">
                        <th className="px-5 py-2.5 text-left text-[10px] font-bold text-gray-400 uppercase tracking-wider">State</th>
                        <th className="px-4 py-2.5 text-right text-[10px] font-bold text-gray-400 uppercase tracking-wider">Leads</th>
                        <th className="px-4 py-2.5 text-right text-[10px] font-bold text-gray-400 uppercase tracking-wider">VOB</th>
                        <th className="px-4 py-2.5 text-center text-[10px] font-bold text-gray-400 uppercase tracking-wider">VOB Rate</th>
                        <th className="px-4 py-2.5 text-right text-[10px] font-bold text-gray-400 uppercase tracking-wider">Admitted</th>
                        <th className="px-4 py-2.5 text-center text-[10px] font-bold text-gray-400 uppercase tracking-wider">Admit Rate</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-navy-700/20">
                      {leadGeo.states.slice(0, 25).map((st) => (
                        <tr key={st.state} className="hover:bg-navy-700/20 transition-colors">
                          <td className="px-5 py-2.5 text-xs font-medium text-white">{st.state_name} ({st.state})</td>
                          <td className="px-4 py-2.5 text-xs text-right text-gray-300">{formatNumber(st.total_leads)}</td>
                          <td className="px-4 py-2.5 text-xs text-right text-gray-300">{formatNumber(st.vob_count)}</td>
                          <td className="px-4 py-2.5 text-center">
                            <span className={`text-[10px] px-2 py-0.5 rounded-md border font-medium ${
                              st.vob_rate >= 0.3 ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                                : st.vob_rate >= 0.15 ? 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                                : 'bg-gray-500/15 text-gray-400 border-gray-500/30'
                            }`}>{formatPercent(st.vob_rate)}</span>
                          </td>
                          <td className="px-4 py-2.5 text-xs text-right text-gray-300">{formatNumber(st.admitted_count)}</td>
                          <td className="px-4 py-2.5 text-center">
                            <span className={`text-[10px] px-2 py-0.5 rounded-md border font-medium ${
                              st.admission_rate >= 0.3 ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                                : st.admission_rate >= 0.15 ? 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                                : 'bg-gray-500/15 text-gray-400 border-gray-500/30'
                            }`}>{formatPercent(st.admission_rate)}</span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </GlassCard>
            </>
          ) : (
            <div className="flex flex-col items-center gap-2 py-16">
              <Globe className="w-10 h-10 text-gray-600" />
              <p className="text-sm text-gray-400">No geographic data available</p>
              <p className="text-[10px] text-gray-500">Leads need a state value to appear here</p>
            </div>
          )}
        </div>
      )}

      {/* bottom spacer */}
      <div className="pb-6" />
    </CRMLayout>
  )
}
