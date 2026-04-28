import { useLocation, useNavigate } from 'react-router-dom'
import { ClarionMark } from '../brand/ClarionMark'

interface HomeLogoProps {
  size?: 'sm' | 'md'
  className?: string
}

/**
 * Standardized ClarionLabs mark that navigates back to the home hub.
 * Uses /saas/dashboard on SaaS routes, /home on internal routes.
 */
export function HomeLogo({ size = 'sm', className = '' }: HomeLogoProps) {
  const navigate = useNavigate()
  const location = useLocation()
  const homePath = location.pathname.startsWith('/saas/') ? '/saas/dashboard' : '/home'
  const dim = size === 'sm' ? 36 : 44

  return (
    <button
      onClick={() => navigate(homePath)}
      className={`relative group flex-shrink-0 ${className}`}
      aria-label="Go to home"
      title="Home"
      type="button"
    >
      <div className="absolute -inset-1 bg-clarion-rose-soft rounded-xl opacity-40 group-hover:opacity-70 blur transition duration-300" />
      <span className="relative inline-flex">
        <ClarionMark size={dim} />
      </span>
    </button>
  )
}
