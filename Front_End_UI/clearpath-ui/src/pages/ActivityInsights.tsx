import { useState, useEffect, useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Calendar, Activity, GitBranch, Users, MessageSquare,
  PhoneCall, ArrowRightLeft, CheckCircle2, Bell, Target,
  TrendingUp,
} from 'lucide-react'
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  Legend,
} from 'recharts'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
import { CRMLayout, getCrmBase, GlassCard, GlassCardFooterLink, StatCard } from '../components/crm'
import { crmApi } from '../services/crmApi'
import { formatNumber } from '../lib/utils'
import type {
  ActivitySummary, ActivityTimeseries, TeamPerformance,
  StageTransitions, CRMAnalytics, ConversionFunnel,
} from '../services/crmApi'

const TOOLTIP_STYLE = {
  backgroundColor: '#1e293b',
  border: '1px solid rgba(51,65,85,0.6)',
  borderRadius: '8px',
  fontSize: 12,
}

const NOTE_TYPE_META: Record<string, { label: string; color: string; icon: typeof MessageSquare }> = {
  comment:       { label: 'Comments',       color: 'cyan',    icon: MessageSquare },
  call_note:     { label: 'Call Notes',     color: 'blue',    icon: PhoneCall },
  status_change: { label: 'Status Changes', color: 'purple',  icon: ArrowRightLeft },
  assignment:    { label: 'Assignments',    color: 'amber',   icon: Users },
  follow_up:     { label: 'Follow-ups',     color: 'emerald', icon: Calendar },
  system:        { label: 'System',         color: 'rose',    icon: Bell },
}

