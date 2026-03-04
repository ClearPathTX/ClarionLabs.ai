import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  X, Check, ChevronRight, Shield, Link2, Users,
  RefreshCw, CreditCard, UserCheck, Activity, Sparkles,
} from 'lucide-react'
import { saasApi } from '../../services/saasApi'
import type { OnboardingDashboardStatus, OnboardingChecklistItem } from '../../services/saasApi'

const STEP_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  account_created: UserCheck,
  baa_accepted: Shield,
  platform_connected: Link2,
  team_invited: Users,
  first_sync_completed: RefreshCw,
  subscription_active: CreditCard,
}

interface OnboardingChecklistProps {
  onDismiss: () => void
  onStartTour?: () => void
}

export const OnboardingChecklist = ({ onDismiss, onStartTour }: OnboardingChecklistProps) => {
  const navigate = useNavigate()
  const [data, setData] = useState<OnboardingDashboardStatus | null>(null)
  const [loading, setLoading] = useState(true)
  const [dismissing, setDismissing] = useState(false)

  useEffect(() => {
    loadStatus()
  }, [])

  const loadStatus = async () => {
    try {
      const status = await saasApi.getOnboardingDashboardStatus()
      setData(status)
    } catch {
      // Endpoint may not exist yet
    } finally {
      setLoading(false)
    }
  }

  const handleDismiss = async () => {
    setDismissing(true)
    try {
      await saasApi.dismissOnboardingDashboard()
    } catch {
      // Silently fail
    }
    onDismiss()
  }

  if (loading || !data) return null

  const { checklist, progress_percent, all_complete, integration_health } = data
  const completedCount = checklist.filter(i => i.completed).length
  const hasHealth = integration_health.total_accounts > 0

  return (
    <div className={`relative overflow-hidden rounded-2xl border transition-all duration-500 ${
      all_complete
        ? 'bg-gradient-to-br from-emerald-900/30 via-navy-800/50 to-navy-900/50 border-emerald-500/30'
        : 'bg-gradient-to-br from-navy-800/60 via-navy-900/40 to-navy-800/60 border-navy-600/30'
    }`}>
      {/* Subtle glow effect */}
      <div className={`absolute -top-24 -right-24 w-48 h-48 rounded-full blur-3xl pointer-events-none ${
        all_complete ? 'bg-emerald-500/10' : 'bg-cyan-500/8'
      }`} />

      {/* Header */}
      <div className="relative px-6 py-4 border-b border-navy-600/30">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className={`w-9 h-9 rounded-xl flex items-center justify-center ${
              all_complete
                ? 'bg-emerald-500/20'
                : 'bg-gradient-to-br from-cyan-500/20 to-blue-500/20'
            }`}>
              {all_complete
                ? <Sparkles className="w-5 h-5 text-emerald-400" />
                : <Activity className="w-5 h-5 text-cyan-400" />
              }
            </div>
            <div>
              <h3 className="text-sm font-bold text-white tracking-wide">
                {all_complete ? 'Setup Complete' : 'Setup Progress'}
              </h3>
              <p className="text-xs text-gray-500">
                {all_complete
                  ? 'Your workspace is ready to go'
                  : `${completedCount} of ${checklist.length} steps completed`
                }
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {/* Progress percentage */}
            <span className={`text-sm font-bold tabular-nums ${
              all_complete ? 'text-emerald-400' : 'text-cyan-400'
            }`}>
              {progress_percent}%
            </span>
            <button
              onClick={handleDismiss}
              disabled={dismissing}
              className="p-1.5 rounded-lg text-gray-500 hover:text-gray-300 hover:bg-navy-700/50 transition-colors"
              title="Dismiss"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Progress bar */}
        <div className="mt-3 h-1.5 bg-navy-700/80 rounded-full overflow-hidden">
          <div
            className={`h-full rounded-full transition-all duration-700 ease-out ${
              all_complete
                ? 'bg-gradient-to-r from-emerald-500 to-green-400'
                : 'bg-gradient-to-r from-cyan-500 to-blue-500'
            }`}
            style={{ width: `${progress_percent}%` }}
          />
        </div>
      </div>

      {/* Checklist items */}
      <div className="px-4 py-3 grid grid-cols-1 md:grid-cols-2 gap-2">
        {checklist.map((item) => (
          <ChecklistItem
            key={item.id}
            item={item}
            onNavigate={(url) => {
              // Intercept "explore dashboard" step to launch the product tour
              if (item.id === 'explore_dashboard' && onStartTour) {
                onStartTour()
                return
              }
              navigate(url)
            }}
          />
        ))}
      </div>

      {/* Integration health bar */}
      {hasHealth && (
        <div className="px-6 py-3 border-t border-navy-600/20">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-4">
              <span className="text-xs font-medium text-gray-500 uppercase tracking-wider">
                Integration Health
              </span>
              <div className="flex items-center gap-3">
                {integration_health.healthy > 0 && (
                  <HealthDot color="emerald" count={integration_health.healthy} label="Healthy" />
                )}
                {integration_health.warning > 0 && (
                  <HealthDot color="amber" count={integration_health.warning} label="Warning" />
                )}
                {integration_health.stale > 0 && (
                  <HealthDot color="orange" count={integration_health.stale} label="Stale" />
                )}
                {integration_health.failing > 0 && (
                  <HealthDot color="red" count={integration_health.failing} label="Failing" />
                )}
              </div>
            </div>
            <button
              onClick={() => navigate('/saas/sync')}
              className="text-xs text-gray-500 hover:text-cyan-400 transition-colors flex items-center gap-1"
            >
              View details <ChevronRight className="w-3 h-3" />
            </button>
          </div>
        </div>
      )}
    </div>
  )
}


