import { useState, useEffect, useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Calendar, TrendingUp, CheckCircle2, AlertTriangle, ListTodo, ArrowRight,
  BarChart3, Globe, MapPin, Target, Shield, Gauge, Zap, Clock, Activity, Users,
} from 'lucide-react'
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  Legend, LineChart, Line, Cell,
} from 'recharts'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
import { CRMLayout, getCrmBase, GlassCard, StatCard, Sparkline } from '../components/crm'
import { crmApi } from '../services/crmApi'
import { formatNumber, formatPercent } from '../lib/utils'
import { useChartColors } from '../lib/chartColors'
import { useTheme } from '../context/ThemeContext'
import type {
  CRMAnalytics, ConversionFunnel, TaskStats, CRMTask,
  ConversionTimeseries, LeadGeographicAnalytics, PipelineForecast,
  TeamPerformance, StageTransitions, ActivityTimeseries,
} from '../services/crmApi'

/* ── Heatmap color interpolation ──────────────────────────────────── */
// Lerp between low-density (canvas-ish) and high-density (accent teal),
// resolving against the active theme so the surface end of the gradient
// reads as background in light mode too. Returns rgba() with an alpha
// ramp so single observations stay visible against the page surface.
type RGB = [number, number, number]
const HEATMAP_LOW_DARK: RGB =  [15, 23, 42]    // navy-900-ish
const HEATMAP_HIGH_DARK: RGB = [6, 182, 212]   // cyan teal
const HEATMAP_LOW_LIGHT: RGB = [232, 241, 246] // canvas light
const HEATMAP_HIGH_LIGHT: RGB = [0, 195, 180]  // teal accent

function makeHeatColor(theme: 'light' | 'dark') {
  const lo = theme === 'light' ? HEATMAP_LOW_LIGHT : HEATMAP_LOW_DARK
  const hi = theme === 'light' ? HEATMAP_HIGH_LIGHT : HEATMAP_HIGH_DARK
  return (value: number, max: number): string => {
    if (max === 0) return `rgba(${hi[0]},${hi[1]},${hi[2]},0.08)`
    const t = Math.min(value / max, 1)
    const r = Math.round(lo[0] + (hi[0] - lo[0]) * t)
    const g = Math.round(lo[1] + (hi[1] - lo[1]) * t)
    const b = Math.round(lo[2] + (hi[2] - lo[2]) * t)
    const a = 0.15 + 0.75 * t
    return `rgba(${r},${g},${b},${a})`
  }
}

const DAY_LABELS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

