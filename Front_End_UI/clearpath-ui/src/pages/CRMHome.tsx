import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { PieChart, Pie, Cell, ResponsiveContainer } from 'recharts'
import {
  Target, TrendingUp, CalendarClock,
  Plus, Phone, ListChecks, AlertTriangle, CheckCircle2, Clock,
  Zap, FileText, ChevronRight, Eye,
  Mail, ArrowRight,
} from 'lucide-react'
import { CRMLayout, getCrmBase, GlassCard, GlassCardFooterLink, Sparkline } from '../components/crm'
import { crmApi, contactApi } from '../services/crmApi'
import { useChartColors } from '../lib/chartColors'
import { usePicklists } from '../hooks/usePicklists'
import { CRMProvider, useCRM } from '../contexts/CRMContext'
import type {
  CRMAnalytics, CRMTask, ContactStats, TaskStats, PitchNoteSummary,
  LeadListItem, OppStageStats, Signal, QuotaResponse, QuotaWeek,
} from '../services/crmApi'

type DonutSlice = { label: string; value: number; color: string }

const COLOR_EMPTY = 'rgba(148, 163, 184, 0.18)'
const FooterLink = GlassCardFooterLink

/* ================================================================
 * Donut (reused in VOB sidebar card)
 * ================================================================ */
