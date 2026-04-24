import { useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import type { LucideIcon } from 'lucide-react'
import { ChevronDown, LayoutGrid } from 'lucide-react'
import {
  findModuleByPath,
  findSaasModuleByPath,
  getSaasVisibleCategories,
  getVisibleCategories,
} from '../../config/modules'

interface ModuleHeaderProps {
  /** Title shown in the header. Defaults to the matched module's title. */
  title?: string
  /** Optional subtitle rendered below the title. */
  subtitle?: string
  /** Visual density. `md` (default) matches 2xl bold, `sm` matches compact headers. */
  size?: 'sm' | 'md'
  /** Override the module icon rendered in the left chip. */
  icon?: LucideIcon
  /** Override the gradient applied to the icon chip (Tailwind `from-*` + `to-*`). */
  iconGradient?: string
  /** Set to false to hide the icon chip. */
  showIcon?: boolean
  /** Extra classes applied to the wrapper div. */
  className?: string
}

/**
 * Drop-in replacement for a page header's title block. Renders the module
 * title as a button that opens a categorized dropdown of every other module
 * the user can reach — no more returning to the Command Center to switch.
 *
 * Automatically detects SaaS routes (/saas/*) and uses the SaaS module map.
 */
export function ModuleHeader({
  title,
  subtitle,
  size = 'sm',
  icon,
  iconGradient,
  showIcon = true,
  className = '',
}: ModuleHeaderProps) {
  const navigate = useNavigate()
  const location = useLocation()
  const [menuOpen, setMenuOpen] = useState(false)
  const triggerRef = useRef<HTMLDivElement | null>(null)

  const isSaas = location.pathname.startsWith('/saas/')

  const visibleCategories = useMemo(
    () => (isSaas ? getSaasVisibleCategories() : getVisibleCategories()),
    [isSaas, location.pathname]
  )
  const currentModule = useMemo(
    () =>
      isSaas ? findSaasModuleByPath(location.pathname) : findModuleByPath(location.pathname),
    [isSaas, location.pathname]
  )

  const displayTitle = title ?? currentModule?.title ?? 'Clarion'

  useEffect(() => {
    setMenuOpen(false)
  }, [location.pathname])

  useEffect(() => {
    if (!menuOpen) return
    const handleClick = (e: MouseEvent) => {
      if (triggerRef.current && !triggerRef.current.contains(e.target as Node)) {
        setMenuOpen(false)
      }
    }
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMenuOpen(false)
    }
    document.addEventListener('mousedown', handleClick)
    document.addEventListener('keydown', handleKey)
    return () => {
      document.removeEventListener('mousedown', handleClick)
      document.removeEventListener('keydown', handleKey)
    }
  }, [menuOpen])

  const ResolvedIcon = icon ?? currentModule?.icon ?? LayoutGrid
  const resolvedGradient = iconGradient ?? currentModule?.gradient ?? 'from-cyan-500 to-blue-600'
  const chipDim = size === 'sm' ? 'w-9 h-9' : 'w-11 h-11'
  const chipIconDim = size === 'sm' ? 'w-5 h-5' : 'w-6 h-6'

  return (
    <div className={`relative ${className}`} ref={triggerRef}>
      <button
        onClick={() => setMenuOpen((v) => !v)}
        className="group flex items-center gap-3 text-left rounded-lg px-2 py-1 -mx-2 hover:bg-navy-800/60 transition-colors"
        aria-haspopup="menu"
        aria-expanded={menuOpen}
        type="button"
      >
        {showIcon && (
          <div
            className={`${chipDim} rounded-xl bg-gradient-to-br ${resolvedGradient} flex items-center justify-center shadow-lg shadow-cyan-500/20 flex-shrink-0`}
          >
            <ResolvedIcon className={`${chipIconDim} text-white`} />
          </div>
        )}
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <h1
              className={`${
                size === 'sm' ? 'text-base' : 'text-2xl'
              } font-bold text-white truncate`}
            >
              {displayTitle}
            </h1>
            <ChevronDown
              className={`${
                size === 'sm' ? 'w-3.5 h-3.5' : 'w-5 h-5'
              } text-gray-400 group-hover:text-cyan-300 transition-transform flex-shrink-0 ${
                menuOpen ? 'rotate-180' : ''
              }`}
            />
          </div>
          {subtitle && (
            <p
              className={`${
                size === 'sm' ? 'text-[10px]' : 'text-sm'
              } text-gray-400 truncate`}
            >
              {subtitle}
            </p>
          )}
        </div>
      </button>

      {menuOpen && (
        <div
          role="menu"
          className="absolute left-0 mt-2 w-80 max-h-[70vh] overflow-y-auto bg-navy-900 border border-navy-700 rounded-xl shadow-2xl shadow-black/40 z-50 py-2"
        >
          {Object.entries(visibleCategories).map(([key, category]) => (
            <div key={key} className="py-1">
              <div className="px-4 py-1 text-[11px] font-semibold uppercase tracking-wider text-gray-500">
                {category.label}
              </div>
              {category.modules.map((module) => {
                const Icon = module.icon
                const isActive = currentModule?.id === module.id
                return (
                  <button
                    key={module.id}
                    onClick={() => {
                      navigate(module.path)
                      setMenuOpen(false)
                    }}
                    role="menuitem"
                    type="button"
                    className={`w-full flex items-center gap-3 px-4 py-2 text-left text-sm transition-colors ${
                      isActive ? 'bg-cyan-500/10 text-cyan-300' : 'text-gray-200 hover:bg-navy-800'
                    }`}
                  >
                    <Icon
                      className={`w-4 h-4 flex-shrink-0 ${
                        isActive ? 'text-cyan-300' : 'text-gray-400'
                      }`}
                    />
                    <div className="min-w-0">
                      <div className="font-medium truncate">{module.title}</div>
                      <div className="text-xs text-gray-500 truncate">{module.description}</div>
                    </div>
                  </button>
                )
              })}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
