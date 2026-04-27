import { useLocation, useNavigate } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'
import { useNavHistory } from '../../contexts/NavHistoryContext'
import { findModuleByPath, findSaasModuleByPath } from '../../config/modules'

interface BackButtonProps {
  fallback?: string
  className?: string
}

function labelForPath(pathname: string): string {
  if (pathname === '/home') return 'Command Center'
  if (pathname === '/saas/dashboard') return 'Home'
  const isSaas = pathname.startsWith('/saas/')
  const module = isSaas ? findSaasModuleByPath(pathname) : findModuleByPath(pathname)
  return module?.title ?? 'previous page'
}

export function BackButton({ fallback, className = '' }: BackButtonProps) {
  const navigate = useNavigate()
  const location = useLocation()
  const { previousPath } = useNavHistory()

  const resolvedFallback =
    fallback ?? (location.pathname.startsWith('/saas/') ? '/saas/dashboard' : '/home')

  const handleBack = () => {
    if (window.history.length > 1) {
      navigate(-1)
    } else {
      navigate(resolvedFallback)
    }
  }

  const targetPath = previousPath ?? resolvedFallback
  const targetLabel = labelForPath(targetPath)

  return (
    <div className="relative group flex-shrink-0">
      <button
        onClick={handleBack}
        className={`p-2 rounded-lg hover:bg-navy-700 transition-colors ${className}`}
        aria-label={`Back to ${targetLabel}`}
        type="button"
      >
        <ArrowLeft className="w-5 h-5 text-gray-400" />
      </button>
      <div className="pointer-events-none absolute top-full left-0 mt-1 px-2 py-1 rounded-md bg-navy-900 border border-navy-700 shadow-lg text-xs text-gray-200 whitespace-nowrap opacity-0 group-hover:opacity-100 transition-opacity duration-150 z-50">
        Back to {targetLabel}
      </div>
    </div>
  )
}
