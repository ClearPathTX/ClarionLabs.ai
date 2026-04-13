import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { List, Clock, MapPin, Calendar, BarChart3, Globe, Building, CheckCircle, XCircle, TrendingUp, Phone, Zap, Lightbulb, AlertTriangle, ListTodo, UserX, ArrowRight } from 'lucide-react'
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend, LineChart, Line } from 'recharts'
import { Button } from '../components/ui/Button'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
import { ProfileButton } from '../components/ProfileButton'
import { crmApi } from '../services/crmApi'
import {
  formatNumber,
  formatPercent,
  formatDuration,
} from '../lib/utils'
import type { CallAnalytics, GeographicAnalytics, TaskStats, CRMTask } from '../services/crmApi'

export const CRMDashboard = () => {
  const navigate = useNavigate()
  const crmBase = localStorage.getItem('is_saas_user') === 'true' ? '/saas/crm' : '/crm'
  const [callAnalytics, setCallAnalytics] = useState<CallAnalytics | null>(null)
  const [geoAnalytics, setGeoAnalytics] = useState<GeographicAnalytics | null>(null)
  const [ctmMetrics, setCtmMetrics] = useState<any>(null)
  const [activeTab, setActiveTab] = useState<'call-analytics' | 'geographic'>('call-analytics')
  const [dateRange, setDateRange] = useState<number>(30)
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Actionable dashboard widgets
  const [taskStats, setTaskStats] = useState<TaskStats | null>(null)
  const [overdueTasks, setOverdueTasks] = useState<CRMTask[]>([])
  const [overview, setOverview] = useState<any>(null)

  useEffect(() => {
    loadDashboardData()
  }, [dateRange])

  const loadDashboardData = async () => {
    setIsLoading(true)
    setError(null)

    try {
      const dateTo = new Date().toISOString().split('T')[0]
      const dateFrom = new Date(Date.now() - dateRange * 24 * 60 * 60 * 1000).toISOString().split('T')[0]

      const [callAnalyticsData, geoAnalyticsData] = await Promise.all([
        crmApi.getCallAnalytics(dateFrom, dateTo),
        crmApi.getGeographicAnalytics(dateFrom, dateTo)
      ])

      setCallAnalytics(callAnalyticsData)
      setGeoAnalytics(geoAnalyticsData)
    } catch (err) {
      console.error('Error loading dashboard data:', err)
      setError('Failed to load dashboard data')
    } finally {
      setIsLoading(false)
    }

    // Load CTM metrics separately (non-blocking)
    loadCtmMetrics()

    // Load actionable widgets (non-blocking)
    loadActionableWidgets()
  }

  const loadActionableWidgets = async () => {
    try {
      const [stats, myTasks, overviewData] = await Promise.allSettled([
        crmApi.getTaskStats(),
        crmApi.getMyTasks({ overdueOnly: true, pageSize: 5 }),
        crmApi.getAnalytics(),
      ])

      if (stats.status === 'fulfilled') setTaskStats(stats.value)
      if (myTasks.status === 'fulfilled') setOverdueTasks(myTasks.value.tasks)
      if (overviewData.status === 'fulfilled') setOverview(overviewData.value)
    } catch {
      // Non-critical — don't show error
    }
  }

  const loadCtmMetrics = async () => {
    try {
      const ctmData = await crmApi.getCtmFirstCallMetrics(7)
      setCtmMetrics(ctmData)
    } catch (err) {
      console.error('Error loading CTM metrics:', err)
      // Don't set error state - this is optional data
    }
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-950 via-navy-900 to-navy-950">
      {/* Header */}
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-50 relative shadow-lg shadow-cyan-500/5">
        <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/30 to-transparent"></div>

        <div className="max-w-7xl mx-auto">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-4">
              <div
                className="relative group cursor-pointer"
                onClick={() => navigate('/home')}
              >
                <div className="absolute -inset-1 bg-gradient-to-r from-cyan-500 to-blue-600 rounded-xl opacity-30 group-hover:opacity-50 blur transition duration-300"></div>
                <img src="/clearpath-logo.png" alt="ClarionLabs.AI Logo" className="relative h-11 w-11 object-contain" />
              </div>
              <div className="flex flex-col">
                <h1 className="text-2xl font-bold bg-gradient-to-r from-white via-cyan-100 to-blue-100 bg-clip-text text-transparent">
                  CRM Dashboard & Analytics
                </h1>
                <p className="text-xs text-cyan-500/70 font-medium">Lead performance insights</p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Button
                variant="tertiary"
                size="sm"
                onClick={() => navigate(crmBase)}
              >
                <List className="w-4 h-4 mr-2" />
                Back to Leads
              </Button>
              <ProfileButton />
            </div>
          </div>

          {/* Date Range Filter */}
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-lg bg-cyan-500/20 border border-cyan-500/30">
              <Calendar className="w-4 h-4 text-cyan-400" />
            </div>
            <Select value={dateRange.toString()} onValueChange={(val) => setDateRange(Number(val))} disabled={isLoading}>
              <SelectTrigger className="px-4 py-2.5 bg-navy-900/50 border-2 border-navy-500/40 text-white rounded-xl focus:border-cyan-500/50 focus:outline-none focus:ring-2 focus:ring-cyan-500/20 transition-all">
                <SelectValue placeholder="Last 30 days" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="7">Last 7 days</SelectItem>
                <SelectItem value="30">Last 30 days</SelectItem>
                <SelectItem value="90">Last 90 days</SelectItem>
                <SelectItem value="365">Last 365 days</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>

        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent"></div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-6 py-6">

        {/* Actionable Widgets Row */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
          {/* My Tasks Today */}
          <div className="rounded-xl border border-amber-500/30 bg-gradient-to-br from-amber-500/10 to-orange-500/5 p-4">
            <div className="flex items-center gap-2 mb-2">
              <ListTodo className="w-4 h-4 text-amber-400" />
              <span className="text-xs font-medium text-amber-400/80 uppercase tracking-wider">My Tasks</span>
            </div>
            <p className="text-3xl font-bold text-white">{taskStats?.due_today ?? '—'}</p>
            <p className="text-xs text-gray-500 mt-1">due today &middot; {taskStats?.total_open ?? 0} open total</p>
          </div>

          {/* Overdue Tasks */}
          <div className={`rounded-xl border p-4 ${
            (taskStats?.overdue ?? 0) > 0
              ? 'border-red-500/40 bg-gradient-to-br from-red-500/10 to-rose-500/5'
              : 'border-green-500/30 bg-gradient-to-br from-green-500/10 to-emerald-500/5'
          }`}>
            <div className="flex items-center gap-2 mb-2">
              <AlertTriangle className={`w-4 h-4 ${(taskStats?.overdue ?? 0) > 0 ? 'text-red-400' : 'text-green-400'}`} />
              <span className={`text-xs font-medium uppercase tracking-wider ${(taskStats?.overdue ?? 0) > 0 ? 'text-red-400/80' : 'text-green-400/80'}`}>Overdue</span>
            </div>
            <p className={`text-3xl font-bold ${(taskStats?.overdue ?? 0) > 0 ? 'text-red-400' : 'text-green-400'}`}>
              {taskStats?.overdue ?? '—'}
            </p>
            <p className="text-xs text-gray-500 mt-1">{taskStats?.due_this_week ?? 0} due this week</p>
          </div>

          {/* Pipeline Summary */}
          <div className="rounded-xl border border-cyan-500/30 bg-gradient-to-br from-cyan-500/10 to-blue-500/5 p-4">
            <div className="flex items-center gap-2 mb-2">
              <TrendingUp className="w-4 h-4 text-cyan-400" />
              <span className="text-xs font-medium text-cyan-400/80 uppercase tracking-wider">Pipeline</span>
            </div>
            <p className="text-3xl font-bold text-white">{overview?.total_leads ?? '—'}</p>
            <p className="text-xs text-gray-500 mt-1">
              {overview?.vob_verified_count ?? 0} VOB &middot; {overview?.admitted_count ?? 0} admitted
            </p>
          </div>

          {/* Conversion Rate */}
          <div className="rounded-xl border border-purple-500/30 bg-gradient-to-br from-purple-500/10 to-indigo-500/5 p-4">
            <div className="flex items-center gap-2 mb-2">
              <CheckCircle className="w-4 h-4 text-purple-400" />
              <span className="text-xs font-medium text-purple-400/80 uppercase tracking-wider">Admit Rate</span>
            </div>
            <p className="text-3xl font-bold text-white">
              {overview?.admission_rate != null ? `${(overview.admission_rate * 100).toFixed(1)}%` : '—'}
            </p>
            <p className="text-xs text-gray-500 mt-1">
              VOB rate: {overview?.vob_rate != null ? `${(overview.vob_rate * 100).toFixed(1)}%` : '—'}
            </p>
          </div>
        </div>

        {/* Overdue Tasks List (if any) */}
        {overdueTasks.length > 0 && (
          <div className="mb-6 rounded-xl border border-red-500/30 bg-red-500/5 p-4">
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-sm font-semibold text-red-400 flex items-center gap-2">
                <AlertTriangle className="w-4 h-4" />
                Overdue Tasks
              </h3>
              <button
                onClick={() => navigate(crmBase)}
                className="text-xs text-gray-400 hover:text-white flex items-center gap-1"
              >
                View all <ArrowRight className="w-3 h-3" />
              </button>
            </div>
            <div className="space-y-2">
              {overdueTasks.map((task) => (
                <div key={task.id} className="flex items-center justify-between p-2 rounded-lg bg-gray-800/50 border border-gray-700/30">
                  <div className="flex-1 min-w-0">
                    <span className="text-sm text-white">{task.task_text}</span>
                    {task.lead_name && (
                      <span className="ml-2 text-xs text-gray-500">
                        &middot; {task.lead_name}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-2 ml-3">
                    {task.due_date && (
                      <span className="text-xs text-red-400">
                        {new Date(task.due_date + 'T00:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}
                      </span>
                    )}
                    {task.lead_id && (
                      <button
                        onClick={() => navigate(`${crmBase}/leads/${task.lead_id}`)}
                        className="text-xs text-cyan-400 hover:text-cyan-300"
                      >
                        Open
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* CTM First-Call Metrics Section */}
        {ctmMetrics && (
          <div className="mb-6 rounded-2xl border-2 border-emerald-500/30 bg-gradient-to-br from-emerald-500/10 via-teal-500/5 to-navy-900/80 shadow-lg shadow-emerald-500/10 overflow-hidden">
            <div className="px-6 py-4 border-b border-emerald-500/20 bg-gradient-to-r from-emerald-500/10 to-teal-500/10">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="p-2 rounded-lg bg-emerald-500/20 border border-emerald-500/30">
                    <CheckCircle className="w-5 h-5 text-emerald-400" />
                  </div>
                  <div>
                    <h3 className="text-lg font-semibold text-white flex items-center gap-2"><Phone className="w-4 h-4 text-emerald-400" /> Actual First-Call Response Time</h3>
                    <p className="text-emerald-400/70 text-sm">Accurate data from CTM API</p>
                  </div>
                </div>
              </div>
            </div>

            <div className="p-6">
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
                {/* Average Response */}
                <div className="rounded-xl bg-gradient-to-br from-emerald-500/20 to-teal-500/10 border border-emerald-500/30 p-4">
                  <p className="text-emerald-400/70 text-sm font-medium mb-2">Average Response</p>
                  <p className="text-3xl font-bold text-emerald-300">
                    {ctmMetrics.avg_response_hours ? ctmMetrics.avg_response_hours.toFixed(1) : '—'}h
                  </p>
                  <p className="text-emerald-400/50 text-xs mt-1">
                    {ctmMetrics.avg_response_hours ? (ctmMetrics.avg_response_hours / 24).toFixed(2) : '—'} days
                  </p>
                </div>

                {/* Median Response */}
                <div className="rounded-xl bg-gradient-to-br from-emerald-500/20 to-teal-500/10 border border-emerald-500/30 p-4">
                  <p className="text-emerald-400/70 text-sm font-medium mb-2">Median Response</p>
                  <p className="text-3xl font-bold text-emerald-300">
                    {ctmMetrics.median_response_hours ? ctmMetrics.median_response_hours.toFixed(1) : '—'}h
                  </p>
                  <p className="text-emerald-400/50 text-xs mt-1">
                    {ctmMetrics.median_response_hours ? (ctmMetrics.median_response_hours / 24).toFixed(2) : '—'} days
                  </p>
                </div>

                {/* Min Response */}
                <div className="rounded-xl bg-gradient-to-br from-emerald-500/20 to-teal-500/10 border border-emerald-500/30 p-4">
                  <p className="text-emerald-400/70 text-sm font-medium mb-2">Fastest</p>
                  <p className="text-3xl font-bold text-emerald-300">
                    {ctmMetrics.min_response_hours ? ctmMetrics.min_response_hours.toFixed(1) : '—'}h
                  </p>
                  <p className="text-emerald-400/50 text-xs mt-1">Minimum time</p>
                </div>

                {/* Max Response */}
                <div className="rounded-xl bg-gradient-to-br from-emerald-500/20 to-teal-500/10 border border-emerald-500/30 p-4">
                  <p className="text-emerald-400/70 text-sm font-medium mb-2">Slowest</p>
                  <p className="text-3xl font-bold text-emerald-300">
                    {ctmMetrics.max_response_hours ? ctmMetrics.max_response_hours.toFixed(1) : '—'}h
                  </p>
                  <p className="text-emerald-400/50 text-xs mt-1">Maximum time</p>
                </div>
              </div>

              {/* Comparison with Database */}
              {ctmMetrics.comparison_with_database && ctmMetrics.comparison_with_database.database_avg_hours && (
                <div className="rounded-xl bg-gradient-to-br from-blue-500/10 to-cyan-500/10 border border-blue-500/30 p-4 mb-6">
                  <div className="flex items-start gap-4">
                    <div className="flex-1">
                      <p className="text-blue-400 font-medium mb-3 flex items-center gap-1.5"><BarChart3 className="w-4 h-4" /> Comparison: First Call vs Last Call</p>
                      <div className="grid grid-cols-2 gap-4">
                        <div>
                          <p className="text-blue-400/70 text-sm mb-1">Database (Last Call)</p>
                          <p className="text-2xl font-bold text-blue-300">
                            {ctmMetrics.comparison_with_database.database_avg_hours.toFixed(1)}h
                          </p>
                        </div>
                        <div>
                          <p className="text-emerald-400/70 text-sm mb-1 flex items-center gap-1"><CheckCircle className="w-3.5 h-3.5" /> CTM (First Call)</p>
                          <p className="text-2xl font-bold text-emerald-300">
                            {ctmMetrics.avg_response_hours.toFixed(1)}h
                          </p>
                        </div>
                      </div>
                    </div>
                    <div className="text-right">
                      <p className="text-lg font-bold text-cyan-300">
                        {ctmMetrics.comparison_with_database.improvement_pct ?
                          ctmMetrics.comparison_with_database.improvement_pct.toFixed(0) : '—'}%
                      </p>
                      <p className="text-cyan-400/70 text-sm flex items-center gap-1">faster <Zap className="w-3.5 h-3.5" /></p>
                    </div>
                  </div>
                  <p className="text-blue-400/60 text-xs mt-3">
                    <span className="flex items-center gap-1"><Lightbulb className="w-3.5 h-3.5" /> {ctmMetrics.comparison_with_database.note}</span>
                  </p>
                </div>
              )}

              {/* Match Stats */}
              <div className="flex items-center justify-between text-sm">
                <div>
                  <p className="text-gray-400">
                    Matched <span className="font-bold text-emerald-400">{ctmMetrics.matched_to_ctm}</span> of <span className="font-bold text-gray-300">{ctmMetrics.total_leads_analyzed}</span> leads ({ctmMetrics.match_percentage.toFixed(1)}%)
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <div className="h-2 bg-navy-700 rounded-full w-32 overflow-hidden">
                    <div
                      className="h-full bg-gradient-to-r from-emerald-500 to-teal-500"
                      style={{ width: `${Math.min(ctmMetrics.match_percentage * 10, 100)}%` }}
                    ></div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Modern Tabs */}
        <div className="rounded-2xl border-2 border-navy-500/40 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 p-2 mb-6 shadow-lg">
          <div className="flex gap-2">
            <button
              onClick={() => setActiveTab('call-analytics')}
              className={`flex-1 flex items-center justify-center gap-2 px-6 py-3 rounded-xl text-sm font-semibold transition-all ${
                activeTab === 'call-analytics'
                  ? 'bg-gradient-to-r from-blue-500/30 to-cyan-500/30 text-cyan-300 border-2 border-cyan-500/40 shadow-lg shadow-cyan-500/10'
                  : 'text-gray-400 hover:text-white hover:bg-navy-700/50 border-2 border-transparent'
              }`}
            >
              <BarChart3 className="w-5 h-5" />
              Call Analytics
            </button>
            <button
              onClick={() => setActiveTab('geographic')}
              className={`flex-1 flex items-center justify-center gap-2 px-6 py-3 rounded-xl text-sm font-semibold transition-all ${
                activeTab === 'geographic'
                  ? 'bg-gradient-to-r from-purple-500/30 to-pink-500/30 text-purple-300 border-2 border-purple-500/40 shadow-lg shadow-purple-500/10'
                  : 'text-gray-400 hover:text-white hover:bg-navy-700/50 border-2 border-transparent'
              }`}
            >
              <Globe className="w-5 h-5" />
              Geographic Analytics
            </button>
          </div>
        </div>

        {/* Error State */}
        {error && (
          <div className="mb-6 rounded-2xl border-2 border-red-500/40 bg-gradient-to-br from-red-500/20 via-red-500/10 to-navy-900/80 p-6 shadow-lg shadow-red-500/10">
            <div className="flex items-center gap-3">
              <div className="p-2 rounded-lg bg-red-500/20 border border-red-500/30">
                <XCircle className="w-5 h-5 text-red-400" />
              </div>
              <div>
                <p className="text-red-400 font-medium">Error loading data</p>
                <p className="text-red-400/70 text-sm">{error}</p>
              </div>
            </div>
          </div>
        )}

        {/* Loading State */}
        {isLoading && !callAnalytics && !geoAnalytics && (
          <div className="mb-6 rounded-2xl border-2 border-cyan-500/30 bg-gradient-to-br from-cyan-500/10 via-blue-500/5 to-navy-900/80 p-12 shadow-lg shadow-cyan-500/10">
            <div className="text-center">
              <div className="relative inline-block mb-4">
                <div className="w-12 h-12 rounded-full border-4 border-cyan-500/30 border-t-cyan-400 animate-spin"></div>
                <div className="absolute inset-0 w-12 h-12 rounded-full border-4 border-transparent border-b-blue-500/50 animate-spin" style={{ animationDirection: 'reverse', animationDuration: '1.5s' }}></div>
              </div>
              <p className="text-cyan-300 font-medium">Loading dashboard data...</p>
              <p className="text-cyan-400/50 text-sm mt-1">Analyzing your performance metrics</p>
            </div>
          </div>
        )}

        {/* Call Analytics Tab */}
        {activeTab === 'call-analytics' && (
          <>
            {callAnalytics && (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-6">
                {/* Chart 1: Average Call Duration by Campaign */}
                <div className="rounded-2xl border-2 border-cyan-500/30 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 shadow-lg shadow-cyan-500/10 overflow-hidden">
                  <div className="px-6 py-4 border-b border-navy-500/30 bg-gradient-to-r from-cyan-500/10 to-blue-500/10">
                    <div className="flex items-center gap-3">
                      <div className="p-2 rounded-lg bg-cyan-500/20 border border-cyan-500/30">
                        <Clock className="w-4 h-4 text-cyan-400" />
                      </div>
                      <h3 className="text-lg font-semibold text-white">Average Call Duration by Campaign</h3>
                    </div>
                  </div>
                  <div className="p-6">
                    {callAnalytics.duration_by_campaign.length > 0 ? (
                      <ResponsiveContainer width="100%" height={300}>
                        <BarChart data={callAnalytics.duration_by_campaign}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" />
                          <XAxis
                            dataKey="campaign_name"
                            stroke="#9ca3af"
                            angle={-45}
                            textAnchor="end"
                            height={100}
                          />
                          <YAxis
                            stroke="#9ca3af"
                            tickFormatter={(value) => `${Math.floor(value / 60)}m`}
                          />
                          <Tooltip
                            contentStyle={{
                              backgroundColor: '#1a2332',
                              border: '1px solid #06b6d4',
                              borderRadius: '12px'
                            }}
                            formatter={(value: number) => [formatDuration(value), 'Avg Duration']}
                          />
                          <Legend />
                          <Bar dataKey="avg_duration_seconds" fill="#06b6d4" name="Avg Duration" radius={[4, 4, 0, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                    ) : (
                      <div className="text-center py-12">
                        <div className="inline-flex items-center justify-center w-12 h-12 rounded-xl bg-navy-700/50 border border-navy-500/30 mb-3">
                          <Clock className="w-6 h-6 text-gray-500" />
                        </div>
                        <p className="text-gray-400">No call duration data available</p>
                      </div>
                    )}
                  </div>
                </div>

                {/* Chart 2: Call Answer Rate by Hour */}
                <div className="rounded-2xl border-2 border-blue-500/30 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 shadow-lg shadow-blue-500/10 overflow-hidden">
                  <div className="px-6 py-4 border-b border-navy-500/30 bg-gradient-to-r from-blue-500/10 to-indigo-500/10">
                    <div className="flex items-center gap-3">
                      <div className="p-2 rounded-lg bg-blue-500/20 border border-blue-500/30">
                        <TrendingUp className="w-4 h-4 text-blue-400" />
                      </div>
                      <h3 className="text-lg font-semibold text-white">Call Answer Rate by Hour</h3>
                    </div>
                  </div>
                  <div className="p-6">
                    {callAnalytics.answer_rate_by_hour.length > 0 ? (
                      <ResponsiveContainer width="100%" height={300}>
                        <LineChart data={callAnalytics.answer_rate_by_hour}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" />
                          <XAxis
                            dataKey="hour"
                            stroke="#9ca3af"
                            tickFormatter={(value) => `${value}:00`}
                          />
                          <YAxis
                            stroke="#9ca3af"
                            tickFormatter={(value) => `${(value * 100).toFixed(0)}%`}
                          />
                          <Tooltip
                            contentStyle={{
                              backgroundColor: '#1a2332',
                              border: '1px solid #3b82f6',
                              borderRadius: '12px'
                            }}
                            formatter={(value: number) => [formatPercent(value), 'Answer Rate']}
                          />
                          <Legend />
                          <Line
                            type="monotone"
                            dataKey="answer_rate"
                            stroke="#3b82f6"
                            strokeWidth={3}
                            name="Answer Rate"
                            dot={{ fill: '#3b82f6', strokeWidth: 2 }}
                          />
                        </LineChart>
                      </ResponsiveContainer>
                    ) : (
                      <div className="text-center py-12">
                        <div className="inline-flex items-center justify-center w-12 h-12 rounded-xl bg-navy-700/50 border border-navy-500/30 mb-3">
                          <TrendingUp className="w-6 h-6 text-gray-500" />
                        </div>
                        <p className="text-gray-400">No answer rate data available</p>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            )}

            {/* Chart 3: Call Duration vs Admission Rate - Full Width */}
            {callAnalytics && callAnalytics.duration_admission_correlation.length > 0 && (
              <div className="rounded-2xl border-2 border-green-500/30 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 shadow-lg shadow-green-500/10 overflow-hidden mb-6">
                <div className="px-6 py-4 border-b border-navy-500/30 bg-gradient-to-r from-green-500/10 to-emerald-500/10">
                  <div className="flex items-center gap-3">
                    <div className="p-2 rounded-lg bg-green-500/20 border border-green-500/30">
                      <CheckCircle className="w-4 h-4 text-green-400" />
                    </div>
                    <h3 className="text-lg font-semibold text-white">Call Duration vs Admission Rate</h3>
                  </div>
                </div>
                <div className="p-6">
                  <ResponsiveContainer width="100%" height={300}>
                    <BarChart data={callAnalytics.duration_admission_correlation}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" />
                      <XAxis dataKey="duration_bucket" stroke="#9ca3af" />
                      <YAxis
                        stroke="#9ca3af"
                        tickFormatter={(value) => `${(value * 100).toFixed(0)}%`}
                      />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#1a2332',
                          border: '1px solid #22c55e',
                          borderRadius: '12px'
                        }}
                        formatter={(value: number) => [formatPercent(value), 'Admission Rate']}
                      />
                      <Legend />
                      <Bar dataKey="admission_rate" fill="#22c55e" name="Admission Rate" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}

            {/* Empty State */}
            {!isLoading && !callAnalytics && (
              <div className="rounded-2xl border-2 border-navy-500/40 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 p-12 shadow-lg">
                <div className="text-center">
                  <div className="inline-flex items-center justify-center w-16 h-16 rounded-2xl bg-gradient-to-br from-cyan-500/20 to-blue-500/20 border-2 border-cyan-500/30 mb-4">
                    <BarChart3 className="w-8 h-8 text-cyan-400" />
                  </div>
                  <p className="text-white text-lg font-medium mb-1">No call analytics data available</p>
                  <p className="text-gray-400 text-sm">Try selecting a different date range</p>
                </div>
              </div>
            )}
          </>
        )}

        {/* Geographic Analytics Tab */}
        {activeTab === 'geographic' && (
          <>
            {geoAnalytics && (
              <>
                {/* Summary Cards */}
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-6">
                  {/* States Card */}
                  <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-purple-500/20 via-violet-500/10 to-navy-800/50 border-purple-500/30 shadow-lg shadow-purple-500/10 hover:border-purple-400/50 hover:shadow-purple-500/20">
                    <div className="flex items-center gap-3 mb-3">
                      <div className="p-2.5 rounded-xl bg-purple-500/20 border border-purple-500/30">
                        <MapPin className="w-5 h-5 text-purple-400" />
                      </div>
                      <span className="text-sm font-medium text-purple-300/80">States with Calls</span>
                    </div>
                    <div className="text-3xl font-bold text-white mb-1">{geoAnalytics.total_states}</div>
                    <p className="text-xs text-purple-400/60">Geographic reach</p>
                  </div>

                  {/* Cities Card */}
                  <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-cyan-500/20 via-blue-500/10 to-navy-800/50 border-cyan-500/30 shadow-lg shadow-cyan-500/10 hover:border-cyan-400/50 hover:shadow-cyan-500/20">
                    <div className="flex items-center gap-3 mb-3">
                      <div className="p-2.5 rounded-xl bg-cyan-500/20 border border-cyan-500/30">
                        <Building className="w-5 h-5 text-cyan-400" />
                      </div>
                      <span className="text-sm font-medium text-cyan-300/80">Cities with Calls</span>
                    </div>
                    <div className="text-3xl font-bold text-cyan-400 mb-1">{geoAnalytics.total_cities}</div>
                    <p className="text-xs text-cyan-400/60">Total cities</p>
                  </div>

                  {/* Top State Card */}
                  <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-green-500/20 via-emerald-500/10 to-navy-800/50 border-green-500/30 shadow-lg shadow-green-500/10 hover:border-green-400/50 hover:shadow-green-500/20">
                    <div className="flex items-center gap-3 mb-3">
                      <div className="p-2.5 rounded-xl bg-green-500/20 border border-green-500/30">
                        <TrendingUp className="w-5 h-5 text-green-400" />
                      </div>
                      <span className="text-sm font-medium text-green-300/80">Top State</span>
                    </div>
                    <div className="text-3xl font-bold text-green-400 mb-1">
                      {geoAnalytics.states[0]?.state || 'N/A'}
                    </div>
                    <p className="text-xs text-green-400/60">
                      {formatNumber(geoAnalytics.states[0]?.total_calls || 0)} calls
                    </p>
                  </div>
                </div>

                {/* States Table */}
                <div className="rounded-2xl border-2 border-purple-500/30 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 shadow-lg shadow-purple-500/10 overflow-hidden mb-6">
                  <div className="px-6 py-4 border-b border-navy-500/30 bg-gradient-to-r from-purple-500/10 to-pink-500/10">
                    <div className="flex items-center gap-3">
                      <div className="p-2 rounded-lg bg-purple-500/20 border border-purple-500/30">
                        <MapPin className="w-4 h-4 text-purple-400" />
                      </div>
                      <h3 className="text-lg font-semibold text-white">Call & Lead Metrics by State</h3>
                    </div>
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full">
                      <thead className="bg-gradient-to-r from-navy-800/80 to-navy-700/80 border-b border-navy-500/40">
                        <tr>
                          <th className="px-6 py-4 text-left text-xs font-bold text-purple-400 uppercase tracking-wider">State</th>
                          <th className="px-6 py-4 text-right text-xs font-bold text-purple-400 uppercase tracking-wider">Total Calls</th>
                          <th className="px-6 py-4 text-right text-xs font-bold text-purple-400 uppercase tracking-wider">Answered</th>
                          <th className="px-6 py-4 text-center text-xs font-bold text-purple-400 uppercase tracking-wider">Answer Rate</th>
                          <th className="px-6 py-4 text-right text-xs font-bold text-purple-400 uppercase tracking-wider">Avg Duration</th>
                          <th className="px-6 py-4 text-right text-xs font-bold text-purple-400 uppercase tracking-wider">Total Leads</th>
                          <th className="px-6 py-4 text-right text-xs font-bold text-purple-400 uppercase tracking-wider">Admitted</th>
                          <th className="px-6 py-4 text-center text-xs font-bold text-purple-400 uppercase tracking-wider">Admission Rate</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-navy-500/20">
                        {geoAnalytics.states.slice(0, 20).map((state, index) => (
                          <tr
                            key={state.state}
                            className={`
                              transition-all duration-200
                              ${index % 2 === 0 ? 'bg-navy-800/30' : 'bg-navy-800/10'}
                              hover:bg-gradient-to-r hover:from-purple-500/10 hover:to-pink-500/10
                              border-l-4 border-transparent hover:border-purple-500/70
                            `}
                          >
                            <td className="px-6 py-4 text-sm font-semibold text-white">
                              {state.state_name} ({state.state})
                            </td>
                            <td className="px-6 py-4 text-sm text-right text-gray-300">
                              {formatNumber(state.total_calls)}
                            </td>
                            <td className="px-6 py-4 text-sm text-right text-gray-300">
                              {formatNumber(state.answered_calls)}
                            </td>
                            <td className="px-6 py-4 text-center">
                              <span className={`inline-flex items-center px-2.5 py-1 rounded-lg text-xs font-medium border ${
                                state.answer_rate >= 0.5
                                  ? 'bg-green-500/20 text-green-300 border-green-500/30'
                                  : state.answer_rate >= 0.3
                                  ? 'bg-amber-500/20 text-amber-300 border-amber-500/30'
                                  : 'bg-gray-500/20 text-gray-300 border-gray-500/30'
                              }`}>
                                {formatPercent(state.answer_rate)}
                              </span>
                            </td>
                            <td className="px-6 py-4 text-sm text-right text-gray-300">
                              {formatDuration(state.avg_duration_seconds)}
                            </td>
                            <td className="px-6 py-4 text-sm text-right text-gray-300">
                              {formatNumber(state.total_leads)}
                            </td>
                            <td className="px-6 py-4 text-sm text-right text-gray-300">
                              {formatNumber(state.admitted_count)}
                            </td>
                            <td className="px-6 py-4 text-center">
                              <span className={`inline-flex items-center px-2.5 py-1 rounded-lg text-xs font-medium border ${
                                state.admission_rate >= 0.3
                                  ? 'bg-green-500/20 text-green-300 border-green-500/30'
                                  : state.admission_rate >= 0.15
                                  ? 'bg-amber-500/20 text-amber-300 border-amber-500/30'
                                  : 'bg-gray-500/20 text-gray-300 border-gray-500/30'
                              }`}>
                                {formatPercent(state.admission_rate)}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>

                {/* Top Cities Table */}
                {geoAnalytics.top_cities.length > 0 && (
                  <div className="rounded-2xl border-2 border-cyan-500/30 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 shadow-lg shadow-cyan-500/10 overflow-hidden">
                    <div className="px-6 py-4 border-b border-navy-500/30 bg-gradient-to-r from-cyan-500/10 to-blue-500/10">
                      <div className="flex items-center gap-3">
                        <div className="p-2 rounded-lg bg-cyan-500/20 border border-cyan-500/30">
                          <Building className="w-4 h-4 text-cyan-400" />
                        </div>
                        <h3 className="text-lg font-semibold text-white">Top 20 Cities by Call Volume</h3>
                      </div>
                    </div>
                    <div className="overflow-x-auto">
                      <table className="w-full">
                        <thead className="bg-gradient-to-r from-navy-800/80 to-navy-700/80 border-b border-navy-500/40">
                          <tr>
                            <th className="px-6 py-4 text-left text-xs font-bold text-cyan-400 uppercase tracking-wider">City</th>
                            <th className="px-6 py-4 text-left text-xs font-bold text-cyan-400 uppercase tracking-wider">State</th>
                            <th className="px-6 py-4 text-right text-xs font-bold text-cyan-400 uppercase tracking-wider">Total Calls</th>
                            <th className="px-6 py-4 text-right text-xs font-bold text-cyan-400 uppercase tracking-wider">Answered</th>
                            <th className="px-6 py-4 text-right text-xs font-bold text-cyan-400 uppercase tracking-wider">Avg Duration</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-navy-500/20">
                          {geoAnalytics.top_cities.map((city, index) => (
                            <tr
                              key={`${city.state}-${city.city}`}
                              className={`
                                transition-all duration-200
                                ${index % 2 === 0 ? 'bg-navy-800/30' : 'bg-navy-800/10'}
                                hover:bg-gradient-to-r hover:from-cyan-500/10 hover:to-blue-500/10
                                border-l-4 border-transparent hover:border-cyan-500/70
                              `}
                            >
                              <td className="px-6 py-4 text-sm font-semibold text-white">
                                {city.city}
                              </td>
                              <td className="px-6 py-4 text-sm text-gray-300">
                                {city.state}
                              </td>
                              <td className="px-6 py-4 text-sm text-right text-gray-300">
                                {formatNumber(city.total_calls)}
                              </td>
                              <td className="px-6 py-4 text-sm text-right text-gray-300">
                                {formatNumber(city.answered_calls)}
                              </td>
                              <td className="px-6 py-4 text-sm text-right text-gray-300">
                                {formatDuration(city.avg_duration_seconds)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </>
            )}

            {/* Empty State */}
            {!isLoading && !geoAnalytics && (
              <div className="rounded-2xl border-2 border-navy-500/40 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 p-12 shadow-lg">
                <div className="text-center">
                  <div className="inline-flex items-center justify-center w-16 h-16 rounded-2xl bg-gradient-to-br from-purple-500/20 to-pink-500/20 border-2 border-purple-500/30 mb-4">
                    <Globe className="w-8 h-8 text-purple-400" />
                  </div>
                  <p className="text-white text-lg font-medium mb-1">No geographic data available</p>
                  <p className="text-gray-400 text-sm">Try selecting a different date range</p>
                </div>
              </div>
            )}
          </>
        )}
      </main>
    </div>
  )
}
