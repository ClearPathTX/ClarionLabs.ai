import { useEffect, useState, useMemo } from 'react'
import { Clock, MessageSquare } from 'lucide-react'
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer, BarChart, Bar } from 'recharts'
import axios from 'axios'
import { API_URL } from '../../config'
import type { RepSessionStatus } from '../../services/dialerAdminApi'

interface HistoryTabProps {
  rep: RepSessionStatus
}

interface HistoryData {
  rep_id: number
  date_range: { start: string; end: string }
  daily_stats: Array<{
    date: string
    total_calls: number
    calls_answered: number
    calls_transferred: number
    no_answers: number
    busy_signals: number
    voicemails: number
    screening_detected: number
    answer_rate: number
    transfer_rate: number
    avg_ring_time: number | null
    avg_wait_time: number | null
    avg_talk_time: number | null
  }>
  this_week_average: {
    avg_ring_time: number
    avg_wait_time: number
    avg_talk_time: number
    answer_rate: number
    transfer_rate: number
    total_calls: number
  }
  last_week_average: {
    avg_ring_time: number
    avg_wait_time: number
    avg_talk_time: number
    answer_rate: number
    transfer_rate: number
    total_calls: number
  }
}

const TrendBadge = ({ current, previous }: { current: number; previous: number }) => {
  if (previous === 0) return <span className="text-gray-400">—</span>
  const change = current - previous
  const percent = ((change / previous) * 100).toFixed(1)

  if (change > 0) {
    return <span className="text-red-400">↑ +{percent}%</span>
  } else if (change < 0) {
    return <span className="text-green-400">↓ {percent}%</span>
  }
  return <span className="text-gray-400">→ 0%</span>
}

