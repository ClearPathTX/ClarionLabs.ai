import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { TrendingUp, TrendingDown, Download, AlertCircle, ArrowUp, ArrowDown } from 'lucide-react'
import { LineChart, Line, ResponsiveContainer } from 'recharts'
import { Button } from '../components/ui/Button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { ProfileButton } from '../components/ProfileButton'
import { formatCurrency, formatNumber, formatPercent } from '../lib/utils'
import { analyticsApi } from '../services/analyticsApi'
import { authApi } from '../services/authApi'
import type { KPIResponse, CampaignSummary } from '../services/analyticsApi'

export const Dashboard = () => {
  const navigate = useNavigate()

  // State
  const [kpis, setKpis] = useState<KPIResponse | null>(null)
  const [campaigns, setCampaigns] = useState<CampaignSummary[]>([])
  const [dateRange, setDateRange] = useState<number>(30)
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [sortColumn, setSortColumn] = useState<keyof CampaignSummary | null>(null)
  const [sortDirection, setSortDirection] = useState<'asc' | 'desc'>('desc')
  const [isCustomDateRange, setIsCustomDateRange] = useState(false)
  const [customStartDate, setCustomStartDate] = useState('')
  const [customEndDate, setCustomEndDate] = useState('')

  // Redirect clients to their dashboard
  useEffect(() => {
    const user = authApi.getUser()
    if (user && user.role === 'client') {
      navigate('/client-dashboard', { replace: true })
    }
  }, [navigate])

  // Load data when date range changes
  useEffect(() => {
    loadDashboardData()
  }, [dateRange, isCustomDateRange, customStartDate, customEndDate])

  const handleDateRangeChange = (value: string) => {
    if (value === 'custom') {
      setIsCustomDateRange(true)
      // Set default dates to a very wide range to show all campaigns
      // Start: January 1, 2020, End: today
      const end = new Date()
      const start = new Date('2020-01-01')

      const endStr = end.toISOString().split('T')[0]
      const startStr = start.toISOString().split('T')[0]

      console.log('Setting custom date range:', { startStr, endStr })

      setCustomEndDate(endStr)
      setCustomStartDate(startStr)

      // Automatically load data with the new range after a brief delay
      setTimeout(() => {
        loadDashboardData()
      }, 100)
    } else {
      setIsCustomDateRange(false)
      setDateRange(Number(value))
    }
  }

  const applyCustomDateRange = () => {
    if (customStartDate && customEndDate) {
      loadDashboardData()
    }
  }

  const loadDashboardData = async () => {
    setIsLoading(true)
    setError(null)

    try {
      let options: any = {}

      if (isCustomDateRange && customStartDate && customEndDate) {
        // Use custom date range
        options = {
          start_date: customStartDate,
          end_date: customEndDate
        }
      } else {
        // Use preset date range
        options = {
          days: dateRange
        }
      }

      // Load all data in parallel - no campaign_ids filter to get ALL campaigns
      const [kpisData, campaignsData] = await Promise.all([
        analyticsApi.getKPIs(options),
        analyticsApi.getCampaigns(options)
      ])

      setKpis(kpisData)
      setCampaigns(campaignsData)
    } catch (err) {
      console.error('Error loading dashboard data:', err)
      setError('Failed to load dashboard data')
    } finally {
      setIsLoading(false)
    }
  }

  const handleExport = () => {
    if (campaigns.length > 0) {
      const filename = `all_campaigns_${dateRange}days`
      analyticsApi.exportCampaignsToCSV(campaigns, filename)
    }
  }

  const handleSort = (column: keyof CampaignSummary) => {
    if (sortColumn === column) {
      // Toggle direction if clicking same column
      setSortDirection(sortDirection === 'asc' ? 'desc' : 'asc')
    } else {
      // New column, default to descending
      setSortColumn(column)
      setSortDirection('desc')
    }
  }

  // Sort campaigns
  const sortedCampaigns = [...campaigns].sort((a, b) => {
    if (!sortColumn) return 0

    const aVal = a[sortColumn]
    const bVal = b[sortColumn]

    // Handle null/undefined
    if (aVal === null || aVal === undefined) return 1
    if (bVal === null || bVal === undefined) return -1

    // Compare values
    if (aVal < bVal) return sortDirection === 'asc' ? -1 : 1
    if (aVal > bVal) return sortDirection === 'asc' ? 1 : -1
    return 0
  })

  const kpiCards = [
    { label: 'Leads', key: 'leads' as const, format: formatNumber },
    { label: 'VOB', key: 'vob' as const, format: formatNumber },
    { label: 'Admissions', key: 'admissions' as const, format: formatNumber },
    { label: 'Click→Lead %', key: 'click_to_lead_rate' as const, format: (v: number) => `${v.toFixed(2)}%` },
    { label: 'Cost/Conv', key: 'cost_per_conversion' as const, format: formatCurrency },
    { label: 'ROAS', key: 'roas' as const, format: (v: number) => v.toFixed(2) },
  ]

  // Sortable header component
  const SortableHeader = ({ column, label, align = 'right' }: {
    column: keyof CampaignSummary
    label: string
    align?: 'left' | 'center' | 'right'
  }) => {
    const isActive = sortColumn === column
    const alignClass = align === 'left' ? 'text-left' : align === 'center' ? 'text-center' : 'text-right'

    return (
      <th
        className={`px-6 py-4 ${alignClass} text-xs font-bold text-cyan-400 uppercase tracking-wider cursor-pointer hover:text-cyan-300 transition-colors select-none`}
        onClick={() => handleSort(column)}
      >
        <div className={`flex items-center gap-2 ${align === 'right' ? 'justify-end' : align === 'center' ? 'justify-center' : 'justify-start'}`}>
          <span>{label}</span>
          {isActive && (
            sortDirection === 'asc' ?
              <ArrowUp className="w-4 h-4" /> :
              <ArrowDown className="w-4 h-4" />
          )}
        </div>
      </th>
    )
  }

  return (
    <div className="min-h-screen hexagon-bg">
      {/* Header */}
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-50 relative shadow-lg shadow-cyan-500/5">
        {/* Subtle top glow line */}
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
                  Analytics Dashboard
                </h1>
                <p className="text-xs text-cyan-500/70 font-medium">Real-time Campaign Performance</p>
              </div>
            </div>
            <ProfileButton />
          </div>

          <div className="flex items-center gap-4 flex-wrap" key="date-picker-v2">
            <select
              value={isCustomDateRange ? 'custom' : dateRange}
              onChange={(e) => handleDateRangeChange(e.target.value)}
              className="px-4 py-2 bg-background border border-navy-500/50 text-white rounded-brand focus-ring"
              disabled={isLoading}
            >
              <option value={7}>Last 7 days</option>
              <option value={30}>Last 30 days</option>
              <option value={90}>Last 90 days</option>
              <option value={365}>Last 365 days</option>
              <option value={9999}>All time</option>
              <option value="custom">✨ Custom range</option>
            </select>

            {isCustomDateRange && (
              <div className="flex items-center gap-3 flex-wrap">
                {/* Start Date Selectors */}
                <div className="flex flex-col gap-1">
                  <label className="text-xs text-gray-400">Start Date</label>
                  <div className="flex gap-2">
                    <select
                      value={customStartDate ? customStartDate.split('-')[1] : '01'}
                      onChange={(e) => {
                        const [year, , day] = customStartDate ? customStartDate.split('-') : ['2020', '01', '01']
                        setCustomStartDate(`${year}-${e.target.value}-${day}`)
                      }}
                      className="px-2 py-2 bg-navy-900 border border-cyan-500/30 text-white text-sm rounded-brand focus-ring"
                      disabled={isLoading}
                    >
                      <option value="01">January</option>
                      <option value="02">February</option>
                      <option value="03">March</option>
                      <option value="04">April</option>
                      <option value="05">May</option>
                      <option value="06">June</option>
                      <option value="07">July</option>
                      <option value="08">August</option>
                      <option value="09">September</option>
                      <option value="10">October</option>
                      <option value="11">November</option>
                      <option value="12">December</option>
                    </select>
                    <select
                      value={customStartDate ? customStartDate.split('-')[2] : '01'}
                      onChange={(e) => {
                        const [year, month] = customStartDate ? customStartDate.split('-') : ['2020', '01']
                        setCustomStartDate(`${year}-${month}-${e.target.value}`)
                      }}
                      className="px-2 py-2 bg-navy-900 border border-cyan-500/30 text-white text-sm rounded-brand focus-ring"
                      disabled={isLoading}
                    >
                      {Array.from({length: 31}, (_, i) => i + 1).map(day => (
                        <option key={day} value={day.toString().padStart(2, '0')}>{day}</option>
                      ))}
                    </select>
                    <select
                      value={customStartDate ? customStartDate.split('-')[0] : '2020'}
                      onChange={(e) => {
                        const [, month, day] = customStartDate ? customStartDate.split('-') : ['2020', '01', '01']
                        setCustomStartDate(`${e.target.value}-${month}-${day}`)
                      }}
                      className="px-2 py-2 bg-navy-900 border border-cyan-500/30 text-white text-sm rounded-brand focus-ring"
                      disabled={isLoading}
                    >
                      {Array.from({length: 6}, (_, i) => 2025 - i).map(year => (
                        <option key={year} value={year}>{year}</option>
                      ))}
                    </select>
                  </div>
                </div>

                <span className="text-gray-400 mt-5">→</span>

                {/* End Date Selectors */}
                <div className="flex flex-col gap-1">
                  <label className="text-xs text-gray-400">End Date</label>
                  <div className="flex gap-2">
                    <select
                      value={customEndDate ? customEndDate.split('-')[1] : '01'}
                      onChange={(e) => {
                        const [year, , day] = customEndDate ? customEndDate.split('-') : ['2025', '01', '01']
                        setCustomEndDate(`${year}-${e.target.value}-${day}`)
                      }}
                      className="px-2 py-2 bg-navy-900 border border-cyan-500/30 text-white text-sm rounded-brand focus-ring"
                      disabled={isLoading}
                    >
                      <option value="01">January</option>
                      <option value="02">February</option>
                      <option value="03">March</option>
                      <option value="04">April</option>
                      <option value="05">May</option>
                      <option value="06">June</option>
                      <option value="07">July</option>
                      <option value="08">August</option>
                      <option value="09">September</option>
                      <option value="10">October</option>
                      <option value="11">November</option>
                      <option value="12">December</option>
                    </select>
                    <select
                      value={customEndDate ? customEndDate.split('-')[2] : '01'}
                      onChange={(e) => {
                        const [year, month] = customEndDate ? customEndDate.split('-') : ['2025', '01']
                        setCustomEndDate(`${year}-${month}-${e.target.value}`)
                      }}
                      className="px-2 py-2 bg-navy-900 border border-cyan-500/30 text-white text-sm rounded-brand focus-ring"
                      disabled={isLoading}
                    >
                      {Array.from({length: 31}, (_, i) => i + 1).map(day => (
                        <option key={day} value={day.toString().padStart(2, '0')}>{day}</option>
                      ))}
                    </select>
                    <select
                      value={customEndDate ? customEndDate.split('-')[0] : '2025'}
                      onChange={(e) => {
                        const [, month, day] = customEndDate ? customEndDate.split('-') : ['2025', '01', '01']
                        setCustomEndDate(`${e.target.value}-${month}-${day}`)
                      }}
                      className="px-2 py-2 bg-navy-900 border border-cyan-500/30 text-white text-sm rounded-brand focus-ring"
                      disabled={isLoading}
                    >
                      {Array.from({length: 6}, (_, i) => 2025 - i).map(year => (
                        <option key={year} value={year}>{year}</option>
                      ))}
                    </select>
                  </div>
                </div>

                <Button
                  variant="primary"
                  size="sm"
                  onClick={applyCustomDateRange}
                  disabled={isLoading || !customStartDate || !customEndDate}
                  className="mt-5"
                >
                  Apply
                </Button>
              </div>
            )}

            <div className="text-xs text-gray-400">
              {campaigns.length} campaign{campaigns.length !== 1 ? 's' : ''}
            </div>
          </div>
        </div>

        {/* Bottom subtle glow line */}
        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent"></div>
      </header>

      {/* Main Content */}
      <main className="max-w-app mx-auto px-6 py-6">
        {/* Error State */}
        {error && (
          <div className="bg-red-500/10 border border-red-500/30 rounded-brand-lg p-4 mb-6 flex items-center gap-3">
            <AlertCircle className="w-5 h-5 text-red-400 flex-shrink-0" />
            <div>
              <p className="text-red-400 font-medium">Error Loading Data</p>
              <p className="text-red-300 text-sm mt-1">{error}</p>
              <Button variant="tertiary" size="sm" onClick={loadDashboardData} className="mt-2">
                Try Again
              </Button>
            </div>
          </div>
        )}

        {/* Loading State */}
        {isLoading && !kpis && (
          <div className="bg-surface rounded-brand-lg shadow-glow p-12 border border-navy-500/30 text-center mb-6">
            <div className="inline-block animate-spin rounded-full h-8 w-8 border-b-2 border-cyan-500 mb-3"></div>
            <p className="text-gray-400">Loading dashboard data...</p>
          </div>
        )}

        {/* KPI Cards */}
        {kpis && (
          <div className={`grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4 mb-6 transition-opacity ${isLoading ? 'opacity-50' : 'opacity-100'}`}>
            {kpiCards.map(({ label, key, format }) => {
              const data = kpis[key]
              const isPositive = data.delta > 0
              const isNegative = data.delta < 0

              return (
                <Card key={key} className="hover:shadow-glow transition-shadow">
                  <CardHeader>
                    <CardTitle className="text-sm font-medium text-gray-400">{label}</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <div className="text-3xl font-bold text-white mb-2">
                      {format(data.value)}
                    </div>
                    <div className="flex items-center gap-2">
                      {isPositive && <TrendingUp className="w-4 h-4 text-green-400" />}
                      {isNegative && <TrendingDown className="w-4 h-4 text-red-400" />}
                      <span className={`text-sm font-medium ${isPositive ? 'text-green-400' : isNegative ? 'text-red-400' : 'text-gray-400'}`}>
                        {Math.abs(data.delta * 100).toFixed(1)}%
                      </span>
                    </div>
                    {/* Mini sparkline */}
                    <div className="mt-3 h-8">
                      <ResponsiveContainer width="100%" height="100%">
                        <LineChart data={data.trend.map((v) => ({ v }))}>
                          <Line type="monotone" dataKey="v" stroke="#0080ff" strokeWidth={2} dot={false} />
                        </LineChart>
                      </ResponsiveContainer>
                    </div>
                  </CardContent>
                </Card>
              )
            })}
          </div>
        )}

        {/* Campaigns Table */}
        {campaigns.length > 0 && (
          <Card className="mb-6 shadow-xl">
            <CardHeader className="border-b border-navy-500/30 pb-4">
              <div className="flex items-center justify-between">
                <div>
                  <CardTitle className="text-2xl font-bold bg-gradient-to-r from-white to-cyan-100 bg-clip-text text-transparent">
                    Campaign Performance
                  </CardTitle>
                  <p className="text-sm text-gray-400 mt-1">Click any campaign to view detailed analytics</p>
                </div>
                <Button variant="secondary" size="sm" onClick={handleExport} disabled={isLoading} className="shadow-lg hover:shadow-cyan-500/20">
                  <Download className="w-4 h-4 mr-2" />
                  Export
                </Button>
              </div>
            </CardHeader>
            <CardContent className="relative p-0">
              {isLoading && (
                <div className="absolute inset-0 bg-background/80 backdrop-blur-sm flex items-center justify-center rounded-brand-lg z-10">
                  <div className="text-center">
                    <div className="inline-block animate-spin rounded-full h-8 w-8 border-b-2 border-cyan-500 mb-2"></div>
                    <p className="text-sm text-gray-400">Updating campaigns...</p>
                  </div>
                </div>
              )}
              <div className="overflow-x-auto">
                <table className="w-full">
                  <thead>
                    <tr className="bg-gradient-to-r from-navy-700/80 to-navy-800/80 border-b border-cyan-500/20">
                      <SortableHeader column="campaign_name" label="Campaign Name" align="left" />
                      <th className="px-6 py-4 text-center text-xs font-bold text-cyan-400 uppercase tracking-wider">Status</th>
                      <SortableHeader column="impressions" label="Impressions" />
                      <SortableHeader column="clicks" label="Clicks" />
                      <SortableHeader column="ctr" label="CTR" />
                      <SortableHeader column="cost" label="Cost" />
                      <SortableHeader column="conversions" label="Conversions" />
                      <SortableHeader column="roas" label="ROAS" />
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-navy-500/20">
                    {sortedCampaigns.map((campaign, index) => (
                      <tr
                        key={campaign.campaign_id}
                        className="group hover:bg-gradient-to-r hover:from-navy-700/40 hover:to-navy-600/40 cursor-pointer transition-all duration-200 border-b border-navy-500/10"
                        onClick={() => navigate(`/dashboard/campaign/${campaign.campaign_id}`)}
                      >
                        <td className="px-6 py-5">
                          <div className="flex items-center gap-3">
                            <div className="flex items-center justify-center w-8 h-8 rounded-lg bg-gradient-to-br from-cyan-500/20 to-blue-500/20 border border-cyan-500/30 text-cyan-400 font-bold text-sm">
                              {index + 1}
                            </div>
                            <span className="text-sm font-semibold text-white group-hover:text-cyan-400 transition-colors">
                              {campaign.campaign_name}
                            </span>
                          </div>
                        </td>
                        <td className="px-6 py-5 text-center">
                          <Badge variant={campaign.status === 'Active' ? 'success' : 'default'} className="shadow-sm">
                            {campaign.status}
                          </Badge>
                        </td>
                        <td className="px-6 py-5 text-sm text-right font-medium text-gray-300 group-hover:text-white transition-colors">
                          {formatNumber(campaign.impressions)}
                        </td>
                        <td className="px-6 py-5 text-sm text-right font-medium text-gray-300 group-hover:text-white transition-colors">
                          {formatNumber(campaign.clicks)}
                        </td>
                        <td className="px-6 py-5 text-sm text-right font-semibold text-blue-400 group-hover:text-blue-300 transition-colors">
                          {formatPercent(campaign.ctr)}
                        </td>
                        <td className="px-6 py-5 text-sm text-right font-semibold text-yellow-400 group-hover:text-yellow-300 transition-colors">
                          {formatCurrency(campaign.cost)}
                        </td>
                        <td className="px-6 py-5 text-sm text-right font-semibold text-green-400 group-hover:text-green-300 transition-colors">
                          {formatNumber(campaign.conversions)}
                        </td>
                        <td className="px-6 py-5 text-sm text-right">
                          <span className="inline-flex items-center justify-center px-3 py-1 rounded-full bg-cyan-500/10 border border-cyan-500/30 font-bold text-cyan-400 group-hover:bg-cyan-500/20 transition-colors">
                            {campaign.roas.toFixed(2)}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>
        )}

        {/* Empty State */}
        {!isLoading && campaigns.length === 0 && kpis && (
          <Card className="mb-6">
            <CardContent className="py-12 text-center">
              <p className="text-gray-400">No campaign data available for the selected period</p>
              <p className="text-gray-500 text-sm mt-2">Try selecting a different date range</p>
            </CardContent>
          </Card>
        )}
      </main>
    </div>
  )
}