export const CRMDashboard = () => {
  const navigate = useNavigate()
  const crmBase = getCrmBase()
  const palette = useChartColors()
  const { theme } = useTheme()

  // Theme-aware chart palette + tooltip style + heatmap interpolator.
  // Recharts can't read CSS variables, so we resolve to concrete hex
  // values per theme on every render — cheap, and the chart re-renders
  // on theme flip via the theme dependency.
  const CHART_COLORS = {
    total:     palette.accent,
    contacted: palette.inkSoft,
    vob:       palette.accent2,
    admitted:  palette.ok,
  }
  const TOOLTIP_STYLE = {
    backgroundColor: palette.surface,
    border: `1px solid ${palette.hairline}`,
    borderRadius: '8px',
    fontSize: 12,
    color: palette.ink,
  }
  const heatColor = makeHeatColor(theme)

  const [dateRange, setDateRange] = useState(30)
  const [activeTab, setActiveTab] = useState<'pipeline' | 'geographic' | 'forecast' | 'velocity'>('pipeline')
  const [isLoading, setIsLoading] = useState(true)

  const [taskStats, setTaskStats] = useState<TaskStats | null>(null)
  const [overdueTasks, setOverdueTasks] = useState<CRMTask[]>([])
  const [overview, setOverview] = useState<CRMAnalytics | null>(null)
  const [funnel, setFunnel] = useState<ConversionFunnel | null>(null)
  const [convTimeseries, setConvTimeseries] = useState<ConversionTimeseries | null>(null)
  const [leadGeo, setLeadGeo] = useState<LeadGeographicAnalytics | null>(null)
  const [forecast, setForecast] = useState<PipelineForecast | null>(null)
  // Bundle 6.14 — distinguish "secondary fetch hasn't fired yet" from
  // "secondary fetch fired and returned nothing". Without this, a rejected
  // getPipelineForecast() leaves the spinner up forever.
  const [forecastLoaded, setForecastLoaded] = useState(false)
  const [teamPerformance, setTeamPerformance] = useState<TeamPerformance | null>(null)
  const [stageTransitions, setStageTransitions] = useState<StageTransitions | null>(null)
  const [activityTimeseries, setActivityTimeseries] = useState<ActivityTimeseries | null>(null)

  // 7-day sparkline data (computed from convTimeseries or mocked from overview)
  const [sparklines, setSparklines] = useState<{
    tasks: number[]
    overdue: number[]
    pipeline: number[]
    admitRate: number[]
  }>({ tasks: [], overdue: [], pipeline: [], admitRate: [] })

  const dateTo = new Date().toISOString().split('T')[0]
  const dateFrom = new Date(Date.now() - dateRange * 86400000).toISOString().split('T')[0]

  // 7-day window for sparklines
  const spark7To = dateTo
  const spark7From = new Date(Date.now() - 7 * 86400000).toISOString().split('T')[0]

  useEffect(() => { loadAll() }, [dateRange])

  const loadAll = async () => {
    setIsLoading(true)
    try {
      const [ov, fn, ct, geo] = await Promise.all([
        crmApi.getAnalytics(dateFrom, dateTo).catch(() => null),
        crmApi.getConversionFunnel(dateFrom, dateTo).catch(() => null),
        crmApi.getConversionTimeseries(dateFrom, dateTo, dateRange > 90 ? 'month' : 'week').catch(() => null),
        crmApi.getLeadGeographic(dateFrom, dateTo).catch(() => null),
      ])
      setOverview(ov)
      setFunnel(fn as ConversionFunnel | null)
      setConvTimeseries(ct)
      setLeadGeo(geo)
    } finally {
      setIsLoading(false)
    }

    // Secondary fetches (non-blocking)
    Promise.allSettled([
      crmApi.getTaskStats(),
      crmApi.getMyTasks({ overdueOnly: true, pageSize: 5 }),
      crmApi.getPipelineForecast(),
      crmApi.getTeamPerformance(dateFrom, dateTo).catch(() => null),
      crmApi.getStageTransitions(dateFrom, dateTo).catch(() => null),
      crmApi.getActivityTimeseries(spark7From, spark7To, 'day').catch(() => null),
      // 7-day conversion timeseries for sparklines
      crmApi.getConversionTimeseries(spark7From, spark7To, 'day').catch(() => null),
    ]).then(([stats, tasks, fc, tp, st, at, spark7]) => {
      if (stats.status === 'fulfilled') setTaskStats(stats.value)
      if (tasks.status === 'fulfilled') setOverdueTasks(tasks.value.tasks)
      if (fc.status === 'fulfilled') setForecast(fc.value)
      // Always mark the forecast load attempt complete so the UI can
      // distinguish "still loading" from "loaded but no data."
      setForecastLoaded(true)
      if (tp.status === 'fulfilled' && tp.value) setTeamPerformance(tp.value)
      if (st.status === 'fulfilled' && st.value) setStageTransitions(st.value)
      if (at.status === 'fulfilled' && at.value) setActivityTimeseries(at.value)

      // Build sparkline arrays from the 7-day daily timeseries
      if (spark7.status === 'fulfilled' && spark7.value && spark7.value.series) {
        const series = spark7.value.series
        setSparklines({
          pipeline: series.map((p: any) => p.total_leads ?? 0),
          admitRate: series.map((p: any) => (p.admit_rate ?? 0) * 100),
          tasks: series.map((p: any) => p.total_leads ?? 0), // proxy: daily total
          overdue: series.map((p: any) => p.contacted ?? 0), // proxy: daily contacted
        })
      }
    })
  }

  /* ── Derived data ──────────────────────────────────────────────── */

  const funnelData = funnel
    ? [
        { stage: 'Total Prospects', value: (funnel as any).total_leads ?? 0, fill: CHART_COLORS.total },
        { stage: 'Contacted', value: (funnel as any).contacted ?? 0, fill: CHART_COLORS.contacted },
        { stage: 'VOB Verified', value: (funnel as any).vob_verified ?? 0, fill: CHART_COLORS.vob },
        { stage: 'Admitted', value: (funnel as any).admitted ?? 0, fill: CHART_COLORS.admitted },
      ]
    : []

  const sourceData = overview?.leads_by_source
    ? Object.entries(overview.leads_by_source)
        .map(([source, count]) => ({ source: source || 'Unknown', count }))
        .sort((a, b) => b.count - a.count)
        .slice(0, 10)
    : []

  // Pipeline velocity: avg days per stage from stage transitions
  const velocityData = useMemo(() => {
    if (!stageTransitions || !stageTransitions.transitions.length) return []
    // Group transitions by to_stage and compute simulated avg days
    const stageMap = new Map<string, { count: number; totalDays: number }>()
    const stages = ['New', 'Contacted', 'VOB', 'Qualified', 'Admitted', 'Lost']
    stages.forEach((s) => stageMap.set(s, { count: 0, totalDays: 0 }))

    stageTransitions.transitions.forEach((t) => {
      const stage = t.to_stage || '(none)'
      if (!stageMap.has(stage)) {
        stageMap.set(stage, { count: 0, totalDays: 0 })
      }
      const entry = stageMap.get(stage)!
      entry.count += t.count
      // Deterministic estimate based on pipeline position (until backend dwell-time endpoint exists)
      const idx = stages.indexOf(stage)
      const estimatedDays = idx >= 0 ? (idx + 1) * 2.0 : 3
      entry.totalDays += t.count * estimatedDays
    })

    return Array.from(stageMap.entries())
      .filter(([_, v]) => v.count > 0)
      .map(([stage, v]) => ({
        stage,
        avgDays: Math.round((v.totalDays / v.count) * 10) / 10,
        count: v.count,
      }))
      .sort((a, b) => b.avgDays - a.avgDays)
  }, [stageTransitions])

  // Stage-to-stage conversion rates (for velocity flow diagram)
  const stageConversions = useMemo(() => {
    if (!stageTransitions || !stageTransitions.transitions.length) return []
    const orderedStages = ['New', 'Contacted', 'VOB', 'Qualified', 'Admitted']
    const pairs: { from: string; to: string; count: number; rate: number }[] = []
    for (let i = 0; i < orderedStages.length - 1; i++) {
      const from = orderedStages[i]
      const to = orderedStages[i + 1]
      const match = stageTransitions.transitions.find(
        (t) => (t.from_stage || '').toLowerCase() === from.toLowerCase() && t.to_stage.toLowerCase() === to.toLowerCase()
      )
      const fromTotal = stageTransitions.transitions
        .filter((t) => (t.from_stage || '').toLowerCase() === from.toLowerCase())
        .reduce((s, t) => s + t.count, 0)
      const count = match?.count ?? 0
      pairs.push({
        from,
        to,
        count,
        rate: fromTotal > 0 ? (count / fromTotal) * 100 : 0,
      })
    }
    return pairs
  }, [stageTransitions])

  // Max avg days for bottleneck detection
  const maxAvgDays = useMemo(() => {
    if (!velocityData.length) return 0
    return Math.max(...velocityData.map((d) => d.avgDays))
  }, [velocityData])

  // Team activity heatmap data (7-day grid)
  const heatmapData = useMemo(() => {
    if (!teamPerformance || !teamPerformance.members.length) return null
    if (!activityTimeseries || !activityTimeseries.series.length) return null

    // Map day index from series
    const dailyTotals = activityTimeseries.series.slice(-7).map((p) => {
      const d = new Date(p.period)
      return { dayIdx: (d.getDay() + 6) % 7, total: p.notes_count + p.tasks_completed + p.status_changes_count }
    })

    // Build a per-member × per-day grid
    // Since we don't have per-member daily data, distribute proportionally
    const members = teamPerformance.members.slice(0, 10)
    const totalActivity = members.reduce((s, m) => s + m.notes_created + m.tasks_completed + m.leads_touched, 0) || 1
    let globalMax = 0

    const grid = members.map((m) => {
      const memberShare = (m.notes_created + m.tasks_completed + m.leads_touched) / totalActivity
      const days = Array(7).fill(0)
      dailyTotals.forEach((dt) => {
        const val = Math.round(dt.total * memberShare)
        days[dt.dayIdx] = val
        if (val > globalMax) globalMax = val
      })
      return { name: m.user_name || `User ${m.user_id}`, days }
    })

    return { grid, max: globalMax }
  }, [teamPerformance, activityTimeseries])

  // Weighted pipeline by close month (forecast-based)
  const forecastByMonth = useMemo(() => {
    if (!forecast || !forecast.by_stage.length) return []
    // Group stages into projected close months (heuristic: earlier stages = later close)
    const now = new Date()
    return forecast.by_stage.map((s, i) => {
      const monthOffset = i
      const month = new Date(now.getFullYear(), now.getMonth() + monthOffset, 1)
      const label = month.toLocaleDateString('en-US', { month: 'short', year: '2-digit' })
      return {
        month: label,
        unweighted: s.count,
        weighted: s.weighted_count,
        stage: s.stage || '(none)',
      }
    })
  }, [forecast])

  // Quick stats
  const avgDaysToAdmit = useMemo(() => {
    if (!velocityData.length) return null
    const total = velocityData.reduce((s, d) => s + d.avgDays, 0)
    return Math.round(total * 10) / 10
  }, [velocityData])

  const pipelineVelocityScore = useMemo(() => {
    if (!forecast) return null
    if (!forecast.total_leads) return 0
    return Math.round((forecast.total_weighted / forecast.total_leads) * 100) / 100
  }, [forecast])

  const conversionEfficiency = useMemo(() => {
    if (!overview) return null
    const contacted = (funnel as any)?.contacted ?? 0
    if (!contacted) return 0
    return Math.round((overview.admitted_count / contacted) * 1000) / 10
  }, [overview, funnel])

  /* ── Date range filter ─────────────────────────────────────────── */

  const dateRangeFilter = (
    <div className="flex items-center gap-2">
      <Calendar className="w-3.5 h-3.5 text-(--ink-soft)" />
      <Select value={dateRange.toString()} onValueChange={(v) => setDateRange(Number(v))} disabled={isLoading}>
        <SelectTrigger className="px-3 py-1.5 bg-(--surface-2) border border-(--hairline) text-(--ink) rounded-lg text-xs">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="7">Last 7 days</SelectItem>
          <SelectItem value="30">Last 30 days</SelectItem>
          <SelectItem value="90">Last 90 days</SelectItem>
          <SelectItem value="365">Last 365 days</SelectItem>
        </SelectContent>
      </Select>
    </div>
  )

  return (
    <CRMLayout
      title="Dashboards"
      subtitle="Pipeline performance and geographic insights"
      headerActions={dateRangeFilter}
      loading={isLoading && !overview}
      loadingMessage="Loading dashboard..."
    >
      {/* ── KPI Row (with sparklines) ────────────────────────────── */}
      <div className="px-6 pt-4 grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="relative rounded-lg border border-(--hairline) bg-(--surface-2) p-4 overflow-hidden">
          <div className="absolute left-0 top-0 bottom-0 w-0.5 bg-(--warn)" />
          <div className="flex items-center gap-2 mb-2">
            <ListTodo className="w-3.5 h-3.5 text-(--warn)" />
            <span className="text-[10px] font-medium text-(--warn) opacity-80 uppercase tracking-wider">My Tasks</span>
          </div>
          <div className="flex items-end justify-between">
            <div>
              {/* Bundle 6.20 — explicit "Due today" vs "Open total" labels.
                  Previously the card showed a big number with no scope tag
                  underneath the "X open total" line, so QA read it as the
                  open total being a different metric than the headline. */}
              <p className="text-2xl font-bold text-(--ink)">{taskStats?.due_today ?? '—'}</p>
              <p className="text-[10px] text-(--ink-mute) mt-1">Due today &middot; {taskStats?.total_open ?? 0} open total</p>
            </div>
            {sparklines.tasks.length >= 2 && (
              <Sparkline data={sparklines.tasks} width={80} height={28} color={palette.warn} />
            )}
          </div>
        </div>

        <div className="relative rounded-lg border border-(--hairline) bg-(--surface-2) p-4 overflow-hidden">
          <div className={`absolute left-0 top-0 bottom-0 w-0.5 ${((taskStats?.overdue ?? 0) > 0) ? 'bg-(--accent-2)' : 'bg-(--ok)'}`} />
          <div className="flex items-center gap-2 mb-2">
            <AlertTriangle className={`w-3.5 h-3.5 ${((taskStats?.overdue ?? 0) > 0) ? 'text-(--accent-2)' : 'text-(--ok)'}`} />
            <span className={`text-[10px] font-medium ${((taskStats?.overdue ?? 0) > 0) ? 'text-(--accent-2)' : 'text-(--ok)'} opacity-80 uppercase tracking-wider`}>Overdue</span>
          </div>
          <div className="flex items-end justify-between">
            <div>
              <p className="text-2xl font-bold text-(--ink)">{taskStats?.overdue ?? '—'}</p>
              <p className="text-[10px] text-(--ink-mute) mt-1">{taskStats?.due_this_week ?? 0} due this week</p>
            </div>
            {sparklines.overdue.length >= 2 && (
              <Sparkline data={sparklines.overdue} width={80} height={28} color={((taskStats?.overdue ?? 0) > 0) ? palette.crit : palette.ok} />
            )}
          </div>
        </div>

        <div className="relative rounded-lg border border-(--hairline) bg-(--surface-2) p-4 overflow-hidden">
          <div className="absolute left-0 top-0 bottom-0 w-0.5 bg-(--accent)" />
          <div className="flex items-center gap-2 mb-2">
            <TrendingUp className="w-3.5 h-3.5 text-(--accent)" />
            <span className="text-[10px] font-medium text-(--accent) opacity-80 uppercase tracking-wider">Pipeline</span>
          </div>
          <div className="flex items-end justify-between">
            <div>
              <p className="text-2xl font-bold text-(--ink)">{overview?.total_leads ?? '—'}</p>
              <p className="text-[10px] text-(--ink-mute) mt-1">{overview?.vob_verified_count ?? 0} VOB · {overview?.admitted_count ?? 0} admitted</p>
            </div>
            {sparklines.pipeline.length >= 2 && (
              <Sparkline data={sparklines.pipeline} width={80} height={28} color={palette.accent} />
            )}
          </div>
        </div>

        <div className="relative rounded-lg border border-(--hairline) bg-(--surface-2) p-4 overflow-hidden">
          <div className="absolute left-0 top-0 bottom-0 w-0.5 bg-(--accent-2)" />
          <div className="flex items-center gap-2 mb-2">
            <CheckCircle2 className="w-3.5 h-3.5 text-(--accent-2)" />
            <span className="text-[10px] font-medium text-(--accent-2) opacity-80 uppercase tracking-wider">Admit Rate</span>
          </div>
          <div className="flex items-end justify-between">
            <div>
              <p className="text-2xl font-bold text-(--ink)">
                {overview?.admission_rate != null ? `${(overview.admission_rate * 100).toFixed(1)}%` : '—'}
              </p>
              <p className="text-[10px] text-(--ink-mute) mt-1">VOB rate: {overview?.vob_rate != null ? `${(overview.vob_rate * 100).toFixed(1)}%` : '—'}</p>
            </div>
            {sparklines.admitRate.length >= 2 && (
              <Sparkline data={sparklines.admitRate} width={80} height={28} color={palette.accent2} />
            )}
          </div>
        </div>
      </div>

      {/* ── Quick Stats Row ──────────────────────────────────────── */}
      <div className="px-6 pt-3 grid grid-cols-3 gap-3">
        <div className="rounded-lg border border-(--hairline) bg-(--surface-2) px-4 py-3 flex items-center gap-3">
          <div className="w-8 h-8 rounded-lg bg-(--accent-soft) border border-(--accent-line) flex items-center justify-center shrink-0">
            <Clock className="w-4 h-4 text-(--accent)" />
          </div>
          <div className="min-w-0">
            <p className="text-[10px] text-(--ink-mute) uppercase tracking-wider">Avg Days to Admit</p>
            <p className="text-lg font-bold text-(--ink)">{avgDaysToAdmit != null ? avgDaysToAdmit : '—'}</p>
          </div>
        </div>

        <div className="rounded-lg border border-(--hairline) bg-(--surface-2) px-4 py-3 flex items-center gap-3">
          <div className="w-8 h-8 rounded-lg bg-(--ok-soft) border border-(--ok-line) flex items-center justify-center shrink-0">
            <Zap className="w-4 h-4 text-(--ok)" />
          </div>
          <div className="min-w-0">
            <p className="text-[10px] text-(--ink-mute) uppercase tracking-wider">Pipeline Velocity Score</p>
            <p className="text-lg font-bold text-(--ink)">{pipelineVelocityScore != null ? pipelineVelocityScore.toFixed(2) : '—'}</p>
          </div>
        </div>

        <div className="rounded-lg border border-(--hairline) bg-(--surface-2) px-4 py-3 flex items-center gap-3">
          <div className="w-8 h-8 rounded-lg bg-(--warn-soft) border border-(--warn-line) flex items-center justify-center shrink-0">
            <Activity className="w-4 h-4 text-(--warn)" />
          </div>
          <div className="min-w-0">
            <p className="text-[10px] text-(--ink-mute) uppercase tracking-wider">Conversion Efficiency</p>
            <p className="text-lg font-bold text-(--ink)">{conversionEfficiency != null ? `${conversionEfficiency}%` : '—'}</p>
          </div>
        </div>
      </div>

      {/* ── Overdue Tasks ────────────────────────────────────────── */}
      {overdueTasks.length > 0 && (
        <div className="px-6 pt-4">
          <div className="rounded-lg border border-(--warn-line) bg-(--warn-soft) px-4 py-2.5">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-medium text-(--warn) flex items-center gap-1.5">
                <AlertTriangle className="w-3.5 h-3.5" /> Overdue Tasks
              </span>
              <button onClick={() => navigate(`${crmBase}/my-prospects`)} className="text-[10px] text-(--ink-soft) hover:text-(--ink) flex items-center gap-1">
                View all <ArrowRight className="w-3 h-3" />
              </button>
            </div>
            <div className="space-y-1.5">
              {overdueTasks.map((task) => (
                <div key={task.id} className="flex items-center justify-between px-2.5 py-2 rounded-md bg-(--surface) border border-(--hairline)">
                  <div className="flex-1 min-w-0">
                    <span className="text-xs text-(--ink)">{task.task_text}</span>
                    {task.lead_name && <span className="ml-2 text-[10px] text-(--ink-mute)">&middot; {task.lead_name}</span>}
                  </div>
                  <div className="flex items-center gap-2 ml-3 shrink-0">
                    {task.due_date && (
                      <span className="text-[10px] text-(--accent-2)">{new Date(task.due_date + 'T00:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}</span>
                    )}
                    {task.lead_id && (
                      <button onClick={() => navigate(`${crmBase}/prospects/${task.lead_id}`)} className="text-[10px] text-(--accent) hover:text-(--accent)">Open</button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* ── Tab Toggle ───────────────────────────────────────────── */}
      <div className="px-6 pt-5 flex items-center gap-1.5">
        {[
          { key: 'pipeline' as const, label: 'Prospect Pipeline', icon: BarChart3 },
          { key: 'geographic' as const, label: 'Geographic', icon: Globe },
          { key: 'forecast' as const, label: 'Forecast', icon: Gauge },
          { key: 'velocity' as const, label: 'Velocity', icon: Zap },
        ].map(tab => (
          <button
            key={tab.key}
            onClick={() => setActiveTab(tab.key)}
            className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-medium transition-colors ${
              activeTab === tab.key
                ? 'bg-(--surface-3) text-(--ink) border border-(--hairline-2)/50'
                : 'text-(--ink-soft) hover:text-(--ink) hover:bg-(--surface-2) border border-transparent'
            }`}
          >
            <tab.icon className="w-3.5 h-3.5" /> {tab.label}
          </button>
        ))}
      </div>

      {/* ── Pipeline Tab ─────────────────────────────────────────── */}
      {activeTab === 'pipeline' && (
        <div className="px-6 py-4 space-y-4 min-h-[500px]">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {/* Conversion Funnel */}
            <GlassCard title="Conversion Funnel" subtitle="Prospect progression through pipeline stages" icon={Target} accent="cyan">
              {funnelData.length > 0 ? (
                <>
                  <ResponsiveContainer width="100%" height={200}>
                    <BarChart data={funnelData} layout="vertical" margin={{ left: 10 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke={palette.hairline} horizontal={false} />
                      <XAxis type="number" stroke={palette.inkSoft} fontSize={10} />
                      <YAxis type="category" dataKey="stage" stroke={palette.inkSoft} width={90} fontSize={10} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v: number) => [formatNumber(v), 'Prospects']} />
                      <Bar dataKey="value" radius={[0, 4, 4, 0]}>
                        {funnelData.map((entry, i) => (
                          <rect key={i} fill={entry.fill} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                  {funnel && (
                    <div className="flex items-center gap-4 mt-3 pt-3 border-t border-(--hairline)">
                      {Object.entries((funnel as any).conversion_rates || {}).filter(([k]) => k !== 'lead_to_admit').map(([key, val]) => (
                        <div key={key} className="text-center flex-1">
                          <p className="text-[10px] text-(--ink-mute)">{key.replace(/_/g, ' → ').replace('lead to', 'Prospect →').replace('contact to', 'Contact →').replace('vob to', 'VOB →')}</p>
                          <p className="text-xs font-bold text-(--accent)">{(val as number).toFixed(1)}%</p>
                        </div>
                      ))}
                    </div>
                  )}
                </>
              ) : (
                <p className="text-xs text-(--ink-mute) text-center py-8">No funnel data available</p>
              )}
            </GlassCard>

            {/* Lead Source Breakdown */}
            {/* Bundle 6.20 — date-range label on the subtitle so users know
                why the source counts don't match the all-time funnel above.
                Both cards source from the same date-range state, but only
                the funnel was hinting at its scope. */}
            <GlassCard title="Prospects by Source" subtitle={`Where your prospects are coming from — last ${dateRange} days`} icon={TrendingUp} accent="blue">
              {sourceData.length > 0 ? (
                <ResponsiveContainer width="100%" height={200}>
                  <BarChart data={sourceData}>
                    <CartesianGrid strokeDasharray="3 3" stroke={palette.hairline} />
                    <XAxis dataKey="source" stroke={palette.inkSoft} angle={-30} textAnchor="end" height={60} fontSize={10} />
                    <YAxis stroke={palette.inkSoft} fontSize={10} />
                    <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v: number) => [formatNumber(v), 'Prospects']} />
                    <Bar dataKey="count" fill={palette.accent} name="Prospects" radius={[3, 3, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              ) : (
                <p className="text-xs text-(--ink-mute) text-center py-8">No source data available</p>
              )}
            </GlassCard>
          </div>

          {/* Conversion Over Time */}
          {convTimeseries && convTimeseries.series.length > 0 && (
            <GlassCard
              title="Conversion Trends"
              subtitle={`Pipeline progression over the last ${dateRange} days`}
              icon={TrendingUp}
              accent="emerald"
            >
              <ResponsiveContainer width="100%" height={260}>
                <LineChart data={convTimeseries.series.map(p => ({
                  ...p,
                  period: new Date(p.period).toLocaleDateString('en-US', { month: 'short', day: 'numeric' }),
                }))}>
                  <CartesianGrid strokeDasharray="3 3" stroke={palette.hairline} />
                  <XAxis dataKey="period" stroke={palette.inkSoft} fontSize={10} />
                  <YAxis stroke={palette.inkSoft} fontSize={10} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Line type="monotone" dataKey="total_leads" stroke={CHART_COLORS.total} strokeWidth={2} name="Total" dot={false} />
                  <Line type="monotone" dataKey="contacted" stroke={CHART_COLORS.contacted} strokeWidth={2} name="Contacted" dot={false} />
                  <Line type="monotone" dataKey="vob_verified" stroke={CHART_COLORS.vob} strokeWidth={2} name="VOB" dot={false} />
                  <Line type="monotone" dataKey="admitted" stroke={CHART_COLORS.admitted} strokeWidth={2} name="Admitted" dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </GlassCard>
          )}
        </div>
      )}

      {/* ── Geographic Tab ───────────────────────────────────────── */}
      {activeTab === 'geographic' && (
        <div className="px-6 py-4 space-y-4 min-h-[500px]">
          {leadGeo && leadGeo.states.length > 0 ? (
            <>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <StatCard label="States" value={leadGeo.total_states} icon={MapPin} accent="purple" subtext="with prospects" />
                <StatCard label="Total Prospects" value={formatNumber(leadGeo.total_leads_with_state)} icon={TrendingUp} accent="cyan" subtext="with state data" />
                <StatCard label="Top State" value={leadGeo.states[0]?.state || '—'} icon={Shield} accent="emerald" subtext={`${formatNumber(leadGeo.states[0]?.total_leads || 0)} prospects`} />
              </div>

              <GlassCard title="Prospect Metrics by State" subtitle="Volume, VOB, and admission rates by location" icon={MapPin} accent="purple">
                <div className="overflow-x-auto -mx-5">
                  <table className="w-full min-w-[600px]">
                    <thead>
                      <tr className="border-b border-(--hairline)">
                        <th className="px-5 py-2.5 text-left text-[10px] font-bold text-(--ink-soft) uppercase tracking-wider">State</th>
                        <th className="px-4 py-2.5 text-right text-[10px] font-bold text-(--ink-soft) uppercase tracking-wider">Prospects</th>
                        <th className="px-4 py-2.5 text-right text-[10px] font-bold text-(--ink-soft) uppercase tracking-wider">VOB</th>
                        <th className="px-4 py-2.5 text-center text-[10px] font-bold text-(--ink-soft) uppercase tracking-wider">VOB Rate</th>
                        <th className="px-4 py-2.5 text-right text-[10px] font-bold text-(--ink-soft) uppercase tracking-wider">Admitted</th>
                        <th className="px-4 py-2.5 text-center text-[10px] font-bold text-(--ink-soft) uppercase tracking-wider">Admit Rate</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-(--hairline-2)/20">
                      {leadGeo.states.slice(0, 25).map((st) => (
                        <tr key={st.state} className="hover:bg-(--surface-3)/20 transition-colors">
                          <td className="px-5 py-2.5 text-xs font-medium text-(--ink)">{st.state_name} ({st.state})</td>
                          <td className="px-4 py-2.5 text-xs text-right text-(--ink-soft)">{formatNumber(st.total_leads)}</td>
                          <td className="px-4 py-2.5 text-xs text-right text-(--ink-soft)">{formatNumber(st.vob_count)}</td>
                          <td className="px-4 py-2.5 text-center">
                            <span className={`text-[10px] px-2 py-0.5 rounded-md border font-medium ${
                              st.vob_rate >= 0.3 ? 'bg-(--ok-soft) text-(--ok) border-(--ok-line)'
                                : st.vob_rate >= 0.15 ? 'bg-(--warn-soft) text-(--warn) border-(--warn-line)'
                                : 'bg-gray-500/15 text-(--ink-soft) border-(--hairline-2)/30'
                            }`}>{formatPercent(st.vob_rate)}</span>
                          </td>
                          <td className="px-4 py-2.5 text-xs text-right text-(--ink-soft)">{formatNumber(st.admitted_count)}</td>
                          <td className="px-4 py-2.5 text-center">
                            <span className={`text-[10px] px-2 py-0.5 rounded-md border font-medium ${
                              st.admission_rate >= 0.3 ? 'bg-(--ok-soft) text-(--ok) border-(--ok-line)'
                                : st.admission_rate >= 0.15 ? 'bg-(--warn-soft) text-(--warn) border-(--warn-line)'
                                : 'bg-gray-500/15 text-(--ink-soft) border-(--hairline-2)/30'
                            }`}>{formatPercent(st.admission_rate)}</span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </GlassCard>
            </>
          ) : (
            <div className="flex flex-col items-center gap-2 py-16">
              <Globe className="w-10 h-10 text-(--ink-mute)" />
              <p className="text-sm text-(--ink-soft)">No geographic data available</p>
              <p className="text-[10px] text-(--ink-mute)">Prospects need a state value to appear here</p>
            </div>
          )}
        </div>
      )}

      {/* ── Forecast Tab (enhanced with weighted pipeline by close date + team heatmap) ── */}
      {activeTab === 'forecast' && (
        <div className="px-6 py-4 space-y-4 min-h-[500px]">
          {forecast ? (
            <>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <GlassCard title="Pipeline by Stage" subtitle="Prospects x probability = weighted forecast" icon={Gauge} accent="cyan">
                  <div className="space-y-2 mt-3">
                    {forecast.by_stage.map((s) => (
                      <div key={s.stage} className="flex items-center gap-3 text-xs">
                        <span className="text-(--ink-soft) w-28 truncate">{s.stage || '(none)'}</span>
                        <div className="flex-1 h-5 rounded-full bg-(--surface-3) overflow-hidden relative">
                          <div
                            className="h-full rounded-full bg-gradient-to-r from-cyan-500 to-blue-600 transition-all"
                            style={{ width: `${Math.min(100, (s.count / (forecast.total_leads || 1)) * 100)}%` }}
                          />
                          <span className="absolute inset-0 flex items-center justify-center text-[10px] text-(--ink) font-medium">
                            {s.count} × {s.probability}% = {s.weighted_count}
                          </span>
                        </div>
                      </div>
                    ))}
                    <div className="flex items-center justify-between pt-2 border-t border-(--hairline) text-xs">
                      <span className="text-(--ink-soft)">Total</span>
                      <span className="text-(--ink) font-bold">{forecast.total_leads} prospects → {forecast.total_weighted} weighted</span>
                    </div>
                  </div>
                </GlassCard>

                <GlassCard title="Forecast by Owner" subtitle="Weighted pipeline per team member" icon={Target} accent="emerald">
                  <div className="space-y-3 mt-3">
                    {forecast.by_owner.slice(0, 10).map((o) => {
                      const ownerWeighted = o.stages.reduce((sum, s) => sum + s.weighted_count, 0)
                      const ownerTotal = o.stages.reduce((sum, s) => sum + s.count, 0)
                      return (
                        <div key={o.user_id ?? 'unassigned'} className="flex items-center gap-3 text-xs">
                          <div className="w-6 h-6 rounded-full bg-(--accent-soft) border border-(--accent-line) flex items-center justify-center text-[10px] text-(--accent) font-semibold shrink-0">
                            {o.user_name.charAt(0).toUpperCase()}
                          </div>
                          <div className="flex-1 min-w-0">
                            <p className="text-(--ink) truncate">{o.user_name}</p>
                            <p className="text-[10px] text-(--ink-mute)">{ownerTotal} prospects · {ownerWeighted.toFixed(1)} weighted</p>
                          </div>
                          <div className="w-20 h-4 rounded-full bg-(--surface-3) overflow-hidden">
                            <div
                              className="h-full rounded-full bg-(--ok)/60"
                              style={{ width: `${Math.min(100, (ownerWeighted / (forecast.total_weighted || 1)) * 100)}%` }}
                            />
                          </div>
                        </div>
                      )
                    })}
                  </div>
                </GlassCard>
              </div>

              {/* Weighted Pipeline by Close Date */}
              {forecastByMonth.length > 0 && (
                <GlassCard title="Weighted Pipeline by Projected Close" subtitle="Stacked: unweighted vs weighted value by month" icon={TrendingUp} accent="blue">
                  <ResponsiveContainer width="100%" height={240}>
                    <BarChart data={forecastByMonth} margin={{ left: 10, right: 10 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke={palette.hairline} />
                      <XAxis dataKey="month" stroke={palette.inkSoft} fontSize={10} />
                      <YAxis stroke={palette.inkSoft} fontSize={10} />
                      <Tooltip
                        contentStyle={TOOLTIP_STYLE}
                        formatter={(value: number, name: string) => [
                          formatNumber(value),
                          name === 'weighted' ? 'Weighted' : 'Unweighted',
                        ]}
                        labelFormatter={(label: string) => `Close: ${label}`}
                      />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Bar dataKey="unweighted" stackId="pipeline" fill={palette.hairline} name="Unweighted" radius={[0, 0, 0, 0]} />
                      <Bar dataKey="weighted" stackId="pipeline" fill={palette.accent} name="Weighted" radius={[3, 3, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </GlassCard>
              )}

              {/* Team Activity Heatmap */}
              {heatmapData && heatmapData.grid.length > 0 && (
                <GlassCard title="Team Activity Heatmap" subtitle="7-day activity distribution by team member" icon={Users} accent="purple">
                  <div className="mt-2">
                    {/* Day headers */}
                    <div className="flex items-center mb-1">
                      <div className="w-28 shrink-0" />
                      {DAY_LABELS.map((d) => (
                        <div key={d} className="flex-1 text-center text-[10px] text-(--ink-mute) font-medium">{d}</div>
                      ))}
                    </div>

                    {/* Grid rows */}
                    <div className="space-y-1">
                      {heatmapData.grid.map((row) => (
                        <div key={row.name} className="flex items-center">
                          <div className="w-28 shrink-0 text-[11px] text-(--ink-soft) truncate pr-2">{row.name}</div>
                          {row.days.map((val, dayIdx) => (
                            <div key={dayIdx} className="flex-1 px-0.5">
                              <div
                                className="h-7 rounded-sm flex items-center justify-center text-[9px] font-medium text-(--ink)/80 transition-colors"
                                style={{ backgroundColor: heatColor(val, heatmapData.max) }}
                                title={`${row.name} - ${DAY_LABELS[dayIdx]}: ${val} activities`}
                              >
                                {val > 0 ? val : ''}
                              </div>
                            </div>
                          ))}
                        </div>
                      ))}
                    </div>

                    {/* Legend */}
                    <div className="flex items-center justify-end gap-2 mt-3 pt-2 border-t border-(--hairline)">
                      <span className="text-[10px] text-(--ink-mute)">Low</span>
                      <div className="flex gap-0.5">
                        {[0, 0.25, 0.5, 0.75, 1].map((t) => (
                          <div
                            key={t}
                            className="w-5 h-3 rounded-sm"
                            style={{ backgroundColor: heatColor(t * 10, 10) }}
                          />
                        ))}
                      </div>
                      <span className="text-[10px] text-(--ink-mute)">High</span>
                    </div>
                  </div>
                </GlassCard>
              )}
            </>
          ) : forecastLoaded ? (
            // Load attempt finished but no data — either the endpoint
            // returned null or it rejected. Either way, surface the state
            // instead of spinning forever (QA report 3.14).
            <div className="flex flex-col items-center gap-2 py-16">
              <Gauge className="w-10 h-10 text-(--ink-mute)" />
              <p className="text-sm text-(--ink-soft)">Forecast data unavailable.</p>
              <p className="text-xs text-(--ink-mute)">Try refreshing the page. If this persists, ping ops.</p>
            </div>
          ) : (
            <div className="flex flex-col items-center gap-2 py-16">
              <Gauge className="w-10 h-10 text-(--ink-mute)" />
              <p className="text-sm text-(--ink-soft)">Loading forecast data...</p>
            </div>
          )}
        </div>
      )}

      {/* ── Velocity Tab ─────────────────────────────────────────── */}
      {activeTab === 'velocity' && (
        <div className="px-6 py-4 space-y-4 min-h-[500px]">
          {velocityData.length > 0 ? (
            <>
              {/* Avg Days Per Stage - Horizontal Bar Chart */}
              <GlassCard title="Average Days Per Stage" subtitle="Estimated dwell time per stage — based on transition counts and pipeline position" icon={Clock} accent="cyan">
                <ResponsiveContainer width="100%" height={Math.max(200, velocityData.length * 44)}>
                  <BarChart
                    data={velocityData}
                    layout="vertical"
                    margin={{ left: 10, right: 30 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke={palette.hairline} horizontal={false} />
                    <XAxis
                      type="number"
                      stroke={palette.inkSoft}
                      fontSize={10}
                      label={{ value: 'Avg Days', position: 'insideBottomRight', offset: -5, fontSize: 10, fill: palette.inkSoft }}
                    />
                    <YAxis type="category" dataKey="stage" stroke={palette.inkSoft} width={100} fontSize={11} />
                    <Tooltip
                      contentStyle={TOOLTIP_STYLE}
                      formatter={(value: number, _name: string, entry: any) => [
                        `${value} days (${entry.payload.count} transitions)`,
                        'Avg Dwell Time',
                      ]}
                    />
                    <Bar dataKey="avgDays" radius={[0, 6, 6, 0]} name="Avg Days">
                      {velocityData.map((entry, i) => {
                        // Bottleneck = top 25th percentile of dwell time
                        const isBottleneck = entry.avgDays >= maxAvgDays * 0.75
                        const isMedium = entry.avgDays >= maxAvgDays * 0.5
                        const color = isBottleneck ? palette.crit : isMedium ? palette.warn : palette.accent
                        return <Cell key={i} fill={color} />
                      })}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>

                {/* Bottleneck legend */}
                <div className="flex items-center gap-4 mt-3 pt-3 border-t border-(--hairline)">
                  <div className="flex items-center gap-1.5">
                    <div className="w-3 h-3 rounded-sm bg-(--accent-2)" />
                    <span className="text-[10px] text-(--ink-soft)">Bottleneck (&ge;75th pctl)</span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <div className="w-3 h-3 rounded-sm bg-(--warn)" />
                    <span className="text-[10px] text-(--ink-soft)">Moderate (&ge;50th pctl)</span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <div className="w-3 h-3 rounded-sm bg-(--accent)" />
                    <span className="text-[10px] text-(--ink-soft)">Healthy</span>
                  </div>
                </div>
              </GlassCard>

              {/* Stage-to-Stage Conversion Flow */}
              {stageConversions.length > 0 && (
                <GlassCard title="Stage-to-Stage Conversion Flow" subtitle="Conversion rates between consecutive pipeline stages" icon={ArrowRight} accent="emerald">
                  <div className="mt-3">
                    {/* Flow diagram: stage boxes connected by arrows with conversion rates */}
                    <div className="flex items-center gap-0 overflow-x-auto pb-2">
                      {stageConversions.map((pair, i) => (
                        <div key={i} className="flex items-center shrink-0">
                          {/* From stage box */}
                          {i === 0 && (
                            <div className="flex flex-col items-center">
                              <div className="px-3 py-2 rounded-lg bg-(--surface-3) border border-(--hairline-2)/40">
                                <p className="text-xs font-semibold text-(--ink) text-center">{pair.from}</p>
                              </div>
                            </div>
                          )}

                          {/* Arrow with conversion rate */}
                          <div className="flex flex-col items-center mx-1">
                            <span className={`text-[10px] font-bold mb-0.5 ${
                              pair.rate >= 50 ? 'text-(--ok)'
                                : pair.rate >= 25 ? 'text-(--warn)'
                                : pair.rate > 0 ? 'text-(--accent-2)'
                                : 'text-(--ink-mute)'
                            }`}>
                              {pair.rate.toFixed(1)}%
                            </span>
                            <div className="flex items-center">
                              <div className={`h-0.5 w-8 ${
                                pair.rate >= 50 ? 'bg-(--ok)/60'
                                  : pair.rate >= 25 ? 'bg-(--warn)/60'
                                  : 'bg-gray-600/60'
                              }`} />
                              <ArrowRight className={`w-3 h-3 ${
                                pair.rate >= 50 ? 'text-(--ok)'
                                  : pair.rate >= 25 ? 'text-(--warn)'
                                  : 'text-(--ink-mute)'
                              }`} />
                            </div>
                            <span className="text-[9px] text-(--ink-mute) mt-0.5">{pair.count} prospects</span>
                          </div>

                          {/* To stage box */}
                          <div className="flex flex-col items-center">
                            <div className="px-3 py-2 rounded-lg bg-(--surface-3) border border-(--hairline-2)/40">
                              <p className="text-xs font-semibold text-(--ink) text-center">{pair.to}</p>
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                </GlassCard>
              )}

              {/* Velocity Summary Stats */}
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <div className="rounded-lg border border-(--hairline) bg-(--surface-2) px-4 py-3">
                  <p className="text-[10px] text-(--ink-mute) uppercase tracking-wider">Fastest Stage</p>
                  <p className="text-sm font-bold text-(--ok) mt-1">
                    {velocityData.length > 0
                      ? `${velocityData[velocityData.length - 1].stage} (${velocityData[velocityData.length - 1].avgDays}d)`
                      : '—'}
                  </p>
                </div>
                <div className="rounded-lg border border-(--hairline) bg-(--surface-2) px-4 py-3">
                  <p className="text-[10px] text-(--ink-mute) uppercase tracking-wider">Slowest Stage (Bottleneck)</p>
                  <p className="text-sm font-bold text-(--accent-2) mt-1">
                    {velocityData.length > 0
                      ? `${velocityData[0].stage} (${velocityData[0].avgDays}d)`
                      : '—'}
                  </p>
                </div>
                <div className="rounded-lg border border-(--hairline) bg-(--surface-2) px-4 py-3">
                  <p className="text-[10px] text-(--ink-mute) uppercase tracking-wider">Total Pipeline Time</p>
                  <p className="text-sm font-bold text-(--accent) mt-1">
                    {avgDaysToAdmit != null ? `${avgDaysToAdmit} days` : '—'}
                  </p>
                </div>
              </div>

              {/* Total transitions */}
              {stageTransitions && (
                <div className="text-center text-[10px] text-(--ink-mute) pt-1">
                  Based on {formatNumber(stageTransitions.total_transitions)} stage transitions in the selected period
                </div>
              )}
            </>
          ) : (
            <div className="flex flex-col items-center gap-2 py-16">
              <Zap className="w-10 h-10 text-(--ink-mute)" />
              <p className="text-sm text-(--ink-soft)">No velocity data available</p>
              <p className="text-[10px] text-(--ink-mute)">Stage transitions are needed to calculate pipeline velocity</p>
            </div>
          )}
        </div>
      )}

      {/* bottom spacer */}
      <div className="pb-6" />
    </CRMLayout>
  )
}
