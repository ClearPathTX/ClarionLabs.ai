import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { TrendingUp, TrendingDown, Download, AlertCircle, ArrowUp, ArrowDown, Globe } from 'lucide-react'
import { LineChart, Line, ResponsiveContainer } from 'recharts'
import { Button } from '../components/ui/Button'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
import { ProfileButton } from '../components/ProfileButton'
import { formatCurrency, formatNumber, formatPercent } from '../lib/utils'
import { analyticsApi } from '../services/analyticsApi'
import { authApi } from '../services/authApi'
import type { KPIResponse, CampaignSummary, LandingPageRow } from '../services/analyticsApi'

export const Dashboard = () => {
  const navigate = useNavigate()

  // State
  const [kpis, setKpis] = useState<KPIResponse | null>(null)
  const [campaigns, setCampaigns] = useState<CampaignSummary[]>([])
  const [landingPages, setLandingPages] = useState<LandingPageRow[]>([])
  const [lpSortColumn, setLpSortColumn] = useState<keyof LandingPageRow>('total_calls')
  const [lpSortDirection, setLpSortDirection] = useState<'asc' | 'desc'>('desc')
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
      const [kpisData, campaignsData, landingPagesData] = await Promise.all([
        analyticsApi.getKPIs(options),
        analyticsApi.getCampaigns(options),
        analyticsApi.getLandingPages(options),
      ])

      setKpis(kpisData)
      setCampaigns(campaignsData)
      setLandingPages(landingPagesData)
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

  const fmtTalkTime = (secs: number | null): string => {
    if (!secs || secs <= 0) return '—'
    const m = Math.floor(secs / 60)
    const s = Math.round(secs % 60)
    return `${m}:${s.toString().padStart(2, '0')}`
  }

  const handleLpSort = (column: keyof LandingPageRow) => {
    if (lpSortColumn === column) {
      setLpSortDirection(lpSortDirection === 'asc' ? 'desc' : 'asc')
    } else {
      setLpSortColumn(column)
      setLpSortDirection('desc')
    }
  }

  const sortedLandingPages = [...landingPages].sort((a, b) => {
    const aVal = a[lpSortColumn]
    const bVal = b[lpSortColumn]
    if (aVal === null || aVal === undefined) return 1
    if (bVal === null || bVal === undefined) return -1
    if (aVal < bVal) return lpSortDirection === 'asc' ? -1 : 1
    if (aVal > bVal) return lpSortDirection === 'asc' ? 1 : -1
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
    <div className="min-h-screen bg-gradient-to-br from-navy-900 via-navy-800 to-navy-900">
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
                  Google Analytics
                </h1>
                <p className="text-xs text-cyan-500/70 font-medium">Real-time KPIs & metrics</p>
              </div>
            </div>
            <div className="flex items-center gap-3">
              <button
                onClick={() => navigate('/home')}
                className="px-4 py-2 text-sm font-medium text-cyan-100 bg-navy-800/50 hover:bg-navy-700/50 border border-cyan-500/20 hover:border-cyan-500/40 rounded-xl transition-all duration-300 hover:shadow-lg hover:shadow-cyan-400/20"
              >
                ← Back to Home
              </button>
              <ProfileButton />
            </div>
          </div>

          <div className="flex items-center gap-4 flex-wrap" key="date-picker-v2">
            <Select
              value={isCustomDateRange ? 'custom' : String(dateRange)}
              onValueChange={(v) => handleDateRangeChange(v)}
              disabled={isLoading}
            >
              <SelectTrigger className="px-4 py-2.5 bg-navy-900/80 border-2 border-cyan-500/30 text-white rounded-xl focus:border-cyan-500/50 focus:outline-none focus:ring-2 focus:ring-cyan-500/20 transition-all shadow-lg shadow-cyan-500/5 hover:border-cyan-500/40">
                <SelectValue placeholder="Select date range" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="7">Last 7 days</SelectItem>
                <SelectItem value="30">Last 30 days</SelectItem>
                <SelectItem value="90">Last 90 days</SelectItem>
                <SelectItem value="365">Last 365 days</SelectItem>
                <SelectItem value="9999">All time</SelectItem>
                <SelectItem value="custom">Custom range</SelectItem>
              </SelectContent>
            </Select>

            {isCustomDateRange && (
              <div className="flex items-center gap-3 flex-wrap">
                {/* Start Date Selectors */}
                <div className="flex flex-col gap-1">
                  <label className="text-xs text-cyan-400/70 font-medium">Start Date</label>
                  <div className="flex gap-2">
                    <Select
                      value={customStartDate ? customStartDate.split('-')[1] : '01'}
                      onValueChange={(val) => {
                        const [year, , day] = customStartDate ? customStartDate.split('-') : ['2020', '01', '01']
                        setCustomStartDate(`${year}-${val}-${day}`)
                      }}
                      disabled={isLoading}
                    >
                      <SelectTrigger className="px-3 py-2 bg-navy-900/80 border-2 border-cyan-500/30 text-white text-sm rounded-xl focus:border-cyan-500/50 focus:outline-none focus:ring-2 focus:ring-cyan-500/20 transition-all hover:border-cyan-500/40">
                        <SelectValue placeholder="Month" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="01">January</SelectItem>
                        <SelectItem value="02">February</SelectItem>
                        <SelectItem value="03">March</SelectItem>
                        <SelectItem value="04">April</SelectItem>
                        <SelectItem value="05">May</SelectItem>
                        <SelectItem value="06">June</SelectItem>
                        <SelectItem value="07">July</SelectItem>
                        <SelectItem value="08">August</SelectItem>
                        <SelectItem value="09">September</SelectItem>
                        <SelectItem value="10">October</SelectItem>
                        <SelectItem value="11">November</SelectItem>
                        <SelectItem value="12">December</SelectItem>
                      </SelectContent>
                    </Select>
                    <Select
                      value={customStartDate ? customStartDate.split('-')[2] : '01'}
                      onValueChange={(val) => {
                        const [year, month] = customStartDate ? customStartDate.split('-') : ['2020', '01']
                        setCustomStartDate(`${year}-${month}-${val}`)
                      }}
                      disabled={isLoading}
                    >
                      <SelectTrigger className="px-3 py-2 bg-navy-900/80 border-2 border-cyan-500/30 text-white text-sm rounded-xl focus:border-cyan-500/50 focus:outline-none focus:ring-2 focus:ring-cyan-500/20 transition-all hover:border-cyan-500/40">
                        <SelectValue placeholder="Day" />
                      </SelectTrigger>
                      <SelectContent>
                        {Array.from({length: 31}, (_, i) => i + 1).map(day => (
                          <SelectItem key={day} value={day.toString().padStart(2, '0')}>{day}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <Select
                      value={customStartDate ? customStartDate.split('-')[0] : '2020'}
                      onValueChange={(val) => {
                        const [, month, day] = customStartDate ? customStartDate.split('-') : ['2020', '01', '01']
                        setCustomStartDate(`${val}-${month}-${day}`)
                      }}
                      disabled={isLoading}
                    >
                      <SelectTrigger className="px-3 py-2 bg-navy-900/80 border-2 border-cyan-500/30 text-white text-sm rounded-xl focus:border-cyan-500/50 focus:outline-none focus:ring-2 focus:ring-cyan-500/20 transition-all hover:border-cyan-500/40">
                        <SelectValue placeholder="Year" />
                      </SelectTrigger>
                      <SelectContent>
                        {Array.from({length: 7}, (_, i) => new Date().getFullYear() - i).map(year => (
                          <SelectItem key={year} value={year.toString()}>{year}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                </div>

                <div className="mt-5 px-2 py-1 bg-cyan-500/10 rounded-lg border border-cyan-500/20">
                  <span className="text-cyan-400">→</span>
                </div>

                {/* End Date Selectors */}
                <div className="flex flex-col gap-1">
                  <label className="text-xs text-cyan-400/70 font-medium">End Date</label>
                  <div className="flex gap-2">
                    <Select
                      value={customEndDate ? customEndDate.split('-')[1] : '01'}
                      onValueChange={(val) => {
                        const [year, , day] = customEndDate ? customEndDate.split('-') : [String(new Date().getFullYear()), '01', '01']
                        setCustomEndDate(`${year}-${val}-${day}`)
                      }}
                      disabled={isLoading}
                    >
                      <SelectTrigger className="px-3 py-2 bg-navy-900/80 border-2 border-cyan-500/30 text-white text-sm rounded-xl focus:border-cyan-500/50 focus:outline-none focus:ring-2 focus:ring-cyan-500/20 transition-all hover:border-cyan-500/40">
                        <SelectValue placeholder="Month" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="01">January</SelectItem>
                        <SelectItem value="02">February</SelectItem>
                        <SelectItem value="03">March</SelectItem>
                        <SelectItem value="04">April</SelectItem>
                        <SelectItem value="05">May</SelectItem>
                        <SelectItem value="06">June</SelectItem>
                        <SelectItem value="07">July</SelectItem>
                        <SelectItem value="08">August</SelectItem>
                        <SelectItem value="09">September</SelectItem>
                        <SelectItem value="10">October</SelectItem>
                        <SelectItem value="11">November</SelectItem>
                        <SelectItem value="12">December</SelectItem>
                      </SelectContent>
                    </Select>
                    <Select
                      value={customEndDate ? customEndDate.split('-')[2] : '01'}
                      onValueChange={(val) => {
                        const [year, month] = customEndDate ? customEndDate.split('-') : [String(new Date().getFullYear()), '01']
                        setCustomEndDate(`${year}-${month}-${val}`)
                      }}
                      disabled={isLoading}
                    >
                      <SelectTrigger className="px-3 py-2 bg-navy-900/80 border-2 border-cyan-500/30 text-white text-sm rounded-xl focus:border-cyan-500/50 focus:outline-none focus:ring-2 focus:ring-cyan-500/20 transition-all hover:border-cyan-500/40">
                        <SelectValue placeholder="Day" />
                      </SelectTrigger>
                      <SelectContent>
                        {Array.from({length: 31}, (_, i) => i + 1).map(day => (
                          <SelectItem key={day} value={day.toString().padStart(2, '0')}>{day}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <Select
                      value={customEndDate ? customEndDate.split('-')[0] : '2025'}
                      onValueChange={(val) => {
                        const [, month, day] = customEndDate ? customEndDate.split('-') : [String(new Date().getFullYear()), '01', '01']
                        setCustomEndDate(`${val}-${month}-${day}`)
                      }}
                      disabled={isLoading}
                    >
                      <SelectTrigger className="px-3 py-2 bg-navy-900/80 border-2 border-cyan-500/30 text-white text-sm rounded-xl focus:border-cyan-500/50 focus:outline-none focus:ring-2 focus:ring-cyan-500/20 transition-all hover:border-cyan-500/40">
                        <SelectValue placeholder="Year" />
                      </SelectTrigger>
                      <SelectContent>
                        {Array.from({length: 7}, (_, i) => new Date().getFullYear() - i).map(year => (
                          <SelectItem key={year} value={year.toString()}>{year}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                </div>

                <button
                  onClick={applyCustomDateRange}
                  disabled={isLoading || !customStartDate || !customEndDate}
                  className="mt-5 px-5 py-2 bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-white text-sm font-semibold rounded-xl shadow-lg shadow-cyan-500/30 hover:shadow-cyan-500/50 transition-all disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  Apply
                </button>
              </div>
            )}

            <div className="px-3 py-1.5 bg-navy-800/50 border border-cyan-500/20 rounded-xl">
              <span className="text-xs text-cyan-400 font-medium">{campaigns.length}</span>
              <span className="text-xs text-gray-400 ml-1">campaign{campaigns.length !== 1 ? 's' : ''}</span>
            </div>
          </div>
        </div>

        {/* Bottom subtle glow line */}
        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent"></div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-6 py-6">
        {/* Error State */}
        {error && (
          <div className="bg-gradient-to-br from-red-500/20 via-red-500/10 to-navy-900/80 backdrop-blur-xl rounded-2xl border-2 border-red-500/40 p-6 mb-6 shadow-lg shadow-red-500/10">
            <div className="flex items-start gap-4">
              <div className="p-3 rounded-xl bg-red-500/20 border border-red-500/30">
                <AlertCircle className="w-6 h-6 text-red-400" />
              </div>
              <div className="flex-1">
                <p className="text-red-400 font-semibold text-lg">Error Loading Data</p>
                <p className="text-red-300/80 text-sm mt-1">{error}</p>
                <button
                  onClick={loadDashboardData}
                  className="mt-4 px-4 py-2 bg-red-500/20 hover:bg-red-500/30 text-red-300 text-sm font-medium rounded-xl border border-red-500/30 hover:border-red-500/50 transition-all"
                >
                  Try Again
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Loading State */}
        {isLoading && !kpis && (
          <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/30 p-12 shadow-lg shadow-cyan-500/10 text-center mb-6">
            <div className="relative inline-block mb-4">
              <div className="w-12 h-12 rounded-full border-4 border-cyan-500/30 border-t-cyan-400 animate-spin"></div>
              <div className="absolute inset-0 w-12 h-12 rounded-full border-4 border-transparent border-b-blue-500/50 animate-spin" style={{ animationDirection: 'reverse', animationDuration: '1.5s' }}></div>
            </div>
            <p className="text-cyan-100 font-medium">Loading dashboard data...</p>
            <p className="text-cyan-500/50 text-sm mt-1">Please wait while we fetch your analytics</p>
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
                <div key={key} className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/30 p-5 shadow-lg shadow-cyan-500/5 hover:shadow-cyan-500/10 transition-all">
                  <div className="text-sm font-medium text-gray-400 mb-3">{label}</div>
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
                  <div className="mt-3 h-8 min-w-0">
                    <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                      <LineChart data={data.trend.map((v) => ({ v }))}>
                        <Line type="monotone" dataKey="v" stroke="#06b6d4" strokeWidth={2} dot={false} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              )
            })}
          </div>
        )}

        {/* Campaigns Table */}
        {campaigns.length > 0 && (
          <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/30 shadow-lg shadow-cyan-500/5 mb-6 overflow-hidden">
            <div className="px-6 py-4 border-b border-cyan-500/20">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-2xl font-bold bg-gradient-to-r from-white to-cyan-100 bg-clip-text text-transparent">
                    Campaign Performance
                  </h3>
                  <p className="text-sm text-gray-400 mt-1">Click any campaign to view detailed analytics</p>
                </div>
                <Button variant="secondary" size="sm" onClick={handleExport} disabled={isLoading} className="shadow-lg hover:shadow-cyan-500/20">
                  <Download className="w-4 h-4 mr-2" />
                  Export
                </Button>
              </div>
            </div>
            <div className="relative">
              {isLoading && (
                <div className="absolute inset-0 bg-navy-900/80 backdrop-blur-sm flex items-center justify-center z-10">
                  <div className="text-center">
                    <div className="inline-block animate-spin rounded-full h-8 w-8 border-b-2 border-cyan-500 mb-2"></div>
                    <p className="text-sm text-gray-400">Updating campaigns...</p>
                  </div>
                </div>
              )}
              <div className="overflow-x-auto">
                <table className="w-full">
                  <thead>
                    <tr className="bg-gradient-to-r from-cyan-500/10 to-blue-500/10 border-b border-cyan-500/30">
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
                        className="group hover:bg-cyan-500/5 cursor-pointer transition-all duration-200"
                        onClick={() => {
                          const isSaaS = localStorage.getItem('is_saas_user') === 'true'
                          navigate(isSaaS ? `/saas/campaign/${campaign.campaign_id}` : `/dashboard/campaign/${campaign.campaign_id}`)
                        }}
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
                          <span className={`px-3 py-1 rounded-full text-xs font-semibold ${
                            campaign.status === 'Active'
                              ? 'bg-green-500/20 text-green-400 border border-green-500/30'
                              : 'bg-gray-500/20 text-gray-400 border border-gray-500/30'
                          }`}>
                            {campaign.status}
                          </span>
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
            </div>
          </div>
        )}

        {/* Landing Page Performance */}
        {sortedLandingPages.length > 0 && (
          <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/30 shadow-lg shadow-cyan-500/5 mb-6 overflow-hidden">
            <div className="px-6 py-4 border-b border-cyan-500/20">
              <div className="flex items-center gap-3">
                <div className="p-2 rounded-xl bg-gradient-to-br from-cyan-500/20 to-blue-500/20 border border-cyan-500/30">
                  <Globe className="w-5 h-5 text-cyan-400" />
                </div>
                <div>
                  <h3 className="text-2xl font-bold bg-gradient-to-r from-white to-cyan-100 bg-clip-text text-transparent">
                    Landing Page Performance
                  </h3>
                  <p className="text-sm text-gray-400 mt-0.5">Call & lead funnel by landing page — top {sortedLandingPages.length} pages</p>
                </div>
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="bg-gradient-to-r from-cyan-500/10 to-blue-500/10 border-b border-cyan-500/30">
                    <th className="px-6 py-4 text-left text-xs font-bold text-cyan-400 uppercase tracking-wider">Landing Page</th>
                    {(
                      [
                        { col: 'total_calls' as const, label: 'Calls' },
                        { col: 'total_leads' as const, label: 'Leads' },
                        { col: 'vob_count' as const, label: 'VOB' },
                        { col: 'admissions_count' as const, label: 'Admissions' },
                        { col: 'call_to_lead_rate' as const, label: 'Call→Lead %' },
                        { col: 'lead_to_vob_rate' as const, label: 'Lead→VOB %' },
                        { col: 'vob_to_admission_rate' as const, label: 'VOB→Admit %' },
                        { col: 'avg_talk_time_seconds' as const, label: 'Avg Talk' },
                        { col: 'top_search_term' as const, label: 'Top Keyword' },
                        { col: 'est_cost_per_lead' as const, label: 'Est. Cost/Lead' },
                      ] as { col: keyof LandingPageRow; label: string }[]
                    ).map(({ col, label }) => (
                      <th
                        key={col}
                        className="px-6 py-4 text-right text-xs font-bold text-cyan-400 uppercase tracking-wider cursor-pointer hover:text-cyan-300 transition-colors select-none"
                        onClick={() => handleLpSort(col)}
                      >
                        <div className="flex items-center justify-end gap-2">
                          <span>{label}</span>
                          {lpSortColumn === col && (
                            lpSortDirection === 'asc'
                              ? <ArrowUp className="w-4 h-4" />
                              : <ArrowDown className="w-4 h-4" />
                          )}
                        </div>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-navy-500/20">
                  {sortedLandingPages.map((lp, index) => (
                    <tr key={lp.landing_page_url} className="group hover:bg-cyan-500/5 transition-all duration-200">
                      <td className="px-6 py-4">
                        <div className="flex items-center gap-3">
                          <div className="flex items-center justify-center w-7 h-7 rounded-lg bg-gradient-to-br from-cyan-500/20 to-blue-500/20 border border-cyan-500/30 text-cyan-400 font-bold text-xs shrink-0">
                            {index + 1}
                          </div>
                          <div className="min-w-0">
                            <p className="text-sm font-semibold text-white truncate max-w-xs group-hover:text-cyan-400 transition-colors" title={lp.landing_page_url}>
                              {lp.display_url}
                            </p>
                          </div>
                        </div>
                      </td>
                      <td className="px-6 py-4 text-sm text-right font-bold text-white">{lp.total_calls.toLocaleString()}</td>
                      <td className="px-6 py-4 text-sm text-right font-medium text-green-400">{lp.total_leads.toLocaleString()}</td>
                      <td className="px-6 py-4 text-sm text-right font-medium text-blue-400">{lp.vob_count.toLocaleString()}</td>
                      <td className="px-6 py-4 text-sm text-right font-medium text-purple-400">{lp.admissions_count.toLocaleString()}</td>
                      <td className="px-6 py-4 text-sm text-right font-semibold text-cyan-400">
                        {lp.call_to_lead_rate > 0 ? `${lp.call_to_lead_rate}%` : '—'}
                      </td>
                      <td className="px-6 py-4 text-sm text-right font-semibold text-yellow-400">
                        {lp.lead_to_vob_rate > 0 ? `${lp.lead_to_vob_rate}%` : '—'}
                      </td>
                      <td className="px-6 py-4 text-sm text-right">
                        <span className={`inline-flex items-center justify-center px-3 py-1 rounded-full text-xs font-bold border ${
                          lp.vob_to_admission_rate >= 50
                            ? 'bg-green-500/10 text-green-400 border-green-500/30'
                            : lp.vob_to_admission_rate > 0
                              ? 'bg-yellow-500/10 text-yellow-400 border-yellow-500/30'
                              : 'bg-gray-500/10 text-gray-500 border-gray-500/20'
                        }`}>
                          {lp.vob_to_admission_rate > 0 ? `${lp.vob_to_admission_rate}%` : '—'}
                        </span>
                      </td>
                      <td className="px-6 py-4 text-sm text-right font-medium text-gray-300">
                        {fmtTalkTime(lp.avg_talk_time_seconds)}
                      </td>
                      <td className="px-6 py-4 text-sm text-right max-w-[140px]">
                        {lp.top_search_term
                          ? <span className="inline-block px-2 py-0.5 rounded bg-cyan-500/10 border border-cyan-500/20 text-cyan-300 text-xs truncate max-w-full" title={lp.top_search_term}>{lp.top_search_term}</span>
                          : <span className="text-gray-600">—</span>
                        }
                      </td>
                      <td className="px-6 py-4 text-sm text-right font-semibold text-yellow-400">
                        {lp.est_cost_per_lead != null && lp.est_cost_per_lead > 0
                          ? formatCurrency(lp.est_cost_per_lead)
                          : '—'
                        }
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* Empty State */}
        {!isLoading && campaigns.length === 0 && kpis && (
          <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/30 shadow-lg shadow-cyan-500/5 mb-6 p-12">
            <div className="text-center">
              <div className="inline-flex items-center justify-center w-16 h-16 rounded-2xl bg-gradient-to-br from-cyan-500/20 to-blue-500/20 border-2 border-cyan-500/30 mb-4">
                <AlertCircle className="w-8 h-8 text-cyan-400" />
              </div>
              <p className="text-white text-lg font-medium mb-1">No campaign data available</p>
              <p className="text-cyan-500/70 text-sm">Try selecting a different date range to see your campaigns</p>
            </div>
          </div>
        )}
      </main>
    </div>
  )
}
