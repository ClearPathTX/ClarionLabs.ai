import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { MessageSquare, BarChart3, Facebook, RefreshCw, Zap, Calendar, Clock, Shield, Video, Compass, TrendingUp, Phone, Users } from 'lucide-react'
import { saasApi } from '../../services/saasApi'
import type { SaaSUser } from '../../services/saasApi'
import { useCallback } from 'react'
import { SaaSProfileButton } from '../../components/saas/SaaSProfileButton'
import { TrialBanner } from '../../components/saas/TrialBanner'
import { LockedNavCard } from '../../components/saas/FeatureGate'
import { OnboardingWizard } from '../../components/saas/OnboardingWizard'
import { OnboardingChecklist } from '../../components/saas/OnboardingChecklist'
import { ProductTour, getDashboardTourSteps, isTourCompleted, syncTourStatus } from '../../components/saas/ProductTour'
import { ContextualTooltip } from '../../components/saas/ContextualTooltip'
import { ClarionMark } from '../../components/brand/ClarionMark'

export const SaaSDashboard = () => {
  const navigate = useNavigate()
  const [currentTime, setCurrentTime] = useState(new Date())
  const [user, setUser] = useState<SaaSUser | null>(null)
  const [loading, setLoading] = useState(true)
  const [showOnboarding, setShowOnboarding] = useState(false)
  const [showChecklist, setShowChecklist] = useState(false)
  const [features, setFeatures] = useState<string[]>([])
  const [showTour, setShowTour] = useState(false)

  useEffect(() => {
    const timer = setInterval(() => {
      setCurrentTime(new Date())
    }, 1000)
    return () => clearInterval(timer)
  }, [])

  useEffect(() => {
    loadData()
  }, [])

  const handleTourCompleted = useCallback((tourId: string) => {
    saasApi.markTourCompleted(tourId).catch(() => {})
  }, [])

  const loadData = async () => {
    try {
      const profileData = await saasApi.getProfile()
      setUser(profileData)

      // Sync tour status from backend → localStorage
      const toursCompleted = await syncTourStatus(() => saasApi.getTourStatus())
      // Auto-trigger dashboard tour for first-time users
      if (!toursCompleted.dashboard && !isTourCompleted('dashboard')) {
        setTimeout(() => setShowTour(true), 1500)
      }

      // Check onboarding dashboard status (data-driven checklist)
      try {
        const dashboardStatus = await saasApi.getOnboardingDashboardStatus()
        if (dashboardStatus.show_onboarding) {
          setShowChecklist(true)
        }
      } catch {
        // Endpoint may not exist yet
      }

      // Check onboarding wizard status (first-time modal)
      try {
        const onboarding = await saasApi.getOnboardingStatus()
        if (!onboarding.wizard_dismissed && onboarding.percent_complete < 100) {
          setShowOnboarding(true)
        }
      } catch {
        // Onboarding endpoint may not exist yet
      }

      // Load features
      try {
        const featureData = await saasApi.getFeatures()
        setFeatures(featureData.features || [])
      } catch {
        // Features endpoint may not exist yet
      }
    } catch (error) {
      console.error('Failed to load dashboard data:', error)
    } finally {
      setLoading(false)
    }
  }

  const hasBen = features.includes('ben') || features.includes('all')
  const hasMediaGen = features.includes('media_generator') || features.includes('all')

  // SaaS modules - limited to Analyst, Dashboard, Meta Dashboard
  const modules = [
    {
      id: 'analyst',
      title: 'Clarion',
      description: 'Conversational AI for instant insights',
      icon: MessageSquare,
      path: '/saas/analyst',
      gradient: 'from-cyan-500 to-blue-600',
      isHero: true,
    },
    {
      id: 'dashboard',
      title: 'Google Ads Dashboard',
      description: 'Real-time KPIs & metrics',
      icon: BarChart3,
      path: '/saas/analytics',
      gradient: 'from-emerald-500 to-teal-600',
    },
    {
      id: 'meta-dashboard',
      title: 'Meta Ads',
      description: 'Facebook & Instagram analytics',
      icon: Facebook,
      path: '/saas/meta',
      gradient: 'from-blue-600 to-indigo-700',
    },
    {
      id: 'sync',
      title: 'Data Sync',
      description: 'Monitor sync status & health',
      icon: RefreshCw,
      path: '/saas/sync',
      gradient: 'from-purple-500 to-pink-600',
    },
    {
      id: 'ctm-dashboard',
      title: 'CTM Dashboard',
      description: 'Call tracking metrics & analytics',
      icon: Phone,
      path: '/saas/ctm-dashboard',
      gradient: 'from-cyan-500 to-teal-600',
    },
    {
      id: 'synth-report',
      title: 'SynthReport',
      description: 'Unified performance dashboard',
      icon: TrendingUp,
      path: '/saas/synth-report',
      gradient: 'from-violet-500 to-purple-700',
    },
    {
      id: 'crm',
      title: 'CRM',
      description: 'Lead management & call tracking',
      icon: Users,
      path: '/saas/crm',
      gradient: 'from-amber-500 to-orange-600',
    },
  ]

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

  const getThemeColors = (gradient: string) => {
    if (gradient.includes('cyan') || gradient.includes('blue')) return { border: 'group-hover:border-cyan-400/50', shadow: 'group-hover:shadow-cyan-500/20' }
    if (gradient.includes('emerald') || gradient.includes('teal')) return { border: 'group-hover:border-emerald-400/50', shadow: 'group-hover:shadow-emerald-500/20' }
    if (gradient.includes('indigo')) return { border: 'group-hover:border-indigo-400/50', shadow: 'group-hover:shadow-indigo-500/20' }
    return { border: 'group-hover:border-cyan-400/50', shadow: 'group-hover:shadow-cyan-500/20' }
  }

  // Hexagon Card Component
  const HexCard = ({ module }: { module: typeof modules[0] }) => {
    const Icon = module.icon
    const theme = getThemeColors(module.gradient)

    return (
      <div
        className="group cursor-pointer"
        onClick={() => navigate(module.path)}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            navigate(module.path)
          }
        }}
      >
        <div className="relative w-44 h-48 transition-transform duration-300 group-hover:scale-105">
          <div
            className={`absolute inset-0 bg-gradient-to-br ${module.gradient} opacity-0 group-hover:opacity-30 blur-xl transition-opacity duration-300`}
            style={{ clipPath: 'polygon(50% 0%, 100% 25%, 100% 75%, 50% 100%, 0% 75%, 0% 25%)' }}
          />
          <div
            className={`absolute inset-0 bg-gradient-to-br from-navy-800 via-navy-900 to-black border-2 border-navy-600/50 ${theme.border} transition-colors duration-300`}
            style={{ clipPath: 'polygon(50% 0%, 100% 25%, 100% 75%, 50% 100%, 0% 75%, 0% 25%)' }}
          >
            <div
              className={`absolute inset-0 bg-gradient-to-br ${module.gradient} opacity-0 group-hover:opacity-15 transition-opacity duration-300`}
            />
            <div className="absolute inset-0 flex flex-col items-center justify-center p-4 text-center">
              <div className="relative mb-3">
                <div className={`relative w-14 h-14 rounded-2xl bg-gradient-to-br ${module.gradient} flex items-center justify-center shadow-lg ${theme.shadow} transition-shadow duration-300`}>
                  <Icon className="w-7 h-7 text-white" />
                </div>
              </div>
              <h3 className="text-sm font-bold text-white mb-1">{module.title}</h3>
              <p className="text-xs text-gray-400 group-hover:text-gray-300 transition-colors duration-300 leading-tight px-2">
                {module.description}
              </p>
            </div>
            <div className={`absolute top-4 left-1/2 -translate-x-1/2 w-8 h-0.5 bg-gradient-to-r ${module.gradient} opacity-0 group-hover:opacity-100 transition-opacity duration-300`} />
          </div>
        </div>
      </div>
    )
  }

  // Hero Hexagon for AI Analyst
  const HeroHexCard = ({ module }: { module: typeof modules[0] }) => {
    const Icon = module.icon

    return (
      <div
        className="group cursor-pointer"
        onClick={() => navigate(module.path)}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            navigate(module.path)
          }
        }}
      >
        <div className="relative w-72 h-80 mx-auto transition-transform duration-300 group-hover:scale-105">
          <div
            className="absolute inset-0 bg-gradient-to-br from-cyan-500 via-blue-500 to-purple-600 opacity-20 blur-2xl"
            style={{ clipPath: 'polygon(50% 0%, 100% 25%, 100% 75%, 50% 100%, 0% 75%, 0% 25%)' }}
          />
          <div
            className="absolute inset-1 bg-gradient-to-br from-navy-800 via-navy-900 to-black border-2 border-cyan-500/30 group-hover:border-cyan-400/60 transition-colors duration-300"
            style={{ clipPath: 'polygon(50% 0%, 100% 25%, 100% 75%, 50% 100%, 0% 75%, 0% 25%)' }}
          >
            <div className="absolute inset-0 bg-gradient-to-br from-cyan-500/5 via-blue-500/5 to-purple-500/5 group-hover:from-cyan-500/10 group-hover:via-blue-500/10 group-hover:to-purple-500/10 transition-all duration-300" />
            <div className="absolute inset-0 flex flex-col items-center justify-center p-6 text-center">
              <div className="relative mb-4">
                <div className="absolute inset-0 bg-gradient-to-br from-cyan-500 to-blue-600 blur-xl opacity-40 scale-150" />
                <div className="relative w-20 h-20 rounded-3xl bg-gradient-to-br from-cyan-500 via-blue-500 to-purple-600 flex items-center justify-center shadow-xl shadow-cyan-500/30 border border-white/10">
                  <Icon className="w-10 h-10 text-white" />
                </div>
              </div>
              <h3 className="text-xl font-black text-transparent bg-gradient-to-r from-cyan-300 via-blue-300 to-purple-300 bg-clip-text mb-2">
                {module.title}
              </h3>
              <p className="text-sm text-gray-400 group-hover:text-gray-300 transition-colors duration-300 leading-relaxed">
                {module.description}
              </p>
              <div className="mt-4 flex items-center gap-2 px-4 py-1.5 bg-cyan-500/10 rounded-full border border-cyan-500/20">
                <div className="w-2 h-2 bg-cyan-400 rounded-full animate-pulse" />
                <span className="text-xs font-medium text-cyan-300">AI Powered</span>
              </div>
            </div>
            <div className="absolute top-6 left-1/2 -translate-x-1/2 w-16 h-0.5 bg-gradient-to-r from-transparent via-cyan-500/50 to-transparent" />
            <div className="absolute bottom-6 left-1/2 -translate-x-1/2 w-16 h-0.5 bg-gradient-to-r from-transparent via-cyan-500/50 to-transparent" />
          </div>
        </div>
      </div>
    )
  }

  if (loading) {
    return (
      <div className="min-h-screen hexagon-bg flex items-center justify-center">
        <div className="text-center">
          <div className="w-12 h-12 border-4 border-cyan-500 border-t-transparent rounded-full animate-spin mx-auto mb-4" />
          <p className="text-gray-400">Loading...</p>
        </div>
      </div>
    )
  }

  const heroModule = modules.find(m => m.isHero)
  const otherModules = modules.filter(m => !m.isHero)

  return (
    <div className="min-h-screen hexagon-bg relative overflow-hidden">
      {/* Onboarding Wizard Modal */}
      {showOnboarding && (
        <OnboardingWizard onDismiss={() => setShowOnboarding(false)} />
      )}

      {/* Trial Banner */}
      {user && (
        <TrialBanner
          daysRemaining={user.trial_days_remaining ?? null}
          isExpired={user.is_trial_expired ?? false}
        />
      )}

      {/* Onboarding Dashboard Checklist (persistent, not modal) */}
      {showChecklist && !showOnboarding && (
        <div className="max-w-7xl mx-auto px-6 pt-4 relative z-10">
          <OnboardingChecklist onDismiss={() => setShowChecklist(false)} onStartTour={() => setShowTour(true)} />
        </div>
      )}

      {/* Product Tour */}
      {showTour && (
        <ProductTour
          steps={getDashboardTourSteps(navigate)}
          tourId="dashboard"
          onComplete={() => setShowTour(false)}
          onDismiss={() => setShowTour(false)}
          onTourCompleted={handleTourCompleted}
        />
      )}

      {/* Static background elements */}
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
              <div className="absolute -inset-1 bg-clarion-rose-soft rounded-xl opacity-40 group-hover:opacity-70 blur transition duration-300" />
              <span className="relative inline-flex"><ClarionMark size={44} /></span>
            </div>
            <div className="flex flex-col">
              <h1 className="text-2xl font-bold text-transparent bg-gradient-to-r from-white via-cyan-100 to-blue-100 bg-clip-text">
                ClarionLabs.AI
              </h1>
              <p className="text-xs text-cyan-500/70 font-medium">{user?.company_name || 'Marketing Intelligence Platform'}</p>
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

          <SaaSProfileButton onStartTour={() => setShowTour(true)} onShowChecklist={() => setShowChecklist(true)} />
        </div>

        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent" />
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-6 py-8 relative">
        {/* Welcome Section */}
        <div className="mb-8 text-center" data-tour="command-center">
          <div className="flex items-center justify-center gap-4 mb-6">
            <div className="h-px w-16 bg-gradient-to-r from-transparent via-cyan-500/60 to-cyan-500" />
            <Zap className="w-8 h-8 text-cyan-400" />
            <h2 className="text-5xl md:text-6xl font-black text-transparent bg-gradient-to-r from-white via-cyan-200 to-blue-200 bg-clip-text tracking-tight">
              Command Center
            </h2>
            <Zap className="w-8 h-8 text-cyan-400" />
            <div className="h-px w-16 bg-gradient-to-l from-cyan-500 via-cyan-500/60 to-transparent" />
          </div>

          {user?.first_name && (
            <div className="inline-flex items-center gap-3 px-5 py-2.5 bg-gradient-to-r from-cyan-500/10 via-blue-500/10 to-cyan-500/10 border border-cyan-400/30 rounded-full backdrop-blur-md">
              <div className="w-2 h-2 bg-cyan-400 rounded-full animate-pulse" />
              <span className="text-cyan-200 text-sm">Logged in as</span>
              <span className="text-white font-bold text-sm">{user.first_name} {user.last_name}</span>
            </div>
          )}

          {/* Take a Tour button */}
          {!isTourCompleted('dashboard') && !showTour && (
            <button
              onClick={() => setShowTour(true)}
              className="mt-4 inline-flex items-center gap-2 px-4 py-2 bg-cyan-500/10 hover:bg-cyan-500/20 text-cyan-300 text-sm font-medium rounded-full border border-cyan-500/25 hover:border-cyan-500/40 transition-all duration-200"
            >
              <Compass className="w-4 h-4" />
              Take a Tour
            </button>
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

        {/* Hero AI Analyst Card */}
        {heroModule && (
          <div className="mb-12" data-tour="ai-analyst">
            <HeroHexCard module={heroModule} />
          </div>
        )}

        {/* Other modules */}
        <div className="relative" data-tour="analytics-modules">
          <div className="flex items-center justify-center gap-4 mb-6">
            <div className="h-px flex-1 max-w-[100px] bg-gradient-to-r from-transparent to-navy-600" />
            <h3 className="text-sm font-semibold text-gray-500 uppercase tracking-wider flex items-center gap-1.5">
              Analytics & Data
              <ContextualTooltip text="Real-time dashboards for Google Ads, Meta Ads, and data sync status. Click any module to dive into detailed analytics." />
            </h3>
            <div className="h-px flex-1 max-w-[100px] bg-gradient-to-l from-transparent to-navy-600" />
          </div>

          <div className="flex flex-wrap justify-center gap-4 md:gap-2">
            {otherModules.map((module) => (
              <HexCard key={module.id} module={module} />
            ))}
          </div>
        </div>

        {/* Add-on Modules (visible but locked) */}
        {!hasBen || !hasMediaGen ? (
          <div className="relative mt-12">
            <div className="flex items-center justify-center gap-4 mb-6">
              <div className="h-px flex-1 max-w-[100px] bg-gradient-to-r from-transparent to-navy-600" />
              <h3 className="text-sm font-semibold text-gray-500 uppercase tracking-wider">
                Add-On Modules
              </h3>
              <div className="h-px flex-1 max-w-[100px] bg-gradient-to-l from-transparent to-navy-600" />
            </div>
            <div className="flex flex-wrap justify-center gap-4 md:gap-2">
              {!hasBen && (
                <LockedNavCard
                  title="B.E.N."
                  description="Benefits Eligibility Navigator"
                  icon={Shield}
                  gradient="from-emerald-500 to-green-600"
                />
              )}
              {!hasMediaGen && (
                <LockedNavCard
                  title="Media Generator"
                  description="AI-powered ad creative"
                  icon={Video}
                  gradient="from-rose-500 to-pink-600"
                />
              )}
            </div>
          </div>
        ) : null}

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
