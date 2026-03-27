import { useState, useEffect, useMemo, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Area,
  AreaChart,
  PieChart,
  Pie,
  Cell
} from 'recharts'
import {
  Users,
  BarChart3,
  Shield,
  RefreshCw,
  AlertTriangle,
  CheckCircle,
  Clock,
  Activity,
  Globe,
  Monitor,
  TrendingUp,
  TrendingDown,
  Minus,
  Award,
  Timer,
  UserCog,
  X,
  Building,
  Zap,
  Eye,
  Lock,
  MessageSquare,
  ChevronUp,
  ChevronDown,
  Bell,
  BellRing
} from 'lucide-react'
import { ProfileButton } from '../components/ProfileButton'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/Card'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
import {
  getOnlineUsers,
  getActivityAnalytics,
  getSecurityEvents,
  getSecuritySummary,
  resolveSecurityEvent,
  getAllUsers,
  getUserDetails
} from '../services/activityApi'
import type {
  OnlineUser,
  ActivityAnalytics,
  SecurityEvent,
  SecurityEventFilters,
  SecurityEventType,
  SecuritySeverity,
  AllUsersListItem,
  UserDetailedProfile
} from '../types/activity'

type TabType = 'online' | 'analytics' | 'security' | 'users'

export const ActivityDashboard = () => {
  const navigate = useNavigate()
  const [activeTab, setActiveTab] = useState<TabType>('online')
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Online Users state
  const [onlineUsers, setOnlineUsers] = useState<OnlineUser[]>([])
  const [onlineCount, setOnlineCount] = useState(0)

  // Analytics state
  const [analytics, setAnalytics] = useState<ActivityAnalytics | null>(null)
  const [analyticsDays, setAnalyticsDays] = useState(7)

  // Security state
  const [securityEvents, setSecurityEventsList] = useState<SecurityEvent[]>([])
  const [securityFilters, setSecurityFilters] = useState<SecurityEventFilters>({
    is_resolved: false
  })
  const [securitySummary, setSecuritySummaryData] = useState<{
    unresolved_critical: number
    unresolved_high: number
    unresolved_medium: number
    unresolved_low: number
    last_24h_events: number
  } | null>(null)

  // All Users state
  const [allUsers, setAllUsers] = useState<AllUsersListItem[]>([])
  const [selectedUser, setSelectedUser] = useState<UserDetailedProfile | null>(null)
  const [isUserModalOpen, setIsUserModalOpen] = useState(false)
  const [isLoadingUserDetails, setIsLoadingUserDetails] = useState(false)
  const [userSearchQuery, setUserSearchQuery] = useState('')

  // Sorting state for users table
  type SortColumn = 'name' | 'role' | 'status' | 'activity' | 'last_active'
  const [sortColumn, setSortColumn] = useState<SortColumn>('last_active')
  const [sortDirection, setSortDirection] = useState<'asc' | 'desc'>('desc')

  // Notification state
  const [isNotificationOpen, setIsNotificationOpen] = useState(false)
  const [recentAlerts, setRecentAlerts] = useState<SecurityEvent[]>([])

  // Refs for polling intervals (delayed start to avoid networkidle timeout)
  const notificationIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const onlineIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null)

  // Calculate critical + high unresolved count for badge
  const criticalAlertCount = (securitySummary?.unresolved_critical || 0) + (securitySummary?.unresolved_high || 0)

  // Load security summary on mount (for notification badge)
  useEffect(() => {
    const loadSecurityForNotifications = async () => {
      try {
        const [events, summary] = await Promise.all([
          getSecurityEvents({ is_resolved: false, limit: 10 }),
          getSecuritySummary(7)
        ])
        // Store recent unresolved events for notification panel
        setRecentAlerts(events.filter(e => e.severity === 'critical' || e.severity === 'high'))
        setSecuritySummaryData({
          unresolved_critical: summary.unresolved_by_severity?.critical || 0,
          unresolved_high: summary.unresolved_by_severity?.high || 0,
          unresolved_medium: summary.unresolved_by_severity?.medium || 0,
          unresolved_low: summary.unresolved_by_severity?.low || 0,
          last_24h_events: summary.total_events || 0
        })
      } catch (err) {
        console.error('Error loading security notifications:', err)
      }
    }
    loadSecurityForNotifications()

    // Delay polling start so initial page load can settle (prevents networkidle timeout)
    const startPollingTimeout = setTimeout(() => {
      notificationIntervalRef.current = setInterval(loadSecurityForNotifications, 60000)
    }, 5000)
    return () => {
      clearTimeout(startPollingTimeout)
      if (notificationIntervalRef.current) clearInterval(notificationIntervalRef.current)
    }
  }, [])

  // Load data based on active tab
  useEffect(() => {
    loadTabData()
  }, [activeTab, analyticsDays, securityFilters])

  // Auto-refresh online users every 30 seconds (delayed start to let page settle)
  useEffect(() => {
    if (activeTab !== 'online') return

    const startPollingTimeout = setTimeout(() => {
      onlineIntervalRef.current = setInterval(() => {
        loadOnlineUsers()
      }, 30000)
    }, 5000)

    return () => {
      clearTimeout(startPollingTimeout)
      if (onlineIntervalRef.current) clearInterval(onlineIntervalRef.current)
    }
  }, [activeTab])

  const loadTabData = async () => {
    setIsLoading(true)
    setError(null)

    try {
      switch (activeTab) {
        case 'online':
          await loadOnlineUsers()
          break
        case 'analytics':
          await loadAnalytics()
          break
        case 'security':
          await loadSecurityEventsData()
          break
        case 'users':
          await loadAllUsers()
          break
      }
    } catch (err) {
      console.error('Error loading data:', err)
      setError('Failed to load data. Please try again.')
    } finally {
      setIsLoading(false)
    }
  }

  const loadOnlineUsers = async () => {
    const response = await getOnlineUsers()
    setOnlineUsers(response.users)
    setOnlineCount(response.count)
  }

  const loadAnalytics = async () => {
    const response = await getActivityAnalytics(analyticsDays)
    setAnalytics(response)
  }

  const loadSecurityEventsData = async () => {
    const [events, summary] = await Promise.all([
      getSecurityEvents(securityFilters),
      getSecuritySummary(7)
    ])
    setSecurityEventsList(events)
    // Map summary data to our format
    setSecuritySummaryData({
      unresolved_critical: summary.unresolved_by_severity?.critical || 0,
      unresolved_high: summary.unresolved_by_severity?.high || 0,
      unresolved_medium: summary.unresolved_by_severity?.medium || 0,
      unresolved_low: summary.unresolved_by_severity?.low || 0,
      last_24h_events: summary.total_events || 0
    })
  }

  const loadAllUsers = async () => {
    const users = await getAllUsers()
    setAllUsers(users)
  }

  const loadUserDetails = async (userId: number) => {
    setIsLoadingUserDetails(true)
    try {
      const details = await getUserDetails(userId)
      setSelectedUser(details)
      setIsUserModalOpen(true)
    } catch (err) {
      console.error('Error loading user details:', err)
      setError('Failed to load user details')
    } finally {
      setIsLoadingUserDetails(false)
    }
  }

  const closeUserModal = () => {
    setIsUserModalOpen(false)
    setSelectedUser(null)
  }

  // Filter and sort users based on search query and sort settings
  const filteredUsers = useMemo(() => {
    // First filter
    let users = allUsers.filter((user) => {
      if (!userSearchQuery) return true
      const query = userSearchQuery.toLowerCase()
      return (
        user.email.toLowerCase().includes(query) ||
        (user.full_name?.toLowerCase().includes(query)) ||
        user.role.toLowerCase().includes(query)
      )
    })

    // Then sort
    users.sort((a, b) => {
      let comparison = 0

      switch (sortColumn) {
        case 'name':
          const nameA = (a.full_name || a.email).toLowerCase()
          const nameB = (b.full_name || b.email).toLowerCase()
          comparison = nameA.localeCompare(nameB)
          break
        case 'role':
          comparison = a.role.localeCompare(b.role)
          break
        case 'status':
          // Sort by is_active first, then by is_online
          if (a.is_active !== b.is_active) {
            comparison = a.is_active ? -1 : 1
          } else if (a.is_online !== b.is_online) {
            comparison = a.is_online ? -1 : 1
          }
          break
        case 'activity':
          comparison = a.total_requests_7_days - b.total_requests_7_days
          break
        case 'last_active':
          const dateA = a.last_activity ? new Date(a.last_activity).getTime() : 0
          const dateB = b.last_activity ? new Date(b.last_activity).getTime() : 0
          comparison = dateA - dateB
          break
      }

      return sortDirection === 'asc' ? comparison : -comparison
    })

    return users
  }, [allUsers, userSearchQuery, sortColumn, sortDirection])

  // Handle column header click for sorting
  const handleSort = (column: SortColumn) => {
    if (sortColumn === column) {
      // Toggle direction if same column
      setSortDirection(prev => prev === 'asc' ? 'desc' : 'asc')
    } else {
      // New column, default to desc for activity/dates, asc for text
      setSortColumn(column)
      setSortDirection(column === 'name' || column === 'role' ? 'asc' : 'desc')
    }
  }

  // Sort indicator component
  const SortIndicator = ({ column }: { column: SortColumn }) => {
    if (sortColumn !== column) {
      return <ChevronDown className="w-3 h-3 text-gray-500 opacity-0 group-hover:opacity-50" />
    }
    return sortDirection === 'asc'
      ? <ChevronUp className="w-3 h-3 text-cyan-400" />
      : <ChevronDown className="w-3 h-3 text-cyan-400" />
  }

  const handleResolveEvent = async (eventId: number) => {
    try {
      await resolveSecurityEvent(eventId)
      // Reload security events
      await loadSecurityEventsData()
    } catch (err) {
      console.error('Error resolving event:', err)
      setError('Failed to resolve event')
    }
  }

  const formatTimeAgo = (dateString: string) => {
    const date = new Date(dateString)
    const now = new Date()
    const diffMs = now.getTime() - date.getTime()
    const diffMins = Math.floor(diffMs / 60000)

    if (diffMins < 1) return 'Just now'
    if (diffMins < 60) return `${diffMins}m ago`
    const diffHours = Math.floor(diffMins / 60)
    if (diffHours < 24) return `${diffHours}h ago`
    const diffDays = Math.floor(diffHours / 24)
    return `${diffDays}d ago`
  }

  const getSeverityBadge = (severity: string) => {
    switch (severity) {
      case 'critical':
        return <Badge variant="error" className="bg-red-600/30 border-red-500">Critical</Badge>
      case 'high':
        return <Badge variant="error">High</Badge>
      case 'medium':
        return <Badge variant="warning">Medium</Badge>
      case 'low':
        return <Badge variant="default">Low</Badge>
      default:
        return <Badge variant="default">{severity}</Badge>
    }
  }

  const tabs = [
    { id: 'online' as const, label: 'Online Users', icon: Users, count: onlineCount },
    { id: 'users' as const, label: 'All Users', icon: UserCog, count: allUsers.length },
    { id: 'analytics' as const, label: 'Usage Analytics', icon: BarChart3 },
    { id: 'security' as const, label: 'Security Events', icon: Shield, count: securitySummary?.last_24h_events }
  ]

  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-950 via-navy-900 to-navy-950">
      {/* Header */}
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-50 relative shadow-lg shadow-cyan-500/5">
        <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/30 to-transparent"></div>

        <div className="max-w-7xl mx-auto">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-4">
              <div
                className="relative group cursor-pointer"
                onClick={() => navigate('/home')}
              >
                <div className="absolute -inset-1 bg-gradient-to-r from-cyan-500 to-blue-600 rounded-xl opacity-30 group-hover:opacity-50 blur transition duration-300"></div>
                <img src="/clearpath-logo.png" alt="ClarionLabs.AI Logo" className="relative h-11 w-11 object-contain" />
              </div>
              <div className="flex flex-col">
                <h1 className="text-2xl font-bold bg-gradient-to-r from-white via-cyan-100 to-blue-100 bg-clip-text text-transparent">
                  Activity Monitor
                </h1>
                <p className="text-xs text-cyan-500/70 font-medium">Real-time User Presence & Security</p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={() => navigate('/home')}
                className="px-4 py-2 text-sm font-medium text-cyan-100 bg-navy-800/50 hover:bg-navy-700/50 border border-cyan-500/20 hover:border-cyan-500/40 rounded-xl transition-all duration-300 hover:shadow-lg hover:shadow-cyan-400/20"
              >
                ← Back to Home
              </button>
              <Button
                variant="secondary"
                size="sm"
                onClick={loadTabData}
                disabled={isLoading}
              >
                <RefreshCw className={`w-4 h-4 mr-2 ${isLoading ? 'animate-spin' : ''}`} />
                Refresh
              </Button>

              {/* Notification Bell */}
              <div className="relative">
                <button
                  onClick={() => setIsNotificationOpen(!isNotificationOpen)}
                  className={`relative p-2 rounded-lg transition-all ${
                    criticalAlertCount > 0
                      ? 'bg-red-500/20 text-red-400 hover:bg-red-500/30'
                      : 'bg-navy-700/50 text-gray-400 hover:bg-navy-700 hover:text-white'
                  }`}
                >
                  {criticalAlertCount > 0 ? (
                    <BellRing className="w-5 h-5 animate-pulse" />
                  ) : (
                    <Bell className="w-5 h-5" />
                  )}
                  {criticalAlertCount > 0 && (
                    <span className="absolute -top-1 -right-1 w-5 h-5 bg-red-500 text-white text-xs font-bold rounded-full flex items-center justify-center">
                      {criticalAlertCount > 9 ? '9+' : criticalAlertCount}
                    </span>
                  )}
                </button>

                {/* Notification Dropdown */}
                {isNotificationOpen && (
                  <div className="absolute right-0 top-full mt-2 w-80 bg-navy-800 border border-navy-600 rounded-xl shadow-2xl shadow-black/50 z-50 overflow-hidden">
                    <div className="px-4 py-3 bg-navy-700/50 border-b border-navy-600 flex items-center justify-between">
                      <h3 className="font-semibold text-white flex items-center gap-2">
                        <Shield className="w-4 h-4 text-cyan-400" />
                        Security Alerts
                      </h3>
                      {criticalAlertCount > 0 && (
                        <Badge variant="error" className="text-xs">
                          {criticalAlertCount} unresolved
                        </Badge>
                      )}
                    </div>

                    <div className="max-h-80 overflow-y-auto">
                      {recentAlerts.length === 0 ? (
                        <div className="px-4 py-8 text-center">
                          <CheckCircle className="w-10 h-10 text-green-400 mx-auto mb-2" />
                          <p className="text-gray-400 text-sm">No critical alerts</p>
                          <p className="text-gray-500 text-xs">All systems operating normally</p>
                        </div>
                      ) : (
                        <div className="divide-y divide-navy-600">
                          {recentAlerts.slice(0, 5).map((alert) => (
                            <div
                              key={alert.id}
                              className="px-4 py-3 hover:bg-navy-700/30 transition-colors cursor-pointer"
                              onClick={() => {
                                setActiveTab('security')
                                setIsNotificationOpen(false)
                              }}
                            >
                              <div className="flex items-start gap-3">
                                <div className={`p-1.5 rounded-lg ${
                                  alert.severity === 'critical'
                                    ? 'bg-red-500/20'
                                    : 'bg-orange-500/20'
                                }`}>
                                  <AlertTriangle className={`w-4 h-4 ${
                                    alert.severity === 'critical'
                                      ? 'text-red-400'
                                      : 'text-orange-400'
                                  }`} />
                                </div>
                                <div className="flex-1 min-w-0">
                                  <div className="flex items-center gap-2">
                                    <span className="text-sm font-medium text-white">
                                      {alert.event_type.replace(/_/g, ' ')}
                                    </span>
                                    <Badge
                                      variant={alert.severity === 'critical' ? 'error' : 'warning'}
                                      className="text-[10px] px-1.5"
                                    >
                                      {alert.severity}
                                    </Badge>
                                  </div>
                                  <p className="text-xs text-gray-400 truncate mt-0.5">
                                    {alert.description || `IP: ${alert.ip_address}`}
                                  </p>
                                  <p className="text-[10px] text-gray-500 mt-1">
                                    {formatTimeAgo(alert.created_at)}
                                  </p>
                                </div>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>

                    {recentAlerts.length > 0 && (
                      <div className="px-4 py-2 bg-navy-700/30 border-t border-navy-600">
                        <button
                          onClick={() => {
                            setActiveTab('security')
                            setIsNotificationOpen(false)
                          }}
                          className="w-full text-center text-sm text-cyan-400 hover:text-cyan-300 font-medium"
                        >
                          View all security events →
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </div>

              <ProfileButton />
            </div>
          </div>
        </div>

        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent"></div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-6 py-6">
        {/* Modern Tab Selector */}
        <div className="rounded-2xl border-2 border-navy-500/40 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 p-2 mb-6 shadow-lg">
          <div className="grid grid-cols-4 gap-2">
            {tabs.map((tab) => {
              const Icon = tab.icon
              const isActive = activeTab === tab.id
              const colors = {
                online: { active: 'from-green-500/30 to-emerald-500/30 text-green-300 border-green-500/40 shadow-green-500/10', badge: 'bg-green-500/20 text-green-400 border-green-500/30' },
                users: { active: 'from-blue-500/30 to-cyan-500/30 text-cyan-300 border-cyan-500/40 shadow-cyan-500/10', badge: 'bg-cyan-500/20 text-cyan-400 border-cyan-500/30' },
                analytics: { active: 'from-purple-500/30 to-pink-500/30 text-purple-300 border-purple-500/40 shadow-purple-500/10', badge: 'bg-purple-500/20 text-purple-400 border-purple-500/30' },
                security: { active: 'from-red-500/30 to-orange-500/30 text-red-300 border-red-500/40 shadow-red-500/10', badge: 'bg-red-500/20 text-red-400 border-red-500/30' }
              }
              const colorSet = colors[tab.id]

              return (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id)}
                  aria-label={tab.label}
                  className={`flex items-center justify-center gap-2 px-4 py-3 rounded-xl text-sm font-semibold transition-all ${
                    isActive
                      ? `bg-gradient-to-r ${colorSet.active} border-2 shadow-lg`
                      : 'text-gray-400 hover:text-white hover:bg-navy-700/50 border-2 border-transparent'
                  }`}
                >
                  <Icon className="w-5 h-5" />
                  <span className="hidden sm:inline">{tab.label}</span>
                  {tab.count !== undefined && tab.count > 0 && (
                    <span className={`ml-1 px-2 py-0.5 rounded-full text-xs font-medium border ${
                      isActive ? colorSet.badge : 'bg-navy-600 text-gray-400 border-navy-500'
                    }`}>
                      {tab.count}
                    </span>
                  )}
                </button>
              )
            })}
          </div>
        </div>
        {/* Error State */}
        {error && (
          <div className="bg-gradient-to-br from-red-500/20 via-red-500/10 to-navy-900/80 backdrop-blur-xl rounded-2xl border-2 border-red-500/40 p-6 mb-6 shadow-lg shadow-red-500/10">
            <div className="flex items-start gap-4">
              <div className="p-3 rounded-xl bg-red-500/20 border border-red-500/30">
                <AlertTriangle className="w-6 h-6 text-red-400" />
              </div>
              <div className="flex-1">
                <p className="text-red-400 font-semibold text-lg">Error Loading Data</p>
                <p className="text-red-300/80 text-sm mt-1">{error}</p>
                <button
                  onClick={loadTabData}
                  className="mt-4 px-4 py-2 bg-red-500/20 hover:bg-red-500/30 text-red-300 text-sm font-medium rounded-xl border border-red-500/30 hover:border-red-500/50 transition-all"
                >
                  Try Again
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Online Users Tab */}
        {activeTab === 'online' && (
          <div className="space-y-6">
            {/* Stats Cards */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-green-500/20 via-emerald-500/10 to-navy-800/50 border-green-500/30 shadow-lg shadow-green-500/10 hover:border-green-400/50 hover:shadow-green-500/20">
                <div className="flex items-center gap-3 mb-3">
                  <div className="p-2.5 rounded-xl bg-green-500/20 border border-green-500/30">
                    <Users className="w-5 h-5 text-green-400" />
                  </div>
                  <span className="text-sm font-medium text-green-300/80">Online Now</span>
                </div>
                <div className="text-3xl font-bold text-white mb-1">{onlineCount}</div>
                <p className="text-xs text-green-400/60">Active users</p>
              </div>
              <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-cyan-500/20 via-blue-500/10 to-navy-800/50 border-cyan-500/30 shadow-lg shadow-cyan-500/10 hover:border-cyan-400/50 hover:shadow-cyan-500/20">
                <div className="flex items-center gap-3 mb-3">
                  <div className="p-2.5 rounded-xl bg-cyan-500/20 border border-cyan-500/30">
                    <Activity className="w-5 h-5 text-cyan-400" />
                  </div>
                  <span className="text-sm font-medium text-cyan-300/80">Auto-Refresh</span>
                </div>
                <div className="text-3xl font-bold text-white mb-1">30s</div>
                <p className="text-xs text-cyan-400/60">Update interval</p>
              </div>
              <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-blue-500/20 via-indigo-500/10 to-navy-800/50 border-blue-500/30 shadow-lg shadow-blue-500/10 hover:border-blue-400/50 hover:shadow-blue-500/20">
                <div className="flex items-center gap-3 mb-3">
                  <div className="p-2.5 rounded-xl bg-blue-500/20 border border-blue-500/30">
                    <Clock className="w-5 h-5 text-blue-400" />
                  </div>
                  <span className="text-sm font-medium text-blue-300/80">Session TTL</span>
                </div>
                <div className="text-3xl font-bold text-white mb-1">2min</div>
                <p className="text-xs text-blue-400/60">Timeout period</p>
              </div>
            </div>

            {/* Online Users List */}
            <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/30 shadow-lg shadow-cyan-500/5 overflow-hidden">
              <div className="px-6 py-4 border-b border-cyan-500/20">
                <h3 className="text-xl font-bold bg-gradient-to-r from-white to-cyan-100 bg-clip-text text-transparent flex items-center gap-2">
                  <div className="w-2 h-2 bg-green-400 rounded-full animate-pulse"></div>
                  Currently Online
                </h3>
                <p className="text-sm text-gray-400 mt-1">Real-time user presence</p>
              </div>
              <div className="p-0">
                {isLoading && onlineUsers.length === 0 ? (
                  <div className="py-12 text-center">
                    <div className="relative inline-block mb-4">
                      <div className="w-12 h-12 rounded-full border-4 border-cyan-500/30 border-t-cyan-400 animate-spin"></div>
                    </div>
                    <p className="text-cyan-100 font-medium">Loading online users...</p>
                  </div>
                ) : onlineUsers.length === 0 ? (
                  <div className="py-12 text-center">
                    <div className="inline-flex items-center justify-center w-16 h-16 rounded-2xl bg-gradient-to-br from-cyan-500/20 to-blue-500/20 border-2 border-cyan-500/30 mb-4">
                      <Users className="w-8 h-8 text-cyan-400" />
                    </div>
                    <p className="text-white text-lg font-medium mb-1">No users online</p>
                    <p className="text-cyan-500/70 text-sm">Users will appear here when they log in</p>
                  </div>
                ) : (
                  <div className="divide-y divide-navy-500/20">
                    {onlineUsers.map((user) => (
                      <div
                        key={user.user_id}
                        className="flex items-center justify-between px-6 py-4 hover:bg-cyan-500/5 transition-colors"
                      >
                        <div className="flex items-center gap-4">
                          <div className="relative">
                            <div className="w-10 h-10 rounded-full bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center text-white font-bold">
                              {(user.full_name?.charAt(0) || user.email?.charAt(0) || '?').toUpperCase()}
                            </div>
                            <div className="absolute -bottom-0.5 -right-0.5 w-3 h-3 bg-green-400 rounded-full border-2 border-navy-800"></div>
                          </div>
                          <div>
                            <p className="font-semibold text-white">{user.full_name || user.email || 'Unknown User'}</p>
                            <p className="text-sm text-gray-400">{user.email || ''}</p>
                          </div>
                        </div>
                        <div className="flex items-center gap-6 text-sm">
                          <div className="flex items-center gap-2 text-gray-400">
                            <Monitor className="w-4 h-4" />
                            <span className="text-cyan-400 font-medium">{user.current_page || '/'}</span>
                          </div>
                          <div className="flex items-center gap-2 text-gray-400">
                            <Globe className="w-4 h-4" />
                            <span>{user.ip_address}</span>
                          </div>
                          <div className="flex items-center gap-2 text-gray-400">
                            <Clock className="w-4 h-4" />
                            <span>{formatTimeAgo(user.last_seen)}</span>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {/* Usage Analytics Tab */}
        {activeTab === 'analytics' && (
          <div className="space-y-6">
            {/* Date Range Selector */}
            <div className="flex items-center gap-4">
              <span className="text-gray-400 text-sm font-medium">Time Range:</span>
              <Select value={analyticsDays.toString()} onValueChange={(val) => setAnalyticsDays(Number(val))}>
                <SelectTrigger className="px-4 py-2.5 bg-navy-900/80 border-2 border-purple-500/30 text-white rounded-xl focus:border-purple-500/50 focus:outline-none focus:ring-2 focus:ring-purple-500/20 transition-all shadow-lg shadow-purple-500/5 hover:border-purple-500/40">
                  <SelectValue placeholder="Select time range" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="7">Last 7 days</SelectItem>
                  <SelectItem value="14">Last 14 days</SelectItem>
                  <SelectItem value="30">Last 30 days</SelectItem>
                  <SelectItem value="90">Last 90 days</SelectItem>
                </SelectContent>
              </Select>
            </div>

            {/* Summary Stats */}
            {analytics && (
              <>
                <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
                  <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-purple-500/20 via-fuchsia-500/10 to-navy-800/50 border-purple-500/30 shadow-lg shadow-purple-500/10 hover:border-purple-400/50 hover:shadow-purple-500/20">
                    <div className="flex items-center gap-3 mb-3">
                      <div className="p-2.5 rounded-xl bg-purple-500/20 border border-purple-500/30">
                        <BarChart3 className="w-5 h-5 text-purple-400" />
                      </div>
                      <span className="text-sm font-medium text-purple-300/80">Total Requests</span>
                    </div>
                    <div className="text-3xl font-bold text-white mb-1">{analytics.total_requests.toLocaleString()}</div>
                    <p className="text-xs text-purple-400/60">API calls</p>
                  </div>
                  <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-cyan-500/20 via-blue-500/10 to-navy-800/50 border-cyan-500/30 shadow-lg shadow-cyan-500/10 hover:border-cyan-400/50 hover:shadow-cyan-500/20">
                    <div className="flex items-center gap-3 mb-3">
                      <div className="p-2.5 rounded-xl bg-cyan-500/20 border border-cyan-500/30">
                        <Users className="w-5 h-5 text-cyan-400" />
                      </div>
                      <span className="text-sm font-medium text-cyan-300/80">Unique Users</span>
                    </div>
                    <div className="text-3xl font-bold text-cyan-400 mb-1">{analytics.unique_users}</div>
                    <p className="text-xs text-cyan-400/60">Active users</p>
                  </div>
                  <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-yellow-500/20 via-orange-500/10 to-navy-800/50 border-yellow-500/30 shadow-lg shadow-yellow-500/10 hover:border-yellow-400/50 hover:shadow-yellow-500/20">
                    <div className="flex items-center gap-3 mb-3">
                      <div className="p-2.5 rounded-xl bg-yellow-500/20 border border-yellow-500/30">
                        <AlertTriangle className="w-5 h-5 text-yellow-400" />
                      </div>
                      <span className="text-sm font-medium text-yellow-300/80">Error Rate</span>
                    </div>
                    <div className="text-3xl font-bold text-yellow-400 mb-1">{analytics.error_rate_percent.toFixed(1)}%</div>
                    <p className="text-xs text-yellow-400/60">Failed requests</p>
                  </div>
                  <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-blue-500/20 via-indigo-500/10 to-navy-800/50 border-blue-500/30 shadow-lg shadow-blue-500/10 hover:border-blue-400/50 hover:shadow-blue-500/20">
                    <div className="flex items-center gap-3 mb-3">
                      <div className="p-2.5 rounded-xl bg-blue-500/20 border border-blue-500/30">
                        <Timer className="w-5 h-5 text-blue-400" />
                      </div>
                      <span className="text-sm font-medium text-blue-300/80">Avg Response</span>
                    </div>
                    <div className="text-3xl font-bold text-blue-400 mb-1">{(analytics.avg_response_time_ms ?? 0).toFixed(0)}ms</div>
                    <p className="text-xs text-blue-400/60">Response time</p>
                  </div>
                </div>

                {/* Daily Active Users Chart */}
                <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-purple-500/30 shadow-lg shadow-purple-500/5 overflow-hidden">
                  <div className="px-6 py-4 border-b border-purple-500/20">
                    <h3 className="text-xl font-bold bg-gradient-to-r from-white to-purple-100 bg-clip-text text-transparent flex items-center gap-2">
                      <TrendingUp className="w-5 h-5 text-purple-400" />
                      Daily Active Users
                    </h3>
                    <p className="text-sm text-gray-400 mt-1">User activity over time</p>
                  </div>
                  <div className="p-6">
                    {isLoading ? (
                      <div className="py-12 text-center">
                        <div className="relative inline-block mb-4">
                          <div className="w-12 h-12 rounded-full border-4 border-purple-500/30 border-t-purple-400 animate-spin"></div>
                        </div>
                        <p className="text-purple-100 font-medium">Loading analytics...</p>
                      </div>
                    ) : (
                      <div className="h-64">
                        <ResponsiveContainer width="100%" height="100%">
                          <AreaChart
                            data={analytics.daily_active_users.slice().reverse()}
                            margin={{ top: 10, right: 10, left: 0, bottom: 0 }}
                          >
                            <defs>
                              <linearGradient id="colorUsers" x1="0" y1="0" x2="0" y2="1">
                                <stop offset="5%" stopColor="#06b6d4" stopOpacity={0.4}/>
                                <stop offset="95%" stopColor="#06b6d4" stopOpacity={0}/>
                              </linearGradient>
                            </defs>
                            <CartesianGrid strokeDasharray="3 3" stroke="#374151" opacity={0.3} />
                            <XAxis
                              dataKey="date"
                              stroke="#9ca3af"
                              fontSize={12}
                              tickFormatter={(value) => {
                                const date = new Date(value)
                                return `${date.getMonth() + 1}/${date.getDate()}`
                              }}
                            />
                            <YAxis stroke="#9ca3af" fontSize={12} />
                            <Tooltip
                              contentStyle={{
                                backgroundColor: '#1e293b',
                                border: '1px solid #334155',
                                borderRadius: '8px',
                                color: '#fff'
                              }}
                              labelStyle={{ color: '#9ca3af' }}
                            />
                            <Area
                              type="monotone"
                              dataKey="count"
                              stroke="#06b6d4"
                              strokeWidth={2}
                              fillOpacity={1}
                              fill="url(#colorUsers)"
                              name="Users"
                            />
                          </AreaChart>
                        </ResponsiveContainer>
                      </div>
                    )}
                  </div>
                </div>

                {/* Top Endpoints - Chart + Table */}
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                  {/* Bar Chart */}
                  <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/30 shadow-lg shadow-cyan-500/5 overflow-hidden">
                    <div className="px-6 py-4 border-b border-cyan-500/20">
                      <h3 className="text-lg font-bold bg-gradient-to-r from-white to-cyan-100 bg-clip-text text-transparent flex items-center gap-2">
                        <BarChart3 className="w-5 h-5 text-cyan-400" />
                        Top Endpoints by Requests
                      </h3>
                    </div>
                    <div className="p-4">
                      <div className="h-72">
                        <ResponsiveContainer width="100%" height="100%">
                          <BarChart
                            data={analytics.top_endpoints.slice(0, 8).map(e => ({
                              ...e,
                              name: e.endpoint.split('/').slice(-2).join('/').substring(0, 20)
                            }))}
                            layout="vertical"
                            margin={{ top: 5, right: 30, left: 20, bottom: 5 }}
                          >
                            <CartesianGrid strokeDasharray="3 3" stroke="#374151" opacity={0.3} horizontal={false} />
                            <XAxis type="number" stroke="#9ca3af" fontSize={12} />
                            <YAxis
                              dataKey="name"
                              type="category"
                              stroke="#9ca3af"
                              fontSize={10}
                              width={100}
                              tick={{ fill: '#9ca3af' }}
                            />
                            <Tooltip
                              contentStyle={{
                                backgroundColor: '#1e293b',
                                border: '1px solid #334155',
                                borderRadius: '8px',
                                color: '#fff'
                              }}
                              formatter={(value: number) => [value.toLocaleString(), 'Requests']}
                              labelFormatter={(label) => `Endpoint: ${label}`}
                            />
                            <Bar
                              dataKey="count"
                              fill="#06b6d4"
                              radius={[0, 4, 4, 0]}
                            />
                          </BarChart>
                        </ResponsiveContainer>
                      </div>
                    </div>
                  </div>

                  {/* Table */}
                  <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border-2 border-cyan-500/30 shadow-lg shadow-cyan-500/5 overflow-hidden">
                    <div className="px-6 py-4 border-b border-cyan-500/20">
                      <h3 className="text-lg font-bold bg-gradient-to-r from-white to-cyan-100 bg-clip-text text-transparent flex items-center gap-2">
                        <Activity className="w-5 h-5 text-cyan-400" />
                        Endpoint Details
                      </h3>
                    </div>
                    <div className="p-0">
                      <div className="max-h-72 overflow-y-auto">
                        <table className="w-full">
                          <thead className="sticky top-0 bg-navy-800">
                            <tr className="bg-navy-700/50 border-b border-navy-500/30">
                              <th className="px-4 py-2 text-left text-xs font-bold text-cyan-400 uppercase">Endpoint</th>
                              <th className="px-4 py-2 text-right text-xs font-bold text-cyan-400 uppercase">Requests</th>
                              <th className="px-4 py-2 text-right text-xs font-bold text-cyan-400 uppercase">Avg ms</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-navy-500/20">
                            {analytics.top_endpoints.map((endpoint, idx) => (
                              <tr key={idx} className="hover:bg-navy-700/30 transition-colors">
                                <td className="px-4 py-2">
                                  <code className="text-xs text-cyan-300 bg-navy-700/50 px-1.5 py-0.5 rounded truncate block max-w-[200px]">
                                    {endpoint.endpoint}
                                  </code>
                                </td>
                                <td className="px-4 py-2 text-right text-sm font-medium text-white">
                                  {(endpoint.count ?? 0).toLocaleString()}
                                </td>
                                <td className="px-4 py-2 text-right text-sm text-gray-400">
                                  {(endpoint.avg_response_ms ?? 0).toFixed(0)}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  </div>
                </div>
              </>
            )}
          </div>
        )}

        {/* Security Events Tab */}
        {activeTab === 'security' && (
          <div className="space-y-6">
            {/* Security Summary */}
            {securitySummary && (
              <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
                <div className={`p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-red-500/20 via-red-500/10 to-navy-800/50 ${securitySummary.unresolved_critical > 0 ? 'border-red-500/50 shadow-lg shadow-red-500/10' : 'border-red-500/20'}`}>
                  <div className="text-center">
                    <p className="text-sm font-medium text-red-300/80 mb-2">Critical</p>
                    <p className={`text-3xl font-bold ${securitySummary.unresolved_critical > 0 ? 'text-red-400' : 'text-gray-500'}`}>
                      {securitySummary.unresolved_critical}
                    </p>
                  </div>
                </div>
                <div className={`p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-orange-500/20 via-orange-500/10 to-navy-800/50 ${securitySummary.unresolved_high > 0 ? 'border-orange-500/50 shadow-lg shadow-orange-500/10' : 'border-orange-500/20'}`}>
                  <div className="text-center">
                    <p className="text-sm font-medium text-orange-300/80 mb-2">High</p>
                    <p className={`text-3xl font-bold ${securitySummary.unresolved_high > 0 ? 'text-orange-400' : 'text-gray-500'}`}>
                      {securitySummary.unresolved_high}
                    </p>
                  </div>
                </div>
                <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-yellow-500/20 via-yellow-500/10 to-navy-800/50 border-yellow-500/20">
                  <div className="text-center">
                    <p className="text-sm font-medium text-yellow-300/80 mb-2">Medium</p>
                    <p className={`text-3xl font-bold ${securitySummary.unresolved_medium > 0 ? 'text-yellow-400' : 'text-gray-500'}`}>
                      {securitySummary.unresolved_medium}
                    </p>
                  </div>
                </div>
                <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-blue-500/20 via-blue-500/10 to-navy-800/50 border-blue-500/20">
                  <div className="text-center">
                    <p className="text-sm font-medium text-blue-300/80 mb-2">Low</p>
                    <p className="text-3xl font-bold text-gray-500">{securitySummary.unresolved_low}</p>
                  </div>
                </div>
                <div className="p-5 rounded-2xl border-2 transition-all bg-gradient-to-br from-cyan-500/20 via-cyan-500/10 to-navy-800/50 border-cyan-500/30 shadow-lg shadow-cyan-500/10">
                  <div className="text-center">
                    <p className="text-sm font-medium text-cyan-300/80 mb-2">Last 24h</p>
                    <p className="text-3xl font-bold text-cyan-400">{securitySummary.last_24h_events}</p>
                  </div>
                </div>
              </div>
            )}

            {/* Filters */}
            <div className="flex items-center gap-4 flex-wrap">
              <span className="text-gray-400 text-sm">Filters:</span>
              <Select
                value={securityFilters.severity || '__all__'}
                onValueChange={(val) => setSecurityFilters({
                  ...securityFilters,
                  severity: (val === '__all__' ? undefined : val) as SecuritySeverity | undefined
                })}
              >
                <SelectTrigger className="px-3 py-2 bg-background border border-navy-500/50 text-white rounded-brand focus-ring text-sm">
                  <SelectValue placeholder="All Severities" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__all__">All Severities</SelectItem>
                  <SelectItem value="critical">Critical</SelectItem>
                  <SelectItem value="high">High</SelectItem>
                  <SelectItem value="medium">Medium</SelectItem>
                  <SelectItem value="low">Low</SelectItem>
                </SelectContent>
              </Select>
              <Select
                value={securityFilters.event_type || '__all__'}
                onValueChange={(val) => setSecurityFilters({
                  ...securityFilters,
                  event_type: (val === '__all__' ? undefined : val) as SecurityEventType | undefined
                })}
              >
                <SelectTrigger className="px-3 py-2 bg-background border border-navy-500/50 text-white rounded-brand focus-ring text-sm">
                  <SelectValue placeholder="All Types" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__all__">All Types</SelectItem>
                  <SelectItem value="failed_login">Failed Login</SelectItem>
                  <SelectItem value="rate_limit_exceeded">Rate Limit</SelectItem>
                  <SelectItem value="suspicious_activity">Suspicious Activity</SelectItem>
                  <SelectItem value="account_locked">Blocked IP</SelectItem>
                </SelectContent>
              </Select>
              <label className="flex items-center gap-2 text-sm text-gray-400 cursor-pointer">
                <input
                  type="checkbox"
                  checked={securityFilters.is_resolved === false}
                  onChange={(e) => setSecurityFilters({
                    ...securityFilters,
                    is_resolved: e.target.checked ? false : undefined
                  })}
                  className="rounded border-navy-500 bg-navy-700 text-cyan-500 focus:ring-cyan-500"
                />
                Unresolved Only
              </label>
            </div>

            {/* Events Table */}
            <Card>
              <CardHeader className="border-b border-navy-500/30 pb-4">
                <CardTitle className="flex items-center gap-2">
                  <Shield className="w-5 h-5 text-cyan-400" />
                  Security Events
                </CardTitle>
              </CardHeader>
              <CardContent className="p-0">
                {isLoading && securityEvents.length === 0 ? (
                  <div className="py-12 text-center">
                    <div className="inline-block animate-spin rounded-full h-8 w-8 border-b-2 border-cyan-500 mb-3"></div>
                    <p className="text-gray-400">Loading security events...</p>
                  </div>
                ) : securityEvents.length === 0 ? (
                  <div className="py-12 text-center">
                    <CheckCircle className="w-12 h-12 text-green-500 mx-auto mb-3" />
                    <p className="text-gray-400">No security events found</p>
                    <p className="text-sm text-gray-500 mt-1">All clear!</p>
                  </div>
                ) : (
                  <table className="w-full">
                    <thead>
                      <tr className="bg-navy-700/50 border-b border-navy-500/30">
                        <th className="px-6 py-3 text-left text-xs font-bold text-cyan-400 uppercase">Event</th>
                        <th className="px-6 py-3 text-left text-xs font-bold text-cyan-400 uppercase">Severity</th>
                        <th className="px-6 py-3 text-left text-xs font-bold text-cyan-400 uppercase">IP Address</th>
                        <th className="px-6 py-3 text-left text-xs font-bold text-cyan-400 uppercase">Time</th>
                        <th className="px-6 py-3 text-left text-xs font-bold text-cyan-400 uppercase">Status</th>
                        <th className="px-6 py-3 text-right text-xs font-bold text-cyan-400 uppercase">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-navy-500/20">
                      {securityEvents.map((event) => (
                        <tr key={event.id} className="hover:bg-navy-700/30 transition-colors">
                          <td className="px-6 py-4">
                            <div>
                              <p className="font-medium text-white capitalize">{event.event_type.replace(/_/g, ' ')}</p>
                              <p className="text-sm text-gray-400 truncate max-w-xs">{event.description}</p>
                            </div>
                          </td>
                          <td className="px-6 py-4">
                            {getSeverityBadge(event.severity)}
                          </td>
                          <td className="px-6 py-4">
                            <code className="text-sm text-cyan-300 bg-navy-700/50 px-2 py-1 rounded">{event.ip_address}</code>
                          </td>
                          <td className="px-6 py-4 text-sm text-gray-400">
                            {formatTimeAgo(event.created_at)}
                          </td>
                          <td className="px-6 py-4">
                            {event.is_resolved ? (
                              <Badge variant="success">Resolved</Badge>
                            ) : (
                              <Badge variant="warning">Open</Badge>
                            )}
                          </td>
                          <td className="px-6 py-4 text-right">
                            {!event.is_resolved && (
                              <Button
                                variant="secondary"
                                size="sm"
                                onClick={() => handleResolveEvent(event.id)}
                              >
                                <CheckCircle className="w-4 h-4 mr-1" />
                                Resolve
                              </Button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </CardContent>
            </Card>
          </div>
        )}

        {/* All Users Tab */}
        {activeTab === 'users' && (
          <div className="space-y-6">
            {/* Search and Stats */}
            <div className="flex flex-col md:flex-row items-start md:items-center gap-4 justify-between">
              <div className="flex items-center gap-4">
                <input
                  type="text"
                  placeholder="Search users by name, email, or role..."
                  value={userSearchQuery}
                  onChange={(e) => setUserSearchQuery(e.target.value)}
                  className="px-4 py-2 w-80 bg-background border border-navy-500/50 text-white rounded-brand focus-ring placeholder:text-gray-500"
                />
              </div>
              <div className="flex items-center gap-4 text-sm text-gray-400">
                <span>{filteredUsers.length} users</span>
                <span className="text-gray-600">|</span>
                <span className="text-green-400">{filteredUsers.filter(u => u.is_online).length} online</span>
              </div>
            </div>

            {/* Users Table */}
            <Card>
              <CardHeader className="border-b border-navy-500/30 pb-4">
                <CardTitle className="flex items-center gap-2">
                  <UserCog className="w-5 h-5 text-cyan-400" />
                  All Users
                </CardTitle>
              </CardHeader>
              <CardContent className="p-0">
                {isLoading && allUsers.length === 0 ? (
                  <div className="py-12 text-center">
                    <div className="inline-block animate-spin rounded-full h-8 w-8 border-b-2 border-cyan-500 mb-3"></div>
                    <p className="text-gray-400">Loading users...</p>
                  </div>
                ) : filteredUsers.length === 0 ? (
                  <div className="py-12 text-center">
                    <Users className="w-12 h-12 text-gray-600 mx-auto mb-3" />
                    <p className="text-gray-400">No users found</p>
                  </div>
                ) : (
                  <table className="w-full">
                    <thead>
                      <tr className="bg-navy-700/50 border-b border-navy-500/30">
                        <th
                          className="px-6 py-3 text-left text-xs font-bold text-cyan-400 uppercase cursor-pointer hover:bg-navy-600/30 transition-colors group"
                          onClick={() => handleSort('name')}
                        >
                          <div className="flex items-center gap-1">
                            User
                            <SortIndicator column="name" />
                          </div>
                        </th>
                        <th
                          className="px-6 py-3 text-left text-xs font-bold text-cyan-400 uppercase cursor-pointer hover:bg-navy-600/30 transition-colors group"
                          onClick={() => handleSort('role')}
                        >
                          <div className="flex items-center gap-1">
                            Role
                            <SortIndicator column="role" />
                          </div>
                        </th>
                        <th
                          className="px-6 py-3 text-left text-xs font-bold text-cyan-400 uppercase cursor-pointer hover:bg-navy-600/30 transition-colors group"
                          onClick={() => handleSort('status')}
                        >
                          <div className="flex items-center gap-1">
                            Status
                            <SortIndicator column="status" />
                          </div>
                        </th>
                        <th
                          className="px-6 py-3 text-left text-xs font-bold text-cyan-400 uppercase cursor-pointer hover:bg-navy-600/30 transition-colors group"
                          onClick={() => handleSort('activity')}
                        >
                          <div className="flex items-center gap-1">
                            Activity (7d)
                            <SortIndicator column="activity" />
                          </div>
                        </th>
                        <th
                          className="px-6 py-3 text-left text-xs font-bold text-cyan-400 uppercase cursor-pointer hover:bg-navy-600/30 transition-colors group"
                          onClick={() => handleSort('last_active')}
                        >
                          <div className="flex items-center gap-1">
                            Last Active
                            <SortIndicator column="last_active" />
                          </div>
                        </th>
                        <th className="px-6 py-3 text-right text-xs font-bold text-cyan-400 uppercase">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-navy-500/20">
                      {filteredUsers.map((user) => (
                        <tr key={user.id} className="hover:bg-navy-700/30 transition-colors">
                          <td className="px-6 py-4">
                            <div className="flex items-center gap-3">
                              <div className="relative">
                                <div className="w-10 h-10 rounded-full bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center text-white font-bold">
                                  {(user.full_name?.charAt(0) || user.email.charAt(0) || '?').toUpperCase()}
                                </div>
                                {user.is_online && (
                                  <div className="absolute -bottom-0.5 -right-0.5 w-3 h-3 bg-green-400 rounded-full border-2 border-navy-800"></div>
                                )}
                              </div>
                              <div>
                                <p className="font-medium text-white">{user.full_name || 'No name'}</p>
                                <p className="text-sm text-gray-400">{user.email}</p>
                              </div>
                            </div>
                          </td>
                          <td className="px-6 py-4">
                            <Badge variant={
                              user.role === 'admin' ? 'error' :
                              user.role === 'clearpath_employee' ? 'warning' :
                              'default'
                            }>
                              {user.role.replace(/_/g, ' ')}
                            </Badge>
                          </td>
                          <td className="px-6 py-4">
                            {user.is_active ? (
                              <Badge variant="success">Active</Badge>
                            ) : (
                              <Badge variant="error">Inactive</Badge>
                            )}
                          </td>
                          <td className="px-6 py-4">
                            <div className="flex items-center gap-2">
                              <Zap className="w-4 h-4 text-cyan-400" />
                              <span className="text-white font-medium">{user.total_requests_7_days.toLocaleString()}</span>
                              <span className="text-gray-500 text-sm">requests</span>
                            </div>
                          </td>
                          <td className="px-6 py-4 text-sm text-gray-400">
                            {user.last_activity ? formatTimeAgo(user.last_activity) : 'Never'}
                          </td>
                          <td className="px-6 py-4 text-right">
                            <Button
                              variant="secondary"
                              size="sm"
                              onClick={() => loadUserDetails(user.id)}
                              disabled={isLoadingUserDetails}
                            >
                              <Eye className="w-4 h-4 mr-1" />
                              View Details
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </CardContent>
            </Card>
          </div>
        )}
      </main>

      {/* User Details Modal */}
      {isUserModalOpen && selectedUser && (
        <div className="fixed inset-0 z-50 flex items-center justify-center">
          {/* Backdrop */}
          <div
            className="absolute inset-0 bg-black/70 backdrop-blur-sm"
            onClick={closeUserModal}
          ></div>

          {/* Modal */}
          <div className="relative bg-navy-800 border border-navy-500/50 rounded-2xl shadow-2xl max-w-4xl w-full mx-4 max-h-[90vh] overflow-hidden">
            {/* Modal Header */}
            <div className="flex items-center justify-between px-6 py-4 border-b border-navy-500/30">
              <div className="flex items-center gap-4">
                <div className="relative">
                  <div className="w-14 h-14 rounded-full bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center text-white font-bold text-xl">
                    {(selectedUser.full_name?.charAt(0) || selectedUser.email.charAt(0) || '?').toUpperCase()}
                  </div>
                  {selectedUser.is_currently_online && (
                    <div className="absolute -bottom-0.5 -right-0.5 w-4 h-4 bg-green-400 rounded-full border-2 border-navy-800"></div>
                  )}
                </div>
                <div>
                  <h2 className="text-xl font-bold text-white">{selectedUser.full_name || 'No name'}</h2>
                  <p className="text-gray-400">{selectedUser.email}</p>
                </div>
              </div>
              <button
                onClick={closeUserModal}
                className="p-2 hover:bg-navy-700 rounded-lg transition-colors"
              >
                <X className="w-5 h-5 text-gray-400" />
              </button>
            </div>

            {/* Modal Body */}
            <div className="p-6 overflow-y-auto max-h-[calc(90vh-80px)]">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                {/* Basic Info */}
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-sm flex items-center gap-2">
                      <Users className="w-4 h-4 text-cyan-400" />
                      Basic Information
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-3 text-sm">
                    <div className="flex justify-between">
                      <span className="text-gray-400">User ID</span>
                      <span className="text-white font-mono">#{selectedUser.id}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">Role</span>
                      <Badge variant={selectedUser.role === 'admin' ? 'error' : 'default'}>
                        {selectedUser.role.replace(/_/g, ' ')}
                      </Badge>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">Status</span>
                      {selectedUser.is_active ? (
                        <Badge variant="success">Active</Badge>
                      ) : (
                        <Badge variant="error">Inactive</Badge>
                      )}
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">Superuser</span>
                      <span className="text-white">{selectedUser.is_superuser ? 'Yes' : 'No'}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">Created</span>
                      <span className="text-white">{new Date(selectedUser.created_at).toLocaleDateString()}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">Last Login</span>
                      <span className="text-white">
                        {selectedUser.last_login ? formatTimeAgo(selectedUser.last_login) : 'Never'}
                      </span>
                    </div>
                  </CardContent>
                </Card>

                {/* Activity Stats */}
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-sm flex items-center gap-2">
                      <Zap className="w-4 h-4 text-cyan-400" />
                      Activity Statistics
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-3 text-sm">
                    <div className="flex justify-between">
                      <span className="text-gray-400">Today</span>
                      <span className="text-white font-bold">{selectedUser.total_requests_today.toLocaleString()} requests</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">Last 7 days</span>
                      <span className="text-white font-bold">{selectedUser.total_requests_7_days.toLocaleString()} requests</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">Last 30 days</span>
                      <span className="text-white font-bold">{selectedUser.total_requests_30_days.toLocaleString()} requests</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">All time</span>
                      <span className="text-white font-bold">{selectedUser.total_requests_all_time.toLocaleString()} requests</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">Avg per day</span>
                      <span className="text-cyan-400 font-bold">{selectedUser.avg_requests_per_day.toFixed(1)}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">Days active</span>
                      <span className="text-white">{selectedUser.days_active}</span>
                    </div>
                  </CardContent>
                </Card>

                {/* Performance Metrics */}
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-sm flex items-center gap-2">
                      <Timer className="w-4 h-4 text-cyan-400" />
                      Performance
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-3 text-sm">
                    <div className="flex justify-between items-center">
                      <span className="text-gray-400">Avg Response</span>
                      <span className={`font-bold ${
                        (selectedUser.avg_response_time_ms ?? 0) < 200 ? 'text-green-400' :
                        (selectedUser.avg_response_time_ms ?? 0) < 500 ? 'text-yellow-400' :
                        'text-red-400'
                      }`}>
                        {selectedUser.avg_response_time_ms?.toFixed(0) ?? 'N/A'}ms
                      </span>
                    </div>
                    <div className="flex justify-between items-center">
                      <span className="text-gray-400">Error Rate</span>
                      <div className="flex items-center gap-2">
                        <div className="w-16 h-2 bg-navy-700/50 rounded-full overflow-hidden">
                          <div
                            className={`h-full rounded-full ${
                              selectedUser.error_rate_percent < 1 ? 'bg-green-500' :
                              selectedUser.error_rate_percent < 5 ? 'bg-yellow-500' :
                              'bg-red-500'
                            }`}
                            style={{ width: `${Math.min(selectedUser.error_rate_percent, 100)}%` }}
                          />
                        </div>
                        <span className={`font-bold ${
                          selectedUser.error_rate_percent < 1 ? 'text-green-400' :
                          selectedUser.error_rate_percent < 5 ? 'text-yellow-400' :
                          'text-red-400'
                        }`}>
                          {selectedUser.error_rate_percent.toFixed(1)}%
                        </span>
                      </div>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">Successful</span>
                      <span className="text-green-400">{selectedUser.success_count_30_days.toLocaleString()}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">Errors</span>
                      <span className={selectedUser.error_count_30_days > 0 ? 'text-red-400' : 'text-white'}>
                        {selectedUser.error_count_30_days.toLocaleString()}
                      </span>
                    </div>
                  </CardContent>
                </Card>

                {/* Engagement Metrics */}
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-sm flex items-center gap-2">
                      <Award className="w-4 h-4 text-cyan-400" />
                      Engagement
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-3 text-sm">
                    <div className="flex justify-between items-center">
                      <span className="text-gray-400">Activity Trend</span>
                      <div className="flex items-center gap-1">
                        {selectedUser.activity_trend === 'increasing' && (
                          <TrendingUp className="w-4 h-4 text-green-400" />
                        )}
                        {selectedUser.activity_trend === 'decreasing' && (
                          <TrendingDown className="w-4 h-4 text-red-400" />
                        )}
                        {selectedUser.activity_trend === 'stable' && (
                          <Minus className="w-4 h-4 text-gray-400" />
                        )}
                        <span className={`font-bold ${
                          selectedUser.activity_trend === 'increasing' ? 'text-green-400' :
                          selectedUser.activity_trend === 'decreasing' ? 'text-red-400' :
                          'text-gray-400'
                        }`}>
                          {selectedUser.activity_trend_percent > 0 ? '+' : ''}{selectedUser.activity_trend_percent.toFixed(0)}%
                        </span>
                      </div>
                    </div>
                    <div className="flex justify-between items-center">
                      <span className="text-gray-400">Activity Rank</span>
                      <div className="flex items-center gap-1">
                        <Badge variant={selectedUser.activity_rank <= 3 ? 'warning' : 'default'}>
                          #{selectedUser.activity_rank}
                        </Badge>
                        <span className="text-gray-500 text-xs">of {selectedUser.total_users_count}</span>
                      </div>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">Last Active</span>
                      <span className={`font-medium ${
                        selectedUser.days_since_last_active === null ? 'text-gray-500' :
                        selectedUser.days_since_last_active === 0 ? 'text-green-400' :
                        selectedUser.days_since_last_active < 7 ? 'text-white' :
                        'text-yellow-400'
                      }`}>
                        {selectedUser.days_since_last_active === null ? 'Never' :
                         selectedUser.days_since_last_active === 0 ? 'Today' :
                         `${selectedUser.days_since_last_active}d ago`}
                      </span>
                    </div>
                  </CardContent>
                </Card>

                {/* HTTP Method Breakdown */}
                {Object.keys(selectedUser.http_methods_breakdown || {}).length > 0 && (
                  <Card>
                    <CardHeader className="pb-2">
                      <CardTitle className="text-sm flex items-center gap-2">
                        <Activity className="w-4 h-4 text-cyan-400" />
                        HTTP Methods
                      </CardTitle>
                    </CardHeader>
                    <CardContent>
                      <div className="h-32">
                        <ResponsiveContainer width="100%" height="100%">
                          <PieChart>
                            <Pie
                              data={Object.entries(selectedUser.http_methods_breakdown).map(([method, count]) => ({
                                name: method,
                                value: count
                              }))}
                              cx="50%"
                              cy="50%"
                              innerRadius={25}
                              outerRadius={45}
                              paddingAngle={2}
                              dataKey="value"
                            >
                              {Object.entries(selectedUser.http_methods_breakdown).map(([method], index) => (
                                <Cell
                                  key={`cell-${index}`}
                                  fill={
                                    method === 'GET' ? '#06b6d4' :
                                    method === 'POST' ? '#22c55e' :
                                    method === 'PUT' ? '#f59e0b' :
                                    method === 'DELETE' ? '#ef4444' :
                                    method === 'PATCH' ? '#8b5cf6' :
                                    '#6b7280'
                                  }
                                />
                              ))}
                            </Pie>
                            <Tooltip
                              contentStyle={{
                                backgroundColor: '#1e293b',
                                border: '1px solid #334155',
                                borderRadius: '8px',
                                color: '#fff'
                              }}
                              formatter={(value: number) => [value.toLocaleString(), 'Requests']}
                            />
                          </PieChart>
                        </ResponsiveContainer>
                      </div>
                      <div className="flex flex-wrap justify-center gap-2 mt-2">
                        {Object.entries(selectedUser.http_methods_breakdown).map(([method, count]) => (
                          <div key={method} className="flex items-center gap-1 text-xs">
                            <div className={`w-2 h-2 rounded-full ${
                              method === 'GET' ? 'bg-cyan-400' :
                              method === 'POST' ? 'bg-green-400' :
                              method === 'PUT' ? 'bg-yellow-400' :
                              method === 'DELETE' ? 'bg-red-400' :
                              method === 'PATCH' ? 'bg-purple-400' :
                              'bg-gray-400'
                            }`} />
                            <span className="text-gray-400">{method}:</span>
                            <span className="text-white font-medium">{count.toLocaleString()}</span>
                          </div>
                        ))}
                      </div>
                    </CardContent>
                  </Card>
                )}

                {/* Facility Info (if available) */}
                {selectedUser.facility_name && (
                  <Card>
                    <CardHeader className="pb-2">
                      <CardTitle className="text-sm flex items-center gap-2">
                        <Building className="w-4 h-4 text-cyan-400" />
                        Facility Information
                      </CardTitle>
                    </CardHeader>
                    <CardContent className="space-y-3 text-sm">
                      <div className="flex justify-between">
                        <span className="text-gray-400">Name</span>
                        <span className="text-white">{selectedUser.facility_name}</span>
                      </div>
                      {selectedUser.facility_npi && (
                        <div className="flex justify-between">
                          <span className="text-gray-400">NPI</span>
                          <span className="text-white font-mono">{selectedUser.facility_npi}</span>
                        </div>
                      )}
                      {selectedUser.facility_phone && (
                        <div className="flex justify-between">
                          <span className="text-gray-400">Phone</span>
                          <span className="text-white">{selectedUser.facility_phone}</span>
                        </div>
                      )}
                      {selectedUser.facility_address && (
                        <div className="flex justify-between">
                          <span className="text-gray-400">Address</span>
                          <span className="text-white text-right max-w-[200px] truncate">{selectedUser.facility_address}</span>
                        </div>
                      )}
                    </CardContent>
                  </Card>
                )}

                {/* Session Info */}
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-sm flex items-center gap-2">
                      <Monitor className="w-4 h-4 text-cyan-400" />
                      Current Session
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-3 text-sm">
                    <div className="flex justify-between">
                      <span className="text-gray-400">Status</span>
                      {selectedUser.is_currently_online ? (
                        <Badge variant="success">Online</Badge>
                      ) : (
                        <Badge variant="default">Offline</Badge>
                      )}
                    </div>
                    {selectedUser.is_currently_online && (
                      <>
                        <div className="flex justify-between">
                          <span className="text-gray-400">Current Page</span>
                          <code className="text-cyan-300 bg-navy-700/50 px-2 py-0.5 rounded text-xs">
                            {selectedUser.current_page || '/'}
                          </code>
                        </div>
                        <div className="flex justify-between">
                          <span className="text-gray-400">IP Address</span>
                          <span className="text-white font-mono">{selectedUser.current_ip}</span>
                        </div>
                      </>
                    )}
                    <div className="flex justify-between">
                      <span className="text-gray-400">Last Seen</span>
                      <span className="text-white">
                        {selectedUser.last_seen ? formatTimeAgo(selectedUser.last_seen) : 'Unknown'}
                      </span>
                    </div>
                  </CardContent>
                </Card>

                {/* Security Info - Enhanced */}
                <Card className={selectedUser.unresolved_security_events_count > 0 ? 'border-red-500/30' : ''}>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-sm flex items-center gap-2">
                      <Lock className="w-4 h-4 text-cyan-400" />
                      Security
                      {selectedUser.unresolved_security_events_count > 0 && (
                        <Badge variant="error" className="text-[10px] px-1.5">
                          {selectedUser.unresolved_security_events_count} unresolved
                        </Badge>
                      )}
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-3 text-sm">
                    {/* Critical/High alerts banner */}
                    {(selectedUser.critical_security_events_count > 0 || selectedUser.high_security_events_count > 0) && (
                      <div className="bg-red-500/10 border border-red-500/30 rounded-lg p-2 flex items-center gap-2">
                        <AlertTriangle className="w-4 h-4 text-red-400 flex-shrink-0" />
                        <div className="text-xs">
                          {selectedUser.critical_security_events_count > 0 && (
                            <span className="text-red-400 font-bold mr-2">
                              {selectedUser.critical_security_events_count} critical
                            </span>
                          )}
                          {selectedUser.high_security_events_count > 0 && (
                            <span className="text-orange-400 font-bold">
                              {selectedUser.high_security_events_count} high severity
                            </span>
                          )}
                        </div>
                      </div>
                    )}

                    <div className="flex justify-between">
                      <span className="text-gray-400">Unique IPs used</span>
                      <span className="text-white">{selectedUser.unique_ips_used}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">Login attempts (30d)</span>
                      <span className="text-white">{selectedUser.login_attempts_30_days}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">Failed logins (30d)</span>
                      <span className={selectedUser.failed_login_attempts_30_days > 0 ? 'text-red-400 font-bold' : 'text-white'}>
                        {selectedUser.failed_login_attempts_30_days}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">Rate limit violations (30d)</span>
                      <span className={selectedUser.rate_limit_violations_30_days > 0 ? 'text-yellow-400 font-bold' : 'text-white'}>
                        {selectedUser.rate_limit_violations_30_days}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">Total security events</span>
                      <span className={selectedUser.security_events_count > 0 ? 'text-yellow-400 font-bold' : 'text-white'}>
                        {selectedUser.security_events_count}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">Unresolved events</span>
                      <span className={selectedUser.unresolved_security_events_count > 0 ? 'text-red-400 font-bold' : 'text-green-400'}>
                        {selectedUser.unresolved_security_events_count}
                      </span>
                    </div>
                  </CardContent>
                </Card>

                {/* Recent Security Events - NEW */}
                {selectedUser.recent_security_events && selectedUser.recent_security_events.length > 0 && (
                  <Card className="md:col-span-2">
                    <CardHeader className="pb-2">
                      <CardTitle className="text-sm flex items-center gap-2">
                        <Shield className="w-4 h-4 text-cyan-400" />
                        Recent Security Events
                      </CardTitle>
                    </CardHeader>
                    <CardContent>
                      <div className="space-y-2 max-h-64 overflow-y-auto">
                        {selectedUser.recent_security_events.map((evt) => (
                          <div
                            key={evt.id}
                            className={`flex items-center justify-between px-3 py-2 rounded-lg ${
                              evt.is_resolved ? 'bg-navy-700/20' : 'bg-navy-700/40 border border-navy-500/30'
                            }`}
                          >
                            <div className="flex items-center gap-3 flex-1 min-w-0">
                              <Badge
                                variant={
                                  evt.severity === 'critical' ? 'error' :
                                  evt.severity === 'high' ? 'warning' :
                                  evt.severity === 'medium' ? 'warning' :
                                  'default'
                                }
                                className={
                                  evt.severity === 'critical' ? 'bg-red-600/30 border-red-500' :
                                  evt.severity === 'high' ? 'bg-orange-500/30 border-orange-500' :
                                  ''
                                }
                              >
                                {evt.severity}
                              </Badge>
                              <div className="flex-1 min-w-0">
                                <p className="text-xs text-white font-medium capitalize truncate">
                                  {evt.event_type.replace(/_/g, ' ')}
                                </p>
                                {evt.description && (
                                  <p className="text-[10px] text-gray-400 truncate">{evt.description}</p>
                                )}
                              </div>
                            </div>
                            <div className="flex items-center gap-2 ml-2 flex-shrink-0">
                              {evt.is_resolved ? (
                                <Badge variant="success" className="text-[10px]">Resolved</Badge>
                              ) : (
                                <Badge variant="warning" className="text-[10px]">Open</Badge>
                              )}
                              <span className="text-[10px] text-gray-500 w-16 text-right">
                                {evt.created_at ? formatTimeAgo(evt.created_at) : 'N/A'}
                              </span>
                            </div>
                          </div>
                        ))}
                      </div>
                    </CardContent>
                  </Card>
                )}

                {/* Resources */}
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-sm flex items-center gap-2">
                      <MessageSquare className="w-4 h-4 text-cyan-400" />
                      Resources
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-3 text-sm">
                    <div className="flex justify-between">
                      <span className="text-gray-400">Conversations</span>
                      <span className="text-white font-bold">{selectedUser.conversations_count}</span>
                    </div>
                    {Object.entries(selectedUser.resources_accessed || {}).map(([resource, count]) => (
                      <div key={resource} className="flex justify-between">
                        <span className="text-gray-400 capitalize">{resource.replace(/_/g, ' ')}</span>
                        <span className="text-white">{count}</span>
                      </div>
                    ))}
                  </CardContent>
                </Card>

                {/* Most Used Endpoints */}
                {selectedUser.most_used_endpoints.length > 0 && (
                  <Card className="md:col-span-2">
                    <CardHeader className="pb-2">
                      <CardTitle className="text-sm flex items-center gap-2">
                        <BarChart3 className="w-4 h-4 text-cyan-400" />
                        Most Used Endpoints
                      </CardTitle>
                    </CardHeader>
                    <CardContent>
                      <div className="space-y-2">
                        {selectedUser.most_used_endpoints.slice(0, 5).map((ep, idx) => (
                          <div key={idx} className="flex items-center gap-4">
                            <code className="text-xs text-cyan-300 bg-navy-700/50 px-2 py-1 rounded flex-1 truncate">
                              {ep.endpoint}
                            </code>
                            <div className="w-32 h-2 bg-navy-700/50 rounded-full overflow-hidden">
                              <div
                                className="h-full bg-gradient-to-r from-cyan-500 to-blue-500 rounded-full"
                                style={{ width: `${ep.percentage}%` }}
                              ></div>
                            </div>
                            <span className="text-sm text-white w-16 text-right">{ep.count}</span>
                          </div>
                        ))}
                      </div>
                    </CardContent>
                  </Card>
                )}

                {/* Recent IPs */}
                {selectedUser.recent_ips.length > 0 && (
                  <Card className="md:col-span-2">
                    <CardHeader className="pb-2">
                      <CardTitle className="text-sm flex items-center gap-2">
                        <Globe className="w-4 h-4 text-cyan-400" />
                        Recent IP Addresses
                      </CardTitle>
                    </CardHeader>
                    <CardContent>
                      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                        {selectedUser.recent_ips.slice(0, 6).map((ip, idx) => (
                          <div key={idx} className="flex items-center justify-between bg-navy-700/30 px-3 py-2 rounded-lg">
                            <code className="text-sm text-cyan-300 font-mono">{ip.ip_address}</code>
                            <div className="text-right">
                              <p className="text-xs text-gray-400">{ip.request_count} requests</p>
                              <p className="text-xs text-gray-500">{formatTimeAgo(ip.last_used)}</p>
                            </div>
                          </div>
                        ))}
                      </div>
                    </CardContent>
                  </Card>
                )}

                {/* Devices & Browsers */}
                {(selectedUser.browsers_used.length > 0 || selectedUser.devices_used.length > 0) && (
                  <Card className="md:col-span-2">
                    <CardHeader className="pb-2">
                      <CardTitle className="text-sm flex items-center gap-2">
                        <Monitor className="w-4 h-4 text-cyan-400" />
                        Devices & Browsers
                      </CardTitle>
                    </CardHeader>
                    <CardContent>
                      <div className="flex flex-wrap gap-2">
                        {selectedUser.browsers_used.map((browser, idx) => (
                          <Badge key={`browser-${idx}`} variant="default">{browser}</Badge>
                        ))}
                        {selectedUser.devices_used.map((device, idx) => (
                          <Badge key={`device-${idx}`} variant="warning">{device}</Badge>
                        ))}
                      </div>
                    </CardContent>
                  </Card>
                )}

                {/* Recent Conversations */}
                {selectedUser.recent_conversations && selectedUser.recent_conversations.length > 0 && (
                  <Card className="md:col-span-2">
                    <CardHeader className="pb-2">
                      <CardTitle className="text-sm flex items-center gap-2">
                        <MessageSquare className="w-4 h-4 text-cyan-400" />
                        Recent Conversations ({selectedUser.conversations_count})
                      </CardTitle>
                    </CardHeader>
                    <CardContent>
                      <div className="space-y-3 max-h-64 overflow-y-auto">
                        {selectedUser.recent_conversations.slice(0, 10).map((conv) => (
                          <div key={conv.id} className="flex items-start justify-between bg-navy-700/30 px-3 py-2 rounded-lg">
                            <div className="flex-1 min-w-0">
                              <div className="flex items-center gap-2">
                                <p className="text-sm text-white font-medium truncate">{conv.title}</p>
                                {conv.is_pinned && <Badge variant="warning">Pinned</Badge>}
                                {conv.is_archived && <Badge variant="default">Archived</Badge>}
                              </div>
                              {conv.last_message_preview && (
                                <p className="text-xs text-gray-400 mt-1 truncate">{conv.last_message_preview}</p>
                              )}
                            </div>
                            <div className="text-right ml-3 flex-shrink-0">
                              <p className="text-xs text-cyan-400">{conv.message_count} msgs</p>
                              <p className="text-xs text-gray-500">{conv.updated_at ? formatTimeAgo(conv.updated_at) : 'N/A'}</p>
                            </div>
                          </div>
                        ))}
                      </div>
                    </CardContent>
                  </Card>
                )}

                {/* Recent Activity Log */}
                {selectedUser.recent_activity && selectedUser.recent_activity.length > 0 && (
                  <Card className="md:col-span-2">
                    <CardHeader className="pb-2">
                      <CardTitle className="text-sm flex items-center gap-2">
                        <Activity className="w-4 h-4 text-cyan-400" />
                        Recent Activity Log
                      </CardTitle>
                    </CardHeader>
                    <CardContent>
                      <div className="space-y-2 max-h-80 overflow-y-auto">
                        {selectedUser.recent_activity.slice(0, 20).map((act) => (
                          <div key={act.id} className="flex items-center justify-between bg-navy-700/30 px-3 py-2 rounded-lg text-xs">
                            <div className="flex items-center gap-3 flex-1 min-w-0">
                              <Badge variant={
                                act.method === 'GET' ? 'default' :
                                act.method === 'POST' ? 'success' :
                                act.method === 'PUT' ? 'warning' :
                                act.method === 'DELETE' ? 'error' :
                                'default'
                              }>
                                {act.method}
                              </Badge>
                              <code className="text-cyan-300 truncate flex-1">{act.endpoint}</code>
                              {act.resource_type && (
                                <span className="text-gray-500">
                                  {act.resource_type}: {act.resource_id}
                                </span>
                              )}
                            </div>
                            <div className="flex items-center gap-3 ml-3 flex-shrink-0">
                              <Badge variant={
                                act.status_code && act.status_code >= 200 && act.status_code < 300 ? 'success' :
                                act.status_code && act.status_code >= 400 ? 'error' :
                                'default'
                              }>
                                {act.status_code || '?'}
                              </Badge>
                              {act.response_time_ms && (
                                <span className="text-gray-500 w-12 text-right">{act.response_time_ms}ms</span>
                              )}
                              <span className="text-gray-500 w-20 text-right">
                                {act.created_at ? formatTimeAgo(act.created_at) : 'N/A'}
                              </span>
                            </div>
                          </div>
                        ))}
                      </div>
                    </CardContent>
                  </Card>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
