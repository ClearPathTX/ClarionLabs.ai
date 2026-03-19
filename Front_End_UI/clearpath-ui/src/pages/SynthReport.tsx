import { useState, useEffect, useCallback, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts'
import {
  DollarSign,
  Users,
  ShieldCheck,
  CheckCircle2,
  TrendingUp,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  RefreshCw,
  BarChart3,
  Filter,
  ArrowLeft,
  Download,
} from 'lucide-react'
import { ProfileButton } from '../components/ProfileButton'
import { formatCurrency, formatNumber } from '../lib/utils'
import {
  synthReportApi,
  type KPIResponse,
  type CampaignRow,
  type LeadsResponse,
  type WeeklyRow,
} from '../services/synthReportApi'

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function pct(rate: number | null) {
  if (rate === null || rate === undefined) return '—'
  return `${(rate * 100).toFixed(1)}%`
}

function pct2(rate: number) {
  return rate === 0 ? '0.00%' : `${(rate * 100).toFixed(2)}%`
}

function dashIfZero(value: string, raw: number) {
  return raw === 0 ? '—' : value
}

function formatDate(iso: string | null) {
  if (!iso) return '—'
  return new Date(iso).toLocaleDateString()
}

function channelBadge(channel: string) {
  return channel === 'google' ? (
    <span className="px-2 py-0.5 rounded-full text-xs font-semibold bg-blue-500/20 text-blue-300 border border-blue-500/30">Google</span>
  ) : (
    <span className="px-2 py-0.5 rounded-full text-xs font-semibold bg-indigo-500/20 text-indigo-300 border border-indigo-500/30">Meta</span>
  )
}

// ---------------------------------------------------------------------------
// Date range presets
// ---------------------------------------------------------------------------

const TODAY = new Date()
function isoDate(d: Date) {
  return d.toISOString().slice(0, 10)
}
function daysAgo(n: number) {
  const d = new Date(TODAY)
  d.setDate(d.getDate() - n)
  return isoDate(d)
}

const PRESETS = [
  { label: 'Last 7 days', start: daysAgo(6), end: isoDate(TODAY) },
  { label: 'Last 30 days', start: daysAgo(29), end: isoDate(TODAY) },
  { label: 'Last 90 days', start: daysAgo(89), end: isoDate(TODAY) },
]

// ---------------------------------------------------------------------------
// KPI Card
// ---------------------------------------------------------------------------

interface KPICardProps {
  label: string
  value: string
  sub?: string
  icon: React.ReactNode
  gradient: string
  onClick?: () => void
  active?: boolean
}

function KPICard({ label, value, sub, icon, gradient, onClick, active }: KPICardProps) {
  return (
    <div
      className={`bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 transition-all duration-200 p-4 ${
        onClick ? 'cursor-pointer' : ''
      } ${active ? 'border-cyan-400/60 shadow-lg shadow-cyan-500/10' : 'border-cyan-500/20 hover:border-cyan-500/40'}`}
      onClick={onClick}
    >
      <div className="flex items-center justify-between mb-2">
        <span className="text-xs text-gray-400 font-medium uppercase tracking-wider">{label}</span>
        <div className={`w-7 h-7 rounded-lg bg-gradient-to-br ${gradient} flex items-center justify-center`}>
          <span className="text-white">{icon}</span>
        </div>
      </div>
      <div className="text-2xl font-bold text-white">{value}</div>
      {sub && <div className="text-xs text-gray-500 mt-0.5">{sub}</div>}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Main Page
// ---------------------------------------------------------------------------

export function SynthReport() {
  const navigate = useNavigate()

  const [startDate, setStartDate] = useState(daysAgo(29))
  const [endDate, setEndDate] = useState(isoDate(TODAY))
  const [channelFilter, setChannelFilter] = useState<'all' | 'google' | 'meta'>('all')
  const [stageFilter, setStageFilter] = useState<'all' | 'lead' | 'vob' | 'admission'>('all')
  const [activeCampaignId, setActiveCampaignId] = useState<string | null>(null)

  const [kpis, setKpis] = useState<KPIResponse | null>(null)
  const [campaigns, setCampaigns] = useState<CampaignRow[]>([])
  const [weekly, setWeekly] = useState<WeeklyRow[]>([])
  const [leadsData, setLeadsData] = useState<LeadsResponse | null>(null)
  const [leadsPage, setLeadsPage] = useState(1)

  const [loading, setLoading] = useState(false)
  const [loadingLeads, setLoadingLeads] = useState(false)
  const [downloadingPdf, setDownloadingPdf] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [showLeadsPanel, setShowLeadsPanel] = useState(false)
  const [trendMetric, setTrendMetric] = useState<'spend' | 'leads' | 'vobs' | 'admissions'>('spend')

  const reportRef = useRef<HTMLDivElement>(null)

  const downloadPdf = useCallback(async () => {
    if (!reportRef.current) return
    setDownloadingPdf(true)
    try {
      // html-to-image uses SVG foreignObject — the browser's own rendering engine —
      // so oklch(), backdrop-filter, and all modern CSS work natively without patching.
      const { toPng } = await import('html-to-image')
      const { default: jsPDF } = await import('jspdf')

      const dataUrl = await toPng(reportRef.current, {
        pixelRatio: 2,
        backgroundColor: '#0f172a',
      })

      // Load the PNG to get natural dimensions
      const img = await new Promise<HTMLImageElement>((resolve, reject) => {
        const i = new Image()
        i.onload = () => resolve(i)
        i.onerror = reject
        i.src = dataUrl
      })

      const pdf = new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'a4' })
      const pdfW = pdf.internal.pageSize.getWidth()
      const pdfH = pdf.internal.pageSize.getHeight()
      const imgH = pdfW * (img.height / img.width)

      if (imgH <= pdfH) {
        pdf.addImage(dataUrl, 'PNG', 0, 0, pdfW, imgH)
      } else {
        // Slice into A4-height pages
        const srcCanvas = document.createElement('canvas')
        srcCanvas.width = img.width
        srcCanvas.height = img.height
        srcCanvas.getContext('2d')!.drawImage(img, 0, 0)

        const pageHeightPx = img.width * (pdfH / pdfW)
        let offsetY = 0
        let page = 0
        while (offsetY < img.height) {
          if (page > 0) pdf.addPage()
          const sliceH = Math.min(pageHeightPx, img.height - offsetY)
          const slice = document.createElement('canvas')
          slice.width = img.width
          slice.height = sliceH
          slice.getContext('2d')!.drawImage(srcCanvas, 0, offsetY, img.width, sliceH, 0, 0, img.width, sliceH)
          pdf.addImage(slice.toDataURL('image/png'), 'PNG', 0, 0, pdfW, pdfW * (sliceH / img.width))
          offsetY += sliceH
          page++
        }
      }

      pdf.save(`SynthReport_${startDate}_to_${endDate}.pdf`)
    } catch (err) {
      console.error('PDF generation failed', err)
      setError('PDF generation failed — check console for details')
    } finally {
      setDownloadingPdf(false)
    }
  }, [startDate, endDate])

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [kpiData, campaignData, weeklyData] = await Promise.all([
        synthReportApi.getKPIs(startDate, endDate),
        synthReportApi.getCampaigns(startDate, endDate, channelFilter),
        synthReportApi.getWeekly(startDate, endDate, channelFilter),
      ])
      setKpis(kpiData)
      setCampaigns(campaignData)
      setWeekly(weeklyData)
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to load report data')
    } finally {
      setLoading(false)
    }
  }, [startDate, endDate, channelFilter])

  useEffect(() => { load() }, [load])

  const loadLeads = useCallback(async (page = 1) => {
    setLoadingLeads(true)
    try {
      const data = await synthReportApi.getLeads({
        startDate,
        endDate,
        channel: channelFilter === 'all' ? undefined : channelFilter,
        campaignId: activeCampaignId || undefined,
        stage: stageFilter === 'all' ? undefined : stageFilter,
        page,
        pageSize: 25,
      })
      setLeadsData(data)
      setLeadsPage(page)
    } catch (e: unknown) {
      console.error('Failed to load leads', e)
    } finally {
      setLoadingLeads(false)
    }
  }, [startDate, endDate, channelFilter, activeCampaignId, stageFilter])

  useEffect(() => {
    if (showLeadsPanel) loadLeads(1)
  }, [showLeadsPanel, loadLeads])

  function openLeadsFor(campaignId?: string, stage?: string) {
    setActiveCampaignId(campaignId || null)
    if (stage) setStageFilter(stage as 'all' | 'lead' | 'vob' | 'admission')
    setShowLeadsPanel(true)
  }

  const s = kpis?.summary
  const g = kpis?.channels?.google
  const m = kpis?.channels?.meta

  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-900 via-navy-800 to-navy-900">
      {/* Background glows */}
      <div className="fixed inset-0 overflow-hidden pointer-events-none">
        <div className="absolute top-20 -left-20 w-96 h-96 bg-cyan-500/5 rounded-full blur-3xl" />
        <div className="absolute bottom-20 -right-20 w-96 h-96 bg-purple-500/5 rounded-full blur-3xl" />
      </div>

      {/* ---- Header ---- */}
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-50 shadow-lg shadow-cyan-500/5">
        <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/30 to-transparent" />
        <div className="max-w-screen-2xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-4">
            <button
              onClick={() => navigate(-1)}
              className="flex items-center gap-1.5 px-3 py-1.5 text-sm text-gray-400 hover:text-cyan-300 bg-navy-800/50 hover:bg-navy-700/50 border border-navy-600/30 hover:border-cyan-500/30 rounded-xl transition-all duration-200"
            >
              <ArrowLeft className="w-4 h-4" />
              Back
            </button>
            <div className="flex items-center gap-2.5">
              <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-violet-500 to-purple-700 flex items-center justify-center shadow-lg shadow-purple-500/20">
                <BarChart3 className="w-5 h-5 text-white" />
              </div>
              <div>
                <h1 className="text-lg font-bold text-transparent bg-gradient-to-r from-white via-cyan-100 to-blue-100 bg-clip-text">
                  SynthReport
                </h1>
                <p className="text-xs text-cyan-500/70 font-medium">Unified Performance Dashboard</p>
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={downloadPdf}
              disabled={downloadingPdf || loading || !kpis}
              className="flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium text-cyan-300 hover:text-white bg-cyan-500/10 hover:bg-cyan-500/20 border border-cyan-500/30 hover:border-cyan-400/60 rounded-xl transition-all duration-200 disabled:opacity-40 disabled:cursor-not-allowed"
              title={`Download PDF — ${startDate} to ${endDate}`}
            >
              {downloadingPdf
                ? <RefreshCw className="w-4 h-4 animate-spin" />
                : <Download className="w-4 h-4" />}
              {downloadingPdf ? 'Generating…' : 'PDF'}
            </button>
            <ProfileButton />
          </div>
        </div>
        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent" />
      </header>

      <div ref={reportRef} className="max-w-screen-2xl mx-auto px-6 py-6 space-y-6 relative">

        {/* ---- Controls ---- */}
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/20 px-5 py-4">
          <div className="flex flex-wrap items-center gap-3">
            {PRESETS.map((p) => (
              <button
                key={p.label}
                className={`px-3 py-1.5 text-xs font-medium rounded-xl border transition-all duration-200 ${
                  startDate === p.start && endDate === p.end
                    ? 'bg-cyan-500/20 border-cyan-500/50 text-cyan-300'
                    : 'bg-navy-800/50 border-navy-600/30 text-gray-400 hover:border-cyan-500/30 hover:text-cyan-300'
                }`}
                onClick={() => { setStartDate(p.start); setEndDate(p.end) }}
              >
                {p.label}
              </button>
            ))}

            <div className="flex items-center gap-2">
              <input
                type="date"
                className="px-3 py-1.5 bg-navy-900/80 border-2 border-cyan-500/30 text-white text-xs rounded-xl focus:border-cyan-500/50 focus:outline-none transition-all"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
              />
              <span className="text-cyan-500/60">→</span>
              <input
                type="date"
                className="px-3 py-1.5 bg-navy-900/80 border-2 border-cyan-500/30 text-white text-xs rounded-xl focus:border-cyan-500/50 focus:outline-none transition-all"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
              />
            </div>

            <div className="flex items-center gap-1 ml-auto">
              <Filter className="w-3.5 h-3.5 text-gray-500 mr-1" />
              {(['all', 'google', 'meta'] as const).map((ch) => (
                <button
                  key={ch}
                  className={`px-3 py-1.5 text-xs font-medium rounded-xl border transition-all duration-200 ${
                    channelFilter === ch
                      ? 'bg-cyan-500/20 border-cyan-500/50 text-cyan-300'
                      : 'bg-navy-800/50 border-navy-600/30 text-gray-400 hover:border-cyan-500/30 hover:text-cyan-300'
                  }`}
                  onClick={() => setChannelFilter(ch)}
                >
                  {ch === 'all' ? 'All Channels' : ch === 'google' ? 'Google' : 'Meta'}
                </button>
              ))}
            </div>

            <button
              className="p-1.5 text-gray-400 hover:text-cyan-300 bg-navy-800/50 border border-navy-600/30 hover:border-cyan-500/30 rounded-xl transition-all duration-200 disabled:opacity-40"
              onClick={load}
              disabled={loading}
            >
              <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
            </button>
          </div>
        </div>

        {error && (
          <div className="bg-red-500/10 border-2 border-red-500/30 rounded-2xl px-5 py-3 text-red-300 text-sm">
            {error}
          </div>
        )}

        {/* ---- Loading state ---- */}
        {loading && !kpis && (
          <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/30 p-12 text-center">
            <div className="w-12 h-12 rounded-full border-4 border-cyan-500/30 border-t-cyan-400 animate-spin mx-auto mb-4" />
            <p className="text-cyan-100 font-medium">Loading report data...</p>
          </div>
        )}

        {/* ---- Summary KPI Cards ---- */}
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-3">
          <KPICard label="Total Spend" value={s ? formatCurrency(s.spend) : '—'} icon={<DollarSign className="w-3.5 h-3.5" />} gradient="from-emerald-500 to-teal-600" />
          <KPICard label="Clicks" value={s ? formatNumber(s.clicks) : '—'} sub={s ? `CPC ${formatCurrency(s.cpc)}` : undefined} icon={<TrendingUp className="w-3.5 h-3.5" />} gradient="from-sky-500 to-cyan-600" />
          <KPICard label="Leads" value={s ? formatNumber(s.leads) : '—'} sub={s ? `CTL ${pct(s.click_to_lead)}` : undefined} icon={<Users className="w-3.5 h-3.5" />} gradient="from-cyan-500 to-blue-600" onClick={() => openLeadsFor(undefined, 'lead')} />
          <KPICard label="VOBs" value={s ? formatNumber(s.vobs) : '—'} sub={s ? pct(s.vob_rate) + ' of leads' : undefined} icon={<ShieldCheck className="w-3.5 h-3.5" />} gradient="from-yellow-500 to-orange-500" onClick={() => openLeadsFor(undefined, 'vob')} />
          <KPICard label="Viable VOB" value={s ? formatNumber(s.viable_vobs) : '—'} sub={s ? pct(s.vob_to_viable_rate) + ' of VOBs' : undefined} icon={<ShieldCheck className="w-3.5 h-3.5" />} gradient="from-amber-500 to-yellow-600" />
          <KPICard label="Pitched" value={s ? formatNumber(s.pitched) : '—'} sub={s ? pct(s.viable_to_pitched_rate) + ' of viable' : undefined} icon={<TrendingUp className="w-3.5 h-3.5" />} gradient="from-violet-500 to-purple-600" />
          <KPICard label="Admissions" value={s ? formatNumber(s.admissions) : '—'} sub={s ? pct(s.pitched_to_admit_rate) + ' of pitched' : undefined} icon={<CheckCircle2 className="w-3.5 h-3.5" />} gradient="from-emerald-500 to-green-600" onClick={() => openLeadsFor(undefined, 'admission')} />
          <KPICard label="CPL" value={s ? formatCurrency(s.cpl) : '—'} sub="Cost per Lead" icon={<TrendingUp className="w-3.5 h-3.5" />} gradient="from-purple-500 to-fuchsia-600" />
          <KPICard label="CPVOB" value={s ? formatCurrency(s.cpvob) : '—'} sub="Cost per VOB" icon={<TrendingUp className="w-3.5 h-3.5" />} gradient="from-orange-500 to-amber-500" />
          <KPICard label="CP Viable" value={s ? formatCurrency(s.cost_per_viable) : '—'} sub="Cost per Viable VOB" icon={<TrendingUp className="w-3.5 h-3.5" />} gradient="from-rose-500 to-pink-600" />
          <KPICard label="CPA" value={s ? formatCurrency(s.cpa) : '—'} sub="Cost per Admission" icon={<TrendingUp className="w-3.5 h-3.5" />} gradient="from-red-500 to-rose-600" />
        </div>

        {/* ---- Channel Comparison + Funnel ---- */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          {/* Google */}
          <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/20 p-4">
            <h2 className="font-semibold text-white flex items-center gap-2 mb-3">
              <span className="w-2.5 h-2.5 rounded-full bg-blue-500 inline-block" />
              Google Ads
            </h2>
            {g ? (
              <div className="grid grid-cols-2 gap-3 text-sm">
                {[['Spend', formatCurrency(g.spend)], ['Clicks', formatNumber(g.clicks)], ['Leads', formatNumber(g.leads)], ['VOBs', formatNumber(g.vobs)], ['Viable VOB', formatNumber(g.viable_vobs)], ['Pitched', formatNumber(g.pitched)], ['Admits', formatNumber(g.admissions)], ['CPC', formatCurrency(g.cpc)], ['CPL', formatCurrency(g.cpl)], ['CPVOB', formatCurrency(g.cpvob)], ['CP Viable', formatCurrency(g.cost_per_viable)], ['CPA', formatCurrency(g.cpa)], ['Lead→VOB', pct(g.vob_rate)], ['VOB→Viable', pct(g.vob_to_viable_rate)], ['Viable→Pitch', pct(g.viable_to_pitched_rate)], ['Pitch→Admit', pct(g.pitched_to_admit_rate)]].map(([k, v]) => (
                  <div key={k}>
                    <div className="text-gray-500 text-xs">{k}</div>
                    <div className="font-bold text-white">{v}</div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="h-24 rounded-xl bg-navy-700/40 animate-pulse" />
            )}
          </div>

          {/* Meta */}
          <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/20 p-4">
            <h2 className="font-semibold text-white flex items-center gap-2 mb-3">
              <span className="w-2.5 h-2.5 rounded-full bg-indigo-500 inline-block" />
              Meta Ads
            </h2>
            {m ? (
              <div className="grid grid-cols-2 gap-3 text-sm">
                {[['Spend', formatCurrency(m.spend)], ['Clicks', formatNumber(m.clicks)], ['Leads', formatNumber(m.leads)], ['VOBs', formatNumber(m.vobs)], ['Admits', formatNumber(m.admissions)], ['CPC', formatCurrency(m.cpc)], ['CPL', formatCurrency(m.cpl)], ['CPVOB', formatCurrency(m.cpvob)], ['CPA', formatCurrency(m.cpa)], ['Lead→VOB', pct(m.vob_rate)], ['Admit Rate', pct(m.admit_rate)]].map(([k, v]) => (
                  <div key={k}>
                    <div className="text-gray-500 text-xs">{k}</div>
                    <div className="font-bold text-white">{v}</div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="h-24 rounded-xl bg-navy-700/40 animate-pulse" />
            )}
          </div>

          {/* Funnel */}
          <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/20 p-4">
            <h2 className="font-semibold text-white mb-3">Conversion Funnel</h2>
            {kpis?.funnel ? (
              <div className="space-y-3">
                {kpis.funnel.map((stage, i) => {
                  const maxCount = kpis.funnel[0]?.count || 1
                  const width = Math.max(8, (stage.count / maxCount) * 100)
                  const colors = ['bg-cyan-500', 'bg-yellow-500', 'bg-amber-500', 'bg-violet-500', 'bg-emerald-500']
                  return (
                    <div
                      key={stage.stage}
                      className="cursor-pointer group"
                      onClick={() => openLeadsFor(undefined, stage.stage.toLowerCase().replace('s', ''))}
                    >
                      <div className="flex justify-between text-sm mb-1.5">
                        <span className="font-medium text-gray-300 group-hover:text-white transition-colors">{stage.stage}</span>
                        <span className="text-gray-400">
                          {formatNumber(stage.count)}
                          {stage.conversion_rate !== null && (
                            <span className="ml-2 text-xs text-gray-500">({pct(stage.conversion_rate)})</span>
                          )}
                        </span>
                      </div>
                      <div className="h-2 bg-navy-700/60 rounded-full overflow-hidden">
                        <div className={`h-full ${colors[i]} rounded-full transition-all duration-500`} style={{ width: `${width}%` }} />
                      </div>
                    </div>
                  )
                })}
              </div>
            ) : (
              <div className="h-24 rounded-xl bg-navy-700/40 animate-pulse" />
            )}
          </div>
        </div>

        {/* ---- Trend Chart ---- */}
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/20 p-5">
          <div className="flex items-center justify-between mb-4">
            <h2 className="font-semibold text-white">Daily Trend</h2>
            <div className="flex gap-1">
              {(['spend', 'leads', 'vobs', 'admissions'] as const).map((metric) => (
                <button
                  key={metric}
                  className={`px-3 py-1 text-xs font-medium rounded-lg border transition-all duration-200 ${
                    trendMetric === metric
                      ? 'bg-cyan-500/20 border-cyan-500/50 text-cyan-300'
                      : 'bg-navy-800/50 border-navy-600/30 text-gray-400 hover:border-cyan-500/30 hover:text-cyan-300'
                  }`}
                  onClick={() => setTrendMetric(metric)}
                >
                  {metric.charAt(0).toUpperCase() + metric.slice(1)}
                </button>
              ))}
            </div>
          </div>
          {kpis?.daily_trend && kpis.daily_trend.length > 0 ? (
            <ResponsiveContainer width="100%" height={200}>
              <BarChart data={kpis.daily_trend} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(100,200,255,0.08)" />
                <XAxis dataKey="date" tick={{ fontSize: 10, fill: '#6b7280' }} tickFormatter={(v) => v.slice(5)} />
                <YAxis tick={{ fontSize: 10, fill: '#6b7280' }} tickFormatter={(v) => trendMetric === 'spend' ? `$${(v / 1000).toFixed(0)}k` : String(v)} />
                <Tooltip
                  contentStyle={{ backgroundColor: '#0f172a', border: '1px solid rgba(6,182,212,0.3)', borderRadius: '12px', color: '#fff' }}
                  formatter={(v: number) => trendMetric === 'spend' ? formatCurrency(v) : formatNumber(v)}
                  labelFormatter={(l) => `Date: ${l}`}
                />
                <Bar dataKey={trendMetric} fill="#06b6d4" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <div className="h-48 rounded-xl bg-navy-700/40 animate-pulse" />
          )}
        </div>

        {/* ---- Campaign Breakdown Table ---- */}
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/20 shadow-lg shadow-cyan-500/5 overflow-hidden">
          <div className="px-5 py-4 border-b border-cyan-500/20 flex items-center justify-between">
            <h2 className="font-semibold text-white">Campaign Breakdown</h2>
            {campaigns.length > 0 && (
              <span className="px-2.5 py-1 text-xs font-medium bg-cyan-500/10 border border-cyan-500/20 rounded-lg text-cyan-400">
                {campaigns.length} campaigns
              </span>
            )}
          </div>
          {loading ? (
            <div className="p-6"><div className="h-40 rounded-xl bg-navy-700/40 animate-pulse" /></div>
          ) : campaigns.length === 0 ? (
            <div className="text-gray-500 text-sm py-10 text-center">No campaign data for this period.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="bg-gradient-to-r from-cyan-500/10 to-blue-500/10 border-b border-cyan-500/20">
                    {['Campaign', 'Ch.', 'Status', 'Spend', 'Clicks', 'CPC', 'Leads ↗', 'CTL', 'VOBs ↗', 'L→V', 'Viable ↗', 'V→P', 'Pitched', 'P→A', 'Admits ↗', 'CPL', 'CPVOB', 'CP Viable', 'CPA'].map((h, i) => (
                      <th
                        key={h}
                        className={`px-3 py-3 text-xs font-bold text-cyan-400 uppercase tracking-wider ${i >= 3 ? 'text-right' : i === 1 || i === 2 ? 'text-center' : 'text-left'} ${[6, 8, 10, 12, 14].includes(i) ? 'cursor-pointer hover:text-cyan-300' : ''}`}
                        onClick={[6, 8, 14].includes(i) ? () => openLeadsFor(undefined, ['lead', 'vob', 'admission'][[6, 8, 14].indexOf(i)]) : undefined}
                      >
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {campaigns.map((c) => (
                    <tr
                      key={`${c.channel}-${c.campaign_id}`}
                      className={`border-b border-navy-700/40 transition-colors ${activeCampaignId === c.campaign_id ? 'bg-cyan-500/10' : 'hover:bg-navy-700/30'}`}
                    >
                      <td className="px-3 py-3 max-w-[180px]">
                        <div className="truncate font-medium text-gray-200" title={c.campaign_name}>{c.campaign_name}</div>
                      </td>
                      <td className="px-3 py-3 text-center">{channelBadge(c.channel)}</td>
                      <td className="px-3 py-3 text-center">
                        <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${c.status === 'ENABLED' || c.status === 'ACTIVE' ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30' : 'bg-gray-500/20 text-gray-400 border border-gray-500/30'}`}>
                          {c.status}
                        </span>
                      </td>
                      <td className="px-3 py-3 text-right font-mono text-white">{formatCurrency(c.spend)}</td>
                      <td className="px-3 py-3 text-right text-gray-400">{formatNumber(c.clicks)}</td>
                      <td className="px-3 py-3 text-right font-mono text-gray-400">{formatCurrency(c.cpc)}</td>
                      <td className="px-3 py-3 text-right text-cyan-400 cursor-pointer hover:underline" onClick={() => openLeadsFor(c.campaign_id, 'lead')}>{formatNumber(c.leads)}</td>
                      <td className="px-3 py-3 text-right text-gray-500 text-xs">{pct(c.click_to_lead)}</td>
                      <td className="px-3 py-3 text-right text-yellow-400 cursor-pointer hover:underline" onClick={() => openLeadsFor(c.campaign_id, 'vob')}>{formatNumber(c.vobs)}</td>
                      <td className="px-3 py-3 text-right text-gray-500 text-xs">{pct(c.vob_rate)}</td>
                      <td className="px-3 py-3 text-right text-amber-400">{formatNumber(c.viable_vobs)}</td>
                      <td className="px-3 py-3 text-right text-gray-500 text-xs">{pct(c.vob_to_viable_rate)}</td>
                      <td className="px-3 py-3 text-right text-violet-400">{formatNumber(c.pitched)}</td>
                      <td className="px-3 py-3 text-right text-gray-500 text-xs">{pct(c.viable_to_pitched_rate)}</td>
                      <td className="px-3 py-3 text-right text-emerald-400 cursor-pointer hover:underline" onClick={() => openLeadsFor(c.campaign_id, 'admission')}>{formatNumber(c.admissions)}</td>
                      <td className="px-3 py-3 text-right font-mono text-gray-300">{formatCurrency(c.cpl)}</td>
                      <td className="px-3 py-3 text-right font-mono text-gray-300">{formatCurrency(c.cpvob)}</td>
                      <td className="px-3 py-3 text-right font-mono text-gray-300">{formatCurrency(c.cost_per_viable)}</td>
                      <td className="px-3 py-3 text-right font-mono text-gray-300">{formatCurrency(c.cpa)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* ---- Weekly Breakdown Table ---- */}
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/20 shadow-lg shadow-cyan-500/5 overflow-hidden">
          <div className="px-5 py-4 border-b border-cyan-500/20 flex items-center justify-between">
            <h2 className="font-semibold text-white">Weekly Breakdown</h2>
            {weekly.length > 0 && (
              <span className="px-2.5 py-1 text-xs font-medium bg-cyan-500/10 border border-cyan-500/20 rounded-lg text-cyan-400">
                {weekly.length} weeks
              </span>
            )}
          </div>
          {loading ? (
            <div className="p-6"><div className="h-40 rounded-xl bg-navy-700/40 animate-pulse" /></div>
          ) : weekly.length === 0 ? (
            <div className="text-gray-500 text-sm py-10 text-center">No weekly data for this period.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="bg-gradient-to-r from-cyan-500/10 to-blue-500/10 border-b border-cyan-500/20">
                    {['Week', 'Cost', 'Clicks', 'CPC', 'Leads', 'Click to Lead', 'VOBs', 'Viable VOB', 'Pitched', 'Admit', 'Lead > VOB', 'VOB > Viable', 'Viable > Pitched', 'Pitched > Admit', 'Cost Per Lead', 'Cost Per VOB', 'Cost Per Viable', 'Cost Per Admit'].map((h, i) => (
                      <th
                        key={h}
                        className={`px-3 py-3 text-xs font-bold text-cyan-400 uppercase tracking-wider whitespace-nowrap ${i === 0 ? 'text-left' : 'text-right'}`}
                      >
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {weekly.map((w, idx) => (
                    <tr
                      key={w.week_start}
                      className={`border-b border-navy-700/40 transition-colors hover:bg-navy-700/30 ${idx % 2 === 0 ? '' : 'bg-navy-800/20'}`}
                    >
                      <td className="px-3 py-3 font-medium text-gray-200 whitespace-nowrap">{w.week_label}</td>
                      <td className="px-3 py-3 text-right font-mono text-white">{formatCurrency(w.spend)}</td>
                      <td className="px-3 py-3 text-right text-gray-300">{w.clicks.toLocaleString()}</td>
                      <td className="px-3 py-3 text-right font-mono text-gray-300">{formatCurrency(w.cpc)}</td>
                      <td className="px-3 py-3 text-right text-cyan-400 font-semibold">{w.leads}</td>
                      <td className="px-3 py-3 text-right text-gray-400">{pct2(w.click_to_lead)}</td>
                      <td className="px-3 py-3 text-right text-yellow-400 font-semibold">{w.vobs}</td>
                      <td className="px-3 py-3 text-right text-amber-400 font-semibold">{w.viable_vobs}</td>
                      <td className="px-3 py-3 text-right text-violet-400 font-semibold">{w.pitched}</td>
                      <td className="px-3 py-3 text-right text-emerald-400 font-semibold">{w.admissions}</td>
                      <td className="px-3 py-3 text-right text-gray-400">{pct2(w.vob_rate)}</td>
                      <td className="px-3 py-3 text-right text-gray-400">{w.vobs > 0 ? pct2(w.vob_to_viable_rate) : '—'}</td>
                      <td className="px-3 py-3 text-right text-gray-400">{w.viable_vobs > 0 ? pct2(w.viable_to_pitched_rate) : '—'}</td>
                      <td className="px-3 py-3 text-right text-gray-400">{w.pitched > 0 ? pct2(w.pitched_to_admit_rate) : '—'}</td>
                      <td className="px-3 py-3 text-right font-mono text-gray-300">{formatCurrency(w.cpl)}</td>
                      <td className="px-3 py-3 text-right font-mono text-gray-300">{dashIfZero(formatCurrency(w.cpvob), w.vobs)}</td>
                      <td className="px-3 py-3 text-right font-mono text-gray-300">{dashIfZero(formatCurrency(w.cost_per_viable), w.viable_vobs)}</td>
                      <td className="px-3 py-3 text-right font-mono text-gray-300">{dashIfZero(formatCurrency(w.cpa), w.admissions)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* ---- Leads Drill-Down Panel ---- */}
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/20 shadow-lg shadow-cyan-500/5 overflow-hidden">
          <div
            className="px-5 py-4 border-b border-cyan-500/20 cursor-pointer select-none flex items-center justify-between"
            onClick={() => setShowLeadsPanel(!showLeadsPanel)}
          >
            <div className="flex items-center gap-2">
              <Users className="w-4 h-4 text-cyan-400" />
              <h2 className="font-semibold text-white">Lead Drill-Down</h2>
              {leadsData && (
                <span className="px-2 py-0.5 text-xs bg-cyan-500/10 border border-cyan-500/20 rounded-lg text-cyan-400">
                  {leadsData.total} leads
                </span>
              )}
            </div>
            <div className="flex items-center gap-2">
              {activeCampaignId && (
                <span className="px-2 py-0.5 text-xs bg-navy-700/50 border border-navy-600/30 rounded-lg text-gray-400">
                  {campaigns.find(c => c.campaign_id === activeCampaignId)?.campaign_name?.slice(0, 20) || activeCampaignId}
                </span>
              )}
              {stageFilter !== 'all' && (
                <span className="px-2 py-0.5 text-xs bg-cyan-500/20 border border-cyan-500/40 rounded-lg text-cyan-300">{stageFilter}</span>
              )}
              {showLeadsPanel ? <ChevronUp className="w-4 h-4 text-gray-400" /> : <ChevronDown className="w-4 h-4 text-gray-400" />}
            </div>
          </div>

          {showLeadsPanel && (
            <div className="p-4">
              <div className="flex gap-2 mb-4" onClick={(e) => e.stopPropagation()}>
                {(['all', 'lead', 'vob', 'admission'] as const).map((st) => (
                  <button
                    key={st}
                    className={`px-3 py-1 text-xs font-medium rounded-lg border transition-all duration-200 ${
                      stageFilter === st
                        ? 'bg-cyan-500/20 border-cyan-500/50 text-cyan-300'
                        : 'bg-navy-800/50 border-navy-600/30 text-gray-400 hover:border-cyan-500/30 hover:text-cyan-300'
                    }`}
                    onClick={() => { setStageFilter(st); loadLeads(1) }}
                  >
                    {st === 'all' ? 'All Stages' : st.charAt(0).toUpperCase() + st.slice(1) + 's'}
                  </button>
                ))}
                {activeCampaignId && (
                  <button
                    className="ml-auto px-3 py-1 text-xs text-gray-500 hover:text-red-400 border border-navy-600/30 hover:border-red-500/30 rounded-lg transition-all duration-200"
                    onClick={() => { setActiveCampaignId(null); loadLeads(1) }}
                  >
                    Clear Campaign ✕
                  </button>
                )}
              </div>

              {loadingLeads ? (
                <div className="h-40 rounded-xl bg-navy-700/40 animate-pulse" />
              ) : !leadsData || leadsData.leads.length === 0 ? (
                <div className="text-gray-500 text-sm py-8 text-center">No leads found for the selected filters.</div>
              ) : (
                <>
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead>
                        <tr className="bg-gradient-to-r from-cyan-500/10 to-blue-500/10 border-b border-cyan-500/20">
                          {['Name', 'Phone', 'Channel', 'Campaign', 'Date', 'VOB', 'Admitted', 'Status', ''].map((h) => (
                            <th key={h} className="px-4 py-2.5 text-left text-xs font-bold text-cyan-400 uppercase tracking-wider">{h}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {leadsData.leads.map((lead) => (
                          <tr key={`${lead.channel}-${lead.id}`} className="border-b border-navy-700/40 hover:bg-navy-700/30 transition-colors">
                            <td className="px-4 py-2.5 font-medium text-gray-200">{lead.contact_name || '—'}</td>
                            <td className="px-4 py-2.5 text-gray-400 font-mono text-xs">{lead.phone || '—'}</td>
                            <td className="px-4 py-2.5">{channelBadge(lead.channel)}</td>
                            <td className="px-4 py-2.5 max-w-[150px]">
                              <div className="truncate text-gray-400 text-xs" title={lead.campaign_name || ''}>{lead.campaign_name || '—'}</div>
                            </td>
                            <td className="px-4 py-2.5 text-gray-400 text-xs">{formatDate(lead.created_at)}</td>
                            <td className="px-4 py-2.5 text-center">{lead.vob_verified ? <span className="text-yellow-400 font-bold">✓</span> : <span className="text-gray-600">—</span>}</td>
                            <td className="px-4 py-2.5 text-center">{lead.admitted ? <span className="text-emerald-400 font-bold">✓</span> : <span className="text-gray-600">—</span>}</td>
                            <td className="px-4 py-2.5">
                              <span className="px-2 py-0.5 text-xs bg-navy-700/50 border border-navy-600/30 rounded-lg text-gray-400">{lead.status || '—'}</span>
                            </td>
                            <td className="px-4 py-2.5">
                              {lead.crm_url && (
                                <button
                                  className="p-1.5 text-gray-500 hover:text-cyan-300 border border-navy-600/30 hover:border-cyan-500/30 rounded-lg transition-all duration-200"
                                  onClick={() => navigate(lead.crm_url!)}
                                  title="Open in CRM"
                                >
                                  <ExternalLink className="w-3 h-3" />
                                </button>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  {leadsData.total > 25 && (
                    <div className="flex items-center justify-between mt-4 pt-3 border-t border-navy-700/50">
                      <span className="text-xs text-gray-500">
                        Showing {(leadsPage - 1) * 25 + 1}–{Math.min(leadsPage * 25, leadsData.total)} of {leadsData.total}
                      </span>
                      <div className="flex gap-1">
                        <button
                          className="px-3 py-1 text-xs text-gray-400 hover:text-cyan-300 border border-navy-600/30 hover:border-cyan-500/30 rounded-lg disabled:opacity-30 disabled:cursor-not-allowed transition-all duration-200"
                          disabled={leadsPage === 1}
                          onClick={() => loadLeads(leadsPage - 1)}
                        >
                          ← Prev
                        </button>
                        <button
                          className="px-3 py-1 text-xs text-gray-400 hover:text-cyan-300 border border-navy-600/30 hover:border-cyan-500/30 rounded-lg disabled:opacity-30 disabled:cursor-not-allowed transition-all duration-200"
                          disabled={leadsPage * 25 >= leadsData.total}
                          onClick={() => loadLeads(leadsPage + 1)}
                        >
                          Next →
                        </button>
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>
          )}
        </div>

        <div className="pb-4 flex items-center justify-center gap-3 opacity-30">
          <div className="w-2 h-2 rounded-full bg-cyan-500" />
          <div className="w-1.5 h-1.5 rounded-full bg-blue-500" />
          <div className="w-1 h-1 rounded-full bg-purple-500" />
        </div>
      </div>
    </div>
  )
}
