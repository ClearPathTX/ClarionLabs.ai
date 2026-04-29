import { useState, useEffect, useCallback, useRef, Fragment } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  AreaChart, Area, BarChart, Bar, LineChart, Line, PieChart, Pie, Cell,
  XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
} from 'recharts'
import {
  DollarSign, Users, CheckCircle2, TrendingUp,
  MousePointerClick, Eye, Target, Megaphone, ChevronLeft, ChevronRight, ChevronDown,
  RefreshCw, BarChart3, ArrowLeft, Download,
  ArrowUpDown, X, Activity, Percent, Sparkles,
} from 'lucide-react'
// BarChart, Bar imported when needed for Meta/Google phases
import { ProfileButton } from '../components/ProfileButton'
import { BackButton } from '../components/navigation/BackButton'
import { HomeLogo } from '../components/navigation/HomeLogo'
import { ModuleHeader } from '../components/navigation/ModuleHeader'
import { INSIGHT_STYLES, PRIORITY_STYLES } from '../components/pulse/takeawayStyles'
import { formatCurrency, formatNumber } from '../lib/utils'
import {
  synthReportApi,
  type AvailableTabs,
  type GoogleSummary,
  type MetaSummary,
  type SFFunnelStage,
  type StatusBreakdownItem,
  type DailyTrendPoint,
  type MetaDemographicsResponse,
  type MetaCreativeRow,
  type MetaQualityRankings,
  type GoogleKeywordRow,
  type GoogleSearchTermRow,
  type SFLeadsBatchResponse,
  type SFOppsBatchResponse,
  type OverviewResponse,
  type SourceGroupDetailResponse,
  type OppSourceGroupDetailResponse,
  type LeadAdmitsResponse,
  type OppAdmitsResponse,
  type TakeawaysResponse,
} from '../services/synthReportApi'

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

const TODAY = new Date()
function isoDate(d: Date) { return d.toISOString().slice(0, 10) }
function daysAgo(n: number) { const d = new Date(TODAY); d.setDate(d.getDate() - n); return isoDate(d) }

const PRESETS = [
  { label: 'Today', start: isoDate(TODAY), end: isoDate(TODAY) },
  { label: '7d', start: daysAgo(6), end: isoDate(TODAY) },
  { label: '30d', start: daysAgo(29), end: isoDate(TODAY) },
  { label: '90d', start: daysAgo(89), end: isoDate(TODAY) },
]

function _safe_div(num: number, den: number) { return den > 0 ? Math.round((num / den) * 100) / 100 : 0 }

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

