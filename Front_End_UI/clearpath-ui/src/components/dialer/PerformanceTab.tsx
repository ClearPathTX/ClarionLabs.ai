import { useMemo } from 'react'
import { Clock, BarChart3, TrendingUp, CheckCircle } from 'lucide-react'
import type { RepSessionStatus } from '../../services/dialerAdminApi'

interface PerformanceTabProps {
  rep: RepSessionStatus
}

const PerformanceGauge = ({
  label,
  value,
  max = 100,
  unit = '%',
}: {
  label: string
  value: number | undefined
  max?: number
  unit?: string
}) => {
  const percentage = value ? Math.min((value / max) * 100, 100) : 0
  let color = '#ef4444' // red
  if (percentage >= 75) color = '#10b981' // green
  else if (percentage >= 50) color = '#fbbf24' // yellow
  else if (percentage >= 25) color = '#f59e0b' // amber

  return (
    <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
      <p className="text-gray-500 text-sm mb-3">{label}</p>
      <div className="flex items-end gap-4">
        <div className="flex-1">
          <div className="w-full bg-navy-900/50 rounded-full h-3 border border-navy-600/20 overflow-hidden">
            <div
              className="h-full rounded-full transition-all duration-300"
              style={{
                width: `${percentage}%`,
                backgroundColor: color,
              }}
            />
          </div>
        </div>
        <div className="text-right min-w-[60px]">
          <p className="text-2xl font-bold" style={{ color }}>
            {value !== undefined ? value.toFixed(1) : '—'}
          </p>
          <p className="text-xs text-gray-500">{unit}</p>
        </div>
      </div>
    </div>
  )
}

