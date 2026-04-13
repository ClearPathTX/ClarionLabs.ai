import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  AlertCircle,
  TrendingDown,
  TrendingUp,
  BarChart3,
  Calendar,
  RefreshCw,
} from 'lucide-react'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Legend,
  LineChart,
  Line,
} from 'recharts'
import { Button } from '../components/ui/Button'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
import { ProfileButton } from '../components/ProfileButton'
import { formatPercent, formatNumber } from '../lib/utils'

// Types
interface Barrier {
  pattern: string
  count: number
  admitted: number
  admission_rate: number
  severity: 'CRITICAL' | 'HIGH' | 'MEDIUM'
}

interface TrendData {
  pattern: string
  current_rate: number
  previous_rate: number
  delta: number
  delta_pct: number
}

interface Trends {
  improving: TrendData[]
  worsening: TrendData[]
  new: Array<{pattern: string; current_rate: number; count?: number}>
  resolved: Array<{pattern: string; previous_rate: number}>
}

interface TimeSeriesPoint {
  date: string
  total_notes: number
  total_admitted: number
  admission_rate: number
  barriers: Barrier[]
}

interface TimeSeriesData {
  interval: 'week' | 'month'
  timeseries: TimeSeriesPoint[]
  summary: {
    total_periods: number
    date_range: {start: string | null; end: string | null}
  }
}

interface CallNotesAnalytics {
  total_notes: number
  total_admitted: number
  overall_admission_rate: number
  barriers: Barrier[]
  patterns: Record<string, number>
  trends?: Trends
}

interface BarrierChartData {
  name: string
  admission_rate: number
  count: number
}

