import { useState, useEffect } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { ArrowLeft, AlertCircle, ArrowUp, ArrowDown, Info } from 'lucide-react'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
import { authApi } from '../services/authApi'
import {
  LineChart,
  Line,
  BarChart,
  Bar,
  PieChart,
  Pie,
  Cell,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Legend
} from 'recharts'
import { Button } from '../components/ui/Button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/Card'
import { ProfileButton } from '../components/ProfileButton'
import { ClarionMark } from '../components/brand/ClarionMark'
import { Badge } from '../components/ui/Badge'
import { formatCurrency, formatNumber, formatPercent } from '../lib/utils'
import { analyticsApi } from '../services/analyticsApi'
import type { CampaignDetailResponse } from '../types/campaign'

export const CampaignDetail = () => {
  const { campaignId } = useParams<{ campaignId: string }>()
  const navigate = useNavigate()

  const [data, setData] = useState<CampaignDetailResponse | null>(null)
  const [dateRange, setDateRange] = useState<number>(30)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [sortColumn, setSortColumn] = useState<string | null>(null)
  const [sortDirection, setSortDirection] = useState<'asc' | 'desc'>('desc')

  useEffect(() => {
    if (campaignId) {
      loadCampaignDetails()
    }
  }, [campaignId, dateRange])

  const loadCampaignDetails = async () => {
    if (!campaignId) return

    setIsLoading(true)
    setError(null)

    try {
      const campaignData = await analyticsApi.getCampaignDetails(parseInt(campaignId), dateRange)
      setData(campaignData)
    } catch (err) {
      console.error('Error loading campaign details:', err)
      setError(err instanceof Error ? err.message : 'Failed to load campaign details')
    } finally {
      setIsLoading(false)
    }
  }

  const handleSort = (column: string) => {
    if (sortColumn === column) {
      // Toggle direction if clicking same column
      setSortDirection(sortDirection === 'asc' ? 'desc' : 'asc')
    } else {
      // New column, default to descending
      setSortColumn(column)
      setSortDirection('desc')
    }
  }

  const SortableHeader = ({ column, label, align = 'right' }: {
    column: string
    label: string
    align?: 'left' | 'center' | 'right'
  }) => {
    const isActive = sortColumn === column
    const alignClass = align === 'left' ? 'text-left' : align === 'center' ? 'text-center' : 'text-right'

    return (
      <th
        className={`px-4 py-2 ${alignClass} text-xs font-semibold text-cyan-400 cursor-pointer hover:text-cyan-300 transition-colors select-none`}
        onClick={() => handleSort(column)}
      >
        <div className={`flex items-center gap-2 ${align === 'right' ? 'justify-end' : align === 'center' ? 'justify-center' : 'justify-start'}`}>
          <span>{label}</span>
          {isActive && (
            sortDirection === 'asc' ?
              <ArrowUp className="w-3 h-3" /> :
              <ArrowDown className="w-3 h-3" />
          )}
        </div>
      </th>
    )
  }

  if (isLoading) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-navy-900 via-navy-800 to-navy-900 flex items-center justify-center">
        <div className="text-center">
          <div className="relative inline-block mb-4">
            <div className="w-12 h-12 rounded-full border-4 border-cyan-500/30 border-t-cyan-400 animate-spin"></div>
            <div className="absolute inset-0 w-12 h-12 rounded-full border-4 border-transparent border-b-blue-500/50 animate-spin" style={{ animationDirection: 'reverse', animationDuration: '1.5s' }}></div>
          </div>
          <p className="text-cyan-100 font-medium">Loading campaign details...</p>
          <p className="text-cyan-500/50 text-sm mt-1">Please wait while we fetch your data</p>
        </div>
      </div>
    )
  }

  const dashboardPath = localStorage.getItem('is_saas_user') === 'true' ? '/saas/analytics' : '/dashboard'

  if (error || !data) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-navy-900 via-navy-800 to-navy-900">
        <div className="max-w-app mx-auto px-6 py-6">
          <button
            onClick={() => navigate(dashboardPath)}
            className="px-4 py-2 text-sm font-medium text-cyan-100 bg-navy-800/50 hover:bg-navy-700/50 border border-cyan-500/20 hover:border-cyan-500/40 rounded-xl transition-all duration-300 hover:shadow-lg hover:shadow-cyan-400/20 flex items-center gap-2"
          >
            <ArrowLeft className="w-4 h-4" />
            Back to Dashboard
          </button>
          <div className="bg-gradient-to-br from-red-500/20 via-red-500/10 to-navy-900/80 backdrop-blur-xl rounded-2xl border-2 border-red-500/40 p-6 mt-6 shadow-lg shadow-red-500/10">
            <div className="flex items-start gap-4">
              <div className="p-3 rounded-xl bg-red-500/20 border border-red-500/30">
                <AlertCircle className="w-6 h-6 text-red-400" />
              </div>
              <div className="flex-1">
                <p className="text-red-400 font-semibold text-lg">Error Loading Campaign</p>
                <p className="text-red-300/80 text-sm mt-1">{error || 'Campaign not found'}</p>
                <button
                  onClick={() => navigate(dashboardPath)}
                  className="mt-4 px-4 py-2 bg-red-500/20 hover:bg-red-500/30 text-red-300 text-sm font-medium rounded-xl border border-red-500/30 hover:border-red-500/50 transition-all"
                >
                  Return to Dashboard
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    )
  }

  const COLORS = ['#0080ff', '#00e6e6', '#ff6b9d', '#ffc233', '#a78bfa', '#34d399']

  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-900 via-navy-800 to-navy-900">
      {/* Header */}
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-50 relative shadow-lg shadow-cyan-500/5">
        {/* Subtle top glow line */}
        <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/30 to-transparent"></div>

        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-6">
            {/* Logo */}
            <div className="relative group">
              <div className="absolute -inset-1 bg-clarion-rose-soft rounded-xl opacity-40 group-hover:opacity-70 blur transition duration-300"></div>
              <span className="relative inline-flex"><ClarionMark size={44} /></span>
            </div>

            {/* Back Button */}
            <Button
              variant="tertiary"
              size="sm"
              onClick={() => navigate(dashboardPath)}
              className="hover:bg-cyan-500/10 hover:border-cyan-500/30 hover:shadow-lg hover:shadow-cyan-400/20 transition-all duration-300"
            >
              <ArrowLeft className="w-4 h-4 mr-2" />
              Back to Dashboard
            </Button>
          </div>

          <div className="flex items-center gap-4">
            <Select value={dateRange.toString()} onValueChange={(val) => setDateRange(Number(val))}>
              <SelectTrigger className="px-4 py-2 bg-navy-800/80 border border-navy-600/50 text-white rounded-lg focus:ring-2 focus:ring-cyan-500/50 focus:border-cyan-500/60 transition-all duration-300 hover:border-cyan-500/40 shadow-lg shadow-cyan-500/10 hover:shadow-xl hover:shadow-cyan-500/20 cursor-pointer">
                <SelectValue placeholder="Last 30 days" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="7">Last 7 days</SelectItem>
                <SelectItem value="30">Last 30 days</SelectItem>
                <SelectItem value="90">Last 90 days</SelectItem>
                <SelectItem value="9999">All time</SelectItem>
              </SelectContent>
            </Select>
            <ProfileButton />
          </div>
        </div>

        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold bg-gradient-to-r from-white via-cyan-100 to-blue-100 bg-clip-text text-transparent">
              {data.campaign_info.campaign_name}
            </h1>
            <div className="flex items-center gap-3 mt-2 flex-wrap">
              <Badge variant={data.campaign_info.status === 'Active' ? 'success' : 'default'} className="shadow-lg">
                {data.campaign_info.status}
              </Badge>
              {data.campaign_info.serving_status && data.campaign_info.serving_status !== data.campaign_info.status && (
                <Badge
                  variant="default"
                  className={`shadow-lg ${
                    data.campaign_info.serving_status === 'SERVING'
                      ? 'bg-green-500/20 text-green-400 border-green-500/30'
                      : 'bg-yellow-500/20 text-yellow-400 border-yellow-500/30'
                  }`}
                >
                  {data.campaign_info.serving_status}
                </Badge>
              )}
              {data.campaign_info.advertising_channel_type && (
                <Badge variant="default" className="shadow-lg bg-blue-500/20 text-blue-400 border-blue-500/30">
                  {data.campaign_info.advertising_channel_type}
                </Badge>
              )}
              <span className="text-sm text-gray-400">Campaign ID: {data.campaign_info.campaign_id}</span>
              {data.campaign_info.start_date && (
                <span className="text-sm text-gray-500">
                  Started: {new Date(data.campaign_info.start_date).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })}
                </span>
              )}
              {data.campaign_info.target_roas != null && (
                <span className="text-sm text-gray-500">
                  Target ROAS: {data.campaign_info.target_roas.toFixed(2)}
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Bottom subtle glow line */}
        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent"></div>
      </header>

      {/* Main Content */}
      <main className="max-w-app mx-auto px-6 py-6">

        {/* Zero-activity banner for campaigns with no performance data */}
        {data.kpis.total_spend === 0 && data.kpis.total_impressions === 0 && (
          <div className="mb-6 rounded-2xl bg-gradient-to-br from-blue-500/10 via-indigo-500/5 to-navy-900/50 border-2 border-blue-500/20 p-5">
            <div className="flex items-start gap-4">
              <div className="p-2.5 rounded-xl bg-blue-500/20 border border-blue-500/30">
                <Info className="w-5 h-5 text-blue-400" />
              </div>
              <div>
                <p className="text-blue-300 font-semibold">No Performance Data Yet</p>
                <p className="text-blue-300/70 text-sm mt-1">
                  This campaign exists in Google Ads but has no recorded impressions or spend
                  for the selected date range. This is normal for newly created, paused, or
                  budget-limited campaigns.
                </p>
                {data.campaign_info.budget_amount != null && (
                  <p className="text-sm text-gray-400 mt-2">
                    Daily Budget: {formatCurrency(data.campaign_info.budget_amount)}
                    {data.campaign_info.bid_strategy_type && ` | Bid Strategy: ${data.campaign_info.bid_strategy_type}`}
                  </p>
                )}
              </div>
            </div>
          </div>
        )}

        {/* KPI Cards Grid */}
        <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-7 gap-4 mb-6">
          <div className="p-4 rounded-2xl bg-gradient-to-br from-green-500/10 via-emerald-500/5 to-navy-900/50 border-2 border-green-500/20 hover:border-green-500/40 shadow-lg shadow-green-500/5 hover:shadow-green-500/10 transition-all duration-300">
            <p className="text-xs font-medium text-green-400/80 mb-1">Total Spend</p>
            <div className="text-xl font-bold text-white">{formatCurrency(data.kpis.total_spend)}</div>
          </div>

          <div className="p-4 rounded-2xl bg-gradient-to-br from-cyan-500/10 via-blue-500/5 to-navy-900/50 border-2 border-cyan-500/20 hover:border-cyan-500/40 shadow-lg shadow-cyan-500/5 hover:shadow-cyan-500/10 transition-all duration-300">
            <p className="text-xs font-medium text-cyan-400/80 mb-1">Conversions</p>
            <div className="text-xl font-bold text-white">{formatNumber(data.kpis.total_conversions)}</div>
          </div>

          <div className="p-4 rounded-2xl bg-gradient-to-br from-blue-500/10 via-indigo-500/5 to-navy-900/50 border-2 border-blue-500/20 hover:border-blue-500/40 shadow-lg shadow-blue-500/5 hover:shadow-blue-500/10 transition-all duration-300">
            <p className="text-xs font-medium text-blue-400/80 mb-1">Clicks</p>
            <div className="text-xl font-bold text-white">{formatNumber(data.kpis.total_clicks)}</div>
          </div>

          <div className="p-4 rounded-2xl bg-gradient-to-br from-purple-500/10 via-fuchsia-500/5 to-navy-900/50 border-2 border-purple-500/20 hover:border-purple-500/40 shadow-lg shadow-purple-500/5 hover:shadow-purple-500/10 transition-all duration-300">
            <p className="text-xs font-medium text-purple-400/80 mb-1">CTR</p>
            <div className="text-xl font-bold text-white">{formatPercent(data.kpis.avg_ctr)}</div>
          </div>

          <div className="p-4 rounded-2xl bg-gradient-to-br from-yellow-500/10 via-amber-500/5 to-navy-900/50 border-2 border-yellow-500/20 hover:border-yellow-500/40 shadow-lg shadow-yellow-500/5 hover:shadow-yellow-500/10 transition-all duration-300">
            <p className="text-xs font-medium text-yellow-400/80 mb-1">Avg CPC</p>
            <div className="text-xl font-bold text-white">{formatCurrency(data.kpis.avg_cpc)}</div>
          </div>

          <div className="p-4 rounded-2xl bg-gradient-to-br from-indigo-500/10 via-violet-500/5 to-navy-900/50 border-2 border-indigo-500/20 hover:border-indigo-500/40 shadow-lg shadow-indigo-500/5 hover:shadow-indigo-500/10 transition-all duration-300">
            <p className="text-xs font-medium text-indigo-400/80 mb-1">Quality Score</p>
            <div className="text-xl font-bold text-white">{data.kpis.avg_quality_score.toFixed(1)}</div>
          </div>

          <div className={`p-4 rounded-2xl transition-all duration-300 ${
            data.kpis.roas >= 2
              ? 'bg-gradient-to-br from-green-500/10 via-emerald-500/5 to-navy-900/50 border-2 border-green-500/20 hover:border-green-500/40 shadow-lg shadow-green-500/5 hover:shadow-green-500/10'
              : data.kpis.roas >= 1
              ? 'bg-gradient-to-br from-yellow-500/10 via-amber-500/5 to-navy-900/50 border-2 border-yellow-500/20 hover:border-yellow-500/40 shadow-lg shadow-yellow-500/5 hover:shadow-yellow-500/10'
              : 'bg-gradient-to-br from-red-500/10 via-rose-500/5 to-navy-900/50 border-2 border-red-500/20 hover:border-red-500/40 shadow-lg shadow-red-500/5 hover:shadow-red-500/10'
          }`}>
            <p className="text-xs font-medium text-gray-400 mb-1">ROAS</p>
            <div className={`text-xl font-bold ${data.kpis.roas >= 2 ? 'text-green-400' : data.kpis.roas >= 1 ? 'text-yellow-400' : 'text-red-400'}`}>
              {data.kpis.roas.toFixed(2)}
            </div>
          </div>
        </div>

        {/* Lead Funnel */}
        <div className="mb-6 rounded-2xl bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 border-2 border-cyan-500/20 shadow-lg shadow-cyan-500/5 hover:border-cyan-500/30 hover:shadow-cyan-500/10 transition-all duration-300 p-6">
          <h3 className="text-lg font-bold text-white mb-4">Lead Funnel</h3>
          <div className="grid grid-cols-1 md:grid-cols-5 gap-4">
            <div className="bg-gradient-to-br from-cyan-500/10 to-navy-900/50 rounded-xl p-4 border-2 border-cyan-500/20 text-center hover:border-cyan-500/40 hover:shadow-lg hover:shadow-cyan-400/20 transition-all duration-300">
              <div className="text-3xl font-bold text-white">{formatNumber(data.lead_funnel.impressions)}</div>
              <div className="text-sm text-gray-400 mt-1">Impressions</div>
              <div className="text-xs text-cyan-400 mt-2">100%</div>
            </div>
            <div className="bg-gradient-to-br from-blue-500/10 to-navy-900/50 rounded-xl p-4 border-2 border-blue-500/20 text-center hover:border-blue-500/40 hover:shadow-lg hover:shadow-blue-400/20 transition-all duration-300">
              <div className="text-3xl font-bold text-white">{formatNumber(data.lead_funnel.clicks)}</div>
              <div className="text-sm text-gray-400 mt-1">Clicks</div>
              <div className="text-xs text-cyan-400 mt-2">{formatPercent(data.lead_funnel.impression_to_click_rate)}</div>
            </div>
            <div className="bg-gradient-to-br from-purple-500/10 to-navy-900/50 rounded-xl p-4 border-2 border-purple-500/20 text-center hover:border-purple-500/40 hover:shadow-lg hover:shadow-purple-400/20 transition-all duration-300">
              <div className="text-3xl font-bold text-white">{formatNumber(data.lead_funnel.leads)}</div>
              <div className="text-sm text-gray-400 mt-1">Leads</div>
              <div className="text-xs text-cyan-400 mt-2">{formatPercent(data.lead_funnel.click_to_lead_rate)}</div>
            </div>
            <div className="bg-gradient-to-br from-yellow-500/10 to-navy-900/50 rounded-xl p-4 border-2 border-yellow-500/20 text-center hover:border-yellow-500/40 hover:shadow-lg hover:shadow-yellow-400/20 transition-all duration-300">
              <div className="text-3xl font-bold text-white">{formatNumber(data.lead_funnel.vob_verified)}</div>
              <div className="text-sm text-gray-400 mt-1">VOB Verified</div>
              <div className="text-xs text-cyan-400 mt-2">{formatPercent(data.lead_funnel.lead_to_vob_rate)}</div>
            </div>
            <div className="bg-gradient-to-br from-green-500/10 to-navy-900/50 rounded-xl p-4 border-2 border-green-500/20 text-center hover:border-green-500/40 hover:shadow-lg hover:shadow-green-400/30 transition-all duration-300">
              <div className="text-3xl font-bold text-green-400">{formatNumber(data.lead_funnel.admissions)}</div>
              <div className="text-sm text-gray-400 mt-1">Admissions</div>
              <div className="text-xs text-green-400 mt-2">{formatPercent(data.lead_funnel.vob_to_admission_rate)}</div>
            </div>
          </div>
        </div>

        {/* Performance Time Series */}
        {data.time_series.length > 0 && <Card className="mb-6 hover:border-cyan-500/30 hover:shadow-2xl hover:shadow-cyan-400/10 transition-all duration-300">
          <CardHeader>
            <CardTitle>Performance Over Time</CardTitle>
          </CardHeader>
          <CardContent>
            <ResponsiveContainer width="100%" height={300}>
              <LineChart data={data.time_series}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" />
                <XAxis
                  dataKey="date"
                  stroke="#6b7280"
                  tick={{ fontSize: 12 }}
                  tickFormatter={(date) => new Date(date).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}
                />
                <YAxis stroke="#6b7280" tick={{ fontSize: 12 }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#1e2631',
                    border: '1px solid #1e3a5f',
                    borderRadius: '8px',
                  }}
                />
                <Legend />
                <Line type="monotone" dataKey="conversions" stroke="#0080ff" strokeWidth={2} name="Conversions" />
                <Line type="monotone" dataKey="clicks" stroke="#00e6e6" strokeWidth={2} name="Clicks" />
                <Line type="monotone" dataKey="leads" stroke="#ffc233" strokeWidth={2} name="Leads" />
                <Line type="monotone" dataKey="admissions" stroke="#34d399" strokeWidth={2} name="Admissions" />
                <Line type="monotone" dataKey="cpc" stroke="#ef4444" strokeWidth={2} name="CPC" />
              </LineChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>}

        {/* Daily Performance Breakdown */}
        {data.time_series.length > 0 && <Card className="mb-6 hover:border-cyan-500/30 hover:shadow-2xl hover:shadow-cyan-400/10 transition-all duration-300">
          <CardHeader>
            <CardTitle>Daily Performance Breakdown</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead className="bg-navy-700/50 border-b border-navy-500/50">
                  <tr>
                    <th className="px-4 py-3 text-left text-xs font-semibold text-cyan-400">Date</th>
                    <th className="px-4 py-3 text-right text-xs font-semibold text-cyan-400">Impressions</th>
                    <th className="px-4 py-3 text-right text-xs font-semibold text-cyan-400">Clicks</th>
                    <th className="px-4 py-3 text-right text-xs font-semibold text-cyan-400">CTR</th>
                    <th className="px-4 py-3 text-right text-xs font-semibold text-cyan-400">Cost</th>
                    <th className="px-4 py-3 text-right text-xs font-semibold text-cyan-400">CPC</th>
                    <th className="px-4 py-3 text-right text-xs font-semibold text-cyan-400">Conversions</th>
                    <th className="px-4 py-3 text-right text-xs font-semibold text-cyan-400">Leads</th>
                    <th className="px-4 py-3 text-right text-xs font-semibold text-cyan-400">VOB</th>
                    <th className="px-4 py-3 text-right text-xs font-semibold text-cyan-400">Admissions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-navy-500/30">
                  {[...data.time_series].reverse().map((day, idx) => {
                    const ctr = day.impressions > 0 ? (day.clicks / day.impressions) * 100 : 0
                    return (
                      <tr key={idx} className="hover:bg-navy-700/30">
                        <td className="px-4 py-3 text-sm text-white font-medium">
                          {new Date(day.date).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })}
                        </td>
                        <td className="px-4 py-3 text-sm text-right text-gray-300">{formatNumber(day.impressions)}</td>
                        <td className="px-4 py-3 text-sm text-right text-gray-300">{formatNumber(day.clicks)}</td>
                        <td className="px-4 py-3 text-sm text-right text-gray-300">{ctr.toFixed(2)}%</td>
                        <td className="px-4 py-3 text-sm text-right text-gray-300">{formatCurrency(day.cost)}</td>
                        <td className="px-4 py-3 text-sm text-right text-gray-300">{formatCurrency(day.cpc)}</td>
                        <td className="px-4 py-3 text-sm text-right text-cyan-400 font-medium">{formatNumber(day.conversions)}</td>
                        <td className="px-4 py-3 text-sm text-right text-yellow-400">{formatNumber(day.leads)}</td>
                        <td className="px-4 py-3 text-sm text-right text-blue-400">{formatNumber(day.vob)}</td>
                        <td className="px-4 py-3 text-sm text-right text-green-400 font-medium">{formatNumber(day.admissions)}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>}

        {/* Keyword Analysis */}
        <Card className="mb-6 hover:border-cyan-500/30 hover:shadow-2xl hover:shadow-cyan-400/10 transition-all duration-300">
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle>Keyword Analysis</CardTitle>
              <div className="text-sm text-gray-400">
                {data.keywords.total_keywords} keywords | Avg QS: {data.keywords.avg_quality_score.toFixed(1)}
              </div>
            </div>
          </CardHeader>
          <CardContent>
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-6">
              {/* Quality Score Distribution */}
              <div className="bg-navy-700/30 rounded-brand-lg p-4 border border-navy-500/30">
                <h4 className="text-sm font-medium text-cyan-400 mb-4">Quality Score Distribution</h4>
                <ResponsiveContainer width="100%" height={200}>
                  <BarChart data={Object.entries(data.keywords.quality_score_distribution).map(([score, count]) => ({ score, count }))}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" />
                    <XAxis dataKey="score" stroke="#6b7280" />
                    <YAxis stroke="#6b7280" />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#1e2631',
                        border: '1px solid #1e3a5f',
                        borderRadius: '8px',
                      }}
                    />
                    <Bar dataKey="count" fill="#0080ff" />
                  </BarChart>
                </ResponsiveContainer>
              </div>

              {/* Match Type Breakdown */}
              <div className="bg-navy-700/30 rounded-brand-lg p-4 border border-navy-500/30">
                <h4 className="text-sm font-medium text-cyan-400 mb-4">Match Type Performance</h4>
                <ResponsiveContainer width="100%" height={200}>
                  <PieChart>
                    <Pie
                      data={Object.entries(data.keywords.match_type_breakdown).map(([type, metrics]) => ({
                        name: type,
                        value: metrics.keyword_count
                      }))}
                      cx="50%"
                      cy="50%"
                      labelLine={false}
                      label={({ name, percent }: any) => `${name}: ${(percent * 100).toFixed(0)}%`}
                      outerRadius={80}
                      fill="#8884d8"
                      dataKey="value"
                    >
                      {Object.keys(data.keywords.match_type_breakdown).map((_, index) => (
                        <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip />
                  </PieChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* Top Performers */}
            {data.keywords.top_performers.length > 0 && (() => {
              // Sort keywords
              const sortedKeywords = [...data.keywords.top_performers].sort((a, b) => {
                if (!sortColumn) return 0

                let aVal: any = null
                let bVal: any = null

                switch (sortColumn) {
                  case 'keyword_text':
                    aVal = a.keyword_text
                    bVal = b.keyword_text
                    break
                  case 'match_type':
                    aVal = a.match_type
                    bVal = b.match_type
                    break
                  case 'quality_score':
                    aVal = a.quality_score
                    bVal = b.quality_score
                    break
                  case 'clicks':
                    aVal = a.clicks
                    bVal = b.clicks
                    break
                  case 'ctr':
                    aVal = a.ctr
                    bVal = b.ctr
                    break
                  case 'conversions':
                    aVal = a.conversions
                    bVal = b.conversions
                    break
                  default:
                    return 0
                }

                if (aVal === null || aVal === undefined) return 1
                if (bVal === null || bVal === undefined) return -1
                if (aVal < bVal) return sortDirection === 'asc' ? -1 : 1
                if (aVal > bVal) return sortDirection === 'asc' ? 1 : -1
                return 0
              })

              return (
                <div className="mb-6">
                  <h4 className="text-sm font-medium text-cyan-400 mb-3">Top Performing Keywords</h4>
                  <div className="overflow-x-auto">
                    <table className="w-full">
                      <thead className="bg-navy-700/50 border-b border-navy-500/50">
                        <tr>
                          <SortableHeader column="keyword_text" label="Keyword" align="left" />
                          <SortableHeader column="match_type" label="Match Type" align="left" />
                          <SortableHeader column="quality_score" label="QS" align="center" />
                          <SortableHeader column="clicks" label="Clicks" />
                          <SortableHeader column="ctr" label="CTR" />
                          <SortableHeader column="conversions" label="Conversions" />
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-navy-500/30">
                        {sortedKeywords.slice(0, 10).map((keyword, idx) => (
                          <tr key={idx} className="hover:bg-navy-700/30">
                            <td className="px-4 py-2 text-sm text-white">{keyword.keyword_text}</td>
                            <td className="px-4 py-2 text-sm text-gray-300">{keyword.match_type}</td>
                            <td className="px-4 py-2 text-sm text-center">
                              <span className={`${keyword.quality_score && keyword.quality_score >= 7 ? 'text-green-400' : keyword.quality_score && keyword.quality_score >= 5 ? 'text-yellow-400' : 'text-red-400'}`}>
                                {keyword.quality_score || 'N/A'}
                              </span>
                            </td>
                            <td className="px-4 py-2 text-sm text-right text-gray-300">{formatNumber(keyword.clicks)}</td>
                            <td className="px-4 py-2 text-sm text-right text-gray-300">{formatPercent(keyword.ctr)}</td>
                            <td className="px-4 py-2 text-sm text-right text-green-400 font-medium">{formatNumber(keyword.conversions)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )
            })()}

            {/* Low Quality Keywords Alert */}
            {data.keywords.low_quality_keywords.length > 0 && (
              <div className="bg-red-500/10 border border-red-500/30 rounded-brand-lg p-4">
                <div className="flex items-start gap-3">
                  <AlertCircle className="w-5 h-5 text-red-400 flex-shrink-0 mt-0.5" />
                  <div className="flex-1">
                    <p className="text-red-400 font-medium">Low Quality Keywords Detected</p>
                    <p className="text-red-300 text-sm mt-1">
                      {data.keywords.low_quality_keywords.length} keywords have quality scores below 5
                    </p>
                    <div className="mt-3 space-y-1">
                      {data.keywords.low_quality_keywords.slice(0, 5).map((kw, idx) => (
                        <div key={idx} className="text-xs text-gray-300">
                          • {kw.keyword_text} (QS: {kw.quality_score || 'N/A'})
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        {/* Call Intelligence */}
        {data.calls.total_calls > 0 && (
          <Card className="mb-6 hover:border-cyan-500/30 hover:shadow-2xl hover:shadow-cyan-400/10 transition-all duration-300">
            <CardHeader>
              <div className="flex items-center justify-between">
                <CardTitle>Call Intelligence</CardTitle>
                <div className="text-sm text-gray-400">
                  {data.calls.total_calls} calls | Avg Duration: {Math.floor(data.calls.avg_duration_seconds / 60)}m {Math.floor(data.calls.avg_duration_seconds % 60)}s
                </div>
              </div>
            </CardHeader>
            <CardContent>
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-6">
                {/* Hourly Distribution */}
                <div className="bg-navy-700/30 rounded-brand-lg p-4 border border-navy-500/30">
                  <h4 className="text-sm font-medium text-cyan-400 mb-4">Call Volume by Hour</h4>
                  <ResponsiveContainer width="100%" height={200}>
                    <BarChart data={data.calls.hourly_distribution.filter(h => h.call_count > 0)}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" />
                      <XAxis dataKey="hour" stroke="#6b7280" />
                      <YAxis stroke="#6b7280" />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#1e2631',
                          border: '1px solid #1e3a5f',
                          borderRadius: '8px',
                        }}
                      />
                      <Bar dataKey="call_count" fill="#00e6e6" />
                    </BarChart>
                  </ResponsiveContainer>
                </div>

                {/* Call Outcomes */}
                <div className="bg-navy-700/30 rounded-brand-lg p-4 border border-navy-500/30">
                  <h4 className="text-sm font-medium text-cyan-400 mb-4">Call Outcomes</h4>
                  <ResponsiveContainer width="100%" height={200}>
                    <PieChart>
                      <Pie
                        data={Object.entries(data.calls.outcome_breakdown).map(([outcome, count]) => ({
                          name: outcome,
                          value: count
                        }))}
                        cx="50%"
                        cy="50%"
                        labelLine={false}
                        label={({ name, percent }: any) => `${name}: ${(percent * 100).toFixed(0)}%`}
                        outerRadius={80}
                        fill="#8884d8"
                        dataKey="value"
                      >
                        {Object.keys(data.calls.outcome_breakdown).map((_, index) => (
                          <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </CardContent>
          </Card>
        )}

        {/* AI Recommendations - Only show for admin users */}
        {authApi.isAdmin() && data.recommendations.length > 0 && (
          <Card className="hover:border-cyan-500/30 hover:shadow-2xl hover:shadow-cyan-400/10 transition-all duration-300">
            <CardHeader>
              <CardTitle>Optimization Recommendations</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="space-y-4">
                {data.recommendations.map((rec, idx) => (
                  <div
                    key={idx}
                    className={`rounded-brand-lg p-4 border ${
                      rec.priority === 'high'
                        ? 'bg-red-500/10 border-red-500/30'
                        : rec.priority === 'medium'
                        ? 'bg-yellow-500/10 border-yellow-500/30'
                        : 'bg-blue-500/10 border-blue-500/30'
                    }`}
                  >
                    <div className="flex items-start gap-3">
                      <Badge
                        variant={rec.priority === 'high' ? 'default' : 'default'}
                        className={`mt-1 ${
                          rec.priority === 'high'
                            ? 'bg-red-500/20 text-red-400'
                            : rec.priority === 'medium'
                            ? 'bg-yellow-500/20 text-yellow-400'
                            : 'bg-blue-500/20 text-blue-400'
                        }`}
                      >
                        {rec.priority.toUpperCase()}
                      </Badge>
                      <div className="flex-1">
                        <h4 className="font-medium text-white mb-1">{rec.title}</h4>
                        <p className="text-sm text-gray-300 mb-2">{rec.description}</p>
                        <p className="text-xs text-cyan-400 mb-3">Expected Impact: {rec.expected_impact}</p>
                        <div className="space-y-1">
                          <p className="text-xs font-medium text-gray-400">Action Items:</p>
                          {rec.action_items.map((item, itemIdx) => (
                            <div key={itemIdx} className="text-xs text-gray-300 ml-4">
                              • {item}
                            </div>
                          ))}
                        </div>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        )}
      </main>
    </div>
  )
}
