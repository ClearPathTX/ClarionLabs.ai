import { useState, useEffect, useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  ArrowLeft,
  Phone,
  PhoneCall,
  CheckCircle,
  XCircle,
  Activity,
  Clock,
  RefreshCw,
} from 'lucide-react'
import { PieChart, Pie, Cell, BarChart, Bar, XAxis, YAxis, ResponsiveContainer, Tooltip } from 'recharts'
import { getAllRepsStatus } from '../services/dialerAdminApi'
import type { AdminDashboardResponse, RepSessionStatus } from '../services/dialerAdminApi'
import { RepDetailModal } from '../components/dialer/RepDetailModal'

type SortField = 'rep_name' | 'dialer_status' | 'is_available' | 'active_calls' | 'completed_today' | 'transferred_today' | 'no_answers_today' | 'success_rate' | 'session_duration' | 'calls_per_hour' | 'login_status' | 'dialer_active' | 'last_call_at' | 'idle_time' | 'selected_age_group' | 'transfer_phone' | 'stats_reset_at' | 'created_at' | 'updated_at'
type SortOrder = 'asc' | 'desc'

export const RepMonitor = () => {
  const navigate = useNavigate()
  const [data, setData] = useState<AdminDashboardResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [autoRefresh, setAutoRefresh] = useState(true)
  const [lastUpdated, setLastUpdated] = useState<Date>(new Date())
  const [sortField, setSortField] = useState<SortField>('rep_name')
  const [sortOrder, setSortOrder] = useState<SortOrder>('asc')
  const [expandedRepId, setExpandedRepId] = useState<number | null>(null)
  const [modalRepId, setModalRepId] = useState<number | null>(null)

  // Fetch rep stats
  const fetchData = async () => {
    try {
      const response = await getAllRepsStatus()
      setData(response)
      setLastUpdated(new Date())
      setError(null)
    } catch (err) {
      console.error('Failed to load rep stats:', err)
      setError('Failed to load rep stats. Please check your connection.')
    } finally {
      setLoading(false)
    }
  }

  // Initial fetch and polling setup
  useEffect(() => {
    fetchData()

    if (autoRefresh) {
      const interval = setInterval(fetchData, 3000)
      return () => clearInterval(interval)
    }
  }, [autoRefresh])

  // Extract stats from either top-level fields or stats_today dict
  const getRepStats = (rep: RepSessionStatus) => {
    const completed = rep.completed_today ?? rep.stats_today?.completed ?? 0
    const transferred = rep.transferred_today ?? rep.stats_today?.transferred ?? 0
    const noAnswers = rep.no_answers_today ?? rep.stats_today?.no_answers ?? 0
    return { completed, transferred, noAnswers }
  }

  // Calculate success rate for a rep
  const getSuccessRate = (rep: RepSessionStatus): number => {
    const { completed, transferred } = getRepStats(rep)
    // Guard against division by zero and invalid data
    if (completed === 0 || transferred === 0) return 0
    if (transferred > completed) return 0 // Invalid: transferred can't exceed completed
    return Math.round((transferred / completed) * 100)
  }

  // Calculate session duration in minutes
  // Note: Shows total elapsed time, does not subtract paused periods
  const getSessionDuration = (rep: RepSessionStatus): string => {
    if (!rep.started_at) return 'N/A'
    try {
      const startTime = new Date(rep.started_at)
      const now = new Date()
      const durationMs = now.getTime() - startTime.getTime()

      // Guard against negative durations (clock skew)
      if (durationMs < 0) return 'N/A'

      const durationMinutes = Math.floor(durationMs / 60000)
      const hours = Math.floor(durationMinutes / 60)
      const minutes = durationMinutes % 60
      if (hours > 0) return `${hours}h ${minutes}m`
      return `${minutes}m`
    } catch {
      return 'N/A'
    }
  }

  // Calculate calls per hour
  const getCallsPerHour = (rep: RepSessionStatus): number => {
    if (!rep.started_at) return 0
    const startTime = new Date(rep.started_at)
    const now = new Date()
    const durationMs = now.getTime() - startTime.getTime()
    const durationHours = durationMs / (1000 * 60 * 60)

    // Require at least 1 minute to avoid inflated numbers on new sessions
    if (durationHours < 1/60) return 0

    const { completed } = getRepStats(rep)
    if (completed === 0) return 0

    return Math.round((completed / durationHours) * 10) / 10 // Round to 1 decimal
  }

  // Get login status display
  const getLoginStatus = (rep: RepSessionStatus): string => {
    return rep.is_logged_in ? 'Logged In' : 'Logged Out'
  }

  // Get idle time (time since last call)
  const getIdleTime = (rep: RepSessionStatus): string => {
    if (!rep.last_call_at) return 'Never'
    try {
      const lastCall = new Date(rep.last_call_at)
      const now = new Date()
      const idleMs = now.getTime() - lastCall.getTime()

      // Guard against negative idle time (clock skew)
      if (idleMs < 0) return 'N/A'

      const idleMinutes = Math.floor(idleMs / 60000)
      const hours = Math.floor(idleMinutes / 60)
      const minutes = idleMinutes % 60
      if (hours > 0) return `${hours}h ${minutes}m ago`
      return `${minutes}m ago`
    } catch {
      return 'N/A'
    }
  }

  // Format timestamp for display
  const formatTimestamp = (timestamp?: string): string => {
    if (!timestamp) return 'N/A'
    try {
      const date = new Date(timestamp)
      return date.toLocaleTimeString()
    } catch {
      return 'Invalid'
    }
  }

  // Format date for display
  const formatDate = (timestamp?: string): string => {
    if (!timestamp) return 'N/A'
    try {
      const date = new Date(timestamp)
      return date.toLocaleDateString()
    } catch {
      return 'Invalid'
    }
  }

  // Get age group display
  const getAgeGroupDisplay = (ageGroup?: string): string => {
    if (!ageGroup) return 'N/A'
    const labelMap: Record<string, string> = {
      'new': 'New Leads',
      'recent': 'Recent Leads',
      'older': 'Older Leads',
      'stale': 'Stale Leads',
      'all': 'All Leads'
    }
    return labelMap[ageGroup] || ageGroup
  }

  // Check if rep is currently active (dialer is running)
  const isRepActive = (rep: RepSessionStatus): boolean => {
    return rep.dialer_status === 'running'
  }

  // Check if rep's session is stale (running but no calls for 30+ minutes)
  const isRepStale = (rep: RepSessionStatus): boolean => {
    if (!isRepActive(rep)) return false

    const now = new Date()

    if (!rep.last_call_at) {
      // No calls yet - only stale if session started 5+ minutes ago
      if (rep.started_at) {
        const started = new Date(rep.started_at)
        const minutesSinceStart = (now.getTime() - started.getTime()) / (1000 * 60)
        return minutesSinceStart >= 5
      }
      return false // No start time info, don't flag
    }

    const lastCall = new Date(rep.last_call_at)
    const minutesSinceLastCall = (now.getTime() - lastCall.getTime()) / (1000 * 60)

    return minutesSinceLastCall >= 30 // Stale if no calls for 30+ minutes
  }

  // Get activity status label
  const getActivityStatus = (rep: RepSessionStatus): string => {
    if (isRepActive(rep)) {
      return isRepStale(rep) ? 'Active (Stale)' : 'Active'
    }
    return rep.dialer_status === 'paused' ? 'Paused' : 'Inactive'
  }

  // Format duration in seconds to readable string
  const formatDuration = (seconds?: number): string => {
    if (!seconds) return '0s'
    const mins = Math.floor(seconds / 60)
    const secs = seconds % 60
    if (mins > 0) return `${mins}m ${secs}s`
    return `${secs}s`
  }

  // Get expanded rep details
  const getExpandedRep = (): RepSessionStatus | undefined => {
    if (!expandedRepId || !data) return undefined
    return data.reps.find(r => r.rep_id === expandedRepId)
  }

  // Calculate average success rate
  const avgSuccessRate = useMemo(() => {
    if (!data || data.reps.length === 0) return 0
    const totalTransferred = data.reps.reduce((sum, rep) => {
      const stats = getRepStats(rep)
      return sum + stats.transferred
    }, 0)
    const totalCompleted = data.reps.reduce((sum, rep) => {
      const stats = getRepStats(rep)
      return sum + stats.completed
    }, 0)
    // Guard against division by zero and invalid data
    if (totalCompleted === 0 || totalTransferred === 0) return 0
    if (totalTransferred > totalCompleted) return 0 // Invalid state
    return Math.round((totalTransferred / totalCompleted) * 100)
  }, [data])

  // Sort reps based on selected field and order
  const sortedReps = useMemo(() => {
    if (!data) return []

    const reps = [...data.reps]
    reps.sort((a, b) => {
      let aVal: string | number
      let bVal: string | number

      if (sortField === 'success_rate') {
        aVal = getSuccessRate(a)
        bVal = getSuccessRate(b)
      } else if (sortField === 'rep_name') {
        aVal = a.rep_name || ''
        bVal = b.rep_name || ''
      } else if (sortField === 'completed_today') {
        aVal = getRepStats(a).completed
        bVal = getRepStats(b).completed
      } else if (sortField === 'transferred_today') {
        aVal = getRepStats(a).transferred
        bVal = getRepStats(b).transferred
      } else if (sortField === 'no_answers_today') {
        aVal = getRepStats(a).noAnswers
        bVal = getRepStats(b).noAnswers
      } else if (sortField === 'session_duration') {
        const aDur = a.started_at ? new Date(a.started_at).getTime() : 0
        const bDur = b.started_at ? new Date(b.started_at).getTime() : 0
        aVal = aDur
        bVal = bDur
      } else if (sortField === 'calls_per_hour') {
        aVal = getCallsPerHour(a)
        bVal = getCallsPerHour(b)
      } else if (sortField === 'login_status') {
        aVal = getLoginStatus(a)
        bVal = getLoginStatus(b)
      } else if (sortField === 'dialer_active') {
        aVal = a.dialer_active ? 1 : 0
        bVal = b.dialer_active ? 1 : 0
      } else if (sortField === 'idle_time') {
        const aIdle = a.last_call_at ? new Date(a.last_call_at).getTime() : 0
        const bIdle = b.last_call_at ? new Date(b.last_call_at).getTime() : 0
        aVal = aIdle
        bVal = bIdle
      } else if (sortField === 'last_call_at') {
        aVal = a.last_call_at ? new Date(a.last_call_at).getTime() : 0
        bVal = b.last_call_at ? new Date(b.last_call_at).getTime() : 0
      } else if (sortField === 'stats_reset_at') {
        aVal = a.stats_reset_at ? new Date(a.stats_reset_at).getTime() : 0
        bVal = b.stats_reset_at ? new Date(b.stats_reset_at).getTime() : 0
      } else if (sortField === 'created_at') {
        aVal = a.created_at ? new Date(a.created_at).getTime() : 0
        bVal = b.created_at ? new Date(b.created_at).getTime() : 0
      } else if (sortField === 'updated_at') {
        aVal = a.updated_at ? new Date(a.updated_at).getTime() : 0
        bVal = b.updated_at ? new Date(b.updated_at).getTime() : 0
      } else if (sortField === 'selected_age_group') {
        aVal = a.selected_age_group || ''
        bVal = b.selected_age_group || ''
      } else if (sortField === 'transfer_phone') {
        aVal = a.transfer_phone || ''
        bVal = b.transfer_phone || ''
      } else {
        aVal = a[sortField as keyof RepSessionStatus] as string | number
        bVal = b[sortField as keyof RepSessionStatus] as string | number
      }

      if (typeof aVal === 'string') {
        return sortOrder === 'asc'
          ? aVal.localeCompare(bVal as string)
          : (bVal as string).localeCompare(aVal)
      }

      return sortOrder === 'asc' ? (aVal as number) - (bVal as number) : (bVal as number) - (aVal as number)
    })

    return reps
  }, [data, sortField, sortOrder])

  // Count reps with active sessions
  const repsOnline = useMemo(() => {
    return data?.reps.filter(r => r.dialer_status !== 'stopped').length || 0
  }, [data])

  // Calculate total completed today from reps
  const totalCompletedToday = useMemo(() => {
    if (!data) return 0
    return data.reps.reduce((sum, rep) => sum + getRepStats(rep).completed, 0)
  }, [data])

  // Calculate total active calls (from API or sum from reps)
  const totalActiveCalls = useMemo(() => {
    return data?.total_active_calls ?? data?.reps.reduce((sum, rep) => sum + rep.active_calls, 0) ?? 0
  }, [data])

  // Calculate total queue depth
  const totalQueueDepth = useMemo(() => {
    if (!data) return 0
    return data.reps.reduce((sum, rep) => sum + (rep.queue_depth || 0), 0)
  }, [data])

  // Calculate average answer rate
  const avgAnswerRate = useMemo(() => {
    if (!data || data.reps.length === 0) return 0
    const sum = data.reps.reduce((s, r) => s + (r.answer_rate || 0), 0)
    return Math.round(sum / data.reps.length)
  }, [data])

  // Calculate average call duration
  const avgCallDuration = useMemo(() => {
    if (!data || data.reps.length === 0) return 0
    const durations = data.reps
      .filter(r => r.call_duration_stats?.avg)
      .map(r => r.call_duration_stats!.avg)
    if (durations.length === 0) return 0
    return Math.round(durations.reduce((a, b) => a + b, 0) / durations.length)
  }, [data])

  // Calculate reps actively dialing
  const repsDialing = useMemo(() => {
    return data?.reps.filter(r => r.dialer_status === 'running').length || 0
  }, [data])

  // Handle column header click to sort
  const handleSort = (field: SortField) => {
    if (sortField === field) {
      setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc')
    } else {
      setSortField(field)
      setSortOrder('asc')
    }
  }

  // Status badge component
  const StatusBadge = ({ status }: { status: string }) => {
    const styleMap = {
      running: {
        bg: 'bg-green-500/20',
        text: 'text-green-400',
        border: 'border-green-500/50',
        pulse: true,
      },
      paused: {
        bg: 'bg-yellow-500/20',
        text: 'text-yellow-400',
        border: 'border-yellow-500/50',
        pulse: false,
      },
      stopped: {
        bg: 'bg-gray-500/20',
        text: 'text-gray-400',
        border: 'border-gray-500/50',
        pulse: false,
      },
    }

    const style = styleMap[status as keyof typeof styleMap] || styleMap.stopped

    return (
      <span className={`inline-flex items-center px-3 py-1 rounded-full border text-xs font-medium ${style.bg} ${style.text} ${style.border}`}>
        {style.pulse && <span className="animate-pulse mr-2 text-lg">●</span>}
        {status.charAt(0).toUpperCase() + status.slice(1)}
      </span>
    )
  }

  // Availability badge
  const AvailabilityBadge = ({ available }: { available: boolean }) => {
    return available ? (
      <span className="inline-flex items-center px-3 py-1 rounded-full border text-xs font-medium bg-green-500/20 text-green-400 border-green-500/50">
        <CheckCircle className="w-4 h-4 mr-1" />
        Available
      </span>
    ) : (
      <span className="inline-flex items-center px-3 py-1 rounded-full border text-xs font-medium bg-gray-500/20 text-gray-400 border-gray-500/50">
        <XCircle className="w-4 h-4 mr-1" />
        Busy
      </span>
    )
  }

  // Sort indicator icon
  const SortIndicator = ({ field }: { field: SortField }) => {
    if (sortField !== field) return <span className="text-gray-600">⇅</span>
    return sortOrder === 'asc' ? <span className="text-cyan-400">▲</span> : <span className="text-cyan-400">▼</span>
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-900 via-navy-800 to-black text-white">
      {/* Header */}
      <div className="border-b border-navy-600/30">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-3">
              <button
                onClick={() => navigate('/home')}
                className="p-2 hover:bg-navy-700/50 rounded-lg transition-colors"
                title="Back to Command Center"
              >
                <ArrowLeft className="w-5 h-5" />
              </button>
              <h1 className="text-3xl font-bold text-white">Rep Monitor</h1>
            </div>

            <div className="flex items-center gap-4">
              {/* Last Updated */}
              <div className="flex items-center gap-2 text-sm text-gray-400">
                <Clock className="w-4 h-4" />
                <span>Updated: {lastUpdated.toLocaleTimeString()}</span>
              </div>

              {/* Auto-refresh Toggle */}
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={autoRefresh}
                  onChange={(e) => setAutoRefresh(e.target.checked)}
                  className="w-4 h-4 rounded border-gray-600 bg-navy-700"
                />
                <span className="text-sm text-gray-300">Auto-refresh</span>
              </label>

              {/* Manual Refresh Button */}
              <button
                onClick={fetchData}
                disabled={loading}
                className="p-2 hover:bg-navy-700/50 rounded-lg transition-colors disabled:opacity-50"
                title="Refresh data"
              >
                <RefreshCw className={`w-5 h-5 ${loading ? 'animate-spin' : ''}`} />
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Error Message */}
      {error && (
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-4">
          <div className="bg-red-500/20 border border-red-500/50 text-red-200 px-4 py-3 rounded-lg">
            {error}
          </div>
        </div>
      )}

      {/* Summary Cards */}
      {!loading && data && (
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mb-8">
            {/* Total Reps Online */}
            <div className="bg-navy-800/50 border border-navy-600/30 rounded-lg p-6 hover:border-cyan-500/50 transition-colors">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-gray-400 text-sm">Reps Online</p>
                  <p className="text-3xl font-bold text-cyan-400 mt-2">{repsOnline}</p>
                </div>
                <Phone className="w-12 h-12 text-cyan-500/20" />
              </div>
            </div>

            {/* Total Active Calls */}
            <div className="bg-navy-800/50 border border-navy-600/30 rounded-lg p-6 hover:border-green-500/50 transition-colors">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-gray-400 text-sm">Active Calls</p>
                  <p className="text-3xl font-bold text-green-400 mt-2">{totalActiveCalls}</p>
                </div>
                <PhoneCall className="w-12 h-12 text-green-500/20" />
              </div>
            </div>

            {/* Total Completed Today */}
            <div className="bg-navy-800/50 border border-navy-600/30 rounded-lg p-6 hover:border-blue-500/50 transition-colors">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-gray-400 text-sm">Completed Today</p>
                  <p className="text-3xl font-bold text-blue-400 mt-2">{totalCompletedToday}</p>
                </div>
                <Activity className="w-12 h-12 text-blue-500/20" />
              </div>
            </div>

            {/* Average Success Rate */}
            <div className="bg-navy-800/50 border border-navy-600/30 rounded-lg p-6 hover:border-yellow-500/50 transition-colors">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-gray-400 text-sm">Avg Success Rate</p>
                  <p className="text-3xl font-bold text-yellow-400 mt-2">{avgSuccessRate}%</p>
                </div>
                <CheckCircle className="w-12 h-12 text-yellow-500/20" />
              </div>
            </div>

            {/* Total Queue Depth */}
            <div className="bg-navy-800/50 border border-navy-600/30 rounded-lg p-6 hover:border-purple-500/50 transition-colors">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-gray-400 text-sm">Total Queue Depth</p>
                  <p className="text-3xl font-bold text-purple-400 mt-2">{totalQueueDepth}</p>
                </div>
                <Activity className="w-12 h-12 text-purple-500/20" />
              </div>
            </div>

            {/* Average Answer Rate */}
            <div className="bg-navy-800/50 border border-navy-600/30 rounded-lg p-6 hover:border-green-500/50 transition-colors">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-gray-400 text-sm">Avg Answer Rate</p>
                  <p className="text-3xl font-bold text-green-400 mt-2">{avgAnswerRate}%</p>
                </div>
                <Phone className="w-12 h-12 text-green-500/20" />
              </div>
            </div>

            {/* Average Call Duration */}
            <div className="bg-navy-800/50 border border-navy-600/30 rounded-lg p-6 hover:border-blue-500/50 transition-colors">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-gray-400 text-sm">Avg Call Duration</p>
                  <p className="text-3xl font-bold text-blue-400 mt-2">{formatDuration(avgCallDuration)}</p>
                </div>
                <PhoneCall className="w-12 h-12 text-blue-500/20" />
              </div>
            </div>

            {/* Reps Dialing */}
            <div className="bg-navy-800/50 border border-navy-600/30 rounded-lg p-6 hover:border-cyan-500/50 transition-colors">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-gray-400 text-sm">Reps Dialing</p>
                  <p className="text-3xl font-bold text-cyan-400 mt-2">{repsDialing}</p>
                </div>
                <Phone className="w-12 h-12 text-cyan-500/20" />
              </div>
            </div>
          </div>

          {/* Expanded Rep Details Section */}
          {expandedRepId && getExpandedRep() && (
            <div className="mb-8 bg-navy-800/50 border border-navy-600/30 rounded-lg p-6">
              <div className="flex justify-between items-center mb-4">
                <h2 className="text-xl font-bold text-cyan-400">{getExpandedRep()?.rep_name} - Detailed View</h2>
                <button
                  onClick={() => setExpandedRepId(null)}
                  className="text-gray-400 hover:text-white text-2xl leading-none"
                >
                  ✕
                </button>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
                {/* Rep Profile */}
                <div className="bg-navy-700/30 rounded p-4 border border-navy-600/20">
                  <p className="text-gray-400 text-sm font-semibold mb-3">Rep Profile</p>
                  <div className="space-y-2 text-sm">
                    {getExpandedRep()?.email && (
                      <div><span className="text-gray-500">Email:</span> <span className="text-blue-400">{getExpandedRep()?.email}</span></div>
                    )}
                    {getExpandedRep()?.facilities && getExpandedRep()!.facilities!.length > 0 && (
                      <div><span className="text-gray-500">Facilities:</span> <span className="text-blue-400">{getExpandedRep()?.facilities?.join(', ')}</span></div>
                    )}
                    {getExpandedRep()?.last_login && (
                      <div><span className="text-gray-500">Last Login:</span> <span className="text-blue-400">{new Date(getExpandedRep()!.last_login!).toLocaleString()}</span></div>
                    )}
                  </div>
                </div>

                {/* Lead Queue */}
                <div className="bg-navy-700/30 rounded p-4 border border-navy-600/20">
                  <p className="text-gray-400 text-sm font-semibold mb-3">Lead Queue Breakdown</p>
                  {Object.keys(getExpandedRep()?.lead_status_breakdown || {}).length === 0 ? (
                    <p className="text-gray-500 text-sm">No leads</p>
                  ) : (
                    <>
                      <ResponsiveContainer width="100%" height={150}>
                        <PieChart>
                          <Pie
                            data={Object.entries(getExpandedRep()?.lead_status_breakdown || {}).map(([name, value]) => ({
                              name,
                              value,
                            }))}
                            dataKey="value"
                            nameKey="name"
                            cx="50%"
                            cy="50%"
                            outerRadius={50}
                            label={({ name, value }) => `${name}: ${value}`}
                          >
                            {Object.entries(getExpandedRep()?.lead_status_breakdown || {}).map(([name]) => (
                              <Cell
                                key={`cell-${name}`}
                                fill={
                                  name === 'new'
                                    ? '#3b82f6'
                                    : name === 'queued'
                                    ? '#22d3ee'
                                    : name === 'calling'
                                    ? '#fbbf24'
                                    : name === 'contacted'
                                    ? '#10b981'
                                    : '#8b5cf6'
                                }
                              />
                            ))}
                          </Pie>
                          <Tooltip contentStyle={{ backgroundColor: '#1f2937', border: '1px solid #374151' }} />
                        </PieChart>
                      </ResponsiveContainer>
                      <div className="text-center mt-2">
                        <span className="text-yellow-400 font-semibold">{getExpandedRep()?.queue_depth || 0}</span>
                        <span className="text-gray-500 text-sm ml-1">total leads</span>
                      </div>
                    </>
                  )}
                </div>

                {/* Active Calls */}
                <div className="bg-navy-700/30 rounded p-4 border border-navy-600/20">
                  <p className="text-gray-400 text-sm font-semibold mb-3">Call Breakdown</p>
                  {Object.keys(getExpandedRep()?.call_status_breakdown || {}).length === 0 ? (
                    <p className="text-gray-500 text-sm">No active calls</p>
                  ) : (
                    <>
                      <ResponsiveContainer width="100%" height={150}>
                        <BarChart
                          data={Object.entries(getExpandedRep()?.call_status_breakdown || {}).map(([status, count]) => ({
                            status,
                            count,
                          }))}
                        >
                          <XAxis dataKey="status" tick={{ fontSize: 10 }} stroke="#9ca3af" />
                          <YAxis stroke="#9ca3af" />
                          <Tooltip contentStyle={{ backgroundColor: '#1f2937', border: '1px solid #374151' }} />
                          <Bar dataKey="count" fill="#22d3ee" radius={[8, 8, 0, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                      {getExpandedRep()?.call_duration_stats && (
                        <div className="text-xs text-gray-500 mt-2 text-center">
                          Avg: <span className="text-purple-400">{formatDuration(getExpandedRep()?.call_duration_stats?.avg)}</span>
                        </div>
                      )}
                    </>
                  )}
                </div>

                {/* Performance Metrics */}
                <div className="bg-navy-700/30 rounded p-4 border border-navy-600/20">
                  <p className="text-gray-400 text-sm font-semibold mb-3">Performance</p>
                  <div className="space-y-2 text-sm">
                    <div className="flex justify-between">
                      <span className="text-gray-500">Answer Rate:</span>
                      <span className="text-yellow-400 font-mono font-semibold">{(getExpandedRep()?.answer_rate || 0).toFixed(1)}%</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-500">Transfer Rate:</span>
                      <span className="text-yellow-400 font-mono font-semibold">{(getExpandedRep()?.transfer_success_rate || 0).toFixed(1)}%</span>
                    </div>
                    <div className="flex justify-between border-t border-navy-600/20 pt-2">
                      <span className="text-gray-500">Lead Engagement:</span>
                      <span className="text-orange-400 font-mono font-semibold">{getExpandedRep()?.queue_depth || 0} leads</span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* Reps Status Table */}
          <div className="bg-navy-800/50 border border-navy-600/30 rounded-lg overflow-hidden">
            {sortedReps.length === 0 ? (
              <div className="p-8 text-center text-gray-400">
                <p>No reps found or no data available.</p>
              </div>
            ) : (
              <div className="overflow-x-auto max-h-[600px] overflow-y-auto">
                <table className="w-full whitespace-nowrap">
                  <thead>
                    <tr className="border-b border-navy-600/30 bg-navy-900/50 sticky top-0">
                      <th className="px-6 py-4 text-left min-w-[150px]">
                        <button
                          onClick={() => handleSort('rep_name')}
                          className="flex items-center gap-2 hover:text-cyan-400 transition-colors"
                        >
                          Rep Name
                          <SortIndicator field="rep_name" />
                        </button>
                      </th>
                      <th className="px-6 py-4 text-left min-w-[100px]">
                        <button
                          onClick={() => handleSort('login_status')}
                          className="flex items-center gap-2 hover:text-cyan-400 transition-colors"
                        >
                          Login
                          <SortIndicator field="login_status" />
                        </button>
                      </th>
                      <th className="px-6 py-4 text-left min-w-[100px]">
                        <button
                          onClick={() => handleSort('dialer_active')}
                          className="flex items-center gap-2 hover:text-cyan-400 transition-colors"
                        >
                          Dialer
                          <SortIndicator field="dialer_active" />
                        </button>
                      </th>
                      <th className="px-6 py-4 text-left min-w-[120px]">
                        <button
                          onClick={() => handleSort('dialer_status')}
                          className="flex items-center gap-2 hover:text-cyan-400 transition-colors"
                        >
                          Status
                          <SortIndicator field="dialer_status" />
                        </button>
                      </th>
                      <th className="px-6 py-4 text-left min-w-[140px]">
                        <span className="flex items-center gap-2 text-gray-300">
                          Activity Status
                        </span>
                      </th>
                      <th className="px-6 py-4 text-left min-w-[100px]">
                        <button
                          onClick={() => handleSort('is_available')}
                          className="flex items-center gap-2 hover:text-cyan-400 transition-colors"
                        >
                          Available
                          <SortIndicator field="is_available" />
                        </button>
                      </th>
                      <th className="px-6 py-4 text-right min-w-[90px]">
                        <button
                          onClick={() => handleSort('session_duration')}
                          className="flex items-center justify-end gap-2 hover:text-cyan-400 transition-colors w-full"
                        >
                          Duration
                          <SortIndicator field="session_duration" />
                        </button>
                      </th>
                      <th className="px-6 py-4 text-right min-w-[80px]">
                        <button
                          onClick={() => handleSort('active_calls')}
                          className="flex items-center justify-end gap-2 hover:text-cyan-400 transition-colors w-full"
                        >
                          Active
                          <SortIndicator field="active_calls" />
                        </button>
                      </th>
                      <th className="px-6 py-4 text-right min-w-[90px]">
                        <button
                          onClick={() => handleSort('completed_today')}
                          className="flex items-center justify-end gap-2 hover:text-cyan-400 transition-colors w-full"
                        >
                          Completed
                          <SortIndicator field="completed_today" />
                        </button>
                      </th>
                      <th className="px-6 py-4 text-right min-w-[100px]">
                        <button
                          onClick={() => handleSort('transferred_today')}
                          className="flex items-center justify-end gap-2 hover:text-cyan-400 transition-colors w-full"
                        >
                          Transferred
                          <SortIndicator field="transferred_today" />
                        </button>
                      </th>
                      <th className="px-6 py-4 text-right min-w-[90px]">
                        <button
                          onClick={() => handleSort('no_answers_today')}
                          className="flex items-center justify-end gap-2 hover:text-cyan-400 transition-colors w-full"
                        >
                          No Answer
                          <SortIndicator field="no_answers_today" />
                        </button>
                      </th>
                      <th className="px-6 py-4 text-right min-w-[100px]">
                        <button
                          onClick={() => handleSort('calls_per_hour')}
                          className="flex items-center justify-end gap-2 hover:text-cyan-400 transition-colors w-full"
                        >
                          Calls/Hr
                          <SortIndicator field="calls_per_hour" />
                        </button>
                      </th>
                      <th className="px-6 py-4 text-right min-w-[110px]">
                        <button
                          onClick={() => handleSort('success_rate')}
                          className="flex items-center justify-end gap-2 hover:text-cyan-400 transition-colors w-full"
                        >
                          Success %
                          <SortIndicator field="success_rate" />
                        </button>
                      </th>
                      <th className="px-6 py-4 text-left min-w-[140px]">
                        <button
                          onClick={() => handleSort('last_call_at')}
                          className="flex items-center gap-2 hover:text-cyan-400 transition-colors"
                        >
                          Last Call
                          <SortIndicator field="last_call_at" />
                        </button>
                      </th>
                      <th className="px-6 py-4 text-left min-w-[120px]">
                        <button
                          onClick={() => handleSort('idle_time')}
                          className="flex items-center gap-2 hover:text-cyan-400 transition-colors"
                        >
                          Idle Time
                          <SortIndicator field="idle_time" />
                        </button>
                      </th>
                      <th className="px-6 py-4 text-left min-w-[120px]">
                        <button
                          onClick={() => handleSort('selected_age_group')}
                          className="flex items-center gap-2 hover:text-cyan-400 transition-colors"
                        >
                          Age Group
                          <SortIndicator field="selected_age_group" />
                        </button>
                      </th>
                      <th className="px-6 py-4 text-left min-w-[130px]">
                        <button
                          onClick={() => handleSort('transfer_phone')}
                          className="flex items-center gap-2 hover:text-cyan-400 transition-colors"
                        >
                          Transfer #
                          <SortIndicator field="transfer_phone" />
                        </button>
                      </th>
                      <th className="px-6 py-4 text-left min-w-[140px]">
                        <button
                          onClick={() => handleSort('stats_reset_at')}
                          className="flex items-center gap-2 hover:text-cyan-400 transition-colors"
                        >
                          Stats Reset
                          <SortIndicator field="stats_reset_at" />
                        </button>
                      </th>
                      <th className="px-6 py-4 text-left min-w-[140px]">
                        <button
                          onClick={() => handleSort('created_at')}
                          className="flex items-center gap-2 hover:text-cyan-400 transition-colors"
                        >
                          Created
                          <SortIndicator field="created_at" />
                        </button>
                      </th>
                      <th className="px-6 py-4 text-left min-w-[140px]">
                        <button
                          onClick={() => handleSort('updated_at')}
                          className="flex items-center gap-2 hover:text-cyan-400 transition-colors"
                        >
                          Updated
                          <SortIndicator field="updated_at" />
                        </button>
                      </th>
                      <th className="px-6 py-4 text-center min-w-[120px]">
                        <span className="text-gray-300">Actions</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {sortedReps.map((rep) => (
                      <tr
                        key={rep.rep_id}
                        className="border-b border-navy-600/20 hover:bg-navy-700/30 transition-colors cursor-pointer"
                        onClick={() => setExpandedRepId(expandedRepId === rep.rep_id ? null : rep.rep_id)}
                      >
                        <td className="px-6 py-4">
                          <span className="font-medium hover:text-cyan-400 cursor-pointer transition-colors">{rep.rep_name || `Rep ${rep.rep_id}`}</span>
                        </td>
                        <td className="px-6 py-4">
                          <span className={rep.is_logged_in ? 'text-green-400' : 'text-gray-400'}>
                            {rep.is_logged_in ? '✓ In' : '✗ Out'}
                          </span>
                        </td>
                        <td className="px-6 py-4">
                          <span className={rep.dialer_active ? 'text-green-400' : 'text-gray-400'}>
                            {rep.dialer_active ? '✓ On' : '✗ Off'}
                          </span>
                        </td>
                        <td className="px-6 py-4">
                          <StatusBadge status={rep.dialer_status} />
                        </td>
                        <td className="px-6 py-4">
                          <span className={`px-3 py-1 rounded-full text-sm font-medium ${
                            isRepActive(rep) ? (
                              isRepStale(rep)
                                ? 'bg-red-500/30 text-red-300 border border-red-500/50'
                                : 'bg-green-500/30 text-green-300 border border-green-500/50'
                            ) : (
                              rep.dialer_status === 'paused'
                                ? 'bg-yellow-500/30 text-yellow-300 border border-yellow-500/50'
                                : 'bg-gray-500/30 text-gray-300 border border-gray-500/50'
                            )
                          }`}>
                            {getActivityStatus(rep)}
                            {isRepStale(rep) && ' ⚠️'}
                          </span>
                        </td>
                        <td className="px-6 py-4">
                          <AvailabilityBadge available={rep.is_available} />
                        </td>
                        <td className="px-6 py-4 text-right font-mono text-sm">
                          <span className="text-blue-400">{getSessionDuration(rep)}</span>
                        </td>
                        <td className="px-6 py-4 text-right font-mono">
                          <span className={rep.active_calls > 0 ? 'text-green-400' : 'text-gray-400'}>
                            {rep.active_calls}
                          </span>
                        </td>
                        <td className="px-6 py-4 text-right font-mono">
                          <span className="text-cyan-400">{getRepStats(rep).completed}</span>
                        </td>
                        <td className="px-6 py-4 text-right font-mono">
                          <span className="text-green-400">{getRepStats(rep).transferred}</span>
                        </td>
                        <td className="px-6 py-4 text-right font-mono">
                          <span className="text-yellow-400">{getRepStats(rep).noAnswers}</span>
                        </td>
                        <td className="px-6 py-4 text-right font-mono">
                          <span className="text-purple-400">{getCallsPerHour(rep)}</span>
                        </td>
                        <td className="px-6 py-4 text-right font-mono">
                          <span className="text-orange-400">{getSuccessRate(rep)}%</span>
                        </td>
                        <td className="px-6 py-4 text-sm">
                          <span className="text-gray-300">{formatTimestamp(rep.last_call_at)}</span>
                        </td>
                        <td className="px-6 py-4 text-sm">
                          <span className="text-purple-300">{getIdleTime(rep)}</span>
                        </td>
                        <td className="px-6 py-4 text-sm">
                          <span className="text-blue-300">{getAgeGroupDisplay(rep.selected_age_group)}</span>
                        </td>
                        <td className="px-6 py-4 text-sm font-mono">
                          <span className="text-gray-300">{rep.transfer_phone || 'N/A'}</span>
                        </td>
                        <td className="px-6 py-4 text-sm">
                          <span className="text-gray-400 text-xs">{formatDate(rep.stats_reset_at)}</span>
                        </td>
                        <td className="px-6 py-4 text-sm">
                          <span className="text-gray-400 text-xs">{formatDate(rep.created_at)}</span>
                        </td>
                        <td className="px-6 py-4 text-sm">
                          <span className="text-gray-400 text-xs">{formatDate(rep.updated_at)}</span>
                        </td>
                        <td className="px-6 py-4 text-center">
                          <button
                            onClick={(e) => {
                              e.stopPropagation()
                              setModalRepId(rep.rep_id)
                            }}
                            className="px-4 py-2 bg-cyan-500/20 text-cyan-400 border border-cyan-500/50 rounded-lg hover:bg-cyan-500/30 transition-colors text-sm font-medium"
                          >
                            View Details
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Loading State */}
      {loading && (
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">
          <div className="text-center">
            <div className="inline-block">
              <RefreshCw className="w-8 h-8 text-cyan-400 animate-spin" />
            </div>
            <p className="mt-4 text-gray-400">Loading rep statistics...</p>
          </div>
        </div>
      )}

      {/* Detail Modal */}
      {modalRepId && data && (
        <RepDetailModal
          rep={data.reps.find(r => r.rep_id === modalRepId)!}
          onClose={() => setModalRepId(null)}
        />
      )}
    </div>
  )
}