const ChecklistItem = ({
  item,
  onNavigate,
}: {
  item: OnboardingChecklistItem
  onNavigate: (url: string) => void
}) => {
  const Icon = STEP_ICONS[item.id] || Check

  if (item.completed) {
    return (
      <div className="flex items-center gap-3 px-3 py-2.5 rounded-xl bg-navy-800/20">
        <div className="w-8 h-8 rounded-lg bg-emerald-500/15 flex items-center justify-center shrink-0">
          <Check className="w-4 h-4 text-emerald-400" />
        </div>
        <div className="flex-1 min-w-0">
          <div className="text-xs font-medium text-gray-500 line-through truncate">{item.title}</div>
          <div className="text-[10px] text-gray-600 truncate">{item.description}</div>
        </div>
      </div>
    )
  }

  return (
    <div
      className="flex items-center gap-3 px-3 py-2.5 rounded-xl bg-navy-800/40 border border-navy-600/20 hover:border-cyan-500/25 transition-colors group cursor-pointer"
      onClick={() => item.action_url && onNavigate(item.action_url)}
    >
      <div className="w-8 h-8 rounded-lg bg-cyan-500/10 group-hover:bg-cyan-500/15 flex items-center justify-center shrink-0 transition-colors">
        <Icon className="w-4 h-4 text-cyan-400" />
      </div>
      <div className="flex-1 min-w-0">
        <div className="text-xs font-semibold text-gray-200 truncate">{item.title}</div>
        <div className="text-[10px] text-gray-500 truncate">{item.description}</div>
      </div>
      {item.action_url && (
        <ChevronRight className="w-3.5 h-3.5 text-gray-600 group-hover:text-cyan-400 shrink-0 transition-colors" />
      )}
    </div>
  )
}


const HealthDot = ({
  color,
  count,
  label,
}: {
  color: 'emerald' | 'amber' | 'orange' | 'red'
  count: number
  label: string
}) => {
  const dotColors = {
    emerald: 'bg-emerald-400',
    amber: 'bg-amber-400',
    orange: 'bg-orange-400',
    red: 'bg-red-400',
  }
  const textColors = {
    emerald: 'text-emerald-400',
    amber: 'text-amber-400',
    orange: 'text-orange-400',
    red: 'text-red-400',
  }

  return (
    <div className="flex items-center gap-1.5" title={label}>
      <div className={`w-2 h-2 rounded-full ${dotColors[color]}`} />
      <span className={`text-xs font-medium tabular-nums ${textColors[color]}`}>{count}</span>
    </div>
  )
}
