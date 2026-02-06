import { useMemo } from 'react'
import {
  BarChart,
  Bar,
  PieChart,
  Pie,
  Cell,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from 'recharts'
import type { RepSessionStatus } from '../../services/dialerAdminApi'

interface LeadsTabProps {
  rep: RepSessionStatus
}

const LEAD_STATUS_COLORS: Record<string, string> = {
  new: '#3b82f6',      // blue
  queued: '#22d3ee',   // cyan
  calling: '#fbbf24',  // yellow
  contacted: '#10b981', // green
}

const OUTCOME_COLORS: Record<string, string> = {
  claimed: '#10b981',    // green
  kept_in_dialer: '#3b82f6', // blue
  auto_dnc: '#ef4444',   // red
  no_answer: '#fbbf24',  // yellow
  voicemail: '#8b5cf6',  // purple
  busy: '#f59e0b',       // amber
}

export const LeadsTab = ({ rep }: LeadsTabProps) => {
  // Prepare lead status breakdown data for BarChart
  const leadStatusData = useMemo(() => {
    if (!rep.lead_status_breakdown) return []
    return Object.entries(rep.lead_status_breakdown).map(([status, count]) => ({
      status: status.charAt(0).toUpperCase() + status.slice(1),
      count,
      originalStatus: status,
    }))
  }, [rep.lead_status_breakdown])

  // Prepare lead outcome breakdown data for PieChart
  const outcomeData = useMemo(() => {
    if (!rep.lead_outcome_breakdown) return []
    return Object.entries(rep.lead_outcome_breakdown).map(([outcome, count]) => ({
      name: outcome
        .split('_')
        .map(word => word.charAt(0).toUpperCase() + word.slice(1))
        .join(' '),
      value: count,
      originalOutcome: outcome,
    }))
  }, [rep.lead_outcome_breakdown])

  // Calculate total leads in queue
  const totalLeadsInQueue = useMemo(() => {
    return rep.queue_depth || 0
  }, [rep.queue_depth])

  // Get status breakdown cards
  const statusCards = useMemo(() => {
    return leadStatusData.slice(0, 4).map(item => ({
      label: item.status,
      value: item.count,
      color: LEAD_STATUS_COLORS[item.originalStatus] || '#6b7280',
    }))
  }, [leadStatusData])

  return (
    <div className="space-y-6">
      {/* Queue Summary */}
      <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
        <h3 className="text-lg font-semibold text-cyan-400 mb-4">Queue Overview</h3>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          {statusCards.map(card => (
            <div key={card.label} className="bg-navy-800/30 rounded p-4 border border-navy-600/20">
              <p className="text-gray-500 text-sm mb-1">{card.label}</p>
              <p
                className="text-2xl font-bold"
                style={{ color: card.color }}
              >
                {card.value}
              </p>
            </div>
          ))}
        </div>
      </div>

      {/* Lead Status Distribution Chart */}
      <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
        <h3 className="text-lg font-semibold text-cyan-400 mb-4">Lead Status Distribution</h3>
        {leadStatusData.length > 0 ? (
          <ResponsiveContainer width="100%" height={250}>
            <BarChart data={leadStatusData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
              <XAxis
                dataKey="status"
                tick={{ fontSize: 12 }}
                stroke="#9ca3af"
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
              <Bar dataKey="count" fill="#22d3ee" radius={[8, 8, 0, 0]}>
                {leadStatusData.map(item => (
                  <Cell
                    key={item.originalStatus}
                    fill={LEAD_STATUS_COLORS[item.originalStatus] || '#6b7280'}
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        ) : (
          <p className="text-gray-500 text-center py-8">No lead status data available</p>
        )}
      </div>

      {/* Lead Outcome Breakdown */}
      <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
        <h3 className="text-lg font-semibold text-cyan-400 mb-4">Lead Outcome Distribution</h3>
        {outcomeData.length > 0 ? (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <ResponsiveContainer width="100%" height={250}>
              <PieChart>
                <Pie
                  data={outcomeData}
                  dataKey="value"
                  nameKey="name"
                  cx="50%"
                  cy="50%"
                  outerRadius={80}
                  label={{ fontSize: 12, fill: '#e5e7eb' }}
                >
                  {outcomeData.map(item => (
                    <Cell
                      key={item.originalOutcome}
                      fill={OUTCOME_COLORS[item.originalOutcome] || '#6b7280'}
                    />
                  ))}
                </Pie>
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#1f2937',
                    border: '1px solid #374151',
                    borderRadius: '8px',
                    color: '#e5e7eb',
                  }}
                />
              </PieChart>
            </ResponsiveContainer>

            {/* Legend */}
            <div className="flex flex-col justify-center">
              <div className="space-y-2">
                {outcomeData.map(item => (
                  <div key={item.originalOutcome} className="flex items-center gap-2">
                    <div
                      className="w-3 h-3 rounded"
                      style={{ backgroundColor: OUTCOME_COLORS[item.originalOutcome] || '#6b7280' }}
                    />
                    <span className="text-sm text-gray-300">{item.name}</span>
                    <span className="text-sm text-gray-500 ml-auto">{item.value}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        ) : (
          <p className="text-gray-500 text-center py-8">No outcome data available</p>
        )}
      </div>

      {/* Queue Depth Summary */}
      <div className="bg-navy-700/30 rounded-lg p-6 border border-navy-600/20">
        <p className="text-gray-500 text-sm mb-2">Total Leads in Queue</p>
        <p className="text-4xl font-bold text-cyan-400">{totalLeadsInQueue}</p>
        <p className="text-xs text-gray-500 mt-2">
          {totalLeadsInQueue === 0
            ? 'No leads waiting'
            : `${totalLeadsInQueue} lead${totalLeadsInQueue === 1 ? '' : 's'} ready to dial`}
        </p>
      </div>
    </div>
  )
}
