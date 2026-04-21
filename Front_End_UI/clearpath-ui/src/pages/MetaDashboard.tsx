import { useState, useEffect } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
import {
  TrendingUp,
  TrendingDown,
  Download,
  AlertCircle,
  ArrowDown,
  Users,
  Target,
  Palette,
  BarChart3,
  DollarSign,
  MousePointerClick,
  Eye,
  UserCheck,
  AlertTriangle,
  Image,
  X,
  Globe
} from 'lucide-react'
import {
  LineChart,
  Line,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell
} from 'recharts'
import { Button } from '../components/ui/Button'
import { ProfileButton } from '../components/ProfileButton'
import { formatCurrency, formatNumber } from '../lib/utils'
import { metaAdsApi } from '../services/metaAdsApi'
import type {
  MetaKPIResponse,
  ConversionFunnel,
  MetaCampaign,
  MetaAd,
  DemographicPerformance,
  AgeGenderHeatmap,
  DayOfWeekHeatmapRow,
  CTAPerformance,
  QualityRanking,
  ProblemAd,
  TimeSeriesPoint,
  MediaGalleryImage,
  ImagePerformance,
  StatePerformance,
  CityPerformance,
  RadiusBandPerformance,
  DMAPerformance,
  MetaAccount,
  MetaApiOptions,
  CampaignPacingData
} from '../services/metaAdsApi'
import type { VideoPerformance } from '../services/saasMetaAdsApi'
import { USMapChart } from '../components/USMapChart'
import { MetaCreativeExtensions } from '../components/meta/MetaCreativeExtensions'
import { MetaLeadFormsTab } from '../components/meta/MetaLeadFormsTab'
import { FileText } from 'lucide-react'

type TabType = 'summary' | 'campaigns' | 'audience' | 'creative' | 'leads' | 'lead-forms'

// API Service interface for dependency injection
export interface MetaAdsApiService {
  getAccounts(): Promise<MetaAccount[]>
  getKPIs(options?: MetaApiOptions): Promise<MetaKPIResponse>
  getConversionFunnel(options?: MetaApiOptions): Promise<ConversionFunnel>
  getTimeSeries(options?: MetaApiOptions): Promise<TimeSeriesPoint[]>
  getTopCampaigns(options?: MetaApiOptions, limit?: number): Promise<MetaCampaign[]>
  getCampaigns(options?: MetaApiOptions): Promise<MetaCampaign[]>
  getTopAdsByLeads(options?: MetaApiOptions, limit?: number): Promise<MetaAd[]>
  getTopAdsByEfficiency(options?: MetaApiOptions, limit?: number): Promise<MetaAd[]>
  getProblemAds(options?: MetaApiOptions): Promise<ProblemAd[]>
  getPerformanceByAge(options?: MetaApiOptions): Promise<DemographicPerformance[]>
  getPerformanceByGender(options?: MetaApiOptions): Promise<DemographicPerformance[]>
  getAgeGenderHeatmap(options?: MetaApiOptions): Promise<AgeGenderHeatmap[]>
  getPerformanceByInterest(options?: MetaApiOptions): Promise<DemographicPerformance[]>
  getPerformanceByLocation(options?: MetaApiOptions): Promise<DemographicPerformance[]>
  getStatePerformance(options?: MetaApiOptions): Promise<StatePerformance[]>
  getCityPerformance(options?: MetaApiOptions): Promise<CityPerformance[]>
  getDayOfWeekHeatmap(options?: MetaApiOptions): Promise<DayOfWeekHeatmapRow[]>
  getPerformanceByCTA(options?: MetaApiOptions): Promise<CTAPerformance[]>
  getQualityRankings(options?: MetaApiOptions): Promise<QualityRanking[]>
  getMediaGallery(accountId: string, limit?: number): Promise<{ account_id: string; total_images: number; images: MediaGalleryImage[] }>
  getImagePerformance(accountId: string, imageHash: string, days?: number): Promise<ImagePerformance>
  getVideoCreativeAnalysis?(accountId: string, videoId: string, days?: number): Promise<VideoPerformance>
  getRadiusBandPerformance(options?: MetaApiOptions): Promise<RadiusBandPerformance[]>
  getDMAPerformance(options?: MetaApiOptions): Promise<DMAPerformance[]>
  getPerformanceByPlatform(options?: MetaApiOptions): Promise<DemographicPerformance[]>
  exportCampaignsToCSV(campaigns: MetaCampaign[], filename?: string): void
  getPacingData(accountId?: string): Promise<CampaignPacingData[]>
}

export interface MetaDashboardProps {
  /** Optional API service - defaults to metaAdsApi (internal) */
  apiService?: MetaAdsApiService
  /** Optional title override */
  title?: string
  /** Optional subtitle override */
  subtitle?: string
  /** Whether to show home navigation (disabled for SaaS) */
  showHomeNav?: boolean
  /** Home URL for navigation */
  homeUrl?: string
  /** Optional element to render in the header's right side (replaces ProfileButton) */
  headerRight?: React.ReactNode
  /** Sections to hide (no data available). Values: 'interest' | 'location' | 'cta' | 'quality' */
  hiddenSections?: string[]
  /** Additional tabs to append (e.g. Leads tab in SaaS) */
  extraTabs?: Array<{ id: TabType; label: string; icon: React.ComponentType<{ className?: string }>; badge?: React.ReactNode }>
  /** Renderer for extra tab content */
  renderExtraTab?: (tabId: TabType) => React.ReactNode | null
}

const COLORS = ['#06b6d4', '#3b82f6', '#8b5cf6', '#ec4899', '#f59e0b', '#10b981']

