import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowLeft, BarChart3, TrendingUp, Activity } from 'lucide-react'
import { saasApi } from '../../services/saasApi'
import { SaaSProfileButton } from '../../components/saas/SaaSProfileButton'

interface UsageSummary {
  daily: Record<string, number>
  monthly: Record<string, number>
  period: { today: string; month_start: string }
}

interface HistoryPoint {
  date: string
  count: number
}

const METRIC_LABELS: Record<string, string> = {
  ai_queries: 'AI Analyst Queries',
  leads_created: 'Leads Created',
  api_calls: 'API Calls',
}

export const SaaSUsageDashboard = () => {
  const navigate = useNavigate()
  const [summary, setSummary] = useState<UsageSummary | null>(null)
  const [history, setHistory] = useState<HistoryPoint[]>([])
  const [selectedMetric, setSelectedMetric] = useState('ai_queries')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    loadData()
  }, [])

  useEffect(() => {
    loadHistory()
  }, [selectedMetric])

  const loadData = async () => {
    try {
      const data = await saasApi.getUsage()
      setSummary(data)
    } catch {
      // silent
    } finally {
      setLoading(false)
    }
  }

  const loadHistory = async () => {
    try {
      const data = await saasApi.getUsageHistory(selectedMetric, 'daily', 30)
      setHistory(data)
    } catch {
      // silent
    }
  }

  const maxCount = Math.max(...history.map(h => h.count), 1)

  if (loading) {
    return (
      <div className="min-h-screen hexagon-bg flex items-center justify-center">
        <div className="w-12 h-12 border-4 border-cyan-500 border-t-transparent rounded-full animate-spin" />
      </div>
    )
  }

  return (
    <div className="min-h-screen hexagon-bg">
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-50">
        <div className="max-w-5xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-4">
            <button onClick={() => navigate('/saas/dashboard')} className="p-2 rounded-lg hover:bg-navy-800 transition-colors">
              <ArrowLeft className="w-5 h-5 text-gray-400" />
            </button>
            <div>
              <h1 className="text-xl font-bold text-white">Usage Dashboard</h1>
              <p className="text-sm text-gray-400">Track your platform usage</p>
            </div>
          </div>
          <SaaSProfileButton />
        </div>
      </header>

      <main className="max-w-5xl mx-auto px-6 py-8 space-y-8">
        {/* Summary Cards */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {Object.entries(METRIC_LABELS).map(([key, label]) => (
            <div
              key={key}
              onClick={() => setSelectedMetric(key)}
              className={`p-5 rounded-xl border cursor-pointer transition-all ${
                selectedMetric === key
                  ? 'bg-cyan-500/10 border-cyan-500/30'
                  : 'bg-navy-800/50 border-navy-600/30 hover:border-navy-500/50'
              }`}
            >
              <div className="flex items-center gap-2 mb-3">
                <Activity className={`w-4 h-4 ${selectedMetric === key ? 'text-cyan-400' : 'text-gray-400'}`} />
                <span className="text-xs font-medium text-gray-400 uppercase tracking-wider">{label}</span>
              </div>
              <div className="flex items-end gap-4">
                <div>
                  <div className="text-2xl font-bold text-white">
                    {(summary?.monthly[key] || 0).toLocaleString()}
                  </div>
                  <div className="text-xs text-gray-500">this month</div>
                </div>
                <div className="text-right">
                  <div className="text-lg font-semibold text-gray-300">
                    {(summary?.daily[key] || 0).toLocaleString()}
                  </div>
                  <div className="text-xs text-gray-500">today</div>
                </div>
              </div>
            </div>
          ))}
        </div>

        {/* Simple Bar Chart */}
        <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-6">
          <div className="flex items-center justify-between mb-6">
            <h2 className="text-lg font-bold text-white flex items-center gap-2">
              <TrendingUp className="w-5 h-5 text-cyan-400" />
              {METRIC_LABELS[selectedMetric]} — Last 30 Days
            </h2>
          </div>

          {history.length === 0 ? (
            <div className="text-center py-12 text-gray-500">
              <BarChart3 className="w-12 h-12 mx-auto mb-3 opacity-30" />
              <p>No usage data yet</p>
            </div>
          ) : (
            <div className="flex items-end gap-[2px] h-48">
              {history.map((point) => (
                <div key={point.date} className="flex-1 flex flex-col items-center justify-end h-full group relative">
                  <div
                    className="w-full bg-gradient-to-t from-cyan-500 to-blue-500 rounded-t opacity-70 hover:opacity-100 transition-opacity min-h-[2px]"
                    style={{ height: `${Math.max((point.count / maxCount) * 100, 1)}%` }}
                  />
                  {/* Tooltip */}
                  <div className="absolute bottom-full mb-2 hidden group-hover:block z-10">
                    <div className="bg-navy-800 border border-navy-600 rounded-lg px-3 py-1.5 text-xs whitespace-nowrap shadow-xl">
                      <div className="font-medium text-white">{(point.count ?? 0).toLocaleString()}</div>
                      <div className="text-gray-400">{new Date(point.date).toLocaleDateString()}</div>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </main>
    </div>
  )
}
