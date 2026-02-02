import { useState, useEffect, useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import { List, Clock, MapPin, Calendar, BarChart3, Globe, Building, CheckCircle, XCircle, TrendingUp, X } from 'lucide-react'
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
import type { CallAnalytics, GeographicAnalytics } from '../services/crmApi'
import { USMapChart } from '../components/USMapChart'
import type { StatePerformance } from '../services/metaAdsApi'

// Valid US state codes (50 states + DC)
const VALID_US_STATES = new Set([
  'AL', 'AK', 'AZ', 'AR', 'CA', 'CO', 'CT', 'DE', 'DC', 'FL',
  'GA', 'HI', 'ID', 'IL', 'IN', 'IA', 'KS', 'KY', 'LA', 'ME',
  'MD', 'MA', 'MI', 'MN', 'MS', 'MO', 'MT', 'NE', 'NV', 'NH',
  'NJ', 'NM', 'NY', 'NC', 'ND', 'OH', 'OK', 'OR', 'PA', 'RI',
  'SC', 'SD', 'TN', 'TX', 'UT', 'VT', 'VA', 'WA', 'WV', 'WI', 'WY'
])

export const CRMDashboard = () => {
  const navigate = useNavigate()
  const [callAnalytics, setCallAnalytics] = useState<CallAnalytics | null>(null)
  const [geoAnalytics, setGeoAnalytics] = useState<GeographicAnalytics | null>(null)
  const [activeTab, setActiveTab] = useState<'call-analytics' | 'geographic'>('call-analytics')
  const [dateRange, setDateRange] = useState<number>(30)
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [selectedState, setSelectedState] = useState<string | null>(null)

  useEffect(() => {
    loadDashboardData()
  }, [dateRange])

  // Transform geographic data for map component (filter to valid US states only)
  const mapData: StatePerformance[] = useMemo(() => {
    if (!geoAnalytics?.states) return []

    // Filter to only valid US states
    const validStates = geoAnalytics.states.filter(s => VALID_US_STATES.has(s.state))
    const totalLeads = validStates.reduce((sum, s) => sum + s.total_leads, 0)

    return validStates.map(s => ({
      state_code: s.state,
      state_name: s.state_name,
      leads: s.total_leads,
      spend: 0, // Not available in CRM geo data
      cpl: 0,
      impressions: s.total_calls,
      percentage: totalLeads > 0 ? (s.total_leads / totalLeads) * 100 : 0,
    }))
  }, [geoAnalytics])

  // Count of valid US states with data
  const validStateCount = useMemo(() => {
    if (!geoAnalytics?.states) return 0
    return geoAnalytics.states.filter(s => VALID_US_STATES.has(s.state)).length
  }, [geoAnalytics])

  // Filter states and cities based on selected state (only valid US states)
  const filteredStates = useMemo(() => {
    if (!geoAnalytics?.states) return []
    const validStates = geoAnalytics.states.filter(s => VALID_US_STATES.has(s.state))
    if (!selectedState) return validStates
    return validStates.filter(s => s.state === selectedState)
  }, [geoAnalytics, selectedState])

  const filteredCities = useMemo(() => {
    if (!geoAnalytics?.top_cities) return []
    if (!selectedState) return geoAnalytics.top_cities
    return geoAnalytics.top_cities.filter(c => c.state === selectedState)
  }, [geoAnalytics, selectedState])

  // Handle state click on map
  const handleStateClick = (stateCode: string) => {
    setSelectedState(prev => prev === stateCode ? null : stateCode)
  }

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
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-lg bg-cyan-500/20 border border-cyan-500/30">
              <Calendar className="w-4 h-4 text-cyan-400" />
            </div>
            <Select value={dateRange.toString()} onValueChange={(val: string) => setDateRange(Number(val))} disabled={isLoading}>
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
                    <div className="text-3xl font-bold text-white mb-1">{validStateCount}</div>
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

                {/* US Map */}
                <div className="rounded-2xl border-2 border-cyan-500/30 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 shadow-lg shadow-cyan-500/10 overflow-hidden mb-6">
                  <div className="px-6 py-4 border-b border-navy-500/30 bg-gradient-to-r from-cyan-500/10 to-blue-500/10">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-3">
                        <div className="p-2 rounded-lg bg-cyan-500/20 border border-cyan-500/30">
                          <Globe className="w-4 h-4 text-cyan-400" />
                        </div>
                        <div>
                          <h3 className="text-lg font-semibold text-white">Lead Distribution by State</h3>
                          <p className="text-xs text-cyan-400/70">Click on a state to filter the data below</p>
                        </div>
                      </div>
                      {selectedState && (
                        <button
                          onClick={() => setSelectedState(null)}
                          className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-cyan-500/20 text-cyan-300 text-sm font-medium border border-cyan-500/30 hover:bg-cyan-500/30 transition-colors"
                        >
                          <X className="w-3.5 h-3.5" />
                          Clear filter ({selectedState})
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="p-6">
                    {mapData.length > 0 ? (
                      <USMapChart
                        data={mapData}
                        metric="leads"
                        onStateClick={handleStateClick}
                        selectedState={selectedState}
                      />
                    ) : (
                      <div className="text-center py-12">
                        <Globe className="w-12 h-12 text-gray-500 mx-auto mb-3 opacity-50" />
                        <p className="text-gray-400">No geographic data available</p>
                      </div>
                    )}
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
                        {filteredStates.slice(0, 20).map((state, index) => (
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
                {filteredCities.length > 0 && (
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
                          {filteredCities.map((city, index) => (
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