export const MetaDashboard = ({
  apiService = metaAdsApi,
  title = 'Meta Ads Dashboard',
  subtitle = 'Facebook & Instagram Performance',
  showHomeNav = true,
  homeUrl = '/home',
  headerRight,
  hiddenSections = [],
  extraTabs = [],
  renderExtraTab
}: MetaDashboardProps) => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()

  // Use the injected API service
  const api = apiService

  // Tab state — support deep-linking via ?tab= query param
  const initialTab = (searchParams.get('tab') as TabType) || 'summary'
  const [activeTab, setActiveTab] = useState<TabType>(initialTab)

  // Filter state
  const [dateRange, setDateRange] = useState<number>(30)
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [isCustomDateRange, setIsCustomDateRange] = useState(false)
  const [customStartDate, setCustomStartDate] = useState('')
  const [customEndDate, setCustomEndDate] = useState('')
  const [accounts, setAccounts] = useState<MetaAccount[]>([])
  const [selectedAccountId, setSelectedAccountId] = useState<string | null>(null)
  const [selectedCampaignId, setSelectedCampaignId] = useState<string | null>(null)

  // Data state - Executive Summary
  const [kpis, setKpis] = useState<MetaKPIResponse | null>(null)
  const [funnel, setFunnel] = useState<ConversionFunnel | null>(null)
  const [timeSeries, setTimeSeries] = useState<TimeSeriesPoint[]>([])
  const [topCampaigns, setTopCampaigns] = useState<MetaCampaign[]>([])

  // Data state - Campaigns & Ads
  const [campaigns, setCampaigns] = useState<MetaCampaign[]>([])
  const [pacingData, setPacingData] = useState<CampaignPacingData[]>([])
  const [topAdsByLeads, setTopAdsByLeads] = useState<MetaAd[]>([])
  const [topAdsByEfficiency, setTopAdsByEfficiency] = useState<MetaAd[]>([])
  const [problemAds, setProblemAds] = useState<ProblemAd[]>([])

  // Data state - Audience
  const [agePerformance, setAgePerformance] = useState<DemographicPerformance[]>([])
  const [genderPerformance, setGenderPerformance] = useState<DemographicPerformance[]>([])
  const [ageGenderHeatmap, setAgeGenderHeatmap] = useState<AgeGenderHeatmap[]>([])
  const [interestPerformance, setInterestPerformance] = useState<DemographicPerformance[]>([])
  const [locationPerformance, setLocationPerformance] = useState<DemographicPerformance[]>([])
  const [statePerformance, setStatePerformance] = useState<StatePerformance[]>([])
  const [cityPerformance, setCityPerformance] = useState<CityPerformance[]>([])
  const [radiusBandPerformance, setRadiusBandPerformance] = useState<RadiusBandPerformance[]>([])
  const [dmaPerformance, setDmaPerformance] = useState<DMAPerformance[]>([])
  const [platformPerformance, setPlatformPerformance] = useState<DemographicPerformance[]>([])
  const [selectedState, setSelectedState] = useState<string | null>(null)

  // Data state - Creative
  const [ctaPerformance, setCtaPerformance] = useState<CTAPerformance[]>([])
  const [qualityRankings, setQualityRankings] = useState<QualityRanking[]>([])
  const [dowHeatmap, setDowHeatmap] = useState<DayOfWeekHeatmapRow[]>([])

  // Load accounts on mount
  useEffect(() => {
    loadAccounts()
  }, [])

  // Load campaigns when account changes
  useEffect(() => {
    loadCampaigns()
  }, [selectedAccountId])

  // Load data based on active tab and filters
  useEffect(() => {
    loadData()
  }, [dateRange, activeTab, isCustomDateRange, customStartDate, customEndDate, selectedAccountId, selectedCampaignId])

  const handleDateRangeChange = (value: string) => {
    if (value === 'custom' || value === 'all') {
      setIsCustomDateRange(true)
      const end = new Date()
      const start = value === 'all' ? new Date('2020-01-01') : new Date('2020-01-01')
      setCustomEndDate(end.toISOString().split('T')[0])
      setCustomStartDate(start.toISOString().split('T')[0])
    } else {
      setIsCustomDateRange(false)
      setDateRange(Number(value))
    }
  }

  const handleAccountChange = (value: string) => {
    setSelectedAccountId(value === 'all' ? null : value)
    setSelectedCampaignId(null) // Reset campaign when account changes
  }

  const loadAccounts = async () => {
    try {
      const accountsData = await api.getAccounts()
      setAccounts(accountsData)
      // Auto-select when the org has exactly one linked account
      if (accountsData.length === 1 && !selectedAccountId) {
        setSelectedAccountId(accountsData[0].account_id)
      }
    } catch (err) {
      console.error('Error loading accounts:', err)
    }
  }

  const loadCampaigns = async () => {
    try {
      const options: any = { days: 365 }
      if (selectedAccountId) {
        options.account_id = selectedAccountId
      }
      const campaignsData = await api.getCampaigns(options)
      setCampaigns(campaignsData)
    } catch (err) {
      console.error('Error loading campaigns:', err)
    }
  }

  const loadData = async () => {
    // Leads tab manages its own data loading
    if (activeTab === 'leads') return

    setIsLoading(true)
    setError(null)

    try {
      // Build options based on filter state
      let options: any = {}

      if (isCustomDateRange && customStartDate && customEndDate) {
        options = {
          start_date: customStartDate,
          end_date: customEndDate
        }
      } else {
        options = { days: dateRange }
      }

      // Add account filter if selected
      if (selectedAccountId) {
        options.account_id = selectedAccountId
      }

      // Add campaign filter if selected
      if (selectedCampaignId) {
        options.campaign_id = selectedCampaignId
      }

      if (activeTab === 'summary') {
        const [kpisData, funnelData, timeSeriesData, topCampaignsData] = await Promise.all([
          api.getKPIs(options),
          api.getConversionFunnel(options),
          api.getTimeSeries(options),
          api.getTopCampaigns(options, 5)
        ])
        setKpis(kpisData)
        setFunnel(funnelData)
        setTimeSeries(timeSeriesData)
        setTopCampaigns(topCampaignsData)
      } else if (activeTab === 'campaigns') {
        const [campaignsData, topLeads, topEfficiency, problems, pacing] = await Promise.all([
          api.getCampaigns(options),
          api.getTopAdsByLeads(options),
          api.getTopAdsByEfficiency(options),
          api.getProblemAds(options),
          api.getPacingData(selectedAccountId ?? undefined).catch(() => [] as CampaignPacingData[])
        ])
        setCampaigns(campaignsData)
        setTopAdsByLeads(topLeads)
        setTopAdsByEfficiency(topEfficiency)
        setProblemAds(problems)
        setPacingData(pacing)
      } else if (activeTab === 'audience') {
        const [age, gender, heatmap, interests, locations, states, cities] = await Promise.all([
          api.getPerformanceByAge(options),
          api.getPerformanceByGender(options),
          api.getAgeGenderHeatmap(options),
          api.getPerformanceByInterest(options),
          api.getPerformanceByLocation(options),
          api.getStatePerformance(options),
          api.getCityPerformance(options),
        ])
        setAgePerformance(age)
        setGenderPerformance(gender)
        setAgeGenderHeatmap(heatmap)
        setInterestPerformance(interests)
        setLocationPerformance(locations)
        setStatePerformance(states)
        setCityPerformance(cities)

        // Fetch new geo drill-down data independently (don't break existing data if these fail)
        const [radiusBands, dmas, platforms] = await Promise.all([
          api.getRadiusBandPerformance(options).catch(() => [] as RadiusBandPerformance[]),
          api.getDMAPerformance(options).catch(() => [] as DMAPerformance[]),
          api.getPerformanceByPlatform(options).catch(() => [] as DemographicPerformance[]),
        ])
        setRadiusBandPerformance(radiusBands)
        setDmaPerformance(dmas)
        setPlatformPerformance(platforms)
      } else if (activeTab === 'creative') {
        const [cta, quality, dow] = await Promise.all([
          api.getPerformanceByCTA(options),
          api.getQualityRankings(options),
          api.getDayOfWeekHeatmap(options),
        ])
        setCtaPerformance(cta)
        setQualityRankings(quality)
        setDowHeatmap(dow)
      }
    } catch (err: any) {
      console.error('Error loading Meta dashboard data:', err)
      const errorMessage = err?.message || 'Failed to load dashboard data'
      setError(errorMessage)
    } finally {
      setIsLoading(false)
    }
  }

  const baseTabs = [
    { id: 'summary' as TabType, label: 'Executive Summary', icon: BarChart3 },
    { id: 'campaigns' as TabType, label: 'Campaigns & Ads', icon: Target },
    { id: 'audience' as TabType, label: 'Audience Analysis', icon: Users },
    { id: 'creative' as TabType, label: 'Creative Analysis', icon: Palette },
    { id: 'lead-forms' as TabType, label: 'Lead Forms', icon: FileText },
  ]
  const tabs = [...baseTabs, ...extraTabs]


  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-900 via-navy-800 to-navy-900">
      {/* Header */}
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-50 relative shadow-lg shadow-cyan-500/5">
        <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/30 to-transparent"></div>

        <div className="max-w-7xl mx-auto">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-4">
              {showHomeNav && (
                <div
                  className="relative group cursor-pointer"
                  onClick={() => navigate(homeUrl)}
                >
                  <div className="absolute -inset-1 bg-gradient-to-r from-cyan-500 to-blue-600 rounded-xl opacity-30 group-hover:opacity-50 blur transition duration-300"></div>
                  <img src="/clearpath-logo.png" alt="ClarionLabs.AI Logo" className="relative h-11 w-11 object-contain" />
                </div>
              )}
              <div className="flex flex-col">
                <h1 className="text-2xl font-bold bg-gradient-to-r from-white via-cyan-100 to-blue-100 bg-clip-text text-transparent">
                  {title}
                </h1>
                <p className="text-xs text-cyan-500/70 font-medium">{subtitle}</p>
              </div>
            </div>
            {headerRight || <ProfileButton />}
          </div>

          {/* Tabs */}
          <div className="flex gap-2 mb-4 bg-navy-800/50 p-1 rounded-2xl border border-cyan-500/20 w-fit">
            {tabs.map((tab) => (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                aria-label={tab.label}
                className={`flex items-center gap-2 px-5 py-2.5 rounded-xl font-semibold transition-all ${
                  activeTab === tab.id
                    ? 'bg-gradient-to-r from-cyan-500/30 to-blue-500/30 text-cyan-300 border-2 border-cyan-500/40 shadow-lg shadow-cyan-500/10'
                    : 'text-gray-400 hover:text-white hover:bg-navy-700/50 border-2 border-transparent'
                }`}
              >
                <tab.icon className="w-4 h-4" />
                <span className="hidden sm:inline">{tab.label}</span>
                {'badge' in tab && tab.badge}
              </button>
            ))}
          </div>

          {/* Filters Row - Account, Campaign & Date (hidden for leads tab) */}
          <div className={`flex items-center gap-4 flex-wrap ${activeTab === 'leads' ? 'hidden' : ''}`}>
            {/* Account Filter */}
            <Select
              value={selectedAccountId || 'all'}
              onValueChange={(val) => handleAccountChange(val)}
              disabled={isLoading}
            >
              <SelectTrigger className="px-4 py-2 bg-background border border-navy-500/50 text-white rounded-brand focus-ring">
                <SelectValue placeholder="All Accounts" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Accounts</SelectItem>
                {accounts.map((account) => (
                  <SelectItem key={account.account_id} value={account.account_id}>
                    {account.name} ({formatCurrency(account.total_spend)})
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>

            {/* Campaign Filter */}
            <Select
              value={selectedCampaignId || '__all__'}
              onValueChange={(val) => setSelectedCampaignId(val === '__all__' ? null : val)}
              disabled={isLoading}
            >
              <SelectTrigger className="px-4 py-2 bg-background border border-navy-500/50 text-white rounded-brand focus-ring">
                <SelectValue placeholder={selectedAccountId ? 'All Campaigns' : 'Select Account First'} />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="__all__">{selectedAccountId ? 'All Campaigns' : 'Select Account First'}</SelectItem>
                {campaigns.map((campaign) => (
                  <SelectItem key={campaign.campaign_id} value={campaign.campaign_id}>
                    {campaign.campaign_name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>

            {/* Date Range Filter */}
            <Select
              value={isCustomDateRange ? 'custom' : dateRange.toString()}
              onValueChange={(val) => handleDateRangeChange(val)}
              disabled={isLoading}
            >
              <SelectTrigger className="px-4 py-2 bg-background border border-navy-500/50 text-white rounded-brand focus-ring">
                <SelectValue placeholder="Last 30 days" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="7">Last 7 days</SelectItem>
                <SelectItem value="30">Last 30 days</SelectItem>
                <SelectItem value="90">Last 90 days</SelectItem>
                <SelectItem value="365">Last 12 months</SelectItem>
                <SelectItem value="all">All time</SelectItem>
                <SelectItem value="custom">Custom range</SelectItem>
              </SelectContent>
            </Select>

            {/* Custom Date Range Inputs */}
            {isCustomDateRange && (
              <div className="flex items-center gap-3 flex-wrap">
                <div className="flex flex-col gap-1">
                  <label className="text-xs text-gray-400">Start Date</label>
                  <div className="flex gap-2">
                    <Select
                      value={customStartDate ? customStartDate.split('-')[1] : '01'}
                      onValueChange={(val) => {
                        const [year, , day] = customStartDate ? customStartDate.split('-') : ['2020', '01', '01']
                        setCustomStartDate(`${year}-${val}-${day}`)
                      }}
                      disabled={isLoading}
                    >
                      <SelectTrigger className="px-2 py-2 bg-navy-900 border border-cyan-500/30 text-white text-sm rounded-brand focus-ring">
                        <SelectValue placeholder="Jan" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="01">Jan</SelectItem>
                        <SelectItem value="02">Feb</SelectItem>
                        <SelectItem value="03">Mar</SelectItem>
                        <SelectItem value="04">Apr</SelectItem>
                        <SelectItem value="05">May</SelectItem>
                        <SelectItem value="06">Jun</SelectItem>
                        <SelectItem value="07">Jul</SelectItem>
                        <SelectItem value="08">Aug</SelectItem>
                        <SelectItem value="09">Sep</SelectItem>
                        <SelectItem value="10">Oct</SelectItem>
                        <SelectItem value="11">Nov</SelectItem>
                        <SelectItem value="12">Dec</SelectItem>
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
                      <SelectTrigger className="px-2 py-2 bg-navy-900 border border-cyan-500/30 text-white text-sm rounded-brand focus-ring">
                        <SelectValue placeholder="1" />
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
                      <SelectTrigger className="px-2 py-2 bg-navy-900 border border-cyan-500/30 text-white text-sm rounded-brand focus-ring">
                        <SelectValue placeholder="2020" />
                      </SelectTrigger>
                      <SelectContent>
                        {Array.from({length: 6}, (_, i) => 2025 - i).map(year => (
                          <SelectItem key={year} value={year.toString()}>{year}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                </div>

                <span className="text-gray-400 mt-5">→</span>

                <div className="flex flex-col gap-1">
                  <label className="text-xs text-gray-400">End Date</label>
                  <div className="flex gap-2">
                    <Select
                      value={customEndDate ? customEndDate.split('-')[1] : '01'}
                      onValueChange={(val) => {
                        const [year, , day] = customEndDate ? customEndDate.split('-') : ['2025', '01', '01']
                        setCustomEndDate(`${year}-${val}-${day}`)
                      }}
                      disabled={isLoading}
                    >
                      <SelectTrigger className="px-2 py-2 bg-navy-900 border border-cyan-500/30 text-white text-sm rounded-brand focus-ring">
                        <SelectValue placeholder="Jan" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="01">Jan</SelectItem>
                        <SelectItem value="02">Feb</SelectItem>
                        <SelectItem value="03">Mar</SelectItem>
                        <SelectItem value="04">Apr</SelectItem>
                        <SelectItem value="05">May</SelectItem>
                        <SelectItem value="06">Jun</SelectItem>
                        <SelectItem value="07">Jul</SelectItem>
                        <SelectItem value="08">Aug</SelectItem>
                        <SelectItem value="09">Sep</SelectItem>
                        <SelectItem value="10">Oct</SelectItem>
                        <SelectItem value="11">Nov</SelectItem>
                        <SelectItem value="12">Dec</SelectItem>
                      </SelectContent>
                    </Select>
                    <Select
                      value={customEndDate ? customEndDate.split('-')[2] : '01'}
                      onValueChange={(val) => {
                        const [year, month] = customEndDate ? customEndDate.split('-') : ['2025', '01']
                        setCustomEndDate(`${year}-${month}-${val}`)
                      }}
                      disabled={isLoading}
                    >
                      <SelectTrigger className="px-2 py-2 bg-navy-900 border border-cyan-500/30 text-white text-sm rounded-brand focus-ring">
                        <SelectValue placeholder="1" />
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
                        const [, month, day] = customEndDate ? customEndDate.split('-') : ['2025', '01', '01']
                        setCustomEndDate(`${val}-${month}-${day}`)
                      }}
                      disabled={isLoading}
                    >
                      <SelectTrigger className="px-2 py-2 bg-navy-900 border border-cyan-500/30 text-white text-sm rounded-brand focus-ring">
                        <SelectValue placeholder="2025" />
                      </SelectTrigger>
                      <SelectContent>
                        {Array.from({length: 6}, (_, i) => 2025 - i).map(year => (
                          <SelectItem key={year} value={year.toString()}>{year}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>

        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent"></div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-6 py-6">
        {/* Error State */}
        {error && (
          <div className="bg-red-500/10 border border-red-500/30 rounded-brand-lg p-4 mb-6 flex items-center gap-3">
            <AlertCircle className="w-5 h-5 text-red-400 flex-shrink-0" />
            <div>
              <p className="text-red-400 font-medium">Error Loading Data</p>
              <p className="text-red-300 text-sm mt-1">{error}</p>
              <Button variant="tertiary" size="sm" onClick={loadData} className="mt-2">
                Try Again
              </Button>
            </div>
          </div>
        )}

        {/* Loading State */}
        {isLoading && (
          <div className="bg-surface rounded-brand-lg shadow-glow p-12 border border-navy-500/30 text-center mb-6">
            <div className="inline-block animate-spin rounded-full h-8 w-8 border-b-2 border-cyan-500 mb-3"></div>
            <p className="text-gray-400">Loading dashboard data...</p>
          </div>
        )}

        {/* Tab Content */}
        {!isLoading && (
          <>
            {activeTab === 'summary' && (
              <ExecutiveSummaryTab
                kpis={kpis}
                funnel={funnel}
                timeSeries={timeSeries}
                topCampaigns={topCampaigns}
              />
            )}

            {activeTab === 'campaigns' && (
              <CampaignsTab
                campaigns={campaigns}
                pacingData={pacingData}
                topAdsByLeads={topAdsByLeads}
                topAdsByEfficiency={topAdsByEfficiency}
                problemAds={problemAds}
                apiService={api}
              />
            )}

            {activeTab === 'audience' && (
              <AudienceTab
                agePerformance={agePerformance}
                genderPerformance={genderPerformance}
                ageGenderHeatmap={ageGenderHeatmap}
                interestPerformance={interestPerformance}
                locationPerformance={locationPerformance}
                statePerformance={statePerformance}
                cityPerformance={cityPerformance}
                radiusBandPerformance={radiusBandPerformance}
                dmaPerformance={dmaPerformance}
                platformPerformance={platformPerformance}
                selectedState={selectedState}
                onStateClick={setSelectedState}
                hiddenSections={hiddenSections}
              />
            )}

            {activeTab === 'creative' && (
              <>
                <CreativeTab
                  ctaPerformance={ctaPerformance}
                  qualityRankings={qualityRankings}
                  dowHeatmap={dowHeatmap}
                  selectedAccountId={selectedAccountId}
                  accounts={accounts}
                  apiService={api}
                  hiddenSections={hiddenSections}
                />
                <MetaCreativeExtensions
                  accountId={selectedAccountId || undefined}
                  campaignId={selectedCampaignId || undefined}
                  days={isCustomDateRange ? undefined : dateRange}
                  startDate={isCustomDateRange ? customStartDate : undefined}
                  endDate={isCustomDateRange ? customEndDate : undefined}
                />
              </>
            )}

            {activeTab === 'lead-forms' && (
              <MetaLeadFormsTab
                accountId={selectedAccountId || undefined}
                days={isCustomDateRange ? undefined : dateRange}
                startDate={isCustomDateRange ? customStartDate : undefined}
                endDate={isCustomDateRange ? customEndDate : undefined}
              />
            )}

            {renderExtraTab && renderExtraTab(activeTab)}
          </>
        )}
      </main>
    </div>
  )
}

// ============================================================================
// Executive Summary Tab
// ============================================================================

interface ExecutiveSummaryProps {
  kpis: MetaKPIResponse | null
  funnel: ConversionFunnel | null
  timeSeries: TimeSeriesPoint[]
  topCampaigns: MetaCampaign[]
}

const ExecutiveSummaryTab = ({ kpis, funnel, timeSeries, topCampaigns }: ExecutiveSummaryProps) => {
  const kpiCards = kpis ? [
    { label: 'Total Spend', value: formatCurrency(kpis.spend.value), delta: kpis.spend.delta, trend: kpis.spend.trend, icon: DollarSign },
    { label: 'Total Leads', value: formatNumber(kpis.leads.value), delta: kpis.leads.delta, trend: kpis.leads.trend, icon: UserCheck },
    { label: 'Cost Per Lead', value: formatCurrency(kpis.cpl.value), delta: kpis.cpl.delta, trend: kpis.cpl.trend, icon: Target, invertDelta: true },
    { label: 'Impressions', value: formatNumber(kpis.impressions.value), delta: kpis.impressions.delta, trend: kpis.impressions.trend, icon: Eye },
    { label: 'CTR', value: `${kpis.ctr.value.toFixed(2)}%`, delta: kpis.ctr.delta, trend: kpis.ctr.trend, icon: MousePointerClick },
  ] : []

  return (
    <div className="space-y-6">
      {/* KPI Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-4">
        {kpiCards.map((kpi, index) => (
          <div key={index} className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/30 p-5 shadow-lg shadow-cyan-500/5 hover:shadow-cyan-500/10 transition-all">
            <div className="flex items-center justify-between mb-3">
              <span className="text-sm text-gray-400 font-medium">{kpi.label}</span>
              <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-cyan-500/20 to-blue-500/20 flex items-center justify-center">
                <kpi.icon className="w-5 h-5 text-cyan-400" />
              </div>
            </div>
            <div className="text-2xl font-bold text-white">{kpi.value}</div>
            {kpi.delta !== undefined && (
              <div className="flex items-center gap-1 mt-2">
                {(kpi.invertDelta ? kpi.delta < 0 : kpi.delta > 0) ? (
                  <TrendingUp className="w-4 h-4 text-green-400" />
                ) : (
                  <TrendingDown className="w-4 h-4 text-red-400" />
                )}
                <span className={`text-sm font-medium ${(kpi.invertDelta ? kpi.delta < 0 : kpi.delta > 0) ? 'text-green-400' : 'text-red-400'}`}>
                  {Math.abs(kpi.delta * 100).toFixed(1)}%
                </span>
              </div>
            )}
            {kpi.trend && kpi.trend.length > 0 && (
              <div className="mt-3 h-8 min-w-0">
                <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                  <LineChart data={kpi.trend.map((v) => ({ v }))}>
                    <Line type="monotone" dataKey="v" stroke="#06b6d4" strokeWidth={2} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Conversion Funnel */}
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-purple-500/30 shadow-lg shadow-purple-500/5">
          <div className="px-6 py-4 border-b border-purple-500/20">
            <h3 className="text-lg font-bold text-white">Conversion Funnel</h3>
          </div>
          <div className="p-6">
            {funnel && (
              <div className="space-y-4">
                <div className="flex justify-between items-center p-4 bg-cyan-500/10 rounded-xl border border-cyan-500/30">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-lg bg-cyan-500/20 flex items-center justify-center">
                      <Eye className="w-5 h-5 text-cyan-400" />
                    </div>
                    <span className="text-white font-medium">Impressions</span>
                  </div>
                  <span className="text-xl font-bold text-cyan-400">{formatNumber(funnel.impressions)}</span>
                </div>
                <div className="flex justify-center">
                  <ArrowDown className="w-5 h-5 text-gray-500" />
                </div>
                <div className="flex justify-between items-center p-4 bg-blue-500/10 rounded-xl border border-blue-500/30">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-lg bg-blue-500/20 flex items-center justify-center">
                      <MousePointerClick className="w-5 h-5 text-blue-400" />
                    </div>
                    <span className="text-white font-medium">Clicks</span>
                  </div>
                  <div className="text-right">
                    <span className="text-xl font-bold text-blue-400">{formatNumber(funnel.clicks)}</span>
                    <span className="text-sm text-gray-400 ml-2">CTR: {funnel.impressions > 0 ? ((funnel.clicks / funnel.impressions) * 100).toFixed(2) : 0}%</span>
                  </div>
                </div>
                <div className="flex justify-center">
                  <ArrowDown className="w-5 h-5 text-gray-500" />
                </div>
                <div className="flex justify-between items-center p-4 bg-purple-500/10 rounded-xl border border-purple-500/30">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-lg bg-purple-500/20 flex items-center justify-center">
                      <Eye className="w-5 h-5 text-purple-400" />
                    </div>
                    <span className="text-white font-medium">Landing Page Views</span>
                  </div>
                  <div className="text-right">
                    <span className="text-xl font-bold text-purple-400">{formatNumber(funnel.landing_page_views)}</span>
                    <span className="text-sm text-gray-400 ml-2">LPV: {funnel.clicks > 0 ? ((funnel.landing_page_views / funnel.clicks) * 100).toFixed(1) : 0}%</span>
                  </div>
                </div>
                <div className="flex justify-center">
                  <ArrowDown className="w-5 h-5 text-gray-500" />
                </div>
                <div className="flex justify-between items-center p-4 bg-green-500/10 rounded-xl border border-green-500/30">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-lg bg-green-500/20 flex items-center justify-center">
                      <UserCheck className="w-5 h-5 text-green-400" />
                    </div>
                    <span className="text-white font-medium">Leads</span>
                  </div>
                  <div className="text-right">
                    <span className="text-xl font-bold text-green-400">{formatNumber(funnel.leads)}</span>
                    <span className="text-sm text-gray-400 ml-2">Conv: {funnel.clicks > 0 ? ((funnel.leads / funnel.clicks) * 100).toFixed(2) : 0}%</span>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Leads & CPL Trend */}
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/30 shadow-lg shadow-cyan-500/5">
          <div className="px-6 py-4 border-b border-cyan-500/20">
            <h3 className="text-lg font-bold text-white">Leads & CPL Trend</h3>
          </div>
          <div className="p-6">
            <div className="h-64 min-w-0">
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <LineChart data={timeSeries}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" />
                  <XAxis dataKey="date" stroke="#64748b" fontSize={12} />
                  <YAxis yAxisId="left" stroke="#06b6d4" fontSize={12} />
                  <YAxis yAxisId="right" orientation="right" stroke="#10b981" fontSize={12} />
                  <Tooltip
                    contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #1e3a5f', borderRadius: '12px' }}
                    labelStyle={{ color: '#94a3b8' }}
                  />
                  <Line yAxisId="left" type="monotone" dataKey="leads" stroke="#06b6d4" strokeWidth={2} dot={false} name="Leads" />
                  <Line yAxisId="right" type="monotone" dataKey="cpl" stroke="#10b981" strokeWidth={2} dot={false} name="CPL" />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      </div>

      {/* Top 5 Campaigns */}
      <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-green-500/30 shadow-lg shadow-green-500/5">
        <div className="px-6 py-4 border-b border-green-500/20">
          <h3 className="text-lg font-bold text-white">Top 5 Campaigns by Leads</h3>
        </div>
        <div className="p-6">
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="bg-gradient-to-r from-green-500/10 to-cyan-500/10 border-b border-green-500/30">
                  <th className="px-4 py-3 text-left text-xs font-bold text-green-400 uppercase tracking-wider">Campaign</th>
                  <th className="px-4 py-3 text-right text-xs font-bold text-green-400 uppercase tracking-wider">Spend</th>
                  <th className="px-4 py-3 text-right text-xs font-bold text-green-400 uppercase tracking-wider">Leads</th>
                  <th className="px-4 py-3 text-right text-xs font-bold text-green-400 uppercase tracking-wider">CPL</th>
                  <th className="px-4 py-3 text-right text-xs font-bold text-green-400 uppercase tracking-wider">CTR</th>
                  <th className="px-4 py-3 text-center text-xs font-bold text-green-400 uppercase tracking-wider">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-navy-500/20">
                {topCampaigns.map((campaign, index) => (
                  <tr key={campaign.campaign_id} className="hover:bg-green-500/5 transition-colors">
                    <td className="px-4 py-4">
                      <div className="flex items-center gap-3">
                        <span className="w-7 h-7 rounded-lg bg-gradient-to-br from-green-500/30 to-cyan-500/30 text-green-400 text-xs flex items-center justify-center font-bold border border-green-500/30">
                          {index + 1}
                        </span>
                        <span className="text-white font-medium">{campaign.campaign_name}</span>
                      </div>
                    </td>
                    <td className="px-4 py-4 text-right text-yellow-400 font-semibold">{formatCurrency(campaign.spend)}</td>
                    <td className="px-4 py-4 text-right text-green-400 font-bold">{campaign.leads}</td>
                    <td className="px-4 py-4 text-right text-blue-400 font-semibold">{formatCurrency(campaign.cpl)}</td>
                    <td className="px-4 py-4 text-right text-gray-300">{campaign.ctr.toFixed(2)}%</td>
                    <td className="px-4 py-4 text-center">
                      <span className={`px-3 py-1 rounded-full text-xs font-semibold ${
                        campaign.status === 'ACTIVE'
                          ? 'bg-green-500/20 text-green-400 border border-green-500/30'
                          : 'bg-gray-500/20 text-gray-400 border border-gray-500/30'
                      }`}>
                        {campaign.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  )
}

// ============================================================================
// Campaigns & Ads Tab
// ============================================================================

interface CampaignsTabProps {
  campaigns: MetaCampaign[]
  pacingData: CampaignPacingData[]
  topAdsByLeads: MetaAd[]
  topAdsByEfficiency: MetaAd[]
  problemAds: ProblemAd[]
  apiService: MetaAdsApiService
}

const PACING_STATUS_CONFIG: Record<string, { label: string; barColor: string; badgeClass: string }> = {
  on_track:    { label: 'On Track',    barColor: '#10b981', badgeClass: 'bg-green-500/20 text-green-400 border-green-500/30' },
  underpacing: { label: 'Underpacing', barColor: '#f59e0b', badgeClass: 'bg-yellow-500/20 text-yellow-400 border-yellow-500/30' },
  overpacing:  { label: 'Overpacing',  barColor: '#ef4444', badgeClass: 'bg-red-500/20 text-red-400 border-red-500/30' },
  no_budget:   { label: 'No Budget',   barColor: '#6b7280', badgeClass: 'bg-gray-500/20 text-gray-400 border-gray-500/30' },
  paused:      { label: 'Paused',      barColor: '#6b7280', badgeClass: 'bg-gray-500/20 text-gray-400 border-gray-500/30' },
}

const CampaignsTab = ({ campaigns, pacingData, topAdsByLeads, topAdsByEfficiency, problemAds, apiService }: CampaignsTabProps) => {
  // Active campaigns shown in main list; paused collapsed below
  const activePacing = pacingData.filter(c => c.pacing_status !== 'paused')
  const pausedPacing = pacingData.filter(c => c.pacing_status === 'paused')
  const dataLabel = pacingData[0]?.data_label ?? 'Latest'
  const multipleAccounts = new Set(pacingData.map(c => c.account_id)).size > 1

  return (
    <div className="space-y-6">
      {/* Budget Pacing */}
      {pacingData.length > 0 && (
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-purple-500/30 shadow-lg shadow-purple-500/5">
          <div className="px-6 py-4 border-b border-purple-500/20 flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-purple-500/20 to-pink-500/20 flex items-center justify-center border border-purple-500/30">
              <DollarSign className="w-5 h-5 text-purple-400" />
            </div>
            <div>
              <h3 className="text-lg font-bold text-white">Budget Pacing — {dataLabel}</h3>
              <p className="text-xs text-gray-400">Spend per campaign vs daily budget · Budget data synced from Meta</p>
            </div>
          </div>
          <div className="p-6 space-y-3">
            {activePacing.map((c) => {
              const cfg = PACING_STATUS_CONFIG[c.pacing_status] ?? PACING_STATUS_CONFIG.no_budget
              const hasBudget = c.budget_type !== 'none' && c.budget_amount > 0
              const barPct = hasBudget ? Math.min(c.pacing_pct, 120) : 100 // solid bar when no budget
              return (
                <div key={c.campaign_id} className="bg-navy-700/40 rounded-xl p-4 border border-navy-500/20 hover:border-purple-500/30 transition-colors">
                  <div className="flex items-center justify-between mb-2 gap-4">
                    <div className="flex flex-col min-w-0 flex-1">
                      <span className="text-white text-sm font-medium truncate">{c.campaign_name}</span>
                      {multipleAccounts && c.account_name && (
                        <span className="text-xs text-gray-500 truncate">{c.account_name}</span>
                      )}
                    </div>
                    <div className="flex items-center gap-3 shrink-0">
                      <span className="text-gray-400 text-xs">
                        {formatCurrency(c.today_spend)}{hasBudget ? ` / ${formatCurrency(c.budget_amount)}` : ''}
                      </span>
                      <span className={`px-2.5 py-0.5 rounded-full text-xs font-semibold border ${cfg.badgeClass}`}>
                        {cfg.label}
                      </span>
                    </div>
                  </div>
                  {/* Progress bar */}
                  <div className="relative h-2.5 bg-navy-600/60 rounded-full overflow-hidden">
                    {/* Expected spend marker (time-of-day line) */}
                    {c.budget_type === 'daily' && c.expected_pct > 0 && (
                      <div
                        className="absolute top-0 bottom-0 w-0.5 bg-white/40 z-10"
                        style={{ left: `${Math.min(c.expected_pct, 100)}%` }}
                      />
                    )}
                    {/* Actual spend bar */}
                    <div
                      className="h-full rounded-full transition-all duration-500"
                      style={{ width: `${barPct}%`, backgroundColor: cfg.barColor }}
                    />
                  </div>
                  <div className="flex justify-between mt-1.5 text-xs text-gray-500">
                    <span>{c.pacing_pct.toFixed(1)}% spent</span>
                    {c.budget_type === 'daily' && c.expected_pct > 0 && (
                      <span>{c.expected_pct.toFixed(1)}% expected at this hour</span>
                    )}
                    <span className="uppercase tracking-wide text-gray-600">{c.budget_type}</span>
                  </div>
                </div>
              )
            })}

            {/* Collapsed paused section */}
            {pausedPacing.length > 0 && (
              <details className="mt-2">
                <summary className="text-xs text-gray-500 cursor-pointer hover:text-gray-300 transition-colors select-none">
                  {pausedPacing.length} paused campaign{pausedPacing.length !== 1 ? 's' : ''}
                </summary>
                <div className="mt-2 space-y-2">
                  {pausedPacing.map((c: CampaignPacingData) => {
                    const cfg = PACING_STATUS_CONFIG[c.pacing_status] ?? PACING_STATUS_CONFIG.paused
                    return (
                      <div key={c.campaign_id} className="flex items-center justify-between px-4 py-2 bg-navy-700/20 rounded-lg border border-navy-500/10">
                        <span className="text-gray-400 text-sm truncate flex-1">{c.campaign_name}</span>
                        <span className={`ml-4 px-2.5 py-0.5 rounded-full text-xs font-semibold border shrink-0 ${cfg.badgeClass}`}>
                          {cfg.label}
                        </span>
                      </div>
                    )
                  })}
                </div>
              </details>
            )}
          </div>
        </div>
      )}

      {/* Campaign Comparison */}
      <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/30 shadow-lg shadow-cyan-500/5">
        <div className="px-6 py-4 border-b border-cyan-500/20 flex items-center justify-between">
          <h3 className="text-lg font-bold text-white">Campaign Performance</h3>
          <Button variant="secondary" size="sm" onClick={() => apiService.exportCampaignsToCSV(campaigns)}>
            <Download className="w-4 h-4 mr-2" />
            Export
          </Button>
        </div>
        <div className="p-6">
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="bg-gradient-to-r from-cyan-500/10 to-blue-500/10 border-b border-cyan-500/30">
                  <th className="px-4 py-3 text-left text-xs font-bold text-cyan-400 uppercase tracking-wider">Campaign</th>
                  <th className="px-4 py-3 text-right text-xs font-bold text-cyan-400 uppercase tracking-wider">Spend</th>
                  <th className="px-4 py-3 text-right text-xs font-bold text-cyan-400 uppercase tracking-wider">Leads</th>
                  <th className="px-4 py-3 text-right text-xs font-bold text-cyan-400 uppercase tracking-wider">CPL</th>
                  <th className="px-4 py-3 text-right text-xs font-bold text-cyan-400 uppercase tracking-wider">CTR</th>
                  <th className="px-4 py-3 text-center text-xs font-bold text-cyan-400 uppercase tracking-wider">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-navy-500/20">
                {campaigns.map((campaign) => (
                  <tr key={campaign.campaign_id} className="hover:bg-cyan-500/5 transition-colors">
                    <td className="px-4 py-4 text-white font-medium">{campaign.campaign_name}</td>
                    <td className="px-4 py-4 text-right text-yellow-400 font-semibold">{formatCurrency(campaign.spend)}</td>
                    <td className="px-4 py-4 text-right text-green-400 font-bold">{campaign.leads}</td>
                    <td className="px-4 py-4 text-right text-blue-400 font-semibold">{formatCurrency(campaign.cpl)}</td>
                    <td className="px-4 py-4 text-right text-gray-300">{campaign.ctr.toFixed(2)}%</td>
                    <td className="px-4 py-4 text-center">
                      <span className={`px-3 py-1 rounded-full text-xs font-semibold ${
                        campaign.status === 'ACTIVE'
                          ? 'bg-green-500/20 text-green-400 border border-green-500/30'
                          : 'bg-gray-500/20 text-gray-400 border border-gray-500/30'
                      }`}>
                        {campaign.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Top 10 Ads by Leads */}
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-green-500/30 shadow-lg shadow-green-500/5">
          <div className="px-6 py-4 border-b border-green-500/20 flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-green-500/20 to-emerald-500/20 flex items-center justify-center border border-green-500/30">
              <TrendingUp className="w-5 h-5 text-green-400" />
            </div>
            <h3 className="text-lg font-bold text-white">Top 10 Ads by Leads</h3>
          </div>
          <div className="p-6">
            <div className="space-y-3">
              {topAdsByLeads.map((ad, index) => (
                <div key={ad.ad_id} className="flex items-center justify-between p-4 bg-navy-700/30 rounded-xl border border-green-500/10 hover:border-green-500/30 transition-colors">
                  <div className="flex items-center gap-3">
                    <span className="w-7 h-7 rounded-lg bg-gradient-to-br from-green-500/30 to-emerald-500/30 text-green-400 text-xs flex items-center justify-center font-bold border border-green-500/30">
                      {index + 1}
                    </span>
                    <div>
                      <div className="text-white font-medium text-sm">{ad.ad_name}</div>
                      <div className="text-gray-400 text-xs">{ad.campaign_name}</div>
                    </div>
                  </div>
                  <div className="text-right">
                    <div className="text-green-400 font-bold">{ad.leads} leads</div>
                    <div className="text-gray-400 text-xs">CPL: {formatCurrency(ad.cpl)}</div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Top 10 Ads by Efficiency */}
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-blue-500/30 shadow-lg shadow-blue-500/5">
          <div className="px-6 py-4 border-b border-blue-500/20 flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-blue-500/20 to-cyan-500/20 flex items-center justify-center border border-blue-500/30">
              <Target className="w-5 h-5 text-blue-400" />
            </div>
            <h3 className="text-lg font-bold text-white">Top 10 Ads by Efficiency (Lowest CPL)</h3>
          </div>
          <div className="p-6">
            <div className="space-y-3">
              {topAdsByEfficiency.map((ad, index) => (
                <div key={ad.ad_id} className="flex items-center justify-between p-4 bg-navy-700/30 rounded-xl border border-blue-500/10 hover:border-blue-500/30 transition-colors">
                  <div className="flex items-center gap-3">
                    <span className="w-7 h-7 rounded-lg bg-gradient-to-br from-blue-500/30 to-cyan-500/30 text-blue-400 text-xs flex items-center justify-center font-bold border border-blue-500/30">
                      {index + 1}
                    </span>
                    <div>
                      <div className="text-white font-medium text-sm">{ad.ad_name}</div>
                      <div className="text-gray-400 text-xs">{ad.campaign_name}</div>
                    </div>
                  </div>
                  <div className="text-right">
                    <div className="text-blue-400 font-bold">{formatCurrency(ad.cpl)}</div>
                    <div className="text-gray-400 text-xs">{ad.leads} leads</div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Problem Ads */}
      {problemAds.length > 0 && (
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-red-500/30 shadow-lg shadow-red-500/5">
          <div className="px-6 py-4 border-b border-red-500/20 flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-red-500/20 to-orange-500/20 flex items-center justify-center border border-red-500/30">
              <AlertTriangle className="w-5 h-5 text-red-400" />
            </div>
            <h3 className="text-lg font-bold text-red-400">Problem Ads - Needs Attention</h3>
          </div>
          <div className="p-6">
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="bg-gradient-to-r from-red-500/10 to-orange-500/10 border-b border-red-500/30">
                    <th className="px-4 py-3 text-left text-xs font-bold text-red-400 uppercase tracking-wider">Ad Name</th>
                    <th className="px-4 py-3 text-center text-xs font-bold text-red-400 uppercase tracking-wider">Quality</th>
                    <th className="px-4 py-3 text-center text-xs font-bold text-red-400 uppercase tracking-wider">Engagement</th>
                    <th className="px-4 py-3 text-center text-xs font-bold text-red-400 uppercase tracking-wider">Conversion</th>
                    <th className="px-4 py-3 text-right text-xs font-bold text-red-400 uppercase tracking-wider">Spend</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-red-500/20">
                  {problemAds.map((ad, index) => (
                    <tr key={index} className="hover:bg-red-500/5 transition-colors">
                      <td className="px-4 py-4 text-white font-medium">{ad.ad_name}</td>
                      <td className="px-4 py-4 text-center">
                        <span className={`px-3 py-1 rounded-full text-xs font-semibold ${
                          ad.quality_ranking.includes('Below')
                            ? 'bg-red-500/20 text-red-400 border border-red-500/30'
                            : 'bg-gray-500/20 text-gray-400 border border-gray-500/30'
                        }`}>
                          {ad.quality_ranking}
                        </span>
                      </td>
                      <td className="px-4 py-4 text-center">
                        <span className={`px-3 py-1 rounded-full text-xs font-semibold ${
                          ad.engagement_ranking.includes('Below')
                            ? 'bg-red-500/20 text-red-400 border border-red-500/30'
                            : 'bg-gray-500/20 text-gray-400 border border-gray-500/30'
                        }`}>
                          {ad.engagement_ranking}
                        </span>
                      </td>
                      <td className="px-4 py-4 text-center">
                        <span className={`px-3 py-1 rounded-full text-xs font-semibold ${
                          ad.conversion_ranking.includes('Below')
                            ? 'bg-red-500/20 text-red-400 border border-red-500/30'
                            : 'bg-gray-500/20 text-gray-400 border border-gray-500/30'
                        }`}>
                          {ad.conversion_ranking}
                        </span>
                      </td>
                      <td className="px-4 py-4 text-right text-yellow-400 font-semibold">{formatCurrency(ad.spend)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

// ============================================================================
// Audience Analysis Tab
// ============================================================================

interface AudienceTabProps {
  agePerformance: DemographicPerformance[]
  genderPerformance: DemographicPerformance[]
  ageGenderHeatmap: AgeGenderHeatmap[]
  interestPerformance: DemographicPerformance[]
  locationPerformance: DemographicPerformance[]
  statePerformance: StatePerformance[]
  cityPerformance: CityPerformance[]
  radiusBandPerformance: RadiusBandPerformance[]
  dmaPerformance: DMAPerformance[]
  platformPerformance: DemographicPerformance[]
  selectedState: string | null
  onStateClick: (stateCode: string | null) => void
  hiddenSections?: string[]
}

// State code → name reverse mapping
const STATE_NAMES: Record<string, string> = {
  AL: 'Alabama', AK: 'Alaska', AZ: 'Arizona', AR: 'Arkansas', CA: 'California',
  CO: 'Colorado', CT: 'Connecticut', DE: 'Delaware', DC: 'District of Columbia', FL: 'Florida',
  GA: 'Georgia', HI: 'Hawaii', ID: 'Idaho', IL: 'Illinois', IN: 'Indiana',
  IA: 'Iowa', KS: 'Kansas', KY: 'Kentucky', LA: 'Louisiana', ME: 'Maine',
  MD: 'Maryland', MA: 'Massachusetts', MI: 'Michigan', MN: 'Minnesota', MS: 'Mississippi',
  MO: 'Missouri', MT: 'Montana', NE: 'Nebraska', NV: 'Nevada', NH: 'New Hampshire',
  NJ: 'New Jersey', NM: 'New Mexico', NY: 'New York', NC: 'North Carolina', ND: 'North Dakota',
  OH: 'Ohio', OK: 'Oklahoma', OR: 'Oregon', PA: 'Pennsylvania', RI: 'Rhode Island',
  SC: 'South Carolina', SD: 'South Dakota', TN: 'Tennessee', TX: 'Texas', UT: 'Utah',
  VT: 'Vermont', VA: 'Virginia', WA: 'Washington', WV: 'West Virginia', WI: 'Wisconsin', WY: 'Wyoming'
}

const AudienceTab = ({ agePerformance, genderPerformance, ageGenderHeatmap, interestPerformance, locationPerformance, statePerformance, cityPerformance, radiusBandPerformance, dmaPerformance, platformPerformance, selectedState, onStateClick, hiddenSections = [] }: AudienceTabProps) => {
  const hide = (section: string) => hiddenSections.includes(section)
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* By Age Group */}
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/30 shadow-lg shadow-cyan-500/5">
          <div className="px-6 py-4 border-b border-cyan-500/20 flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-cyan-500/20 to-blue-500/20 flex items-center justify-center border border-cyan-500/30">
              <Users className="w-5 h-5 text-cyan-400" />
            </div>
            <h3 className="text-lg font-bold text-white">Performance by Age Group</h3>
          </div>
          <div className="p-6">
            <div className="h-64 min-w-0">
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <BarChart data={agePerformance} layout="vertical">
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" />
                  <XAxis type="number" stroke="#64748b" fontSize={12} />
                  <YAxis dataKey="segment" type="category" stroke="#64748b" fontSize={12} width={60} />
                  <Tooltip
                    contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #1e3a5f', borderRadius: '12px' }}
                    formatter={(value: number, name: string) => [
                      name === 'cpl' ? formatCurrency(value) : formatNumber(value),
                      name === 'cpl' ? 'CPL' : 'Leads'
                    ]}
                  />
                  <Bar dataKey="leads" fill="#06b6d4" name="Leads" />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="bg-gradient-to-r from-cyan-500/10 to-blue-500/10 border-b border-cyan-500/30">
                    <th className="px-2 py-2 text-left text-xs font-bold text-cyan-400 uppercase">Age</th>
                    <th className="px-2 py-2 text-right text-xs font-bold text-cyan-400 uppercase">Leads</th>
                    <th className="px-2 py-2 text-right text-xs font-bold text-cyan-400 uppercase">CPL</th>
                    <th className="px-2 py-2 text-right text-xs font-bold text-cyan-400 uppercase">% Total</th>
                  </tr>
                </thead>
                <tbody>
                  {agePerformance.map((row) => (
                    <tr key={row.segment} className="border-b border-navy-500/20 hover:bg-cyan-500/5 transition-colors">
                      <td className="px-2 py-2 text-white">{row.segment}</td>
                      <td className="px-2 py-2 text-right text-green-400 font-semibold">{row.leads}</td>
                      <td className="px-2 py-2 text-right text-blue-400">{formatCurrency(row.cpl)}</td>
                      <td className="px-2 py-2 text-right text-gray-300">{row.percentage}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        {/* By Gender */}
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-purple-500/30 shadow-lg shadow-purple-500/5">
          <div className="px-6 py-4 border-b border-purple-500/20 flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-purple-500/20 to-pink-500/20 flex items-center justify-center border border-purple-500/30">
              <Users className="w-5 h-5 text-purple-400" />
            </div>
            <h3 className="text-lg font-bold text-white">Performance by Gender</h3>
          </div>
          <div className="p-6">
            <div className="h-64 min-w-0">
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <PieChart>
                  <Pie
                    data={genderPerformance as any[]}
                    cx="50%"
                    cy="50%"
                    innerRadius={60}
                    outerRadius={100}
                    dataKey="leads"
                    nameKey="segment"
                    label={({ segment, percentage }: any) => `${segment}: ${percentage}%`}
                  >
                    {genderPerformance.map((_, index) => (
                      <Cell key={index} fill={COLORS[index % COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #1e3a5f', borderRadius: '12px' }}
                  />
                </PieChart>
              </ResponsiveContainer>
            </div>
            <div className="mt-4 space-y-2">
              {genderPerformance.map((row, index) => (
                <div key={row.segment} className="flex items-center justify-between p-3 bg-navy-700/30 rounded-xl border border-purple-500/10 hover:border-purple-500/30 transition-colors">
                  <div className="flex items-center gap-2">
                    <div className="w-3 h-3 rounded-full" style={{ backgroundColor: COLORS[index] }}></div>
                    <span className="text-white font-medium">{row.segment}</span>
                  </div>
                  <div className="text-right">
                    <span className="text-green-400 font-semibold mr-4">{row.leads} leads</span>
                    <span className="text-blue-400">CPL: {formatCurrency(row.cpl)}</span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Age x Gender Heatmap */}
      <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-orange-500/30 shadow-lg shadow-orange-500/5">
        <div className="px-6 py-4 border-b border-orange-500/20 flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-orange-500/20 to-yellow-500/20 flex items-center justify-center border border-orange-500/30">
            <BarChart3 className="w-5 h-5 text-orange-400" />
          </div>
          <h3 className="text-lg font-bold text-white">Age x Gender CPL Heatmap</h3>
        </div>
        <div className="p-6">
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="bg-gradient-to-r from-orange-500/10 to-yellow-500/10 border-b border-orange-500/30">
                  <th className="px-4 py-3 text-left text-xs font-bold text-orange-400 uppercase">Age Group</th>
                  <th className="px-4 py-3 text-center text-xs font-bold text-orange-400 uppercase">Male CPL</th>
                  <th className="px-4 py-3 text-center text-xs font-bold text-orange-400 uppercase">Female CPL</th>
                </tr>
              </thead>
              <tbody>
                {ageGenderHeatmap.map((row) => {
                  const getCPLColor = (cpl: number) => {
                    if (cpl < 30) return 'bg-green-500/30 text-green-400 border border-green-500/30'
                    if (cpl < 45) return 'bg-yellow-500/30 text-yellow-400 border border-yellow-500/30'
                    return 'bg-red-500/30 text-red-400 border border-red-500/30'
                  }
                  return (
                    <tr key={row.age_group} className="border-b border-navy-500/20 hover:bg-orange-500/5 transition-colors">
                      <td className="px-4 py-3 text-white font-medium">{row.age_group}</td>
                      <td className="px-4 py-3 text-center">
                        <span className={`px-3 py-1 rounded-lg text-sm font-semibold ${getCPLColor(row.male_cpl)}`}>
                          {formatCurrency(row.male_cpl)}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-center">
                        <span className={`px-3 py-1 rounded-lg text-sm font-semibold ${getCPLColor(row.female_cpl)}`}>
                          {formatCurrency(row.female_cpl)}
                        </span>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <div className="mt-4 flex items-center gap-4 text-sm text-gray-400">
            <div className="flex items-center gap-2">
              <div className="w-4 h-4 bg-green-500/30 rounded border border-green-500/30"></div>
              <span>Low CPL (&lt;$30)</span>
            </div>
            <div className="flex items-center gap-2">
              <div className="w-4 h-4 bg-yellow-500/30 rounded border border-yellow-500/30"></div>
              <span>Medium CPL ($30-45)</span>
            </div>
            <div className="flex items-center gap-2">
              <div className="w-4 h-4 bg-red-500/30 rounded border border-red-500/30"></div>
              <span>High CPL (&gt;$45)</span>
            </div>
          </div>
        </div>
      </div>

      {/* Publisher Platform Breakdown */}
      {platformPerformance.length > 0 && (
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-emerald-500/30 shadow-lg shadow-emerald-500/5">
          <div className="px-6 py-4 border-b border-emerald-500/20 flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-emerald-500/20 to-teal-500/20 flex items-center justify-center border border-emerald-500/30">
              <Globe className="w-5 h-5 text-emerald-400" />
            </div>
            <div>
              <h3 className="text-lg font-bold text-white">Performance by Platform</h3>
              <p className="text-xs text-gray-400 mt-0.5">Derived from adset targeting — Facebook vs Instagram split</p>
            </div>
          </div>
          <div className="p-6 space-y-3">
            {platformPerformance.map((p, i) => {
              const maxSpend = Math.max(...platformPerformance.map(x => x.spend))
              const barPct = maxSpend > 0 ? (p.spend / maxSpend) * 100 : 0
              return (
                <div key={i} className="space-y-1">
                  <div className="flex items-center justify-between text-sm">
                    <span className="font-medium text-white">{p.segment}</span>
                    <div className="flex items-center gap-4 text-gray-300">
                      <span>${p.spend.toLocaleString(undefined, { maximumFractionDigits: 0 })} spend</span>
                      <span className="text-emerald-400 font-semibold">{p.leads} leads</span>
                      <span className="text-gray-400">${p.cpl.toFixed(2)} CPL</span>
                      <span className="text-gray-500 w-10 text-right">{p.percentage}%</span>
                    </div>
                  </div>
                  <div className="h-2 bg-navy-700/50 rounded-full overflow-hidden">
                    <div
                      className="h-full bg-gradient-to-r from-emerald-500 to-teal-400 rounded-full transition-all duration-500"
                      style={{ width: `${barPct}%` }}
                    />
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* By Interest */}
        {!hide('interest') && <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-violet-500/30 shadow-lg shadow-violet-500/5">
          <div className="px-6 py-4 border-b border-violet-500/20 flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-violet-500/20 to-purple-500/20 flex items-center justify-center border border-violet-500/30">
              <Target className="w-5 h-5 text-violet-400" />
            </div>
            <h3 className="text-lg font-bold text-white">Performance by Interest</h3>
          </div>
          <div className="p-6">
            {interestPerformance.length > 0 ? (
              <div className="space-y-2">
                {interestPerformance.map((interest, index) => {
                  const maxLeads = Math.max(...interestPerformance.map(i => i.leads), 1)
                  const barWidth = (interest.leads / maxLeads) * 100
                  return (
                    <div key={interest.segment} className="flex items-center gap-3">
                      <span className="w-5 text-xs text-gray-500 text-right flex-shrink-0">{index + 1}</span>
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center justify-between mb-1">
                          <span className="text-sm text-gray-200 truncate">{interest.segment}</span>
                          <span className="text-sm font-medium text-violet-400 ml-2 flex-shrink-0">{interest.leads} leads</span>
                        </div>
                        <div className="w-full bg-navy-700/50 rounded-full h-2">
                          <div className="bg-gradient-to-r from-violet-500 to-purple-500 h-2 rounded-full transition-all" style={{ width: `${barWidth}%` }} />
                        </div>
                      </div>
                      <span className="text-xs text-gray-400 flex-shrink-0 w-12 text-right">{interest.percentage}%</span>
                    </div>
                  )
                })}
              </div>
            ) : (
              <div className="text-center text-gray-500 py-8">No interest targeting data</div>
            )}
          </div>
        </div>}

        {/* By Location - US Map or Country Summary */}
        {!hide('location') && <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-emerald-500/30 shadow-lg shadow-emerald-500/5">
          <div className="px-6 py-4 border-b border-emerald-500/20 flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-emerald-500/20 to-green-500/20 flex items-center justify-center border border-emerald-500/30">
              <Target className="w-5 h-5 text-emerald-400" />
            </div>
            <div>
              <h3 className="text-lg font-bold text-white">Performance by Location</h3>
              {statePerformance.length > 0 && (
                <p className="text-xs text-gray-400">Includes all campaigns (active + paused)</p>
              )}
            </div>
          </div>
          <div className="p-6">
            {statePerformance.length > 0 || cityPerformance.length > 0 ? (
              <USMapChart data={statePerformance} cityData={cityPerformance} metric="leads" selectedState={selectedState} onStateClick={onStateClick} />
            ) : locationPerformance.length > 0 ? (
              <div className="space-y-3">
                <p className="text-sm text-gray-400 mb-4">Campaigns targeting country-level (no state-specific data)</p>
                {locationPerformance.map((loc) => (
                  <div key={loc.segment} className="flex items-center justify-between p-4 bg-navy-700/30 rounded-xl border border-emerald-500/10 hover:border-emerald-500/30 transition-colors">
                    <div className="flex items-center gap-3">
                      <span className="text-2xl">{loc.segment === 'US' ? '🇺🇸' : '🌍'}</span>
                      <span className="text-white font-medium text-lg">{loc.segment === 'US' ? 'United States' : loc.segment}</span>
                    </div>
                    <div className="text-right">
                      <div className="text-green-400 font-bold text-xl">{loc.leads.toLocaleString()} leads</div>
                      <div className="text-gray-400 text-sm">CPL: ${loc.cpl.toFixed(2)} | Spend: ${loc.spend.toLocaleString()}</div>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="text-center py-8 text-gray-400">
                <p>No location data available</p>
              </div>
            )}
          </div>
        </div>}
      </div>

      {/* Top States Table */}
      {statePerformance.length > 0 && (
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-teal-500/30 shadow-lg shadow-teal-500/5">
          <div className="px-6 py-4 border-b border-teal-500/20 flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-teal-500/20 to-cyan-500/20 flex items-center justify-center border border-teal-500/30">
              <BarChart3 className="w-5 h-5 text-teal-400" />
            </div>
            <div>
              <h3 className="text-lg font-bold text-white">Top States by Leads</h3>
              <p className="text-xs text-gray-400">Based on geo-targeted campaigns only</p>
            </div>
          </div>
          <div className="p-6">
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="bg-gradient-to-r from-teal-500/10 to-cyan-500/10 border-b border-teal-500/30">
                    <th className="px-4 py-3 text-left text-xs font-bold text-teal-400 uppercase">Rank</th>
                    <th className="px-4 py-3 text-left text-xs font-bold text-teal-400 uppercase">State</th>
                    <th className="px-4 py-3 text-right text-xs font-bold text-teal-400 uppercase">Leads</th>
                    <th className="px-4 py-3 text-right text-xs font-bold text-teal-400 uppercase">Spend</th>
                    <th className="px-4 py-3 text-right text-xs font-bold text-teal-400 uppercase">CPL</th>
                    <th className="px-4 py-3 text-right text-xs font-bold text-teal-400 uppercase">Share</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-navy-500/20">
                  {statePerformance.slice(0, 10).map((state, index) => (
                    <tr key={state.state_code} className="hover:bg-teal-500/5 transition-colors cursor-pointer" onClick={() => onStateClick(selectedState === state.state_code ? null : state.state_code)}>
                      <td className="px-4 py-3">
                        <span className="w-7 h-7 rounded-lg bg-gradient-to-br from-teal-500/30 to-cyan-500/30 text-teal-400 text-xs flex items-center justify-center font-bold border border-teal-500/30">
                          {index + 1}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-white font-medium">{state.state_name}</td>
                      <td className="px-4 py-3 text-right text-green-400 font-semibold">{state.leads}</td>
                      <td className="px-4 py-3 text-right text-yellow-400">{formatCurrency(state.spend)}</td>
                      <td className="px-4 py-3 text-right text-blue-400">{formatCurrency(state.cpl)}</td>
                      <td className="px-4 py-3 text-right text-gray-300">{state.percentage}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* State Drill-Down: Cities in Selected State */}
      {selectedState && (() => {
        const filteredCities = cityPerformance.filter(c => c.state_code === selectedState)
        if (filteredCities.length === 0) return null
        return (
          <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-amber-500/30 shadow-lg shadow-amber-500/5">
            <div className="px-6 py-4 border-b border-amber-500/20 flex items-center justify-between">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-amber-500/20 to-yellow-500/20 flex items-center justify-center border border-amber-500/30">
                  <Target className="w-5 h-5 text-amber-400" />
                </div>
                <h3 className="text-lg font-bold text-white">
                  Cities in {STATE_NAMES[selectedState] || selectedState}
                </h3>
              </div>
              <button onClick={() => onStateClick(null)} className="text-gray-400 hover:text-white transition-colors p-1.5 rounded-lg hover:bg-white/5">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="p-6">
              <div className="overflow-x-auto">
                <table className="w-full">
                  <thead>
                    <tr className="bg-gradient-to-r from-amber-500/10 to-yellow-500/10 border-b border-amber-500/30">
                      <th className="px-4 py-3 text-left text-xs font-bold text-amber-400 uppercase">City</th>
                      <th className="px-4 py-3 text-right text-xs font-bold text-amber-400 uppercase">Radius</th>
                      <th className="px-4 py-3 text-right text-xs font-bold text-amber-400 uppercase">Leads</th>
                      <th className="px-4 py-3 text-right text-xs font-bold text-amber-400 uppercase">Spend</th>
                      <th className="px-4 py-3 text-right text-xs font-bold text-amber-400 uppercase">CPL</th>
                      <th className="px-4 py-3 text-right text-xs font-bold text-amber-400 uppercase">Impressions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-navy-500/20">
                    {filteredCities.map(city => (
                      <tr key={`${city.city_name}|${city.state}`} className="hover:bg-amber-500/5 transition-colors">
                        <td className="px-4 py-3 text-white font-medium">{city.city_name}</td>
                        <td className="px-4 py-3 text-right text-amber-300">{city.radius ? `+${city.radius} mi` : 'Exact'}</td>
                        <td className="px-4 py-3 text-right text-green-400 font-semibold">{city.leads}</td>
                        <td className="px-4 py-3 text-right text-yellow-400">{formatCurrency(city.spend)}</td>
                        <td className="px-4 py-3 text-right text-blue-400">{formatCurrency(city.cpl)}</td>
                        <td className="px-4 py-3 text-right text-gray-300">{city.impressions.toLocaleString()}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )
      })()}

      {/* Performance by Targeting Radius */}
      {radiusBandPerformance.length > 0 && (
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-orange-500/30 shadow-lg shadow-orange-500/5">
          <div className="px-6 py-4 border-b border-orange-500/20 flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-orange-500/20 to-amber-500/20 flex items-center justify-center border border-orange-500/30">
              <Target className="w-5 h-5 text-orange-400" />
            </div>
            <h3 className="text-lg font-bold text-white">Performance by Targeting Radius</h3>
          </div>
          <div className="p-6">
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="bg-gradient-to-r from-orange-500/10 to-amber-500/10 border-b border-orange-500/30">
                    <th className="px-4 py-3 text-left text-xs font-bold text-orange-400 uppercase">Radius Band</th>
                    <th className="px-4 py-3 text-right text-xs font-bold text-orange-400 uppercase">Cities</th>
                    <th className="px-4 py-3 text-right text-xs font-bold text-orange-400 uppercase">Leads</th>
                    <th className="px-4 py-3 text-right text-xs font-bold text-orange-400 uppercase">Spend</th>
                    <th className="px-4 py-3 text-right text-xs font-bold text-orange-400 uppercase">CPL</th>
                    <th className="px-4 py-3 text-right text-xs font-bold text-orange-400 uppercase">Share</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-navy-500/20">
                  {radiusBandPerformance.map(band => (
                    <tr key={band.band} className="hover:bg-orange-500/5 transition-colors">
                      <td className="px-4 py-3">
                        <span className="px-3 py-1 rounded-full text-xs font-medium bg-orange-500/10 text-orange-300 border border-orange-500/20">
                          {band.band}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right text-gray-300">{band.city_count}</td>
                      <td className="px-4 py-3 text-right text-green-400 font-semibold">{band.leads}</td>
                      <td className="px-4 py-3 text-right text-yellow-400">{formatCurrency(band.spend)}</td>
                      <td className="px-4 py-3 text-right text-blue-400">{formatCurrency(band.cpl)}</td>
                      <td className="px-4 py-3 text-right text-gray-300">{band.percentage}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* Top DMAs by Leads (Estimated) */}
      {dmaPerformance.length > 0 && (
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-indigo-500/30 shadow-lg shadow-indigo-500/5">
          <div className="px-6 py-4 border-b border-indigo-500/20 flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-indigo-500/20 to-blue-500/20 flex items-center justify-center border border-indigo-500/30">
              <BarChart3 className="w-5 h-5 text-indigo-400" />
            </div>
            <div>
              <h3 className="text-lg font-bold text-white">Top DMAs by Leads</h3>
              <span className="text-xs text-indigo-300 bg-indigo-500/10 px-2 py-0.5 rounded-full border border-indigo-500/20">
                Estimated from city targeting
              </span>
            </div>
          </div>
          <div className="p-6">
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="bg-gradient-to-r from-indigo-500/10 to-blue-500/10 border-b border-indigo-500/30">
                    <th className="px-4 py-3 text-left text-xs font-bold text-indigo-400 uppercase">Rank</th>
                    <th className="px-4 py-3 text-left text-xs font-bold text-indigo-400 uppercase">DMA</th>
                    <th className="px-4 py-3 text-right text-xs font-bold text-indigo-400 uppercase">Cities</th>
                    <th className="px-4 py-3 text-right text-xs font-bold text-indigo-400 uppercase">Leads</th>
                    <th className="px-4 py-3 text-right text-xs font-bold text-indigo-400 uppercase">Spend</th>
                    <th className="px-4 py-3 text-right text-xs font-bold text-indigo-400 uppercase">CPL</th>
                    <th className="px-4 py-3 text-right text-xs font-bold text-indigo-400 uppercase">Share</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-navy-500/20">
                  {dmaPerformance.slice(0, 15).map((dma, index) => (
                    <tr key={dma.dma_code} className="hover:bg-indigo-500/5 transition-colors">
                      <td className="px-4 py-3">
                        <span className="w-7 h-7 rounded-lg bg-gradient-to-br from-indigo-500/30 to-blue-500/30 text-indigo-400 text-xs flex items-center justify-center font-bold border border-indigo-500/30">
                          {index + 1}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-white font-medium">
                        {dma.dma_name}
                        {dma.dma_code === 0 && <span className="ml-2 text-xs text-gray-500">(unmapped)</span>}
                      </td>
                      <td className="px-4 py-3 text-right text-gray-300">{dma.city_count}</td>
                      <td className="px-4 py-3 text-right text-green-400 font-semibold">{dma.leads}</td>
                      <td className="px-4 py-3 text-right text-yellow-400">{formatCurrency(dma.spend)}</td>
                      <td className="px-4 py-3 text-right text-blue-400">{formatCurrency(dma.cpl)}</td>
                      <td className="px-4 py-3 text-right text-gray-300">{dma.percentage}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

// ============================================================================
// Creative Analysis Tab
// ============================================================================

interface CreativeTabProps {
  ctaPerformance: CTAPerformance[]
  qualityRankings: QualityRanking[]
  dowHeatmap: DayOfWeekHeatmapRow[]
  selectedAccountId: string | null
  accounts: MetaAccount[]
  apiService: MetaAdsApiService
  hiddenSections?: string[]
}

// Extended type to track which account each image belongs to
interface GalleryImage extends MediaGalleryImage {
  account_id: string
}

const CreativeTab = ({ ctaPerformance, qualityRankings, dowHeatmap, selectedAccountId, accounts, apiService, hiddenSections = [] }: CreativeTabProps) => {
  const hide = (section: string) => hiddenSections.includes(section)
  const [gallery, setGallery] = useState<GalleryImage[]>([])
  const [galleryLoading, setGalleryLoading] = useState(false)
  const [selectedImage, setSelectedImage] = useState<GalleryImage | null>(null)
  const [imagePerformance, setImagePerformance] = useState<ImagePerformance | null>(null)
  const [videoPerformance, setVideoPerformance] = useState<import('../services/saasMetaAdsApi').VideoPerformance | null>(null)
  const [performanceLoading, setPerformanceLoading] = useState(false)

  // Load gallery when selected account changes
  useEffect(() => {
    loadGallery()
  }, [selectedAccountId])

  // Load performance when image/video is selected
  useEffect(() => {
    if (!selectedImage) {
      setImagePerformance(null)
      setVideoPerformance(null)
      return
    }
    if (selectedImage.media_type === 'video' && selectedImage.video_id) {
      loadVideoPerformance(selectedImage.video_id, selectedImage.account_id)
    } else {
      loadImagePerformance(selectedImage.image_hash, selectedImage.account_id)
    }
  }, [selectedImage])

  const loadGallery = async () => {
    setGalleryLoading(true)
    setGallery([])
    try {
      if (selectedAccountId) {
        const response = await apiService.getMediaGallery(selectedAccountId, 100)
        const imagesWithAccount = response.images.map(img => ({
          ...img,
          account_id: selectedAccountId
        }))
        setGallery(imagesWithAccount)
      } else {
        const allImages: GalleryImage[] = []
        for (const acc of accounts) {
          try {
            const response = await apiService.getMediaGallery(acc.account_id, 20)
            const imagesWithAccount = response.images.map(img => ({
              ...img,
              account_id: acc.account_id
            }))
            allImages.push(...imagesWithAccount)
          } catch (err) {
            console.error(`Error loading gallery for ${acc.name}:`, err)
          }
        }
        setGallery(allImages)
      }
    } catch (err) {
      console.error('Error loading gallery:', err)
    } finally {
      setGalleryLoading(false)
    }
  }

  const loadImagePerformance = async (imageHash: string, accountId: string) => {
    setPerformanceLoading(true)
    setVideoPerformance(null)
    try {
      const response = await apiService.getImagePerformance(accountId, imageHash, 90)
      setImagePerformance(response)
    } catch (err) {
      console.error('Error loading image performance:', err)
      setImagePerformance(null)
    } finally {
      setPerformanceLoading(false)
    }
  }

  const loadVideoPerformance = async (videoId: string, accountId: string) => {
    setPerformanceLoading(true)
    setImagePerformance(null)
    try {
      if (!apiService.getVideoCreativeAnalysis) return
      const response = await apiService.getVideoCreativeAnalysis(accountId, videoId, 90)
      setVideoPerformance(response)
    } catch (err) {
      console.error('Error loading video performance:', err)
      setVideoPerformance(null)
    } finally {
      setPerformanceLoading(false)
    }
  }

  // Get current account name for display
  const currentAccountName = selectedAccountId
    ? accounts.find(a => a.account_id === selectedAccountId)?.name
    : 'All Accounts'

  // Build heatmap grid: creative_types as rows, days as columns
  const DOW_ORDER = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
  const creativeTypes = Array.from(new Set(dowHeatmap.map(r => r.creative_type))).sort()
  const dowCell = (ctype: string, day: string) =>
    dowHeatmap.find(r => r.creative_type === ctype && r.day === day)
  const allCpls = dowHeatmap.filter(r => r.cpl > 0).map(r => r.cpl)
  const minCpl = allCpls.length ? Math.min(...allCpls) : 0
  const maxCpl = allCpls.length ? Math.max(...allCpls) : 1
  const getCplColor = (cpl: number) => {
    if (cpl === 0) return 'bg-navy-700/40 text-gray-600'
    const ratio = (cpl - minCpl) / (maxCpl - minCpl + 0.01)
    if (ratio < 0.33) return 'bg-green-500/30 text-green-300 border border-green-500/30'
    if (ratio < 0.66) return 'bg-yellow-500/30 text-yellow-300 border border-yellow-500/30'
    return 'bg-red-500/30 text-red-300 border border-red-500/30'
  }

  return (
    <div className="space-y-6">

      {/* Day-of-Week x Creative Type Heatmap */}
      {dowHeatmap.length > 0 && (
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/30 shadow-lg shadow-cyan-500/5">
          <div className="px-6 py-4 border-b border-cyan-500/20 flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-cyan-500/20 to-blue-500/20 flex items-center justify-center border border-cyan-500/30">
              <BarChart3 className="w-5 h-5 text-cyan-400" />
            </div>
            <div>
              <h3 className="text-lg font-bold text-white">Creative Performance by Day of Week</h3>
              <p className="text-xs text-gray-400 mt-0.5">CPL heatmap — green = efficient, red = expensive</p>
            </div>
          </div>
          <div className="p-6 overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr>
                  <th className="text-left text-gray-400 font-medium pb-3 pr-4">Creative Type</th>
                  {DOW_ORDER.map(day => (
                    <th key={day} className="text-center text-gray-400 font-medium pb-3 px-2 min-w-[80px]">{day}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="space-y-1">
                {creativeTypes.map(ctype => (
                  <tr key={ctype}>
                    <td className="text-gray-300 font-medium py-2 pr-4 capitalize whitespace-nowrap">
                      {ctype.replace(/_/g, ' ')}
                    </td>
                    {DOW_ORDER.map(day => {
                      const cell = dowCell(ctype, day)
                      return (
                        <td key={day} className="px-2 py-1 text-center">
                          {cell ? (
                            <div className={`rounded-lg px-2 py-2 text-xs font-semibold ${getCplColor(cell.cpl)}`}>
                              <div>${cell.cpl > 0 ? cell.cpl.toFixed(0) : '—'}</div>
                              <div className="text-gray-400 font-normal">{cell.leads} leads</div>
                            </div>
                          ) : (
                            <div className="rounded-lg px-2 py-2 bg-navy-700/40 text-gray-600 text-xs">—</div>
                          )}
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Creative Gallery */}
      <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-pink-500/30 shadow-lg shadow-pink-500/5">
        <div className="px-6 py-4 border-b border-pink-500/20 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-pink-500/20 to-rose-500/20 flex items-center justify-center border border-pink-500/30">
              <Image className="w-5 h-5 text-pink-400" />
            </div>
            <h3 className="text-lg font-bold text-white">Ad Creative Gallery</h3>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-sm text-gray-400">{currentAccountName}</span>
            <span className="text-sm text-gray-500">•</span>
            <span className="px-3 py-1 rounded-full text-xs font-semibold bg-pink-500/20 text-pink-400 border border-pink-500/30">
              {gallery.filter(i => i.media_type !== 'video').length} images
            </span>
            {gallery.some(i => i.media_type === 'video') && (
              <span className="px-3 py-1 rounded-full text-xs font-semibold bg-purple-500/20 text-purple-400 border border-purple-500/30">
                {gallery.filter(i => i.media_type === 'video').length} videos
              </span>
            )}
          </div>
        </div>
        <div className="p-6">
          {galleryLoading ? (
            <div className="flex items-center justify-center py-12">
              <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-pink-500"></div>
            </div>
          ) : gallery.length > 0 ? (
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-3">
              {gallery.map((img) => (
                <div
                  key={img.video_id ?? img.image_hash}
                  className={`relative aspect-square bg-navy-700/50 rounded-xl overflow-hidden cursor-pointer hover:ring-2 transition-all group border ${img.media_type === 'video' ? 'hover:ring-purple-500 border-purple-500/10' : 'hover:ring-pink-500 border-pink-500/10'}`}
                  onClick={() => setSelectedImage(img)}
                >
                  <img
                    src={img.url}
                    alt={img.media_type === 'video' ? `Video thumbnail ${img.video_id}` : `Ad creative ${img.image_hash.slice(0, 8)}`}
                    className="w-full h-full object-cover"
                    loading="lazy"
                  />
                  {img.media_type === 'video' && (
                    <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
                      <div className="w-10 h-10 rounded-full bg-black/60 flex items-center justify-center">
                        <svg className="w-5 h-5 text-white ml-0.5" fill="currentColor" viewBox="0 0 24 24">
                          <path d="M8 5v14l11-7z" />
                        </svg>
                      </div>
                    </div>
                  )}
                  <div className="absolute inset-0 bg-gradient-to-t from-black/60 to-transparent opacity-0 group-hover:opacity-100 transition-opacity flex items-end p-2">
                    <span className="text-white text-xs truncate">
                      {img.media_type === 'video' ? (img.video_id ?? '').slice(0, 12) : img.image_hash.slice(0, 12)}...
                    </span>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="text-center py-12 text-gray-400">
              <Image className="w-12 h-12 mx-auto mb-3 opacity-50" />
              <p>No ad creatives found</p>
            </div>
          )}
        </div>
      </div>

      {/* Image Modal with Performance Data */}
      {selectedImage && (
        <div
          className="fixed inset-0 bg-black/90 z-50 flex items-center justify-center p-4 overflow-y-auto"
          onClick={() => setSelectedImage(null)}
        >
          <div className="relative max-w-6xl w-full my-8" onClick={e => e.stopPropagation()}>
            <button
              className="absolute -top-10 right-0 text-white hover:text-cyan-400 transition-colors z-10"
              onClick={() => setSelectedImage(null)}
            >
              <X className="w-8 h-8" />
            </button>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              {/* Preview */}
              <div className="flex flex-col items-center">
                <div className="relative">
                  <img
                    src={selectedImage.url}
                    alt="Ad creative preview"
                    className="max-w-full max-h-[60vh] object-contain rounded-lg"
                  />
                  {selectedImage.media_type === 'video' && (
                    <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
                      <div className="w-16 h-16 rounded-full bg-black/50 flex items-center justify-center">
                        <svg className="w-8 h-8 text-white ml-1" fill="currentColor" viewBox="0 0 24 24">
                          <path d="M8 5v14l11-7z" />
                        </svg>
                      </div>
                    </div>
                  )}
                </div>
                <div className="mt-3 text-center text-gray-400 text-sm">
                  {selectedImage.media_type === 'video' ? (
                    <>
                      <p className="text-xs mt-1 text-gray-500">Video ID: {selectedImage.video_id}</p>
                    </>
                  ) : (
                    <>
                      {imagePerformance?.image_name && (
                        <p className="text-white font-medium mb-1">{imagePerformance.image_name}</p>
                      )}
                      {imagePerformance?.width && imagePerformance?.height && (
                        <p>{imagePerformance.width} x {imagePerformance.height}px</p>
                      )}
                      <p className="text-xs mt-1 text-gray-500">Hash: {selectedImage.image_hash}</p>
                    </>
                  )}
                </div>
              </div>

              {/* Performance Data */}
              <div className="bg-navy-800/50 rounded-lg p-6">
                <h3 className="text-xl font-semibold text-white mb-4">
                  {selectedImage.media_type === 'video' ? 'Video Performance' : 'Aggregated Asset Performance'}
                </h3>

                {performanceLoading ? (
                  <div className="flex items-center justify-center py-12">
                    <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-cyan-400"></div>
                  </div>
                ) : selectedImage.media_type === 'video' ? (
                  videoPerformance ? (
                    <>
                      <div className="grid grid-cols-2 gap-4 mb-6">
                        <div className="bg-navy-700/50 rounded-lg p-4">
                          <div className="text-gray-400 text-sm">Spend</div>
                          <div className="text-2xl font-bold text-white">{formatCurrency(videoPerformance.performance.total_spend ?? 0)}</div>
                        </div>
                        <div className="bg-navy-700/50 rounded-lg p-4">
                          <div className="text-gray-400 text-sm">Leads</div>
                          <div className="text-2xl font-bold text-green-400">{videoPerformance.performance.total_leads ?? 0}</div>
                        </div>
                        <div className="bg-navy-700/50 rounded-lg p-4">
                          <div className="text-gray-400 text-sm">Cost per Lead</div>
                          <div className="text-2xl font-bold text-blue-400">{formatCurrency(videoPerformance.performance.avg_cpl ?? 0)}</div>
                        </div>
                        <div className="bg-navy-700/50 rounded-lg p-4">
                          <div className="text-gray-400 text-sm">CTR</div>
                          <div className="text-2xl font-bold text-cyan-400">{(videoPerformance.performance.avg_ctr ?? 0).toFixed(2)}%</div>
                        </div>
                      </div>
                      <div className="border-t border-gray-700 pt-4 mb-4">
                        <h4 className="text-sm font-medium text-gray-400 mb-3">Video Engagement</h4>
                        <div className="grid grid-cols-2 gap-3">
                          <div className="bg-navy-700/30 rounded-lg p-3 text-center">
                            <div className="text-gray-400 text-xs mb-1">Hook Rate (25%)</div>
                            <div className="text-lg font-bold text-purple-400">
                              {videoPerformance.video_engagement.hook_rate != null ? `${(videoPerformance.video_engagement.hook_rate * 100).toFixed(1)}%` : '—'}
                            </div>
                          </div>
                          <div className="bg-navy-700/30 rounded-lg p-3 text-center">
                            <div className="text-gray-400 text-xs mb-1">Midpoint (50%)</div>
                            <div className="text-lg font-bold text-purple-400">
                              {videoPerformance.video_engagement.midpoint_rate != null ? `${(videoPerformance.video_engagement.midpoint_rate * 100).toFixed(1)}%` : '—'}
                            </div>
                          </div>
                          <div className="bg-navy-700/30 rounded-lg p-3 text-center">
                            <div className="text-gray-400 text-xs mb-1">Completion (100%)</div>
                            <div className="text-lg font-bold text-green-400">
                              {videoPerformance.video_engagement.completion_rate != null ? `${(videoPerformance.video_engagement.completion_rate * 100).toFixed(1)}%` : '—'}
                            </div>
                          </div>
                          <div className="bg-navy-700/30 rounded-lg p-3 text-center">
                            <div className="text-gray-400 text-xs mb-1">ThruPlay Rate</div>
                            <div className="text-lg font-bold text-green-400">
                              {videoPerformance.video_engagement.thruplay_rate != null ? `${(videoPerformance.video_engagement.thruplay_rate * 100).toFixed(1)}%` : '—'}
                            </div>
                          </div>
                        </div>
                        {videoPerformance.video_engagement.avg_watch_seconds != null && (
                          <div className="mt-3 text-center">
                            <span className="text-gray-400 text-sm">Avg Watch Time: </span>
                            <span className="text-white font-semibold">{videoPerformance.video_engagement.avg_watch_seconds.toFixed(1)}s</span>
                          </div>
                        )}
                      </div>
                      <div className="border-t border-gray-700 pt-4">
                        <div className="flex items-center justify-between">
                          <span className="text-gray-400 text-sm">Ads using this video</span>
                          <span className="text-cyan-400 font-semibold">{videoPerformance.performance.ads_using_video ?? 0}</span>
                        </div>
                      </div>
                    </>
                  ) : (
                    <div className="text-center py-8">
                      <AlertCircle className="w-12 h-12 mx-auto mb-3 text-yellow-500 opacity-70" />
                      <p className="text-yellow-400 font-semibold mb-2">No Video Data</p>
                      <p className="text-gray-400 text-sm">Performance data for this video hasn't been analyzed yet.</p>
                    </div>
                  )
                ) : imagePerformance?.has_direct_performance ? (
                  <>
                    {/* Main Metrics */}
                    <div className="grid grid-cols-2 gap-4 mb-6">
                      <div className="bg-navy-700/50 rounded-lg p-4">
                        <div className="text-gray-400 text-sm">Spend</div>
                        <div className="text-2xl font-bold text-white">{formatCurrency(imagePerformance.performance.spend)}</div>
                      </div>
                      <div className="bg-navy-700/50 rounded-lg p-4">
                        <div className="text-gray-400 text-sm">Leads</div>
                        <div className="text-2xl font-bold text-green-400">{imagePerformance.performance.leads}</div>
                      </div>
                      <div className="bg-navy-700/50 rounded-lg p-4">
                        <div className="text-gray-400 text-sm">Cost per Lead</div>
                        <div className="text-2xl font-bold text-blue-400">{formatCurrency(imagePerformance.performance.cpl)}</div>
                      </div>
                      <div className="bg-navy-700/50 rounded-lg p-4">
                        <div className="text-gray-400 text-sm">CTR</div>
                        <div className="text-2xl font-bold text-cyan-400">{imagePerformance.performance.ctr.toFixed(2)}%</div>
                      </div>
                    </div>

                    {/* Secondary Metrics */}
                    <div className="grid grid-cols-2 gap-4 mb-6">
                      <div className="text-center">
                        <div className="text-gray-400 text-sm">Impressions</div>
                        <div className="text-lg font-semibold text-white">{formatNumber(imagePerformance.performance.impressions)}</div>
                      </div>
                      <div className="text-center">
                        <div className="text-gray-400 text-sm">Clicks</div>
                        <div className="text-lg font-semibold text-white">{formatNumber(imagePerformance.performance.clicks)}</div>
                      </div>
                    </div>

                    {/* Creatives Info */}
                    <div className="border-t border-gray-700 pt-4">
                      <div className="flex items-center justify-between mb-3">
                        <span className="text-gray-400 text-sm">Ads using this image</span>
                        <span className="text-cyan-400 font-semibold">{imagePerformance.ads_linked}</span>
                      </div>
                      <div className="flex items-center justify-between">
                        <span className="text-gray-400 text-sm">Creative variations</span>
                        <span className="text-cyan-400 font-semibold">{imagePerformance.creatives.count}</span>
                      </div>
                    </div>

                    {/* Creative Details */}
                    {imagePerformance.creatives.details.length > 0 && (
                      <div className="mt-4 border-t border-gray-700 pt-4">
                        <h4 className="text-sm font-medium text-gray-400 mb-2">Creative Headlines</h4>
                        <div className="space-y-2 max-h-32 overflow-y-auto">
                          {imagePerformance.creatives.details.slice(0, 3).map((creative, i) => (
                            <div key={i} className="text-sm text-white bg-navy-700/30 rounded px-3 py-2">
                              {creative.headline || creative.name || 'Untitled'}
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </>
                ) : (
                  <div className="text-center py-8">
                    <AlertCircle className="w-12 h-12 mx-auto mb-3 text-yellow-500 opacity-70" />
                    <p className="text-yellow-400 font-semibold mb-2">Orphaned Image</p>
                    <p className="text-gray-400 text-sm mb-4 max-w-sm mx-auto">
                      This image exists in your media library but isn't linked to any active ads.
                      It may be unused, from a paused campaign, or the creative data hasn't synced yet.
                    </p>

                    {/* Show account context as fallback */}
                    {imagePerformance?.account_context && (
                      <div className="bg-navy-700/30 rounded-lg p-4 text-left">
                        <h4 className="text-sm font-medium text-gray-400 mb-3">Account Averages (for reference)</h4>
                        <div className="grid grid-cols-2 gap-3 text-sm">
                          <div>
                            <span className="text-gray-500">Avg CPL:</span>
                            <span className="ml-2 text-white">{formatCurrency(imagePerformance.account_context.avg_cpl)}</span>
                          </div>
                          <div>
                            <span className="text-gray-500">Avg CTR:</span>
                            <span className="ml-2 text-white">{imagePerformance.account_context.avg_ctr.toFixed(2)}%</span>
                          </div>
                          <div>
                            <span className="text-gray-500">Total Leads:</span>
                            <span className="ml-2 text-white">{imagePerformance.account_context.total_leads}</span>
                          </div>
                          <div>
                            <span className="text-gray-500">Total Ads:</span>
                            <span className="ml-2 text-white">{imagePerformance.account_context.total_ads}</span>
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* By CTA Type */}
        {!hide('cta') && <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-amber-500/30 shadow-lg shadow-amber-500/5">
          <div className="px-6 py-4 border-b border-amber-500/20 flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-amber-500/20 to-yellow-500/20 flex items-center justify-center border border-amber-500/30">
              <MousePointerClick className="w-5 h-5 text-amber-400" />
            </div>
            <h3 className="text-lg font-bold text-white">Performance by CTA Type</h3>
          </div>
          <div className="p-6">
            {ctaPerformance.length > 0 ? (
              <div className="space-y-3">
                {ctaPerformance.map((cta) => (
                  <div key={cta.cta_type} className="p-4 bg-navy-700/30 rounded-xl border border-amber-500/10 hover:border-amber-500/30 transition-colors">
                    <div className="flex items-center justify-between mb-2">
                      <span className="text-white font-medium">{cta.cta_type}</span>
                      <span className="px-2 py-1 rounded-lg text-xs font-semibold bg-amber-500/20 text-amber-400 border border-amber-500/30">{cta.usage_count} ads</span>
                    </div>
                    <div className="grid grid-cols-3 gap-4 text-sm">
                      <div>
                        <div className="text-gray-400 text-xs uppercase">Leads</div>
                        <div className="text-green-400 font-bold">{cta.leads}</div>
                      </div>
                      <div>
                        <div className="text-gray-400 text-xs uppercase">CPL</div>
                        <div className="text-blue-400 font-bold">{formatCurrency(cta.cpl)}</div>
                      </div>
                      <div>
                        <div className="text-gray-400 text-xs uppercase">CTR</div>
                        <div className="text-cyan-400 font-bold">{(cta.ctr * 100).toFixed(2)}%</div>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="text-center py-8 text-gray-400">
                <p>CTA performance data coming soon</p>
              </div>
            )}
          </div>
        </div>}

        {/* Quality Ranking Distribution */}
        {!hide('quality') && <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-indigo-500/30 shadow-lg shadow-indigo-500/5">
          <div className="px-6 py-4 border-b border-indigo-500/20 flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-indigo-500/20 to-purple-500/20 flex items-center justify-center border border-indigo-500/30">
              <BarChart3 className="w-5 h-5 text-indigo-400" />
            </div>
            <h3 className="text-lg font-bold text-white">Quality Ranking Distribution</h3>
          </div>
          <div className="p-6">
            {qualityRankings.length > 0 ? (
              <>
                <div className="h-64 min-w-0">
                  <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                    <PieChart>
                      <Pie
                        data={qualityRankings as any[]}
                        cx="50%"
                        cy="50%"
                        outerRadius={100}
                        dataKey="ad_count"
                        nameKey="ranking"
                        label={({ ranking, percentage }: any) => `${ranking}: ${percentage}%`}
                      >
                        {qualityRankings.map((_, index) => (
                          <Cell key={index} fill={COLORS[index % COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip
                        contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #1e3a5f', borderRadius: '12px' }}
                      />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
                <div className="mt-4 space-y-2">
                  {qualityRankings.map((ranking, index) => (
                    <div key={ranking.ranking} className="flex items-center justify-between p-2 bg-navy-700/30 rounded-lg border border-indigo-500/10 hover:border-indigo-500/30 transition-colors text-sm">
                      <div className="flex items-center gap-2">
                        <div className="w-3 h-3 rounded-full" style={{ backgroundColor: COLORS[index] }}></div>
                        <span className="text-gray-300">{ranking.ranking}</span>
                      </div>
                      <div className="text-right">
                        <span className="text-white font-medium">{ranking.ad_count} ads</span>
                        <span className="text-gray-400 ml-2">({ranking.percentage}%)</span>
                      </div>
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <div className="text-center py-8 text-gray-400">
                <p>Quality ranking data coming soon</p>
              </div>
            )}
          </div>
        </div>}
      </div>

    </div>
  )
}

export default MetaDashboard
