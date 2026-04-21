import { useEffect, useState } from 'react'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  LineChart,
  Line,
  PieChart,
  Pie,
  Cell,
} from 'recharts'
import { FileText, CheckCircle2, AlertTriangle, Users, Activity, RefreshCw } from 'lucide-react'
import { formatNumber } from '../../lib/utils'
import {
  metaAdsExtensionsApi,
  type LeadFormSummary,
  type FormResponseAnalysis,
  type PageSummary,
} from '../../services/metaAdsExtensionsApi'

const COLORS = ['#06b6d4', '#3b82f6', '#8b5cf6', '#ec4899', '#f59e0b', '#10b981']

/**
 * Meta Lead Forms tab — form-level analytics, page subscription health,
 * form response distribution, lead volume trends. Pure Meta data.
 */
export const MetaLeadFormsTab = ({
  accountId,
  days,
  startDate,
  endDate,
}: {
  accountId?: string
  days?: number
  startDate?: string
  endDate?: string
}) => {
  const [forms, setForms] = useState<LeadFormSummary[]>([])
  const [pages, setPages] = useState<PageSummary[]>([])
  const [volumeTrend, setVolumeTrend] = useState<{ date: string; count: number }[]>([])
  const [selectedFormId, setSelectedFormId] = useState<string | null>(null)
  const [formResponses, setFormResponses] = useState<FormResponseAnalysis[]>([])
  const [isLoading, setIsLoading] = useState(false)

  const baseOpts = { days, start_date: startDate, end_date: endDate }

  useEffect(() => {
    const load = async () => {
      setIsLoading(true)
      try {
        const [f, p, v] = await Promise.all([
          metaAdsExtensionsApi.getLeadForms(baseOpts),
          metaAdsExtensionsApi.getPages(),
          metaAdsExtensionsApi.getLeadVolumeTrend(baseOpts),
        ])
        setForms(f)
        setPages(p)
        setVolumeTrend(v)
      } catch (e) {
        console.error('Lead forms load failed', e)
      } finally {
        setIsLoading(false)
      }
    }
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [accountId, days, startDate, endDate])

  useEffect(() => {
    if (!selectedFormId) {
      setFormResponses([])
      return
    }
    metaAdsExtensionsApi
      .getFormResponses(selectedFormId, baseOpts)
      .then(setFormResponses)
      .catch(e => console.error('Form responses load failed', e))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedFormId])

  const statusMix = forms.reduce<Record<string, number>>((acc, f) => {
    Object.entries(f.status_counts).forEach(([k, v]) => {
      acc[k] = (acc[k] || 0) + v
    })
    return acc
  }, {})
  const statusPie = Object.entries(statusMix).map(([name, value]) => ({ name, value }))
  const totalLeads = forms.reduce((s, f) => s + f.lead_count, 0)

  return (
    <div className="space-y-6">
      {/* KPI strip */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <StatCard label="Total Leads" value={formatNumber(totalLeads)} icon={Users} />
        <StatCard label="Active Forms" value={String(forms.length)} icon={FileText} />
        <StatCard label="Connected Pages" value={String(pages.filter(p => p.is_active).length)} icon={CheckCircle2} />
        <StatCard
          label="Subscription Errors"
          value={String(pages.filter(p => p.subscription_error).length)}
          icon={AlertTriangle}
          warn={pages.some(p => !!p.subscription_error)}
        />
      </div>

      {/* Volume trend */}
      <div className="bg-navy-800/50 border border-cyan-500/20 rounded-xl p-4">
        <h3 className="text-sm font-semibold text-white mb-3 flex items-center gap-2">
          <Activity className="w-4 h-4 text-cyan-400" /> Lead Volume Trend
        </h3>
        {volumeTrend.length ? (
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={volumeTrend}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="date" stroke="#94a3b8" fontSize={10} />
              <YAxis stroke="#94a3b8" fontSize={10} />
              <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155' }} />
              <Line type="monotone" dataKey="count" stroke="#06b6d4" strokeWidth={2} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <div className="text-gray-500 text-xs">{isLoading ? 'Loading…' : 'No leads in range'}</div>
        )}
      </div>

      {/* Forms table + Status pie */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 bg-navy-800/50 border border-cyan-500/20 rounded-xl p-4">
          <h3 className="text-sm font-semibold text-white mb-3">Forms</h3>
          <div className="overflow-x-auto max-h-96">
            <table className="w-full text-sm">
              <thead className="text-xs text-gray-400 border-b border-navy-700 sticky top-0 bg-navy-800">
                <tr>
                  <th className="text-left py-2 px-2">Form</th>
                  <th className="text-left py-2 px-2">Page</th>
                  <th className="text-right py-2 px-2">Leads</th>
                  <th className="text-right py-2 px-2">Last Lead</th>
                  <th className="text-left py-2 px-2">Status Mix</th>
                </tr>
              </thead>
              <tbody>
                {forms.map(f => (
                  <tr
                    key={f.form_id}
                    onClick={() => setSelectedFormId(f.form_id)}
                    className={`border-b border-navy-700/50 cursor-pointer hover:bg-navy-700/30 ${
                      selectedFormId === f.form_id ? 'bg-cyan-500/10' : ''
                    }`}
                  >
                    <td className="py-2 px-2">
                      <div className="text-white">{f.form_name || f.form_id}</div>
                      <div className="text-gray-500 text-[10px]">{f.form_id}</div>
                    </td>
                    <td className="py-2 px-2 text-gray-400 text-xs">{f.page_id || '—'}</td>
                    <td className="py-2 px-2 text-right text-white font-medium">{f.lead_count}</td>
                    <td className="py-2 px-2 text-right text-gray-400 text-xs">
                      {f.last_lead_at ? new Date(f.last_lead_at).toLocaleDateString() : '—'}
                    </td>
                    <td className="py-2 px-2">
                      <div className="flex gap-1 flex-wrap">
                        {Object.entries(f.status_counts)
                          .sort((a, b) => b[1] - a[1])
                          .slice(0, 4)
                          .map(([k, v]) => (
                            <span
                              key={k}
                              className="px-1.5 py-0.5 text-[10px] rounded bg-navy-900/60 border border-navy-600 text-gray-300"
                            >
                              {k}: {v}
                            </span>
                          ))}
                      </div>
                    </td>
                  </tr>
                ))}
                {!forms.length && (
                  <tr>
                    <td colSpan={5} className="py-4 text-center text-gray-500 text-xs">
                      No forms with leads in range
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className="bg-navy-800/50 border border-cyan-500/20 rounded-xl p-4">
          <h3 className="text-sm font-semibold text-white mb-3">Lead Status Mix</h3>
          {statusPie.length ? (
            <ResponsiveContainer width="100%" height={220}>
              <PieChart>
                <Pie data={statusPie} dataKey="value" nameKey="name" outerRadius={70} label>
                  {statusPie.map((_, i) => (
                    <Cell key={i} fill={COLORS[i % COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155' }} />
              </PieChart>
            </ResponsiveContainer>
          ) : (
            <div className="text-gray-500 text-xs">No data</div>
          )}
        </div>
      </div>

      {/* Form responses */}
      {selectedFormId && (
        <div className="bg-navy-800/50 border border-cyan-500/40 rounded-xl p-4">
          <h3 className="text-sm font-semibold text-cyan-200 mb-3">
            Form Responses · {forms.find(f => f.form_id === selectedFormId)?.form_name || selectedFormId}
          </h3>
          {formResponses.length ? (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {formResponses.map(r => {
                const data = Object.entries(r.answer_distribution)
                  .sort((a, b) => b[1] - a[1])
                  .slice(0, 10)
                  .map(([answer, count]) => ({ answer, count }))
                return (
                  <div key={r.question} className="bg-navy-900/60 rounded-lg p-3">
                    <div className="text-xs font-medium text-white mb-2">{r.question}</div>
                    <div className="text-[10px] text-gray-500 mb-2">{r.total_responses} responses</div>
                    <ResponsiveContainer width="100%" height={140}>
                      <BarChart data={data} layout="vertical">
                        <XAxis type="number" stroke="#94a3b8" fontSize={10} />
                        <YAxis
                          dataKey="answer"
                          type="category"
                          stroke="#94a3b8"
                          fontSize={10}
                          width={120}
                        />
                        <Tooltip contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155' }} />
                        <Bar dataKey="count" fill="#06b6d4" />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )
              })}
            </div>
          ) : (
            <div className="text-gray-500 text-xs">No responses recorded</div>
          )}
        </div>
      )}

      {/* Pages */}
      <div className="bg-navy-800/50 border border-cyan-500/20 rounded-xl p-4">
        <h3 className="text-sm font-semibold text-white mb-3 flex items-center gap-2">
          <RefreshCw className="w-4 h-4 text-cyan-400" /> Connected Pages
        </h3>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-xs text-gray-400 border-b border-navy-700">
              <tr>
                <th className="text-left py-2 px-2">Page</th>
                <th className="text-left py-2 px-2">Status</th>
                <th className="text-right py-2 px-2">Leads</th>
                <th className="text-right py-2 px-2">Last Lead</th>
                <th className="text-left py-2 px-2">Subscription Error</th>
              </tr>
            </thead>
            <tbody>
              {pages.map(p => (
                <tr key={p.page_id} className="border-b border-navy-700/50">
                  <td className="py-2 px-2">
                    <div className="text-white">{p.page_name || p.page_id}</div>
                    <div className="text-gray-500 text-[10px]">{p.page_id}</div>
                  </td>
                  <td className="py-2 px-2">
                    {!p.is_active ? (
                      <span className="text-gray-500 text-xs">inactive</span>
                    ) : p.is_subscribed ? (
                      <span className="text-emerald-400 text-xs flex items-center gap-1">
                        <CheckCircle2 className="w-3 h-3" /> subscribed
                      </span>
                    ) : (
                      <span className="text-amber-400 text-xs flex items-center gap-1">
                        <AlertTriangle className="w-3 h-3" /> not subscribed
                      </span>
                    )}
                  </td>
                  <td className="py-2 px-2 text-right">{formatNumber(p.leads_count)}</td>
                  <td className="py-2 px-2 text-right text-gray-400 text-xs">
                    {p.last_lead_received_at ? new Date(p.last_lead_received_at).toLocaleDateString() : '—'}
                  </td>
                  <td className="py-2 px-2 text-rose-300 text-xs max-w-md truncate">
                    {p.subscription_error || '—'}
                  </td>
                </tr>
              ))}
              {!pages.length && (
                <tr>
                  <td colSpan={5} className="py-4 text-center text-gray-500 text-xs">
                    No pages connected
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

const StatCard = ({
  label,
  value,
  icon: Icon,
  warn,
}: {
  label: string
  value: string
  icon: React.ComponentType<{ className?: string }>
  warn?: boolean
}) => (
  <div className={`bg-navy-900/60 border rounded-lg p-4 ${warn ? 'border-amber-500/40' : 'border-cyan-500/20'}`}>
    <div className="flex items-center justify-between">
      <Icon className={`w-5 h-5 ${warn ? 'text-amber-400' : 'text-cyan-400'}`} />
    </div>
    <div className="text-xs text-gray-400 uppercase tracking-wider mt-2">{label}</div>
    <div className="text-2xl font-bold text-white mt-1">{value}</div>
  </div>
)
