import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { Database, BarChart3, MessageSquare, Zap, Calendar, Clock, FileText, Megaphone, Users, MessagesSquare, Search, CheckSquare, Globe, Video, Facebook, Shield, Phone, Activity, Send, RefreshCw, Brain, TrendingUp } from 'lucide-react'
import { ProfileButton } from '../components/ProfileButton'
import NotificationBell from '../components/NotificationBell'
import { authApi } from '../services/authApi'

export const Home = () => {
  const navigate = useNavigate()
  const [currentTime, setCurrentTime] = useState(new Date())
  const [user, setUser] = useState(authApi.getUser())

  useEffect(() => {
    const timer = setInterval(() => {
      setCurrentTime(new Date())
    }, 1000)

    return () => clearInterval(timer)
  }, [])

  // Refresh user data from backend on mount
  useEffect(() => {
    const refreshUser = async () => {
      try {
        const freshUser = await authApi.getCurrentUser()
        authApi.setUser(freshUser)
        setUser(freshUser)
      } catch (err) {
        console.error('Failed to refresh user:', err)
      }
    }
    refreshUser()
  }, [])

  // Check if user is a rep (they see limited modules)
  const isRep = authApi.isRep()

  // Check if user is media_generator (only sees Media Generator and Meta Dashboard)
  const isMediaGenerator = authApi.isMediaGenerator()

  // Define all available modules organized by category
  const moduleCategories = {
    ai: {
      label: 'AI Intelligence',
      color: 'cyan',
      modules: [
        {
          id: 'analyst',
          title: 'AI Analyst',
          description: 'Conversational AI for instant insights',
          icon: MessageSquare,
          path: '/analyst',
          gradient: 'from-cyan-500 to-blue-600',
          requiresAdmin: true,
        },
      ]
    },
    analytics: {
      label: 'Analytics & Data',
      color: 'green',
      modules: [
        {
          id: 'dashboard',
          title: 'Google Analytics',
          description: 'Real-time KPIs & metrics',
          icon: BarChart3,
          path: '/dashboard',
          gradient: 'from-emerald-500 to-teal-600',
          requiresAdmin: false,
        },
        {
          id: 'crm',
          title: 'CRM',
          description: 'Leads & call tracking',
          icon: Users,
          path: '/crm',
          gradient: 'from-pink-500 to-rose-600',
          requiresAdmin: false,
          repAccessible: true,
        },
        {
          id: 'database',
          title: 'Database',
          description: 'Explore & query data',
          icon: Database,
          path: '/database',
          gradient: 'from-blue-500 to-indigo-600',
          requiresAdmin: true,
        },
        {
          id: 'meta-dashboard',
          title: 'Meta Ads',
          description: 'Facebook & Instagram analytics',
          icon: Facebook,
          path: '/meta-dashboard',
          gradient: 'from-blue-600 to-indigo-700',
          requiresAdmin: true,
        },
        {
          id: 'ctm-dashboard',
          title: 'CTM Dashboard',
          description: 'Call tracking metrics & analytics',
          icon: Phone,
          path: '/ctm-dashboard',
          gradient: 'from-cyan-500 to-teal-600',
          requiresAdmin: false,
        },
        {
          id: 'synth-report',
          title: 'SynthReport',
          description: 'Unified performance dashboard',
          icon: TrendingUp,
          path: '/synth-report',
          gradient: 'from-violet-500 to-purple-700',
          requiresAdmin: false,
        },
        {
          id: 'ben',
          title: 'B.E.N.',
          description: 'Benefits Eligibility Navigator',
          icon: Shield,
          path: '/ben',
          gradient: 'from-green-500 to-emerald-600',
          requiresAdmin: false,
          repAccessible: true,
        },
        {
          id: 'activity',
          title: 'Activity',
          description: 'User activity & security',
          icon: Activity,
          path: '/activity',
          gradient: 'from-indigo-500 to-purple-600',
          requiresAdmin: true,
        },
        {
          id: 'rep-monitor',
          title: 'Rep Monitor',
          description: 'Real-time dialer statistics',
          icon: Phone,
          path: '/rep-monitor',
          gradient: 'from-yellow-500 to-orange-600',
          requiresAdmin: true,
        },
        {
          id: 'sync-monitor',
          title: 'Sync Monitor',
          description: 'Cross-org sync health',
          icon: RefreshCw,
          path: '/sync-monitor',
          gradient: 'from-purple-500 to-pink-600',
          requiresAdmin: true,
        },
      ]
    },
    content: {
      label: 'Content & Marketing',
      color: 'purple',
      modules: [
        {
          id: 'blogpost',
          title: 'Blog Writer',
          description: 'AI content generation',
          icon: FileText,
          path: '/blogpost',
          gradient: 'from-purple-500 to-fuchsia-600',
          requiresAdmin: true,
        },
        {
          id: 'googleads',
          title: 'Google Ads',
          description: 'Sitelinks generator',
          icon: Megaphone,
          path: '/googleads',
          gradient: 'from-orange-500 to-amber-500',
          requiresAdmin: true,
        },
        {
          id: 'prospector',
          title: 'Prospector',
          description: 'Find business leads',
          icon: Search,
          path: '/prospector',
          gradient: 'from-teal-500 to-cyan-600',
          requiresAdmin: true,
        },
        {
          id: 'media-generator',
          title: 'Media Generator',
          description: 'AI-powered ad creatives',
          icon: Video,
          path: '/media-generator',
          gradient: 'from-rose-500 to-pink-600',
          requiresAdmin: true,
        },
      ]
    },
    productivity: {
      label: 'Productivity',
      color: 'amber',
      modules: [
        {
          id: 'tasks',
          title: 'Tasks',
          description: 'Team task management',
          icon: CheckSquare,
          path: '/tasks',
          gradient: 'from-amber-500 to-orange-600',
          requiresAdmin: false,
          repAccessible: true,
        },
        {
          id: 'messages',
          title: 'Messages',
          description: 'Team chat & DMs',
          icon: MessagesSquare,
          path: '/messages',
          gradient: 'from-violet-500 to-purple-600',
          requiresAdmin: false,
          repAccessible: true,
        },
        {
          id: 'website-builder',
          title: 'Sites',
          description: 'Build & deploy websites',
          icon: Globe,
          path: '/website-builder',
          gradient: 'from-lime-500 to-green-600',
          requiresAdmin: true,
        },
        {
          id: 'auto-dialer',
          title: 'Power Dialer',
          description: 'Continuous auto-dial system',
          icon: Phone,
          path: '/auto-dialer',
          gradient: 'from-orange-500 to-red-600',
          requiresAdmin: false,
          repAccessible: true, // Reps can only see this module
        },
        {
          id: 'live-coach',
          title: 'Live Call Coach',
          description: 'Real-time AI coaching during calls',
          icon: Brain,
          path: '/live-coach',
          gradient: 'from-cyan-500 to-blue-600',
          requiresAdmin: false,
          repAccessible: true,
        },
        {
          id: 'sms-inbox',
          title: 'SMS Inbox',
          description: 'Two-way lead messaging',
          icon: Send,
          path: '/sms-inbox',
          gradient: 'from-green-500 to-emerald-600',
          requiresAdmin: false,
          repAccessible: true,
        },
        {
          id: 'messenger-inbox',
          title: 'Messenger Inbox',
          description: 'Facebook Messenger leads',
          icon: Facebook,
          path: '/messenger-inbox',
          gradient: 'from-blue-600 to-indigo-700',
          requiresAdmin: false,
          repAccessible: true,
        },
      ]
    }
  }

  // Filter modules based on user role
  const isClient = authApi.isClient()
  const isRepAdmin = authApi.isRepAdmin()
  const filteredCategories = Object.entries(moduleCategories).reduce<Record<string, typeof moduleCategories.ai>>((acc, [key, category]) => {
    const filteredModules = category.modules.filter(m => {
      // Media Generator users can only see Media Generator, Meta Dashboard, and AI Analyst (Meta-only)
      if (isMediaGenerator) {
        return m.id === 'media-generator' || m.id === 'meta-dashboard' || m.id === 'analyst'
      }
      // Rep admins can see repAccessible modules + repAdminAccessible modules (e.g. SMS Inbox)
      if (isRepAdmin) {
        return ('repAccessible' in m && m.repAccessible === true) || ('repAdminAccessible' in m && m.repAdminAccessible === true)
      }
      // Regular reps can only see repAccessible modules
      if (isRep) {
        return 'repAccessible' in m && m.repAccessible === true
      }
      // Clients can't see admin-only modules
      if (isClient) {
        return !m.requiresAdmin
      }
      // Admins see everything
      return true
    })
    if (filteredModules.length > 0) {
      acc[key] = { ...category, modules: filteredModules }
    }
    return acc
  }, {})

  const formatDate = (date: Date) => {
    return date.toLocaleDateString('en-US', {
      weekday: 'long',
      year: 'numeric',
      month: 'long',
      day: 'numeric'
    })
  }

  const formatTime = (date: Date) => {
    return date.toLocaleTimeString('en-US', {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit'
    })
  }

  // Map gradient to border/glow colors
  const getThemeColors = (gradient: string) => {
    if (gradient.includes('cyan') || gradient.includes('blue')) return { border: 'group-hover:border-cyan-400/50', shadow: 'group-hover:shadow-cyan-500/20' }
    if (gradient.includes('emerald') || gradient.includes('teal')) return { border: 'group-hover:border-emerald-400/50', shadow: 'group-hover:shadow-emerald-500/20' }
    if (gradient.includes('pink') || gradient.includes('rose')) return { border: 'group-hover:border-pink-400/50', shadow: 'group-hover:shadow-pink-500/20' }
    if (gradient.includes('purple') || gradient.includes('fuchsia') || gradient.includes('violet')) return { border: 'group-hover:border-purple-400/50', shadow: 'group-hover:shadow-purple-500/20' }
    if (gradient.includes('orange') || gradient.includes('amber')) return { border: 'group-hover:border-orange-400/50', shadow: 'group-hover:shadow-orange-500/20' }
    if (gradient.includes('lime') || gradient.includes('green')) return { border: 'group-hover:border-green-400/50', shadow: 'group-hover:shadow-green-500/20' }
    return { border: 'group-hover:border-cyan-400/50', shadow: 'group-hover:shadow-cyan-500/20' }
  }

  // Hexagon Card Component
  const HexCard = ({ module }: {
    module: typeof moduleCategories.ai.modules[0],
  }) => {
    const Icon = module.icon
    const theme = getThemeColors(module.gradient)

    return (
      <div
        className="group cursor-pointer"
        onClick={() => navigate(module.path)}
        role="button"
        tabIndex={0}
        aria-label={module.title}
        data-module-id={module.id}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            navigate(module.path)
          }
        }}
      >
        {/* Hexagon container */}
        <div className="relative w-36 sm:w-44 h-40 sm:h-48 transition-transform duration-300 group-hover:scale-105">
          {/* Outer glow on hover */}
          <div
            className={`absolute inset-0 bg-gradient-to-br ${module.gradient} opacity-0 group-hover:opacity-30 blur-xl transition-opacity duration-300`}
            style={{ clipPath: 'polygon(50% 0%, 100% 25%, 100% 75%, 50% 100%, 0% 75%, 0% 25%)' }}
          />

          {/* Hexagon shape */}
          <div
            className={`absolute inset-0 bg-gradient-to-br from-navy-800 via-navy-900 to-black border-2 border-navy-600/50 ${theme.border} transition-colors duration-300`}
            style={{ clipPath: 'polygon(50% 0%, 100% 25%, 100% 75%, 50% 100%, 0% 75%, 0% 25%)' }}
          >
            {/* Inner gradient overlay */}
            <div
              className={`absolute inset-0 bg-gradient-to-br ${module.gradient} opacity-0 group-hover:opacity-15 transition-opacity duration-300`}
            />

            {/* Content */}
            <div className="absolute inset-0 flex flex-col items-center justify-center p-4 text-center">
              {/* Icon */}
              <div className="relative mb-3">
                <div className={`relative w-14 h-14 rounded-2xl bg-gradient-to-br ${module.gradient} flex items-center justify-center shadow-lg ${theme.shadow} transition-shadow duration-300`}>
                  <Icon className="w-7 h-7 text-white" />
                </div>
              </div>

              {/* Title */}
              <h3 className="text-sm font-bold text-white mb-1">
                {module.title}
              </h3>

              {/* Description */}
              <p className="text-xs text-gray-400 group-hover:text-gray-300 transition-colors duration-300 leading-tight px-2">
                {module.description}
              </p>
            </div>

            {/* Top accent line on hover */}
            <div className={`absolute top-4 left-1/2 -translate-x-1/2 w-8 h-0.5 bg-gradient-to-r ${module.gradient} opacity-0 group-hover:opacity-100 transition-opacity duration-300`} />
          </div>
        </div>
      </div>
    )
  }

  // Hero Hexagon for AI Analyst (larger)
  const HeroHexCard = ({ module }: { module: typeof moduleCategories.ai.modules[0] }) => {
    const Icon = module.icon

    return (
      <div
        className="group cursor-pointer"
        onClick={() => navigate(module.path)}
        role="button"
        tabIndex={0}
        aria-label={module.title}
        data-module-id={module.id}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            navigate(module.path)
          }
        }}
      >
        {/* Large Hexagon container */}
        <div className="relative w-72 h-80 mx-auto transition-transform duration-300 group-hover:scale-105">
          {/* Subtle outer glow */}
          <div
            className="absolute inset-0 bg-gradient-to-br from-cyan-500 via-blue-500 to-purple-600 opacity-20 blur-2xl"
            style={{ clipPath: 'polygon(50% 0%, 100% 25%, 100% 75%, 50% 100%, 0% 75%, 0% 25%)' }}
          />

          {/* Inner hexagon */}
          <div
            className="absolute inset-1 bg-gradient-to-br from-navy-800 via-navy-900 to-black border-2 border-cyan-500/30 group-hover:border-cyan-400/60 transition-colors duration-300"
            style={{ clipPath: 'polygon(50% 0%, 100% 25%, 100% 75%, 50% 100%, 0% 75%, 0% 25%)' }}
          >
            {/* Animated gradient background */}
            <div className="absolute inset-0 bg-gradient-to-br from-cyan-500/5 via-blue-500/5 to-purple-500/5 group-hover:from-cyan-500/10 group-hover:via-blue-500/10 group-hover:to-purple-500/10 transition-all duration-300" />

            {/* Content */}
            <div className="absolute inset-0 flex flex-col items-center justify-center p-6 text-center">
              {/* Icon with glow */}
              <div className="relative mb-4">
                <div className="absolute inset-0 bg-gradient-to-br from-cyan-500 to-blue-600 blur-xl opacity-40 scale-150" />
                <div className="relative w-20 h-20 rounded-3xl bg-gradient-to-br from-cyan-500 via-blue-500 to-purple-600 flex items-center justify-center shadow-xl shadow-cyan-500/30 border border-white/10">
                  <Icon className="w-10 h-10 text-white" />
                </div>
                              </div>

              {/* Title */}
              <h3 className="text-xl font-black text-transparent bg-gradient-to-r from-cyan-300 via-blue-300 to-purple-300 bg-clip-text mb-2">
                {module.title}
              </h3>

              {/* Description */}
              <p className="text-sm text-gray-400 group-hover:text-gray-300 transition-colors duration-300 leading-relaxed">
                {module.description}
              </p>

              {/* Status indicator */}
              <div className="mt-4 flex items-center gap-2 px-4 py-1.5 bg-cyan-500/10 rounded-full border border-cyan-500/20">
                <div className="w-2 h-2 bg-cyan-400 rounded-full animate-pulse" />
                <span className="text-xs font-medium text-cyan-300">Claude Powered</span>
              </div>
            </div>

            {/* Corner decorations */}
            <div className="absolute top-6 left-1/2 -translate-x-1/2 w-16 h-0.5 bg-gradient-to-r from-transparent via-cyan-500/50 to-transparent" />
            <div className="absolute bottom-6 left-1/2 -translate-x-1/2 w-16 h-0.5 bg-gradient-to-r from-transparent via-cyan-500/50 to-transparent" />
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen hexagon-bg relative overflow-hidden">
      {/* Static background elements - no animation */}
      <div className="absolute inset-0 overflow-hidden pointer-events-none">
        <div className="absolute top-20 -left-20 w-96 h-96 bg-cyan-500/5 rounded-full blur-3xl" />
        <div className="absolute bottom-20 -right-20 w-96 h-96 bg-blue-500/5 rounded-full blur-3xl" />
        <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[800px] h-[800px] bg-purple-500/3 rounded-full blur-3xl" />
      </div>

      {/* Top Bar */}
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-50 relative shadow-lg shadow-cyan-500/5">
        <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/30 to-transparent" />

        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-4">
            <div className="relative group">
              <div className="absolute -inset-1 bg-gradient-to-r from-cyan-500 to-blue-600 rounded-xl opacity-30 group-hover:opacity-50 blur transition duration-300" />
              <img src="/clearpath-logo.png" alt="ClarionLabs.AI Logo" className="relative h-11 w-11 object-contain" />
            </div>
            <div className="flex flex-col">
              <h1 className="text-2xl font-bold text-transparent bg-gradient-to-r from-white via-cyan-100 to-blue-100 bg-clip-text">
                ClarionLabs.AI
              </h1>
              <p className="text-xs text-cyan-500/70 font-medium">Marketing Intelligence Platform</p>
            </div>
          </div>

          {/* Date & Time Display */}
          <div className="hidden lg:flex items-center gap-8">
            <div className="flex items-center gap-2.5 px-4 py-2 bg-navy-800/50 rounded-lg border border-navy-600/30 backdrop-blur-sm">
              <Calendar className="w-4 h-4 text-cyan-400" />
              <span className="text-sm text-gray-300 font-medium">{formatDate(currentTime)}</span>
            </div>
            <div className="flex items-center gap-2.5 px-4 py-2 bg-navy-800/50 rounded-lg border border-navy-600/30 backdrop-blur-sm">
              <Clock className="w-4 h-4 text-cyan-400" />
              <span className="text-sm font-mono text-gray-300 font-medium">{formatTime(currentTime)}</span>
            </div>
          </div>

          <div className="flex items-center gap-4">
            <NotificationBell />
            <ProfileButton />
          </div>
        </div>

        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent" />
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-6 py-8 relative">
        {/* Welcome Section */}
        <div className="mb-8 text-center">
          <div className="flex items-center justify-center gap-4 mb-6">
            <div className="h-px w-16 bg-gradient-to-r from-transparent via-cyan-500/60 to-cyan-500" />
            <Zap className="w-8 h-8 text-cyan-400" />
            <h2 className="text-5xl md:text-6xl font-black text-transparent bg-gradient-to-r from-white via-cyan-200 to-blue-200 bg-clip-text tracking-tight">
              Command Center
            </h2>
            <Zap className="w-8 h-8 text-cyan-400" />
            <div className="h-px w-16 bg-gradient-to-l from-cyan-500 via-cyan-500/60 to-transparent" />
          </div>

          {user?.full_name && (
            <div className="inline-flex items-center gap-3 px-5 py-2.5 bg-gradient-to-r from-cyan-500/10 via-blue-500/10 to-cyan-500/10 border border-cyan-400/30 rounded-full backdrop-blur-md">
              <div className="w-2 h-2 bg-cyan-400 rounded-full animate-pulse" />
              <span className="text-cyan-200 text-sm">Logged in as</span>
              <span className="text-white font-bold text-sm">{user.full_name}</span>
            </div>
          )}

          {/* Mobile Date/Time */}
          <div className="flex md:hidden items-center justify-center gap-4 mt-4 text-sm text-gray-400">
            <div className="flex items-center gap-2">
              <Calendar className="w-4 h-4 text-cyan-500" />
              <span>{currentTime.toLocaleDateString()}</span>
            </div>
            <div className="flex items-center gap-2">
              <Clock className="w-4 h-4 text-cyan-500" />
              <span className="font-mono">{formatTime(currentTime)}</span>
            </div>
          </div>
        </div>

        {/* Hero AI Analyst Card - Only show if user has access */}
        {filteredCategories.ai && (
          <div className="mb-12">
            <HeroHexCard module={filteredCategories.ai.modules[0]} />
          </div>
        )}

        {/* Honeycomb Grid - Other modules */}
        <div className="space-y-8">
          {Object.entries(filteredCategories).filter(([key]) => key !== 'ai').map(([categoryKey, category]) => (
            <div key={categoryKey} className="relative">
              {/* Category Label */}
              <div className="flex items-center justify-center gap-4 mb-6">
                <div className="h-px flex-1 max-w-[100px] bg-gradient-to-r from-transparent to-navy-600" />
                <h3 className="text-sm font-semibold text-gray-500 uppercase tracking-wider">
                  {category.label}
                </h3>
                <div className="h-px flex-1 max-w-[100px] bg-gradient-to-l from-transparent to-navy-600" />
              </div>

              {/* Honeycomb row */}
              <div className="flex flex-wrap justify-center gap-2 sm:gap-4 md:gap-2">
                {category.modules.map((module) => (
                  <HexCard
                    key={module.id}
                    module={module}
                  />
                ))}
              </div>
            </div>
          ))}
        </div>

        {/* Bottom decoration */}
        <div className="mt-16 flex items-center justify-center gap-3 opacity-40">
          <div className="w-2 h-2 rounded-full bg-cyan-500" />
          <div className="w-1.5 h-1.5 rounded-full bg-blue-500" />
          <div className="w-1 h-1 rounded-full bg-purple-500" />
        </div>
      </main>

          </div>
  )
}
