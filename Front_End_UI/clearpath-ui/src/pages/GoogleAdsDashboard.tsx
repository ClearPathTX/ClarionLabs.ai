import { useState, useEffect, useMemo } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  BarChart3,
  Target,
  Search,
  Globe,
  CheckCircle2,
  Download,
  TrendingUp,
  TrendingDown,
  AlertTriangle,
  DollarSign,
  MousePointerClick,
  Eye,
  Activity,
  AlertCircle,
  Gauge,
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
  Cell,
} from 'recharts'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
import { Button } from '../components/ui/Button'
import { ProfileButton } from '../components/ProfileButton'
import { formatCurrency, formatNumber } from '../lib/utils'
import { USMapChart } from '../components/USMapChart'
import {
  googleAdsDashboardApi,
  type GoogleAdsKPIs,
  type GoogleAdsAccount,
  type GoogleAdsCampaignOption,
  type TimeSeriesPoint,
  type FunnelStage,
  type ImpressionShareGauge,
  type CampaignRow,
  type AdGroupRow,
  type AdRow,
  type KeywordRow,
  type SearchTermRow,
  type ConversionActionRow,
  type ChannelValueRow,
  type LostBudgetRow,
  type LandingPageRow,
  type GA4GeoRow,
  type ScrollDepthRow,
  type HourlyRow,
  type SiteSearchRow,
  type QualityScoreBucket,
  type AdStrengthBucket,
  type MatchTypeRow,
  type GoogleAdsApiOptions,
} from '../services/googleAdsDashboardApi'

type TabType = 'summary' | 'campaigns' | 'keywords' | 'ga4' | 'conversions'

const COLORS = ['#06b6d4', '#3b82f6', '#8b5cf6', '#ec4899', '#f59e0b', '#10b981']