const DonutWithLegend = ({
  slices, centerValue, centerLabel, legend,
}: {
  slices: DonutSlice[]; centerValue: string; centerLabel: string
  legend: { color: string; label: string }[]
}) => {
  const total = slices.reduce((s, x) => s + x.value, 0)
  const data = total > 0 ? slices : [{ label: 'empty', value: 1, color: COLOR_EMPTY }]
  return (
    <div className="flex items-center gap-5 w-full">
      <div className="relative w-[120px] h-[120px] shrink-0" style={{ minWidth: 120, minHeight: 120 }}>
        <ResponsiveContainer width={120} height={120}>
          <PieChart>
            <Pie data={data} innerRadius={44} outerRadius={58} paddingAngle={total > 0 ? 2 : 0} dataKey="value" stroke="none" startAngle={90} endAngle={-270} isAnimationActive={false}>
              {data.map((slice, i) => <Cell key={i} fill={slice.color} />)}
            </Pie>
          </PieChart>
        </ResponsiveContainer>
        <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
          <span className="text-xl font-bold text-(--ink) leading-none">{centerValue}</span>
          <span className="text-[10px] text-(--ink-soft) mt-1 tracking-wide">{centerLabel}</span>
        </div>
      </div>
      <ul className="flex flex-col gap-1.5 text-xs">
        {legend.map((item, i) => (
          <li key={i} className="flex items-center gap-2">
            <span className="inline-block w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: item.color }} />
            <span className="text-(--ink-soft) whitespace-nowrap">{item.label}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

/* ================================================================
 * Greeting
 * ================================================================ */
const greeting = () => {
  const h = new Date().getHours()
  if (h < 12) return 'Good morning'
  if (h < 18) return 'Good afternoon'
  return 'Good evening'
}

/* ================================================================
 * Worklist helpers
 * ================================================================ */
const FALLBACK_STAGE_ORDER = ['pending_vob', 'needs_assessment', 'approved_to_admit', 'rebook', 'pending_admit', 'admitted', 'long_term_follow_up']
const FALLBACK_STAGE_LABEL: Record<string, string> = {
  pending_vob: 'Pending VOB', needs_assessment: 'Needs Assessment',
  approved_to_admit: 'Approved to Admit', rebook: 'Rebook',
  pending_admit: 'Pending Admit', admitted: 'Admitted',
  long_term_follow_up: 'Long Term Follow Up',
}

type WorklistFilter = 'all' | 'hot' | 'cooling' | 'vob' | 'today' | 'mine'

function classifyHeat(lead: LeadListItem): 'hot' | 'cooling' | 'cold' {
  const lastMs = lead.last_activity_at ? Date.now() - new Date(lead.last_activity_at).getTime() : Infinity
  const hrs = lastMs / 3600000
  if (hrs < 24) return 'hot'
  if (hrs < 72) return 'cooling'
  return 'cold'
}

function lastTouchHrs(lead: LeadListItem): number {
  if (!lead.last_activity_at) return 999
  return Math.round((Date.now() - new Date(lead.last_activity_at).getTime()) / 3600000)
}

function deriveFlag(lead: LeadListItem): string | null {
  const touch = lastTouchHrs(lead)
  if (lead.admitted) return 'admit-today'
  const st = (lead.status || '').toLowerCase()
  if (!lead.vob_verified && (st === 'vob' || st === 'pending_vob')) return 'vob-pending'
  if (touch > 72) return 'silent'
  if (touch > 48) return 'cooling'
  return null
}

function deriveScore(lead: LeadListItem): number {
  // Simple deterministic score until backend ML exists
  let s = 40
  if (lead.vob_verified) s += 20
  if (lead.admitted) s += 15
  if (lead.lead_score) s = Math.max(s, lead.lead_score)
  const touch = lastTouchHrs(lead)
  if (touch < 12) s += 15
  else if (touch < 24) s += 10
  else if (touch > 72) s -= 15
  return Math.max(0, Math.min(100, s))
}

function initials(name: string | null): string {
  if (!name) return '??'
  const parts = name.trim().split(/\s+/)
  if (parts.length >= 2) return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
  return name.slice(0, 2).toUpperCase()
}

/* ================================================================
 * Main Component
 * ================================================================ */
const CRMHomeInner = () => {
  const navigate = useNavigate()
  const crmBase = getCrmBase()
  const firstName = (localStorage.getItem('user_name') || 'team').split(' ')[0]
  const currentUserId = Number(localStorage.getItem('user_id') || 0) || null
  const { getOptions } = usePicklists()
  const { orgCrmConfig } = useCRM()
  const isManager = orgCrmConfig.user_role === 'admin' || orgCrmConfig.user_role === 'owner'

  // Dynamic pipeline stages from org picklist (falls back to hardcoded)
  const { STAGE_ORDER, STAGE_LABEL, statusToStage } = useMemo(() => {
    const pipelineValues = getOptions('pipeline_stage')
    if (pipelineValues.length > 0) {
      const order = pipelineValues.map(p => p.value)
      const labels: Record<string, string> = {}
      const s2s: Record<string, string> = {}
      pipelineValues.forEach(p => {
        labels[p.value] = p.label
        // A picklist row can declare maps_to_status in metadata — map that status back to this stage value
        const mapped = p.metadata_json?.maps_to_status as string | undefined
        if (mapped) s2s[mapped] = p.value
        s2s[p.value] = p.value // identity
      })
      return { STAGE_ORDER: order, STAGE_LABEL: labels, statusToStage: s2s }
    }
    // Map old/common lead statuses to the fallback pipeline stages
    const fallbackS2S: Record<string, string> = {
      new: 'pending_vob', open: 'pending_vob', pending_vob: 'pending_vob',
      contacted: 'needs_assessment', needs_assessment: 'needs_assessment',
      vob: 'pending_vob', vob_verified: 'approved_to_admit',
      follow_up: 'rebook', rebook: 'rebook',
      qualified: 'pending_admit', pending_admit: 'pending_admit',
      admitted: 'admitted',
      long_term_follow_up: 'long_term_follow_up',
      approved_to_admit: 'approved_to_admit',
    }
    return { STAGE_ORDER: FALLBACK_STAGE_ORDER, STAGE_LABEL: FALLBACK_STAGE_LABEL, statusToStage: fallbackS2S }
  }, [getOptions])
  const palette = useChartColors()

  const COLOR_CYAN = palette.accent
  const COLOR_EMERALD = palette.ok
  const COLOR_ROSE = palette.accent2
  const COLOR_AMBER = palette.warn

  // ── State ──────────────────────────────────────────────────────────
  const [analytics, setAnalytics] = useState<CRMAnalytics | null>(null)
  const [quarterAnalytics, setQuarterAnalytics] = useState<CRMAnalytics | null>(null)
  const [todaysTasks, setTodaysTasks] = useState<CRMTask[]>([])
  const [overdueTasks, setOverdueTasks] = useState<CRMTask[]>([])

  // Bundle 6.16 — mark a task done from the Today's Agenda card. Optimistic
  // drop from both lists, then PATCH; on failure, log and let the next
  // refresh reconcile (we don't roll back the optimistic state because the
  // user already saw the row disappear and a revert mid-flow is worse UX
  // than a stale optimistic state that the next page refresh fixes).
  const completeTaskFromAgenda = useCallback(async (task: CRMTask) => {
    if (!task.lead_id || task.status === 'done') return
    setOverdueTasks((prev) => prev.filter((t) => t.id !== task.id))
    setTodaysTasks((prev) => prev.filter((t) => t.id !== task.id))
    try {
      await crmApi.updateLeadTask(task.lead_id, task.id, { status: 'done' })
    } catch (e) {
      console.error('Failed to complete task from agenda:', e)
    }
  }, [])
  const [taskStats, setTaskStats] = useState<TaskStats | null>(null)
  const [contactStats, setContactStats] = useState<ContactStats | null>(null)
  const [myLeadsBuckets, setMyLeadsBuckets] = useState<Record<string, number>>({})
  const [sparkPipeline, setSparkPipeline] = useState<number[]>([])
  const [sparkAdmitted, setSparkAdmitted] = useState<number[]>([])
  const [recentPitchNotes, setRecentPitchNotes] = useState<PitchNoteSummary[]>([])
  const [worklistLeads, setWorklistLeads] = useState<LeadListItem[]>([])
  const [stageStats, setStageStats] = useState<OppStageStats[]>([])
  const [signals, setSignals] = useState<Signal[]>([])
  const [quota, setQuota] = useState<QuotaResponse | null>(null)
  const [narration, setNarration] = useState<string>('')
  const [narrationLoaded, setNarrationLoaded] = useState(false)
  const [loading, setLoading] = useState(true)

  // Worklist local state
  const [wlFilter, setWlFilter] = useState<WorklistFilter>('all')
  const [wlSort, setWlSort] = useState<'score' | 'aged' | 'last'>('score')
  const [wlSelected, setWlSelected] = useState<LeadListItem | null>(null)
  const [wlDensity, setWlDensity] = useState<'comfortable' | 'compact'>('comfortable')

  // ── Data fetching ──────────────────────────────────────────────────
  useEffect(() => {
    let cancelled = false
    const now = new Date()
    const qMonth = Math.floor(now.getMonth() / 3) * 3
    const quarterStart = new Date(now.getFullYear(), qMonth, 1).toISOString().slice(0, 10)
    const today = now.toISOString().slice(0, 10)
    const spark7From = new Date(Date.now() - 7 * 86400000).toISOString().slice(0, 10)

    ;(async () => {
      try {
        // Pitch notes are manager-only — fetched in a separate effect that
        // depends on isManager, so the main fetch isn't re-run when the role
        // resolves from the default 'member' after the config API responds.
        const [a, qa, allTasks, ts, cs, ml, spark7, stages] = await Promise.all([
          crmApi.getAnalytics().catch(() => null),
          crmApi.getAnalytics(quarterStart, today).catch(() => null),
          crmApi.getMyTasks({ pageSize: 200 }).catch(() => ({ tasks: [] as CRMTask[] })),
          crmApi.getTaskStats().catch(() => null),
          contactApi.getStats().catch(() => null),
          crmApi.getMyLeads({ page_size: 50, owner: 'all', created: 'all' }).catch(() => null),
          crmApi.getConversionTimeseries(spark7From, today, 'day').catch(() => null),
          crmApi.getOpportunitiesByStage().catch(() => []),
        ])
        if (!cancelled) {
          setAnalytics(a)
          setQuarterAnalytics(qa)
          const tasks: CRMTask[] = (allTasks as any).tasks || []
          setOverdueTasks(tasks.filter(t => t.due_date && t.due_date.slice(0, 10) < today && t.status !== 'done'))
          setTodaysTasks(tasks.filter(t => t.due_date && t.due_date.slice(0, 10) === today && t.status !== 'done'))
          setTaskStats(ts)
          setContactStats(cs)
          if (ml) {
            if ((ml as any).buckets) setMyLeadsBuckets((ml as any).buckets)
            if ((ml as any).leads) setWorklistLeads((ml as any).leads)
          }
          if (spark7 && spark7.series && spark7.series.length >= 2) {
            setSparkPipeline(spark7.series.map((p: any) => p.total_leads ?? 0))
            setSparkAdmitted(spark7.series.map((p: any) => p.admitted ?? 0))
          }
          if (stages) setStageStats(stages)
        }
      } finally {
        if (!cancelled) setLoading(false)
      }

      // Secondary non-blocking fetches (signals, quota, narration)
      if (!cancelled) {
        Promise.allSettled([
          crmApi.getSignals(),
          crmApi.getQuota(),
          crmApi.getNarration(),
        ]).then(([sig, q, nar]) => {
          if (cancelled) return
          if (sig.status === 'fulfilled' && sig.value.signals) setSignals(sig.value.signals)
          if (q.status === 'fulfilled') setQuota(q.value)
          if (nar.status === 'fulfilled' && nar.value.narration) setNarration(nar.value.narration)
          setNarrationLoaded(true)
        })
      }
    })()
    return () => { cancelled = true }
  }, [])

  // Pitch notes — separate effect so it only runs (or re-runs) when the
  // user_role resolves from the default 'member' to admin/owner.
  useEffect(() => {
    if (!isManager) {
      setRecentPitchNotes([])
      return
    }
    let cancelled = false
    crmApi.getRecentPitchNotes(5).then(r => {
      if (!cancelled && r?.notes) setRecentPitchNotes(r.notes)
    }).catch(() => {})
    return () => { cancelled = true }
  }, [isManager])

  // ── Derived data ───────────────────────────────────────────────────
  const vobRate = Math.round((analytics?.vob_rate || 0) * 100)
  const totalLeads = analytics?.total_leads || 0
  const overdueLeads = myLeadsBuckets.overdue || 0
  const admitRate = analytics?.admission_rate != null ? Math.round(analytics.admission_rate * 100) : 0

  // ── Worklist filtering/sorting ─────────────────────────────────────
  // Use server-side computed fields when available, fall back to client-side
  const enrichedLeads = useMemo(() =>
    worklistLeads.map(l => ({
      ...l,
      _heat: (l as any).heat || classifyHeat(l),
      _touchHrs: (l as any).last_touch_hrs ?? lastTouchHrs(l),
      _flag: deriveFlag(l),
      _score: (l as any).clarion_score ?? deriveScore(l),
    })),
    [worklistLeads],
  )

  const filteredLeads = useMemo(() => {
    let list = enrichedLeads
    if (wlFilter === 'hot') list = list.filter(l => l._heat === 'hot')
    else if (wlFilter === 'cooling') list = list.filter(l => l._heat === 'cooling' || l._heat === 'cold')
    else if (wlFilter === 'vob') list = list.filter(l => !l.vob_verified)
    else if (wlFilter === 'today') list = list.filter(l => l.activity_bucket === 'due_today' || l.activity_bucket === 'overdue')
    else if (wlFilter === 'mine' && currentUserId) list = list.filter(l => l.assigned_to_user_id === currentUserId || l.lead_owner_user_id === currentUserId)
    // 'all' shows everything

    if (wlSort === 'score') list = [...list].sort((a, b) => b._score - a._score)
    else if (wlSort === 'aged') list = [...list].sort((a, b) => b._touchHrs - a._touchHrs)
    else if (wlSort === 'last') list = [...list].sort((a, b) => a._touchHrs - b._touchHrs)
    return list
  }, [enrichedLeads, wlFilter, wlSort, currentUserId])

  const filterCounts = useMemo(() => ({
    all: enrichedLeads.length,
    hot: enrichedLeads.filter(l => l._heat === 'hot').length,
    cooling: enrichedLeads.filter(l => l._heat === 'cooling' || l._heat === 'cold').length,
    vob: enrichedLeads.filter(l => !l.vob_verified).length,
    today: enrichedLeads.filter(l => l.activity_bucket === 'due_today' || l.activity_bucket === 'overdue').length,
    mine: currentUserId ? enrichedLeads.filter(l => l.assigned_to_user_id === currentUserId || l.lead_owner_user_id === currentUserId).length : enrichedLeads.length,
  }), [enrichedLeads, currentUserId])

  // Pipeline stage data for sidebar
  const pipelineData = useMemo(() => {
    if (stageStats.length > 0) return stageStats
    // Fallback: derive from analytics leads_by_status
    const byStatus = analytics?.leads_by_status || {}
    return Object.entries(byStatus)
      .filter(([k]) => !['deleted', 'inactive'].includes(k))
      .map(([stage_name, count]) => ({ stage_name, count, total_amount: 0 }))
      .sort((a, b) => b.count - a.count)
  }, [stageStats, analytics])

  const pipelineMax = Math.max(1, ...pipelineData.map(d => d.count))
  const pipelineTotal = pipelineData.reduce((s, d) => s + d.count, 0)

  // Quota from backend (falls back to client-side computation)
  const quotaTarget = quota?.target ?? 18
  const quotaCurrent = quota?.current ?? quarterAnalytics?.admitted_count ?? 0
  const now = new Date()
  const quotaDaysLeft = quota?.days_left ?? (() => {
    const qMonth = Math.floor(now.getMonth() / 3) * 3
    const quarterEnd = new Date(now.getFullYear(), qMonth + 3, 1) // first day of next quarter (matches backend)
    return Math.max(0, Math.floor((quarterEnd.getTime() - now.getTime()) / 86400000))
  })()
  const quotaQuarterLength = quota?.quarter_length ?? (() => {
    const qMonth = Math.floor(now.getMonth() / 3) * 3
    const qStart = new Date(now.getFullYear(), qMonth, 1)
    const qEnd = new Date(now.getFullYear(), qMonth + 3, 1)
    return Math.round((qEnd.getTime() - qStart.getTime()) / 86400000)
  })()
  const quotaPaceDelta = quota?.pace_delta ?? 0
  const quotaProgressPct = quota?.progress_pct ?? Math.round((quotaCurrent / Math.max(quotaTarget, 1)) * 100)
  const quotaWeekly: QuotaWeek[] = quota?.weekly ?? []

  // ── Quick actions ──────────────────────────────────────────────────
  const quickActions = (
    <div className="flex items-center gap-2">
      <button onClick={() => navigate(`${crmBase}/prospects`)}
        className="px-3.5 py-1.5 rounded-full bg-(--accent-soft) border border-(--accent-line) text-(--accent) hover:bg-(--accent)/25 text-xs font-medium flex items-center gap-1.5 transition-colors">
        <Plus className="w-3.5 h-3.5" /> New Prospect
      </button>
      <button onClick={() => navigate(`${crmBase}/my-prospects`)}
        className="px-3.5 py-1.5 rounded-full bg-(--surface-2) border border-(--hairline) text-(--ink-soft) hover:text-(--ink) hover:bg-(--surface-3) text-xs flex items-center gap-1.5 transition-colors">
        <Phone className="w-3.5 h-3.5" /> My Prospects
      </button>
      <button onClick={() => navigate(`${crmBase}/dashboard`)}
        className="px-3.5 py-1.5 rounded-full bg-(--surface-2) border border-(--hairline) text-(--ink-soft) hover:text-(--ink) hover:bg-(--surface-3) text-xs flex items-center gap-1.5 transition-colors">
        <ListChecks className="w-3.5 h-3.5" /> Dashboard
      </button>
    </div>
  )

  // ── Flag styles ────────────────────────────────────────────────────
  const FLAG_STYLES: Record<string, { label: string; cls: string }> = {
    'admit-today': { label: 'Admit today', cls: 'text-(--accent) bg-(--accent-soft)' },
    'vob-pending': { label: 'VOB pending', cls: 'text-amber-400 bg-amber-500/12' },
    'cooling': { label: 'Cooling', cls: 'text-(--ink-mute) bg-(--surface-3)' },
    'silent': { label: 'Silent', cls: 'text-(--ink-mute) bg-(--surface-3)' },
  }

  return (
    <CRMLayout
      loading={loading}
      loadingMessage="Loading Seller Hub..."
      title="Seller Hub"
      subtitle={`${greeting()}, ${firstName}. Time to turn prospects into admissions.`}
      headerActions={quickActions}
    >
      {/* ── HERO ──────────────────────────────────────────────────── */}
      <div className="px-6 pb-4">
        <div className="rounded-2xl border border-(--hairline) bg-(--surface) overflow-hidden">

          {/* Clarion Live narration — uses backend /crm/narration (Claude Haiku) with template fallback */}
          <div className="px-6 py-5 flex items-center gap-5">
            <span className="inline-flex items-center gap-2 px-3 py-1.5 bg-(--accent-soft) border border-(--accent-line) rounded-full text-[10px] font-bold tracking-[0.14em] uppercase text-(--accent) whitespace-nowrap shrink-0">
              <span className="w-1.5 h-1.5 rounded-full bg-(--accent) shadow-[0_0_8px_var(--accent)] animate-pulse" />
              Clarion · Live
            </span>
            <div className="text-base font-medium text-(--ink) leading-snug" style={{ letterSpacing: '-0.018em' }}>
              {narration ? (
                <span>{narration}</span>
              ) : !narrationLoaded ? (
                <span className="inline-block h-4 w-72 rounded bg-(--surface-3) animate-pulse" />
              ) : overdueTasks.length > 0 || overdueLeads > 0 ? (
                <>
                  <span className="text-(--accent-2)">{overdueTasks.length + overdueLeads} items need attention.</span>{' '}
                  {overdueLeads > 0 && <span>{overdueLeads} prospect{overdueLeads !== 1 ? 's' : ''} overdue. </span>}
                  {overdueTasks.length > 0 && <span className="text-(--ink-soft)">{overdueTasks.length} task{overdueTasks.length !== 1 ? 's' : ''} past due.</span>}
                </>
              ) : totalLeads > 0 ? (
                <>
                  <span className="text-(--accent)">{totalLeads} prospects in pipeline.</span>{' '}
                  <span className="text-(--ink-soft)">{analytics?.vob_verified_count ?? 0} VOB verified, {admitRate}% admit rate.</span>
                </>
              ) : (
                <span className="text-(--ink-soft)">No active prospects yet. Add your first prospect to get started.</span>
              )}
            </div>
            <div className="ml-auto shrink-0 text-right" style={{ fontFamily: "'JetBrains Mono', ui-monospace, monospace" }}>
              <div className="text-xs font-bold text-(--ink-soft) tracking-[0.1em]">
                {new Date().toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', timeZoneName: 'short' })}
              </div>
              <div className="text-[10px] text-(--ink-mute) tracking-[0.08em]">
                {new Date().toLocaleDateString('en-US', { weekday: 'short' })} · {new Date().toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}
              </div>
            </div>
          </div>

          {/* KPI Strip — unified row with hairline dividers */}
          <div className="grid grid-cols-2 lg:grid-cols-4 border-t border-(--hairline) bg-(--surface-2) rounded-b-xl overflow-hidden">
            {[
              { label: 'Pipeline', value: totalLeads, secondary: `${analytics?.vob_verified_count ?? 0} VOB verified`, spark: sparkPipeline, delta: sparkPipeline.length >= 2 ? sparkPipeline[sparkPipeline.length - 1] - sparkPipeline[0] : null, warn: false, onClick: () => navigate(`${crmBase}/prospects`) },
              { label: 'Admitted', value: quotaCurrent || (analytics?.admitted_count ?? 0), secondary: `${admitRate}% admit rate`, spark: sparkAdmitted, delta: sparkAdmitted.length >= 2 ? sparkAdmitted[sparkAdmitted.length - 1] - sparkAdmitted[0] : null, warn: false, onClick: () => navigate(`${crmBase}/dashboard`) },
              { label: 'Due Today', value: (taskStats?.due_today ?? 0) + (myLeadsBuckets.due_today || 0), secondary: `${taskStats?.overdue ?? 0} overdue`, spark: [], delta: null, warn: (taskStats?.overdue ?? 0) > 0, onClick: () => navigate(`${crmBase}/my-prospects`) },
              { label: 'Contacts', value: contactStats?.total ?? 0, secondary: `${contactStats?.overdue ?? 0} overdue follow-ups`, spark: [], delta: null, warn: false, onClick: () => navigate(`${crmBase}/contacts`) },
            ].map((kpi, i) => (
              <button key={i} onClick={kpi.onClick}
                className="relative px-5 py-4 text-left hover:bg-(--surface-3) transition-colors cursor-pointer border-r border-(--hairline) last:border-r-0"
              >
                <div className="flex items-center justify-between gap-3 mb-1">
                  <span className="text-[10px] font-bold tracking-[0.2em] uppercase text-(--ink-mute)" style={{ fontFamily: "'JetBrains Mono', monospace" }}>{kpi.label}</span>
                  {kpi.delta != null && kpi.delta !== 0 && (
                    <span className={`text-[10.5px] font-bold tracking-[0.04em] ${kpi.delta > 0 ? 'text-(--accent)' : 'text-(--accent-2)'}`} style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                      {kpi.delta > 0 ? '↑' : '↓'} {kpi.delta > 0 ? '+' : ''}{kpi.delta}
                    </span>
                  )}
                </div>
                <div className="flex items-baseline justify-between gap-4 mt-1">
                  <span className={`text-3xl font-semibold leading-none tabular-nums ${kpi.warn ? 'text-(--accent-2)' : 'text-(--ink)'}`} style={{ fontFamily: "'JetBrains Mono', monospace", letterSpacing: '-0.02em' }}>
                    {kpi.value}
                  </span>
                  {kpi.spark.length >= 2 && (
                    <Sparkline data={kpi.spark} width={90} height={28} color={kpi.warn ? palette.accent2 : palette.accent} />
                  )}
                </div>
                <div className={`text-[12.5px] mt-1 ${kpi.warn ? 'text-(--accent-2) font-medium' : 'text-(--ink-soft)'}`}>
                  {kpi.secondary}
                </div>
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* ── BODY: Main column + Sidebar ─────────────────────────── */}
      <div className="px-6 pb-10 grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_340px] gap-4 items-start">

        {/* ── MAIN COLUMN: Worklist + secondary grid ─────────────── */}
        <div className="flex flex-col gap-4 min-w-0">

        {/* ── WORKLIST ────────────────────────────────────────────── */}
        <div className="rounded-2xl border border-(--hairline) bg-(--surface) overflow-hidden">
          {/* Header */}
          <div className="flex items-center justify-between gap-4 px-5 py-4 border-b border-(--hairline)">
            <div className="flex items-baseline gap-3 min-w-0">
              <span className="text-[10px] font-bold tracking-[0.22em] uppercase text-(--ink-mute)" style={{ fontFamily: "'JetBrains Mono', monospace" }}>Worklist</span>
              <h2 className="text-[17px] font-semibold text-(--ink)" style={{ letterSpacing: '-0.015em' }}>Find a prospect to advance</h2>
              <span className="text-[11px] font-semibold tracking-[0.08em] text-(--ink-mute) tabular-nums" style={{ fontFamily: "'JetBrains Mono', monospace" }}>{filteredLeads.length} of {enrichedLeads.length}</span>
            </div>
            <div className="flex items-center gap-2">
              <div className="flex items-center bg-(--canvas) border border-(--hairline) rounded-full p-0.5">
                <button onClick={() => setWlDensity('comfortable')}
                  className={`px-2 py-1 rounded-full text-[10px] font-medium transition-colors ${wlDensity === 'comfortable' ? 'bg-(--ink) text-(--canvas)' : 'text-(--ink-mute) hover:text-(--ink)'}`}>
                  Comfortable
                </button>
                <button onClick={() => setWlDensity('compact')}
                  className={`px-2 py-1 rounded-full text-[10px] font-medium transition-colors ${wlDensity === 'compact' ? 'bg-(--ink) text-(--canvas)' : 'text-(--ink-mute) hover:text-(--ink)'}`}>
                  Compact
                </button>
              </div>
            </div>
          </div>

          {/* Filter chips + sort */}
          <div className="flex items-center gap-1.5 px-5 py-3 border-b border-(--hairline) flex-wrap">
            {([
              { id: 'all' as const, label: 'All' },
              { id: 'hot' as const, label: 'Hot' },
              { id: 'cooling' as const, label: 'Cooling' },
              { id: 'vob' as const, label: 'VOB pending' },
              { id: 'today' as const, label: 'Due today' },
              { id: 'mine' as const, label: 'My book' },
            ]).map(f => (
              <button key={f.id} onClick={() => setWlFilter(f.id)}
                className={`px-3 py-1.5 rounded-full text-xs font-medium transition-colors flex items-center gap-1.5 ${
                  wlFilter === f.id
                    ? 'bg-(--surface-2) text-(--ink) border border-(--hairline)'
                    : 'text-(--ink-soft) border border-transparent hover:text-(--ink) hover:bg-(--surface-2)'
                }`}>
                {f.label}
                <span className={`text-[10px] font-bold tabular-nums ${wlFilter === f.id ? 'text-(--accent)' : 'text-(--ink-mute)'}`} style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                  {filterCounts[f.id]}
                </span>
              </button>
            ))}
            <div className="flex-1" />
            <span className="flex items-center gap-1.5 text-xs text-(--ink-mute)">
              Sort
              <select value={wlSort} onChange={e => setWlSort(e.target.value as any)}
                className="bg-(--canvas) border border-(--hairline) rounded-md text-(--ink) px-2 py-1 text-xs outline-none cursor-pointer">
                <option value="score">Clarion score</option>
                <option value="aged">Days since touch</option>
                <option value="last">Last touch</option>
              </select>
            </span>
          </div>

          {/* Column header */}
          <div className="grid gap-4 px-5 py-2.5 text-[10px] font-bold tracking-[0.16em] uppercase text-(--ink-mute) bg-(--surface-2) border-b border-(--hairline)"
            style={{ fontFamily: "'JetBrains Mono', monospace", gridTemplateColumns: 'minmax(160px, 1.4fr) minmax(100px, 0.8fr) minmax(100px, 0.8fr) minmax(70px, 0.5fr) minmax(50px, 0.4fr) minmax(50px, 0.4fr) 28px' }}>
            <span>Contact</span>
            <span>Stage</span>
            <span>Insurance</span>
            <span>VOB</span>
            <span>Aged</span>
            <span>Score</span>
            <span />
          </div>

          {/* Rows */}
          <div className="max-h-[520px] overflow-y-auto">
            {filteredLeads.length > 0 ? filteredLeads.map(lead => {
              const rawStatus = (lead.status || 'new').toLowerCase()
              const stageKey = statusToStage[rawStatus] || rawStatus
              const stageIdx = STAGE_ORDER.indexOf(stageKey)
              const heat = lead._heat
              const score = lead._score
              const flag = lead._flag
              const touchHrs = lead._touchHrs
              const aged = touchHrs < 24 ? 'today' : `${Math.floor(touchHrs / 24)}d`
              const isSelected = wlSelected?.id === lead.id
              const scoreCls = score >= 70 ? '' : score >= 50 ? 'text-amber-400' : 'text-(--ink-mute)'

              return (
                <div key={lead.id}
                  onClick={() => setWlSelected(isSelected ? null : lead)}
                  onDoubleClick={() => navigate(`${crmBase}/prospects/${lead.id}`)}
                  className={`grid gap-4 px-5 ${wlDensity === 'compact' ? 'py-2.5' : 'py-3.5'} items-center border-b border-(--hairline) cursor-pointer transition-colors hover:bg-(--surface-2) ${isSelected ? 'bg-(--surface-2)' : ''}`}
                  style={{ gridTemplateColumns: 'minmax(160px, 1.4fr) minmax(100px, 0.8fr) minmax(100px, 0.8fr) minmax(70px, 0.5fr) minmax(50px, 0.4fr) minmax(50px, 0.4fr) 28px' }}
                >
                  {/* Contact */}
                  <div className="flex items-center gap-3 min-w-0">
                    <div className={`w-9 h-9 rounded-[10px] flex items-center justify-center text-[11px] font-bold shrink-0 ${
                      heat === 'hot' ? 'bg-(--accent-soft) text-(--accent) border border-(--accent-line)'
                        : heat === 'cooling' ? 'bg-amber-500/12 text-amber-400 border border-amber-500/30'
                        : 'bg-(--surface-3) text-(--ink-mute)'
                    }`} style={{ fontFamily: "'JetBrains Mono', monospace", letterSpacing: '0.04em' }}>
                      {initials(lead.contact_name)}
                    </div>
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-semibold text-(--ink) truncate" style={{ letterSpacing: '-0.01em' }}>{lead.contact_name || 'Unknown'}</span>
                        {flag && FLAG_STYLES[flag] && (
                          <span className={`text-[9.5px] font-bold tracking-[0.12em] uppercase px-1.5 py-0.5 rounded ${FLAG_STYLES[flag].cls}`} style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                            {FLAG_STYLES[flag].label}
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-2 mt-0.5 text-[10.5px] text-(--ink-mute)" style={{ fontFamily: "'JetBrains Mono', monospace", letterSpacing: '0.06em' }}>
                        <span>#{lead.id}</span>
                        <span className="w-[3px] h-[3px] rounded-full bg-(--ink-mute)" />
                        <span>{lead.facility_name || '—'}</span>
                      </div>
                    </div>
                  </div>

                  {/* Stage + pips */}
                  <div className="flex flex-col gap-1.5 min-w-0">
                    <span className="text-[13px] font-medium text-(--ink)">{STAGE_LABEL[stageKey] || lead.status || '—'}</span>
                    <div className="flex gap-[3px]">
                      {STAGE_ORDER.map((s, i) => (
                        <span key={s} className={`flex-1 h-[3px] rounded-sm ${i <= stageIdx ? 'bg-(--accent)' : 'bg-(--surface-3)'}`} />
                      ))}
                    </div>
                  </div>

                  {/* Insurance */}
                  <span className="text-[13px] text-(--ink-soft) truncate">{lead.facility_name || '—'}</span>

                  {/* VOB */}
                  <span className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md text-[10px] font-bold tracking-[0.08em] uppercase ${
                    lead.vob_verified
                      ? 'text-(--accent) bg-(--accent-soft)'
                      : lead.status === 'vob'
                        ? 'text-amber-400 bg-amber-500/12'
                        : 'text-(--ink-mute) bg-(--surface-3)'
                  }`} style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                    <span className={`w-[5px] h-[5px] rounded-full ${lead.vob_verified ? 'bg-(--accent)' : lead.status === 'vob' ? 'bg-amber-400' : 'bg-(--ink-mute)'}`} />
                    {lead.vob_verified ? 'verified' : lead.status === 'vob' ? 'pending' : '—'}
                  </span>

                  {/* Aged */}
                  <span className={`text-xs tabular-nums ${touchHrs > 72 ? 'text-(--accent-2) font-semibold' : 'text-(--ink-soft)'}`} style={{ fontFamily: "'JetBrains Mono', monospace", letterSpacing: '0.02em' }}>
                    {aged}
                  </span>

                  {/* Score */}
                  <div className="flex items-center gap-2">
                    <span className="w-8 h-1 rounded-sm bg-(--surface-3) overflow-hidden">
                      <span className={`block h-full rounded-sm ${score >= 70 ? 'bg-(--accent)' : score >= 50 ? 'bg-amber-400' : 'bg-(--ink-mute)'}`} style={{ width: `${score}%` }} />
                    </span>
                    <span className={`text-[11px] font-bold tabular-nums ${scoreCls}`} style={{ fontFamily: "'JetBrains Mono', monospace" }}>{score}</span>
                  </div>

                  {/* Chevron */}
                  <ChevronRight className="w-3.5 h-3.5 text-(--ink-mute)" />
                </div>
              )
            }) : (
              <div className="flex flex-col items-center gap-3 py-16 text-center">
                <TrendingUp className="w-10 h-10 text-(--ink-mute)/40" />
                <p className="text-sm text-(--ink-soft)">No prospects to show</p>
                <p className="text-xs text-(--ink-mute)">Adjust filters or add new prospects</p>
              </div>
            )}
          </div>

          {/* Detail rail (when a row is selected) */}
          {wlSelected && (
            <div className="bg-(--surface-2) border-t border-(--hairline) px-5 py-3.5 flex items-center gap-4 text-[13px] text-(--ink-soft)">
              <Zap className="w-3.5 h-3.5 text-(--accent) shrink-0" />
              <span>
                Next: <b className="text-(--ink)">{wlSelected.disposition || 'Follow up'}</b>
              </span>
              <span className="text-(--ink-mute) text-[11px] tracking-[0.06em]" style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                · last touch {lastTouchHrs(wlSelected)}h ago
              </span>
              <div className="ml-auto flex items-center gap-2">
                <button className="px-3 py-1.5 rounded-lg text-[12.5px] font-semibold text-(--ink-soft) border border-(--hairline) hover:text-(--ink) hover:border-(--divider) transition-colors flex items-center gap-1.5">
                  <Mail className="w-3 h-3" /> Email
                </button>
                <button className="px-3 py-1.5 rounded-lg text-[12.5px] font-semibold text-(--ink-soft) border border-(--hairline) hover:text-(--ink) hover:border-(--divider) transition-colors flex items-center gap-1.5">
                  <Phone className="w-3 h-3" /> Call
                </button>
                <button onClick={() => navigate(`${crmBase}/prospects/${wlSelected.id}`)}
                  className="px-3 py-1.5 rounded-lg text-[12.5px] font-semibold bg-(--accent) text-(--accent-ink) hover:brightness-110 transition-all flex items-center gap-1.5">
                  <ArrowRight className="w-3 h-3" /> Open
                </button>
              </div>
            </div>
          )}
        </div>

          {/* ── SECONDARY GRID (below worklist) ──────────────────── */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">

            {/* Today's Agenda */}
            <GlassCard title="Today's Agenda" subtitle="Tasks and callbacks due today" icon={CalendarClock} accent="cyan"
              footer={<FooterLink label="View Calendar" onClick={() => navigate(`${crmBase}/calendar`)} />}>
              <div className="w-full space-y-3">
                {overdueTasks.length > 0 && (
                  <div>
                    <p className="text-[10px] uppercase tracking-wider text-(--accent-2) mb-1.5 flex items-center gap-1">
                      <AlertTriangle className="w-3 h-3" /> Overdue ({overdueTasks.length})
                    </p>
                    <ul className="space-y-1.5">
                      {overdueTasks.slice(0, 3).map(t => (
                        <li key={t.id} onClick={() => t.lead_id ? navigate(`${crmBase}/prospects/${t.lead_id}?tab=tasks`) : undefined}
                          className={`px-2.5 py-2 rounded-md bg-(--accent-2-soft) border border-(--accent-2-line) text-xs flex items-start gap-2 ${t.lead_id ? 'cursor-pointer hover:bg-(--accent-2-soft)' : ''}`}>
                          {/* Click to mark complete — stopPropagation so the
                              row click (navigate to lead) doesn't also fire.
                              Bundle 6.16 fix for QA report "tasks populate
                              but cannot be marked complete." */}
                          <button
                            type="button"
                            onClick={(e) => { e.stopPropagation(); completeTaskFromAgenda(t) }}
                            className="mt-0.5 shrink-0 hover:text-(--ok) transition-colors"
                            title="Mark complete"
                            aria-label="Mark task complete"
                          >
                            <AlertTriangle className="w-3.5 h-3.5 text-(--accent-2)" />
                          </button>
                          <div className="flex-1 min-w-0">
                            <p className="text-(--ink) truncate">{t.task_text}</p>
                            <div className="flex items-center gap-2 mt-0.5">
                              {t.lead_name && <span className="text-[10px] text-(--accent) truncate">{t.lead_name}</span>}
                              <span className="text-[10px] text-(--accent-2)">Due {new Date(t.due_date!).toLocaleDateString()}</span>
                            </div>
                          </div>
                        </li>
                      ))}
                      {overdueTasks.length > 3 && (
                        <li className="text-center text-[10px] text-(--accent-2)/60 py-0.5">+{overdueTasks.length - 3} more overdue</li>
                      )}
                    </ul>
                  </div>
                )}
                {todaysTasks.length > 0 && (
                  <div>
                    {overdueTasks.length > 0 && <p className="text-[10px] uppercase tracking-wider text-(--accent) mb-1.5">Due Today ({todaysTasks.length})</p>}
                    <ul className="space-y-1.5 max-h-[140px] overflow-y-auto">
                      {todaysTasks.slice(0, 5).map(t => (
                        <li key={t.id} onClick={() => t.lead_id ? navigate(`${crmBase}/prospects/${t.lead_id}?tab=tasks`) : undefined}
                          className={`px-2.5 py-2 rounded-md bg-(--surface) border border-(--hairline) text-xs flex items-start gap-2 ${t.lead_id ? 'cursor-pointer hover:bg-(--surface-3)' : ''}`}>
                          <button
                            type="button"
                            onClick={(e) => { e.stopPropagation(); completeTaskFromAgenda(t) }}
                            className="mt-0.5 shrink-0 hover:text-(--ok) transition-colors"
                            title="Mark complete"
                            aria-label="Mark task complete"
                          >
                            <CheckCircle2 className="w-3.5 h-3.5 text-(--accent)" />
                          </button>
                          <div className="flex-1 min-w-0">
                            <p className="text-(--ink) truncate">{t.task_text}</p>
                            <div className="flex items-center gap-2 mt-0.5">
                              {t.lead_name && <span className="text-[10px] text-(--accent) truncate">{t.lead_name}</span>}
                              {t.priority && (
                                <span className={`text-[9px] px-1.5 py-0.5 rounded-full uppercase font-medium ${
                                  t.priority === 'high' ? 'bg-(--accent-2-soft) text-(--accent-2)' : t.priority === 'medium' ? 'bg-(--accent-soft) text-(--accent)' : 'bg-gray-500/20 text-(--ink-soft)'
                                }`}>{t.priority}</span>
                              )}
                            </div>
                          </div>
                        </li>
                      ))}
                      {todaysTasks.length > 5 && <li className="text-center text-[11px] text-(--ink-mute) py-0.5">+{todaysTasks.length - 5} more</li>}
                    </ul>
                  </div>
                )}
                {(myLeadsBuckets.due_today || 0) > 0 && (
                  <div className="pt-2 border-t border-(--hairline-2)">
                    <button onClick={() => navigate(`${crmBase}/my-prospects`)}
                      className="flex items-center justify-between w-full text-xs hover:bg-(--surface-2) rounded-lg px-2 py-1.5 transition-colors">
                      <div className="flex items-center gap-2">
                        <Phone className="w-3.5 h-3.5 text-(--accent)" />
                        <span className="text-(--ink-soft)">Prospect follow-ups due today</span>
                      </div>
                      <span className="text-sm font-bold text-(--accent)">{myLeadsBuckets.due_today}</span>
                    </button>
                  </div>
                )}
                {todaysTasks.length === 0 && overdueTasks.length === 0 && !(myLeadsBuckets.due_today || 0) && (
                  <div className="flex flex-col items-center text-center gap-2 py-2">
                    <CheckCircle2 className="w-8 h-8 text-(--ok)/40" />
                    <p className="text-xs text-(--ink-soft)">You're clear for the rest of the day.</p>
                  </div>
                )}
              </div>
            </GlassCard>

            {/* Verify Benefits */}
            <GlassCard title="Verify Benefits" subtitle="VOB completion rate" icon={Target} accent="cyan"
              footer={<FooterLink label="View VOB Queue" onClick={() => navigate(`${crmBase}/vob-dashboard`)} />}>
              {(() => {
                const vbs = analytics?.vob_by_status || {}
                const sent = vbs['Sent'] || vbs['sent'] || 0
                const inProgress = vbs['In Progress'] || vbs['in_progress'] || 0
                const pendingApproval = vbs['Pending Approval'] || vbs['pending_approval'] || 0
                const approved = (vbs['Approved'] || vbs['approved'] || 0) + (vbs['Approved w/ Funds'] || vbs['approved_with_funds'] || 0)
                const denied = vbs['Denied'] || vbs['denied'] || 0
                const hasBreakdown = sent + inProgress + pendingApproval + approved + denied > 0
                if (hasBreakdown) {
                  return (
                    <DonutWithLegend
                      slices={[
                        { label: 'Approved', value: approved, color: COLOR_EMERALD },
                        { label: 'Sent', value: sent, color: COLOR_CYAN },
                        { label: 'In Progress', value: inProgress, color: COLOR_AMBER },
                        { label: 'Pending', value: pendingApproval, color: COLOR_AMBER },
                        { label: 'Denied', value: denied, color: COLOR_ROSE },
                      ]}
                      centerValue={`${vobRate}%`} centerLabel="VOB Rate"
                      legend={[
                        { color: COLOR_EMERALD, label: `${approved} Approved` },
                        { color: COLOR_CYAN, label: `${sent} Sent` },
                        { color: COLOR_AMBER, label: `${inProgress + pendingApproval} In Progress` },
                        { color: COLOR_ROSE, label: `${denied} Denied` },
                      ]}
                    />
                  )
                }
                return (
                  <DonutWithLegend
                    slices={[
                      { label: 'Verified', value: analytics?.vob_verified_count || 0, color: COLOR_CYAN },
                      { label: 'Pending', value: Math.max(0, totalLeads - (analytics?.vob_verified_count || 0)), color: COLOR_AMBER },
                    ]}
                    centerValue={`${vobRate}%`} centerLabel="VOB Rate"
                    legend={[
                      { color: COLOR_CYAN, label: `${analytics?.vob_verified_count || 0} Verified` },
                      { color: COLOR_AMBER, label: `${Math.max(0, totalLeads - (analytics?.vob_verified_count || 0))} Pending` },
                    ]}
                  />
                )
              })()}
            </GlassCard>

            {/* Hit Your Numbers */}
            <GlassCard title="Hit Your Numbers" subtitle="Task progress this week" icon={ListChecks} accent="indigo"
              footer={<FooterLink label="View All Tasks" onClick={() => navigate(`${crmBase}/my-prospects`)} />}>
              {taskStats ? (
                <div className="w-full space-y-2.5">
                  {taskStats.completed_this_week != null && taskStats.total_open != null && (
                    <div className="flex items-center gap-3 pb-2 border-b border-(--hairline-2)">
                      <div className="relative w-12 h-12 shrink-0">
                        <svg viewBox="0 0 36 36" className="w-12 h-12 -rotate-90">
                          <circle cx="18" cy="18" r="15" fill="none" stroke="rgba(100,116,139,0.2)" strokeWidth="3" />
                          <circle cx="18" cy="18" r="15" fill="none" stroke={COLOR_CYAN} strokeWidth="3"
                            strokeDasharray={`${Math.min(100, (taskStats.completed_this_week / Math.max(1, taskStats.completed_this_week + taskStats.total_open)) * 94)} 94`}
                            strokeLinecap="round" />
                        </svg>
                        <div className="absolute inset-0 flex items-center justify-center">
                          <span className="text-[10px] font-bold text-(--ink)">{taskStats.completed_this_week}</span>
                        </div>
                      </div>
                      <div>
                        <p className="text-xs text-(--ink) font-medium">Done This Week</p>
                        <p className="text-[10px] text-(--ink-mute)">{taskStats.total_open} still open</p>
                      </div>
                    </div>
                  )}
                  {[
                    { label: 'Overdue', value: taskStats.overdue, icon: AlertTriangle, color: 'rose' },
                    { label: 'Due Today', value: taskStats.due_today, icon: Clock, color: 'cyan' },
                    { label: 'Due This Week', value: taskStats.due_this_week, icon: CalendarClock, color: 'cyan' },
                    { label: 'Open Tasks', value: taskStats.total_open, icon: ListChecks, color: 'indigo' },
                  ].map(row => (
                    <div key={row.label} className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <row.icon className={`w-3.5 h-3.5 text-${row.color}-400`} />
                        <span className="text-xs text-(--ink-soft)">{row.label}</span>
                      </div>
                      <span className={`text-sm font-bold ${row.value > 0 ? `text-${row.color}-400` : 'text-(--ink-mute)'}`}>{row.value}</span>
                    </div>
                  ))}
                </div>
              ) : <p className="text-xs text-(--ink-mute) text-center">No task data available.</p>}
            </GlassCard>

            {/* Recent Pitch Notes — manager-only (admin/owner) */}
            {isManager && (
            <GlassCard title="Recent Pitch Notes" subtitle="Latest closer pitch activity" icon={FileText} accent="cyan"
              footer={<FooterLink label="View Prospects" onClick={() => navigate(`${crmBase}/prospects`)} />}>
              {recentPitchNotes.length > 0 ? (
                <ul className="w-full space-y-1.5 max-h-[200px] overflow-y-auto">
                  {recentPitchNotes.map(pn => {
                    const outcomeColors: Record<string, string> = {
                      successful: 'bg-(--ok-soft) text-(--ok)', unsuccessful: 'bg-(--crit-soft) text-(--crit)',
                      callback: 'bg-(--warn-soft) text-(--warn)', no_answer: 'bg-(--surface-2) text-(--ink-soft)',
                    }
                    const cls = outcomeColors[pn.pitch_outcome || ''] || 'bg-(--surface-2) text-(--ink-soft)'
                    return (
                      <li key={pn.id} onClick={() => pn.lead_id ? navigate(`${crmBase}/prospects/${pn.lead_id}`) : undefined}
                        className={`px-2.5 py-2 rounded-md bg-(--surface) border border-(--hairline) text-xs flex items-start gap-2 ${pn.lead_id ? 'cursor-pointer hover:bg-(--surface-3)' : ''}`}>
                        <FileText className="w-3.5 h-3.5 mt-0.5 shrink-0 text-(--accent)" />
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="text-(--ink) font-medium truncate">{pn.lead_name || 'Unknown'}</span>
                            {pn.pitch_outcome && (
                              <span className={`text-[9px] px-1.5 py-0.5 rounded-full uppercase font-medium ${cls}`}>{pn.pitch_outcome.replace('_', ' ')}</span>
                            )}
                          </div>
                          <p className="text-(--ink-soft) truncate mt-0.5">{pn.content}</p>
                          <div className="flex items-center gap-2 mt-0.5">
                            {pn.pitcher_name && <span className="text-[10px] text-(--accent)">{pn.pitcher_name}</span>}
                            <span className="text-[10px] text-(--ink-mute)">{new Date(pn.created_at).toLocaleDateString()}</span>
                          </div>
                        </div>
                      </li>
                    )
                  })}
                </ul>
              ) : (
                <div className="flex flex-col items-center gap-2 py-2">
                  <FileText className="w-8 h-8 text-(--accent)/30" />
                  <p className="text-xs text-(--ink-mute)">No pitch notes yet.</p>
                </div>
              )}
            </GlassCard>
            )}

          </div>
        </div>

        {/* ── SIDEBAR ─────────────────────────────────────────────── */}
        <div className="flex flex-col gap-4">

          {/* Signal panel — AI alerts from GET /crm/signals */}
          <div className="rounded-2xl border border-(--hairline) bg-(--surface) overflow-hidden">
            <div className="flex items-center justify-between gap-4 px-5 py-4 border-b border-(--hairline)">
              <div className="flex items-baseline gap-3">
                <span className="text-[10px] font-bold tracking-[0.22em] uppercase text-(--ink-mute)" style={{ fontFamily: "'JetBrains Mono', monospace" }}>Signal</span>
                <h2 className="text-[17px] font-semibold text-(--ink)" style={{ letterSpacing: '-0.015em' }}>What Clarion sees</h2>
              </div>
              <button className="text-[12.5px] font-medium text-(--ink-soft) hover:text-(--accent) transition-colors">Tune</button>
            </div>
            {signals.length > 0 ? signals.map((sig, i) => (
              <div key={i} onClick={() => sig.action_path ? navigate(`${crmBase}${sig.action_path}`) : undefined}
                className="px-5 py-3.5 border-b border-(--hairline) last:border-b-0 flex flex-col gap-2 cursor-pointer hover:bg-(--surface-2) transition-colors">
                <span className={`inline-flex items-center gap-1.5 self-start px-2 py-0.5 rounded-full text-[9.5px] font-bold tracking-[0.16em] uppercase ${
                  sig.kind === 'alert' ? 'text-(--accent-2) bg-(--accent-2-soft)'
                    : sig.kind === 'heads-up' ? 'text-amber-400 bg-amber-500/12'
                    : 'text-(--accent) bg-(--accent-soft)'
                }`} style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                  <span className={`w-[5px] h-[5px] rounded-full ${sig.kind === 'alert' ? 'bg-(--accent-2)' : sig.kind === 'heads-up' ? 'bg-amber-400' : 'bg-(--accent)'}`} />
                  {sig.kind === 'heads-up' ? 'Heads-up' : sig.kind}
                </span>
                <p className="text-[13px] text-(--ink) leading-relaxed" style={{ letterSpacing: '-0.005em' }}>{sig.text}</p>
                {sig.action && (
                  <button className="self-start text-xs font-semibold text-(--ink) hover:text-(--accent) flex items-center gap-1 transition-colors">
                    {sig.action} <ArrowRight className="w-3 h-3" />
                  </button>
                )}
              </div>
            )) : (
              <div className="px-5 py-6 text-center">
                <CheckCircle2 className="w-8 h-8 text-(--ok)/40 mx-auto mb-2" />
                <p className="text-xs text-(--ink-soft)">All clear — no urgent signals.</p>
              </div>
            )}
          </div>

          {/* Quota — quarterly admits (from GET /crm/quota) */}
          <div className="rounded-2xl border border-(--hairline) bg-(--surface) overflow-hidden">
            <div className="flex items-center justify-between gap-4 px-5 py-4 border-b border-(--hairline)">
              <div className="flex items-baseline gap-3">
                <span className="text-[10px] font-bold tracking-[0.22em] uppercase text-(--ink-mute)" style={{ fontFamily: "'JetBrains Mono', monospace" }}>Your number</span>
                <h2 className="text-[17px] font-semibold text-(--ink)" style={{ letterSpacing: '-0.015em' }}>{quota?.quarter ?? `Q${Math.floor(now.getMonth() / 3) + 1}`} admits</h2>
              </div>
              <span className="text-[11px] font-semibold tracking-[0.08em] text-(--ink-mute) tabular-nums" style={{ fontFamily: "'JetBrains Mono', monospace" }}>{quotaDaysLeft}d left</span>
            </div>
            <div className="px-5 py-5 flex flex-col gap-3.5">
              <div className="flex items-baseline justify-between">
                <span>
                  <span className="text-[40px] font-semibold text-(--ink) leading-none tabular-nums" style={{ fontFamily: "'JetBrains Mono', monospace", letterSpacing: '-0.025em' }}>{quotaCurrent}</span>
                  <span className="text-base font-medium text-(--ink-mute) tabular-nums" style={{ fontFamily: "'JetBrains Mono', monospace" }}> / <b className="text-(--ink-soft)">{quotaTarget}</b></span>
                </span>
                <span className={`text-xs font-semibold uppercase tracking-[0.06em] ${quotaPaceDelta >= 0 ? 'text-(--accent)' : 'text-(--accent-2)'}`} style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                  {quotaPaceDelta >= 0 ? '▲' : '▼'} {quotaPaceDelta >= 0 ? '+' : ''}{quotaPaceDelta} vs. plan
                </span>
              </div>
              {/* Progress bar with pace marker */}
              <div>
                <div className="relative h-2.5 rounded-sm bg-(--surface-2) overflow-hidden">
                  <div className="absolute inset-y-0 left-0 bg-(--accent) rounded-sm transition-all" style={{ width: `${Math.min(100, (quotaCurrent / Math.max(quotaTarget, 1)) * 100)}%` }} />
                  {quota && (
                    <div className="absolute top-[-3px] bottom-[-3px] w-0.5 bg-(--ink) opacity-50 rounded-sm"
                      style={{ left: `${Math.min(100, ((quotaQuarterLength - quotaDaysLeft) / Math.max(quotaQuarterLength, 1)) * 100)}%` }}
                      title={`Pace marker — ${quotaQuarterLength - quotaDaysLeft} of ${quotaQuarterLength} days elapsed`} />
                  )}
                </div>
                <div className="flex justify-between mt-1 text-[10px] font-semibold text-(--ink-mute) tracking-[0.1em]" style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                  <span>0</span>
                  <span className="text-(--ink-soft)">Progress · {quotaProgressPct}%</span>
                  <span>{quotaTarget}</span>
                </div>
              </div>
              {/* Weekly admission histogram */}
              {quotaWeekly.length > 0 && (
                <div>
                  <div className="flex items-end gap-1 h-8 mt-1">
                    {quotaWeekly.map((w, i) => {
                      const max = Math.max(1, ...quotaWeekly.map(x => x.count))
                      const isLast = i === quotaWeekly.length - 1
                      return (
                        <div key={i} className={`flex-1 rounded-sm min-h-[4px] transition-all ${
                          isLast ? 'bg-(--accent) border-[--accent]' : 'bg-(--accent-soft) border border-(--accent-line)'
                        }`}
                          style={{ height: w.count > 0 ? `${Math.max(8, (w.count / max) * 100)}%` : '2px' }}
                          title={`${w.week}: ${w.count} admits`}
                        />
                      )
                    })}
                  </div>
                  <div className="flex gap-1 mt-1">
                    {quotaWeekly.map((w, i) => (
                      <span key={i} className="flex-1 text-center text-[9px] font-semibold tracking-[0.08em] text-(--ink-mute)" style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                        {new Date(w.week).toLocaleDateString('en-US', { month: 'short', day: 'numeric' }).replace(' ', '\u00A0')}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* Pipeline by stage */}
          <div className="rounded-2xl border border-(--hairline) bg-(--surface) overflow-hidden">
            <div className="flex items-center justify-between gap-4 px-5 py-4 border-b border-(--hairline)">
              <div className="flex items-baseline gap-3">
                <span className="text-[10px] font-bold tracking-[0.22em] uppercase text-(--ink-mute)" style={{ fontFamily: "'JetBrains Mono', monospace" }}>Pipeline</span>
                <h2 className="text-[17px] font-semibold text-(--ink)" style={{ letterSpacing: '-0.015em' }}>By stage</h2>
              </div>
              <button onClick={() => navigate(`${crmBase}/dashboard`)} className="text-[12.5px] font-medium text-(--ink-soft) hover:text-(--accent) flex items-center gap-1.5 transition-colors">
                <Eye className="w-3.5 h-3.5" /> Drill
              </button>
            </div>
            <div className="px-5 py-3 flex flex-col gap-1.5">
              {pipelineData.slice(0, 8).map(d => (
                <div key={d.stage_name} className="grid items-center gap-3 py-1.5 cursor-pointer group" style={{ gridTemplateColumns: '90px 1fr 36px' }}>
                  <span className="text-[12.5px] font-medium text-(--ink-soft) group-hover:text-(--ink) transition-colors truncate">{d.stage_name || '(none)'}</span>
                  <div className="h-2 rounded-sm bg-(--surface-2) overflow-hidden">
                    <div className="h-full rounded-sm bg-(--accent) group-hover:brightness-115 transition-all" style={{ width: `${(d.count / pipelineMax) * 100}%`, opacity: 0.4 + 0.6 * (d.count / pipelineMax) }} />
                  </div>
                  <span className="text-xs font-bold text-(--ink) text-right tabular-nums" style={{ fontFamily: "'JetBrains Mono', monospace" }}>{d.count}</span>
                </div>
              ))}
            </div>
            <div className="flex items-center justify-between px-5 py-3 border-t border-(--hairline) bg-(--surface-2) text-[10.5px] font-semibold tracking-[0.12em] uppercase text-(--ink-mute)" style={{ fontFamily: "'JetBrains Mono', monospace" }}>
              <span>Total prospects</span>
              <b className="text-(--ink) tabular-nums">{pipelineTotal}</b>
            </div>
          </div>

        </div>
      </div>
    </CRMLayout>
  )
}

// useCRM in the inner component body needs CRMProvider above it.
// CRMLayout wraps its children in CRMProvider, but the body runs before
// children render — same pattern ProspectDetail uses.
export const CRMHome = () => (
  <CRMProvider>
    <CRMHomeInner />
  </CRMProvider>
)
