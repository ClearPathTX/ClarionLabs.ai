import { useNavigate } from 'react-router-dom'
import { Clock, AlertTriangle, XCircle } from 'lucide-react'

interface TrialBannerProps {
  daysRemaining: number | null
  isExpired: boolean
  isGrace?: boolean
}

export const TrialBanner = ({ daysRemaining, isExpired, isGrace }: TrialBannerProps) => {
  const navigate = useNavigate()

  // Don't show banner if not on trial
  if (daysRemaining === null && !isExpired) return null

  // Expired (past grace period)
  if (isExpired) {
    return (
      <div className="bg-gradient-to-r from-red-900/90 to-red-800/90 border-b border-red-500/30 px-4 py-2.5">
        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <XCircle className="w-4 h-4 text-red-400 shrink-0" />
            <span className="text-sm text-red-100 font-medium">
              Your free trial has expired. Upgrade to continue using ClarionLabs.AI
            </span>
          </div>
          <button
            onClick={() => navigate('/saas/settings?tab=billing')}
            className="px-4 py-1 bg-red-500 hover:bg-red-400 text-white text-xs font-bold rounded-full transition-colors shrink-0"
          >
            Upgrade Now
          </button>
        </div>
      </div>
    )
  }

  // Grace period
  if (isGrace) {
    return (
      <div className="bg-gradient-to-r from-amber-900/80 to-orange-900/80 border-b border-amber-500/30 px-4 py-2.5">
        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
            <span className="text-sm text-amber-100 font-medium">
              Your trial has ended. You have a few days of grace access remaining.
            </span>
          </div>
          <button
            onClick={() => navigate('/saas/settings?tab=billing')}
            className="px-4 py-1 bg-amber-500 hover:bg-amber-400 text-black text-xs font-bold rounded-full transition-colors shrink-0"
          >
            Upgrade Now
          </button>
        </div>
      </div>
    )
  }

  // Warning: 3 days or less
  if (daysRemaining !== null && daysRemaining <= 3) {
    return (
      <div className="bg-gradient-to-r from-amber-900/60 to-yellow-900/60 border-b border-amber-500/20 px-4 py-2.5">
        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
            <span className="text-sm text-amber-200 font-medium">
              Your trial expires in {daysRemaining} day{daysRemaining !== 1 ? 's' : ''}!
            </span>
          </div>
          <button
            onClick={() => navigate('/saas/settings?tab=billing')}
            className="px-4 py-1 bg-amber-500 hover:bg-amber-400 text-black text-xs font-bold rounded-full transition-colors shrink-0"
          >
            Upgrade Now
          </button>
        </div>
      </div>
    )
  }

  // Normal trial info
  return (
    <div className="bg-gradient-to-r from-cyan-900/40 to-blue-900/40 border-b border-cyan-500/20 px-4 py-2">
      <div className="max-w-7xl mx-auto flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <Clock className="w-4 h-4 text-cyan-400 shrink-0" />
          <span className="text-sm text-cyan-200">
            {daysRemaining} day{daysRemaining !== 1 ? 's' : ''} remaining in your free trial
          </span>
        </div>
        <button
          onClick={() => navigate('/saas/settings?tab=billing')}
          className="px-4 py-1 bg-cyan-500/20 hover:bg-cyan-500/30 text-cyan-300 text-xs font-medium rounded-full border border-cyan-500/30 transition-colors shrink-0"
        >
          View Plans
        </button>
      </div>
    </div>
  )
}