export const CallNotesAnalytics = () => {
  const navigate = useNavigate()
  const crmBase = localStorage.getItem('is_saas_user') === 'true' ? '/saas/crm' : '/crm'
  const [analytics, setAnalytics] = useState<CallNotesAnalytics | null>(null)
  const [timeseries, setTimeseries] = useState<TimeSeriesData | null>(null)
  const [activeTab, setActiveTab] = useState<'barriers' | 'patterns' | 'success' | 'trends'>('barriers')
  const [dateRange, setDateRange] = useState<number>(180)
  const [timeseriesInterval, setTimeseriesInterval] = useState<'week' | 'month'>('week')
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [lastUpdated, setLastUpdated] = useState<string>('')

  // Load analytics data with trends
  const loadAnalyticsData = async () => {
    setIsLoading(true)
    setError(null)

    try {
      // Fetch analytics WITH trend comparison
      const analyticsResponse = await fetch(`/api/crm/call-notes/analytics?days=${dateRange}&include_trends=true`)

      if (!analyticsResponse.ok) {
        throw new Error('Failed to load analytics data')
      }

      const analyticsData = await analyticsResponse.json()
      setAnalytics(analyticsData)

      // Fetch time-series data
      const timeseriesResponse = await fetch(
        `/api/crm/call-notes/timeseries?days=${dateRange}&interval=${timeseriesInterval}`
      )

      if (timeseriesResponse.ok) {
        const timeseriesData = await timeseriesResponse.json()
        setTimeseries(timeseriesData)
      }

      setLastUpdated(new Date().toLocaleTimeString())
    } catch (err) {
      console.error('Error loading analytics:', err)
      setError('Failed to load call notes analytics')

      // Fallback demo data for development
      setAnalytics(getDemoData())
      setTimeseries(getDemoTimeseries())
    } finally {
      setIsLoading(false)
    }
  }

  useEffect(() => {
    loadAnalyticsData()
  }, [dateRange, timeseriesInterval])

  const getSeverityColor = (severity: string) => {
    switch (severity) {
      case 'CRITICAL':
        return 'from-red-500/20 to-red-500/10 border-red-500/40'
      case 'HIGH':
        return 'from-orange-500/20 to-orange-500/10 border-orange-500/40'
      default:
        return 'from-yellow-500/20 to-yellow-500/10 border-yellow-500/40'
    }
  }

  const getSeverityBadgeColor = (severity: string) => {
    switch (severity) {
      case 'CRITICAL':
        return 'bg-red-500/20 text-red-300 border-red-500/30'
      case 'HIGH':
        return 'bg-orange-500/20 text-orange-300 border-orange-500/30'
      default:
        return 'bg-yellow-500/20 text-yellow-300 border-yellow-500/30'
    }
  }

  const getSeverityIcon = (severity: string) => {
    switch (severity) {
      case 'CRITICAL':
        return '🔴'
      case 'HIGH':
        return '🟠'
      default:
        return '🟡'
    }
  }

  if (isLoading) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-navy-950 via-navy-900 to-navy-950 flex items-center justify-center">
        <div className="text-center">
          <RefreshCw className="w-12 h-12 text-cyan-400 mx-auto mb-4 animate-spin" />
          <p className="text-cyan-400">Loading call notes analytics...</p>
        </div>
      </div>
    )
  }

  const barrierChartData: BarrierChartData[] =
    analytics?.barriers.map((b) => ({
      name: b.pattern.replace(/_/g, ' ').toUpperCase(),
      admission_rate: b.admission_rate,
      count: b.count,
    })) || []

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
                  Call Notes Analytics
                </h1>
                <p className="text-xs text-cyan-500/70 font-medium">Admission barriers & success factors from Salesforce</p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Button
                variant="tertiary"
                size="sm"
                onClick={() => navigate(crmBase)}
              >
                ← Back to CRM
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
                <SelectItem value="30">Last 30 days</SelectItem>
                <SelectItem value="90">Last 90 days</SelectItem>
                <SelectItem value="180">Last 6 months</SelectItem>
                <SelectItem value="365">Last year</SelectItem>
              </SelectContent>
            </Select>
            <span className="text-xs text-cyan-500/50 ml-2">Last updated: {lastUpdated}</span>
          </div>
        </div>

        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent"></div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-6 py-6">
        {/* Error State */}
        {error && (
          <div className="mb-6 rounded-2xl border-2 border-red-500/40 bg-gradient-to-br from-red-500/20 via-red-500/10 to-navy-900/80 p-6 shadow-lg shadow-red-500/10">
            <div className="flex items-center gap-3">
              <AlertCircle className="w-5 h-5 text-red-400 flex-shrink-0" />
              <div>
                <p className="text-red-400 font-medium">Error loading data</p>
                <p className="text-red-400/70 text-sm">{error}</p>
              </div>
            </div>
          </div>
        )}

        {/* Overview Cards */}
        {analytics && (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-6">
            {/* Total Call Notes */}
            <div className="rounded-2xl border-2 border-cyan-500/40 bg-gradient-to-br from-cyan-500/20 via-cyan-500/10 to-navy-900/80 p-6 shadow-lg shadow-cyan-500/10">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-cyan-400/70 text-sm font-medium">Total Call Notes</p>
                  <p className="text-3xl font-bold text-white mt-2">{formatNumber(analytics.total_notes)}</p>
                </div>
                <div className="p-3 rounded-xl bg-cyan-500/20 border border-cyan-500/30">
                  <BarChart3 className="w-6 h-6 text-cyan-400" />
                </div>
              </div>
            </div>

            {/* Overall Admission Rate */}
            <div className="rounded-2xl border-2 border-green-500/40 bg-gradient-to-br from-green-500/20 via-green-500/10 to-navy-900/80 p-6 shadow-lg shadow-green-500/10">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-green-400/70 text-sm font-medium">Admission Rate</p>
                  <p className="text-3xl font-bold text-white mt-2">{analytics.overall_admission_rate.toFixed(2)}%</p>
                  <p className="text-xs text-green-400/70 mt-1">{formatNumber(analytics.total_admitted)} admitted</p>
                </div>
                <div className="p-3 rounded-xl bg-green-500/20 border border-green-500/30">
                  <TrendingUp className="w-6 h-6 text-green-400" />
                </div>
              </div>
            </div>

            {/* Top Barrier */}
            {analytics.barriers.length > 0 && (
              <div className="rounded-2xl border-2 border-red-500/40 bg-gradient-to-br from-red-500/20 via-red-500/10 to-navy-900/80 p-6 shadow-lg shadow-red-500/10">
                <div className="flex items-center justify-between">
                  <div>
                    <p className="text-red-400/70 text-sm font-medium">Top Barrier</p>
                    <p className="text-xl font-bold text-white mt-2 capitalize">
                      {analytics.barriers[0].pattern.replace(/_/g, ' ')}
                    </p>
                    <p className="text-xs text-red-400/70 mt-1">
                      {analytics.barriers[0].admission_rate.toFixed(2)}% admission rate
                    </p>
                  </div>
                  <div className="p-3 rounded-xl bg-red-500/20 border border-red-500/30">
                    <TrendingDown className="w-6 h-6 text-red-400" />
                  </div>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Tabs */}
        <div className="rounded-2xl border-2 border-navy-500/40 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 p-2 mb-6 shadow-lg">
          <div className="flex gap-2">
            <button
              onClick={() => setActiveTab('barriers')}
              className={`flex-1 flex items-center justify-center gap-2 px-6 py-3 rounded-xl text-sm font-semibold transition-all ${
                activeTab === 'barriers'
                  ? 'bg-gradient-to-r from-red-500/30 to-orange-500/30 text-red-300 border-2 border-red-500/40 shadow-lg shadow-red-500/10'
                  : 'text-gray-400 hover:text-white hover:bg-navy-700/50 border-2 border-transparent'
              }`}
            >
              <AlertCircle className="w-5 h-5" />
              Barriers
            </button>
            <button
              onClick={() => setActiveTab('patterns')}
              className={`flex-1 flex items-center justify-center gap-2 px-6 py-3 rounded-xl text-sm font-semibold transition-all ${
                activeTab === 'patterns'
                  ? 'bg-gradient-to-r from-blue-500/30 to-cyan-500/30 text-cyan-300 border-2 border-cyan-500/40 shadow-lg shadow-cyan-500/10'
                  : 'text-gray-400 hover:text-white hover:bg-navy-700/50 border-2 border-transparent'
              }`}
            >
              <BarChart3 className="w-5 h-5" />
              Patterns
            </button>
            <button
              onClick={() => setActiveTab('trends')}
              className={`flex-1 flex items-center justify-center gap-2 px-6 py-3 rounded-xl text-sm font-semibold transition-all ${
                activeTab === 'trends'
                  ? 'bg-gradient-to-r from-purple-500/30 to-pink-500/30 text-purple-300 border-2 border-purple-500/40 shadow-lg shadow-purple-500/10'
                  : 'text-gray-400 hover:text-white hover:bg-navy-700/50 border-2 border-transparent'
              }`}
            >
              <TrendingUp className="w-5 h-5" />
              Trends
            </button>
            <button
              onClick={() => setActiveTab('success')}
              className={`flex-1 flex items-center justify-center gap-2 px-6 py-3 rounded-xl text-sm font-semibold transition-all ${
                activeTab === 'success'
                  ? 'bg-gradient-to-r from-green-500/30 to-emerald-500/30 text-green-300 border-2 border-green-500/40 shadow-lg shadow-green-500/10'
                  : 'text-gray-400 hover:text-white hover:bg-navy-700/50 border-2 border-transparent'
              }`}
            >
              <TrendingUp className="w-5 h-5" />
              Success Factors
            </button>
          </div>
        </div>

        {/* Barriers Tab */}
        {activeTab === 'barriers' && analytics && (
          <div className="space-y-4">
            {/* Barriers Chart */}
            <div className="rounded-2xl border-2 border-navy-500/40 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 p-6 shadow-lg">
              <h3 className="text-lg font-semibold text-white mb-4">Admission Rates by Barrier</h3>
              <ResponsiveContainer width="100%" height={300}>
                <BarChart data={barrierChartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
                  <XAxis dataKey="name" stroke="#94a3b8" />
                  <YAxis stroke="#94a3b8" />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      border: '1px solid #06b6d4',
                      borderRadius: '8px',
                    }}
                    formatter={(value: any) => `${value.toFixed(1)}%`}
                  />
                  <Bar dataKey="admission_rate" fill="#ef4444" radius={[8, 8, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>

            {/* Barriers List */}
            <div className="space-y-3">
              {analytics.barriers.map((barrier, idx) => (
                <div
                  key={idx}
                  className={`rounded-2xl border-2 bg-gradient-to-br p-6 shadow-lg ${getSeverityColor(
                    barrier.severity
                  )}`}
                >
                  <div className="flex items-start justify-between">
                    <div className="flex-1">
                      <div className="flex items-center gap-3 mb-2">
                        <span className="text-2xl">{getSeverityIcon(barrier.severity)}</span>
                        <div>
                          <h4 className="text-lg font-semibold text-white capitalize">
                            {barrier.pattern.replace(/_/g, ' ')}
                          </h4>
                          <p className="text-sm text-gray-400">
                            {formatNumber(barrier.count)} leads mentioning this barrier
                          </p>
                        </div>
                      </div>
                    </div>
                    <div className="text-right">
                      <div className={`inline-block px-3 py-1 rounded-lg border ${getSeverityBadgeColor(barrier.severity)} text-sm font-semibold mb-2`}>
                        {barrier.admission_rate.toFixed(2)}% admission
                      </div>
                      <p className="text-xs text-gray-400">{formatNumber(barrier.admitted)} admitted</p>
                    </div>
                  </div>

                  {/* Action Recommendations */}
                  <div className="mt-4 pt-4 border-t border-white/10">
                    <p className="text-xs font-semibold text-white/70 mb-2">RECOMMENDED ACTION:</p>
                    <p className="text-sm text-white/80">
                      {getRecommendation(barrier.pattern)}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Patterns Tab */}
        {activeTab === 'patterns' && analytics && (
          <div className="rounded-2xl border-2 border-navy-500/40 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 p-6 shadow-lg">
            <h3 className="text-lg font-semibold text-white mb-4">All Patterns Detected</h3>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {Object.entries(analytics.patterns)
                .sort((a, b) => b[1] - a[1])
                .map(([pattern, count]) => (
                  <div key={pattern} className="rounded-xl border border-cyan-500/20 bg-cyan-500/10 p-4">
                    <p className="text-sm text-cyan-400/70 font-medium capitalize">
                      {pattern.replace(/_/g, ' ')}
                    </p>
                    <p className="text-2xl font-bold text-white mt-2">{formatNumber(count)}</p>
                    <p className="text-xs text-cyan-400/50 mt-1">
                      {formatPercent(count / analytics.total_notes)} of all notes
                    </p>
                  </div>
                ))}
            </div>
          </div>
        )}

        {/* Success Factors Tab */}
        {activeTab === 'success' && (
          <div className="rounded-2xl border-2 border-green-500/40 bg-gradient-to-br from-green-500/20 via-green-500/10 to-navy-900/80 p-6 shadow-lg">
            <h3 className="text-lg font-semibold text-white mb-4">Success Factors (2.4x Better Conversion)</h3>
            <div className="space-y-3">
              {[
                {
                  name: 'Alcohol Mentioned',
                  rate: 7.7,
                  description: 'Alcohol addiction often creates urgency and clear motivation for treatment',
                },
                {
                  name: 'Cocaine Mentioned',
                  rate: 7.6,
                  description: 'Cocaine crisis often creates acute, time-sensitive need for help',
                },
                {
                  name: 'Family Involved',
                  rate: 5.4,
                  description: 'Family support increases accountability and likelihood of completing treatment',
                },
              ].map((factor, idx) => (
                <div
                  key={idx}
                  className="rounded-xl border-2 border-green-500/40 bg-gradient-to-br from-green-500/20 via-green-500/10 to-navy-900/50 p-4"
                >
                  <div className="flex items-start justify-between mb-2">
                    <h4 className="font-semibold text-green-300">{factor.name}</h4>
                    <span className="text-lg font-bold text-green-400">{factor.rate.toFixed(2)}x Better</span>
                  </div>
                  <p className="text-sm text-green-300/70">{factor.description}</p>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Trends Tab */}
        {activeTab === 'trends' && analytics && timeseries && (
          <div className="space-y-6">
            {/* Time-Series Chart */}
            <div className="rounded-2xl border-2 border-cyan-500/40 bg-gradient-to-br from-cyan-500/20 via-cyan-500/10 to-navy-900/80 p-6 shadow-lg">
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-lg font-semibold text-white">Barriers Over Time</h3>
                <Select
                  value={timeseriesInterval}
                  onValueChange={(val) => setTimeseriesInterval(val as 'week' | 'month')}
                >
                  <SelectTrigger className="w-32 px-4 py-2 bg-navy-900/50 border-2 border-navy-500/40 text-white rounded-xl">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="week">Weekly</SelectItem>
                    <SelectItem value="month">Monthly</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <ResponsiveContainer width="100%" height={300}>
                <LineChart data={timeseries.timeseries}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
                  <XAxis
                    dataKey="date"
                    stroke="#94a3b8"
                    tick={{ fontSize: 12 }}
                    tickFormatter={(date) => {
                      const d = new Date(date)
                      return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
                    }}
                  />
                  <YAxis stroke="#94a3b8" />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      border: '1px solid #06b6d4',
                      borderRadius: '8px',
                    }}
                    labelFormatter={(date) => new Date(date).toLocaleDateString()}
                  />
                  <Legend />
                  <Line
                    type="monotone"
                    dataKey="admission_rate"
                    stroke="#06b6d4"
                    strokeWidth={2}
                    name="Admission Rate (%)"
                    dot={{ r: 4 }}
                  />
                  <Line
                    type="monotone"
                    dataKey="total_notes"
                    stroke="#10b981"
                    strokeWidth={2}
                    name="Total Notes"
                    dot={{ r: 4 }}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>

            {/* Period Comparison */}
            {analytics.trends && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {/* Improving Barriers */}
                <div className="rounded-2xl border-2 border-green-500/40 bg-gradient-to-br from-green-500/20 via-green-500/10 to-navy-900/80 p-6 shadow-lg">
                  <div className="flex items-center gap-3 mb-4">
                    <TrendingUp className="w-5 h-5 text-green-400" />
                    <h3 className="text-lg font-semibold text-green-300">Improving Barriers</h3>
                  </div>
                  {analytics.trends.improving.length === 0 ? (
                    <p className="text-sm text-green-400/70">No improving barriers detected</p>
                  ) : (
                    <div className="space-y-2">
                      {analytics.trends.improving.map((trend, idx) => (
                        <div key={idx} className="p-3 rounded-lg bg-green-500/10 border border-green-500/20">
                          <div className="flex items-center justify-between">
                            <span className="text-sm font-medium text-green-300 capitalize">
                              {trend.pattern.replace(/_/g, ' ')}
                            </span>
                            <span className="text-xs text-green-400 font-semibold">+{trend.delta}%</span>
                          </div>
                          <p className="text-xs text-green-400/70 mt-1">
                            {trend.previous_rate}% → {trend.current_rate}% admission rate
                          </p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* Worsening Barriers */}
                <div className="rounded-2xl border-2 border-red-500/40 bg-gradient-to-br from-red-500/20 via-red-500/10 to-navy-900/80 p-6 shadow-lg">
                  <div className="flex items-center gap-3 mb-4">
                    <TrendingDown className="w-5 h-5 text-red-400" />
                    <h3 className="text-lg font-semibold text-red-300">Worsening Barriers</h3>
                  </div>
                  {analytics.trends.worsening.length === 0 ? (
                    <p className="text-sm text-red-400/70">No worsening barriers detected</p>
                  ) : (
                    <div className="space-y-2">
                      {analytics.trends.worsening.map((trend, idx) => (
                        <div key={idx} className="p-3 rounded-lg bg-red-500/10 border border-red-500/20">
                          <div className="flex items-center justify-between">
                            <span className="text-sm font-medium text-red-300 capitalize">
                              {trend.pattern.replace(/_/g, ' ')}
                            </span>
                            <span className="text-xs text-red-400 font-semibold">-{trend.delta}%</span>
                          </div>
                          <p className="text-xs text-red-400/70 mt-1">
                            {trend.previous_rate}% → {trend.current_rate}% admission rate
                          </p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* New & Resolved */}
            {analytics.trends && (analytics.trends.new.length > 0 || analytics.trends.resolved.length > 0) && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {/* New Barriers */}
                {analytics.trends.new.length > 0 && (
                  <div className="rounded-2xl border-2 border-yellow-500/40 bg-gradient-to-br from-yellow-500/20 via-yellow-500/10 to-navy-900/80 p-6 shadow-lg">
                    <h3 className="text-lg font-semibold text-yellow-300 mb-4">New Barriers</h3>
                    <div className="space-y-2">
                      {analytics.trends.new.map((barrier, idx) => (
                        <div key={idx} className="p-3 rounded-lg bg-yellow-500/10 border border-yellow-500/20">
                          <div className="flex items-center justify-between">
                            <span className="text-sm font-medium text-yellow-300 capitalize">
                              {barrier.pattern.replace(/_/g, ' ')}
                            </span>
                            <span className="text-xs text-yellow-400 font-semibold">
                              {barrier.current_rate.toFixed(2)}% admission
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Resolved Barriers */}
                {analytics.trends.resolved.length > 0 && (
                  <div className="rounded-2xl border-2 border-blue-500/40 bg-gradient-to-br from-blue-500/20 via-blue-500/10 to-navy-900/80 p-6 shadow-lg">
                    <h3 className="text-lg font-semibold text-blue-300 mb-4">Resolved Barriers</h3>
                    <div className="space-y-2">
                      {analytics.trends.resolved.map((barrier, idx) => (
                        <div key={idx} className="p-3 rounded-lg bg-blue-500/10 border border-blue-500/20">
                          <span className="text-sm font-medium text-blue-300 capitalize">
                            {barrier.pattern.replace(/_/g, ' ')}
                          </span>
                          <p className="text-xs text-blue-400/70 mt-1">No longer a barrier</p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </main>
    </div>
  )
}

// Helper functions
function getRecommendation(pattern: string): string {
  const recommendations: Record<string, string> = {
    voicemail: 'Implement 3-touch rule (Call → SMS → Email) and add SMS option to voicemail greeting',
    medicaid: 'Add "We Accept Medicaid" to ALL ad headlines and create dedicated Medicaid landing page',
    location: 'Geo-target ads, emphasize location convenience, and offer travel assistance programs',
    private_insurance: 'Clarify coverage, streamline prior authorization, and offer financial counselor calls upfront',
    cost_concern: 'Create transparent pricing page, add payment plans to landing pages, and offer financial counseling',
    not_interested: 'Improve call introduction, segment messaging by lead type, and offer free consultation first',
    mental_health: 'Train intake on dual diagnosis (SA + MH), create MH-specific track, and offer MH provider consultation',
    location_seeking_other: 'Improve local facility visibility and create partnerships with nearby providers',
  }

  return recommendations[pattern] || 'Monitor this pattern for trends and analyze call notes for more context'
}

function getDemoData(): CallNotesAnalytics {
  return {
    total_notes: 18850,
    total_admitted: 603,
    overall_admission_rate: 3.2,
    barriers: [
      {
        pattern: 'voicemail',
        count: 4080,
        admitted: 10,
        admission_rate: 0.2,
        severity: 'CRITICAL',
      },
      {
        pattern: 'medicaid',
        count: 2925,
        admitted: 31,
        admission_rate: 1.1,
        severity: 'CRITICAL',
      },
      {
        pattern: 'location',
        count: 1363,
        admitted: 26,
        admission_rate: 1.9,
        severity: 'HIGH',
      },
      {
        pattern: 'cost_concern',
        count: 1188,
        admitted: 29,
        admission_rate: 2.4,
        severity: 'HIGH',
      },
      {
        pattern: 'mental_health',
        count: 1284,
        admitted: 38,
        admission_rate: 3.0,
        severity: 'HIGH',
      },
    ],
    patterns: {
      voicemail: 4080,
      private_insurance: 3726,
      self_motivated: 3430,
      medicaid: 2925,
      family_involved: 2342,
      alcohol: 2279,
      employer: 1640,
      location: 1363,
      mental_health: 1284,
      not_interested: 807,
    },
    trends: {
      improving: [
        {
          pattern: 'location',
          current_rate: 1.9,
          previous_rate: 1.2,
          delta: 0.7,
          delta_pct: 58.3,
        },
      ],
      worsening: [
        {
          pattern: 'medicaid',
          current_rate: 1.1,
          previous_rate: 2.1,
          delta: 1.0,
          delta_pct: 47.6,
        },
      ],
      new: [
        {
          pattern: 'mental_health',
          current_rate: 3.0,
          count: 1284,
        },
      ],
      resolved: [],
    },
  }
}

function getDemoTimeseries(): TimeSeriesData {
  const dates = []
  for (let i = 25; i >= 0; i--) {
    const date = new Date()
    date.setDate(date.getDate() - i * 7)
    dates.push(date.toISOString().split('T')[0])
  }

  return {
    interval: 'week',
    timeseries: dates.map((date) => ({
      date,
      total_notes: Math.floor(Math.random() * 500) + 300,
      total_admitted: Math.floor(Math.random() * 50) + 10,
      admission_rate: Math.random() * 5 + 1,
      barriers: [
        {
          pattern: 'voicemail',
          count: Math.floor(Math.random() * 200) + 100,
          admitted: Math.floor(Math.random() * 10) + 2,
          admission_rate: Math.random() * 2,
          severity: 'CRITICAL',
        },
        {
          pattern: 'medicaid',
          count: Math.floor(Math.random() * 150) + 80,
          admitted: Math.floor(Math.random() * 5) + 1,
          admission_rate: Math.random() * 3,
          severity: 'CRITICAL',
        },
      ],
    })),
    summary: {
      total_periods: dates.length,
      date_range: {
        start: dates[0],
        end: dates[dates.length - 1],
      },
    },
  }
}