function Section({ title, children, className = '' }: { title: React.ReactNode; children: React.ReactNode; className?: string }) {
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

function FunnelViz({ stages, showAmounts, onStageClick }: { stages: SFFunnelStage[]; showAmounts?: boolean; onStageClick?: (stage: SFFunnelStage) => void }) {
  const maxCount = Math.max(...stages.map(s => s.count), 1)
  return (
    <div className="space-y-3">
      {stages.map((s) => (
        <div key={s.stage} className={`flex items-center gap-3 ${onStageClick ? 'cursor-pointer group' : ''}`} onClick={() => onStageClick?.(s)}>
          <div className="w-24 text-right">
            <span className="text-xs font-medium text-gray-300">{s.label}</span>
          </div>
          <div className="flex-1 relative">
            <div className="h-9 rounded-lg bg-navy-900/60 overflow-hidden">
              <div
                className={`h-full rounded-lg transition-all duration-500 flex items-center px-3 ${onStageClick ? 'group-hover:brightness-125' : ''}`}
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
                {onStageClick && (
                  <span className="ml-auto text-[10px] text-gray-400 opacity-0 group-hover:opacity-100 transition-opacity flex items-center gap-1">
                    <Eye size={10} /> Details
                  </span>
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
// Stage Detail Drawer — slides in from right when a funnel bar is clicked
// ---------------------------------------------------------------------------

function StageDetailDrawer({ stage, onClose }: { stage: SFFunnelStage | null; onClose: () => void }) {
  if (!stage) return null
  const breakdown = stage.status_breakdown || []
  const stageColor = STAGE_COLORS[stage.stage] || '#6b7280'

  // Group statuses by their funnel_stage for visual sections
  const grouped = new Map<string, StatusBreakdownItem[]>()
  for (const item of breakdown) {
    const key = item.funnel_stage || '_unmapped'
    if (!grouped.has(key)) grouped.set(key, [])
    grouped.get(key)!.push(item)
  }

  const maxCount = Math.max(...breakdown.map(b => b.count), 1)

  return (
    <>
      {/* Backdrop */}
      <div className="fixed inset-0 bg-black/40 z-40" onClick={onClose} />
      {/* Drawer */}
      <div className="fixed top-0 right-0 h-full w-[420px] max-w-[90vw] bg-navy-900 border-l border-navy-700/40 z-50 flex flex-col shadow-2xl animate-slide-in-right">
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-navy-700/40">
          <div className="flex items-center gap-3">
            <div className="w-3 h-3 rounded-full" style={{ backgroundColor: stageColor }} />
            <div>
              <h3 className="text-white font-semibold text-base">{stage.label}</h3>
              <p className="text-gray-500 text-xs">{formatNumber(stage.count)} leads &middot; {stage.rate.toFixed(1)}% of total</p>
            </div>
          </div>
          <button onClick={onClose} className="text-gray-500 hover:text-white transition-colors p-1 rounded hover:bg-navy-800">
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto px-5 py-4 space-y-5">
          {breakdown.length === 0 ? (
            <p className="text-sm text-gray-600 text-center py-8">No status data available</p>
          ) : (
            <>
              <p className="text-[11px] text-gray-500 uppercase tracking-wider">Current Status Distribution</p>
              {Array.from(grouped.entries()).map(([funnelStage, items]) => {
                const sectionColor = STAGE_COLORS[funnelStage] || '#6b7280'
                const sectionLabel = STAGE_LABELS[funnelStage] || (funnelStage === '_unmapped' ? 'Unmapped' : funnelStage)
                const sectionTotal = items.reduce((s, i) => s + i.count, 0)
                return (
                  <div key={funnelStage} className="space-y-2">
                    <div className="flex items-center gap-2">
                      <div className="w-2 h-2 rounded-full" style={{ backgroundColor: sectionColor }} />
                      <span className="text-xs font-medium" style={{ color: sectionColor }}>{sectionLabel}</span>
                      <span className="text-[10px] text-gray-600 ml-auto">{formatNumber(sectionTotal)}</span>
                    </div>
                    <div className="space-y-1.5 pl-4">
                      {items.map((item) => {
                        const pct = stage.count > 0 ? ((item.count / stage.count) * 100) : 0
                        return (
                          <div key={`${item.status}-${item.funnel_stage}`} className="group">
                            <div className="flex items-center justify-between text-xs mb-0.5">
                              <span className="text-gray-300 truncate max-w-[200px]">{item.status}</span>
                              <span className="text-gray-500 tabular-nums ml-2 shrink-0">{formatNumber(item.count)} <span className="text-gray-600">({pct.toFixed(1)}%)</span></span>
                            </div>
                            <div className="h-1.5 rounded-full bg-navy-800/60 overflow-hidden">
                              <div
                                className="h-full rounded-full transition-all duration-300"
                                style={{
                                  width: `${Math.max((item.count / maxCount) * 100, 1)}%`,
                                  backgroundColor: sectionColor + '80',
                                }}
                              />
                            </div>
                          </div>
                        )
                      })}
                    </div>
                  </div>
                )
              })}
            </>
          )}
        </div>
      </div>
    </>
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
  new: '#60a5fa', pending_vob: '#fbbf24',
  viable_vob: '#22d3ee', pitched: '#c084fc', admitted: '#4ade80',
}
const STAGE_LABELS: Record<string, string> = {
  new: 'New', pending_vob: 'P. VOB',
  viable_vob: 'V. VOB', pitched: 'Pitched', admitted: 'Admitted',
}
const FUNNEL_STAGES = ['new', 'pending_vob', 'viable_vob', 'pitched', 'admitted'] as const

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
// TAB: Overview — Combined Executive Dashboard
// ===========================================================================

function OverviewTab({ startDate, endDate }: { startDate: string; endDate: string }) {
  const [data, setData] = useState<OverviewResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setLoading(true); setError(null)
    synthReportApi.getOverview(startDate, endDate)
      .then(d => setData(d))
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [startDate, endDate])

  if (loading) return <LoadingState />
  if (error) return <ErrorState message={error} />
  if (!data) return null

  const { spend_summary, lead_summary, opp_summary, efficiency, combined_source_breakdown, staleness, top_owners, available_data } = data
  const hasAds = available_data.google_ads || available_data.meta_ads
  const hasSF = available_data.salesforce
  const hasOpps = available_data.sf_opportunities
  const thCls = "text-right text-[11px] font-medium uppercase tracking-wider pb-2 pr-3"

  return (
    <div className="space-y-5">
      {/* Executive KPI Row */}
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-3">
        {hasAds && (
          <KPICard label="Total Spend" value={formatCurrency(spend_summary.total_spend)} icon={<DollarSign className="w-3.5 h-3.5" />} gradient="from-cyan-500 to-blue-600" />
        )}
        {hasSF && (
          <KPICard label="Total Leads" value={formatNumber(lead_summary.total_leads)} icon={<Users className="w-3.5 h-3.5" />} gradient="from-blue-500 to-indigo-600" />
        )}
        {hasSF && (
          <KPICard label="Admit Rate" value={`${lead_summary.admit_rate.toFixed(1)}%`} icon={<Target className="w-3.5 h-3.5" />} gradient="from-purple-500 to-fuchsia-600" />
        )}
        {hasSF && (
          <KPICard label="Admitted" value={formatNumber(lead_summary.admitted_count)} icon={<CheckCircle2 className="w-3.5 h-3.5" />} gradient="from-emerald-500 to-green-600" />
        )}
        {hasAds && hasSF && (
          <KPICard label="Cost / Lead" value={formatCurrency(efficiency.overall_cpl)} icon={<TrendingUp className="w-3.5 h-3.5" />} gradient="from-amber-500 to-yellow-600" />
        )}
        {hasAds && hasSF && (
          <KPICard label="Cost / Admit" value={efficiency.cost_per_admit > 0 ? formatCurrency(efficiency.cost_per_admit) : 'N/A'} icon={<Target className="w-3.5 h-3.5" />} gradient="from-red-500 to-rose-600" />
        )}
        {hasOpps && (
          <KPICard label="Pipeline" value={opp_summary.pipeline_value > 0 ? formatCurrency(opp_summary.pipeline_value) : 'N/A'} icon={<Activity className="w-3.5 h-3.5" />} gradient="from-cyan-500 to-teal-600" />
        )}
        {hasOpps && (
          <KPICard label="Win Rate" value={`${opp_summary.win_rate.toFixed(1)}%`} icon={<Percent className="w-3.5 h-3.5" />} gradient="from-emerald-500 to-teal-600" />
        )}
      </div>

      {/* Daily Ad Spend — non-stacked so each line shows true value */}
      {hasAds && spend_summary.daily_spend.length > 0 && (
        <Section title="Daily Ad Spend">
          <ResponsiveContainer width="100%" height={220}>
            <AreaChart data={spend_summary.daily_spend} margin={{ top: 5, right: 5, bottom: 0, left: 5 }}>
              <defs>
                <linearGradient id="grad-google-spend" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#3b82f6" stopOpacity={0.15} />
                  <stop offset="100%" stopColor="#3b82f6" stopOpacity={0.02} />
                </linearGradient>
                <linearGradient id="grad-meta-spend" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#a855f7" stopOpacity={0.15} />
                  <stop offset="100%" stopColor="#a855f7" stopOpacity={0.02} />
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
                formatter={(v: number, name: string) => [formatCurrency(v), name === 'google' ? 'Google Ads' : name === 'meta' ? 'Meta Ads' : 'Total']}
              />
              {available_data.google_ads && (
                <Area type="monotone" dataKey="google" stroke="#3b82f6" strokeWidth={2} fill="url(#grad-google-spend)" />
              )}
              {available_data.meta_ads && (
                <Area type="monotone" dataKey="meta" stroke="#a855f7" strokeWidth={2} fill="url(#grad-meta-spend)" />
              )}
            </AreaChart>
          </ResponsiveContainer>
          {/* Legend */}
          <div className="flex items-center justify-center gap-6 mt-2">
            {available_data.google_ads && (
              <div className="flex items-center gap-1.5">
                <div className="w-3 h-0.5 rounded bg-blue-500" />
                <span className="text-[11px] text-gray-400">Google Ads — {formatCurrency(spend_summary.google_spend)}</span>
              </div>
            )}
            {available_data.meta_ads && (
              <div className="flex items-center gap-1.5">
                <div className="w-3 h-0.5 rounded bg-purple-500" />
                <span className="text-[11px] text-gray-400">Meta Ads — {formatCurrency(spend_summary.meta_spend)}</span>
              </div>
            )}
          </div>
        </Section>
      )}

      {/* Lead Funnel */}
      {hasSF && lead_summary.funnel.length > 0 && (
        <Section title="Lead Funnel">
          <FunnelViz stages={lead_summary.funnel} />
        </Section>
      )}

      {/* Combined Source Breakdown — leads & opps side by side */}
      {combined_source_breakdown.length > 0 && (
        <Section title="Source Performance — Leads vs. Opportunities">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                {/* Column group headers */}
                <tr className="border-b border-navy-700/20">
                  <th className="pb-1" />
                  {hasAds && <th className="pb-1 text-center text-[10px] text-gray-600 uppercase tracking-widest" colSpan={3}>Ad Spend</th>}
                  <th className="pb-1 text-center text-[10px] text-cyan-500/60 uppercase tracking-widest border-l border-navy-700/20" colSpan={3}>Leads</th>
                  {hasOpps && <th className="pb-1 text-center text-[10px] text-emerald-500/60 uppercase tracking-widest border-l border-navy-700/20" colSpan={2}>Opportunities</th>}
                </tr>
                <tr className="border-b border-navy-700/40">
                  <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-3">Source</th>
                  {hasAds && <><th className={`${thCls} text-gray-500`}>Spend</th><th className={`${thCls} text-gray-500`}>CPL</th><th className={`${thCls} text-gray-500`}>CPA</th></>}
                  <th className={`${thCls} text-cyan-500/70 border-l border-navy-700/20`}>Total</th>
                  <th className={`${thCls} text-cyan-500/70`}>Admitted</th>
                  <th className={`${thCls} text-cyan-500/70`}>Admit %</th>
                  {hasOpps && <><th className={`${thCls} text-emerald-500/70 border-l border-navy-700/20`}>Total</th><th className={`${thCls} text-emerald-500/70`}>Admitted</th></>}
                </tr>
              </thead>
              <tbody>
                {combined_source_breakdown.map(row => (
                  <tr key={row.group_name} className="border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors">
                    <td className="py-2.5 pr-3 text-gray-200 font-medium">{row.group_label}</td>
                    {hasAds && <>
                      <td className="py-2.5 pr-3 text-right text-gray-300">{row.spend > 0 ? formatCurrency(row.spend) : '—'}</td>
                      <td className="py-2.5 pr-3 text-right text-gray-400 text-xs">{row.cpl > 0 ? formatCurrency(row.cpl) : '—'}</td>
                      <td className="py-2.5 pr-3 text-right text-gray-400 text-xs">{row.cpa > 0 ? formatCurrency(row.cpa) : '—'}</td>
                    </>}
                    <td className="py-2.5 pr-3 text-right text-white font-semibold border-l border-navy-700/20">{formatNumber(row.leads_total)}</td>
                    <td className="py-2.5 pr-3 text-right text-emerald-400">{formatNumber(row.leads_admitted)}</td>
                    <td className="py-2.5 pr-3 text-right">
                      <span className={`font-semibold ${row.leads_admit_rate >= 15 ? 'text-emerald-400' : row.leads_admit_rate >= 5 ? 'text-amber-400' : 'text-red-400'}`}>
                        {row.leads_admit_rate.toFixed(1)}%
                      </span>
                    </td>
                    {hasOpps && <>
                      <td className="py-2.5 pr-3 text-right text-white font-semibold border-l border-navy-700/20">{formatNumber(row.opps_total)}</td>
                      <td className="py-2.5 pr-3 text-right text-emerald-400">{formatNumber(row.opps_admitted)}</td>
                    </>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {/* Top Owners — leads & opps side by side */}
      {top_owners.length > 0 && (
        <Section title="Owner Performance — Leads vs. Opportunities">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-navy-700/20">
                  <th className="pb-1" />
                  <th className="pb-1 text-center text-[10px] text-cyan-500/60 uppercase tracking-widest" colSpan={3}>Leads</th>
                  {hasOpps && <th className="pb-1 text-center text-[10px] text-emerald-500/60 uppercase tracking-widest border-l border-navy-700/20" colSpan={1}>Opportunities</th>}
                </tr>
                <tr className="border-b border-navy-700/40">
                  <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-3">Owner</th>
                  <th className={`${thCls} text-cyan-500/70`}>Total</th>
                  <th className={`${thCls} text-cyan-500/70`}>Admitted</th>
                  <th className={`${thCls} text-cyan-500/70`}>Admit %</th>
                  {hasOpps && <><th className={`${thCls} text-emerald-500/70 border-l border-navy-700/20`}>Total</th></>}
                </tr>
              </thead>
              <tbody>
                {top_owners.map(row => (
                  <tr key={row.owner_name} className="border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors">
                    <td className="py-2.5 pr-3 text-gray-200 font-medium">{row.owner_name}</td>
                    <td className="py-2.5 pr-3 text-right text-white font-semibold">{formatNumber(row.leads_total)}</td>
                    <td className="py-2.5 pr-3 text-right text-emerald-400">{formatNumber(row.leads_admitted)}</td>
                    <td className="py-2.5 pr-3 text-right">
                      <span className={`font-semibold ${row.admit_rate >= 15 ? 'text-emerald-400' : row.admit_rate >= 5 ? 'text-amber-400' : 'text-red-400'}`}>
                        {row.admit_rate.toFixed(1)}%
                      </span>
                    </td>
                    {hasOpps && <>
                      <td className="py-2.5 pr-3 text-right text-white font-semibold border-l border-navy-700/20">{formatNumber(row.opps_total)}</td>
                    </>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {/* Stage-to-Stage Conversion */}
      {hasSF && lead_summary.funnel.length > 0 && (() => {
        const f = lead_summary.funnel
        const getCount = (stg: string) => f.find(s => s.stage === stg)?.count || 0
        const steps = [
          { from: 'New', to: 'P. VOB', rate: _safe_div(getCount('pending_vob') * 100, getCount('new')) },
          { from: 'P. VOB', to: 'V. VOB', rate: _safe_div(getCount('viable_vob') * 100, getCount('pending_vob')) },
          { from: 'V. VOB', to: 'Pitched', rate: _safe_div(getCount('pitched') * 100, getCount('viable_vob')) },
          { from: 'Pitched', to: 'Admitted', rate: _safe_div(getCount('admitted') * 100, getCount('pitched')) },
        ]
        return (
          <Section title="Stage-to-Stage Conversion Rates">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              {steps.map(s => (
                <div key={s.from + s.to} className="bg-navy-900/50 rounded-xl border border-navy-700/20 p-3 text-center">
                  <div className="text-[10px] text-gray-500 uppercase tracking-wider">{s.from} → {s.to}</div>
                  <div className={`text-xl font-bold mt-1 ${s.rate >= 50 ? 'text-emerald-400' : s.rate >= 25 ? 'text-amber-400' : 'text-red-400'}`}>
                    {s.rate.toFixed(1)}%
                  </div>
                </div>
              ))}
            </div>
          </Section>
        )
      })()}

      {/* Activity Staleness */}
      {hasSF && (
        <Section title="Lead Activity Staleness">
          <StalenessCards data={staleness} />
        </Section>
      )}

      {/* Opportunity Summary */}
      {hasOpps && (
        <Section title="Opportunity Summary">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="bg-navy-900/50 rounded-xl border border-navy-700/20 p-3 text-center">
              <div className="text-[10px] text-gray-500 uppercase tracking-wider">Total Opps</div>
              <div className="text-xl font-bold text-white mt-1">{formatNumber(opp_summary.total_opportunities)}</div>
            </div>
            <div className="bg-navy-900/50 rounded-xl border border-navy-700/20 p-3 text-center">
              <div className="text-[10px] text-gray-500 uppercase tracking-wider">Total Amount</div>
              <div className="text-xl font-bold text-emerald-400 mt-1">{opp_summary.total_amount > 0 ? formatCurrency(opp_summary.total_amount) : 'N/A'}</div>
            </div>
            <div className="bg-navy-900/50 rounded-xl border border-navy-700/20 p-3 text-center">
              <div className="text-[10px] text-gray-500 uppercase tracking-wider">Pipeline</div>
              <div className="text-xl font-bold text-amber-400 mt-1">{opp_summary.pipeline_value > 0 ? formatCurrency(opp_summary.pipeline_value) : 'N/A'}</div>
            </div>
            <div className="bg-navy-900/50 rounded-xl border border-navy-700/20 p-3 text-center">
              <div className="text-[10px] text-gray-500 uppercase tracking-wider">Admitted</div>
              <div className="text-xl font-bold text-emerald-400 mt-1">{formatNumber(opp_summary.admitted_count)}</div>
              <div className="text-[10px] text-gray-500">{opp_summary.win_rate.toFixed(1)}% rate</div>
            </div>
          </div>
        </Section>
      )}
    </div>
  )
}

// ===========================================================================
// TAB: Google Ads
// ===========================================================================

function GoogleAdsTab({ startDate, endDate }: { startDate: string; endDate: string }) {
  const [subTab, setSubTab] = useState<'main' | 'takeaways'>('main')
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

  if (subTab === 'takeaways') return (
    <div className="space-y-5">
      <div className="flex gap-2">
        <button onClick={() => setSubTab('main')} className="text-xs px-3 py-1.5 rounded-lg border border-navy-600/30 text-gray-400 hover:text-white hover:border-gray-500 transition-colors">Performance</button>
        <button className="text-xs px-3 py-1.5 rounded-lg bg-cyan-500/20 text-cyan-300 border border-cyan-500/40">Clarion Takeaways</button>
      </div>
      <KeyTakeawaysView reportType="google_ads" />
    </div>
  )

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
      {/* Sub-tab switcher */}
      <div className="flex gap-2">
        <button className="text-xs px-3 py-1.5 rounded-lg bg-cyan-500/20 text-cyan-300 border border-cyan-500/40">Performance</button>
        <button onClick={() => setSubTab('takeaways')} className="text-xs px-3 py-1.5 rounded-lg border border-navy-600/30 text-gray-400 hover:text-white hover:border-gray-500 transition-colors">Clarion Takeaways</button>
      </div>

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
  const [subTab, setSubTab] = useState<'main' | 'takeaways'>('main')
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

  if (subTab === 'takeaways') return (
    <div className="space-y-5">
      <div className="flex gap-2">
        <button onClick={() => setSubTab('main')} className="text-xs px-3 py-1.5 rounded-lg border border-navy-600/30 text-gray-400 hover:text-white hover:border-gray-500 transition-colors">Performance</button>
        <button className="text-xs px-3 py-1.5 rounded-lg bg-cyan-500/20 text-cyan-300 border border-cyan-500/40">Clarion Takeaways</button>
      </div>
      <KeyTakeawaysView reportType="meta_ads" />
    </div>
  )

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
      {/* Sub-tab switcher */}
      <div className="flex gap-2">
        <button className="text-xs px-3 py-1.5 rounded-lg bg-cyan-500/20 text-cyan-300 border border-cyan-500/40">Performance</button>
        <button onClick={() => setSubTab('takeaways')} className="text-xs px-3 py-1.5 rounded-lg border border-navy-600/30 text-gray-400 hover:text-white hover:border-gray-500 transition-colors">Clarion Takeaways</button>
      </div>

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

function SourceViewSwitcher({ sourceGroups, activeGroup, onSelect }: {
  sourceGroups: { value: string; label: string }[]
  activeGroup: string
  onSelect: (group: string) => void
}) {
  return (
    <div className="flex flex-wrap gap-2">
      <button
        onClick={() => onSelect('')}
        className={`px-4 py-2 rounded-xl text-sm font-medium transition-all duration-200 ${
          !activeGroup
            ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40 shadow-lg shadow-cyan-500/10'
            : 'bg-navy-800/60 text-gray-400 border border-navy-700/30 hover:border-cyan-500/20 hover:text-gray-300'
        }`}
      >
        All Sources
      </button>
      {sourceGroups.map(g => (
        <button
          key={g.value}
          onClick={() => onSelect(g.value)}
          className={`px-4 py-2 rounded-xl text-sm font-medium transition-all duration-200 ${
            activeGroup === g.value
              ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40 shadow-lg shadow-cyan-500/10'
              : 'bg-navy-800/60 text-gray-400 border border-navy-700/30 hover:border-cyan-500/20 hover:text-gray-300'
          }`}
        >
          {g.label}
        </button>
      ))}
    </div>
  )
}

function FilterChips({ owner, stage, onClearOwner, onClearStage }: {
  owner: string; stage: string
  onClearOwner: () => void; onClearStage: () => void
}) {
  if (!owner && !stage) return null
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="text-[11px] text-gray-500 uppercase tracking-wider">Filtered by:</span>
      {owner && (
        <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-cyan-500/15 text-cyan-300 text-xs font-medium border border-cyan-500/25">
          Owner: {owner}
          <button onClick={onClearOwner} className="hover:text-white transition-colors"><X className="w-3 h-3" /></button>
        </span>
      )}
      {stage && (
        <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-purple-500/15 text-purple-300 text-xs font-medium border border-purple-500/25">
          Stage: {STAGE_LABELS[stage] || stage}
          <button onClick={onClearStage} className="hover:text-white transition-colors"><X className="w-3 h-3" /></button>
        </span>
      )}
    </div>
  )
}

function StalenessCards({ data }: { data: { active: number; aging: number; stale: number; dead: number; no_activity: number } }) {
  const total = data.active + data.aging + data.stale + data.dead + data.no_activity
  if (total === 0) return null
  const items = [
    { label: 'Active', sublabel: '< 7 days', count: data.active, color: '#4ade80', bg: '#4ade8015' },
    { label: 'Aging', sublabel: '7-14 days', count: data.aging, color: '#fbbf24', bg: '#fbbf2415' },
    { label: 'Stale', sublabel: '14-30 days', count: data.stale, color: '#fb923c', bg: '#fb923c15' },
    { label: 'Dead', sublabel: '30+ days', count: data.dead, color: '#ef4444', bg: '#ef444415' },
    { label: 'No Activity', sublabel: 'Not tracked', count: data.no_activity, color: '#6b7280', bg: '#6b728015' },
  ]
  return (
    <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
      {items.map(i => (
        <div key={i.label} className="rounded-xl border p-3 text-center" style={{ backgroundColor: i.bg, borderColor: i.color + '30' }}>
          <div className="text-[10px] uppercase tracking-wider" style={{ color: i.color + 'aa' }}>{i.label}</div>
          <div className="text-[10px] text-gray-500 mb-1">{i.sublabel}</div>
          <div className="text-xl font-bold" style={{ color: i.color }}>{formatNumber(i.count)}</div>
          <div className="text-[10px] text-gray-500">{_safe_div(i.count * 100, total).toFixed(0)}%</div>
        </div>
      ))}
    </div>
  )
}

function VelocityCards({ data }: { data: { pending_vob: number | null; viable_vob: number | null; pitched: number | null; admitted: number | null } }) {
  const stages: { key: keyof typeof data; label: string }[] = [
    { key: 'pending_vob', label: 'New → P. VOB' },
    { key: 'viable_vob', label: 'P. VOB → V. VOB' },
    { key: 'pitched', label: 'V. VOB → Pitched' },
    { key: 'admitted', label: 'Pitched → Admitted' },
  ]
  return (
    <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
      {stages.map(s => {
        const days = data[s.key]
        const color = days == null ? '#6b7280' : days <= 3 ? '#4ade80' : days <= 7 ? '#fbbf24' : '#ef4444'
        return (
          <div key={s.key} className="bg-navy-900/50 rounded-xl border border-navy-700/20 p-3 text-center">
            <div className="text-[10px] text-gray-500 uppercase tracking-wider">{s.label}</div>
            <div className="text-xl font-bold mt-1" style={{ color }}>
              {days != null ? `${days}d` : '—'}
            </div>
            <div className="text-[10px] text-gray-500">{days != null ? 'avg days' : 'no data'}</div>
          </div>
        )
      })}
    </div>
  )
}

// ---------------------------------------------------------------------------
// StalenessBar (mini horizontal stacked bar for per-source staleness)
// ---------------------------------------------------------------------------

const STALENESS_COLORS: Record<string, string> = { active: '#4ade80', aging: '#fbbf24', stale: '#fb923c', dead: '#ef4444', no_activity: '#6b7280' }

function StalenessBar({ data, total }: { data: { active: number; aging: number; stale: number; dead: number; no_activity: number }; total: number }) {
  if (!total) return <span className="text-gray-600 text-xs">—</span>
  return (
    <div className="flex h-2 rounded-full overflow-hidden w-full min-w-[80px]" title={`Active: ${data.active}, Aging: ${data.aging}, Stale: ${data.stale}, Dead: ${data.dead}, No Activity: ${data.no_activity}`}>
      {(['active', 'aging', 'stale', 'dead', 'no_activity'] as const).map(k => {
        const pct = (data[k] || 0) / total * 100
        return pct > 0 ? <div key={k} style={{ width: `${pct}%`, backgroundColor: STALENESS_COLORS[k] }} /> : null
      })}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Source Group Detail — Leads variant
// ---------------------------------------------------------------------------

function SourceGroupDetailLeads({ groupName, startDate, endDate, onBack }: {
  groupName: string; startDate: string; endDate: string; onBack: () => void
}) {
  const [data, setData] = useState<SourceGroupDetailResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [sortField, setSortField] = useState<string>('total')
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc')
  const [expandedRow, setExpandedRow] = useState<string | null>(null)
  const [showAll, setShowAll] = useState(false)

  useEffect(() => {
    setLoading(true); setError(null)
    synthReportApi.getSFLeadsSourceGroupDetail({ startDate, endDate, groupName, includeAll: showAll })
      .then(d => { setData(d); setExpandedRow(null) })
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [startDate, endDate, groupName, showAll])

  if (loading) return <div className="text-center py-20 text-gray-400">Loading source detail...</div>
  if (error) return <div className="text-center py-20 text-red-400">{error}</div>
  if (!data) return null

  const { summary, source_values } = data
  const hasSpend = data.has_campaign_mappings || source_values.some(sv => sv.spend && sv.spend > 0)

  // Sort source values
  const sorted = [...source_values].sort((a, b) => {
    let av: number, bv: number
    switch (sortField) {
      case 'total': av = a.total; bv = b.total; break
      case 'admit_rate': av = a.admit_rate; bv = b.admit_rate; break
      case 'stale_pct': av = (a.staleness.stale + a.staleness.dead) / (a.total || 1); bv = (b.staleness.stale + b.staleness.dead) / (b.total || 1); break
      case 'velocity': av = a.velocity.admitted ?? 999; bv = b.velocity.admitted ?? 999; break
      case 'conv_rate': av = a.conversion.rate; bv = b.conversion.rate; break
      case 'spend': av = a.spend ?? 0; bv = b.spend ?? 0; break
      case 'cpl': av = a.cpl ?? 999; bv = b.cpl ?? 999; break
      default:
        if ((FUNNEL_STAGES as readonly string[]).includes(sortField)) { av = (a.funnel as Record<string, number>)[sortField] || 0; bv = (b.funnel as Record<string, number>)[sortField] || 0 }
        else { av = a.total; bv = b.total }
    }
    return sortDir === 'desc' ? bv - av : av - bv
  })

  const toggleSort = (field: string) => {
    if (sortField === field) setSortDir(d => d === 'desc' ? 'asc' : 'desc')
    else { setSortField(field); setSortDir('desc') }
  }

  const SortHeader = ({ field, children, align = 'right' }: { field: string; children: React.ReactNode; align?: string }) => (
    <th className={`text-${align} text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-3 cursor-pointer hover:text-gray-300 select-none`} onClick={() => toggleSort(field)}>
      {children} {sortField === field && <ArrowUpDown size={10} className="inline ml-0.5 opacity-60" />}
    </th>
  )

  const colorRate = (v: number, thresholds: [number, number]) =>
    v >= thresholds[1] ? 'text-green-400' : v >= thresholds[0] ? 'text-amber-400' : 'text-red-400'

  // Trend chart data: top 5 sources, daily
  const top5 = source_values.slice(0, 5)
  const allDates = new Set<string>()
  top5.forEach(sv => sv.trend.forEach(t => allDates.add(t.date)))
  const trendChartData = [...allDates].sort().map(d => {
    const point: Record<string, unknown> = { date: d }
    top5.forEach(sv => {
      const t = sv.trend.find(t => t.date === d)
      point[sv.source_value] = t?.count || 0
    })
    return point
  })
  const LINE_COLORS = ['#22d3ee', '#c084fc', '#4ade80', '#fbbf24', '#f87171']

  // Velocity comparison data: top 10 sources
  const top10Vel = source_values.slice(0, 10).filter(sv => sv.velocity.admitted != null)
  const velChartData = top10Vel.map(sv => ({
    name: sv.source_value.length > 25 ? sv.source_value.slice(0, 25) + '…' : sv.source_value,
    pending_vob: sv.velocity.pending_vob, viable_vob: sv.velocity.viable_vob,
    pitched: sv.velocity.pitched, admitted: sv.velocity.admitted,
  }))

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex items-center gap-3">
        <button onClick={onBack} className="flex items-center gap-1.5 text-sm text-cyan-400 hover:text-cyan-300 transition-colors">
          <ArrowLeft size={16} /> Back to SF Leads
        </button>
        <div className="flex-1" />
        <h2 className="text-xl font-bold text-white">{data.group_label}</h2>
        <span className="text-xs text-gray-500 bg-navy-800 px-2 py-1 rounded-full">{source_values.length} sources</span>
        <button onClick={() => setShowAll(!showAll)} className={`text-xs px-3 py-1 rounded-full border transition-colors ${showAll ? 'bg-cyan-500/20 text-cyan-300 border-cyan-500/40' : 'bg-navy-800 text-gray-400 border-navy-600/30 hover:border-gray-500'}`}>
          {showAll ? 'Showing all' : 'Show all sources'}
        </button>
      </div>

      {/* Summary KPIs */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
        <KPICard label="Total Leads" value={formatNumber(summary.total)} icon={<Users size={14} />} gradient="from-blue-500 to-blue-600" />
        <KPICard label="Admit Rate" value={`${summary.admit_rate.toFixed(1)}%`} icon={<CheckCircle2 size={14} />} gradient="from-green-500 to-green-600" />
        <KPICard label="Avg Velocity" value={summary.avg_velocity_days != null ? `${summary.avg_velocity_days}d` : '—'} sub="days to admitted" icon={<Activity size={14} />} gradient="from-purple-500 to-purple-600" />
        <KPICard label="Stale %" value={`${summary.stale_pct.toFixed(1)}%`} sub="stale + dead" icon={<Target size={14} />} gradient="from-orange-500 to-orange-600" />
        <KPICard label="Converted" value={formatNumber(summary.converted_count)} icon={<TrendingUp size={14} />} gradient="from-cyan-500 to-cyan-600" />
        <KPICard label="Conv. Rate" value={`${summary.conversion_rate.toFixed(1)}%`} icon={<Percent size={14} />} gradient="from-amber-500 to-amber-600" />
        {summary.total_spend != null && summary.total_spend > 0 && (
          <KPICard label="Total Spend" value={formatCurrency(summary.total_spend)} sub={summary.cpl != null ? `CPL: ${formatCurrency(summary.cpl)}` : undefined} icon={<DollarSign size={14} />} gradient="from-rose-500 to-pink-600" />
        )}
      </div>

      {/* Comparison Table */}
      <Section title="Source Comparison">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-navy-700/40">
                <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-3 w-8"></th>
                <SortHeader field="source_value" align="left">Source</SortHeader>
                <SortHeader field="total">Total</SortHeader>
                {FUNNEL_STAGES.map(s => <SortHeader key={s} field={s}>{STAGE_LABELS[s]}</SortHeader>)}
                <th className="text-right text-[10px] font-medium text-gray-600 uppercase tracking-wider pb-2 pr-3">L&gt;VOB%</th>
                <th className="text-right text-[10px] font-medium text-gray-600 uppercase tracking-wider pb-2 pr-3">VOB&gt;V%</th>
                <th className="text-right text-[10px] font-medium text-gray-600 uppercase tracking-wider pb-2 pr-3">V&gt;P%</th>
                <th className="text-right text-[10px] font-medium text-gray-600 uppercase tracking-wider pb-2 pr-3">P&gt;A%</th>
                <SortHeader field="admit_rate">Admit %</SortHeader>
                {hasSpend && <>
                  <SortHeader field="spend">Spend</SortHeader>
                  <th className="text-right text-[10px] font-medium text-gray-600 uppercase tracking-wider pb-2 pr-3">Clicks</th>
                  <th className="text-right text-[10px] font-medium text-gray-600 uppercase tracking-wider pb-2 pr-3">CPC</th>
                  <SortHeader field="cpl">CPL</SortHeader>
                  <th className="text-right text-[10px] font-medium text-gray-600 uppercase tracking-wider pb-2 pr-3">CPVOB</th>
                  <th className="text-right text-[10px] font-medium text-gray-600 uppercase tracking-wider pb-2 pr-3">CPViable</th>
                  <th className="text-right text-[10px] font-medium text-gray-600 uppercase tracking-wider pb-2 pr-3">CPAdmit</th>
                </>}
                <SortHeader field="conv_rate">Conv %</SortHeader>
              </tr>
            </thead>
            <tbody>
              {sorted.map(sv => {
                const isExpanded = expandedRow === sv.source_value
                return (
                  <Fragment key={sv.source_value}>
                    <tr className="border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors cursor-pointer" onClick={() => setExpandedRow(isExpanded ? null : sv.source_value)}>
                      <td className="py-2 w-8 text-center text-gray-500">
                        {isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                      </td>
                      <td className="py-2 pr-3 text-gray-200 font-medium text-xs max-w-[200px] truncate" title={sv.source_value}>{sv.source_value}</td>
                      <td className="py-2 pr-3 text-right text-white font-semibold">{sv.total}</td>
                      {FUNNEL_STAGES.map(s => (
                        <td key={s} className="py-2 pr-3 text-right text-gray-400">{(sv.funnel as Record<string, number>)[s] || 0}</td>
                      ))}
                      {/* Stage conversion rates */}
                      {(() => {
                        const f = sv.funnel as Record<string, number>
                        const vobs = f.pending_vob || 0, viable = f.viable_vob || 0, pitched = f.pitched || 0, admitted = f.admitted || 0
                        return <>
                          <td className="py-2 pr-3 text-right text-gray-500 text-xs">{sv.total > 0 && vobs > 0 ? `${(vobs / sv.total * 100).toFixed(1)}%` : '—'}</td>
                          <td className="py-2 pr-3 text-right text-gray-500 text-xs">{vobs > 0 && viable > 0 ? `${(viable / vobs * 100).toFixed(1)}%` : '—'}</td>
                          <td className="py-2 pr-3 text-right text-gray-500 text-xs">{viable > 0 && pitched > 0 ? `${(pitched / viable * 100).toFixed(1)}%` : '—'}</td>
                          <td className="py-2 pr-3 text-right text-gray-500 text-xs">{pitched > 0 && admitted > 0 ? `${(admitted / pitched * 100).toFixed(1)}%` : '—'}</td>
                        </>
                      })()}
                      <td className={`py-2 pr-3 text-right font-medium ${colorRate(sv.admit_rate, [5, 10])}`}>{sv.admit_rate.toFixed(1)}%</td>
                      {hasSpend && (() => {
                        const spend = sv.spend || 0
                        const clicks = sv.clicks || 0
                        const f = sv.funnel as Record<string, number>
                        const vobs = f.pending_vob || 0, viable = f.viable_vob || 0, admitted = f.admitted || 0
                        return <>
                          <td className="py-2 pr-3 text-right text-cyan-400 font-medium">{spend > 0 ? formatCurrency(spend) : '—'}</td>
                          <td className="py-2 pr-3 text-right text-gray-400">{clicks > 0 ? formatNumber(clicks) : '—'}</td>
                          <td className="py-2 pr-3 text-right text-gray-400">{clicks > 0 && spend > 0 ? formatCurrency(spend / clicks) : '—'}</td>
                          <td className="py-2 pr-3 text-right text-gray-400">{sv.cpl != null ? formatCurrency(sv.cpl) : '—'}</td>
                          <td className="py-2 pr-3 text-right text-gray-400">{vobs > 0 && spend > 0 ? formatCurrency(spend / vobs) : '—'}</td>
                          <td className="py-2 pr-3 text-right text-gray-400">{viable > 0 && spend > 0 ? formatCurrency(spend / viable) : '—'}</td>
                          <td className="py-2 pr-3 text-right text-gray-400">{admitted > 0 && spend > 0 ? formatCurrency(spend / admitted) : '—'}</td>
                        </>
                      })()}
                      <td className={`py-2 pr-3 text-right font-medium ${colorRate(sv.conversion.rate, [5, 15])}`}>{sv.conversion.rate.toFixed(1)}%</td>
                    </tr>
                    {isExpanded && (
                      <tr className="border-b border-navy-800/20">
                        <td colSpan={FUNNEL_STAGES.length + 7 + (hasSpend ? 7 : 0)} className="p-4 bg-navy-900/40">
                          {sv.campaigns && sv.campaigns.length > 0 && (
                            <div className="mb-3">
                              <div className="text-[10px] text-gray-500 uppercase tracking-wider mb-1.5">Assigned Campaigns</div>
                              <div className="flex flex-wrap gap-1.5">
                                {sv.campaigns.map((c) => (
                                  <span key={c.campaign_id} className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium ${
                                    c.platform === 'google_ads'
                                      ? 'bg-blue-500/10 text-blue-400 border border-blue-500/20'
                                      : 'bg-purple-500/10 text-purple-400 border border-purple-500/20'
                                  }`}>
                                    {c.platform === 'google_ads' ? 'Google' : 'Meta'}: {c.campaign_name}
                                  </span>
                                ))}
                              </div>
                            </div>
                          )}
                          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                            {/* Staleness breakdown */}
                            <div>
                              <div className="text-[10px] text-gray-500 uppercase tracking-wider mb-2">Activity Staleness</div>
                              <StalenessBar data={sv.staleness} total={sv.total} />
                              <div className="flex gap-3 mt-2 text-[10px]">
                                {Object.entries(sv.staleness).map(([k, v]) => (
                                  <span key={k} className="flex items-center gap-1">
                                    <span className="w-2 h-2 rounded-full" style={{ backgroundColor: STALENESS_COLORS[k] }} />
                                    <span className="text-gray-400">{k === 'no_activity' ? 'None' : k}: {v}</span>
                                  </span>
                                ))}
                              </div>
                            </div>
                            {/* Velocity per stage */}
                            <div>
                              <div className="text-[10px] text-gray-500 uppercase tracking-wider mb-2">Velocity (avg days)</div>
                              <div className="grid grid-cols-4 gap-2">
                                {(['pending_vob', 'viable_vob', 'pitched', 'admitted'] as const).map(fs => (
                                  <div key={fs} className="bg-navy-800/60 rounded-lg p-2 text-center">
                                    <div className="text-[9px] text-gray-500 uppercase">{STAGE_LABELS[fs]}</div>
                                    <div className={`text-sm font-bold ${sv.velocity[fs] != null ? (sv.velocity[fs]! <= 5 ? 'text-green-400' : sv.velocity[fs]! <= 14 ? 'text-amber-400' : 'text-red-400') : 'text-gray-600'}`}>
                                      {sv.velocity[fs] != null ? `${sv.velocity[fs]}d` : '—'}
                                    </div>
                                  </div>
                                ))}
                              </div>
                            </div>
                            {/* Owners + Conversion */}
                            <div>
                              <div className="text-[10px] text-gray-500 uppercase tracking-wider mb-2">Top Owners</div>
                              {sv.top_owners.length ? sv.top_owners.map(o => (
                                <div key={o.name} className="flex justify-between text-xs text-gray-400 mb-1">
                                  <span>{o.name}</span><span className="text-white">{o.count}</span>
                                </div>
                              )) : <span className="text-xs text-gray-600">No data</span>}
                              <div className="text-[10px] text-gray-500 uppercase tracking-wider mt-3 mb-1">Conversion</div>
                              <div className="text-xs text-gray-400">
                                {sv.conversion.converted}/{sv.conversion.total} converted ({sv.conversion.rate.toFixed(1)}%)
                                {sv.conversion.avg_days != null && <span className="ml-2 text-gray-500">· avg {sv.conversion.avg_days}d</span>}
                              </div>
                            </div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                )
              })}
            </tbody>
          </table>
        </div>
      </Section>

      {/* Bottom charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Trend Comparison */}
        {trendChartData.length > 0 && (
          <Section title={`Daily Trend — Top ${top5.length} Sources`}>
            <ResponsiveContainer width="100%" height={250}>
              <LineChart data={trendChartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="date" tick={{ fontSize: 10, fill: '#6b7280' }} tickFormatter={v => v.slice(5)} />
                <YAxis tick={{ fontSize: 10, fill: '#6b7280' }} />
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155', borderRadius: 8, fontSize: 11 }} />
                {top5.map((sv, i) => (
                  <Line key={sv.source_value} type="monotone" dataKey={sv.source_value} stroke={LINE_COLORS[i]} strokeWidth={1.5} dot={false} name={sv.source_value.length > 30 ? sv.source_value.slice(0, 30) + '…' : sv.source_value} />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </Section>
        )}

        {/* Velocity Comparison */}
        {velChartData.length > 0 && (
          <Section title="Velocity Comparison — Top 10 Sources">
            <ResponsiveContainer width="100%" height={250}>
              <BarChart data={velChartData} layout="vertical">
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis type="number" tick={{ fontSize: 10, fill: '#6b7280' }} label={{ value: 'days', position: 'insideBottom', offset: -2, fontSize: 10, fill: '#6b7280' }} />
                <YAxis type="category" dataKey="name" tick={{ fontSize: 9, fill: '#9ca3af' }} width={130} />
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155', borderRadius: 8, fontSize: 11 }} />
                <Bar dataKey="admitted" fill="#4ade80" name="Admitted" barSize={6} radius={[0, 3, 3, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </Section>
        )}
      </div>

    </div>
  )
}

// ---------------------------------------------------------------------------
// Source Group Detail — Opps variant
// ---------------------------------------------------------------------------

function SourceGroupDetailOpps({ groupName, startDate, endDate, onBack }: {
  groupName: string; startDate: string; endDate: string; onBack: () => void
}) {
  const [data, setData] = useState<OppSourceGroupDetailResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [sortField, setSortField] = useState<string>('total_count')
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc')
  const [expandedRow, setExpandedRow] = useState<string | null>(null)
  const [showAll, setShowAll] = useState(false)

  useEffect(() => {
    setLoading(true); setError(null)
    synthReportApi.getSFOppsSourceGroupDetail({ startDate, endDate, groupName, includeAll: showAll })
      .then(d => { setData(d); setExpandedRow(null) })
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [startDate, endDate, groupName, showAll])

  if (loading) return <div className="text-center py-20 text-gray-400">Loading source detail...</div>
  if (error) return <div className="text-center py-20 text-red-400">{error}</div>
  if (!data) return null

  const { summary, source_values } = data
  const hasSpend = data.has_campaign_mappings || source_values.some(sv => sv.spend && sv.spend > 0)

  const sorted = [...source_values].sort((a, b) => {
    let av: number, bv: number
    switch (sortField) {
      case 'total_count': av = a.total_count; bv = b.total_count; break
      case 'total_amount': av = a.total_amount; bv = b.total_amount; break
      case 'admit_rate': av = a.admit_rate; bv = b.admit_rate; break
      case 'stale_pct': av = (a.staleness.stale + a.staleness.dead) / (a.total_count || 1); bv = (b.staleness.stale + b.staleness.dead) / (b.total_count || 1); break
      case 'velocity': av = a.velocity.admitted ?? 999; bv = b.velocity.admitted ?? 999; break
      case 'spend': av = a.spend ?? 0; bv = b.spend ?? 0; break
      case 'cpl': av = a.cpl ?? 999; bv = b.cpl ?? 999; break
      default:
        if ((FUNNEL_STAGES as readonly string[]).includes(sortField)) { av = a.funnel[sortField]?.count || 0; bv = b.funnel[sortField]?.count || 0 }
        else { av = a.total_count; bv = b.total_count }
    }
    return sortDir === 'desc' ? bv - av : av - bv
  })

  const toggleSort = (field: string) => {
    if (sortField === field) setSortDir(d => d === 'desc' ? 'asc' : 'desc')
    else { setSortField(field); setSortDir('desc') }
  }

  const SortHeader = ({ field, children, align = 'right' }: { field: string; children: React.ReactNode; align?: string }) => (
    <th className={`text-${align} text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-3 cursor-pointer hover:text-gray-300 select-none`} onClick={() => toggleSort(field)}>
      {children} {sortField === field && <ArrowUpDown size={10} className="inline ml-0.5 opacity-60" />}
    </th>
  )

  const colorRate = (v: number, thresholds: [number, number]) =>
    v >= thresholds[1] ? 'text-green-400' : v >= thresholds[0] ? 'text-amber-400' : 'text-red-400'

  const top5 = source_values.slice(0, 5)
  const allDates = new Set<string>()
  top5.forEach(sv => sv.trend.forEach(t => allDates.add(t.date)))
  const trendChartData = [...allDates].sort().map(d => {
    const point: Record<string, unknown> = { date: d }
    top5.forEach(sv => {
      const t = sv.trend.find(t => t.date === d)
      point[sv.source_value] = t?.count || 0
    })
    return point
  })
  const LINE_COLORS = ['#22d3ee', '#c084fc', '#4ade80', '#fbbf24', '#f87171']

  const top10Vel = source_values.slice(0, 10).filter(sv => sv.velocity.admitted != null)
  const velChartData = top10Vel.map(sv => ({
    name: sv.source_value.length > 25 ? sv.source_value.slice(0, 25) + '…' : sv.source_value,
    admitted: sv.velocity.admitted,
  }))

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex items-center gap-3">
        <button onClick={onBack} className="flex items-center gap-1.5 text-sm text-cyan-400 hover:text-cyan-300 transition-colors">
          <ArrowLeft size={16} /> Back to SF Opps
        </button>
        <div className="flex-1" />
        <h2 className="text-xl font-bold text-white">{data.group_label}</h2>
        <span className="text-xs text-gray-500 bg-navy-800 px-2 py-1 rounded-full">{source_values.length} sources</span>
        <button onClick={() => setShowAll(!showAll)} className={`text-xs px-3 py-1 rounded-full border transition-colors ${showAll ? 'bg-cyan-500/20 text-cyan-300 border-cyan-500/40' : 'bg-navy-800 text-gray-400 border-navy-600/30 hover:border-gray-500'}`}>
          {showAll ? 'Showing all' : 'Show all sources'}
        </button>
      </div>

      {/* Summary KPIs */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-3">
        <KPICard label="Total Opps" value={formatNumber(summary.total_count)} icon={<Users size={14} />} gradient="from-blue-500 to-blue-600" />
        <KPICard label="Total Amount" value={formatCurrency(summary.total_amount)} icon={<DollarSign size={14} />} gradient="from-green-500 to-green-600" />
        <KPICard label="Win Rate" value={`${summary.win_rate.toFixed(1)}%`} icon={<CheckCircle2 size={14} />} gradient="from-cyan-500 to-cyan-600" />
        <KPICard label="Avg Velocity" value={summary.avg_velocity_days != null ? `${summary.avg_velocity_days}d` : '—'} sub="days to admitted" icon={<Activity size={14} />} gradient="from-purple-500 to-purple-600" />
        <KPICard label="Stale %" value={`${summary.stale_pct.toFixed(1)}%`} sub="stale + dead" icon={<Target size={14} />} gradient="from-orange-500 to-orange-600" />
        {summary.total_spend != null && summary.total_spend > 0 && (
          <KPICard label="Total Spend" value={formatCurrency(summary.total_spend)} sub={summary.cpl != null ? `CPL: ${formatCurrency(summary.cpl)}` : undefined} icon={<DollarSign size={14} />} gradient="from-rose-500 to-pink-600" />
        )}
      </div>

      {/* Comparison Table */}
      <Section title="Source Comparison">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-navy-700/40">
                <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-3 w-8"></th>
                <SortHeader field="source_value" align="left">Source</SortHeader>
                <SortHeader field="total_count">Count</SortHeader>
                {FUNNEL_STAGES.map(s => <SortHeader key={s} field={s}>{STAGE_LABELS[s]}</SortHeader>)}
                <th className="text-right text-[10px] font-medium text-gray-600 uppercase tracking-wider pb-2 pr-3">L&gt;VOB%</th>
                <th className="text-right text-[10px] font-medium text-gray-600 uppercase tracking-wider pb-2 pr-3">VOB&gt;V%</th>
                <th className="text-right text-[10px] font-medium text-gray-600 uppercase tracking-wider pb-2 pr-3">V&gt;P%</th>
                <th className="text-right text-[10px] font-medium text-gray-600 uppercase tracking-wider pb-2 pr-3">P&gt;A%</th>
                <SortHeader field="admit_rate">Win %</SortHeader>
                {hasSpend && <>
                  <SortHeader field="spend">Spend</SortHeader>
                  <th className="text-right text-[10px] font-medium text-gray-600 uppercase tracking-wider pb-2 pr-3">Clicks</th>
                  <th className="text-right text-[10px] font-medium text-gray-600 uppercase tracking-wider pb-2 pr-3">CPC</th>
                  <SortHeader field="cpl">CPL</SortHeader>
                  <th className="text-right text-[10px] font-medium text-gray-600 uppercase tracking-wider pb-2 pr-3">CPVOB</th>
                  <th className="text-right text-[10px] font-medium text-gray-600 uppercase tracking-wider pb-2 pr-3">CPViable</th>
                  <th className="text-right text-[10px] font-medium text-gray-600 uppercase tracking-wider pb-2 pr-3">CPAdmit</th>
                </>}
              </tr>
            </thead>
            <tbody>
              {sorted.map(sv => {
                const isExpanded = expandedRow === sv.source_value
                return (
                  <Fragment key={sv.source_value}>
                    <tr className="border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors cursor-pointer" onClick={() => setExpandedRow(isExpanded ? null : sv.source_value)}>
                      <td className="py-2 w-8 text-center text-gray-500">
                        {isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                      </td>
                      <td className="py-2 pr-3 text-gray-200 font-medium text-xs max-w-[200px] truncate" title={sv.source_value}>{sv.source_value}</td>
                      <td className="py-2 pr-3 text-right text-white font-semibold">{sv.total_count}</td>
                      {FUNNEL_STAGES.map(s => (
                        <td key={s} className="py-2 pr-3 text-right text-gray-400">{sv.funnel[s]?.count || 0}</td>
                      ))}
                      {/* Stage conversion rates */}
                      {(() => {
                        const vobs = sv.funnel.pending_vob?.count || 0, viable = sv.funnel.viable_vob?.count || 0
                        const pitched = sv.funnel.pitched?.count || 0, admitted = sv.funnel.admitted?.count || 0
                        return <>
                          <td className="py-2 pr-3 text-right text-gray-500 text-xs">{sv.total_count > 0 && vobs > 0 ? `${(vobs / sv.total_count * 100).toFixed(1)}%` : '—'}</td>
                          <td className="py-2 pr-3 text-right text-gray-500 text-xs">{vobs > 0 && viable > 0 ? `${(viable / vobs * 100).toFixed(1)}%` : '—'}</td>
                          <td className="py-2 pr-3 text-right text-gray-500 text-xs">{viable > 0 && pitched > 0 ? `${(pitched / viable * 100).toFixed(1)}%` : '—'}</td>
                          <td className="py-2 pr-3 text-right text-gray-500 text-xs">{pitched > 0 && admitted > 0 ? `${(admitted / pitched * 100).toFixed(1)}%` : '—'}</td>
                        </>
                      })()}
                      <td className={`py-2 pr-3 text-right font-medium ${colorRate(sv.admit_rate, [5, 10])}`}>{sv.admit_rate.toFixed(1)}%</td>
                      {hasSpend && (() => {
                        const spend = sv.spend || 0
                        const clicks = sv.clicks || 0
                        const vobs = sv.funnel.pending_vob?.count || 0, viable = sv.funnel.viable_vob?.count || 0, admitted = sv.funnel.admitted?.count || 0
                        return <>
                          <td className="py-2 pr-3 text-right text-cyan-400 font-medium">{spend > 0 ? formatCurrency(spend) : '—'}</td>
                          <td className="py-2 pr-3 text-right text-gray-400">{clicks > 0 ? formatNumber(clicks) : '—'}</td>
                          <td className="py-2 pr-3 text-right text-gray-400">{clicks > 0 && spend > 0 ? formatCurrency(spend / clicks) : '—'}</td>
                          <td className="py-2 pr-3 text-right text-gray-400">{sv.cpl != null ? formatCurrency(sv.cpl) : '—'}</td>
                          <td className="py-2 pr-3 text-right text-gray-400">{vobs > 0 && spend > 0 ? formatCurrency(spend / vobs) : '—'}</td>
                          <td className="py-2 pr-3 text-right text-gray-400">{viable > 0 && spend > 0 ? formatCurrency(spend / viable) : '—'}</td>
                          <td className="py-2 pr-3 text-right text-gray-400">{admitted > 0 && spend > 0 ? formatCurrency(spend / admitted) : '—'}</td>
                        </>
                      })()}
                    </tr>
                    {isExpanded && (
                      <tr className="border-b border-navy-800/20">
                        <td colSpan={FUNNEL_STAGES.length + 8 + (hasSpend ? 7 : 0)} className="p-4 bg-navy-900/40">
                          {sv.campaigns && sv.campaigns.length > 0 && (
                            <div className="mb-3">
                              <div className="text-[10px] text-gray-500 uppercase tracking-wider mb-1.5">Assigned Campaigns</div>
                              <div className="flex flex-wrap gap-1.5">
                                {sv.campaigns.map((c) => (
                                  <span key={c.campaign_id} className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium ${
                                    c.platform === 'google_ads'
                                      ? 'bg-blue-500/10 text-blue-400 border border-blue-500/20'
                                      : 'bg-purple-500/10 text-purple-400 border border-purple-500/20'
                                  }`}>
                                    {c.platform === 'google_ads' ? 'Google' : 'Meta'}: {c.campaign_name}
                                  </span>
                                ))}
                              </div>
                            </div>
                          )}
                          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                            <div>
                              <div className="text-[10px] text-gray-500 uppercase tracking-wider mb-2">Activity Staleness</div>
                              <StalenessBar data={sv.staleness} total={sv.total_count} />
                              <div className="flex gap-3 mt-2 text-[10px]">
                                {Object.entries(sv.staleness).map(([k, v]) => (
                                  <span key={k} className="flex items-center gap-1">
                                    <span className="w-2 h-2 rounded-full" style={{ backgroundColor: STALENESS_COLORS[k] }} />
                                    <span className="text-gray-400">{k === 'no_activity' ? 'None' : k}: {v}</span>
                                  </span>
                                ))}
                              </div>
                            </div>
                            <div>
                              <div className="text-[10px] text-gray-500 uppercase tracking-wider mb-2">Velocity (avg days)</div>
                              <div className="grid grid-cols-4 gap-2">
                                {(['pending_vob', 'viable_vob', 'pitched', 'admitted'] as const).map(fs => (
                                  <div key={fs} className="bg-navy-800/60 rounded-lg p-2 text-center">
                                    <div className="text-[9px] text-gray-500 uppercase">{STAGE_LABELS[fs]}</div>
                                    <div className={`text-sm font-bold ${sv.velocity[fs] != null ? (sv.velocity[fs]! <= 5 ? 'text-green-400' : sv.velocity[fs]! <= 14 ? 'text-amber-400' : 'text-red-400') : 'text-gray-600'}`}>
                                      {sv.velocity[fs] != null ? `${sv.velocity[fs]}d` : '—'}
                                    </div>
                                  </div>
                                ))}
                              </div>
                            </div>
                            <div>
                              <div className="text-[10px] text-gray-500 uppercase tracking-wider mb-2">Top Owners</div>
                              {sv.top_owners.length ? sv.top_owners.map(o => (
                                <div key={o.name} className="flex justify-between text-xs text-gray-400 mb-1">
                                  <span>{o.name}</span><span className="text-white">{o.count}</span>
                                </div>
                              )) : <span className="text-xs text-gray-600">No data</span>}
                            </div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                )
              })}
            </tbody>
          </table>
        </div>
      </Section>

      {/* Bottom charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {trendChartData.length > 0 && (
          <Section title={`Daily Trend — Top ${top5.length} Sources`}>
            <ResponsiveContainer width="100%" height={250}>
              <LineChart data={trendChartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="date" tick={{ fontSize: 10, fill: '#6b7280' }} tickFormatter={v => v.slice(5)} />
                <YAxis tick={{ fontSize: 10, fill: '#6b7280' }} />
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155', borderRadius: 8, fontSize: 11 }} />
                {top5.map((sv, i) => (
                  <Line key={sv.source_value} type="monotone" dataKey={sv.source_value} stroke={LINE_COLORS[i]} strokeWidth={1.5} dot={false} name={sv.source_value.length > 30 ? sv.source_value.slice(0, 30) + '…' : sv.source_value} />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </Section>
        )}

        {velChartData.length > 0 && (
          <Section title="Velocity Comparison — Top 10 Sources">
            <ResponsiveContainer width="100%" height={250}>
              <BarChart data={velChartData} layout="vertical">
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis type="number" tick={{ fontSize: 10, fill: '#6b7280' }} label={{ value: 'days', position: 'insideBottom', offset: -2, fontSize: 10, fill: '#6b7280' }} />
                <YAxis type="category" dataKey="name" tick={{ fontSize: 9, fill: '#9ca3af' }} width={130} />
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155', borderRadius: 8, fontSize: 11 }} />
                <Bar dataKey="admitted" fill="#4ade80" name="Admitted" barSize={6} radius={[0, 3, 3, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </Section>
        )}
      </div>

    </div>
  )
}

// ---------------------------------------------------------------------------
// Key Takeaways View — Clarion-generated weekly insights
// ---------------------------------------------------------------------------

function KeyTakeawaysView({ reportType }: { reportType?: string }) {
  const [data, setData] = useState<TakeawaysResponse | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    setLoading(true)
    synthReportApi.getTakeaways(reportType)
      .then(setData)
      .catch(() => setData(null))
      .finally(() => setLoading(false))
  }, [reportType])

  if (loading) return <div className="text-center py-20 text-gray-400">Loading takeaways...</div>

  const takeaways = data?.takeaways
  if (!takeaways || takeaways.insights.length === 0) {
    return (
      <div className="text-center py-20">
        <div className="text-lg font-bold text-white mb-1">Clarion Key Takeaways</div>
        <div className="text-gray-500 mb-2">No insights generated yet.</div>
        <div className="text-xs text-gray-600">Clarion analyzes your performance data every Monday and generates actionable insights tailored to your organization. Check back after the next scheduled run.</div>
      </div>
    )
  }

  return (
    <div className="space-y-5">
      {/* Clarion branding header */}
      <div className="bg-gradient-to-r from-navy-800/90 via-purple-900/20 to-navy-800/90 rounded-2xl border border-purple-500/15 p-5">
        <div className="flex items-center justify-between">
          <div>
            <div className="flex items-center gap-2 mb-1">
              <div className="w-6 h-6 rounded-lg bg-gradient-to-br from-purple-500 to-cyan-500 flex items-center justify-center">
                <Sparkles size={12} className="text-white" />
              </div>
              <h3 className="text-base font-bold text-white">Clarion Key Takeaways</h3>
            </div>
            <p className="text-xs text-gray-400">Clarion analyzed your last 30 days of performance data and identified the following insights and recommendations to help you optimize results.</p>
          </div>
          <div className="text-right flex-shrink-0 ml-4">
            <div className="text-[10px] text-gray-500">Generated {new Date(takeaways.generated_at).toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' })}</div>
            <div className="text-[10px] text-gray-600">{takeaways.period_start.slice(0, 10)} — {takeaways.period_end.slice(0, 10)}</div>
          </div>
        </div>
      </div>

      {/* Insight Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {takeaways.insights.map((insight, i) => {
          const style = INSIGHT_STYLES[insight.category] || INSIGHT_STYLES.TREND
          return (
            <div key={i} className={`bg-gradient-to-br from-navy-800/90 to-navy-900/90 rounded-xl border-l-4 ${style.border} p-4`}>
              <span className={`inline-block text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded ${style.tagBg} ${style.tagText} mb-2`}>
                {insight.category === 'CRITICAL' ? 'Critical Issue' : insight.category === 'TREND' ? 'Trend Watch' : insight.category === 'STRONG' ? 'Strong Performance' : 'Opportunity'}
              </span>
              <h4 className="text-sm font-semibold text-white mb-1">{insight.title}</h4>
              <p className="text-xs text-gray-400 leading-relaxed">{insight.body}</p>
            </div>
          )
        })}
      </div>

      {/* Recommended Actions */}
      {takeaways.recommended_actions.length > 0 && (
        <Section title="Recommended Actions">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-navy-700/40">
                <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4 w-24">Priority</th>
                <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Action</th>
                <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Expected Impact</th>
                <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 w-24">Timeline</th>
              </tr>
            </thead>
            <tbody>
              {takeaways.recommended_actions.map((action, i) => (
                <tr key={i} className="border-b border-navy-800/30">
                  <td className="py-2.5 pr-4">
                    <span className={`inline-block text-[10px] font-bold px-2 py-0.5 rounded border ${PRIORITY_STYLES[action.priority] || PRIORITY_STYLES.MEDIUM}`}>
                      {action.priority}
                    </span>
                  </td>
                  <td className="py-2.5 pr-4 text-gray-200 text-xs">{action.action}</td>
                  <td className="py-2.5 pr-4 text-gray-400 text-xs">{action.impact}</td>
                  <td className="py-2.5 text-gray-500 text-xs">{action.timeline}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Section>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Actualized Admits View (used by both SF Leads and SF Opps sub-tabs)
// ---------------------------------------------------------------------------

function ActualizedAdmitsView({ type, startDate, endDate }: { type: 'leads' | 'opps'; startDate: string; endDate: string }) {
  const [data, setData] = useState<LeadAdmitsResponse | OppAdmitsResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setLoading(true); setError(null)
    const fetcher = type === 'leads'
      ? synthReportApi.getSFLeadsAdmits({ startDate, endDate })
      : synthReportApi.getSFOppsAdmits({ startDate, endDate })
    fetcher.then(setData).catch(e => setError(e.message)).finally(() => setLoading(false))
  }, [type, startDate, endDate])

  if (loading) return <div className="text-center py-20 text-gray-400">Loading admits data...</div>
  if (error) return <div className="text-center py-10 text-red-400">{error}</div>
  if (!data) return null

  const oppData = type === 'opps' ? data as OppAdmitsResponse : null

  return (
    <div className="space-y-5">
      {/* KPI Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <KPICard label="Total Admits" value={formatNumber(data.total_admits)} icon={<CheckCircle2 size={14} />} gradient="from-green-500 to-green-600" />
        <KPICard label="Avg Days to Admit" value={data.avg_days_to_admit != null ? `${data.avg_days_to_admit}d` : '—'} icon={<Activity size={14} />} gradient="from-purple-500 to-purple-600" />
        {oppData && <KPICard label="Total Amount" value={formatCurrency(oppData.total_amount)} icon={<DollarSign size={14} />} gradient="from-cyan-500 to-cyan-600" />}
        <KPICard label="Sources" value={String(data.by_source.length)} icon={<Target size={14} />} gradient="from-amber-500 to-amber-600" />
      </div>

      {/* Daily Trend */}
      {data.daily_trend.length > 0 && (
        <Section title="Admits by Date">
          <ResponsiveContainer width="100%" height={200}>
            <AreaChart data={data.daily_trend}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="date" tick={{ fontSize: 10, fill: '#6b7280' }} tickFormatter={v => v.slice(5)} />
              <YAxis tick={{ fontSize: 10, fill: '#6b7280' }} allowDecimals={false} />
              <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155', borderRadius: 8, fontSize: 11 }} />
              <Area type="monotone" dataKey="count" stroke="#4ade80" fill="#4ade80" fillOpacity={0.15} strokeWidth={2} />
            </AreaChart>
          </ResponsiveContainer>
        </Section>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        {/* By Source */}
        {data.by_source.length > 0 && (
          <Section title="Admits by Source">
            <div className="space-y-2">
              {data.by_source.map(r => {
                const pct = data.total_admits > 0 ? (r.count / data.total_admits * 100) : 0
                return (
                  <div key={r.group_name} className="flex items-center gap-3">
                    <span className="text-xs text-gray-300 w-[120px] truncate">{r.group_label}</span>
                    <div className="flex-1 h-2 rounded-full bg-navy-900/60 overflow-hidden">
                      <div className="h-full rounded-full bg-green-400/50" style={{ width: `${pct}%` }} />
                    </div>
                    <span className="text-xs text-white font-semibold w-8 text-right">{r.count}</span>
                  </div>
                )
              })}
            </div>
          </Section>
        )}

        {/* By Owner */}
        {data.by_owner.length > 0 && (
          <Section title="Admits by Owner">
            <div className="space-y-2">
              {data.by_owner.slice(0, 10).map(r => {
                const pct = data.total_admits > 0 ? (r.count / data.total_admits * 100) : 0
                return (
                  <div key={r.owner_name} className="flex items-center gap-3">
                    <span className="text-xs text-gray-300 w-[120px] truncate">{r.owner_name}</span>
                    <div className="flex-1 h-2 rounded-full bg-navy-900/60 overflow-hidden">
                      <div className="h-full rounded-full bg-cyan-400/50" style={{ width: `${pct}%` }} />
                    </div>
                    <span className="text-xs text-white font-semibold w-8 text-right">{r.count}</span>
                  </div>
                )
              })}
            </div>
          </Section>
        )}
      </div>

      {/* Individual Admits List */}
      {data.admits.length > 0 && (
        <Section title={`Individual Admits (${data.admits.length})`}>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-navy-700/40">
                  <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Name</th>
                  <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Source</th>
                  <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Owner</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Admit Date</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Created</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Days</th>
                  {type === 'leads' && <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">State</th>}
                  {type === 'opps' && <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Amount</th>}
                </tr>
              </thead>
              <tbody>
                {data.admits.map(a => (
                  <tr key={`${a.id}-${a.admit_date}`} className="border-b border-navy-800/30 hover:bg-navy-800/20">
                    <td className="py-2 pr-4 text-gray-200">{a.name || '—'}</td>
                    <td className="py-2 pr-4 text-gray-400 text-xs">{a.source_group_label}</td>
                    <td className="py-2 pr-4 text-gray-400 text-xs">{a.owner_name}</td>
                    <td className="py-2 pr-4 text-right text-green-400 font-medium">{a.admit_date || '—'}</td>
                    <td className="py-2 pr-4 text-right text-gray-500 text-xs">{a.created_date || '—'}</td>
                    <td className={`py-2 pr-4 text-right font-medium ${a.days_to_admit != null ? (a.days_to_admit <= 7 ? 'text-green-400' : a.days_to_admit <= 30 ? 'text-amber-400' : 'text-red-400') : 'text-gray-600'}`}>
                      {a.days_to_admit != null ? `${a.days_to_admit}d` : '—'}
                    </td>
                    {type === 'leads' && <td className="py-2 pr-4 text-gray-400 text-xs">{a.state || '—'}</td>}
                    {type === 'opps' && <td className="py-2 pr-4 text-right text-gray-400">{a.amount ? formatCurrency(a.amount) : '—'}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {data.total_admits === 0 && (
        <div className="text-center py-10 text-gray-500">No admits found in this date range.</div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// SF Leads Tab
// ---------------------------------------------------------------------------

function SFLeadsTab({ startDate, endDate }: { startDate: string; endDate: string }) {
  const [subTab, setSubTab] = useState<'main' | 'admits' | 'takeaways'>('main')
  const [data, setData] = useState<SFLeadsBatchResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [page, setPage] = useState(1)
  // Source view switcher
  const [sourceGroup, setSourceGroup] = useState('')
  // Click-to-filter (inline from sections)
  const [filterOwner, setFilterOwner] = useState('')
  const [filterStage, setFilterStage] = useState('')
  // Sort
  const [sortBy, setSortBy] = useState('created_date')
  const [sortDir, setSortDir] = useState('desc')
  // Stage detail drawer
  const [drawerStage, setDrawerStage] = useState<SFFunnelStage | null>(null)
  // Source group detail view
  const [detailGroup, setDetailGroup] = useState<string | null>(null)
  // Source drill-down (expandable rows)
  const [expandedSources, setExpandedSources] = useState<Set<string>>(new Set())
  const toggleSourceExpand = (gn: string) => {
    setExpandedSources(prev => { const next = new Set(prev); next.has(gn) ? next.delete(gn) : next.add(gn); return next })
  }
  const loadData = useCallback(() => {
    setLoading(true); setError(null)
    synthReportApi.getSFLeadsBatch({
      startDate, endDate, sourceGroup: sourceGroup || undefined,
      owner: filterOwner || undefined, stage: filterStage || undefined,
      sortBy, sortDir, page: 1, pageSize: 25,
    })
      .then(d => { setData(d); setPage(1); setExpandedSources(new Set()) })
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [startDate, endDate, sourceGroup, filterOwner, filterStage, sortBy, sortDir])

  useEffect(() => { loadData() }, [loadData])

  const loadPage = useCallback((p: number) => {
    synthReportApi.getSFLeadsList({
      startDate, endDate, sourceGroup: sourceGroup || undefined,
      owner: filterOwner || undefined, stage: filterStage || undefined,
      sortBy, sortDir, page: p, pageSize: 25,
    }).then(l => { if (data) { setData({ ...data, leads: l }); setPage(p) } })
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [startDate, endDate, sourceGroup, filterOwner, filterStage, sortBy, sortDir, data])

  const handleSort = (field: string) => {
    if (sortBy === field) { setSortDir(d => d === 'asc' ? 'desc' : 'asc') }
    else { setSortBy(field); setSortDir('desc') }
  }

  // Sub-tab: Actualized Admits
  if (subTab === 'admits') return (
    <div className="space-y-5">
      <div className="flex gap-2">
        <button onClick={() => setSubTab('main')} className="text-xs px-3 py-1.5 rounded-lg border border-navy-600/30 text-gray-400 hover:text-white hover:border-gray-500 transition-colors">By Created Date</button>
        <button className="text-xs px-3 py-1.5 rounded-lg bg-cyan-500/20 text-cyan-300 border border-cyan-500/40">Actualized Admits</button>
        <button onClick={() => setSubTab('takeaways')} className="text-xs px-3 py-1.5 rounded-lg border border-navy-600/30 text-gray-400 hover:text-white hover:border-gray-500 transition-colors">Clarion Takeaways</button>
      </div>
      <ActualizedAdmitsView type="leads" startDate={startDate} endDate={endDate} />
    </div>
  )

  // Sub-tab: Key Takeaways
  if (subTab === 'takeaways') return (
    <div className="space-y-5">
      <div className="flex gap-2">
        <button onClick={() => setSubTab('main')} className="text-xs px-3 py-1.5 rounded-lg border border-navy-600/30 text-gray-400 hover:text-white hover:border-gray-500 transition-colors">By Created Date</button>
        <button onClick={() => setSubTab('admits')} className="text-xs px-3 py-1.5 rounded-lg border border-navy-600/30 text-gray-400 hover:text-white hover:border-gray-500 transition-colors">Actualized Admits</button>
        <button className="text-xs px-3 py-1.5 rounded-lg bg-cyan-500/20 text-cyan-300 border border-cyan-500/40">Clarion Takeaways</button>
      </div>
      <KeyTakeawaysView reportType="sf_leads" />
    </div>
  )

  // Source group detail view (replaces normal tab content)
  if (detailGroup) return <SourceGroupDetailLeads groupName={detailGroup} startDate={startDate} endDate={endDate} onBack={() => setDetailGroup(null)} />

  if (loading) return <LoadingState />
  if (error) return <ErrorState message={error} />
  if (!data) return null

  const { summary, trend, source_breakdown, owner_performance, source_performance, staleness, conversion, utm_breakdown, velocity, leads } = data
  const cm = summary.conversion_metrics
  const FUNNEL_STAGES = ['new', 'pending_vob', 'viable_vob', 'pitched', 'admitted'] as const

  return (
    <div className="space-y-5">
      {/* Sub-tab switcher */}
      <div className="flex gap-2">
        <button className="text-xs px-3 py-1.5 rounded-lg bg-cyan-500/20 text-cyan-300 border border-cyan-500/40">By Created Date</button>
        <button onClick={() => setSubTab('admits')} className="text-xs px-3 py-1.5 rounded-lg border border-navy-600/30 text-gray-400 hover:text-white hover:border-gray-500 transition-colors">Actualized Admits</button>
        <button onClick={() => setSubTab('takeaways')} className="text-xs px-3 py-1.5 rounded-lg border border-navy-600/30 text-gray-400 hover:text-white hover:border-gray-500 transition-colors">Clarion Takeaways</button>
      </div>

      {/* Source View Switcher */}
      <SourceViewSwitcher
        sourceGroups={data.filter_options.source_groups}
        activeGroup={sourceGroup}
        onSelect={(g) => { setSourceGroup(g); setFilterOwner(''); setFilterStage('') }}
      />

      {/* KPI Cards — 7 cards */}
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-3">
        <KPICard label="Total Leads" value={formatNumber(summary.total_leads)} icon={<Users className="w-3.5 h-3.5" />} gradient="from-cyan-500 to-blue-600" />
        <KPICard label="VOB Rate" value={`${cm.vob_rate.toFixed(1)}%`} icon={<Percent className="w-3.5 h-3.5" />} gradient="from-amber-500 to-yellow-600" />
        <KPICard label="Viable Rate" value={`${cm.viable_rate.toFixed(1)}%`} icon={<TrendingUp className="w-3.5 h-3.5" />} gradient="from-cyan-500 to-teal-600" />
        <KPICard label="Admit Rate" value={`${cm.admit_rate.toFixed(1)}%`} icon={<Target className="w-3.5 h-3.5" />} gradient="from-purple-500 to-fuchsia-600" />
        <KPICard label="Admitted" value={formatNumber(summary.funnel.find(f => f.stage === 'admitted')?.count || 0)} icon={<CheckCircle2 className="w-3.5 h-3.5" />} gradient="from-emerald-500 to-green-600" />
        <KPICard label="Converted" value={formatNumber(conversion.converted_count)} sub={`${conversion.conversion_rate.toFixed(1)}% rate`} icon={<RefreshCw className="w-3.5 h-3.5" />} gradient="from-blue-500 to-indigo-600" />
        <KPICard label="Pending VOB" value={formatNumber(summary.funnel.find(f => f.stage === 'pending_vob')?.count || 0)} icon={<Activity className="w-3.5 h-3.5" />} gradient="from-yellow-500 to-amber-600" />
        {data.referred_out_count != null && data.referred_out_count > 0 && (
          <KPICard label="Referred Out" value={formatNumber(data.referred_out_count)} icon={<ArrowLeft className="w-3.5 h-3.5" />} gradient="from-gray-500 to-gray-600" />
        )}
      </div>

      {/* Daily Trend */}
      {trend.daily.length > 0 && (
        <Section title="New Leads Per Day">
          <CountTrendChart data={trend.daily} color="#22d3ee" />
        </Section>
      )}

      {/* Funnel */}
      <Section title="Lead Funnel">
        <FunnelViz stages={summary.funnel} onStageClick={(s) => setDrawerStage(s)} />
      </Section>

      <StageDetailDrawer stage={drawerStage} onClose={() => setDrawerStage(null)} />

      {/* Status Distribution + State Breakdown */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {data.status_distribution && data.status_distribution.length > 0 && (
          <Section title="Lead Status Distribution">
            <ResponsiveContainer width="100%" height={250}>
              <PieChart>
                <Pie data={data.status_distribution.slice(0, 10)} dataKey="count" nameKey="status" cx="50%" cy="50%" outerRadius={90} innerRadius={50} paddingAngle={2} label={(entry: Record<string, unknown>) => `${entry.status} (${((entry.percent as number) * 100).toFixed(0)}%)`} labelLine={false}>
                  {data.status_distribution.slice(0, 10).map((_, i) => (
                    <Cell key={i} fill={['#22d3ee', '#c084fc', '#4ade80', '#fbbf24', '#f87171', '#60a5fa', '#fb923c', '#a78bfa', '#34d399', '#f472b6'][i % 10]} />
                  ))}
                </Pie>
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155', borderRadius: 8, fontSize: 11 }} />
              </PieChart>
            </ResponsiveContainer>
          </Section>
        )}
        {data.state_breakdown && data.state_breakdown.length > 0 && (
          <Section title="Top States by Lead Volume">
            <ResponsiveContainer width="100%" height={250}>
              <BarChart data={data.state_breakdown.slice(0, 10)} layout="vertical">
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis type="number" tick={{ fontSize: 10, fill: '#6b7280' }} />
                <YAxis type="category" dataKey="state" tick={{ fontSize: 11, fill: '#9ca3af' }} width={50} />
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155', borderRadius: 8, fontSize: 11 }} />
                <Bar dataKey="count" fill="#22d3ee" barSize={12} radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </Section>
        )}
      </div>

      {/* Activity Staleness */}
      <Section title="Activity Staleness">
        <StalenessCards data={staleness} />
      </Section>

      {/* Conversion Velocity */}
      <Section title="Conversion Velocity">
        <VelocityCards data={velocity} />
      </Section>

      {/* Source Breakdown */}
      {source_breakdown.length > 0 && (() => {
        const hasSpend = source_breakdown.some(r => r.spend && r.spend > 0)
        return (
        <Section title={<>Lead Source Breakdown <span className="text-[10px] text-gray-600 font-normal normal-case tracking-normal ml-2">Click a source to explore</span></>}>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-navy-700/40">
                  <th className="w-8 pb-2"></th>
                  <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Source</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Total</th>
                  {FUNNEL_STAGES.map(s => (
                    <th key={s} className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">
                      {STAGE_LABELS[s] || s}
                    </th>
                  ))}
                  {hasSpend && <>
                    <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Spend</th>
                    <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">CPL</th>
                    <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">CPA</th>
                  </>}
                  <th className="w-8 pb-2"></th>
                </tr>
              </thead>
              <tbody>
                {source_breakdown.map((row) => (
                  <Fragment key={row.group_name}>
                    <tr className="group border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors cursor-pointer" onClick={() => setDetailGroup(row.group_name)}>
                      <td className="py-2.5 w-8 text-center">
                        {row.source_values && row.source_values.length > 0 && (
                          <button onClick={(e) => { e.stopPropagation(); toggleSourceExpand(row.group_name) }} className="text-gray-500 hover:text-gray-300 transition-colors">
                            {expandedSources.has(row.group_name) ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                          </button>
                        )}
                      </td>
                      <td className="py-2.5 pr-4 text-gray-200 font-medium group-hover:text-cyan-400 transition-colors">{row.group_label}</td>
                      <td className="py-2.5 pr-4 text-right text-white font-semibold">{row.total}</td>
                      {FUNNEL_STAGES.map(s => (
                        <td key={s} className="py-2.5 pr-4 text-right text-gray-400">{(row as unknown as Record<string, number>)[s] || 0}</td>
                      ))}
                      {hasSpend && <>
                        <td className="py-2.5 pr-4 text-right text-cyan-400 font-medium">{row.spend ? formatCurrency(row.spend) : '—'}</td>
                        <td className="py-2.5 pr-4 text-right text-gray-400">{row.cpl != null ? formatCurrency(row.cpl) : '—'}</td>
                        <td className="py-2.5 pr-4 text-right text-gray-400">{row.cpa != null ? formatCurrency(row.cpa) : '—'}</td>
                      </>}
                      <td className="py-2.5 w-8 text-center"><ChevronRight size={14} className="text-gray-600 opacity-0 group-hover:opacity-100 transition-opacity" /></td>
                    </tr>
                    {expandedSources.has(row.group_name) && row.source_values?.map((sv) => (
                      <Fragment key={`${row.group_name}-${sv.source_value}`}>
                        <tr className="border-b border-navy-800/20 bg-navy-900/30">
                          <td></td>
                          <td className="py-2 pr-4 pl-4 text-gray-400 text-xs">{sv.source_value}</td>
                          <td className="py-2 pr-4 text-right text-gray-500 text-xs">{sv.total}</td>
                          {FUNNEL_STAGES.map(s => (
                            <td key={s} className="py-2 pr-4 text-right text-gray-500 text-xs">{(sv as unknown as Record<string, number>)[s] || 0}</td>
                          ))}
                          {hasSpend && <>
                            <td className="py-2 pr-4 text-right text-cyan-400/70 text-xs">{sv.spend ? formatCurrency(sv.spend) : '—'}</td>
                            <td className="py-2 pr-4 text-right text-gray-500 text-xs">{sv.cpl != null ? formatCurrency(sv.cpl) : '—'}</td>
                            <td className="py-2 pr-4 text-right text-gray-500 text-xs">{sv.cpa != null ? formatCurrency(sv.cpa) : '—'}</td>
                          </>}
                        </tr>
                        {sv.campaigns && sv.campaigns.length > 0 && (
                          <tr className="bg-navy-900/20">
                            <td></td>
                            <td colSpan={FUNNEL_STAGES.length + 1 + (hasSpend ? 3 : 0) + 1} className="py-1.5 pl-6 pb-2">
                              <div className="flex flex-wrap gap-1.5">
                                {sv.campaigns.map((c) => (
                                  <span key={c.campaign_id} className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium ${
                                    c.platform === 'google_ads'
                                      ? 'bg-blue-500/10 text-blue-400 border border-blue-500/20'
                                      : 'bg-purple-500/10 text-purple-400 border border-purple-500/20'
                                  }`}>
                                    {c.platform === 'google_ads' ? 'Google' : 'Meta'}: {c.campaign_name}
                                  </span>
                                ))}
                              </div>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    ))}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
        )
      })()}

      {/* Owner Performance */}
      {owner_performance.length > 0 && (
        <Section title={<>Owner Performance <span className="text-[10px] text-gray-600 font-normal normal-case tracking-normal ml-2">Click to filter by owner</span></>}>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-navy-700/40">
                  <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Owner</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Total</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Admit Rate</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Stale</th>
                  {FUNNEL_STAGES.map(s => (
                    <th key={s} className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">
                      {STAGE_LABELS[s] || s}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {owner_performance.map((row) => (
                  <tr key={row.owner_name} className={`group border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors cursor-pointer ${filterOwner === row.owner_name ? 'bg-cyan-500/15 border-l-2 border-l-cyan-400' : ''}`} onClick={() => setFilterOwner(filterOwner === row.owner_name ? '' : row.owner_name)}>
                    <td className="py-2.5 pr-4 text-gray-200 font-medium group-hover:text-cyan-400 transition-colors">{row.owner_name}</td>
                    <td className="py-2.5 pr-4 text-right text-white font-semibold">{row.total}</td>
                    <td className="py-2.5 pr-4 text-right">
                      <span className={`font-semibold ${row.admit_rate >= 15 ? 'text-emerald-400' : row.admit_rate >= 5 ? 'text-amber-400' : 'text-red-400'}`}>
                        {row.admit_rate.toFixed(1)}%
                      </span>
                    </td>
                    <td className="py-2.5 pr-4 text-right">
                      <span className={row.stale_leads > 0 ? 'text-amber-400' : 'text-gray-600'}>{row.stale_leads}</span>
                    </td>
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

      {/* Source Admit Performance */}
      {source_performance.length > 0 && (
        <Section title="Source Admit Performance">
          <div className="space-y-3">
            {source_performance.map((s) => (
              <div key={s.group_name} className="flex items-center gap-3">
                <span className="w-24 text-xs text-gray-300 shrink-0">{s.group_label}</span>
                <div className="flex-1">
                  <div className="flex items-center gap-2 mb-1">
                    <span className="text-xs text-gray-400">{s.total} leads</span>
                    <span className="text-xs text-emerald-400 font-semibold">{s.admitted} admitted</span>
                  </div>
                  <div className="h-5 rounded bg-navy-900/60 overflow-hidden">
                    <div className="h-full rounded flex items-center px-2" style={{
                      width: `${Math.max(s.admit_rate, 2)}%`,
                      backgroundColor: s.admit_rate >= 15 ? '#4ade8033' : s.admit_rate >= 5 ? '#fbbf2433' : '#ef444433',
                      borderLeft: `3px solid ${s.admit_rate >= 15 ? '#4ade80' : s.admit_rate >= 5 ? '#fbbf24' : '#ef4444'}`,
                    }}>
                      <span className="text-[11px] text-white font-semibold">{s.admit_rate}%</span>
                    </div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </Section>
      )}

      {/* Stage-to-Stage Conversion */}
      {summary.funnel.length > 0 && (() => {
        const f = summary.funnel
        const getCount = (stg: string) => f.find(s => s.stage === stg)?.count || 0
        const steps = [
          { from: 'New', to: 'P. VOB', rate: _safe_div(getCount('pending_vob') * 100, getCount('new')) },
          { from: 'P. VOB', to: 'V. VOB', rate: _safe_div(getCount('viable_vob') * 100, getCount('pending_vob')) },
          { from: 'V. VOB', to: 'Pitched', rate: _safe_div(getCount('pitched') * 100, getCount('viable_vob')) },
          { from: 'Pitched', to: 'Admitted', rate: _safe_div(getCount('admitted') * 100, getCount('pitched')) },
        ]
        return (
          <Section title="Stage-to-Stage Conversion Rates">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              {steps.map((s) => (
                <div key={s.from + s.to} className="bg-navy-900/50 rounded-xl border border-navy-700/20 p-3 text-center">
                  <div className="text-[10px] text-gray-500 uppercase tracking-wider">{s.from} → {s.to}</div>
                  <div className={`text-xl font-bold mt-1 ${s.rate >= 50 ? 'text-emerald-400' : s.rate >= 25 ? 'text-amber-400' : 'text-red-400'}`}>
                    {s.rate.toFixed(1)}%
                  </div>
                </div>
              ))}
            </div>
          </Section>
        )
      })()}

      {/* Lead-to-Opportunity Conversion Analytics */}
      {conversion.converted_count > 0 && (
        <Section title="Lead-to-Opportunity Conversion">
          <div className="space-y-4">
            {/* KPI row */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="bg-navy-900/50 rounded-xl border border-navy-700/20 px-4 py-2 text-center">
                <div className="text-[10px] text-gray-500 uppercase tracking-wider">Converted</div>
                <div className="text-lg font-bold text-white mt-0.5">{formatNumber(conversion.converted_count)}</div>
              </div>
              <div className="bg-navy-900/50 rounded-xl border border-navy-700/20 px-4 py-2 text-center">
                <div className="text-[10px] text-gray-500 uppercase tracking-wider">Conversion Rate</div>
                <div className="text-lg font-bold text-cyan-400 mt-0.5">{conversion.conversion_rate.toFixed(1)}%</div>
              </div>
              <div className="bg-navy-900/50 rounded-xl border border-navy-700/20 px-4 py-2 text-center">
                <div className="text-[10px] text-gray-500 uppercase tracking-wider">Avg Days to Convert</div>
                <div className="text-lg font-bold text-amber-400 mt-0.5">{conversion.avg_days_to_convert != null ? `${conversion.avg_days_to_convert}d` : '—'}</div>
              </div>
              <div className="bg-navy-900/50 rounded-xl border border-navy-700/20 px-4 py-2 text-center">
                <div className="text-[10px] text-gray-500 uppercase tracking-wider">Not Converted</div>
                <div className="text-lg font-bold text-gray-500 mt-0.5">{formatNumber(conversion.total - conversion.converted_count)}</div>
              </div>
            </div>

            {/* By Source */}
            {conversion.by_source && conversion.by_source.length > 0 && (
              <div>
                <p className="text-[11px] text-gray-500 uppercase tracking-wider mb-2">Conversion by Source</p>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-b border-navy-700/40">
                        <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Source</th>
                        <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Total</th>
                        <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Converted</th>
                        <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Rate</th>
                      </tr>
                    </thead>
                    <tbody>
                      {conversion.by_source.map((r: { group_name: string; group_label: string; total: number; converted: number; conversion_rate: number }) => (
                        <tr key={r.group_name} className="border-b border-navy-800/30">
                          <td className="py-2 pr-4 text-gray-200">{r.group_label}</td>
                          <td className="py-2 pr-4 text-right text-white font-semibold">{formatNumber(r.total)}</td>
                          <td className="py-2 pr-4 text-right text-cyan-400">{formatNumber(r.converted)}</td>
                          <td className="py-2 pr-4 text-right">
                            <span className={`font-semibold ${r.conversion_rate >= 15 ? 'text-emerald-400' : r.conversion_rate >= 5 ? 'text-amber-400' : 'text-red-400'}`}>
                              {r.conversion_rate.toFixed(1)}%
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* By Owner (top 10) */}
            {conversion.by_owner && conversion.by_owner.length > 0 && (
              <div>
                <p className="text-[11px] text-gray-500 uppercase tracking-wider mb-2">Conversion by Owner</p>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-b border-navy-700/40">
                        <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Owner</th>
                        <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Total</th>
                        <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Converted</th>
                        <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Rate</th>
                      </tr>
                    </thead>
                    <tbody>
                      {conversion.by_owner.map((r: { owner_name: string; total: number; converted: number; conversion_rate: number }) => (
                        <tr key={r.owner_name} className="border-b border-navy-800/30">
                          <td className="py-2 pr-4 text-gray-200">{r.owner_name}</td>
                          <td className="py-2 pr-4 text-right text-white font-semibold">{formatNumber(r.total)}</td>
                          <td className="py-2 pr-4 text-right text-cyan-400">{formatNumber(r.converted)}</td>
                          <td className="py-2 pr-4 text-right">
                            <span className={`font-semibold ${r.conversion_rate >= 15 ? 'text-emerald-400' : r.conversion_rate >= 5 ? 'text-amber-400' : 'text-red-400'}`}>
                              {r.conversion_rate.toFixed(1)}%
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        </Section>
      )}

      {/* UTM Attribution */}
      {utm_breakdown.length > 0 && (
        <Section title="UTM Source Attribution">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-navy-700/40">
                  <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">UTM Source</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Leads</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Admitted</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Admit Rate</th>
                </tr>
              </thead>
              <tbody>
                {utm_breakdown.map((r) => (
                  <tr key={r.utm_source} className="border-b border-navy-800/30">
                    <td className="py-2 pr-4 text-gray-200">{r.utm_source}</td>
                    <td className="py-2 pr-4 text-right text-white font-semibold">{r.count}</td>
                    <td className="py-2 pr-4 text-right text-emerald-400">{r.admitted}</td>
                    <td className="py-2 pr-4 text-right">
                      <span className={`font-semibold ${r.admit_rate >= 15 ? 'text-emerald-400' : r.admit_rate >= 5 ? 'text-amber-400' : 'text-red-400'}`}>
                        {r.admit_rate.toFixed(1)}%
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {/* Lead List with filter chips */}
      <Section title="Leads">
        <FilterChips owner={filterOwner} stage={filterStage} onClearOwner={() => setFilterOwner('')} onClearStage={() => setFilterStage('')} />
        {!leads || leads.leads.length === 0 ? (
          <p className="text-sm text-gray-600 text-center py-6">No leads in this period</p>
        ) : (
          <>
            <div className="overflow-x-auto mt-3">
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
  const [subTab, setSubTab] = useState<'main' | 'admits' | 'takeaways'>('main')
  const [data, setData] = useState<SFOppsBatchResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [page, setPage] = useState(1)
  const [sourceGroup, setSourceGroup] = useState('')
  const [filterOwner, setFilterOwner] = useState('')
  const [filterStage, setFilterStage] = useState('')
  const [sortBy, setSortBy] = useState('created_date')
  const [sortDir, setSortDir] = useState('desc')
  const [drawerStage, setDrawerStage] = useState<SFFunnelStage | null>(null)
  // Source group detail view
  const [detailGroup, setDetailGroup] = useState<string | null>(null)
  // Source drill-down (expandable rows)
  const [expandedSources, setExpandedSources] = useState<Set<string>>(new Set())
  const toggleSourceExpand = (gn: string) => {
    setExpandedSources(prev => { const next = new Set(prev); next.has(gn) ? next.delete(gn) : next.add(gn); return next })
  }

  const loadData = useCallback(() => {
    setLoading(true); setError(null)
    synthReportApi.getSFOppsBatch({
      startDate, endDate, sourceGroup: sourceGroup || undefined,
      owner: filterOwner || undefined, stage: filterStage || undefined,
      sortBy, sortDir, page: 1, pageSize: 25,
    })
      .then(d => { setData(d); setPage(1); setExpandedSources(new Set()) })
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [startDate, endDate, sourceGroup, filterOwner, filterStage, sortBy, sortDir])

  useEffect(() => { loadData() }, [loadData])

  const loadPage = useCallback((p: number) => {
    synthReportApi.getSFOppsList({
      startDate, endDate, sourceGroup: sourceGroup || undefined,
      owner: filterOwner || undefined, stage: filterStage || undefined,
      sortBy, sortDir, page: p, pageSize: 25,
    }).then(o => { if (data) { setData({ ...data, leads: o }); setPage(p) } })
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [startDate, endDate, sourceGroup, filterOwner, filterStage, sortBy, sortDir, data])

  const handleSort = (field: string) => {
    if (sortBy === field) { setSortDir(d => d === 'asc' ? 'desc' : 'asc') }
    else { setSortBy(field); setSortDir('desc') }
  }

  // Source group detail view (replaces normal tab content)
  // Sub-tab: Actualized Admits
  if (subTab === 'admits') return (
    <div className="space-y-5">
      <div className="flex gap-2">
        <button onClick={() => setSubTab('main')} className="text-xs px-3 py-1.5 rounded-lg border border-navy-600/30 text-gray-400 hover:text-white hover:border-gray-500 transition-colors">By Created Date</button>
        <button className="text-xs px-3 py-1.5 rounded-lg bg-cyan-500/20 text-cyan-300 border border-cyan-500/40">Actualized Admits</button>
        <button onClick={() => setSubTab('takeaways')} className="text-xs px-3 py-1.5 rounded-lg border border-navy-600/30 text-gray-400 hover:text-white hover:border-gray-500 transition-colors">Clarion Takeaways</button>
      </div>
      <ActualizedAdmitsView type="opps" startDate={startDate} endDate={endDate} />
    </div>
  )

  // Sub-tab: Key Takeaways
  if (subTab === 'takeaways') return (
    <div className="space-y-5">
      <div className="flex gap-2">
        <button onClick={() => setSubTab('main')} className="text-xs px-3 py-1.5 rounded-lg border border-navy-600/30 text-gray-400 hover:text-white hover:border-gray-500 transition-colors">By Created Date</button>
        <button onClick={() => setSubTab('admits')} className="text-xs px-3 py-1.5 rounded-lg border border-navy-600/30 text-gray-400 hover:text-white hover:border-gray-500 transition-colors">Actualized Admits</button>
        <button className="text-xs px-3 py-1.5 rounded-lg bg-cyan-500/20 text-cyan-300 border border-cyan-500/40">Clarion Takeaways</button>
      </div>
      <KeyTakeawaysView reportType="sf_opps" />
    </div>
  )

  if (detailGroup) return <SourceGroupDetailOpps groupName={detailGroup} startDate={startDate} endDate={endDate} onBack={() => setDetailGroup(null)} />

  if (loading) return <LoadingState />
  if (error) return <ErrorState message={error} />
  if (!data) return null

  const { summary, trend, source_breakdown, owner_performance, source_performance, staleness, velocity, leads: opps } = data
  const cm = summary.conversion_metrics
  const admitted = summary.funnel.find(f => f.stage === 'admitted')
  const FUNNEL_STAGES = ['new', 'pending_vob', 'viable_vob', 'pitched', 'admitted'] as const

  return (
    <div className="space-y-5">
      {/* Sub-tab switcher */}
      <div className="flex gap-2">
        <button className="text-xs px-3 py-1.5 rounded-lg bg-cyan-500/20 text-cyan-300 border border-cyan-500/40">By Created Date</button>
        <button onClick={() => setSubTab('admits')} className="text-xs px-3 py-1.5 rounded-lg border border-navy-600/30 text-gray-400 hover:text-white hover:border-gray-500 transition-colors">Actualized Admits</button>
        <button onClick={() => setSubTab('takeaways')} className="text-xs px-3 py-1.5 rounded-lg border border-navy-600/30 text-gray-400 hover:text-white hover:border-gray-500 transition-colors">Clarion Takeaways</button>
      </div>

      {/* Source View Switcher */}
      <SourceViewSwitcher
        sourceGroups={data.filter_options.source_groups}
        activeGroup={sourceGroup}
        onSelect={(g) => { setSourceGroup(g); setFilterOwner(''); setFilterStage('') }}
      />

      {/* KPI Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-7 gap-3">
        <KPICard label="Total Opps" value={formatNumber(summary.total_opportunities)} icon={<Users className="w-3.5 h-3.5" />} gradient="from-cyan-500 to-blue-600" />
        <KPICard label="Pipeline" value={cm.pipeline_value > 0 ? formatCurrency(cm.pipeline_value) : 'N/A'} icon={<Activity className="w-3.5 h-3.5" />} gradient="from-amber-500 to-yellow-600" />
        <KPICard label="Win Rate" value={`${cm.win_rate.toFixed(1)}%`} icon={<Target className="w-3.5 h-3.5" />} gradient="from-purple-500 to-fuchsia-600" />
        <KPICard label="Avg Deal" value={cm.avg_deal_size > 0 ? formatCurrency(cm.avg_deal_size) : 'N/A'} icon={<TrendingUp className="w-3.5 h-3.5" />} gradient="from-cyan-500 to-teal-600" />
        <KPICard label="Admitted" value={formatNumber(admitted?.count || 0)} sub={admitted?.amount && admitted.amount > 0 ? formatCurrency(admitted.amount) : undefined} icon={<CheckCircle2 className="w-3.5 h-3.5" />} gradient="from-emerald-500 to-green-600" />
        <KPICard label="Total Amount" value={summary.total_amount > 0 ? formatCurrency(summary.total_amount) : 'N/A'} icon={<DollarSign className="w-3.5 h-3.5" />} gradient="from-emerald-500 to-teal-600" />
        {data.referred_out_count != null && data.referred_out_count > 0 && (
          <KPICard label="Referred Out" value={formatNumber(data.referred_out_count)} icon={<ArrowLeft className="w-3.5 h-3.5" />} gradient="from-gray-500 to-gray-600" />
        )}
      </div>

      {/* Daily Trend */}
      {trend.daily.length > 0 && (
        <Section title="New Opportunities Per Day">
          <CountTrendChart data={trend.daily} color="#10b981" />
        </Section>
      )}

      {/* Funnel */}
      <Section title="Opportunity Funnel">
        <FunnelViz stages={summary.funnel} showAmounts onStageClick={(s) => setDrawerStage(s)} />
      </Section>

      <StageDetailDrawer stage={drawerStage} onClose={() => setDrawerStage(null)} />

      {/* Status Distribution */}
      {data.status_distribution && data.status_distribution.length > 0 && (
        <Section title="Opportunity Stage Distribution">
          <ResponsiveContainer width="100%" height={250}>
            <PieChart>
              <Pie data={data.status_distribution.slice(0, 10)} dataKey="count" nameKey="status" cx="50%" cy="50%" outerRadius={90} innerRadius={50} paddingAngle={2} label={(entry: Record<string, unknown>) => `${entry.status} (${((entry.percent as number) * 100).toFixed(0)}%)`} labelLine={false}>
                {data.status_distribution.slice(0, 10).map((_, i) => (
                  <Cell key={i} fill={['#22d3ee', '#c084fc', '#4ade80', '#fbbf24', '#f87171', '#60a5fa', '#fb923c', '#a78bfa', '#34d399', '#f472b6'][i % 10]} />
                ))}
              </Pie>
              <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155', borderRadius: 8, fontSize: 11 }} />
            </PieChart>
          </ResponsiveContainer>
        </Section>
      )}

      {/* Activity Staleness */}
      <Section title="Activity Staleness">
        <StalenessCards data={staleness} />
      </Section>

      {/* Conversion Velocity */}
      <Section title="Conversion Velocity">
        <VelocityCards data={velocity} />
      </Section>

      {/* Source Breakdown */}
      {source_breakdown.length > 0 && (() => {
        const hasSpend = source_breakdown.some(r => r.spend && r.spend > 0)
        return (
        <Section title={<>Source Breakdown <span className="text-[10px] text-gray-600 font-normal normal-case tracking-normal ml-2">Click a source to explore</span></>}>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-navy-700/40">
                  <th className="w-8 pb-2"></th>
                  <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Source</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Count</th>
                  {FUNNEL_STAGES.map(s => (
                    <th key={s} className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">
                      {STAGE_LABELS[s] || s}
                    </th>
                  ))}
                  {hasSpend && <>
                    <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Spend</th>
                    <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">CPL</th>
                    <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">CPA</th>
                  </>}
                  <th className="w-8 pb-2"></th>
                </tr>
              </thead>
              <tbody>
                {source_breakdown.map((row) => (
                  <Fragment key={row.group_name}>
                    <tr className="group border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors cursor-pointer" onClick={() => setDetailGroup(row.group_name)}>
                      <td className="py-2.5 w-8 text-center">
                        {row.source_values && row.source_values.length > 0 && (
                          <button onClick={(e) => { e.stopPropagation(); toggleSourceExpand(row.group_name) }} className="text-gray-500 hover:text-gray-300 transition-colors">
                            {expandedSources.has(row.group_name) ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                          </button>
                        )}
                      </td>
                      <td className="py-2.5 pr-4 text-gray-200 font-medium group-hover:text-cyan-400 transition-colors">{row.group_label}</td>
                      <td className="py-2.5 pr-4 text-right text-white font-semibold">{row.total_count}</td>
                      {FUNNEL_STAGES.map(s => (
                        <td key={s} className="py-2.5 pr-4 text-right text-gray-400">{row.stages[s]?.count || 0}</td>
                      ))}
                      {hasSpend && <>
                        <td className="py-2.5 pr-4 text-right text-cyan-400 font-medium">{row.spend ? formatCurrency(row.spend) : '—'}</td>
                        <td className="py-2.5 pr-4 text-right text-gray-400">{row.cpl != null ? formatCurrency(row.cpl) : '—'}</td>
                        <td className="py-2.5 pr-4 text-right text-gray-400">{row.cpa != null ? formatCurrency(row.cpa) : '—'}</td>
                      </>}
                      <td className="py-2.5 w-8 text-center"><ChevronRight size={14} className="text-gray-600 opacity-0 group-hover:opacity-100 transition-opacity" /></td>
                    </tr>
                    {expandedSources.has(row.group_name) && row.source_values?.map((sv) => (
                      <Fragment key={`${row.group_name}-${sv.source_value}`}>
                        <tr className="border-b border-navy-800/20 bg-navy-900/30">
                          <td></td>
                          <td className="py-2 pr-4 pl-4 text-gray-400 text-xs">{sv.source_value}</td>
                          <td className="py-2 pr-4 text-right text-gray-500 text-xs">{sv.total_count}</td>
                          {FUNNEL_STAGES.map(s => (
                            <td key={s} className="py-2 pr-4 text-right text-gray-500 text-xs">{sv.stages[s]?.count || 0}</td>
                          ))}
                          {hasSpend && <>
                            <td className="py-2 pr-4 text-right text-cyan-400/70 text-xs">{sv.spend ? formatCurrency(sv.spend) : '—'}</td>
                            <td className="py-2 pr-4 text-right text-gray-500 text-xs">{sv.cpl != null ? formatCurrency(sv.cpl) : '—'}</td>
                            <td className="py-2 pr-4 text-right text-gray-500 text-xs">{sv.cpa != null ? formatCurrency(sv.cpa) : '—'}</td>
                          </>}
                        </tr>
                        {sv.campaigns && sv.campaigns.length > 0 && (
                          <tr className="bg-navy-900/20">
                            <td></td>
                            <td colSpan={FUNNEL_STAGES.length + 1 + (hasSpend ? 3 : 0) + 1} className="py-1.5 pl-6 pb-2">
                              <div className="flex flex-wrap gap-1.5">
                                {sv.campaigns.map((c) => (
                                  <span key={c.campaign_id} className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium ${
                                    c.platform === 'google_ads'
                                      ? 'bg-blue-500/10 text-blue-400 border border-blue-500/20'
                                      : 'bg-purple-500/10 text-purple-400 border border-purple-500/20'
                                  }`}>
                                    {c.platform === 'google_ads' ? 'Google' : 'Meta'}: {c.campaign_name}
                                  </span>
                                ))}
                              </div>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    ))}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
        )
      })()}

      {/* Owner Performance */}
      {owner_performance.length > 0 && (
        <Section title={<>Owner Performance <span className="text-[10px] text-gray-600 font-normal normal-case tracking-normal ml-2">Click to filter by owner</span></>}>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-navy-700/40">
                  <th className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Owner</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Count</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Win Rate</th>
                  <th className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">Stale</th>
                  {FUNNEL_STAGES.map(s => (
                    <th key={s} className="text-right text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4">
                      {STAGE_LABELS[s] || s}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {owner_performance.map((row) => (
                  <tr key={row.owner_name} className={`group border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors cursor-pointer ${filterOwner === row.owner_name ? 'bg-cyan-500/15 border-l-2 border-l-cyan-400' : ''}`} onClick={() => setFilterOwner(filterOwner === row.owner_name ? '' : row.owner_name)}>
                    <td className="py-2.5 pr-4 text-gray-200 font-medium group-hover:text-cyan-400 transition-colors">{row.owner_name}</td>
                    <td className="py-2.5 pr-4 text-right text-white font-semibold">{row.total_count}</td>
                    <td className="py-2.5 pr-4 text-right">
                      <span className={`font-semibold ${row.admit_rate >= 15 ? 'text-emerald-400' : row.admit_rate >= 5 ? 'text-amber-400' : 'text-red-400'}`}>
                        {row.admit_rate.toFixed(1)}%
                      </span>
                    </td>
                    <td className="py-2.5 pr-4 text-right">
                      <span className={row.stale_opps > 0 ? 'text-amber-400' : 'text-gray-600'}>{row.stale_opps}</span>
                    </td>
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

      {/* Source Admit Performance */}
      {source_performance.length > 0 && (
        <Section title="Source Admit Performance">
          <div className="space-y-3">
            {source_performance.map((s) => (
              <div key={s.group_name} className="flex items-center gap-3">
                <span className="w-24 text-xs text-gray-300 shrink-0">{s.group_label}</span>
                <div className="flex-1">
                  <div className="flex items-center gap-2 mb-1">
                    <span className="text-xs text-gray-400">{s.total} opps</span>
                    <span className="text-xs text-emerald-400 font-semibold">{s.admitted} admitted</span>
                  </div>
                  <div className="h-5 rounded bg-navy-900/60 overflow-hidden">
                    <div className="h-full rounded flex items-center px-2" style={{
                      width: `${Math.max(s.admit_rate, 2)}%`,
                      backgroundColor: s.admit_rate >= 15 ? '#4ade8033' : s.admit_rate >= 5 ? '#fbbf2433' : '#ef444433',
                      borderLeft: `3px solid ${s.admit_rate >= 15 ? '#4ade80' : s.admit_rate >= 5 ? '#fbbf24' : '#ef4444'}`,
                    }}>
                      <span className="text-[11px] text-white font-semibold">{s.admit_rate}%</span>
                    </div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </Section>
      )}

      {/* Stage-to-Stage Conversion */}
      {summary.funnel.length > 0 && (() => {
        const f = summary.funnel
        const getCount = (stg: string) => f.find(s => s.stage === stg)?.count || 0
        const steps = [
          { from: 'New', to: 'P. VOB', rate: _safe_div(getCount('pending_vob') * 100, getCount('new')) },
          { from: 'P. VOB', to: 'V. VOB', rate: _safe_div(getCount('viable_vob') * 100, getCount('pending_vob')) },
          { from: 'V. VOB', to: 'Pitched', rate: _safe_div(getCount('pitched') * 100, getCount('viable_vob')) },
          { from: 'Pitched', to: 'Admitted', rate: _safe_div(getCount('admitted') * 100, getCount('pitched')) },
        ]
        return (
          <Section title="Stage-to-Stage Conversion">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              {steps.map((s) => (
                <div key={s.from + s.to} className="bg-navy-900/50 rounded-xl border border-navy-700/20 p-3 text-center">
                  <div className="text-[10px] text-gray-500 uppercase tracking-wider">{s.from} → {s.to}</div>
                  <div className={`text-xl font-bold mt-1 ${s.rate >= 50 ? 'text-emerald-400' : s.rate >= 25 ? 'text-amber-400' : 'text-red-400'}`}>
                    {s.rate.toFixed(1)}%
                  </div>
                </div>
              ))}
            </div>
          </Section>
        )
      })()}

      {/* Opportunity List */}
      <Section title="Opportunities">
        <FilterChips owner={filterOwner} stage={filterStage} onClearOwner={() => setFilterOwner('')} onClearStage={() => setFilterStage('')} />
        {!opps || opps.opportunities.length === 0 ? (
          <p className="text-sm text-gray-600 text-center py-6">No opportunities in this period</p>
        ) : (
          <>
            <div className="overflow-x-auto mt-3">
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

type TabKey = 'overview' | 'google_ads' | 'meta_ads' | 'sf_leads' | 'sf_opportunities'

const TAB_META: Record<TabKey, { label: string; icon: React.ReactNode; color: string }> = {
  overview: { label: 'Overview', icon: <Eye className="w-4 h-4" />, color: '#f59e0b' },
  google_ads: { label: 'Google Ads', icon: <BarChart3 className="w-4 h-4" />, color: '#3b82f6' },
  meta_ads: { label: 'Meta Ads', icon: <Megaphone className="w-4 h-4" />, color: '#8b5cf6' },
  sf_leads: { label: 'SF Leads', icon: <Users className="w-4 h-4" />, color: '#22d3ee' },
  sf_opportunities: { label: 'SF Opps', icon: <DollarSign className="w-4 h-4" />, color: '#10b981' },
}

// ===========================================================================
// Main Page
// ===========================================================================

export interface SynthReportProps {
  /** When true, skip the standalone-page chrome (full-screen wrapper,
   *  background glows, BackButton/HomeLogo/ModuleHeader/ProfileButton
   *  header). Used when mounted inline as a Mission Control tab so the
   *  MC header isn't doubled up. */
  embedded?: boolean
}

export function SynthReport({ embedded = false }: SynthReportProps = {}) {
  const [searchParams, setSearchParams] = useSearchParams()
  const reportRef = useRef<HTMLDivElement>(null)

  const [startDate, setStartDate] = useState(daysAgo(29))
  const [endDate, setEndDate] = useState(isoDate(TODAY))
  const [tabs, setTabs] = useState<AvailableTabs | null>(null)
  const [loadingTabs, setLoadingTabs] = useState(true)
  const [downloadingPdf, setDownloadingPdf] = useState(false)

  // Active tab from URL search params — persists across refresh and date changes
  const urlTab = searchParams.get('tab') as TabKey | null
  const [activeTab, setActiveTabState] = useState<TabKey | null>(urlTab)
  const setActiveTab = useCallback((tab: TabKey) => {
    setActiveTabState(tab)
    setSearchParams(prev => { prev.set('tab', tab); return prev }, { replace: true })
  }, [setSearchParams])

  // Load available tabs
  useEffect(() => {
    setLoadingTabs(true)
    synthReportApi.getAvailableTabs()
      .then((t) => {
        setTabs(t)
        // Use URL tab if valid, otherwise default to overview
        const anyData = t.google_ads || t.meta_ads || t.sf_leads || t.sf_opportunities
        const allTabs: TabKey[] = ['overview', 'google_ads', 'meta_ads', 'sf_leads', 'sf_opportunities']
        if (urlTab && (urlTab === 'overview' ? anyData : t[urlTab as keyof AvailableTabs])) {
          setActiveTabState(urlTab)
        } else if (anyData) {
          setActiveTab('overview')
        } else {
          const first = allTabs.find(k => k !== 'overview' && t[k as keyof AvailableTabs])
          if (first) setActiveTab(first)
        }
      })
      .catch(() => setTabs(null))
      .finally(() => setLoadingTabs(false))
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const availableTabKeys: TabKey[] = tabs
    ? [
        ...((tabs.google_ads || tabs.meta_ads || tabs.sf_leads || tabs.sf_opportunities) ? ['overview' as TabKey] : []),
        ...(['google_ads', 'meta_ads', 'sf_leads', 'sf_opportunities'] as TabKey[]).filter(k => tabs[k as keyof AvailableTabs]),
      ]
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

  const body = (
    <div ref={reportRef} className={embedded ? 'space-y-5 relative' : 'max-w-screen-2xl mx-auto px-6 py-6 space-y-5 relative'}>

        {/* Controls: Date range — embedded mode pulls the PDF download
         *  into this row since the standalone-page header is hidden. */}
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
            {embedded && (
              <button
                onClick={downloadPdf}
                disabled={downloadingPdf || loadingTabs}
                className="ml-auto flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-cyan-300 hover:text-white bg-cyan-500/10 hover:bg-cyan-500/20 border border-cyan-500/30 hover:border-cyan-400/60 rounded-xl transition-all duration-200 disabled:opacity-40 disabled:cursor-not-allowed"
              >
                {downloadingPdf ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
                {downloadingPdf ? 'Generating...' : 'PDF'}
              </button>
            )}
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
              {activeTab === 'overview' && <OverviewTab startDate={startDate} endDate={endDate} />}
              {activeTab === 'google_ads' && <GoogleAdsTab startDate={startDate} endDate={endDate} />}
              {activeTab === 'meta_ads' && <MetaAdsTab startDate={startDate} endDate={endDate} />}
              {activeTab === 'sf_leads' && <SFLeadsTab startDate={startDate} endDate={endDate} />}
              {activeTab === 'sf_opportunities' && <SFOppsTab startDate={startDate} endDate={endDate} />}
            </div>
          </>
        )}
    </div>
  )

  if (embedded) {
    return body
  }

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
          <div className="flex items-center gap-3 min-w-0">
            <BackButton />
            <HomeLogo size="sm" />
            <ModuleHeader
              title="SynthReport"
              subtitle="Executive Performance Dashboard"
              size="sm"
            />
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

      {body}
    </div>
  )
}