export const GoogleAdsDashboard = () => {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()

  // ---- Tab ----
  const initialTab = (searchParams.get('tab') as TabType) || 'summary'
  const [activeTab, setActiveTab] = useState<TabType>(initialTab)

  // ---- Filters ----
  const [dateRange, setDateRange] = useState<number>(30)
  const [isCustomDateRange, setIsCustomDateRange] = useState(false)
  const [customStartDate, setCustomStartDate] = useState('')
  const [customEndDate, setCustomEndDate] = useState('')
  const [accounts, setAccounts] = useState<GoogleAdsAccount[]>([])
  const [campaigns, setCampaigns] = useState<GoogleAdsCampaignOption[]>([])
  const [selectedCustomerId, setSelectedCustomerId] = useState<string | null>(null)
  const [selectedCampaignId, setSelectedCampaignId] = useState<string | null>(null)

  // ---- Loading / error ----
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // ---- GA4 status ----
  const [ga4Connected, setGa4Connected] = useState<boolean>(false)

  // ---- Summary data ----
  const [kpis, setKpis] = useState<GoogleAdsKPIs | null>(null)
  const [timeSeries, setTimeSeries] = useState<TimeSeriesPoint[]>([])
  const [funnel, setFunnel] = useState<FunnelStage[]>([])
  const [impressionShare, setImpressionShare] = useState<ImpressionShareGauge | null>(null)
  const [optScore, setOptScore] = useState<{ optimization_score: number; campaign_count: number } | null>(null)
  const [topCampaigns, setTopCampaigns] = useState<CampaignRow[]>([])
  const [sessionsVsClicks, setSessionsVsClicks] = useState<
    { date: string; google_ads_clicks: number; ga4_sessions: number; match_rate: number }[]
  >([])

  // ---- Campaigns data ----
  const [campaignsTable, setCampaignsTable] = useState<CampaignRow[]>([])
  const [adGroups, setAdGroups] = useState<AdGroupRow[]>([])
  const [ads, setAds] = useState<AdRow[]>([])
  const [problemAds, setProblemAds] = useState<AdRow[]>([])
  const [adStrength, setAdStrength] = useState<AdStrengthBucket[]>([])

  // ---- Keywords data ----
  const [keywords, setKeywords] = useState<KeywordRow[]>([])
  const [qualityScoreDist, setQualityScoreDist] = useState<QualityScoreBucket[]>([])
  const [searchTerms, setSearchTerms] = useState<SearchTermRow[]>([])
  const [convertingTerms, setConvertingTerms] = useState<SearchTermRow[]>([])
  const [matchTypes, setMatchTypes] = useState<MatchTypeRow[]>([])
  const [network, setNetwork] = useState<'SEARCH' | 'SEARCH_PARTNERS' | 'ALL'>('SEARCH')

  // ---- Conversions data ----
  const [conversionActions, setConversionActions] = useState<ConversionActionRow[]>([])
  const [channelValue, setChannelValue] = useState<ChannelValueRow[]>([])
  const [lostBudget, setLostBudget] = useState<LostBudgetRow[]>([])

  // ---- GA4 data ----
  const [landingPages, setLandingPages] = useState<LandingPageRow[]>([])
  const [ga4Geo, setGa4Geo] = useState<GA4GeoRow[]>([])
  const [scrollDepth, setScrollDepth] = useState<ScrollDepthRow[]>([])
  const [hourly, setHourly] = useState<HourlyRow[]>([])
  const [siteSearch, setSiteSearch] = useState<SiteSearchRow[]>([])

  // ---- Options builder ----
  const apiOptions: GoogleAdsApiOptions = useMemo(() => {
    const base: GoogleAdsApiOptions = {}
    if (isCustomDateRange && customStartDate && customEndDate) {
      base.start_date = customStartDate
      base.end_date = customEndDate
    } else {
      base.days = dateRange
    }
    if (selectedCustomerId) base.customer_id = selectedCustomerId
    if (selectedCampaignId) base.campaign_id = selectedCampaignId
    return base
  }, [dateRange, isCustomDateRange, customStartDate, customEndDate, selectedCustomerId, selectedCampaignId])

  // Query string carried over when drilling into a campaign / ad group / ad.
  const drillQuery = useMemo(() => {
    const p = new URLSearchParams()
    if (selectedCustomerId) p.set('customer_id', selectedCustomerId)
    if (isCustomDateRange && customStartDate && customEndDate) {
      p.set('start_date', customStartDate)
      p.set('end_date', customEndDate)
    } else {
      p.set('days', String(dateRange))
    }
    return p.toString()
  }, [selectedCustomerId, dateRange, isCustomDateRange, customStartDate, customEndDate])

  const drillToCampaign = (campaignId: string) =>
    navigate(`/google-ads-dashboard/campaign/${campaignId}?${drillQuery}`)
  const drillToAdGroup = (campaignId: string, adGroupId: string) =>
    navigate(`/google-ads-dashboard/campaign/${campaignId}/ad-group/${adGroupId}?${drillQuery}`)

  // ---- Mount effects ----
  useEffect(() => {
    googleAdsDashboardApi
      .getAccounts()
      .then(setAccounts)
      .catch(err => console.error('Failed to load accounts', err))
    googleAdsDashboardApi
      .getGA4Status()
      .then(s => setGa4Connected(s.connected))
      .catch(err => {
        console.error('Failed GA4 status', err)
        setGa4Connected(false)
      })
  }, [])

  useEffect(() => {
    googleAdsDashboardApi
      .getCampaigns({ customer_id: selectedCustomerId ?? undefined })
      .then(setCampaigns)
      .catch(err => console.error('Failed to load campaigns', err))
  }, [selectedCustomerId])

  // ---- Data loader ----
  useEffect(() => {
    loadTab()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeTab, apiOptions, ga4Connected, network])

  const loadTab = async () => {
    setIsLoading(true)
    setError(null)
    try {
      if (activeTab === 'summary') {
        const [k, t, f, is, os, tc] = await Promise.all([
          googleAdsDashboardApi.getKPIs(apiOptions),
          googleAdsDashboardApi.getTimeSeries(apiOptions),
          googleAdsDashboardApi.getFunnel(apiOptions),
          googleAdsDashboardApi.getImpressionShare(apiOptions),
          googleAdsDashboardApi.getOptimizationScore({ customer_id: selectedCustomerId ?? undefined }),
          googleAdsDashboardApi.getTopCampaigns({ ...apiOptions, limit: 5 }),
        ])
        setKpis(k)
        setTimeSeries(t)
        setFunnel(f)
        setImpressionShare(is)
        setOptScore(os)
        setTopCampaigns(tc)
        if (ga4Connected) {
          const svc = await googleAdsDashboardApi.getGA4SessionsVsClicks(apiOptions)
          setSessionsVsClicks(svc.data)
        } else {
          setSessionsVsClicks([])
        }
      } else if (activeTab === 'campaigns') {
        const [ct, ag, ad, pa, as_] = await Promise.all([
          googleAdsDashboardApi.getCampaignsTable(apiOptions),
          googleAdsDashboardApi.getAdGroups(apiOptions),
          googleAdsDashboardApi.getAds(apiOptions),
          googleAdsDashboardApi.getAds(apiOptions, true),
          googleAdsDashboardApi.getAdStrengthDistribution({
            customer_id: selectedCustomerId ?? undefined,
            campaign_id: selectedCampaignId ?? undefined,
          }),
        ])
        setCampaignsTable(ct)
        setAdGroups(ag)
        setAds(ad)
        setProblemAds(pa)
        setAdStrength(as_)
      } else if (activeTab === 'keywords') {
        const [kw, qs, st, ct, mt] = await Promise.all([
          googleAdsDashboardApi.getKeywords(apiOptions),
          googleAdsDashboardApi.getQualityScoreDistribution({
            customer_id: selectedCustomerId ?? undefined,
            campaign_id: selectedCampaignId ?? undefined,
          }),
          googleAdsDashboardApi.getSearchTerms(apiOptions, network),
          googleAdsDashboardApi.getSearchTermsConverting(apiOptions),
          googleAdsDashboardApi.getMatchTypePerformance(apiOptions),
        ])
        setKeywords(kw)
        setQualityScoreDist(qs)
        setSearchTerms(st)
        setConvertingTerms(ct)
        setMatchTypes(mt)
      } else if (activeTab === 'conversions') {
        const [ca, cv, lb] = await Promise.all([
          googleAdsDashboardApi.getConversionActions(apiOptions),
          googleAdsDashboardApi.getConversionValueByChannel(apiOptions),
          googleAdsDashboardApi.getLostBudgetEstimator(apiOptions),
        ])
        setConversionActions(ca)
        setChannelValue(cv)
        setLostBudget(lb)
      } else if (activeTab === 'ga4') {
        if (ga4Connected) {
          const [lp, geo, sd, hr, ss] = await Promise.all([
            googleAdsDashboardApi.getGA4LandingPages(apiOptions),
            googleAdsDashboardApi.getGA4Geo(apiOptions),
            googleAdsDashboardApi.getGA4ScrollDepth(apiOptions),
            googleAdsDashboardApi.getGA4Hourly(apiOptions),
            googleAdsDashboardApi.getGA4SiteSearch(apiOptions),
          ])
          setLandingPages(lp.data)
          setGa4Geo(geo.data)
          setScrollDepth(sd.data)
          setHourly(hr.data)
          setSiteSearch(ss.data)
        }
      }
    } catch (e) {
      console.error('Dashboard load error', e)
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setIsLoading(false)
    }
  }

  const handleTabChange = (t: TabType) => {
    setActiveTab(t)
    setSearchParams(prev => {
      const next = new URLSearchParams(prev)
      next.set('tab', t)
      return next
    })
  }

  const handleDateRangeChange = (v: string) => {
    if (v === 'custom') {
      setIsCustomDateRange(true)
    } else {
      setIsCustomDateRange(false)
      setDateRange(Number(v))
    }
  }

  // =========================================================================
  // Helper renderers
  // =========================================================================

  const KPICard = ({
    label,
    value,
    delta,
    icon: Icon,
    format = 'number',
  }: {
    label: string
    value: number
    delta: number
    icon: React.ComponentType<{ className?: string }>
    format?: 'number' | 'currency' | 'percent' | 'x'
  }) => {
    const deltaPositive = delta >= 0
    const display =
      format === 'currency'
        ? formatCurrency(value)
        : format === 'percent'
        ? `${value.toFixed(2)}%`
        : format === 'x'
        ? `${value.toFixed(2)}x`
        : formatNumber(Math.round(value))
    return (
      <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4 backdrop-blur-sm">
        <div className="flex items-start justify-between mb-2">
          <Icon className="w-5 h-5 text-cyan-400" />
          <div
            className={`flex items-center gap-1 text-xs font-medium ${
              deltaPositive ? 'text-emerald-400' : 'text-rose-400'
            }`}
          >
            {deltaPositive ? <TrendingUp className="w-3 h-3" /> : <TrendingDown className="w-3 h-3" />}
            {Math.abs(delta).toFixed(1)}%
          </div>
        </div>
        <div className="text-xs text-slate-400 uppercase tracking-wider">{label}</div>
        <div className="text-2xl font-bold text-slate-100 mt-1">{display}</div>
      </div>
    )
  }

  const qualityScoreColor = (score: number | null | undefined): string => {
    if (score == null) return 'bg-slate-700 text-slate-300'
    if (score >= 8) return 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
    if (score >= 5) return 'bg-amber-500/20 text-amber-300 border-amber-500/40'
    return 'bg-rose-500/20 text-rose-300 border-rose-500/40'
  }

  const pacingColor = (pct: number): string => {
    if (pct >= 90 && pct <= 110) return 'text-emerald-400'
    if (pct >= 70) return 'text-amber-400'
    return 'text-rose-400'
  }

  // =========================================================================
  // Render
  // =========================================================================

  return (
    <div className="min-h-screen bg-gradient-to-b from-slate-950 via-slate-900 to-slate-950 text-slate-100">
      {/* Header */}
      <header className="border-b border-cyan-500/20 bg-slate-950/80 backdrop-blur-sm sticky top-0 z-40">
        <div className="max-w-[1800px] mx-auto px-6 py-4 flex items-center justify-between">
          <div className="flex items-center gap-3 cursor-pointer" onClick={() => navigate('/home')}>
            <div className="w-10 h-10 bg-gradient-to-br from-cyan-500 to-blue-600 rounded-lg flex items-center justify-center font-bold">
              G
            </div>
            <div>
              <h1 className="text-xl font-bold">Google Ads Dashboard</h1>
              <p className="text-xs text-slate-400">Search, Display, YouTube & Performance Max</p>
            </div>
          </div>
          <ProfileButton />
        </div>
      </header>

      {/* Filter bar */}
      <div className="border-b border-slate-800 bg-slate-950/60">
        <div className="max-w-[1800px] mx-auto px-6 py-3 flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2">
            <label className="text-xs text-slate-400 uppercase tracking-wider">Account</label>
            <Select
              value={selectedCustomerId ?? 'all'}
              onValueChange={v => setSelectedCustomerId(v === 'all' ? null : v)}
            >
              <SelectTrigger className="w-48 bg-slate-900 border-slate-700">
                <SelectValue placeholder="All accounts" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All accounts</SelectItem>
                {accounts.map(a => (
                  <SelectItem key={a.customer_id} value={a.customer_id}>
                    {a.customer_id} ({a.campaign_count} camps)
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="flex items-center gap-2">
            <label className="text-xs text-slate-400 uppercase tracking-wider">Campaign</label>
            <Select
              value={selectedCampaignId ?? 'all'}
              onValueChange={v => setSelectedCampaignId(v === 'all' ? null : v)}
            >
              <SelectTrigger className="w-56 bg-slate-900 border-slate-700">
                <SelectValue placeholder="All campaigns" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All campaigns</SelectItem>
                {campaigns.map(c => (
                  <SelectItem key={c.campaign_id} value={c.campaign_id}>
                    {c.campaign_name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="flex items-center gap-2">
            <label className="text-xs text-slate-400 uppercase tracking-wider">Date</label>
            <Select
              value={isCustomDateRange ? 'custom' : String(dateRange)}
              onValueChange={handleDateRangeChange}
            >
              <SelectTrigger className="w-40 bg-slate-900 border-slate-700">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="7">Last 7 days</SelectItem>
                <SelectItem value="30">Last 30 days</SelectItem>
                <SelectItem value="90">Last 90 days</SelectItem>
                <SelectItem value="365">Last year</SelectItem>
                <SelectItem value="custom">Custom range</SelectItem>
              </SelectContent>
            </Select>
          </div>

          {isCustomDateRange && (
            <>
              <input
                type="date"
                value={customStartDate}
                onChange={e => setCustomStartDate(e.target.value)}
                className="bg-slate-900 border border-slate-700 rounded px-2 py-1 text-sm"
              />
              <span className="text-slate-500">to</span>
              <input
                type="date"
                value={customEndDate}
                onChange={e => setCustomEndDate(e.target.value)}
                className="bg-slate-900 border border-slate-700 rounded px-2 py-1 text-sm"
              />
            </>
          )}

          <div className="ml-auto flex items-center gap-2 text-xs">
            {ga4Connected ? (
              <div className="flex items-center gap-1 text-emerald-400">
                <CheckCircle2 className="w-4 h-4" /> GA4 connected
              </div>
            ) : (
              <div className="flex items-center gap-1 text-amber-400">
                <AlertCircle className="w-4 h-4" /> GA4 not connected
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Tab bar */}
      <div className="border-b border-slate-800 bg-slate-950/60">
        <div className="max-w-[1800px] mx-auto px-6 flex gap-1">
          {([
            { id: 'summary', label: 'Executive Summary', icon: BarChart3 },
            { id: 'campaigns', label: 'Campaigns & Ads', icon: Target },
            { id: 'keywords', label: 'Keywords & Search Terms', icon: Search },
            { id: 'ga4', label: 'Landing Pages (GA4)', icon: Globe },
            { id: 'conversions', label: 'Conversions', icon: CheckCircle2 },
          ] as const).map(t => {
            const Icon = t.icon
            const active = activeTab === t.id
            return (
              <button
                key={t.id}
                onClick={() => handleTabChange(t.id)}
                className={`px-4 py-3 text-sm font-medium flex items-center gap-2 border-b-2 transition-colors ${
                  active
                    ? 'border-cyan-400 text-cyan-300'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <Icon className="w-4 h-4" />
                {t.label}
              </button>
            )
          })}
        </div>
      </div>

      {/* Error banner */}
      {error && (
        <div className="max-w-[1800px] mx-auto px-6 py-3">
          <div className="bg-rose-500/10 border border-rose-500/30 rounded-lg p-3 flex items-center gap-2 text-sm text-rose-300">
            <AlertTriangle className="w-4 h-4" /> {error}
          </div>
        </div>
      )}

      {/* Body */}
      <main className="max-w-[1800px] mx-auto px-6 py-6">
        {activeTab === 'summary' && (
          <ExecutiveSummary
            kpis={kpis}
            timeSeries={timeSeries}
            funnel={funnel}
            impressionShare={impressionShare}
            optScore={optScore}
            topCampaigns={topCampaigns}
            sessionsVsClicks={sessionsVsClicks}
            ga4Connected={ga4Connected}
            KPICard={KPICard}
          />
        )}
        {activeTab === 'campaigns' && (
          <CampaignsTab
            campaigns={campaignsTable}
            adGroups={adGroups}
            ads={ads}
            problemAds={problemAds}
            adStrength={adStrength}
            pacingColor={pacingColor}
            onDrillCampaign={drillToCampaign}
            onDrillAdGroup={drillToAdGroup}
          />
        )}
        {activeTab === 'keywords' && (
          <KeywordsTab
            keywords={keywords}
            qualityScoreDist={qualityScoreDist}
            searchTerms={searchTerms}
            convertingTerms={convertingTerms}
            matchTypes={matchTypes}
            network={network}
            setNetwork={setNetwork}
            qualityScoreColor={qualityScoreColor}
          />
        )}
        {activeTab === 'ga4' && (
          <GA4Tab
            ga4Connected={ga4Connected}
            landingPages={landingPages}
            geo={ga4Geo}
            scrollDepth={scrollDepth}
            hourly={hourly}
            siteSearch={siteSearch}
          />
        )}
        {activeTab === 'conversions' && (
          <ConversionsTab
            actions={conversionActions}
            channelValue={channelValue}
            lostBudget={lostBudget}
          />
        )}
        {isLoading && (
          <div className="mt-6 text-center text-sm text-slate-400">Loading…</div>
        )}
      </main>
    </div>
  )
}

// =============================================================================
// Executive Summary
// =============================================================================

interface ExecProps {
  kpis: GoogleAdsKPIs | null
  timeSeries: TimeSeriesPoint[]
  funnel: FunnelStage[]
  impressionShare: ImpressionShareGauge | null
  optScore: { optimization_score: number; campaign_count: number } | null
  topCampaigns: CampaignRow[]
  sessionsVsClicks: { date: string; google_ads_clicks: number; ga4_sessions: number; match_rate: number }[]
  ga4Connected: boolean
  KPICard: React.ComponentType<any>
}

const ExecutiveSummary = ({
  kpis,
  timeSeries,
  funnel,
  impressionShare,
  optScore,
  topCampaigns,
  sessionsVsClicks,
  ga4Connected,
  KPICard,
}: ExecProps) => {
  // 7-day moving average overlay
  const trendWithMA = useMemo(() => {
    const win = 7
    return timeSeries.map((p, i) => {
      const slice = timeSeries.slice(Math.max(0, i - win + 1), i + 1)
      const maSpend = slice.reduce((s, x) => s + x.spend, 0) / slice.length
      const maConv = slice.reduce((s, x) => s + x.conversions, 0) / slice.length
      return { ...p, maSpend, maConv }
    })
  }, [timeSeries])

  if (!kpis) return <div className="text-slate-400 text-sm">Loading summary…</div>

  return (
    <div className="space-y-6">
      {/* KPI grid */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <KPICard label="Spend" value={kpis.spend.value} delta={kpis.spend.delta} icon={DollarSign} format="currency" />
        <KPICard label="Clicks" value={kpis.clicks.value} delta={kpis.clicks.delta} icon={MousePointerClick} />
        <KPICard label="Impressions" value={kpis.impressions.value} delta={kpis.impressions.delta} icon={Eye} />
        <KPICard label="CTR" value={kpis.ctr.value} delta={kpis.ctr.delta} icon={Activity} format="percent" />
        <KPICard label="CPC" value={kpis.cpc.value} delta={kpis.cpc.delta} icon={DollarSign} format="currency" />
        <KPICard label="Conversions" value={kpis.conversions.value} delta={kpis.conversions.delta} icon={CheckCircle2} />
        <KPICard label="Cost / Conv" value={kpis.cost_per_conversion.value} delta={kpis.cost_per_conversion.delta} icon={DollarSign} format="currency" />
        <KPICard label="ROAS" value={kpis.roas.value} delta={kpis.roas.delta} icon={TrendingUp} format="x" />
      </div>

      {/* Trend + Funnel */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
          <h3 className="text-sm font-semibold text-slate-200 mb-3">Spend & Conversions (with 7-day MA)</h3>
          <ResponsiveContainer width="100%" height={280}>
            <LineChart data={trendWithMA}>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
              <XAxis dataKey="date" stroke="#94a3b8" fontSize={11} />
              <YAxis yAxisId="left" stroke="#06b6d4" fontSize={11} />
              <YAxis yAxisId="right" orientation="right" stroke="#10b981" fontSize={11} />
              <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155' }} />
              <Line yAxisId="left" type="monotone" dataKey="spend" stroke="#06b6d4" name="Spend" strokeWidth={2} dot={false} />
              <Line yAxisId="left" type="monotone" dataKey="maSpend" stroke="#0e7490" name="Spend MA7" strokeWidth={1} strokeDasharray="5 5" dot={false} />
              <Line yAxisId="right" type="monotone" dataKey="conversions" stroke="#10b981" name="Conversions" strokeWidth={2} dot={false} />
              <Line yAxisId="right" type="monotone" dataKey="maConv" stroke="#047857" name="Conv MA7" strokeWidth={1} strokeDasharray="5 5" dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>

        <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
          <h3 className="text-sm font-semibold text-slate-200 mb-3">Conversion Funnel</h3>
          <div className="space-y-3">
            {funnel.map((s, i) => {
              const pct = funnel[0]?.count ? (s.count / funnel[0].count) * 100 : 0
              return (
                <div key={s.stage}>
                  <div className="flex items-center justify-between text-xs mb-1">
                    <span className="text-slate-300">{s.stage}</span>
                    <span className="text-slate-400">
                      {formatNumber(Math.round(s.count))}
                      {i > 0 && <span className="ml-2 text-cyan-400">{s.conversion_rate.toFixed(1)}%</span>}
                    </span>
                  </div>
                  <div className="h-8 bg-slate-800 rounded overflow-hidden">
                    <div
                      className="h-full bg-gradient-to-r from-cyan-500 to-blue-500"
                      style={{ width: `${Math.max(2, pct)}%` }}
                    />
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      </div>

      {/* Impression share + opt score */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
          <h3 className="text-sm font-semibold text-slate-200 mb-3 flex items-center gap-2">
            <Gauge className="w-4 h-4 text-cyan-400" /> Impression Share
          </h3>
          {impressionShare ? (
            <div className="space-y-2">
              <GaugeRow label="Search IS" value={impressionShare.search_impression_share} color="#06b6d4" />
              <GaugeRow label="Top IS" value={impressionShare.search_top_impression_share} color="#3b82f6" />
              <GaugeRow label="Abs. Top IS" value={impressionShare.search_absolute_top_impression_share} color="#8b5cf6" />
              <div className="pt-2 border-t border-slate-800 text-xs text-slate-400">
                Est. lost: {(impressionShare.lost_is_budget_estimate + impressionShare.lost_is_rank_estimate).toFixed(1)}%
                <span className="ml-1 text-slate-500">(budget + rank)</span>
              </div>
            </div>
          ) : (
            <div className="text-slate-500 text-xs">No data</div>
          )}
        </div>

        <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
          <h3 className="text-sm font-semibold text-slate-200 mb-3">Portfolio Optimization Score</h3>
          {optScore ? (
            <div>
              <div className="text-4xl font-bold text-cyan-300">{optScore.optimization_score.toFixed(0)}%</div>
              <div className="text-xs text-slate-400 mt-1">
                Spend-weighted across {optScore.campaign_count} campaigns
              </div>
              <div className="mt-3 h-2 bg-slate-800 rounded overflow-hidden">
                <div
                  className="h-full bg-gradient-to-r from-amber-500 via-cyan-500 to-emerald-500"
                  style={{ width: `${optScore.optimization_score}%` }}
                />
              </div>
            </div>
          ) : (
            <div className="text-slate-500 text-xs">No data</div>
          )}
        </div>

        {ga4Connected ? (
          <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
            <h3 className="text-sm font-semibold text-slate-200 mb-3">GA4 Sessions vs Clicks</h3>
            {sessionsVsClicks.length ? (
              <ResponsiveContainer width="100%" height={140}>
                <LineChart data={sessionsVsClicks}>
                  <XAxis dataKey="date" stroke="#94a3b8" fontSize={10} hide />
                  <YAxis stroke="#94a3b8" fontSize={10} />
                  <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155' }} />
                  <Line type="monotone" dataKey="google_ads_clicks" stroke="#06b6d4" name="Clicks" dot={false} />
                  <Line type="monotone" dataKey="ga4_sessions" stroke="#10b981" name="Sessions" dot={false} />
                </LineChart>
              </ResponsiveContainer>
            ) : (
              <div className="text-slate-500 text-xs">No GA4 data for range</div>
            )}
            <div className="text-xs text-slate-400 mt-2">
              Avg match rate:{' '}
              {sessionsVsClicks.length
                ? (
                    sessionsVsClicks.reduce((s, r) => s + r.match_rate, 0) / sessionsVsClicks.length
                  ).toFixed(0) + '%'
                : '—'}
            </div>
          </div>
        ) : (
          <div className="bg-amber-500/10 border border-amber-500/30 rounded-lg p-4 flex flex-col justify-center">
            <AlertCircle className="w-6 h-6 text-amber-400 mb-2" />
            <div className="text-sm font-medium text-amber-200">GA4 not connected</div>
            <div className="text-xs text-slate-400 mt-1">
              Connect GA4 in Settings → Connections to see sessions, bounce rate, and landing-page insights.
            </div>
          </div>
        )}
      </div>

      {/* Top campaigns */}
      <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-semibold text-slate-200">Top 5 Campaigns</h3>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => googleAdsDashboardApi.exportCampaignsToCSV(topCampaigns, 'top_campaigns')}
          >
            <Download className="w-3 h-3 mr-1" /> CSV
          </Button>
        </div>
        <CampaignTable rows={topCampaigns} compact />
      </div>
    </div>
  )
}

const GaugeRow = ({ label, value, color }: { label: string; value: number; color: string }) => (
  <div>
    <div className="flex items-center justify-between text-xs mb-1">
      <span className="text-slate-300">{label}</span>
      <span className="text-slate-100 font-medium">{value.toFixed(1)}%</span>
    </div>
    <div className="h-1.5 bg-slate-800 rounded overflow-hidden">
      <div className="h-full" style={{ width: `${Math.min(100, value)}%`, backgroundColor: color }} />
    </div>
  </div>
)

// =============================================================================
// Campaigns tab
// =============================================================================

const CampaignsTab = ({
  campaigns,
  adGroups,
  ads,
  problemAds,
  adStrength,
  pacingColor,
  onDrillCampaign,
  onDrillAdGroup,
}: {
  campaigns: CampaignRow[]
  adGroups: AdGroupRow[]
  ads: AdRow[]
  problemAds: AdRow[]
  adStrength: AdStrengthBucket[]
  pacingColor: (pct: number) => string
  onDrillCampaign: (campaignId: string) => void
  onDrillAdGroup: (campaignId: string, adGroupId: string) => void
}) => {
  const [expanded, setExpanded] = useState<string | null>(null)

  return (
    <div className="space-y-6">
      <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-semibold text-slate-200">Campaigns</h3>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => googleAdsDashboardApi.exportCampaignsToCSV(campaigns)}
          >
            <Download className="w-3 h-3 mr-1" /> CSV
          </Button>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-xs text-slate-400 border-b border-slate-800">
              <tr>
                <th className="text-left py-2 px-2">Campaign</th>
                <th className="text-left py-2 px-2">Channel</th>
                <th className="text-left py-2 px-2">Bidding</th>
                <th className="text-right py-2 px-2">Budget</th>
                <th className="text-right py-2 px-2">Spend</th>
                <th className="text-right py-2 px-2">Pacing</th>
                <th className="text-right py-2 px-2">Clicks</th>
                <th className="text-right py-2 px-2">Conv</th>
                <th className="text-right py-2 px-2">Cost/Conv</th>
                <th className="text-right py-2 px-2">ROAS</th>
                <th className="text-right py-2 px-2">Opt Score</th>
              </tr>
            </thead>
            <tbody>
              {campaigns.map(c => {
                const isExpanded = expanded === c.campaign_id
                const rows = adGroups.filter(ag => ag.campaign_id === c.campaign_id)
                return (
                  <CampaignRowGroup
                    key={c.campaign_id}
                    campaign={c}
                    isExpanded={isExpanded}
                    adGroupRows={rows}
                    onToggle={() => setExpanded(isExpanded ? null : c.campaign_id)}
                    onDrillCampaign={onDrillCampaign}
                    onDrillAdGroup={onDrillAdGroup}
                    pacingColor={pacingColor}
                  />
                )
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Ad Strength + Problem Ads + Top ads */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
          <h3 className="text-sm font-semibold text-slate-200 mb-3">Ad Strength Distribution</h3>
          {adStrength.length ? (
            <ResponsiveContainer width="100%" height={220}>
              <BarChart data={adStrength}>
                <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
                <XAxis dataKey="ad_strength" stroke="#94a3b8" fontSize={10} />
                <YAxis stroke="#94a3b8" fontSize={10} />
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155' }} />
                <Bar dataKey="ad_count" fill="#06b6d4" />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <div className="text-slate-500 text-xs">No data</div>
          )}
        </div>

        <div className="bg-slate-900/60 border border-rose-500/20 rounded-lg p-4">
          <h3 className="text-sm font-semibold text-slate-200 mb-3 flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-rose-400" /> Problem Ads ({problemAds.length})
          </h3>
          <div className="space-y-2 max-h-56 overflow-y-auto">
            {problemAds.slice(0, 10).map(a => (
              <div key={a.ad_id} className="text-xs border-b border-slate-800/50 pb-2">
                <div className="text-slate-200">{a.headline || a.ad_id}</div>
                <div className="text-slate-500">
                  {a.campaign_name} · {formatCurrency(a.spend)} spent · 0 conv
                </div>
              </div>
            ))}
            {!problemAds.length && <div className="text-slate-500 text-xs">None in range ✓</div>}
          </div>
        </div>

        <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
          <h3 className="text-sm font-semibold text-slate-200 mb-3">Top Ads by Conversions</h3>
          <div className="space-y-2 max-h-56 overflow-y-auto">
            {[...ads]
              .sort((a, b) => b.conversions - a.conversions)
              .slice(0, 10)
              .map(a => (
                <div key={a.ad_id} className="text-xs border-b border-slate-800/50 pb-2">
                  <div className="text-slate-200">{a.headline || a.ad_id}</div>
                  <div className="text-slate-500">
                    {a.conversions.toFixed(1)} conv · {formatCurrency(a.spend)}
                  </div>
                </div>
              ))}
          </div>
        </div>
      </div>
    </div>
  )
}

const CampaignRowGroup = ({
  campaign: c,
  isExpanded,
  adGroupRows,
  onToggle,
  onDrillCampaign,
  onDrillAdGroup,
  pacingColor,
}: {
  campaign: CampaignRow
  isExpanded: boolean
  adGroupRows: AdGroupRow[]
  onToggle: () => void
  onDrillCampaign: (campaignId: string) => void
  onDrillAdGroup: (campaignId: string, adGroupId: string) => void
  pacingColor: (pct: number) => string
}) => {
  return (
    <>
      <tr
        onClick={onToggle}
        className="border-b border-slate-800/50 hover:bg-slate-800/30 cursor-pointer"
      >
        <td className="py-2 px-2">
          <button
            type="button"
            onClick={e => {
              e.stopPropagation()
              onDrillCampaign(c.campaign_id)
            }}
            className="text-left text-cyan-300 hover:text-cyan-200 hover:underline text-xs"
          >
            {c.campaign_name}
          </button>
          <div className="text-slate-500 text-[10px]">{c.status}</div>
        </td>
        <td className="py-2 px-2 text-slate-400 text-xs">{c.channel_type || '—'}</td>
        <td className="py-2 px-2 text-slate-400 text-xs">{c.bidding_strategy || '—'}</td>
        <td className="py-2 px-2 text-right text-slate-300">
          {c.is_shared_budget ? (
            <span className="text-amber-400 text-xs" title="Shared budget (pacing unavailable)">
              shared
            </span>
          ) : (
            formatCurrency(c.budget_amount)
          )}
        </td>
        <td className="py-2 px-2 text-right text-slate-200">{formatCurrency(c.spend)}</td>
        <td
          className={`py-2 px-2 text-right ${
            c.is_shared_budget ? 'text-slate-500' : pacingColor(c.pacing_pct)
          }`}
        >
          {c.is_shared_budget ? '—' : `${c.pacing_pct.toFixed(0)}%`}
        </td>
        <td className="py-2 px-2 text-right text-slate-200">{formatNumber(c.clicks)}</td>
        <td className="py-2 px-2 text-right text-slate-200">{c.conversions.toFixed(1)}</td>
        <td className="py-2 px-2 text-right text-slate-200">
          {c.conversions ? formatCurrency(c.cost_per_conversion) : '—'}
        </td>
        <td className="py-2 px-2 text-right text-slate-200">
          {c.roas ? `${c.roas.toFixed(2)}x` : '—'}
        </td>
        <td className="py-2 px-2 text-right">
          {c.optimization_score !== null ? (
            <span className="text-cyan-300 text-xs">{(c.optimization_score * 100).toFixed(0)}%</span>
          ) : (
            '—'
          )}
        </td>
      </tr>
      {isExpanded &&
        adGroupRows.map(ag => (
          <tr
            key={ag.ad_group_id}
            onClick={() => onDrillAdGroup(c.campaign_id, ag.ad_group_id)}
            className="bg-slate-950/40 border-b border-slate-800/30 text-xs hover:bg-slate-900/60 cursor-pointer transition-colors"
          >
            <td className="py-1.5 px-2 pl-6 text-cyan-300/80 hover:text-cyan-200">↳ {ag.ad_group_name}</td>
            <td className="py-1.5 px-2" colSpan={3}>
              <span className="text-slate-500">ad group</span>
            </td>
            <td className="py-1.5 px-2 text-right text-slate-400">{formatCurrency(ag.spend)}</td>
            <td className="py-1.5 px-2" />
            <td className="py-1.5 px-2 text-right text-slate-400">{formatNumber(ag.clicks)}</td>
            <td className="py-1.5 px-2 text-right text-slate-400">{ag.conversions.toFixed(1)}</td>
            <td className="py-1.5 px-2 text-right text-slate-400">
              {ag.conversions ? formatCurrency(ag.cost_per_conversion) : '—'}
            </td>
            <td colSpan={2} />
          </tr>
        ))}
    </>
  )
}

const CampaignTable = ({ rows, compact = false }: { rows: CampaignRow[]; compact?: boolean }) => (
  <div className="overflow-x-auto">
    <table className="w-full text-sm">
      <thead className="text-xs text-slate-400 border-b border-slate-800">
        <tr>
          <th className="text-left py-2 px-2">Campaign</th>
          <th className="text-right py-2 px-2">Spend</th>
          <th className="text-right py-2 px-2">Conv</th>
          <th className="text-right py-2 px-2">Cost/Conv</th>
          {!compact && <th className="text-right py-2 px-2">ROAS</th>}
        </tr>
      </thead>
      <tbody>
        {rows.map(r => (
          <tr key={r.campaign_id} className="border-b border-slate-800/50 hover:bg-slate-800/30">
            <td className="py-2 px-2 text-slate-200">{r.campaign_name}</td>
            <td className="py-2 px-2 text-right">{formatCurrency(r.spend)}</td>
            <td className="py-2 px-2 text-right">{r.conversions.toFixed(1)}</td>
            <td className="py-2 px-2 text-right">
              {r.conversions ? formatCurrency(r.cost_per_conversion) : '—'}
            </td>
            {!compact && (
              <td className="py-2 px-2 text-right">{r.roas ? `${r.roas.toFixed(2)}x` : '—'}</td>
            )}
          </tr>
        ))}
      </tbody>
    </table>
  </div>
)

// =============================================================================
// Keywords tab
// =============================================================================

const KeywordsTab = ({
  keywords,
  qualityScoreDist,
  searchTerms,
  convertingTerms,
  matchTypes,
  network,
  setNetwork,
  qualityScoreColor,
}: {
  keywords: KeywordRow[]
  qualityScoreDist: QualityScoreBucket[]
  searchTerms: SearchTermRow[]
  convertingTerms: SearchTermRow[]
  matchTypes: MatchTypeRow[]
  network: 'SEARCH' | 'SEARCH_PARTNERS' | 'ALL'
  setNetwork: (n: 'SEARCH' | 'SEARCH_PARTNERS' | 'ALL') => void
  qualityScoreColor: (s: number | null | undefined) => string
}) => {
  const wastedOnly = useMemo(() => searchTerms.filter(s => s.is_wasted), [searchTerms])
  const totalWasted = useMemo(() => wastedOnly.reduce((s, t) => s + t.cost, 0), [wastedOnly])

  return (
    <div className="space-y-6">
      {/* HERO: Top converting search terms */}
      <div className="bg-gradient-to-br from-cyan-950/40 to-slate-900/60 border border-cyan-500/40 rounded-lg p-4">
        <div className="flex items-center justify-between mb-3">
          <div>
            <h3 className="text-base font-semibold text-cyan-200">Search Terms That Convert</h3>
            <p className="text-xs text-slate-400">User queries that drove actual Google Ads conversions</p>
          </div>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => googleAdsDashboardApi.exportSearchTermsToCSV(convertingTerms, 'converting_search_terms')}
          >
            <Download className="w-3 h-3 mr-1" /> CSV
          </Button>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-xs text-slate-400 border-b border-slate-800">
              <tr>
                <th className="text-left py-2 px-2">Search Term</th>
                <th className="text-left py-2 px-2">Matched Keyword</th>
                <th className="text-left py-2 px-2">Campaign</th>
                <th className="text-right py-2 px-2">Clicks</th>
                <th className="text-right py-2 px-2">Cost</th>
                <th className="text-right py-2 px-2">Conv</th>
                <th className="text-right py-2 px-2">Cost/Conv</th>
              </tr>
            </thead>
            <tbody>
              {convertingTerms.slice(0, 25).map((t, i) => (
                <tr key={i} className="border-b border-slate-800/50">
                  <td className="py-2 px-2 text-cyan-200 font-medium">{t.search_term}</td>
                  <td className="py-2 px-2 text-slate-400 text-xs">{t.matched_keyword || '—'}</td>
                  <td className="py-2 px-2 text-slate-400 text-xs">{t.campaign_name || '—'}</td>
                  <td className="py-2 px-2 text-right">{formatNumber(t.clicks)}</td>
                  <td className="py-2 px-2 text-right">{formatCurrency(t.cost)}</td>
                  <td className="py-2 px-2 text-right text-emerald-300 font-medium">{t.conversions.toFixed(1)}</td>
                  <td className="py-2 px-2 text-right">{formatCurrency(t.cost_per_conversion)}</td>
                </tr>
              ))}
              {!convertingTerms.length && (
                <tr>
                  <td colSpan={7} className="py-4 text-center text-slate-500 text-xs">
                    No converting search terms in range
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Wasted spend */}
      <div className="bg-slate-900/60 border border-rose-500/30 rounded-lg p-4">
        <div className="flex items-center justify-between mb-3">
          <div>
            <h3 className="text-sm font-semibold text-rose-200 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4" /> Wasted Spend: {formatCurrency(totalWasted)}
            </h3>
            <p className="text-xs text-slate-400">Search terms with spend and zero conversions</p>
          </div>
          <div className="flex items-center gap-2">
            <label className="text-xs text-slate-400">Network</label>
            <Select value={network} onValueChange={v => setNetwork(v as 'SEARCH' | 'SEARCH_PARTNERS' | 'ALL')}>
              <SelectTrigger className="w-40 bg-slate-900 border-slate-700 text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="SEARCH">Search only</SelectItem>
                <SelectItem value="SEARCH_PARTNERS">Search partners</SelectItem>
                <SelectItem value="ALL">All networks</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>
        <div className="overflow-x-auto max-h-80">
          <table className="w-full text-sm">
            <thead className="text-xs text-slate-400 border-b border-slate-800 sticky top-0 bg-slate-900">
              <tr>
                <th className="text-left py-2 px-2">Search Term</th>
                <th className="text-left py-2 px-2">Campaign</th>
                <th className="text-right py-2 px-2">Impressions</th>
                <th className="text-right py-2 px-2">Clicks</th>
                <th className="text-right py-2 px-2">Wasted Cost</th>
              </tr>
            </thead>
            <tbody>
              {wastedOnly.slice(0, 50).map((t, i) => (
                <tr key={i} className="border-b border-slate-800/50">
                  <td className="py-2 px-2 text-rose-200">{t.search_term}</td>
                  <td className="py-2 px-2 text-slate-400 text-xs">{t.campaign_name || '—'}</td>
                  <td className="py-2 px-2 text-right">{formatNumber(t.impressions)}</td>
                  <td className="py-2 px-2 text-right">{formatNumber(t.clicks)}</td>
                  <td className="py-2 px-2 text-right text-rose-300">{formatCurrency(t.cost)}</td>
                </tr>
              ))}
              {!wastedOnly.length && (
                <tr>
                  <td colSpan={5} className="py-4 text-center text-slate-500 text-xs">
                    No wasted spend detected ✓
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Keywords + QS distribution + match types */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-semibold text-slate-200">Keywords</h3>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => googleAdsDashboardApi.exportKeywordsToCSV(keywords)}
            >
              <Download className="w-3 h-3 mr-1" /> CSV
            </Button>
          </div>
          <div className="overflow-x-auto max-h-96">
            <table className="w-full text-sm">
              <thead className="text-xs text-slate-400 border-b border-slate-800 sticky top-0 bg-slate-900">
                <tr>
                  <th className="text-left py-2 px-2">Keyword</th>
                  <th className="text-left py-2 px-2">Match</th>
                  <th className="text-center py-2 px-2">QS</th>
                  <th className="text-right py-2 px-2">Clicks</th>
                  <th className="text-right py-2 px-2">Cost</th>
                  <th className="text-right py-2 px-2">CPC</th>
                  <th className="text-right py-2 px-2">Conv</th>
                  <th className="text-right py-2 px-2">Cost/Conv</th>
                </tr>
              </thead>
              <tbody>
                {keywords.map((k, i) => (
                  <tr key={i} className="border-b border-slate-800/50">
                    <td className="py-2 px-2 text-slate-200">{k.keyword_text}</td>
                    <td className="py-2 px-2 text-slate-400 text-xs">{k.match_type}</td>
                    <td className="py-2 px-2 text-center">
                      {k.quality_score !== null ? (
                        <span className={`px-2 py-0.5 rounded text-xs border ${qualityScoreColor(k.quality_score)}`}>
                          {k.quality_score}
                        </span>
                      ) : (
                        <span className="text-slate-600">—</span>
                      )}
                    </td>
                    <td className="py-2 px-2 text-right">{formatNumber(k.clicks)}</td>
                    <td className="py-2 px-2 text-right">{formatCurrency(k.cost)}</td>
                    <td className="py-2 px-2 text-right">{formatCurrency(k.cpc)}</td>
                    <td className="py-2 px-2 text-right">{k.conversions.toFixed(1)}</td>
                    <td className="py-2 px-2 text-right">
                      {k.conversions ? formatCurrency(k.cost_per_conversion) : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="space-y-4">
          <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
            <h3 className="text-sm font-semibold text-slate-200 mb-3">Quality Score Distribution</h3>
            {qualityScoreDist.length ? (
              <ResponsiveContainer width="100%" height={180}>
                <BarChart data={qualityScoreDist}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
                  <XAxis dataKey="quality_score" stroke="#94a3b8" fontSize={10} />
                  <YAxis stroke="#94a3b8" fontSize={10} />
                  <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155' }} />
                  <Bar dataKey="keyword_count">
                    {qualityScoreDist.map((b, i) => {
                      const color = b.quality_score >= 8 ? '#10b981' : b.quality_score >= 5 ? '#f59e0b' : '#ef4444'
                      return <Cell key={i} fill={color} />
                    })}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="text-slate-500 text-xs">No QS data</div>
            )}
          </div>

          <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
            <h3 className="text-sm font-semibold text-slate-200 mb-3">Match Type Performance</h3>
            <div className="space-y-2">
              {matchTypes.map(m => (
                <div key={m.match_type} className="text-xs">
                  <div className="flex items-center justify-between mb-0.5">
                    <span className="text-slate-300">{m.match_type}</span>
                    <span className="text-slate-400">
                      {formatCurrency(m.spend)} · {m.conversions.toFixed(0)} conv
                    </span>
                  </div>
                  <div className="h-1 bg-slate-800 rounded">
                    <div
                      className="h-full bg-cyan-500 rounded"
                      style={{ width: `${Math.min(100, (m.spend / Math.max(...matchTypes.map(x => x.spend), 1)) * 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

// =============================================================================
// GA4 tab
// =============================================================================

const GA4Tab = ({
  ga4Connected,
  landingPages,
  geo,
  scrollDepth,
  hourly,
  siteSearch,
}: {
  ga4Connected: boolean
  landingPages: LandingPageRow[]
  geo: GA4GeoRow[]
  scrollDepth: ScrollDepthRow[]
  hourly: HourlyRow[]
  siteSearch: SiteSearchRow[]
}) => {
  if (!ga4Connected) {
    return (
      <div className="bg-amber-500/10 border border-amber-500/30 rounded-lg p-8 text-center">
        <Globe className="w-12 h-12 text-amber-400 mx-auto mb-3" />
        <h3 className="text-lg font-semibold text-amber-200 mb-2">Connect GA4 for Landing Page Insights</h3>
        <p className="text-sm text-slate-400 max-w-md mx-auto">
          GA4 integration unlocks landing page performance, scroll depth, session duration, hour-of-day patterns,
          on-site search, and geographic session distribution.
        </p>
        <Button className="mt-4" onClick={() => (window.location.href = '/saas/settings?tab=connections')}>
          Connect GA4
        </Button>
      </div>
    )
  }

  // Map GA4 region names to USMapChart StatePerformance shape.
  // USMapChart colors by `metric` — we overload `leads` to carry sessions
  // so the same component visualizes our GA4 session distribution.
  const geoForMap = useMemo(
    () =>
      geo.map(g => ({
        state_code: (g.state || '').slice(0, 2).toUpperCase(),
        state_name: g.state || '',
        leads: g.sessions,
        spend: 0,
        cpl: 0,
        impressions: 0,
        percentage: 0,
      })),
    [geo]
  )

  return (
    <div className="space-y-6">
      {/* Landing pages */}
      <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
        <h3 className="text-sm font-semibold text-slate-200 mb-3">Landing Page Performance (Paid Search)</h3>
        <div className="overflow-x-auto max-h-96">
          <table className="w-full text-sm">
            <thead className="text-xs text-slate-400 border-b border-slate-800 sticky top-0 bg-slate-900">
              <tr>
                <th className="text-left py-2 px-2">Landing Page</th>
                <th className="text-right py-2 px-2">Sessions</th>
                <th className="text-right py-2 px-2">Users</th>
                <th className="text-right py-2 px-2">Engaged</th>
                <th className="text-right py-2 px-2">Bounce Rate</th>
                <th className="text-right py-2 px-2">Avg Duration</th>
                <th className="text-right py-2 px-2">Conversions</th>
              </tr>
            </thead>
            <tbody>
              {landingPages.map((lp, i) => (
                <tr key={i} className="border-b border-slate-800/50">
                  <td className="py-2 px-2 text-slate-200 text-xs max-w-md truncate">{lp.landing_page}</td>
                  <td className="py-2 px-2 text-right">{formatNumber(lp.sessions)}</td>
                  <td className="py-2 px-2 text-right">{formatNumber(lp.active_users)}</td>
                  <td className="py-2 px-2 text-right">{formatNumber(lp.engaged_sessions)}</td>
                  <td className="py-2 px-2 text-right">{(lp.bounce_rate * 100).toFixed(1)}%</td>
                  <td className="py-2 px-2 text-right">{lp.avg_session_duration.toFixed(0)}s</td>
                  <td className="py-2 px-2 text-right text-emerald-300">{lp.conversions.toFixed(1)}</td>
                </tr>
              ))}
              {!landingPages.length && (
                <tr>
                  <td colSpan={7} className="py-4 text-center text-slate-500 text-xs">
                    No landing page data for range
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Geo map */}
        <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
          <h3 className="text-sm font-semibold text-slate-200 mb-3">Sessions by State</h3>
          {geoForMap.length ? (
            <USMapChart data={geoForMap} metric="leads" />
          ) : (
            <div className="text-slate-500 text-xs">No geo data</div>
          )}
        </div>

        {/* Hour-of-day */}
        <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
          <h3 className="text-sm font-semibold text-slate-200 mb-3">Sessions by Hour of Day</h3>
          {hourly.length ? (
            <ResponsiveContainer width="100%" height={260}>
              <BarChart data={hourly}>
                <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
                <XAxis dataKey="hour" stroke="#94a3b8" fontSize={10} />
                <YAxis stroke="#94a3b8" fontSize={10} />
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155' }} />
                <Bar dataKey="sessions" fill="#06b6d4" />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <div className="text-slate-500 text-xs">No hourly data</div>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Scroll depth */}
        <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
          <h3 className="text-sm font-semibold text-slate-200 mb-3">Scroll Depth (Top Pages)</h3>
          <div className="overflow-y-auto max-h-64 space-y-1 text-xs">
            {scrollDepth.slice(0, 20).map((s, i) => (
              <div key={i} className="flex items-center justify-between border-b border-slate-800/50 py-1">
                <span className="text-slate-300 truncate max-w-sm">{s.page_path}</span>
                <span className="text-slate-400">
                  {s.percent_scrolled}% · {formatNumber(s.event_count)}
                </span>
              </div>
            ))}
            {!scrollDepth.length && <div className="text-slate-500">No data</div>}
          </div>
        </div>

        {/* Site search */}
        <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
          <h3 className="text-sm font-semibold text-slate-200 mb-3">On-Site Search Terms</h3>
          <div className="overflow-y-auto max-h-64 space-y-1 text-xs">
            {siteSearch.slice(0, 20).map((s, i) => (
              <div key={i} className="flex items-center justify-between border-b border-slate-800/50 py-1">
                <span className="text-slate-300">{s.search_term}</span>
                <span className="text-slate-400">
                  {formatNumber(s.event_count)} · {formatNumber(s.users)} users
                </span>
              </div>
            ))}
            {!siteSearch.length && <div className="text-slate-500">No data</div>}
          </div>
        </div>
      </div>
    </div>
  )
}

// =============================================================================
// Conversions tab
// =============================================================================

const ConversionsTab = ({
  actions,
  channelValue,
  lostBudget,
}: {
  actions: ConversionActionRow[]
  channelValue: ChannelValueRow[]
  lostBudget: LostBudgetRow[]
}) => {
  const primary = actions.filter(a => a.primary_for_goal)
  const secondary = actions.filter(a => !a.primary_for_goal)
  const pieData = channelValue.map(c => ({ name: c.channel_type, value: c.conversion_value }))

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
          <h3 className="text-sm font-semibold text-slate-200 mb-3">Primary Conversion Actions</h3>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-xs text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="text-left py-2 px-2">Name</th>
                  <th className="text-left py-2 px-2">Category</th>
                  <th className="text-right py-2 px-2">Count</th>
                  <th className="text-right py-2 px-2">Value</th>
                </tr>
              </thead>
              <tbody>
                {primary.map(a => (
                  <tr key={a.conversion_action_id} className="border-b border-slate-800/50">
                    <td className="py-2 px-2 text-slate-200">{a.conversion_action_name}</td>
                    <td className="py-2 px-2 text-slate-400 text-xs">{a.category || '—'}</td>
                    <td className="py-2 px-2 text-right text-emerald-300">
                      {a.all_conversions.toFixed(1)}
                    </td>
                    <td className="py-2 px-2 text-right">{formatCurrency(a.all_conversions_value)}</td>
                  </tr>
                ))}
                {!primary.length && (
                  <tr>
                    <td colSpan={4} className="py-4 text-center text-slate-500 text-xs">
                      No primary conversion actions configured
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
          <h3 className="text-sm font-semibold text-slate-200 mb-3">Secondary Actions</h3>
          <div className="overflow-y-auto max-h-64 space-y-1 text-xs">
            {secondary.map(a => (
              <div key={a.conversion_action_id} className="flex items-center justify-between border-b border-slate-800/50 py-1">
                <span className="text-slate-300">{a.conversion_action_name}</span>
                <span className="text-slate-400">{a.all_conversions.toFixed(1)}</span>
              </div>
            ))}
            {!secondary.length && <div className="text-slate-500">None</div>}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
          <h3 className="text-sm font-semibold text-slate-200 mb-3">ROAS by Channel Type</h3>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-xs text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="text-left py-2 px-2">Channel</th>
                  <th className="text-right py-2 px-2">Spend</th>
                  <th className="text-right py-2 px-2">Conv</th>
                  <th className="text-right py-2 px-2">Revenue</th>
                  <th className="text-right py-2 px-2">ROAS</th>
                </tr>
              </thead>
              <tbody>
                {channelValue.map(c => (
                  <tr key={c.channel_type} className="border-b border-slate-800/50">
                    <td className="py-2 px-2 text-slate-200">{c.channel_type}</td>
                    <td className="py-2 px-2 text-right">{formatCurrency(c.spend)}</td>
                    <td className="py-2 px-2 text-right">{c.conversions.toFixed(1)}</td>
                    <td className="py-2 px-2 text-right">{formatCurrency(c.conversion_value)}</td>
                    <td className="py-2 px-2 text-right text-cyan-300">{c.roas.toFixed(2)}x</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-4">
          <h3 className="text-sm font-semibold text-slate-200 mb-3">Revenue Share by Channel</h3>
          {pieData.length ? (
            <ResponsiveContainer width="100%" height={240}>
              <PieChart>
                <Pie data={pieData} dataKey="value" nameKey="name" cx="50%" cy="50%" outerRadius={80} label>
                  {pieData.map((_, i) => (
                    <Cell key={i} fill={COLORS[i % COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155' }} />
              </PieChart>
            </ResponsiveContainer>
          ) : (
            <div className="text-slate-500 text-xs">No channel data</div>
          )}
        </div>
      </div>

      {/* Lost budget estimator */}
      <div className="bg-slate-900/60 border border-amber-500/30 rounded-lg p-4">
        <h3 className="text-sm font-semibold text-amber-200 mb-3 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4" /> Estimated Revenue Lost to Budget Constraints
        </h3>
        <p className="text-xs text-slate-400 mb-3">
          (1 − Impression Share) × CVR × avg conversion value × impressions — top campaigns first.
        </p>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-xs text-slate-400 border-b border-slate-800">
              <tr>
                <th className="text-left py-2 px-2">Campaign</th>
                <th className="text-right py-2 px-2">Current Rev</th>
                <th className="text-right py-2 px-2">Avg IS</th>
                <th className="text-right py-2 px-2">Lost Clicks</th>
                <th className="text-right py-2 px-2">Lost Conv</th>
                <th className="text-right py-2 px-2">Lost Revenue</th>
              </tr>
            </thead>
            <tbody>
              {lostBudget.slice(0, 20).map(r => (
                <tr key={r.campaign_id} className="border-b border-slate-800/50">
                  <td className="py-2 px-2 text-slate-200">{r.campaign_name}</td>
                  <td className="py-2 px-2 text-right">{formatCurrency(r.current_revenue)}</td>
                  <td className="py-2 px-2 text-right">{r.avg_impression_share.toFixed(1)}%</td>
                  <td className="py-2 px-2 text-right">{formatNumber(Math.round(r.lost_clicks_estimate))}</td>
                  <td className="py-2 px-2 text-right">{r.lost_conversions_estimate.toFixed(1)}</td>
                  <td className="py-2 px-2 text-right text-amber-300 font-medium">
                    {formatCurrency(r.lost_revenue_estimate)}
                  </td>
                </tr>
              ))}
              {!lostBudget.length && (
                <tr>
                  <td colSpan={6} className="py-4 text-center text-slate-500 text-xs">
                    No lost-budget data for range
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
