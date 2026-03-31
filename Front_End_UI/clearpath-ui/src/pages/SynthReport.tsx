import { useState, useEffect, useCallback, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  AreaChart, Area,
  XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
} from 'recharts'
import {
  DollarSign, Users, CheckCircle2, TrendingUp,
  MousePointerClick, Eye, Target, Megaphone, ChevronLeft, ChevronRight,
  RefreshCw, BarChart3, ArrowLeft, Download, Search, AlertTriangle,
  Filter, ArrowUpDown, X, Activity, Percent,
} from 'lucide-react'
// BarChart, Bar imported when needed for Meta/Google phases
import { ProfileButton } from '../components/ProfileButton'
import { formatCurrency, formatNumber } from '../lib/utils'
import {
  synthReportApi,
  type AvailableTabs,
  type GoogleSummary,
  type MetaSummary,
  type SFLeadsSummary,
  type SFLeadsListResponse,
  type SourceBreakdownResponse,
  type SFOppsSummary,
  type SFOppsListResponse,
  type OppSourceBreakdownResponse,
  type SFFunnelStage,
  type DailyTrendPoint,
  type SFFilterOptions,
  type SFTrendResponse,
  type SFOwnerBreakdownResponse,
  type SFOppOwnerBreakdownResponse,
  type MetaDemographicsResponse,
  type MetaCreativeRow,
  type MetaQualityRankings,
  type GoogleKeywordRow,
  type GoogleSearchTermRow,
} from '../services/synthReportApi'

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

const TODAY = new Date()
function isoDate(d: Date) { return d.toISOString().slice(0, 10) }
function daysAgo(n: number) { const d = new Date(TODAY); d.setDate(d.getDate() - n); return isoDate(d) }

const PRESETS = [
  { label: '7d', start: daysAgo(6), end: isoDate(TODAY) },
  { label: '30d', start: daysAgo(29), end: isoDate(TODAY) },
  { label: '90d', start: daysAgo(89), end: isoDate(TODAY) },
]

