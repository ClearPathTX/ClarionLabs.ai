import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { List, Phone, Clock, MapPin } from 'lucide-react'
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend, LineChart, Line } from 'recharts'
import { Button } from '../components/ui/Button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { ProfileButton } from '../components/ProfileButton'
import { crmApi } from '../services/crmApi'
import {
  formatNumber,
  formatPercent,
  formatDuration,
} from '../lib/utils'
import type { CallAnalytics, GeographicAnalytics } from '../services/crmApi'

export const CRMDashboard = () => {
  const navigate = useNavigate()
  const [callAnalytics, setCallAnalytics] = useState<CallAnalytics | null>(null)
  const [geoAnalytics, setGeoAnalytics] = useState<GeographicAnalytics | null>(null)
  const [activeTab, setActiveTab] = useState<'call-analytics' | 'geographic'>('call-analytics')
  const [dateRange, setDateRange] = useState<number>(30)
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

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
                onClick={() => navigate('/crm')}
              >
                <List className="w-4 h-4 mr-2" />
                Back to Leads
              </Button>
              <ProfileButton />
            </div>
          </div>

          {/* Date Range Filter */}
          <div className="flex items-center gap-4">
            <select
              value={dateRange}
              onChange={(e) => setDateRange(Number(e.target.value))}
              className="px-4 py-2 bg-background border border-navy-500/50 text-white rounded-brand focus-ring"
              disabled={isLoading}
            >
              <option value={7}>Last 7 days</option>
              <option value={30}>Last 30 days</option>
              <option value={90}>Last 90 days</option>
              <option value={365}>Last 365 days</option>
            </select>
          </div>
        </div>

        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent"></div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-6 py-6">
        {/* Tabs */}
        <div className="border-b border-navy-500/30 mb-6">
          <div className="flex gap-6">
            <button
              onClick={() => setActiveTab('call-analytics')}
              className={`px-4 py-3 text-sm font-medium transition-colors border-b-2 ${
                activeTab === 'call-analytics'
                  ? 'text-blue-400 border-blue-400'
                  : 'text-gray-400 border-transparent hover:text-gray-300'
              }`}
            >
              <Clock className="w-4 h-4 inline mr-2" />
              Call Analytics
            </button>
            <button
              onClick={() => setActiveTab('geographic')}
              className={`px-4 py-3 text-sm font-medium transition-colors border-b-2 ${
                activeTab === 'geographic'
                  ? 'text-blue-400 border-blue-400'
                  : 'text-gray-400 border-transparent hover:text-gray-300'
              }`}
            >
              <MapPin className="w-4 h-4 inline mr-2" />
              Geographic Analytics
            </button>
          </div>
        </div>

        {/* Error State */}
        {error && (
          <Card className="mb-6 border-red-500/50 bg-red-500/10">
            <CardContent className="pt-6">
              <p className="text-red-400">{error}</p>
            </CardContent>
          </Card>
        )}

        {/* Loading State */}
        {isLoading && !callAnalytics && !geoAnalytics && (
          <Card className="mb-6">
            <CardContent className="py-12 text-center">
              <div className="inline-block animate-spin rounded-full h-8 w-8 border-b-2 border-cyan-500 mb-3"></div>
              <p className="text-gray-400">Loading dashboard data...</p>
            </CardContent>
          </Card>
        )}

        {/* Call Analytics Tab */}
        {activeTab === 'call-analytics' && (
          <>
            {callAnalytics && (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-6">
                {/* Chart 1: Average Call Duration by Campaign */}
                <Card>
                  <CardHeader>
                    <CardTitle>Average Call Duration by Campaign</CardTitle>
                  </CardHeader>
                  <CardContent>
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
                              border: '1px solid #2d4a6f',
                              borderRadius: '8px'
                            }}
                            formatter={(value: number) => [formatDuration(value), 'Avg Duration']}
                          />
                          <Legend />
                          <Bar dataKey="avg_duration_seconds" fill="#06b6d4" name="Avg Duration" />
                        </BarChart>
                      </ResponsiveContainer>
                    ) : (
                      <p className="text-center text-gray-400 py-12">No call duration data available</p>
                    )}
                  </CardContent>
                </Card>

                {/* Chart 2: Call Answer Rate by Hour */}
                <Card>
                  <CardHeader>
                    <CardTitle>Call Answer Rate by Hour</CardTitle>
                  </CardHeader>
                  <CardContent>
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
                              border: '1px solid #2d4a6f',
                              borderRadius: '8px'
                            }}
                            formatter={(value: number) => [formatPercent(value), 'Answer Rate']}
                          />
                          <Legend />
                          <Line
                            type="monotone"
                            dataKey="answer_rate"
                            stroke="#06b6d4"
                            strokeWidth={2}
                            name="Answer Rate"
                          />
                        </LineChart>
                      </ResponsiveContainer>
                    ) : (
                      <p className="text-center text-gray-400 py-12">No answer rate data available</p>
                    )}
                  </CardContent>
                </Card>
              </div>
            )}

            {/* Chart 3: Call Duration vs Admission Rate - Full Width */}
            {callAnalytics && callAnalytics.duration_admission_correlation.length > 0 && (
              <Card className="mb-6">
                <CardHeader>
                  <CardTitle>Call Duration vs Admission Rate</CardTitle>
                </CardHeader>
                <CardContent>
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
                          border: '1px solid #2d4a6f',
                          borderRadius: '8px'
                        }}
                        formatter={(value: number) => [formatPercent(value), 'Admission Rate']}
                      />
                      <Legend />
                      <Bar dataKey="admission_rate" fill="#06b6d4" name="Admission Rate" />
                    </BarChart>
                  </ResponsiveContainer>
                </CardContent>
              </Card>
            )}

            {/* Empty State */}
            {!isLoading && !callAnalytics && (
              <Card>
                <CardContent className="py-12 text-center">
                  <p className="text-gray-400">No call analytics data available</p>
                  <p className="text-gray-500 text-sm mt-1">Try selecting a different date range</p>
                </CardContent>
              </Card>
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
                  <Card className="hover:shadow-glow transition-shadow">
                    <CardHeader>
                      <CardTitle className="text-sm font-medium text-gray-400 flex items-center gap-2">
                        <MapPin className="w-4 h-4" />
                        States with Calls
                      </CardTitle>
                    </CardHeader>
                    <CardContent>
                      <div className="text-3xl font-bold text-white">{geoAnalytics.total_states}</div>
                      <p className="text-xs text-gray-500 mt-1">Geographic reach</p>
                    </CardContent>
                  </Card>

                  <Card className="hover:shadow-glow transition-shadow">
                    <CardHeader>
                      <CardTitle className="text-sm font-medium text-gray-400 flex items-center gap-2">
                        <MapPin className="w-4 h-4" />
                        Cities with Calls
                      </CardTitle>
                    </CardHeader>
                    <CardContent>
                      <div className="text-3xl font-bold text-cyan-400">{geoAnalytics.total_cities}</div>
                      <p className="text-xs text-gray-500 mt-1">Total cities</p>
                    </CardContent>
                  </Card>

                  <Card className="hover:shadow-glow transition-shadow">
                    <CardHeader>
                      <CardTitle className="text-sm font-medium text-gray-400 flex items-center gap-2">
                        <Phone className="w-4 h-4" />
                        Top State
                      </CardTitle>
                    </CardHeader>
                    <CardContent>
                      <div className="text-3xl font-bold text-green-400">
                        {geoAnalytics.states[0]?.state || 'N/A'}
                      </div>
                      <p className="text-xs text-gray-500 mt-1">
                        {geoAnalytics.states[0]?.total_calls || 0} calls
                      </p>
                    </CardContent>
                  </Card>
                </div>

                {/* States Table */}
                <Card className="mb-6">
                  <CardHeader>
                    <CardTitle>Call & Lead Metrics by State</CardTitle>
                  </CardHeader>
                  <CardContent className="p-0">
                    <div className="overflow-x-auto">
                      <table className="w-full">
                        <thead className="bg-navy-700/50 border-b border-navy-500/50">
                          <tr>
                            <th className="px-6 py-4 text-left text-xs font-semibold text-cyan-400 uppercase tracking-wider">State</th>
                            <th className="px-6 py-4 text-right text-xs font-semibold text-cyan-400 uppercase tracking-wider">Total Calls</th>
                            <th className="px-6 py-4 text-right text-xs font-semibold text-cyan-400 uppercase tracking-wider">Answered</th>
                            <th className="px-6 py-4 text-center text-xs font-semibold text-cyan-400 uppercase tracking-wider">Answer Rate</th>
                            <th className="px-6 py-4 text-right text-xs font-semibold text-cyan-400 uppercase tracking-wider">Avg Duration</th>
                            <th className="px-6 py-4 text-right text-xs font-semibold text-cyan-400 uppercase tracking-wider">Total Leads</th>
                            <th className="px-6 py-4 text-right text-xs font-semibold text-cyan-400 uppercase tracking-wider">Admitted</th>
                            <th className="px-6 py-4 text-center text-xs font-semibold text-cyan-400 uppercase tracking-wider">Admission Rate</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-navy-500/30">
                          {geoAnalytics.states.slice(0, 20).map((state) => (
                            <tr
                              key={state.state}
                              className="hover:bg-navy-700/30 transition-colors"
                            >
                              <td className="px-6 py-4 text-sm font-medium text-white">
                                {state.state_name} ({state.state})
                              </td>
                              <td className="px-6 py-4 text-sm text-right text-gray-300">
                                {formatNumber(state.total_calls)}
                              </td>
                              <td className="px-6 py-4 text-sm text-right text-gray-300">
                                {formatNumber(state.answered_calls)}
                              </td>
                              <td className="px-6 py-4 text-center">
                                <Badge variant={state.answer_rate >= 0.5 ? 'success' : state.answer_rate >= 0.3 ? 'warning' : 'default'}>
                                  {formatPercent(state.answer_rate)}
                                </Badge>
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
                                <Badge variant={state.admission_rate >= 0.3 ? 'success' : state.admission_rate >= 0.15 ? 'warning' : 'default'}>
                                  {formatPercent(state.admission_rate)}
                                </Badge>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </CardContent>
                </Card>

                {/* Top Cities Table */}
                {geoAnalytics.top_cities.length > 0 && (
                  <Card>
                    <CardHeader>
                      <CardTitle>Top 20 Cities by Call Volume</CardTitle>
                    </CardHeader>
                    <CardContent className="p-0">
                      <div className="overflow-x-auto">
                        <table className="w-full">
                          <thead className="bg-navy-700/50 border-b border-navy-500/50">
                            <tr>
                              <th className="px-6 py-4 text-left text-xs font-semibold text-cyan-400 uppercase tracking-wider">City</th>
                              <th className="px-6 py-4 text-left text-xs font-semibold text-cyan-400 uppercase tracking-wider">State</th>
                              <th className="px-6 py-4 text-right text-xs font-semibold text-cyan-400 uppercase tracking-wider">Total Calls</th>
                              <th className="px-6 py-4 text-right text-xs font-semibold text-cyan-400 uppercase tracking-wider">Answered</th>
                              <th className="px-6 py-4 text-right text-xs font-semibold text-cyan-400 uppercase tracking-wider">Avg Duration</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-navy-500/30">
                            {geoAnalytics.top_cities.map((city) => (
                              <tr
                                key={`${city.state}-${city.city}`}
                                className="hover:bg-navy-700/30 transition-colors"
                              >
                                <td className="px-6 py-4 text-sm font-medium text-white">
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
                    </CardContent>
                  </Card>
                )}
              </>
            )}

            {/* Empty State */}
            {!isLoading && !geoAnalytics && (
              <Card>
                <CardContent className="py-12 text-center">
                  <p className="text-gray-400">No geographic data available</p>
                  <p className="text-gray-500 text-sm mt-1">Try selecting a different date range</p>
                </CardContent>
              </Card>
            )}
          </>
        )}
      </main>
    </div>
  )
}