export const PerformanceTab = ({ rep }: PerformanceTabProps) => {
  // Calculate calls per hour
  const callsPerHour = useMemo(() => {
    if (!rep.started_at) return 0
    const now = new Date()
    const startedAt = new Date(rep.started_at)
    const sessionDurationMinutes = (now.getTime() - startedAt.getTime()) / 60000
    const sessionDurationHours = sessionDurationMinutes / 60

    if (sessionDurationHours === 0) return 0

    const totalCalls = (rep.stats_today?.completed || 0) +
      (rep.stats_today?.transferred || 0) +
      (rep.stats_today?.no_answers || 0)

    return Math.round((totalCalls / sessionDurationHours) * 10) / 10
  }, [rep.started_at, rep.stats_today])

  // Calculate answer rate percentage
  const answerRatePercentage = useMemo(() => {
    if (rep.answer_rate !== undefined) {
      return Math.round(rep.answer_rate * 10) / 10
    }
    return 0
  }, [rep.answer_rate])

  // Calculate transfer success rate percentage
  const transferRatePercentage = useMemo(() => {
    if (rep.transfer_success_rate !== undefined) {
      return Math.round(rep.transfer_success_rate * 10) / 10
    }
    return 0
  }, [rep.transfer_success_rate])

  // Calculate completion rate from stats
  const completionRate = useMemo(() => {
    const completed = rep.stats_today?.completed || 0
    const transferred = rep.stats_today?.transferred || 0
    const totalCalls = completed + transferred + (rep.stats_today?.no_answers || 0)

    if (totalCalls === 0) return 0
    return Math.round(((completed + transferred) / totalCalls) * 100 * 10) / 10
  }, [rep.stats_today])

  return (
    <div className="space-y-6">
      {/* Key Performance Indicators */}
      <div className="space-y-4">
        <h3 className="text-lg font-semibold text-cyan-400 mb-4">Key Performance Indicators</h3>

        <PerformanceGauge
          label="Answer Rate"
          value={answerRatePercentage}
          max={100}
          unit="%"
        />

        <PerformanceGauge
          label="Transfer Success Rate"
          value={transferRatePercentage}
          max={100}
          unit="%"
        />

        <PerformanceGauge
          label="Completion Rate"
          value={completionRate}
          max={100}
          unit="%"
        />
      </div>

      {/* Call Volume Metrics */}
      <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
        <h3 className="text-lg font-semibold text-cyan-400 mb-4">Call Volume Metrics</h3>
        <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
          <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
            <p className="text-gray-500 text-sm mb-2">Calls Per Hour</p>
            <p className="text-2xl font-bold text-blue-400">{callsPerHour}</p>
          </div>

          <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
            <p className="text-gray-500 text-sm mb-2">Total Today</p>
            <p className="text-2xl font-bold text-cyan-400">
              {(rep.stats_today?.completed || 0) +
                (rep.stats_today?.transferred || 0) +
                (rep.stats_today?.no_answers || 0)}
            </p>
          </div>

          <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
            <p className="text-gray-500 text-sm mb-2">Unique Leads Called</p>
            <p className="text-2xl font-bold text-green-400">—</p>
            <p className="text-xs text-gray-500 mt-1">Historical data available after Phase 1</p>
          </div>
        </div>
      </div>

      {/* Call Timing Breakdown */}
      {rep.call_duration_stats && (
        <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
          <h3 className="text-lg font-semibold text-cyan-400 mb-4">Call Duration Statistics</h3>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
              <p className="text-gray-500 text-sm mb-2 flex items-center gap-1.5"><Clock className="w-3.5 h-3.5" /> Average Duration</p>
              <p className="text-2xl font-bold text-amber-400">
                {rep.call_duration_stats.avg ? `${rep.call_duration_stats.avg.toFixed(1)}s` : '—'}
              </p>
              <p className="text-xs text-gray-500 mt-1">Average call length</p>
            </div>

            <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
              <p className="text-gray-500 text-sm mb-2 flex items-center gap-1.5"><BarChart3 className="w-3.5 h-3.5" /> Minimum Duration</p>
              <p className="text-2xl font-bold text-blue-400">
                {rep.call_duration_stats.min ? `${rep.call_duration_stats.min.toFixed(1)}s` : '—'}
              </p>
              <p className="text-xs text-gray-500 mt-1">Shortest call</p>
            </div>

            <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
              <p className="text-gray-500 text-sm mb-2 flex items-center gap-1.5"><TrendingUp className="w-3.5 h-3.5" /> Maximum Duration</p>
              <p className="text-2xl font-bold text-green-400">
                {rep.call_duration_stats.max ? `${rep.call_duration_stats.max.toFixed(1)}s` : '—'}
              </p>
              <p className="text-xs text-gray-500 mt-1">Longest call</p>
            </div>
          </div>
        </div>
      )}

      {/* Session Performance */}
      <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
        <h3 className="text-lg font-semibold text-cyan-400 mb-4">Session Performance</h3>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
            <p className="text-gray-500 text-sm mb-2">Dialer Status</p>
            <p className="text-xl font-semibold">
              {rep.dialer_status === 'running' && (
                <span className="text-green-400 flex items-center gap-1.5"><CheckCircle className="w-4 h-4" /> Active</span>
              )}
              {rep.dialer_status === 'paused' && (
                <span className="text-yellow-400">Paused</span>
              )}
              {rep.dialer_status === 'stopped' && (
                <span className="text-gray-400">Stopped</span>
              )}
            </p>
          </div>

          <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
            <p className="text-gray-500 text-sm mb-2">Availability</p>
            <p className="text-xl font-semibold">
              {rep.is_available ? (
                <span className="text-green-400">✓ Available</span>
              ) : (
                <span className="text-red-400">✗ Unavailable</span>
              )}
            </p>
          </div>

          <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
            <p className="text-gray-500 text-sm mb-2">Login Status</p>
            <p className="text-xl font-semibold">
              {rep.is_logged_in ? (
                <span className="text-green-400">✓ Logged In</span>
              ) : (
                <span className="text-gray-400">✗ Logged Out</span>
              )}
            </p>
          </div>

          <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
            <p className="text-gray-500 text-sm mb-2">Age Group Focus</p>
            <p className="text-xl font-semibold text-cyan-400">
              {rep.selected_age_group
                ? rep.selected_age_group
                  .split('_')
                  .map(word => word.charAt(0).toUpperCase() + word.slice(1))
                  .join(' ')
                : 'All'}
            </p>
          </div>
        </div>
      </div>

      {/* Performance Notes */}
      <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
        <p className="text-gray-500 text-sm mb-3">Historical Performance Data</p>
        <div className="bg-navy-800/30 rounded p-4 border border-navy-600/20 border-dashed">
          <p className="text-gray-400 text-sm">
            Historical trends and detailed performance analytics will be available after Phase 1 database implementation.
            This includes daily aggregates, weekly trends, and performance comparisons.
          </p>
        </div>
      </div>
    </div>
  )
}