export const HistoryTab = ({ rep }: HistoryTabProps) => {
  const [historyData, setHistoryData] = useState<HistoryData | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const fetchHistory = async () => {
      try {
        const token = localStorage.getItem('auth_token')
        if (!token) return

        const response = await axios.get<HistoryData>(
          `${API_URL}/auto-dialer/admin/reps/${rep.rep_id}/history?days=14`,
          {
            headers: { Authorization: `Bearer ${token}` },
          }
        )
        setHistoryData(response.data)
      } catch (error) {
        console.error('Failed to fetch history:', error)
      } finally {
        setLoading(false)
      }
    }

    fetchHistory()
  }, [rep.rep_id])

  const chartData = useMemo(() => {
    if (!historyData) return []
    return historyData.daily_stats.map((stat) => ({
      date: new Date(stat.date).toLocaleDateString('en-US', { month: 'short', day: 'numeric' }),
      ring_time: stat.avg_ring_time || 0,
      wait_time: stat.avg_wait_time || 0,
      talk_time: stat.avg_talk_time || 0,
      total_calls: stat.total_calls,
      answer_rate: stat.answer_rate || 0,
      transfer_rate: stat.transfer_rate || 0,
    }))
  }, [historyData])

  if (loading) {
    return (
      <div className="space-y-6">
        <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
          <p className="text-gray-500">Loading history...</p>
        </div>
      </div>
    )
  }

  if (!historyData) {
    return (
      <div className="space-y-6">
        <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
          <p className="text-gray-500">No historical data available</p>
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* Weekly Comparison */}
      <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
        <h3 className="text-lg font-semibold text-cyan-400 mb-4">Weekly Comparison</h3>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {/* Ring Time */}
          <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
            <p className="text-gray-500 text-sm mb-2 flex items-center gap-1.5"><Clock className="w-3.5 h-3.5" /> Ring Time</p>
            <div className="flex items-end justify-between">
              <div>
                <p className="text-2xl font-bold text-amber-400">{historyData.this_week_average.avg_ring_time}s</p>
                <p className="text-xs text-gray-500 mt-1">This week</p>
              </div>
              <div className="text-right">
                <TrendBadge
                  current={historyData.this_week_average.avg_ring_time}
                  previous={historyData.last_week_average.avg_ring_time}
                />
              </div>
            </div>
            <p className="text-xs text-gray-500 mt-3">Last week: {historyData.last_week_average.avg_ring_time}s</p>
          </div>

          {/* Wait Time */}
          <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
            <p className="text-gray-500 text-sm mb-2 flex items-center gap-1.5"><Clock className="w-3.5 h-3.5" /> Wait Time</p>
            <div className="flex items-end justify-between">
              <div>
                <p className="text-2xl font-bold text-blue-400">{historyData.this_week_average.avg_wait_time}s</p>
                <p className="text-xs text-gray-500 mt-1">This week</p>
              </div>
              <div className="text-right">
                <TrendBadge
                  current={historyData.this_week_average.avg_wait_time}
                  previous={historyData.last_week_average.avg_wait_time}
                />
              </div>
            </div>
            <p className="text-xs text-gray-500 mt-3">Last week: {historyData.last_week_average.avg_wait_time}s</p>
          </div>

          {/* Talk Time */}
          <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
            <p className="text-gray-500 text-sm mb-2 flex items-center gap-1.5"><MessageSquare className="w-3.5 h-3.5" /> Talk Time</p>
            <div className="flex items-end justify-between">
              <div>
                <p className="text-2xl font-bold text-green-400">{historyData.this_week_average.avg_talk_time}s</p>
                <p className="text-xs text-gray-500 mt-1">This week</p>
              </div>
              <div className="text-right">
                <TrendBadge
                  current={historyData.this_week_average.avg_talk_time}
                  previous={historyData.last_week_average.avg_talk_time}
                />
              </div>
            </div>
            <p className="text-xs text-gray-500 mt-3">Last week: {historyData.last_week_average.avg_talk_time}s</p>
          </div>
        </div>
      </div>

      {/* Timing Trends Chart */}
      <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
        <h3 className="text-lg font-semibold text-cyan-400 mb-4">Timing Trends (Last 14 Days)</h3>
        <ResponsiveContainer width="100%" height={300}>
          <LineChart data={chartData}>
            <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
            <XAxis dataKey="date" stroke="#9ca3af" />
            <YAxis stroke="#9ca3af" label={{ value: 'Seconds', angle: -90, position: 'insideLeft' }} />
            <Tooltip contentStyle={{ backgroundColor: '#1f2937', border: '1px solid #374151' }} />
            <Legend />
            <Line type="monotone" dataKey="ring_time" stroke="#f59e0b" name="Ring Time" />
            <Line type="monotone" dataKey="wait_time" stroke="#3b82f6" name="Wait Time" />
            <Line type="monotone" dataKey="talk_time" stroke="#10b981" name="Talk Time" />
          </LineChart>
        </ResponsiveContainer>
      </div>

      {/* Call Volume Chart */}
      <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
        <h3 className="text-lg font-semibold text-cyan-400 mb-4">Daily Call Volume (Last 14 Days)</h3>
        <ResponsiveContainer width="100%" height={250}>
          <BarChart data={chartData}>
            <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
            <XAxis dataKey="date" stroke="#9ca3af" />
            <YAxis stroke="#9ca3af" />
            <Tooltip contentStyle={{ backgroundColor: '#1f2937', border: '1px solid #374151' }} />
            <Bar dataKey="total_calls" fill="#22d3ee" radius={[8, 8, 0, 0]} name="Total Calls" />
          </BarChart>
        </ResponsiveContainer>
      </div>

      {/* Performance Metrics Comparison */}
      <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
        <h3 className="text-lg font-semibold text-cyan-400 mb-4">Performance Metrics Comparison</h3>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {/* Answer Rate */}
          <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
            <p className="text-gray-500 text-sm mb-3">Answer Rate</p>
            <div className="space-y-2">
              <div>
                <p className="text-xs text-gray-500">This Week</p>
                <p className="text-2xl font-bold text-green-400">{historyData.this_week_average.answer_rate.toFixed(1)}%</p>
              </div>
              <div>
                <p className="text-xs text-gray-500">Last Week</p>
                <p className="text-lg font-semibold text-gray-400">{historyData.last_week_average.answer_rate.toFixed(1)}%</p>
              </div>
              <div className="pt-2 border-t border-navy-600/20">
                <TrendBadge
                  current={historyData.this_week_average.answer_rate}
                  previous={historyData.last_week_average.answer_rate}
                />
              </div>
            </div>
          </div>

          {/* Transfer Rate */}
          <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
            <p className="text-gray-500 text-sm mb-3">Transfer Rate</p>
            <div className="space-y-2">
              <div>
                <p className="text-xs text-gray-500">This Week</p>
                <p className="text-2xl font-bold text-blue-400">{historyData.this_week_average.transfer_rate.toFixed(1)}%</p>
              </div>
              <div>
                <p className="text-xs text-gray-500">Last Week</p>
                <p className="text-lg font-semibold text-gray-400">{historyData.last_week_average.transfer_rate.toFixed(1)}%</p>
              </div>
              <div className="pt-2 border-t border-navy-600/20">
                <TrendBadge
                  current={historyData.this_week_average.transfer_rate}
                  previous={historyData.last_week_average.transfer_rate}
                />
              </div>
            </div>
          </div>

          {/* Call Volume */}
          <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
            <p className="text-gray-500 text-sm mb-3">Total Calls</p>
            <div className="space-y-2">
              <div>
                <p className="text-xs text-gray-500">This Week</p>
                <p className="text-2xl font-bold text-cyan-400">{historyData.this_week_average.total_calls}</p>
              </div>
              <div>
                <p className="text-xs text-gray-500">Last Week</p>
                <p className="text-lg font-semibold text-gray-400">{historyData.last_week_average.total_calls}</p>
              </div>
              <div className="pt-2 border-t border-navy-600/20">
                <TrendBadge
                  current={historyData.this_week_average.total_calls}
                  previous={historyData.last_week_average.total_calls}
                />
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Performance Rate Trends Chart */}
      <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
        <h3 className="text-lg font-semibold text-cyan-400 mb-4">Performance Rate Trends (Last 14 Days)</h3>
        <ResponsiveContainer width="100%" height={300}>
          <LineChart data={chartData}>
            <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
            <XAxis dataKey="date" stroke="#9ca3af" />
            <YAxis stroke="#9ca3af" label={{ value: 'Percentage %', angle: -90, position: 'insideLeft' }} />
            <Tooltip contentStyle={{ backgroundColor: '#1f2937', border: '1px solid #374151' }} />
            <Legend />
            <Line type="monotone" dataKey="answer_rate" stroke="#10b981" name="Answer Rate %" />
          </LineChart>
        </ResponsiveContainer>
      </div>

      {/* Data Table */}
      <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
        <h3 className="text-lg font-semibold text-cyan-400 mb-4">Daily Details</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-navy-600/20">
                <th className="text-left px-4 py-2 text-gray-400">Date</th>
                <th className="text-right px-4 py-2 text-gray-400">Calls</th>
                <th className="text-right px-4 py-2 text-gray-400">Answered</th>
                <th className="text-right px-4 py-2 text-gray-400">Transferred</th>
                <th className="text-right px-4 py-2 text-gray-400">Ring</th>
                <th className="text-right px-4 py-2 text-gray-400">Wait</th>
                <th className="text-right px-4 py-2 text-gray-400">Talk</th>
                <th className="text-right px-4 py-2 text-gray-400">Answer %</th>
                <th className="text-right px-4 py-2 text-gray-400">Transfer %</th>
              </tr>
            </thead>
            <tbody>
              {historyData.daily_stats.map((stat) => (
                <tr key={stat.date} className="border-b border-navy-600/10 hover:bg-navy-800/20">
                  <td className="px-4 py-2 text-gray-400">
                    {new Date(stat.date).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}
                  </td>
                  <td className="px-4 py-2 text-right text-cyan-400 font-semibold">{stat.total_calls}</td>
                  <td className="px-4 py-2 text-right text-green-400">{stat.calls_answered}</td>
                  <td className="px-4 py-2 text-right text-blue-400">{stat.calls_transferred}</td>
                  <td className="px-4 py-2 text-right text-amber-400">{stat.avg_ring_time || '—'}s</td>
                  <td className="px-4 py-2 text-right text-blue-400">{stat.avg_wait_time || '—'}s</td>
                  <td className="px-4 py-2 text-right text-green-400">{stat.avg_talk_time || '—'}s</td>
                  <td className="px-4 py-2 text-right text-green-400">{stat.answer_rate.toFixed(1)}%</td>
                  <td className="px-4 py-2 text-right text-blue-400">{stat.transfer_rate.toFixed(1)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
