import { Lock, ArrowRight } from 'lucide-react'
import { useNavigate } from 'react-router-dom'

interface FeatureGateProps {
  /** Feature key to check (e.g., "ben", "media_generator") */
  feature: string
  /** List of features available to this org */
  availableFeatures: string[]
  /** Child content to render if feature is available */
  children: React.ReactNode
  /** Display name for the feature */
  featureName?: string
  /** Whether this is an add-on module vs tier feature */
  isAddOn?: boolean
}

export const FeatureGate = ({
  feature,
  availableFeatures,
  children,
  featureName,
  isAddOn = false,
}: FeatureGateProps) => {
  const navigate = useNavigate()
  const hasAccess = availableFeatures.includes(feature) || availableFeatures.includes('all')

  if (hasAccess) {
    return <>{children}</>
  }

  return (
    <div className="relative">
      {/* Grayed out content */}
      <div className="opacity-30 pointer-events-none select-none blur-[1px]">
        {children}
      </div>

      {/* Lock overlay */}
      <div className="absolute inset-0 flex items-center justify-center bg-navy-900/60 backdrop-blur-sm rounded-xl">
        <div className="text-center p-6 max-w-sm">
          <div className="w-14 h-14 rounded-2xl bg-gradient-to-br from-amber-500/20 to-orange-500/20 border border-amber-500/30 flex items-center justify-center mx-auto mb-4">
            <Lock className="w-7 h-7 text-amber-400" />
          </div>
          <h3 className="text-lg font-bold text-white mb-2">
            {featureName || feature} is Locked
          </h3>
          <p className="text-sm text-gray-400 mb-4">
            {isAddOn
              ? 'This module is available as an add-on to your subscription.'
              : 'Upgrade your plan to access this feature.'}
          </p>
          <button
            onClick={() => navigate('/saas/settings?tab=billing')}
            className="inline-flex items-center gap-2 px-5 py-2.5 bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-white text-sm font-semibold rounded-lg transition-all"
          >
            {isAddOn ? 'Add Module' : 'Upgrade Plan'}
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>
  )
}


/**
 * Locked nav item variant — used in sidebar/dashboard for locked modules.
 * Shows a grayed-out card with lock icon instead of the full overlay.
 */
interface LockedNavCardProps {
  title: string
  description: string
  icon: React.ComponentType<{ className?: string }>
  gradient: string
}

export const LockedNavCard = ({ title, description, icon: Icon, gradient }: LockedNavCardProps) => {
  const navigate = useNavigate()

  return (
    <div
      className="group cursor-pointer"
      onClick={() => navigate('/saas/settings?tab=billing')}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') navigate('/saas/settings?tab=billing')
      }}
    >
      <div className="relative w-44 h-48 transition-transform duration-300 group-hover:scale-105 opacity-50 group-hover:opacity-70">
        <div
          className="absolute inset-0 bg-gradient-to-br from-navy-800 via-navy-900 to-black border-2 border-navy-600/30 group-hover:border-amber-500/30 transition-colors duration-300"
          style={{ clipPath: 'polygon(50% 0%, 100% 25%, 100% 75%, 50% 100%, 0% 75%, 0% 25%)' }}
        >
          <div className="absolute inset-0 flex flex-col items-center justify-center p-4 text-center">
            <div className="relative mb-3">
              <div className={`relative w-14 h-14 rounded-2xl bg-gradient-to-br ${gradient} flex items-center justify-center shadow-lg opacity-40`}>
                <Icon className="w-7 h-7 text-white" />
              </div>
              <div className="absolute -bottom-1 -right-1 w-6 h-6 rounded-full bg-navy-900 border-2 border-amber-500/50 flex items-center justify-center">
                <Lock className="w-3 h-3 text-amber-400" />
              </div>
            </div>
            <h3 className="text-sm font-bold text-gray-400 mb-1">{title}</h3>
            <p className="text-xs text-gray-500 leading-tight px-2">{description}</p>
            <span className="mt-2 text-[10px] font-semibold text-amber-400 uppercase tracking-wider">
              Add Module
            </span>
          </div>
        </div>
      </div>
    </div>
  )
}
