import { useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { ArrowLeft, ChevronDown, LayoutGrid } from 'lucide-react'
import { ProfileButton } from './ProfileButton'
import NotificationBell from './NotificationBell'
import { SaaSProfileButton } from './saas/SaaSProfileButton'
import {
  findModuleByPath,
  findSaasModuleByPath,
  getSaasVisibleCategories,
  getVisibleCategories,
} from '../config/modules'

export function AppTopBar() {
  const navigate = useNavigate()
  const location = useLocation()
  const [menuOpen, setMenuOpen] = useState(false)
  const menuRef = useRef<HTMLDivElement | null>(null)

  const isSaas = location.pathname.startsWith('/saas/')
  const homePath = isSaas ? '/saas/dashboard' : '/home'

  const visibleCategories = useMemo(
    () => (isSaas ? getSaasVisibleCategories() : getVisibleCategories()),
    [isSaas, location.pathname]
  )
  const currentModule = useMemo(
    () =>
      isSaas ? findSaasModuleByPath(location.pathname) : findModuleByPath(location.pathname),
    [isSaas, location.pathname]
  )

  useEffect(() => {
    setMenuOpen(false)
  }, [location.pathname])

  useEffect(() => {
    if (!menuOpen) return
    const handleClick = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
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

  const handleBack = () => {
    if (window.history.length > 1) {
      navigate(-1)
    } else {
      navigate(homePath)
    }
  }

  const triggerLabel = currentModule?.title ?? 'Go to\u2026'
  const TriggerIcon = currentModule?.icon ?? LayoutGrid

  return (
    <div className="border-b border-navy-700 bg-surface/50 backdrop-blur-sm sticky top-0 z-30">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 py-3">
        <div className="flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <button
              onClick={handleBack}
              className="p-2 rounded-lg hover:bg-navy-700 transition-colors"
              aria-label="Go back"
            >
              <ArrowLeft className="w-5 h-5 text-gray-400" />
            </button>

            <button
              onClick={() => navigate(homePath)}
              className="hidden sm:flex items-center gap-2 text-sm font-semibold text-gray-300 hover:text-white transition-colors px-2 py-1 rounded-md"
              aria-label="Go to home"
            >
              <span className="bg-gradient-to-r from-cyan-400 to-blue-500 bg-clip-text text-transparent">
                CLARION
              </span>
            </button>

            <div className="h-6 w-px bg-navy-700 hidden sm:block" />

            <div className="relative" ref={menuRef}>
              <button
                onClick={() => setMenuOpen((v) => !v)}
                className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-navy-800/60 hover:bg-navy-700 border border-navy-700 text-sm text-gray-200 transition-colors min-w-0"
                aria-haspopup="menu"
                aria-expanded={menuOpen}
              >
                <TriggerIcon className="w-4 h-4 text-cyan-400 flex-shrink-0" />
                <span className="truncate max-w-[12rem]">{triggerLabel}</span>
                <ChevronDown
                  className={`w-4 h-4 text-gray-400 transition-transform ${
                    menuOpen ? 'rotate-180' : ''
                  }`}
                />
              </button>

              {menuOpen && (
                <div
                  role="menu"
                  className="absolute left-0 mt-2 w-80 max-h-[70vh] overflow-y-auto bg-navy-900 border border-navy-700 rounded-xl shadow-2xl shadow-black/40 z-40 py-2"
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
                            className={`w-full flex items-center gap-3 px-4 py-2 text-left text-sm transition-colors ${
                              isActive
                                ? 'bg-cyan-500/10 text-cyan-300'
                                : 'text-gray-200 hover:bg-navy-800'
                            }`}
                          >
                            <Icon
                              className={`w-4 h-4 flex-shrink-0 ${
                                isActive ? 'text-cyan-300' : 'text-gray-400'
                              }`}
                            />
                            <div className="min-w-0">
                              <div className="font-medium truncate">{module.title}</div>
                              <div className="text-xs text-gray-500 truncate">
                                {module.description}
                              </div>
                            </div>
                          </button>
                        )
                      })}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2">
            {isSaas ? (
              <SaaSProfileButton />
            ) : (
              <>
                <NotificationBell />
                <ProfileButton />
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
