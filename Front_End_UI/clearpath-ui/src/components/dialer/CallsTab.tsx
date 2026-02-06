import { useMemo } from 'react'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts'
import type { RepSessionStatus } from '../../services/dialerAdminApi'

interface CallsTabProps {
  rep: RepSessionStatus
}

const CALL_STATUS_COLORS: Record<string, string> = {
  dialing: '#06b6d4',    // cyan
  ringing: '#3b82f6',    // blue
  answered: '#10b981',   // green
  transferred: '#22c55e', // green-600
  completed: '#059669',  // green-700
  failed: '#ef4444',     // red
  no_answer: '#fbbf24',  // yellow
}

export const CallsTab = ({ rep }: CallsTabProps) => {
  // Prepare call status breakdown data
  const callStatusData = useMemo(() => {
    if (!rep.call_status_breakdown) return []
    return Object.entries(rep.call_status_breakdown).map(([status, count]) => ({
      status: status
        .split('_')
        .map(word => word.charAt(0).toUpperCase() + word.slice(1))
        .join(' '),
      count,
      originalStatus: status,
    }))
  }, [rep.call_status_breakdown])

  // Prepare call duration stats
  const callDurationStats = useMemo(() => {
    if (!rep.call_duration_stats) {
      return {
        min: 0,
        avg: 0,
        max: 0,
      }
    }
    return rep.call_duration_stats
  }, [rep.call_duration_stats])

  // Format duration in seconds to MM:SS format
  const formatDuration = (seconds: number): string => {
    const mins = Math.floor(seconds / 60)
    const secs = seconds % 60
    return `${mins}m ${secs}s`
  }

  return (
    <div className="space-y-6">
      {/* Active Calls Summary */}
      <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
        <h3 className="text-lg font-semibold text-cyan-400 mb-4">Active Calls</h3>
        {rep.active_calls && rep.active_calls > 0 ? (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
              <p className="text-gray-500 text-sm mb-1">Current Calls</p>
              <p className="text-3xl font-bold text-cyan-400">{rep.active_calls}</p>
            </div>
            {rep.current_call && (
              <>
                <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
                  <p className="text-gray-500 text-sm mb-1">To Number</p>
                  <p className="text-lg font-mono text-blue-400">{rep.current_call.to_number || 'Unknown'}</p>
                </div>
                <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
                  <p className="text-gray-500 text-sm mb-1">Status</p>
                  <p className="text-lg font-semibold text-green-400">In Progress</p>
                </div>
              </>
            )}
          </div>
        ) : (
          <div className="text-center py-8">
            <p className="text-2xl font-semibold text-gray-400 mb-2">No Active Calls</p>
            <p className="text-gray-500">Rep is not currently on a call</p>
          </div>
        )}
      </div>

      {/* Call Status Breakdown Chart */}
      {callStatusData.length > 0 && (
        <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
          <h3 className="text-lg font-semibold text-cyan-400 mb-4">Call Status Distribution</h3>
          <ResponsiveContainer width="100%" height={250}>
            <BarChart data={callStatusData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
              <XAxis
                dataKey="status"
                tick={{ fontSize: 11 }}
                stroke="#9ca3af"
                angle={-15}
                textAnchor="end"
                height={80}
              />
              <YAxis stroke="#9ca3af" />
              <Tooltip
                contentStyle={{
                  backgroundColor: '#1f2937',
                  border: '1px solid #374151',
                  borderRadius: '8px',
                  color: '#e5e7eb',
                }}
              />
              <Bar dataKey="count" radius={[8, 8, 0, 0]}>
                {callStatusData.map(item => (
                  <Bar
                    key={item.originalStatus}
                    dataKey="count"
                    fill={CALL_STATUS_COLORS[item.originalStatus] || '#6b7280'}
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Call Duration Statistics */}
      <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
        <h3 className="text-lg font-semibold text-cyan-400 mb-4">Call Duration Statistics</h3>
        <div className="grid grid-cols-3 gap-4">
          <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
            <p className="text-gray-500 text-sm mb-2">Minimum</p>
            <p className="text-2xl font-bold text-blue-400">
              {callDurationStats.min > 0 ? formatDuration(callDurationStats.min) : '—'}
            </p>
          </div>
          <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
            <p className="text-gray-500 text-sm mb-2">Average</p>
            <p className="text-2xl font-bold text-cyan-400">
              {callDurationStats.avg > 0 ? formatDuration(callDurationStats.avg) : '—'}
            </p>
          </div>
          <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
            <p className="text-gray-500 text-sm mb-2">Maximum</p>
            <p className="text-2xl font-bold text-green-400">
              {callDurationStats.max > 0 ? formatDuration(callDurationStats.max) : '—'}
            </p>
          </div>
        </div>
      </div>

      {/* Call Outcome Summary */}
      {rep.stats_today && (
        <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
          <h3 className="text-lg font-semibold text-cyan-400 mb-4">Today's Call Summary</h3>
          <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
            <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
              <p className="text-gray-500 text-sm mb-1">Completed</p>
              <p className="text-2xl font-bold text-green-400">{rep.stats_today.completed || 0}</p>
            </div>
            <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
              <p className="text-gray-500 text-sm mb-1">Transferred</p>
              <p className="text-2xl font-bold text-blue-400">{rep.stats_today.transferred || 0}</p>
            </div>
            <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
              <p className="text-gray-500 text-sm mb-1">No Answers</p>
              <p className="text-2xl font-bold text-yellow-400">{rep.stats_today.no_answers || 0}</p>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