export const ActivityInsights = () => {
  const navigate = useNavigate()
  const crmBase = getCrmBase()

  const [dateRange, setDateRange] = useState(30)
  const [activeTab, setActiveTab] = useState<'activity' | 'pipeline' | 'team'>('activity')
  const [isLoading, setIsLoading] = useState(true)

  const [actSummary, setActSummary] = useState<ActivitySummary | null>(null)
  const [actTimeseries, setActTimeseries] = useState<ActivityTimeseries | null>(null)
  const [teamPerf, setTeamPerf] = useState<TeamPerformance | null>(null)
  const [transitions, setTransitions] = useState<StageTransitions | null>(null)
  const [overview, setOverview] = useState<CRMAnalytics | null>(null)
  const [funnel, setFunnel] = useState<ConversionFunnel | null>(null)

  const dateTo = new Date().toISOString().split('T')[0]
  const dateFrom = new Date(Date.now() - dateRange * 86400000).toISOString().split('T')[0]
  const interval = dateRange > 90 ? 'month' : 'week'

  useEffect(() => { loadData() }, [dateRange])

  const loadData = async () => {
    setIsLoading(true)
    try {
      const [as_, at, tp, st, ov, fn] = await Promise.all([
        crmApi.getActivitySummary(dateFrom, dateTo).catch(() => null),
        crmApi.getActivityTimeseries(dateFrom, dateTo, interval).catch(() => null),
        crmApi.getTeamPerformance(dateFrom, dateTo).catch(() => null),
        crmApi.getStageTransitions(dateFrom, dateTo).catch(() => null),
        crmApi.getAnalytics(dateFrom, dateTo).catch(() => null),
        crmApi.getConversionFunnel(dateFrom, dateTo).catch(() => null),
      ])
      setActSummary(as_)
      setActTimeseries(at)
      setTeamPerf(tp)
      setTransitions(st)
      setOverview(ov)
      setFunnel(fn as ConversionFunnel | null)
    } finally {
      setIsLoading(false)
    }
  }

  const chartData = useMemo(() => {
    if (!actTimeseries?.series) return []
    return actTimeseries.series.map(p => ({
      ...p,
      period: new Date(p.period).toLocaleDateString('en-US', { month: 'short', day: 'numeric' }),
    }))
  }, [actTimeseries])

  const statusData = useMemo(() => {
    if (!overview?.leads_by_status) return []
    return Object.entries(overview.leads_by_status)
      .map(([status, count]) => ({ status, count }))
      .sort((a, b) => b.count - a.count)
  }, [overview])

  const teamData = useMemo(() => {
    if (!teamPerf?.members) return []
    return teamPerf.members.slice(0, 15).map(m => ({
      name: m.user_name || `User ${m.user_id}`,
      notes: m.notes_created,
      tasks: m.tasks_completed,
      leads: m.leads_touched,
    }))
  }, [teamPerf])

  const STAGE_ORDER = ['new', 'contacted', 'qualified', 'vob_verified', 'admitted']
  const classifyTransition = (from: string | null, to: string) => {
    const fi = STAGE_ORDER.indexOf(from || '')
    const ti = STAGE_ORDER.indexOf(to)
    if (fi === -1 || ti === -1) return 'neutral'
    return ti > fi ? 'forward' : ti < fi ? 'backward' : 'neutral'
  }

  const dateRangeFilter = (
    <div className="flex items-center gap-2">
      <Calendar className="w-3.5 h-3.5 text-gray-400" />
      <Select value={dateRange.toString()} onValueChange={(v) => setDateRange(Number(v))} disabled={isLoading}>
        <SelectTrigger className="px-3 py-1.5 bg-navy-800/40 border border-navy-700/40 text-white rounded-lg text-xs">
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
      title="Activity Insights"
      subtitle="Team activity and pipeline flow"
      headerActions={dateRangeFilter}
      loading={isLoading && !actSummary}
      loadingMessage="Loading activity data..."
    >
      {/* ── KPI Row ──────────────────────────────────────────────── */}
      <div className="px-6 pt-4 grid grid-cols-1 md:grid-cols-3 gap-3">
        <StatCard
          label="Total Activities"
          value={formatNumber((actSummary?.total_notes ?? 0) + (actSummary?.total_tasks_created ?? 0))}
          icon={Activity}
          accent="cyan"
          subtext={`${actSummary?.total_notes ?? 0} notes · ${actSummary?.total_tasks_created ?? 0} tasks`}
        />
        <StatCard
          label="Tasks Completed"
          value={formatNumber(actSummary?.tasks_completed ?? 0)}
          icon={CheckCircle2}
          accent="emerald"
          subtext={dateRange > 0 ? `${((actSummary?.tasks_completed ?? 0) / dateRange).toFixed(1)}/day avg` : '—'}
        />
        <StatCard
          label="Pipeline Transitions"
          value={formatNumber(transitions?.total_transitions ?? 0)}
          icon={GitBranch}
          accent="purple"
          subtext="stage movements"
        />
      </div>

      {/* ── Tab Toggle ───────────────────────────────────────────── */}
      <div className="px-6 pt-5 flex items-center gap-1.5">
        {[
          { key: 'activity' as const, label: 'Activity', icon: Activity },
          { key: 'pipeline' as const, label: 'Pipeline Flow', icon: GitBranch },
          { key: 'team' as const, label: 'Team', icon: Users },
        ].map(tab => (
          <button
            key={tab.key}
            onClick={() => setActiveTab(tab.key)}
            className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-medium transition-colors ${
              activeTab === tab.key
                ? 'bg-navy-700/60 text-white border border-navy-600/50'
                : 'text-gray-400 hover:text-white hover:bg-navy-800/40 border border-transparent'
            }`}
          >
            <tab.icon className="w-3.5 h-3.5" /> {tab.label}
          </button>
        ))}
      </div>

      {/* ── Activity Tab ─────────────────────────────────────────── */}
      {activeTab === 'activity' && (
        <div className="px-6 py-4 space-y-4">
          {/* Volume chart */}
          {chartData.length > 0 && (
            <GlassCard title="Activity Volume" subtitle={`Notes and tasks over the last ${dateRange} days`} icon={Activity} accent="cyan">
              <ResponsiveContainer width="100%" height={260}>
                <BarChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" />
                  <XAxis dataKey="period" stroke="#6b7280" fontSize={10} />
                  <YAxis stroke="#6b7280" fontSize={10} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Bar dataKey="comments_count" stackId="notes" fill="#06b6d4" name="Comments" />
                  <Bar dataKey="call_notes_count" stackId="notes" fill="#3b82f6" name="Call Notes" />
                  <Bar dataKey="status_changes_count" stackId="notes" fill="#8b5cf6" name="Status Changes" />
                  <Bar dataKey="tasks_completed" fill="#10b981" name="Tasks Done" />
                </BarChart>
              </ResponsiveContainer>
            </GlassCard>
          )}

          {/* Note type breakdown */}
          {actSummary && Object.keys(actSummary.notes_by_type).length > 0 && (
            <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
              {Object.entries(actSummary.notes_by_type).map(([type, count]) => {
                const meta = NOTE_TYPE_META[type] || { label: type, color: 'cyan', icon: MessageSquare }
                return (
                  <StatCard key={type} label={meta.label} value={formatNumber(count)} icon={meta.icon} accent={meta.color as any} />
                )
              })}
            </div>
          )}

          {/* Empty */}
          {(!actSummary || actSummary.total_notes === 0) && !isLoading && (
            <div className="flex flex-col items-center gap-2 py-16">
              <Activity className="w-10 h-10 text-gray-600" />
              <p className="text-sm text-gray-400">No activity in this period</p>
              <p className="text-[10px] text-gray-500">Try a larger date range</p>
            </div>
          )}
        </div>
      )}

      {/* ── Pipeline Flow Tab ────────────────────────────────────── */}
      {activeTab === 'pipeline' && (
        <div className="px-6 py-4 space-y-4">
          {/* Funnel */}
          {funnel && (
            <GlassCard title="Conversion Funnel" subtitle="Lead progression through pipeline stages" icon={Target} accent="purple">
              <div className="flex items-end gap-3 justify-center h-40">
                {[
                  { label: 'Total', value: (funnel as any).total_leads, color: 'bg-cyan-500' },
                  { label: 'Contacted', value: (funnel as any).contacted, color: 'bg-blue-500' },
                  { label: 'VOB', value: (funnel as any).vob_verified, color: 'bg-purple-500' },
                  { label: 'Admitted', value: (funnel as any).admitted, color: 'bg-emerald-500' },
                ].map((stage) => {
                  const maxVal = (funnel as any).total_leads || 1
                  const pct = Math.max((stage.value / maxVal) * 100, 5)
                  return (
                    <div key={stage.label} className="flex-1 flex flex-col items-center gap-1.5">
                      <span className="text-sm font-bold text-white">{formatNumber(stage.value)}</span>
                      <div className="w-full rounded-t-md overflow-hidden" style={{ height: `${pct}%`, minHeight: 12 }}>
                        <div className={`w-full h-full ${stage.color} opacity-70`} />
                      </div>
                      <span className="text-[10px] text-gray-400">{stage.label}</span>
                    </div>
                  )
                })}
              </div>
              {funnel && (
                <div className="flex items-center gap-4 mt-4 pt-3 border-t border-navy-700/30">
                  {Object.entries((funnel as any).conversion_rates || {}).filter(([k]) => k !== 'lead_to_admit').map(([key, val]) => (
                    <div key={key} className="text-center flex-1">
                      <p className="text-[10px] text-gray-500">{key.replace(/_/g, ' ').replace('lead to', 'Lead → ').replace('contact to', 'Contact → ').replace('vob to', 'VOB → ')}</p>
                      <p className="text-xs font-bold text-purple-400">{(val as number).toFixed(1)}%</p>
                    </div>
                  ))}
                </div>
              )}
            </GlassCard>
          )}

          {/* Stage Transitions */}
          {transitions && transitions.transitions.length > 0 && (
            <GlassCard title="Stage Transitions" subtitle={`${transitions.total_transitions} total movements`} icon={ArrowRightLeft} accent="indigo">
              <div className="overflow-x-auto -mx-5">
                <table className="w-full min-w-[500px]">
                  <thead>
                    <tr className="border-b border-navy-700/30">
                      <th className="px-5 py-2 text-left text-[10px] font-bold text-gray-400 uppercase tracking-wider">From</th>
                      <th className="px-2 py-2 text-center text-[10px] text-gray-600">→</th>
                      <th className="px-4 py-2 text-left text-[10px] font-bold text-gray-400 uppercase tracking-wider">To</th>
                      <th className="px-4 py-2 text-right text-[10px] font-bold text-gray-400 uppercase tracking-wider">Count</th>
                      <th className="px-4 py-2 text-center text-[10px] font-bold text-gray-400 uppercase tracking-wider">Direction</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-navy-700/20">
                    {transitions.transitions.slice(0, 20).map((t, i) => {
                      const dir = classifyTransition(t.from_stage, t.to_stage)
                      return (
                        <tr key={i} className="hover:bg-navy-700/20 transition-colors">
                          <td className="px-5 py-2 text-xs text-gray-300">{t.from_stage || '(none)'}</td>
                          <td className="px-2 py-2 text-center text-gray-600 text-[10px]">→</td>
                          <td className="px-4 py-2 text-xs text-white font-medium">{t.to_stage}</td>
                          <td className="px-4 py-2 text-xs text-right font-bold text-white">{formatNumber(t.count)}</td>
                          <td className="px-4 py-2 text-center">
                            <span className={`text-[10px] px-2 py-0.5 rounded-md border font-medium ${
                              dir === 'forward' ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                                : dir === 'backward' ? 'bg-rose-500/15 text-rose-300 border-rose-500/30'
                                : 'bg-gray-500/15 text-gray-400 border-gray-500/30'
                            }`}>{dir === 'forward' ? '▲ Fwd' : dir === 'backward' ? '▼ Back' : '—'}</span>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </GlassCard>
          )}

          {/* Status Distribution */}
          {statusData.length > 0 && (
            <GlassCard title="Status Distribution" subtitle="Current lead counts by pipeline status" icon={TrendingUp} accent="blue">
              <ResponsiveContainer width="100%" height={220}>
                <BarChart data={statusData} layout="vertical" margin={{ left: 10 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" horizontal={false} />
                  <XAxis type="number" stroke="#6b7280" fontSize={10} />
                  <YAxis type="category" dataKey="status" stroke="#6b7280" width={110} fontSize={10} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v: number) => [formatNumber(v), 'Leads']} />
                  <Bar dataKey="count" fill="#3b82f6" radius={[0, 3, 3, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </GlassCard>
          )}
        </div>
      )}

      {/* ── Team Tab ─────────────────────────────────────────────── */}
      {activeTab === 'team' && (
        <div className="px-6 py-4 space-y-4">
          {teamData.length > 0 ? (
            <>
              <GlassCard title="Team Leaderboard" subtitle="Notes created and tasks completed per member" icon={Users} accent="emerald">
                <ResponsiveContainer width="100%" height={Math.max(180, teamData.length * 36)}>
                  <BarChart data={teamData} layout="vertical" margin={{ left: 10 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" horizontal={false} />
                    <XAxis type="number" stroke="#6b7280" fontSize={10} />
                    <YAxis type="category" dataKey="name" stroke="#6b7280" width={130} fontSize={10} />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Bar dataKey="notes" fill="#06b6d4" name="Notes" stackId="a" />
                    <Bar dataKey="tasks" fill="#10b981" name="Tasks Done" stackId="a" />
                  </BarChart>
                </ResponsiveContainer>
              </GlassCard>

              <GlassCard title="Detailed Breakdown" icon={Users} accent="cyan">
                <div className="overflow-x-auto -mx-5">
                  <table className="w-full min-w-[500px]">
                    <thead>
                      <tr className="border-b border-navy-700/30">
                        <th className="px-5 py-2.5 text-left text-[10px] font-bold text-gray-400 uppercase tracking-wider">Team Member</th>
                        <th className="px-4 py-2.5 text-right text-[10px] font-bold text-gray-400 uppercase tracking-wider">Notes</th>
                        <th className="px-4 py-2.5 text-right text-[10px] font-bold text-gray-400 uppercase tracking-wider">Tasks Done</th>
                        <th className="px-4 py-2.5 text-right text-[10px] font-bold text-gray-400 uppercase tracking-wider">Leads Touched</th>
                        <th className="px-4 py-2.5 text-right text-[10px] font-bold text-gray-400 uppercase tracking-wider">Total</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-navy-700/20">
                      {teamData.map((m, i) => (
                        <tr key={i} className="hover:bg-navy-700/20 transition-colors">
                          <td className="px-5 py-2.5 text-xs font-medium text-white">{m.name}</td>
                          <td className="px-4 py-2.5 text-xs text-right text-cyan-400">{formatNumber(m.notes)}</td>
                          <td className="px-4 py-2.5 text-xs text-right text-emerald-400">{formatNumber(m.tasks)}</td>
                          <td className="px-4 py-2.5 text-xs text-right text-gray-300">{formatNumber(m.leads)}</td>
                          <td className="px-4 py-2.5 text-xs text-right font-bold text-white">{formatNumber(m.notes + m.tasks)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </GlassCard>
            </>
          ) : (
            <div className="flex flex-col items-center gap-2 py-16">
              <Users className="w-10 h-10 text-gray-600" />
              <p className="text-sm text-gray-400">No team activity in this period</p>
              <p className="text-[10px] text-gray-500">Try a larger date range</p>
            </div>
          )}
        </div>
      )}

      <div className="pb-6" />
    </CRMLayout>
  )
}
