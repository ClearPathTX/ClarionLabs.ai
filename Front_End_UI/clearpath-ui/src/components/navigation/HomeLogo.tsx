import { useLocation, useNavigate } from 'react-router-dom'

interface HomeLogoProps {
  size?: 'sm' | 'md'
  className?: string
}

/**
 * Standardized Clarion/ClearPath logo that navigates back to the home hub.
 * Uses /saas/dashboard on SaaS routes, /home on internal routes.
 */
export function HomeLogo({ size = 'sm', className = '' }: HomeLogoProps) {
  const navigate = useNavigate()
  const location = useLocation()
  const homePath = location.pathname.startsWith('/saas/') ? '/saas/dashboard' : '/home'
  const dim = size === 'sm' ? 'h-9 w-9' : 'h-11 w-11'

  return (
    <button
      onClick={() => navigate(homePath)}
      className={`relative group flex-shrink-0 ${className}`}
      aria-label="Go to home"
      title="Home"
      type="button"
    >
      <div className="absolute -inset-1 bg-gradient-to-r from-cyan-500 to-blue-600 rounded-xl opacity-30 group-hover:opacity-50 blur transition duration-300" />
      <img
        src="/clearpath-logo.png"
        alt="ClearPath"
        className={`relative ${dim} object-contain`}
      />
    </button>
  )
}
