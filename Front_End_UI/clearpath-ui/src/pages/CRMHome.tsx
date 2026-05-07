import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { PieChart, Pie, Cell, ResponsiveContainer } from 'recharts'
import {
  Target, Heart, TrendingUp, Trophy, CalendarClock,
  Plus, Phone, ListChecks, AlertTriangle, CheckCircle2, Clock,
  Zap, Users,
} from 'lucide-react'
import { CRMLayout, getCrmBase, GlassCard, GlassCardFooterLink, Sparkline, TrendBadge } from '../components/crm'
import { crmApi, contactApi } from '../services/crmApi'
import { useChartColors } from '../lib/chartColors'
import type { CRMAnalytics, CRMTask, ContactStats, TaskStats } from '../services/crmApi'

type DonutSlice = { label: string; value: number; color: string }

// Empty/placeholder slice color — theme-agnostic neutral grey, since
// the slice only renders when there's no real data to plot.
const COLOR_EMPTY = 'rgba(148, 163, 184, 0.18)'

const FooterLink = GlassCardFooterLink

// Donut with center label + legend
const DonutWithLegend = ({
  slices,
  centerValue,
  centerLabel,
  legend,
}: {
  slices: DonutSlice[]
  centerValue: string
  centerLabel: string
  legend: { color: string; label: string }[]
}) => {
  const total = slices.reduce((s, x) => s + x.value, 0)
  const data = total > 0 ? slices : [{ label: 'empty', value: 1, color: COLOR_EMPTY }]

  return (
    <div className="flex items-center gap-5 w-full">
      <div className="relative w-[140px] h-[140px] shrink-0" style={{ minWidth: 140, minHeight: 140 }}>
        <ResponsiveContainer width={140} height={140}>
          <PieChart>
            <Pie
              data={data}
              innerRadius={52}
              outerRadius={68}
              paddingAngle={total > 0 ? 2 : 0}
              dataKey="value"
              stroke="none"
              startAngle={90}
              endAngle={-270}
              isAnimationActive={false}
            >
              {data.map((slice, i) => (
                <Cell key={i} fill={slice.color} />
              ))}
            </Pie>
          </PieChart>
        </ResponsiveContainer>
        <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
          <span className="text-2xl font-bold text-(--ink) leading-none">{centerValue}</span>
          <span className="text-[11px] text-(--ink-soft) mt-1 tracking-wide">{centerLabel}</span>
        </div>
      </div>
      <ul className="flex flex-col gap-2 text-xs">
        {legend.map((item, i) => (
          <li key={i} className="flex items-center gap-2">
            <span
              className="inline-block w-2.5 h-2.5 rounded-full shrink-0"
              style={{ backgroundColor: item.color }}
            />
            <span className="text-(--ink-soft) whitespace-nowrap">{item.label}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

// KPI tile with sparkline
const KPITile = ({
  label,
  value,
  icon: Icon,
  color,
  sparkData,
  trend,
  subtitle,
  onClick,
}: {
  label: string
  value: string | number
  icon: React.ComponentType<{ className?: string; style?: React.CSSProperties }>
  color: string
  sparkData?: number[]
  trend?: number
  subtitle?: string
  onClick?: () => void
}) => (
  <button
    onClick={onClick}
    className="relative rounded-xl border border-(--hairline) bg-(--surface-2) p-4 overflow-hidden text-left hover:bg-(--surface-3) hover:border-(--hairline-2)/50 transition-all group"
  >
    <div className="absolute left-0 top-0 bottom-0 w-1 rounded-l-xl" style={{ backgroundColor: color }} />
    <div className="flex items-center justify-between mb-2">
      <div className="flex items-center gap-2">
        <Icon className="w-3.5 h-3.5" style={{ color }} />
        <span className="text-[10px] font-medium uppercase tracking-wider" style={{ color, opacity: 0.8 }}>{label}</span>
      </div>
      {trend != null && <TrendBadge value={trend} />}
    </div>
    <div className="flex items-end justify-between">
      <div>
        <p className="text-2xl font-bold text-(--ink)">{value}</p>
        {subtitle && <p className="text-[10px] text-(--ink-mute) mt-0.5">{subtitle}</p>}
      </div>
      {sparkData && sparkData.length >= 2 && (
        <Sparkline data={sparkData} width={80} height={28} color={color} className="opacity-60 group-hover:opacity-100 transition-opacity" />
      )}
    </div>
  </button>
)

const greeting = () => {
  const h = new Date().getHours()
  if (h < 12) return 'Good morning'
  if (h < 18) return 'Good afternoon'
  return 'Good evening'
}

export const CRMHome = () => {
  const navigate = useNavigate()
  const crmBase = getCrmBase()
  const firstName = (localStorage.getItem('user_name') || 'team').split(' ')[0]
  const palette = useChartColors()

  // Theme-aware color tokens used in donut slices, sparklines, and legend
  // dots. Resolves to concrete hex values per active theme; charts re-run
  // when the user toggles light/dark.
  const COLOR_CYAN    = palette.accent
  const COLOR_EMERALD = palette.ok
  const COLOR_ROSE    = palette.accent2
  const COLOR_AMBER   = palette.warn
  const COLOR_PURPLE  = palette.accent2

  const [analytics, setAnalytics] = useState<CRMAnalytics | null>(null)
  const [quarterAnalytics, setQuarterAnalytics] = useState<CRMAnalytics | null>(null)
  const [todaysTasks, setTodaysTasks] = useState<CRMTask[]>([])
  const [overdueTasks, setOverdueTasks] = useState<CRMTask[]>([])
  const [taskStats, setTaskStats] = useState<TaskStats | null>(null)
  const [contactStats, setContactStats] = useState<ContactStats | null>(null)
  const [myLeadsBuckets, setMyLeadsBuckets] = useState<Record<string, number>>({})
  const [sparkPipeline, setSparkPipeline] = useState<number[]>([])
  const [sparkAdmitted, setSparkAdmitted] = useState<number[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    const now = new Date()
    const qMonth = Math.floor(now.getMonth() / 3) * 3
    const quarterStart = new Date(now.getFullYear(), qMonth, 1).toISOString().slice(0, 10)
    const today = now.toISOString().slice(0, 10)
    const spark7From = new Date(Date.now() - 7 * 86400000).toISOString().slice(0, 10)

    ;(async () => {
      try {
        // Single generous task fetch — backend sorts overdue first, then by
        // due_date asc, so the most urgent tasks always land in the first page.
        // We split into overdue vs due-today client-side because there is no
        // server-side "due_date == today" filter (bucket != due_date).
        const [a, qa, allTasks, ts, cs, ml, spark7] = await Promise.all([
          crmApi.getAnalytics().catch(() => null),
          crmApi.getAnalytics(quarterStart, today).catch(() => null),
          crmApi.getMyTasks({ pageSize: 200 }).catch(() => ({ tasks: [] as CRMTask[] })),
          crmApi.getTaskStats().catch(() => null),
          contactApi.getStats().catch(() => null),
          crmApi.getMyLeads({ page_size: 1 }).catch(() => null),
          crmApi.getConversionTimeseries(spark7From, today, 'day').catch(() => null),
        ])
        if (!cancelled) {
          setAnalytics(a)
          setQuarterAnalytics(qa)
          const tasks: CRMTask[] = (allTasks as any).tasks || []
          setOverdueTasks(tasks.filter(t => t.due_date && t.due_date.slice(0, 10) < today && t.status !== 'done'))
          setTodaysTasks(tasks.filter(t => t.due_date && t.due_date.slice(0, 10) === today && t.status !== 'done'))
          setTaskStats(ts)
          setContactStats(cs)
          if (ml && (ml as any).buckets) setMyLeadsBuckets((ml as any).buckets)
          if (spark7 && spark7.series && spark7.series.length >= 2) {
            setSparkPipeline(spark7.series.map((p: any) => p.total_leads ?? 0))
            setSparkAdmitted(spark7.series.map((p: any) => p.admitted ?? 0))
          }
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [])

  // Derived data
  const closeDeals = useMemo(() => {
    const src = quarterAnalytics || analytics
    const total = src?.total_leads || 0
    const admitted = src?.admitted_count || 0
    const byStatus = src?.leads_by_status || {}
    // Sum all terminal/lost statuses — case already normalised by backend
    const LOST_KEYS = ['disqualified', 'closed_lost', 'closed_won', 'inactive', 'lost', 'deleted']
    const lost = LOST_KEYS.reduce((sum, k) => sum + (byStatus[k] || 0), 0)
    // Everything not admitted or lost = in-flight
    const open = Math.max(0, total - admitted - lost)
    return { open, admitted, lost }
  }, [quarterAnalytics, analytics])

  const pipeline = useMemo(() => {
    const total = myLeadsBuckets.total || analytics?.recent_activity_count || 0
    const noActivity = myLeadsBuckets.no_activity || 0
    const upcoming = myLeadsBuckets.upcoming || 0
    const pastActivity = Math.max(0, total - noActivity - upcoming)
    return { total, noActivity, upcoming, pastActivity }
  }, [myLeadsBuckets, analytics])

  const vobRate = Math.round((analytics?.vob_rate || 0) * 100)
  const totalLeads = analytics?.total_leads || 0
  const overdueLeads = myLeadsBuckets.overdue || 0
  const admitRate = analytics?.admission_rate != null ? Math.round(analytics.admission_rate * 100) : 0

  const quickActions = (
    <div className="flex items-center gap-2">
      <button
        onClick={() => navigate(`${crmBase}/opportunities`)}
        className="px-3.5 py-1.5 rounded-full bg-(--accent-soft) border border-(--accent-line) text-(--accent) hover:bg-(--accent)/25 text-xs font-medium flex items-center gap-1.5 transition-colors"
      >
        <Plus className="w-3.5 h-3.5" /> New Opportunity
      </button>
      <button
        onClick={() => navigate(`${crmBase}/my-opportunities`)}
        className="px-3.5 py-1.5 rounded-full bg-(--surface-2) border border-(--hairline) text-(--ink-soft) hover:text-(--ink) hover:bg-(--surface-3) text-xs flex items-center gap-1.5 transition-colors"
      >
        <Phone className="w-3.5 h-3.5" /> My Opportunities
      </button>
      <button
        onClick={() => navigate(`${crmBase}/dashboard`)}
        className="px-3.5 py-1.5 rounded-full bg-(--surface-2) border border-(--hairline) text-(--ink-soft) hover:text-(--ink) hover:bg-(--surface-3) text-xs flex items-center gap-1.5 transition-colors"
      >
        <ListChecks className="w-3.5 h-3.5" /> Dashboard
      </button>
    </div>
  )

  return (
    <CRMLayout
      loading={loading}
      loadingMessage="Loading Seller Home..."
      title="Seller Hub"
      subtitle={`${greeting()}, ${firstName}. Time to turn opportunities into admissions.`}
      headerActions={quickActions}
    >
      {/* Overdue alerts banner */}
      {(overdueTasks.length > 0 || overdueLeads > 0) && (
        <div className="px-6 pb-4">
          <div className="rounded-lg border border-(--warn-line) bg-(--warn-soft) px-4 py-2.5 flex items-center gap-3">
            <AlertTriangle className="w-4 h-4 text-(--warn) shrink-0" />
            <div className="flex items-center gap-4 text-sm flex-wrap">
              {overdueTasks.length > 0 && (
                <span className="text-(--accent)">
                  <strong>{overdueTasks.length}</strong> overdue task{overdueTasks.length !== 1 ? 's' : ''}
                </span>
              )}
              {overdueLeads > 0 && (
                <span className="text-(--accent)">
                  <strong>{overdueLeads}</strong> overdue opportunit{overdueLeads !== 1 ? 'ies' : 'y'}
                </span>
              )}
              <button
                onClick={() => navigate(`${crmBase}/my-opportunities`)}
                className="text-(--accent) hover:text-(--accent) text-xs underline"
              >
                View all
              </button>
            </div>
          </div>
        </div>
      )}

      {/* KPI Sparkline Row */}
      <div className="px-6 pb-4 grid grid-cols-2 lg:grid-cols-4 gap-3">
        <KPITile
          label="Pipeline"
          value={totalLeads}
          icon={TrendingUp}
          color={COLOR_CYAN}
          sparkData={sparkPipeline.length >= 2 ? sparkPipeline : undefined}
          subtitle={`${analytics?.vob_verified_count ?? 0} VOB verified`}
          onClick={() => navigate(`${crmBase}/opportunities`)}
        />
        <KPITile
          label="Admitted"
          value={analytics?.admitted_count ?? 0}
          icon={CheckCircle2}
          color={COLOR_EMERALD}
          sparkData={sparkAdmitted.length >= 2 ? sparkAdmitted : undefined}
          subtitle={`${admitRate}% admit rate`}
          onClick={() => navigate(`${crmBase}/dashboard`)}
        />
        <KPITile
          label="Due Today"
          value={(taskStats?.due_today ?? 0) + (myLeadsBuckets.due_today || 0)}
          icon={Zap}
          color={COLOR_AMBER}
          subtitle={`${taskStats?.overdue ?? 0} overdue`}
          onClick={() => navigate(`${crmBase}/my-opportunities`)}
        />
        <KPITile
          label="Contacts"
          value={contactStats?.total ?? 0}
          icon={Users}
          color={COLOR_PURPLE}
          subtitle={`${contactStats?.overdue ?? 0} overdue follow-ups`}
          onClick={() => navigate(`${crmBase}/contacts`)}
        />
      </div>

      {/* Cards grid */}
      <div className="px-6 pb-10 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
        {/* Close Admissions */}
        <GlassCard
          title="Close Admissions"
          subtitle="Opportunities converting to admissions this quarter"
          icon={Trophy}
          accent="emerald"
          footer={<FooterLink label="View Opportunities" onClick={() => navigate(`${crmBase}/opportunities`)} />}
        >
          <DonutWithLegend
            slices={[
              { label: 'Open', value: closeDeals.open, color: COLOR_EMERALD },
              { label: 'Admitted', value: closeDeals.admitted, color: COLOR_CYAN },
              { label: 'Lost', value: closeDeals.lost, color: COLOR_ROSE },
            ]}
            centerValue={String(closeDeals.open + closeDeals.admitted + closeDeals.lost)}
            centerLabel="In Flight"
            legend={[
              { color: COLOR_EMERALD, label: `${closeDeals.open} Open` },
              { color: COLOR_CYAN, label: `${closeDeals.admitted} Admitted` },
              { color: COLOR_ROSE, label: `${closeDeals.lost} Lost` },
            ]}
          />
        </GlassCard>

        {/* Verify Benefits */}
        <GlassCard
          title="Verify Benefits"
          subtitle="VOB completion rate across active opportunities"
          icon={Target}
          accent="cyan"
          footer={<FooterLink label="View VOB Queue" onClick={() => navigate(`${crmBase}/opportunities`)} />}
        >
          {(() => {
            const vbs = analytics?.vob_by_status || {}
            const complete = vbs['Complete'] || vbs['complete'] || 0
            const working = vbs['Working'] || vbs['working'] || 0
            const pendingApproval = vbs['Pending Approval'] || vbs['pending_approval'] || 0
            const denied = vbs['Denied'] || vbs['denied'] || 0
            const hasBreakdown = complete + working + pendingApproval + denied > 0

            if (hasBreakdown) {
              return (
                <DonutWithLegend
                  slices={[
                    { label: 'Complete', value: complete, color: COLOR_EMERALD },
                    { label: 'Working', value: working, color: COLOR_CYAN },
                    { label: 'Pending Approval', value: pendingApproval, color: COLOR_AMBER },
                    { label: 'Denied', value: denied, color: COLOR_ROSE },
                  ]}
                  centerValue={`${vobRate}%`}
                  centerLabel="VOB Rate"
                  legend={[
                    { color: COLOR_EMERALD, label: `${complete} Complete` },
                    { color: COLOR_CYAN, label: `${working} Working` },
                    { color: COLOR_AMBER, label: `${pendingApproval} Pending` },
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
                centerValue={`${vobRate}%`}
                centerLabel="VOB Rate"
                legend={[
                  { color: COLOR_CYAN, label: `${analytics?.vob_verified_count || 0} Verified` },
                  { color: COLOR_AMBER, label: `${Math.max(0, totalLeads - (analytics?.vob_verified_count || 0))} Pending` },
                ]}
              />
            )
          })()}
        </GlassCard>

        {/* Nurture Prospects */}
        <GlassCard
          title="Nurture Prospects"
          subtitle="Contacts in your book of business"
          icon={Heart}
          accent="rose"
          footer={<FooterLink label="View Contacts" onClick={() => navigate(`${crmBase}/contacts`)} />}
        >
          {contactStats && contactStats.total > 0 ? (
            <div className="w-full space-y-2.5">
              {[
                { label: 'Overdue', value: contactStats.overdue, color: 'text-(--accent-2)', bg: 'bg-(--accent-2-soft) border-(--accent-2-line)' },
                { label: 'Due Today', value: contactStats.due_today, color: 'text-(--accent)', bg: 'bg-(--accent-soft) border-(--accent-line)' },
                { label: 'Upcoming', value: contactStats.upcoming, color: 'text-(--ok)', bg: 'bg-(--ok-soft) border-(--ok-line)' },
                { label: 'Idle (30+ days)', value: contactStats.idle, color: 'text-(--ink-soft)', bg: 'bg-gray-500/15 border-(--hairline-2)/30' },
                { label: 'No Activity', value: contactStats.no_activity, color: 'text-(--accent-2)', bg: 'bg-(--accent-2-soft) border-(--accent-2-line)' },
              ].filter(r => r.value > 0).map(row => (
                <div key={row.label} className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <div className={`w-2 h-2 rounded-full ${row.color.replace('text-', 'bg-')}`} />
                    <span className="text-xs text-(--ink-soft)">{row.label}</span>
                  </div>
                  <span className={`text-sm font-bold ${row.color}`}>{row.value}</span>
                </div>
              ))}
              <div className="pt-2 border-t border-(--hairline-2) flex items-center justify-between">
                <span className="text-xs text-(--ink-soft)">Total Prospects</span>
                <span className="text-sm font-bold text-(--ink)">{contactStats.total}</span>
              </div>
            </div>
          ) : (
            <div className="flex flex-col items-center gap-2 py-2">
              <Heart className="w-8 h-8 text-(--accent-2)/30" />
              <p className="text-xs text-(--ink-mute)">No contacts yet.</p>
            </div>
          )}
        </GlassCard>

        {/* Fill Pipeline */}
        <GlassCard
          title="Fill Pipeline"
          subtitle="Your opportunity book activity breakdown"
          icon={TrendingUp}
          accent="cyan"
          footer={<FooterLink label="View My Opportunities" onClick={() => navigate(`${crmBase}/my-opportunities`)} />}
        >
          {pipeline.total > 0 ? (
            <div className="w-full space-y-2.5">
              {/* Pipeline health bar */}
              <div className="w-full h-2 rounded-full bg-(--surface-3) overflow-hidden flex">
                {[
                  { value: myLeadsBuckets.overdue || 0, color: COLOR_ROSE },
                  { value: myLeadsBuckets.due_today || 0, color: COLOR_CYAN },
                  { value: pipeline.upcoming, color: COLOR_EMERALD },
                  { value: myLeadsBuckets.idle || 0, color: palette.inkSoft },
                  { value: pipeline.noActivity, color: palette.inkMute },
                ].filter(s => s.value > 0).map((s, i) => (
                  <div
                    key={i}
                    className="h-full transition-all"
                    style={{ width: `${(s.value / pipeline.total) * 100}%`, backgroundColor: s.color }}
                  />
                ))}
              </div>
              {[
                { label: 'Overdue', value: myLeadsBuckets.overdue || 0, color: 'text-(--accent-2)' },
                { label: 'Due Today', value: myLeadsBuckets.due_today || 0, color: 'text-(--accent)' },
                { label: 'Upcoming', value: pipeline.upcoming, color: 'text-(--ok)' },
                { label: 'Idle (14+ days)', value: myLeadsBuckets.idle || 0, color: 'text-(--ink-soft)' },
                { label: 'No Upcoming', value: myLeadsBuckets.no_upcoming || 0, color: 'text-(--accent)' },
                { label: 'No Activity', value: pipeline.noActivity, color: 'text-(--accent-2)' },
              ].filter(r => r.value > 0).map(row => (
                <div key={row.label} className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <div className={`w-2 h-2 rounded-full ${row.color.replace('text-', 'bg-')}`} />
                    <span className="text-xs text-(--ink-soft)">{row.label}</span>
                  </div>
                  <span className={`text-sm font-bold ${row.color}`}>{row.value}</span>
                </div>
              ))}
              <div className="pt-2 border-t border-(--hairline-2) flex items-center justify-between">
                <span className="text-xs text-(--ink-soft)">Total My Opportunities</span>
                <span className="text-sm font-bold text-(--ink)">{pipeline.total}</span>
              </div>
            </div>
          ) : (
            <div className="flex flex-col items-center gap-2 py-2">
              <TrendingUp className="w-8 h-8 text-(--accent)/30" />
              <p className="text-xs text-(--ink-mute)">No opportunities assigned yet.</p>
            </div>
          )}
        </GlassCard>

        {/* Hit Your Numbers */}
        <GlassCard
          title="Hit Your Numbers"
          subtitle="Task progress this week"
          icon={ListChecks}
          accent="indigo"
          footer={<FooterLink label="View All Tasks" onClick={() => navigate(`${crmBase}/my-opportunities`)} />}
        >
          {taskStats ? (
            <div className="w-full space-y-2.5">
              {/* Progress ring */}
              {taskStats.completed_this_week != null && taskStats.total_open != null && (
                <div className="flex items-center gap-3 pb-2 border-b border-(--hairline-2)">
                  <div className="relative w-12 h-12 shrink-0">
                    <svg viewBox="0 0 36 36" className="w-12 h-12 -rotate-90">
                      <circle cx="18" cy="18" r="15" fill="none" stroke="rgba(100,116,139,0.2)" strokeWidth="3" />
                      <circle
                        cx="18" cy="18" r="15" fill="none" stroke={COLOR_CYAN} strokeWidth="3"
                        strokeDasharray={`${Math.min(100, (taskStats.completed_this_week / Math.max(1, taskStats.completed_this_week + taskStats.total_open)) * 94)} 94`}
                        strokeLinecap="round"
                      />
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
                  <span className={`text-sm font-bold ${row.value > 0 ?`}text-${row.color}-400` : 'text-(--ink-mute)'}`}>{row.value}</span>
                </div>
              ))}

              {taskStats.by_priority && Object.keys(taskStats.by_priority).length > 0 && (
                <div className="pt-2 border-t border-(--hairline-2)">
                  <p className="text-[10px] uppercase tracking-wider text-(--ink-mute) mb-1.5">By Priority</p>
                  <div className="flex items-center gap-3">
                    {(['high', 'medium', 'low'] as const).map(p => {
                      const count = taskStats.by_priority[p] || 0
                      if (count === 0) return null
                      const colors = { high: 'bg-(--accent-2-soft) text-(--accent-2)', medium: 'bg-(--accent-soft) text-(--accent)', low: 'bg-gray-500/20 text-(--ink-soft)' }
                      return (
                        <span key={p} className={`text-[10px] px-2 py-0.5 rounded-full font-medium uppercase ${colors[p]}`}>
                          {count} {p}
                        </span>
                      )
                    })}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <p className="text-xs text-(--ink-mute) text-center">No task data available.</p>
          )}
        </GlassCard>

        {/* Today's Agenda */}
        <GlassCard
          title="Today's Agenda"
          subtitle="Tasks and callbacks due today"
          icon={CalendarClock}
          accent="cyan"
          footer={<FooterLink label="View Calendar" onClick={() => navigate(`${crmBase}/calendar`)} />}
        >
          <div className="w-full space-y-3">
            {overdueTasks.length > 0 && (
              <div>
                <p className="text-[10px] uppercase tracking-wider text-(--accent-2) mb-1.5 flex items-center gap-1">
                  <AlertTriangle className="w-3 h-3" /> Overdue ({overdueTasks.length})
                </p>
                <ul className="space-y-1.5">
                  {overdueTasks.slice(0, 3).map(t => (
                    <li
                      key={t.id}
                      onClick={() => t.lead_id ? navigate(`${crmBase}/opportunities/${t.lead_id}`) : undefined}
                      className={`px-2.5 py-2 rounded-md bg-(--accent-2-soft) border border-(--accent-2-line) text-xs flex items-start gap-2 ${t.lead_id ? 'cursor-pointer hover:bg-(--accent-2-soft)' : ''}`}
                    >
                      <AlertTriangle className="w-3.5 h-3.5 mt-0.5 shrink-0 text-(--accent-2)" />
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
                {overdueTasks.length > 0 && (
                  <p className="text-[10px] uppercase tracking-wider text-(--accent) mb-1.5">Due Today ({todaysTasks.length})</p>
                )}
                <ul className="space-y-1.5 max-h-[140px] overflow-y-auto">
                  {todaysTasks.slice(0, 5).map(t => (
                    <li
                      key={t.id}
                      onClick={() => t.lead_id ? navigate(`${crmBase}/opportunities/${t.lead_id}`) : undefined}
                      className={`px-2.5 py-2 rounded-md bg-(--surface) border border-(--hairline) text-xs flex items-start gap-2 ${t.lead_id ? 'cursor-pointer hover:bg-(--surface-3)' : ''}`}
                    >
                      <CheckCircle2 className="w-3.5 h-3.5 mt-0.5 shrink-0 text-(--accent)" />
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
                  {todaysTasks.length > 5 && (
                    <li className="text-center text-[11px] text-(--ink-mute) py-0.5">+{todaysTasks.length - 5} more</li>
                  )}
                </ul>
              </div>
            )}

            {(myLeadsBuckets.due_today || 0) > 0 && (
              <div className="pt-2 border-t border-(--hairline-2)">
                <button
                  onClick={() => navigate(`${crmBase}/my-opportunities`)}
                  className="flex items-center justify-between w-full text-xs hover:bg-(--surface-2) rounded-lg px-2 py-1.5 transition-colors"
                >
                  <div className="flex items-center gap-2">
                    <Phone className="w-3.5 h-3.5 text-(--accent)" />
                    <span className="text-(--ink-soft)">Opportunity follow-ups due today</span>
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
      </div>
    </CRMLayout>
  )
}
