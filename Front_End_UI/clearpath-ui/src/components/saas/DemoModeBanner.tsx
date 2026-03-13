import { FlaskConical, ArrowRight } from 'lucide-react'
import { useNavigate } from 'react-router-dom'

/**
 * Demo mode banner displayed at the top of all SaaS pages.
 * Only renders when the current session is a demo session.
 */
export const DemoModeBanner = () => {
  const navigate = useNavigate()
  const isDemo = localStorage.getItem('is_demo_user') === 'true'

  if (!isDemo) return null

  return (
    <div className="bg-gradient-to-r from-amber-500/15 to-orange-500/15 border-b border-amber-500/30 px-4 py-2 flex items-center justify-between text-sm">
      <div className="flex items-center gap-2 text-amber-300">
        <FlaskConical className="w-4 h-4 shrink-0" />
        <span className="font-medium">Demo Mode</span>
        <span className="hidden sm:inline text-amber-400/70">&mdash; Viewing sample data. Changes are disabled.</span>
      </div>
      <button
        onClick={() => navigate('/saas/register')}
        className="flex items-center gap-1 text-cyan-400 hover:text-cyan-300 font-medium transition-colors whitespace-nowrap"
      >
        Sign up free <ArrowRight className="w-3 h-3" />
      </button>
    </div>
  )
}
