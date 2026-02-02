import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { TrendingUp, TrendingDown, Download, AlertCircle } from 'lucide-react'
import { LineChart, Line, ResponsiveContainer } from 'recharts'
import { Button } from '../components/ui/Button'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { ProfileButton } from '../components/ProfileButton'
import { formatCurrency, formatNumber, formatPercent } from '../lib/utils'
import { analyticsApi } from '../services/analyticsApi'
import { authApi } from '../services/authApi'
import type { KPIResponse, CampaignSummary } from '../services/analyticsApi'

export const ClientDashboard = () => {
  const navigate = useNavigate()

  // State
  const [kpis, setKpis] = useState<KPIResponse | null>(null)
  const [campaigns, setCampaigns] = useState<CampaignSummary[]>([])
  const [dateRange, setDateRange] = useState<number>(30)
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Load data on mount and when date range changes
  useEffect(() => {
    loadDashboardData()
  }, [dateRange])

  const loadDashboardData = async () => {
    setIsLoading(true)
    setError(null)

    try {
      // Get client's allowed campaign IDs
      const allowedCampaignIds = authApi.getAllowedCampaignIds()
      const campaignIds = allowedCampaignIds && Array.isArray(allowedCampaignIds) ? allowedCampaignIds : undefined

      const options = {
        days: dateRange,
        campaign_ids: campaignIds
      }

      // Load all data in parallel
      const [kpisData, campaignsData] = await Promise.all([
        analyticsApi.getKPIs(options),
        analyticsApi.getCampaigns(options)
      ])

      setKpis(kpisData)
      setCampaigns(campaignsData)
    } catch (err) {
      console.error('Error loading dashboard data:', err)
      setError(`Failed to load dashboard data: ${err instanceof Error ? err.message : 'Unknown error'}`)
    } finally {
      setIsLoading(false)
    }
  }

  const handleExport = () => {
    if (campaigns.length > 0) {
      const user = authApi.getUser()
      const filename = `${user?.full_name || 'campaigns'}_${dateRange}days`
      analyticsApi.exportCampaignsToCSV(campaigns, filename)
    }
  }

  const kpiCards = [
    { label: 'Leads', key: 'leads' as const, format: formatNumber },
    { label: 'VOB', key: 'vob' as const, format: formatNumber },
    { label: 'Admissions', key: 'admissions' as const, format: formatNumber },
    { label: 'Click→Lead %', key: 'click_to_lead_rate' as const, format: (v: number) => `${v.toFixed(2)}%` },
    { label: 'Cost/Conv', key: 'cost_per_conversion' as const, format: formatCurrency },
    { label: 'ROAS', key: 'roas' as const, format: (v: number) => v.toFixed(2) },
  ]

  return (
    <div className="min-h-screen hexagon-bg">
      {/* Header */}
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-50 relative shadow-lg shadow-cyan-500/5">
        {/* Subtle top glow line */}
        <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/30 to-transparent"></div>

        <div className="max-w-7xl mx-auto">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-4">
              <div className="relative group">
                <div className="absolute -inset-1 bg-gradient-to-r from-cyan-500 to-blue-600 rounded-xl opacity-30 group-hover:opacity-50 blur transition duration-300"></div>
                <img src="/clearpath-logo.png" alt="ClarionLabs.AI Logo" className="relative h-11 w-11 object-contain" />
              </div>
              <div className="flex flex-col">
                <h1 className="text-2xl font-bold bg-gradient-to-r from-white via-cyan-100 to-blue-100 bg-clip-text text-transparent">
                  Performance Dashboard
                </h1>
                <p className="text-xs text-cyan-500/70 font-medium">Real-time Campaign Analytics</p>
              </div>
            </div>
            <ProfileButton />
          </div>

          <div className="flex items-center gap-4">
            <Select value={dateRange.toString()} onValueChange={(val: string) => setDateRange(Number(val))} disabled={isLoading}>
              <SelectTrigger className="px-4 py-2 bg-background border border-navy-500/50 text-white rounded-brand focus-ring">
                <SelectValue placeholder="Last 30 days" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="7">Last 7 days</SelectItem>
                <SelectItem value="30">Last 30 days</SelectItem>
                <SelectItem value="90">Last 90 days</SelectItem>
              </SelectContent>
            </Select>

            {campaigns.length > 0 && (
              <Button variant="secondary" size="sm" onClick={handleExport} disabled={isLoading}>
                <Download className="w-4 h-4 mr-2" />
                Export Data
              </Button>
            )}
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
          <Card className="mb-6">
            <CardHeader>
              <CardTitle className="text-xl">Campaign Performance</CardTitle>
            </CardHeader>
            <CardContent className="relative">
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
                  <thead className="bg-navy-700/50 border-b border-navy-500/50">
                    <tr>
                      <th className="px-4 py-3 text-left text-xs font-semibold text-cyan-400 uppercase">Name</th>
                      <th className="px-4 py-3 text-left text-xs font-semibold text-cyan-400 uppercase">Status</th>
                      <th className="px-4 py-3 text-right text-xs font-semibold text-cyan-400 uppercase">Impressions</th>
                      <th className="px-4 py-3 text-right text-xs font-semibold text-cyan-400 uppercase">Clicks</th>
                      <th className="px-4 py-3 text-right text-xs font-semibold text-cyan-400 uppercase">CTR</th>
                      <th className="px-4 py-3 text-right text-xs font-semibold text-cyan-400 uppercase">Cost</th>
                      <th className="px-4 py-3 text-right text-xs font-semibold text-cyan-400 uppercase">Conversions</th>
                      <th className="px-4 py-3 text-right text-xs font-semibold text-cyan-400 uppercase">ROAS</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-navy-500/30">
                    {campaigns.map((campaign) => (
                      <tr
                        key={campaign.campaign_id}
                        className="hover:bg-navy-700/30 cursor-pointer transition-colors"
                        onClick={() => navigate(`/dashboard/campaign/${campaign.campaign_id}`)}
                      >
                        <td className="px-4 py-3 text-sm text-white font-medium">{campaign.campaign_name}</td>
                        <td className="px-4 py-3">
                          <Badge variant={campaign.status === 'Active' ? 'success' : 'default'}>
                            {campaign.status}
                          </Badge>
                        </td>
                        <td className="px-4 py-3 text-sm text-gray-300 text-right">{formatNumber(campaign.impressions)}</td>
                        <td className="px-4 py-3 text-sm text-gray-300 text-right">{formatNumber(campaign.clicks)}</td>
                        <td className="px-4 py-3 text-sm text-gray-300 text-right">{formatPercent(campaign.ctr)}</td>
                        <td className="px-4 py-3 text-sm text-gray-300 text-right">{formatCurrency(campaign.cost)}</td>
                        <td className="px-4 py-3 text-sm text-gray-300 text-right">{formatNumber(campaign.conversions)}</td>
                        <td className="px-4 py-3 text-sm text-gray-300 text-right font-medium text-cyan-400">
                          {campaign.roas.toFixed(2)}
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