function formatDate(iso: string | null) {
  if (!iso) return '—'
  return new Date(iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
}

function statusBadge(status: string) {
  const s = status.toUpperCase()
  const isActive = s === 'ENABLED' || s === 'ACTIVE'
  return (
    <span className={`px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wide ${
      isActive ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/20' : 'bg-gray-500/15 text-gray-500 border border-gray-500/20'
    }`}>{status}</span>
  )
}

// ---------------------------------------------------------------------------
// KPI Card
// ---------------------------------------------------------------------------

interface KPICardProps {
  label: string; value: string; sub?: string
  icon: React.ReactNode; gradient: string
}

function KPICard({ label, value, sub, icon, gradient }: KPICardProps) {
  return (
    <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border border-cyan-500/15 hover:border-cyan-500/30 transition-all duration-200 p-4">
      <div className="flex items-center justify-between mb-2">
        <span className="text-[11px] text-gray-500 font-medium uppercase tracking-wider">{label}</span>
        <div className={`w-7 h-7 rounded-lg bg-gradient-to-br ${gradient} flex items-center justify-center`}>
          <span className="text-white">{icon}</span>
        </div>
      </div>
      <div className="text-2xl font-bold text-white tracking-tight">{value}</div>
      {sub && <div className="text-[11px] text-gray-500 mt-0.5">{sub}</div>}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Section Card wrapper
// ---------------------------------------------------------------------------

function Section({ title, children, className = '' }: { title: string; children: React.ReactNode; className?: string }) {
  return (
    <div className={`bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border border-cyan-500/15 p-5 ${className}`}>
      <h3 className="text-sm font-semibold text-gray-300 uppercase tracking-wider mb-4">{title}</h3>
      {children}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Funnel Visualization (used by SF tabs)
// ---------------------------------------------------------------------------

function FunnelViz({ stages, showAmounts }: { stages: SFFunnelStage[]; showAmounts?: boolean }) {
  const maxCount = Math.max(...stages.map(s => s.count), 1)
  return (
    <div className="space-y-3">
      {stages.map((s) => (
        <div key={s.stage} className="flex items-center gap-3">
          <div className="w-24 text-right">
            <span className="text-xs font-medium text-gray-300">{s.label}</span>
          </div>
          <div className="flex-1 relative">
            <div className="h-9 rounded-lg bg-navy-900/60 overflow-hidden">
              <div
                className="h-full rounded-lg transition-all duration-500 flex items-center px-3"
                style={{
                  width: `${Math.max((s.count / maxCount) * 100, 2)}%`,
                  backgroundColor: s.color + '33',
                  borderLeft: `3px solid ${s.color}`,
                }}
              >
                <span className="text-sm font-bold text-white">{formatNumber(s.count)}</span>
                {showAmounts && s.amount != null && s.amount > 0 && (
                  <span className="text-[11px] text-gray-400 ml-2">{formatCurrency(s.amount)}</span>
                )}
              </div>
            </div>
          </div>
          <div className="w-14 text-right">
            <span className="text-xs text-gray-500">{s.rate.toFixed(1)}%</span>
          </div>
        </div>
      ))}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Spend Chart (used by Google + Meta tabs)
// ---------------------------------------------------------------------------

function SpendChart({ data, color = '#22d3ee' }: { data: DailyTrendPoint[]; color?: string }) {
  if (!data.length) return <p className="text-sm text-gray-600 text-center py-8">No trend data for this period</p>
  return (
    <ResponsiveContainer width="100%" height={220}>
      <AreaChart data={data} margin={{ top: 5, right: 5, bottom: 0, left: 5 }}>
        <defs>
          <linearGradient id={`grad-${color.replace('#', '')}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity={0.3} />
            <stop offset="100%" stopColor={color} stopOpacity={0.02} />
          </linearGradient>
        </defs>
        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
        <XAxis dataKey="date" tick={{ fontSize: 10, fill: '#6b7280' }} tickFormatter={(v) => {
          const d = new Date(v); return `${d.getMonth() + 1}/${d.getDate()}`
        }} />
        <YAxis tick={{ fontSize: 10, fill: '#6b7280' }} tickFormatter={(v) => `$${(v / 1000).toFixed(0)}k`} width={50} />
        <Tooltip
          contentStyle={{ background: '#0f172a', border: '1px solid #164e63', borderRadius: '12px', fontSize: '12px' }}
          labelFormatter={(v) => new Date(v).toLocaleDateString()}
          formatter={(v: number) => [formatCurrency(v), 'Spend']}
        />
        <Area type="monotone" dataKey="spend" stroke={color} strokeWidth={2} fill={`url(#grad-${color.replace('#', '')})`} />
      </AreaChart>
    </ResponsiveContainer>
  )
}

// ---------------------------------------------------------------------------
// Pagination
// ---------------------------------------------------------------------------

function Pagination({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const totalPages = Math.ceil(total / pageSize)
  if (totalPages <= 1) return null
  return (
    <div className="flex items-center justify-between pt-3 border-t border-navy-700/30">
      <span className="text-xs text-gray-500">{total} total</span>
      <div className="flex items-center gap-1">
        <button disabled={page <= 1} onClick={() => onPage(page - 1)} className="p-1.5 rounded-lg border border-navy-600/30 text-gray-400 hover:text-cyan-300 hover:border-cyan-500/30 disabled:opacity-30 disabled:cursor-not-allowed transition-all">
          <ChevronLeft className="w-3.5 h-3.5" />
        </button>
        <span className="text-xs text-gray-400 px-2">{page} / {totalPages}</span>
        <button disabled={page >= totalPages} onClick={() => onPage(page + 1)} className="p-1.5 rounded-lg border border-navy-600/30 text-gray-400 hover:text-cyan-300 hover:border-cyan-500/30 disabled:opacity-30 disabled:cursor-not-allowed transition-all">
          <ChevronRight className="w-3.5 h-3.5" />
        </button>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Funnel Stage Badge
// ---------------------------------------------------------------------------

const STAGE_COLORS: Record<string, string> = {
  new: '#60a5fa', pending_vob: '#fbbf24', referred_out: '#fb923c',
  viable_vob: '#22d3ee', pitched: '#c084fc', admitted: '#4ade80',
}
const STAGE_LABELS: Record<string, string> = {
  new: 'New', pending_vob: 'P. VOB', referred_out: 'Referred Out',
  viable_vob: 'V. VOB', pitched: 'Pitched', admitted: 'Admitted',
}

function StageBadge({ stage }: { stage: string | null }) {
  if (!stage) return <span className="text-gray-600">—</span>
  const color = STAGE_COLORS[stage] || '#6b7280'
  return (
    <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wide" style={{
      backgroundColor: color + '22', color, border: `1px solid ${color}44`,
    }}>
      {STAGE_LABELS[stage] || stage}
    </span>
  )
}

// ---------------------------------------------------------------------------
// Sortable Table Header
// ---------------------------------------------------------------------------

function SortHeader({ label, field, sortBy, sortDir, onSort }: {
  label: string; field: string; sortBy: string; sortDir: string
  onSort: (field: string) => void
}) {
  const active = sortBy === field
  return (
    <th
      className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4 cursor-pointer hover:text-cyan-400 transition-colors select-none"
      onClick={() => onSort(field)}
    >
      <span className="inline-flex items-center gap-1">
        {label}
        <ArrowUpDown className={`w-3 h-3 ${active ? 'text-cyan-400' : 'text-gray-600'}`} />
        {active && <span className="text-[9px] text-cyan-500">{sortDir === 'asc' ? '↑' : '↓'}</span>}
      </span>
    </th>
  )
}

// ---------------------------------------------------------------------------
// Lead Trend Chart (count-based, reusable for SF tabs)
// ---------------------------------------------------------------------------

function CountTrendChart({ data, color = '#22d3ee' }: { data: { date: string; count: number }[]; color?: string }) {
  if (!data.length) return <p className="text-sm text-gray-600 text-center py-8">No trend data</p>
  return (
    <ResponsiveContainer width="100%" height={220}>
      <AreaChart data={data} margin={{ top: 5, right: 5, bottom: 0, left: 5 }}>
        <defs>
          <linearGradient id={`grad-count-${color.replace('#', '')}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity={0.3} />
            <stop offset="100%" stopColor={color} stopOpacity={0.02} />
          </linearGradient>
        </defs>
        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
        <XAxis dataKey="date" tick={{ fontSize: 10, fill: '#6b7280' }} tickFormatter={(v) => {
          const d = new Date(v); return `${d.getMonth() + 1}/${d.getDate()}`
        }} />
        <YAxis tick={{ fontSize: 10, fill: '#6b7280' }} width={40} />
        <Tooltip
          contentStyle={{ background: '#0f172a', border: '1px solid #164e63', borderRadius: '12px', fontSize: '12px' }}
          labelFormatter={(v) => new Date(v).toLocaleDateString()}
          formatter={(v: number) => [formatNumber(v), 'Count']}
        />
        <Area type="monotone" dataKey="count" stroke={color} strokeWidth={2} fill={`url(#grad-count-${color.replace('#', '')})`} />
      </AreaChart>
    </ResponsiveContainer>
  )
}

// ===========================================================================
// TAB: Google Ads
// ===========================================================================

function GoogleAdsTab({ startDate, endDate }: { startDate: string; endDate: string }) {
  const [data, setData] = useState<GoogleSummary | null>(null)
  const [keywords, setKeywords] = useState<GoogleKeywordRow[]>([])
  const [searchTerms, setSearchTerms] = useState<GoogleSearchTermRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setLoading(true); setError(null)
    Promise.all([
      synthReportApi.getGoogleSummary(startDate, endDate),
      synthReportApi.getGoogleKeywords({ startDate, endDate }),
      synthReportApi.getGoogleSearchTerms({ startDate, endDate }),
    ])
      .then(([d, kw, st]) => { setData(d); setKeywords(kw.keywords); setSearchTerms(st.search_terms) })
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [startDate, endDate])

  if (loading) return <LoadingState />
  if (error) return <ErrorState message={error} />
  if (!data) return null
  const s = data.summary

  // Group conversion goals by category
  const goalsByCategory: Record<string, typeof data.conversion_goals> = {}
  for (const g of data.conversion_goals) {
    const cat = g.category || 'OTHER'
    if (!goalsByCategory[cat]) goalsByCategory[cat] = []
    goalsByCategory[cat].push(g)
  }

  const qsColor = (qs: number | null) => {
    if (qs == null) return 'text-gray-600'
    if (qs >= 8) return 'text-emerald-400'
    if (qs >= 5) return 'text-amber-400'
    return 'text-red-400'
  }

  return (
    <div className="space-y-5">
      {/* KPI Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
        <KPICard label="Spend" value={formatCurrency(s.spend)} icon={<DollarSign className="w-3.5 h-3.5" />} gradient="from-emerald-500 to-teal-600" />
        <KPICard label="Clicks" value={formatNumber(s.clicks)} icon={<MousePointerClick className="w-3.5 h-3.5" />} gradient="from-sky-500 to-cyan-600" />
        <KPICard label="Impressions" value={formatNumber(s.impressions)} icon={<Eye className="w-3.5 h-3.5" />} gradient="from-blue-500 to-indigo-600" />
        <KPICard label="CPC" value={formatCurrency(s.cpc)} icon={<TrendingUp className="w-3.5 h-3.5" />} gradient="from-purple-500 to-fuchsia-600" />
        <KPICard label="CTR" value={`${s.ctr.toFixed(2)}%`} icon={<Target className="w-3.5 h-3.5" />} gradient="from-amber-500 to-orange-500" />
        <KPICard label="ROAS" value={`${s.roas.toFixed(2)}x`} icon={<TrendingUp className="w-3.5 h-3.5" />} gradient="from-emerald-500 to-green-600" />
      </div>

      {/* Daily Spend Trend — full width */}
      <Section title="Daily Spend Trend">
        <SpendChart data={data.daily_trend} color="#3b82f6" />
      </Section>

      {/* Conversion Goals — full width expanded */}
      <Section title="Conversion Goals">
        {data.conversion_goals.length === 0 ? (
          <p className="text-sm text-gray-600 text-center py-8">No conversion data</p>
        ) : (
          <div className="space-y-4">
            {Object.entries(goalsByCategory).map(([cat, goals]) => (
              <div key={cat}>
                <div className="text-[10px] font-semibold text-cyan-500/70 uppercase tracking-widest mb-1.5">{cat.replace(/_/g, ' ')}</div>
                {goals.map((g) => {
                  const maxConv = Math.max(...data.conversion_goals.map(x => x.conversions), 1)
                  return (
                    <div key={g.name} className="flex items-center gap-3 py-1.5">
                      <div className="flex items-center gap-2 w-1/3 min-w-0">
                        {g.primary_for_goal && <div className="w-1.5 h-1.5 rounded-full bg-blue-400 shrink-0" />}
                        <span className="text-sm text-gray-300 truncate">{g.name}</span>
                      </div>
                      <div className="flex-1 h-6 rounded bg-navy-900/60 overflow-hidden">
                        <div className="h-full rounded flex items-center px-2" style={{
                          width: `${Math.max((g.conversions / maxConv) * 100, 2)}%`,
                          backgroundColor: '#3b82f633', borderLeft: '3px solid #3b82f6',
                        }}>
                          <span className="text-[11px] text-white font-medium">{formatNumber(g.conversions)}</span>
                        </div>
                      </div>
                      {g.value > 0 && <span className="text-xs text-gray-500 w-20 text-right">{formatCurrency(g.value)}</span>}
                    </div>
                  )
                })}
              </div>
            ))}
          </div>
        )}
      </Section>

      {/* Top Keywords */}
      {keywords.length > 0 && (
        <Section title="Top Keywords">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-navy-700/40">
                  {['Keyword', 'Match', 'QS', 'Clicks', 'Impr.', 'CTR', 'Cost', 'Conv.', 'CPA'].map(h => (
                    <th key={h} className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {keywords.map((k, i) => (
                  <tr key={i} className="border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors">
                    <td className="py-2 pr-4 text-gray-200 max-w-[200px] truncate">{k.keyword}</td>
                    <td className="py-2 pr-4 text-[10px] text-gray-500 uppercase">{k.match_type || '—'}</td>
                    <td className={`py-2 pr-4 text-xs font-semibold ${qsColor(k.quality_score)}`}>{k.quality_score ?? '—'}</td>
                    <td className="py-2 pr-4 text-gray-300">{formatNumber(k.clicks)}</td>
                    <td className="py-2 pr-4 text-gray-400">{formatNumber(k.impressions)}</td>
                    <td className="py-2 pr-4 text-gray-300">{k.ctr.toFixed(2)}%</td>
                    <td className="py-2 pr-4 text-white font-medium">{formatCurrency(k.cost)}</td>
                    <td className="py-2 pr-4 text-gray-300">{k.conversions > 0 ? k.conversions.toFixed(1) : '—'}</td>
                    <td className="py-2 pr-4 text-gray-300">{k.cpa > 0 ? formatCurrency(k.cpa) : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {/* Top Search Terms */}
      {searchTerms.length > 0 && (
        <Section title="Top Search Terms">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-navy-700/40">
                  {['Search Term', 'Clicks', 'Impr.', 'CTR', 'Cost', 'Conv.', 'CPA'].map(h => (
                    <th key={h} className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {searchTerms.map((t, i) => (
                  <tr key={i} className="border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors">
                    <td className="py-2 pr-4 text-gray-200 max-w-[280px] truncate">{t.search_term}</td>
                    <td className="py-2 pr-4 text-gray-300">{formatNumber(t.clicks)}</td>
                    <td className="py-2 pr-4 text-gray-400">{formatNumber(t.impressions)}</td>
                    <td className="py-2 pr-4 text-gray-300">{t.ctr.toFixed(2)}%</td>
                    <td className="py-2 pr-4 text-white font-medium">{formatCurrency(t.cost)}</td>
                    <td className="py-2 pr-4 text-gray-300">{t.conversions > 0 ? t.conversions.toFixed(1) : '—'}</td>
                    <td className="py-2 pr-4 text-gray-300">{t.cpa > 0 ? formatCurrency(t.cpa) : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {/* Campaign Table */}
      <Section title="Campaigns">
        {data.campaigns.length === 0 ? (
          <p className="text-sm text-gray-600 text-center py-6">No campaign data</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-navy-700/40">
                  {['Campaign', 'Status', 'Spend', 'Clicks', 'Impr.', 'CPC', 'CTR', 'Conv.', 'Value'].map(h => (
                    <th key={h} className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.campaigns.map((c) => (
                  <tr key={c.campaign_id} className="border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors">
                    <td className="py-2.5 pr-4 text-gray-200 font-medium max-w-[200px] truncate">{c.campaign_name}</td>
                    <td className="py-2.5 pr-4">{statusBadge(c.status)}</td>
                    <td className="py-2.5 pr-4 text-white font-medium">{formatCurrency(c.spend)}</td>
                    <td className="py-2.5 pr-4 text-gray-300">{formatNumber(c.clicks)}</td>
                    <td className="py-2.5 pr-4 text-gray-400">{formatNumber(c.impressions)}</td>
                    <td className="py-2.5 pr-4 text-gray-300">{formatCurrency(c.cpc)}</td>
                    <td className="py-2.5 pr-4 text-gray-300">{c.ctr.toFixed(2)}%</td>
                    <td className="py-2.5 pr-4 text-gray-300">{formatNumber(c.conversions)}</td>
                    <td className="py-2.5 pr-4 text-gray-300">{formatCurrency(c.conversion_value)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>
    </div>
  )
}

// ===========================================================================
// TAB: Meta Ads
// ===========================================================================

function MetaAdsTab({ startDate, endDate }: { startDate: string; endDate: string }) {
  const [data, setData] = useState<MetaSummary | null>(null)
  const [demographics, setDemographics] = useState<MetaDemographicsResponse | null>(null)
  const [creatives, setCreatives] = useState<MetaCreativeRow[]>([])
  const [rankings, setRankings] = useState<MetaQualityRankings | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setLoading(true); setError(null)
    Promise.all([
      synthReportApi.getMetaSummary(startDate, endDate),
      synthReportApi.getMetaDemographics({ startDate, endDate }),
      synthReportApi.getMetaCreatives({ startDate, endDate }),
      synthReportApi.getMetaQualityRankings(startDate, endDate),
    ])
      .then(([d, dem, cr, rk]) => { setData(d); setDemographics(dem); setCreatives(cr.creatives); setRankings(rk) })
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [startDate, endDate])

  if (loading) return <LoadingState />
  if (error) return <ErrorState message={error} />
  if (!data) return null
  const s = data.summary

  const rankingLabel = (key: string) => {
    if (key.includes('ABOVE')) return { text: 'Above Avg', color: 'text-emerald-400 bg-emerald-500/15 border-emerald-500/20' }
    if (key.includes('BELOW')) return { text: 'Below Avg', color: 'text-red-400 bg-red-500/15 border-red-500/20' }
    return { text: 'Average', color: 'text-amber-400 bg-amber-500/15 border-amber-500/20' }
  }

  return (
    <div className="space-y-5">
      {/* KPI Cards — 8 cards with reach */}
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-3">
        <KPICard label="Spend" value={formatCurrency(s.spend)} icon={<DollarSign className="w-3.5 h-3.5" />} gradient="from-emerald-500 to-teal-600" />
        <KPICard label="Leads" value={formatNumber(s.leads)} icon={<Users className="w-3.5 h-3.5" />} gradient="from-cyan-500 to-blue-600" />
        <KPICard label="Clicks" value={formatNumber(s.clicks)} icon={<MousePointerClick className="w-3.5 h-3.5" />} gradient="from-sky-500 to-cyan-600" />
        <KPICard label="Reach" value={formatNumber(s.reach)} icon={<Eye className="w-3.5 h-3.5" />} gradient="from-indigo-500 to-violet-600" />
        <KPICard label="CPL" value={formatCurrency(s.cpl)} icon={<Target className="w-3.5 h-3.5" />} gradient="from-purple-500 to-fuchsia-600" />
        <KPICard label="CPC" value={formatCurrency(s.cpc)} icon={<TrendingUp className="w-3.5 h-3.5" />} gradient="from-amber-500 to-orange-500" />
        <KPICard label="CTR" value={`${s.ctr.toFixed(2)}%`} icon={<Percent className="w-3.5 h-3.5" />} gradient="from-rose-500 to-pink-600" />
        <KPICard label="CPM" value={formatCurrency(s.cpm)} icon={<Megaphone className="w-3.5 h-3.5" />} gradient="from-gray-500 to-slate-600" />
      </div>

      {/* Daily Trend */}
      <Section title="Daily Spend Trend">
        <SpendChart data={data.daily_trend} color="#8b5cf6" />
      </Section>

      {/* Demographics — Age + Gender side by side */}
      {demographics && (demographics.age_breakdown.length > 0 || demographics.gender_breakdown.length > 0) && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {demographics.age_breakdown.length > 0 && (
            <Section title="Audience by Age">
              <div className="space-y-2">
                {demographics.age_breakdown.map((r) => {
                  const maxSpend = Math.max(...demographics.age_breakdown.map(a => a.spend), 1)
                  return (
                    <div key={r.age} className="flex items-center gap-3">
                      <span className="w-14 text-xs text-gray-400 text-right shrink-0">{r.age}</span>
                      <div className="flex-1 h-7 rounded bg-navy-900/60 overflow-hidden">
                        <div className="h-full rounded flex items-center px-2" style={{
                          width: `${Math.max((r.spend / maxSpend) * 100, 3)}%`,
                          backgroundColor: '#8b5cf633', borderLeft: '3px solid #8b5cf6',
                        }}>
                          <span className="text-[11px] text-white font-medium">{formatCurrency(r.spend)}</span>
                        </div>
                      </div>
                      <span className="text-[10px] text-gray-500 w-16 text-right">{formatNumber(r.clicks)} clicks</span>
                    </div>
                  )
                })}
              </div>
            </Section>
          )}
          {demographics.gender_breakdown.length > 0 && (
            <Section title="Audience by Gender">
              <div className="space-y-3">
                {demographics.gender_breakdown.map((r) => {
                  const totalSpend = demographics.gender_breakdown.reduce((sum, g) => sum + g.spend, 0) || 1
                  const pct = ((r.spend / totalSpend) * 100).toFixed(1)
                  const colors: Record<string, string> = { male: '#3b82f6', female: '#ec4899', unknown: '#6b7280' }
                  const color = colors[r.gender?.toLowerCase() || ''] || '#6b7280'
                  return (
                    <div key={r.gender} className="flex items-center gap-3">
                      <span className="w-20 text-xs text-gray-300 capitalize">{r.gender || 'Unknown'}</span>
                      <div className="flex-1 h-8 rounded bg-navy-900/60 overflow-hidden">
                        <div className="h-full rounded flex items-center px-3" style={{
                          width: `${Math.max(parseFloat(pct), 3)}%`,
                          backgroundColor: color + '33', borderLeft: `3px solid ${color}`,
                        }}>
                          <span className="text-xs text-white font-semibold">{pct}%</span>
                          <span className="text-[10px] text-gray-400 ml-2">{formatCurrency(r.spend)}</span>
                        </div>
                      </div>
                    </div>
                  )
                })}
              </div>
            </Section>
          )}
        </div>
      )}

      {/* Creative Performance */}
      {creatives.length > 0 && (
        <Section title="Top Creatives by Spend">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {creatives.map((c) => (
              <div key={c.ad_id} className="flex gap-3 p-3 rounded-xl bg-navy-900/50 border border-navy-700/20 hover:border-cyan-500/20 transition-colors">
                {c.thumbnail_url ? (
                  <img src={c.thumbnail_url} alt="" className="w-16 h-16 rounded-lg object-cover shrink-0" />
                ) : (
                  <div className="w-16 h-16 rounded-lg bg-navy-800/80 flex items-center justify-center shrink-0">
                    <Megaphone className="w-6 h-6 text-gray-600" />
                  </div>
                )}
                <div className="min-w-0 flex-1">
                  <p className="text-sm text-gray-200 font-medium truncate">{c.ad_name}</p>
                  {c.headline && <p className="text-[11px] text-gray-500 truncate mt-0.5">{c.headline}</p>}
                  <div className="flex gap-3 mt-2 text-[10px]">
                    <span className="text-white font-semibold">{formatCurrency(c.spend)}</span>
                    <span className="text-gray-400">{formatNumber(c.clicks)} clicks</span>
                    <span className="text-gray-400">{c.ctr.toFixed(2)}% CTR</span>
                    {c.leads > 0 && <span className="text-cyan-400">{c.leads} leads</span>}
                    {c.cpl > 0 && <span className="text-gray-500">CPL {formatCurrency(c.cpl)}</span>}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </Section>
      )}

      {/* Quality Rankings */}
      {rankings && (Object.keys(rankings.quality).length > 0 || Object.keys(rankings.engagement).length > 0) && (
        <Section title="Ad Quality Rankings">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            {[
              { label: 'Quality', data: rankings.quality },
              { label: 'Engagement', data: rankings.engagement },
              { label: 'Conversion', data: rankings.conversion },
            ].map(({ label, data: dist }) => (
              <div key={label}>
                <p className="text-[11px] text-gray-500 uppercase tracking-wider mb-2">{label}</p>
                <div className="space-y-1.5">
                  {Object.entries(dist).map(([key, count]) => {
                    const { text, color } = rankingLabel(key)
                    return (
                      <div key={key} className="flex items-center justify-between">
                        <span className={`px-2 py-0.5 rounded text-[10px] font-semibold border ${color}`}>{text}</span>
                        <span className="text-xs text-gray-400">{count} ads</span>
                      </div>
                    )
                  })}
                </div>
              </div>
            ))}
          </div>
        </Section>
      )}

      {/* Campaign Table */}
      <Section title="Campaigns">
        {data.campaigns.length === 0 ? (
          <p className="text-sm text-gray-600 text-center py-6">No campaign data</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-navy-700/40">
                  {['Campaign', 'Status', 'Objective', 'Spend', 'Clicks', 'Impr.', 'Leads', 'CPC', 'CTR', 'CPL'].map(h => (
                    <th key={h} className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.campaigns.map((c) => (
                  <tr key={c.campaign_id} className="border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors">
                    <td className="py-2.5 pr-4 text-gray-200 font-medium max-w-[180px] truncate">{c.campaign_name}</td>
                    <td className="py-2.5 pr-4">{statusBadge(c.status)}</td>
                    <td className="py-2.5 pr-4 text-[11px] text-gray-500 uppercase">{c.objective || '—'}</td>
                    <td className="py-2.5 pr-4 text-white font-medium">{formatCurrency(c.spend)}</td>
                    <td className="py-2.5 pr-4 text-gray-300">{formatNumber(c.clicks)}</td>
                    <td className="py-2.5 pr-4 text-gray-400">{formatNumber(c.impressions)}</td>
                    <td className="py-2.5 pr-4 text-cyan-300 font-medium">{formatNumber(c.leads)}</td>
                    <td className="py-2.5 pr-4 text-gray-300">{formatCurrency(c.cpc)}</td>
                    <td className="py-2.5 pr-4 text-gray-300">{c.ctr.toFixed(2)}%</td>
                    <td className="py-2.5 pr-4 text-gray-300">{formatCurrency(c.cpl)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>
    </div>
  )
}

// ===========================================================================
// TAB: SF Leads
// ===========================================================================

function SFLeadsTab({ startDate, endDate }: { startDate: string; endDate: string }) {
  const navigate = useNavigate()
  const [summary, setSummary] = useState<SFLeadsSummary | null>(null)
  const [leads, setLeads] = useState<SFLeadsListResponse | null>(null)
  const [breakdown, setBreakdown] = useState<SourceBreakdownResponse | null>(null)
  const [filterOptions, setFilterOptions] = useState<SFFilterOptions | null>(null)
  const [trend, setTrend] = useState<SFTrendResponse | null>(null)
  const [ownerBreakdown, setOwnerBreakdown] = useState<SFOwnerBreakdownResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [page, setPage] = useState(1)
  // Filters
  const [sourceGroup, setSourceGroup] = useState<string>('')
  const [stage, setStage] = useState<string>('')
  const [owner, setOwner] = useState<string>('')
  // Sort
  const [sortBy, setSortBy] = useState('created_date')
  const [sortDir, setSortDir] = useState('desc')

  const filterParams = { sourceGroup: sourceGroup || undefined, stage: stage || undefined, owner: owner || undefined }

  const loadData = useCallback(() => {
    setLoading(true); setError(null)
    Promise.all([
      synthReportApi.getSFLeadsSummary(startDate, endDate),
      synthReportApi.getSFLeadsList({ startDate, endDate, ...filterParams, sortBy, sortDir, page: 1, pageSize: 25 }),
      synthReportApi.getSFLeadsSourceBreakdown(startDate, endDate),
      synthReportApi.getSFLeadsFilterOptions(startDate, endDate),
      synthReportApi.getSFLeadsTrend({ startDate, endDate, ...filterParams }),
      synthReportApi.getSFLeadsOwnerBreakdown({ startDate, endDate, sourceGroup: filterParams.sourceGroup, stage: filterParams.stage }),
    ])
      .then(([s, l, b, fo, t, ob]) => { setSummary(s); setLeads(l); setBreakdown(b); setFilterOptions(fo); setTrend(t); setOwnerBreakdown(ob); setPage(1) })
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [startDate, endDate, sourceGroup, stage, owner, sortBy, sortDir])

  useEffect(() => { loadData() }, [loadData])

  const loadPage = useCallback((p: number) => {
    synthReportApi.getSFLeadsList({ startDate, endDate, ...filterParams, sortBy, sortDir, page: p, pageSize: 25 })
      .then(l => { setLeads(l); setPage(p) })
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [startDate, endDate, sourceGroup, stage, owner, sortBy, sortDir])

  const handleSort = (field: string) => {
    if (sortBy === field) { setSortDir(d => d === 'asc' ? 'desc' : 'asc') }
    else { setSortBy(field); setSortDir('desc') }
  }

  const hasFilters = !!(sourceGroup || stage || owner)

  if (loading) return <LoadingState />
  if (error) return <ErrorState message={error} />
  if (!summary) return null

  const FUNNEL_STAGES = ['new', 'pending_vob', 'viable_vob', 'pitched', 'admitted'] as const
  const cm = summary.conversion_metrics

  return (
    <div className="space-y-5">
      {/* Unmapped warning banner */}
      {summary.unmapped_count > 0 && (
        <div className="flex items-center gap-3 px-4 py-3 rounded-xl bg-amber-500/10 border border-amber-500/25">
          <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0" />
          <p className="text-sm text-amber-200/90 flex-1">
            <span className="font-semibold">{summary.unmapped_count} records</span> have unmapped stages. Configure stage mapping for accurate funnel data.
          </p>
          <button onClick={() => navigate('/saas/settings?tab=mappings')} className="text-xs font-semibold text-amber-400 hover:text-amber-300 whitespace-nowrap transition-colors">
            Configure Mapping →
          </button>
        </div>
      )}

      {/* KPI Cards — 6 cards */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
        <KPICard label="Total Leads" value={formatNumber(summary.total_leads)} icon={<Users className="w-3.5 h-3.5" />} gradient="from-cyan-500 to-blue-600" />
        <KPICard label="VOB Rate" value={`${cm.vob_rate.toFixed(1)}%`} icon={<Percent className="w-3.5 h-3.5" />} gradient="from-amber-500 to-yellow-600" />
        <KPICard label="Viable Rate" value={`${cm.viable_rate.toFixed(1)}%`} icon={<TrendingUp className="w-3.5 h-3.5" />} gradient="from-cyan-500 to-teal-600" />
        <KPICard label="Admit Rate" value={`${cm.admit_rate.toFixed(1)}%`} icon={<Target className="w-3.5 h-3.5" />} gradient="from-purple-500 to-fuchsia-600" />
        <KPICard label="Admitted" value={formatNumber(summary.funnel.find(f => f.stage === 'admitted')?.count || 0)} icon={<CheckCircle2 className="w-3.5 h-3.5" />} gradient="from-emerald-500 to-green-600" />
        {summary.unmapped_count > 0 ? (
          <div className="cursor-pointer" onClick={() => navigate('/saas/settings?tab=mappings')}>
            <KPICard label="Unmapped" value={formatNumber(summary.unmapped_count)} sub="Click to configure" icon={<Search className="w-3.5 h-3.5" />} gradient="from-amber-500 to-orange-600" />
          </div>
        ) : (
          <KPICard label="Pending VOB" value={formatNumber(summary.funnel.find(f => f.stage === 'pending_vob')?.count || 0)} icon={<Activity className="w-3.5 h-3.5" />} gradient="from-yellow-500 to-amber-600" />
        )}
      </div>

      {/* Filter Bar */}
      {filterOptions && (
        <div className="flex flex-wrap items-center gap-3 px-4 py-3 rounded-xl bg-navy-800/60 border border-navy-700/30">
          <Filter className="w-4 h-4 text-gray-500 shrink-0" />
          <select value={sourceGroup} onChange={e => setSourceGroup(e.target.value)} className="bg-navy-900/80 border border-navy-600/30 rounded-lg px-3 py-1.5 text-xs text-gray-300 focus:border-cyan-500/50 focus:outline-none">
            <option value="">All Sources</option>
            {filterOptions.source_groups.map(g => <option key={g.value} value={g.value}>{g.label}</option>)}
          </select>
          <select value={stage} onChange={e => setStage(e.target.value)} className="bg-navy-900/80 border border-navy-600/30 rounded-lg px-3 py-1.5 text-xs text-gray-300 focus:border-cyan-500/50 focus:outline-none">
            <option value="">All Stages</option>
            {filterOptions.funnel_stages.map(s => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
          <select value={owner} onChange={e => setOwner(e.target.value)} className="bg-navy-900/80 border border-navy-600/30 rounded-lg px-3 py-1.5 text-xs text-gray-300 focus:border-cyan-500/50 focus:outline-none">
            <option value="">All Owners</option>
            {filterOptions.owners.map(o => <option key={o} value={o}>{o}</option>)}
          </select>
          {hasFilters && (
            <button onClick={() => { setSourceGroup(''); setStage(''); setOwner('') }} className="flex items-center gap-1 text-xs text-gray-400 hover:text-cyan-300 transition-colors">
              <X className="w-3 h-3" /> Clear
            </button>
          )}
        </div>
      )}

      {/* Daily Trend */}
      {trend && trend.daily.length > 0 && (
        <Section title="New Leads Per Day">
          <CountTrendChart data={trend.daily} color="#22d3ee" />
        </Section>
      )}

      {/* Funnel */}
      <Section title="Lead Funnel">
        <FunnelViz stages={summary.funnel} />
      </Section>

      {/* Source Breakdown */}
      {breakdown && breakdown.breakdown.length > 0 && (
        <Section title="Lead Source Breakdown">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-navy-700/40">
                  <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Source</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Total</th>
                  {FUNNEL_STAGES.map(s => (
                    <th key={s} className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">
                      {STAGE_LABELS[s] || s}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {breakdown.breakdown.map((row) => (
                  <tr key={row.group_name} className="border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors cursor-pointer" onClick={() => setSourceGroup(row.group_name)}>
                    <td className="py-2.5 pr-4 text-gray-200 font-medium">{row.group_label}</td>
                    <td className="py-2.5 pr-4 text-right text-white font-semibold">{row.total}</td>
                    {FUNNEL_STAGES.map(s => (
                      <td key={s} className="py-2.5 pr-4 text-right text-gray-400">{row[s] || 0}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {/* Owner Breakdown */}
      {ownerBreakdown && ownerBreakdown.breakdown.length > 0 && (
        <Section title="Owner Breakdown">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-navy-700/40">
                  <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Owner</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Total</th>
                  {FUNNEL_STAGES.map(s => (
                    <th key={s} className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">
                      {STAGE_LABELS[s] || s}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {ownerBreakdown.breakdown.map((row) => (
                  <tr key={row.owner_name} className="border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors cursor-pointer" onClick={() => setOwner(row.owner_name)}>
                    <td className="py-2.5 pr-4 text-gray-200 font-medium">{row.owner_name}</td>
                    <td className="py-2.5 pr-4 text-right text-white font-semibold">{row.total}</td>
                    {FUNNEL_STAGES.map(s => (
                      <td key={s} className="py-2.5 pr-4 text-right text-gray-400">{(row as unknown as Record<string, number>)[s] || 0}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {/* Lead List — enhanced */}
      <Section title="Leads">
        {!leads || leads.leads.length === 0 ? (
          <p className="text-sm text-gray-600 text-center py-6">No leads in this period</p>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-navy-700/40">
                    <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Name</th>
                    <SortHeader label="Owner" field="owner_name" sortBy={sortBy} sortDir={sortDir} onSort={handleSort} />
                    <SortHeader label="Stage" field="stage_status" sortBy={sortBy} sortDir={sortDir} onSort={handleSort} />
                    <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Funnel</th>
                    <SortHeader label="Source" field="lead_source" sortBy={sortBy} sortDir={sortDir} onSort={handleSort} />
                    <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Company</th>
                    <SortHeader label="Created" field="created_date" sortBy={sortBy} sortDir={sortDir} onSort={handleSort} />
                    <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Days</th>
                  </tr>
                </thead>
                <tbody>
                  {leads.leads.map((l) => (
                    <tr key={l.id} className="border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors">
                      <td className="py-2 pr-4 text-gray-200">{l.name || '—'}</td>
                      <td className="py-2 pr-4 text-gray-400 text-xs">{l.owner_name || '—'}</td>
                      <td className="py-2 pr-4 text-gray-300 text-xs">{l.stage_status || '—'}</td>
                      <td className="py-2 pr-4"><StageBadge stage={l.funnel_stage} /></td>
                      <td className="py-2 pr-4 text-gray-400 text-xs">{l.lead_source || '—'}</td>
                      <td className="py-2 pr-4 text-gray-400 text-xs max-w-[120px] truncate">{l.company || '—'}</td>
                      <td className="py-2 pr-4 text-gray-500 text-xs">{formatDate(l.created_date)}</td>
                      <td className="py-2 pr-4 text-gray-500 text-xs">{l.days_since_created != null ? `${l.days_since_created}d` : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination page={page} pageSize={25} total={leads.total} onPage={loadPage} />
          </>
        )}
      </Section>
    </div>
  )
}

// ===========================================================================
// TAB: SF Opportunities
// ===========================================================================

function SFOppsTab({ startDate, endDate }: { startDate: string; endDate: string }) {
  const navigate = useNavigate()
  const [summary, setSummary] = useState<SFOppsSummary | null>(null)
  const [opps, setOpps] = useState<SFOppsListResponse | null>(null)
  const [breakdown, setBreakdown] = useState<OppSourceBreakdownResponse | null>(null)
  const [filterOptions, setFilterOptions] = useState<SFFilterOptions | null>(null)
  const [trend, setTrend] = useState<SFTrendResponse | null>(null)
  const [ownerBreakdown, setOwnerBreakdown] = useState<SFOppOwnerBreakdownResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [page, setPage] = useState(1)
  const [sourceGroup, setSourceGroup] = useState<string>('')
  const [stage, setStage] = useState<string>('')
  const [owner, setOwner] = useState<string>('')
  const [sortBy, setSortBy] = useState('created_date')
  const [sortDir, setSortDir] = useState('desc')

  const filterParams = { sourceGroup: sourceGroup || undefined, stage: stage || undefined, owner: owner || undefined }

  const loadData = useCallback(() => {
    setLoading(true); setError(null)
    Promise.all([
      synthReportApi.getSFOppsSummary(startDate, endDate),
      synthReportApi.getSFOppsList({ startDate, endDate, ...filterParams, sortBy, sortDir, page: 1, pageSize: 25 }),
      synthReportApi.getSFOppsSourceBreakdown(startDate, endDate),
      synthReportApi.getSFOppsFilterOptions(startDate, endDate),
      synthReportApi.getSFOppsTrend({ startDate, endDate, ...filterParams }),
      synthReportApi.getSFOppsOwnerBreakdown({ startDate, endDate, sourceGroup: filterParams.sourceGroup, stage: filterParams.stage }),
    ])
      .then(([s, o, b, fo, t, ob]) => { setSummary(s); setOpps(o); setBreakdown(b); setFilterOptions(fo); setTrend(t); setOwnerBreakdown(ob); setPage(1) })
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [startDate, endDate, sourceGroup, stage, owner, sortBy, sortDir])

  useEffect(() => { loadData() }, [loadData])

  const loadPage = useCallback((p: number) => {
    synthReportApi.getSFOppsList({ startDate, endDate, ...filterParams, sortBy, sortDir, page: p, pageSize: 25 })
      .then(o => { setOpps(o); setPage(p) })
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [startDate, endDate, sourceGroup, stage, owner, sortBy, sortDir])

  const handleSort = (field: string) => {
    if (sortBy === field) { setSortDir(d => d === 'asc' ? 'desc' : 'asc') }
    else { setSortBy(field); setSortDir('desc') }
  }

  const hasFilters = !!(sourceGroup || stage || owner)

  if (loading) return <LoadingState />
  if (error) return <ErrorState message={error} />
  if (!summary) return null

  const FUNNEL_STAGES = ['new', 'pending_vob', 'viable_vob', 'pitched', 'admitted'] as const
  const cm = summary.conversion_metrics
  const admitted = summary.funnel.find(f => f.stage === 'admitted')

  return (
    <div className="space-y-5">
      {/* Unmapped warning banner */}
      {summary.unmapped_count > 0 && (
        <div className="flex items-center gap-3 px-4 py-3 rounded-xl bg-amber-500/10 border border-amber-500/25">
          <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0" />
          <p className="text-sm text-amber-200/90 flex-1">
            <span className="font-semibold">{summary.unmapped_count} records</span> have unmapped stages.
          </p>
          <button onClick={() => navigate('/saas/settings?tab=mappings')} className="text-xs font-semibold text-amber-400 hover:text-amber-300 whitespace-nowrap transition-colors">
            Configure Mapping →
          </button>
        </div>
      )}

      {/* KPI Cards — 6 cards */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
        <KPICard label="Total Opps" value={formatNumber(summary.total_opportunities)} icon={<Users className="w-3.5 h-3.5" />} gradient="from-cyan-500 to-blue-600" />
        <KPICard label="Pipeline" value={formatCurrency(cm.pipeline_value)} icon={<Activity className="w-3.5 h-3.5" />} gradient="from-amber-500 to-yellow-600" />
        <KPICard label="Win Rate" value={`${cm.win_rate.toFixed(1)}%`} icon={<Target className="w-3.5 h-3.5" />} gradient="from-purple-500 to-fuchsia-600" />
        <KPICard label="Avg Deal" value={formatCurrency(cm.avg_deal_size)} icon={<TrendingUp className="w-3.5 h-3.5" />} gradient="from-cyan-500 to-teal-600" />
        <KPICard label="Won" value={formatNumber(admitted?.count || 0)} sub={admitted?.amount ? formatCurrency(admitted.amount) : undefined} icon={<CheckCircle2 className="w-3.5 h-3.5" />} gradient="from-emerald-500 to-green-600" />
        <KPICard label="Total Amount" value={formatCurrency(summary.total_amount)} icon={<DollarSign className="w-3.5 h-3.5" />} gradient="from-emerald-500 to-teal-600" />
      </div>

      {/* Filter Bar */}
      {filterOptions && (
        <div className="flex flex-wrap items-center gap-3 px-4 py-3 rounded-xl bg-navy-800/60 border border-navy-700/30">
          <Filter className="w-4 h-4 text-gray-500 shrink-0" />
          <select value={sourceGroup} onChange={e => setSourceGroup(e.target.value)} className="bg-navy-900/80 border border-navy-600/30 rounded-lg px-3 py-1.5 text-xs text-gray-300 focus:border-cyan-500/50 focus:outline-none">
            <option value="">All Sources</option>
            {filterOptions.source_groups.map(g => <option key={g.value} value={g.value}>{g.label}</option>)}
          </select>
          <select value={stage} onChange={e => setStage(e.target.value)} className="bg-navy-900/80 border border-navy-600/30 rounded-lg px-3 py-1.5 text-xs text-gray-300 focus:border-cyan-500/50 focus:outline-none">
            <option value="">All Stages</option>
            {filterOptions.funnel_stages.map(s => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
          <select value={owner} onChange={e => setOwner(e.target.value)} className="bg-navy-900/80 border border-navy-600/30 rounded-lg px-3 py-1.5 text-xs text-gray-300 focus:border-cyan-500/50 focus:outline-none">
            <option value="">All Owners</option>
            {filterOptions.owners.map(o => <option key={o} value={o}>{o}</option>)}
          </select>
          {hasFilters && (
            <button onClick={() => { setSourceGroup(''); setStage(''); setOwner('') }} className="flex items-center gap-1 text-xs text-gray-400 hover:text-cyan-300 transition-colors">
              <X className="w-3 h-3" /> Clear
            </button>
          )}
        </div>
      )}

      {/* Daily Trend */}
      {trend && trend.daily.length > 0 && (
        <Section title="New Opportunities Per Day">
          <CountTrendChart data={trend.daily} color="#10b981" />
        </Section>
      )}

      {/* Funnel with amounts */}
      <Section title="Opportunity Funnel">
        <FunnelViz stages={summary.funnel} showAmounts />
      </Section>

      {/* Source Breakdown */}
      {breakdown && breakdown.breakdown.length > 0 && (
        <Section title="Source Breakdown">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-navy-700/40">
                  <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Source</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Count</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Amount</th>
                  {FUNNEL_STAGES.map(s => (
                    <th key={s} className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">
                      {STAGE_LABELS[s] || s}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {breakdown.breakdown.map((row) => (
                  <tr key={row.group_name} className="border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors cursor-pointer" onClick={() => setSourceGroup(row.group_name)}>
                    <td className="py-2.5 pr-4 text-gray-200 font-medium">{row.group_label}</td>
                    <td className="py-2.5 pr-4 text-right text-white font-semibold">{row.total_count}</td>
                    <td className="py-2.5 pr-4 text-right text-emerald-400">{formatCurrency(row.total_amount)}</td>
                    {FUNNEL_STAGES.map(s => (
                      <td key={s} className="py-2.5 pr-4 text-right text-gray-400">{row.stages[s]?.count || 0}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {/* Owner Breakdown */}
      {ownerBreakdown && ownerBreakdown.breakdown.length > 0 && (
        <Section title="Owner Breakdown">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-navy-700/40">
                  <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Owner</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Count</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Amount</th>
                  {FUNNEL_STAGES.map(s => (
                    <th key={s} className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">
                      {STAGE_LABELS[s] || s}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {ownerBreakdown.breakdown.map((row) => (
                  <tr key={row.owner_name} className="border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors cursor-pointer" onClick={() => setOwner(row.owner_name)}>
                    <td className="py-2.5 pr-4 text-gray-200 font-medium">{row.owner_name}</td>
                    <td className="py-2.5 pr-4 text-right text-white font-semibold">{row.total_count}</td>
                    <td className="py-2.5 pr-4 text-right text-emerald-400">{formatCurrency(row.total_amount)}</td>
                    {FUNNEL_STAGES.map(s => (
                      <td key={s} className="py-2.5 pr-4 text-right text-gray-400">{row.stages[s]?.count || 0}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {/* Opportunity List — enhanced */}
      <Section title="Opportunities">
        {!opps || opps.opportunities.length === 0 ? (
          <p className="text-sm text-gray-600 text-center py-6">No opportunities in this period</p>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-navy-700/40">
                    <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Name</th>
                    <SortHeader label="Owner" field="owner_name" sortBy={sortBy} sortDir={sortDir} onSort={handleSort} />
                    <SortHeader label="Stage" field="stage_name" sortBy={sortBy} sortDir={sortDir} onSort={handleSort} />
                    <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Funnel</th>
                    <SortHeader label="Amount" field="amount" sortBy={sortBy} sortDir={sortDir} onSort={handleSort} />
                    <SortHeader label="Source" field="lead_source" sortBy={sortBy} sortDir={sortDir} onSort={handleSort} />
                    <SortHeader label="Close" field="close_date" sortBy={sortBy} sortDir={sortDir} onSort={handleSort} />
                    <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Days</th>
                    <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {opps.opportunities.map((o) => (
                    <tr key={o.id} className="border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors">
                      <td className="py-2 pr-4 text-gray-200 max-w-[180px] truncate">{o.name}</td>
                      <td className="py-2 pr-4 text-gray-400 text-xs">{o.owner_name || '—'}</td>
                      <td className="py-2 pr-4 text-gray-300 text-xs">{o.stage_name || '—'}</td>
                      <td className="py-2 pr-4"><StageBadge stage={o.funnel_stage} /></td>
                      <td className="py-2 pr-4 text-white font-medium">{o.amount != null ? formatCurrency(o.amount) : '—'}</td>
                      <td className="py-2 pr-4 text-gray-400 text-xs">{o.lead_source || '—'}</td>
                      <td className="py-2 pr-4 text-gray-500 text-xs">{formatDate(o.close_date)}</td>
                      <td className="py-2 pr-4 text-gray-500 text-xs">{o.days_to_close != null ? `${o.days_to_close}d` : '—'}</td>
                      <td className="py-2 pr-4">
                        {o.is_won ? <span className="text-emerald-400 text-xs font-semibold">Won</span> : o.is_closed ? <span className="text-red-400 text-xs">Lost</span> : <span className="text-amber-400 text-xs">Open</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination page={page} pageSize={25} total={opps.total} onPage={loadPage} />
          </>
        )}
      </Section>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Loading / Error states
// ---------------------------------------------------------------------------

function LoadingState() {
  return (
    <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border border-cyan-500/20 p-12 text-center">
      <div className="w-10 h-10 rounded-full border-3 border-cyan-500/30 border-t-cyan-400 animate-spin mx-auto mb-3" />
      <p className="text-cyan-100/70 text-sm">Loading...</p>
    </div>
  )
}

function ErrorState({ message }: { message: string }) {
  return (
    <div className="bg-red-500/10 border border-red-500/30 rounded-2xl px-5 py-4 text-red-300 text-sm">{message}</div>
  )
}

// ===========================================================================
// Tab definitions
// ===========================================================================

type TabKey = 'google_ads' | 'meta_ads' | 'sf_leads' | 'sf_opportunities'

const TAB_META: Record<TabKey, { label: string; icon: React.ReactNode; color: string }> = {
  google_ads: { label: 'Google Ads', icon: <BarChart3 className="w-4 h-4" />, color: '#3b82f6' },
  meta_ads: { label: 'Meta Ads', icon: <Megaphone className="w-4 h-4" />, color: '#8b5cf6' },
  sf_leads: { label: 'SF Leads', icon: <Users className="w-4 h-4" />, color: '#22d3ee' },
  sf_opportunities: { label: 'SF Opps', icon: <DollarSign className="w-4 h-4" />, color: '#10b981' },
}

// ===========================================================================
// Main Page
// ===========================================================================

export function SynthReport() {
  const navigate = useNavigate()
  const reportRef = useRef<HTMLDivElement>(null)

  const [startDate, setStartDate] = useState(daysAgo(29))
  const [endDate, setEndDate] = useState(isoDate(TODAY))
  const [tabs, setTabs] = useState<AvailableTabs | null>(null)
  const [activeTab, setActiveTab] = useState<TabKey | null>(null)
  const [loadingTabs, setLoadingTabs] = useState(true)
  const [downloadingPdf, setDownloadingPdf] = useState(false)

  // Load available tabs
  useEffect(() => {
    setLoadingTabs(true)
    synthReportApi.getAvailableTabs()
      .then((t) => {
        setTabs(t)
        // Auto-select first available tab
        const order: TabKey[] = ['google_ads', 'meta_ads', 'sf_leads', 'sf_opportunities']
        const first = order.find(k => t[k])
        if (first) setActiveTab(first)
      })
      .catch(() => setTabs(null))
      .finally(() => setLoadingTabs(false))
  }, [])

  const availableTabKeys = tabs
    ? (['google_ads', 'meta_ads', 'sf_leads', 'sf_opportunities'] as TabKey[]).filter(k => tabs[k])
    : []

  const downloadPdf = useCallback(async () => {
    if (!reportRef.current) return
    setDownloadingPdf(true)
    try {
      const { toPng } = await import('html-to-image')
      const { default: jsPDF } = await import('jspdf')
      const dataUrl = await toPng(reportRef.current, { pixelRatio: 2, backgroundColor: '#0f172a' })
      const img = await new Promise<HTMLImageElement>((resolve, reject) => {
        const i = new Image(); i.onload = () => resolve(i); i.onerror = reject; i.src = dataUrl
      })
      const pdf = new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'a4' })
      const pdfW = pdf.internal.pageSize.getWidth()
      const pdfH = pdf.internal.pageSize.getHeight()
      const imgH = pdfW * (img.height / img.width)
      if (imgH <= pdfH) {
        pdf.addImage(dataUrl, 'PNG', 0, 0, pdfW, imgH)
      } else {
        const srcCanvas = document.createElement('canvas')
        srcCanvas.width = img.width; srcCanvas.height = img.height
        srcCanvas.getContext('2d')!.drawImage(img, 0, 0)
        const pageHeightPx = img.width * (pdfH / pdfW)
        let offsetY = 0; let page = 0
        while (offsetY < img.height) {
          if (page > 0) pdf.addPage()
          const sliceH = Math.min(pageHeightPx, img.height - offsetY)
          const slice = document.createElement('canvas')
          slice.width = img.width; slice.height = sliceH
          slice.getContext('2d')!.drawImage(srcCanvas, 0, offsetY, img.width, sliceH, 0, 0, img.width, sliceH)
          pdf.addImage(slice.toDataURL('image/png'), 'PNG', 0, 0, pdfW, pdfW * (sliceH / img.width))
          offsetY += sliceH; page++
        }
      }
      pdf.save(`SynthReport_${activeTab}_${startDate}_${endDate}.pdf`)
    } catch (err) {
      console.error('PDF generation failed', err)
    } finally {
      setDownloadingPdf(false)
    }
  }, [startDate, endDate, activeTab])

  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-900 via-navy-800 to-navy-900">
      {/* Background glows */}
      <div className="fixed inset-0 overflow-hidden pointer-events-none">
        <div className="absolute top-20 -left-20 w-96 h-96 bg-cyan-500/5 rounded-full blur-3xl" />
        <div className="absolute bottom-20 -right-20 w-96 h-96 bg-purple-500/5 rounded-full blur-3xl" />
      </div>

      {/* Header */}
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-50 shadow-lg shadow-cyan-500/5">
        <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/30 to-transparent" />
        <div className="max-w-screen-2xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-4">
            <button onClick={() => navigate(-1)} className="flex items-center gap-1.5 px-3 py-1.5 text-sm text-gray-400 hover:text-cyan-300 bg-navy-800/50 hover:bg-navy-700/50 border border-navy-600/30 hover:border-cyan-500/30 rounded-xl transition-all duration-200">
              <ArrowLeft className="w-4 h-4" /> Back
            </button>
            <div className="flex items-center gap-2.5">
              <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-violet-500 to-purple-700 flex items-center justify-center shadow-lg shadow-purple-500/20">
                <BarChart3 className="w-5 h-5 text-white" />
              </div>
              <div>
                <h1 className="text-lg font-bold text-transparent bg-gradient-to-r from-white via-cyan-100 to-blue-100 bg-clip-text">SynthReport</h1>
                <p className="text-xs text-cyan-500/70 font-medium">Executive Performance Dashboard</p>
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={downloadPdf}
              disabled={downloadingPdf || loadingTabs}
              className="flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium text-cyan-300 hover:text-white bg-cyan-500/10 hover:bg-cyan-500/20 border border-cyan-500/30 hover:border-cyan-400/60 rounded-xl transition-all duration-200 disabled:opacity-40 disabled:cursor-not-allowed"
            >
              {downloadingPdf ? <RefreshCw className="w-4 h-4 animate-spin" /> : <Download className="w-4 h-4" />}
              {downloadingPdf ? 'Generating...' : 'PDF'}
            </button>
            <ProfileButton />
          </div>
        </div>
        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent" />
      </header>

      <div ref={reportRef} className="max-w-screen-2xl mx-auto px-6 py-6 space-y-5 relative">

        {/* Controls: Date range */}
        <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border border-cyan-500/15 px-5 py-3.5">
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
              <input type="date" className="px-3 py-1.5 bg-navy-900/80 border border-cyan-500/20 text-white text-xs rounded-xl focus:border-cyan-500/50 focus:outline-none transition-all" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
              <span className="text-cyan-500/40 text-xs">to</span>
              <input type="date" className="px-3 py-1.5 bg-navy-900/80 border border-cyan-500/20 text-white text-xs rounded-xl focus:border-cyan-500/50 focus:outline-none transition-all" value={endDate} onChange={(e) => setEndDate(e.target.value)} />
            </div>
          </div>
        </div>

        {/* Loading state for tabs */}
        {loadingTabs && <LoadingState />}

        {/* No data state */}
        {!loadingTabs && availableTabKeys.length === 0 && (
          <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border border-cyan-500/20 p-12 text-center">
            <BarChart3 className="w-12 h-12 text-gray-600 mx-auto mb-3" />
            <p className="text-gray-400 font-medium">No data sources connected</p>
            <p className="text-gray-600 text-sm mt-1">Connect Google Ads, Meta Ads, or Salesforce to see your reports</p>
          </div>
        )}

        {/* Tab Bar */}
        {!loadingTabs && availableTabKeys.length > 0 && (
          <>
            <div className="flex items-center gap-1 bg-navy-900/60 rounded-2xl p-1 border border-cyan-500/10">
              {availableTabKeys.map((key) => {
                const meta = TAB_META[key]
                const isActive = activeTab === key
                return (
                  <button
                    key={key}
                    onClick={() => setActiveTab(key)}
                    className={`flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-medium transition-all duration-200 ${
                      isActive
                        ? 'bg-gradient-to-r from-navy-800 to-navy-700 text-white shadow-lg border border-cyan-500/20'
                        : 'text-gray-500 hover:text-gray-300 hover:bg-navy-800/40'
                    }`}
                  >
                    <span style={{ color: isActive ? meta.color : undefined }}>{meta.icon}</span>
                    {meta.label}
                  </button>
                )
              })}
            </div>

            {/* Tab Content */}
            <div>
              {activeTab === 'google_ads' && <GoogleAdsTab startDate={startDate} endDate={endDate} />}
              {activeTab === 'meta_ads' && <MetaAdsTab startDate={startDate} endDate={endDate} />}
              {activeTab === 'sf_leads' && <SFLeadsTab startDate={startDate} endDate={endDate} />}
              {activeTab === 'sf_opportunities' && <SFOppsTab startDate={startDate} endDate={endDate} />}
            </div>
          </>
        )}
      </div>
    </div>
  )
}
