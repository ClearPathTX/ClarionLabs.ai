import { useState, useEffect, useRef } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate } from 'react-router-dom'
import { User, LogOut, Settings, ChevronDown, Link2, Users, Shield, HelpCircle, ListChecks, FileText } from 'lucide-react'
import { saasApi } from '../../services/saasApi'
import type { SaaSUser } from '../../services/saasApi'

export const SaaSProfileButton = ({ onStartTour, onShowChecklist }: { onStartTour?: () => void; onShowChecklist?: () => void } = {}) => {
  const navigate = useNavigate()
  const [isOpen, setIsOpen] = useState(false)
  const [user, setUser] = useState<SaaSUser | null>(null)
  const [dropdownPosition, setDropdownPosition] = useState({ top: 0, right: 0 })
  const buttonRef = useRef<HTMLButtonElement>(null)
  const dropdownRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const cached = saasApi.getUser()
    if (cached) {
      setUser(cached)
    }
    // Always fetch fresh profile from server to ensure role is current
    saasApi.getProfile().then(setUser).catch(() => {})
  }, [])

  useEffect(() => {
    if (isOpen && buttonRef.current) {
      const rect = buttonRef.current.getBoundingClientRect()
      setDropdownPosition({
        top: rect.bottom + 8,
        right: window.innerWidth - rect.right
      })
    }
  }, [isOpen])

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (
        dropdownRef.current &&
        !dropdownRef.current.contains(event.target as Node) &&
        buttonRef.current &&
        !buttonRef.current.contains(event.target as Node)
      ) {
        setIsOpen(false)
      }
    }

    if (isOpen) {
      document.addEventListener('mousedown', handleClickOutside)
      return () => document.removeEventListener('mousedown', handleClickOutside)
    }
  }, [isOpen])

  const handleLogout = async () => {
    await saasApi.logout()
    navigate('/saas/login')
  }

  const displayName = user
    ? `${user.first_name || ''} ${user.last_name || ''}`.trim() || 'User'
    : null

  const isAdmin = user?.role === 'owner' || user?.role === 'admin'
  const isViewer = user?.role === 'viewer'

  if (!user) return null

  const dropdownMenu = isOpen ? (
    <div
      ref={dropdownRef}
      className="fixed w-64 rounded-xl bg-navy-900/95 backdrop-blur-xl border border-navy-600/50 shadow-2xl overflow-hidden animate-in fade-in slide-in-from-top-2 duration-200"
      style={{
        top: `${dropdownPosition.top}px`,
        right: `${dropdownPosition.right}px`,
        zIndex: 99999
      }}
    >
      {/* User Info Header */}
      <div className="px-4 py-4 bg-gradient-to-br from-primary-500/10 to-cyan-500/10 border-b border-navy-600/50">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-full bg-gradient-to-br from-primary-500 to-cyan-500 flex items-center justify-center ring-2 ring-primary-500/20">
            <User className="w-5 h-5 text-white" />
          </div>
          <div className="flex-1 min-w-0">
            <div className="text-sm font-semibold text-white truncate">{displayName}</div>
            <div className="text-xs text-gray-400 truncate">{user.email}</div>
          </div>
        </div>
      </div>

      {/* Menu Items */}
      <div className="p-2">
        {/* Connect Data — hidden for viewers */}
        {!isViewer && (
          <button
            onClick={() => {
              setIsOpen(false)
              navigate('/saas/connections')
            }}
            className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm text-gray-300 hover:text-white hover:bg-navy-800/80 transition-all duration-150 group"
          >
            <div className="w-8 h-8 rounded-lg bg-navy-800/50 flex items-center justify-center group-hover:bg-cyan-500/20 transition-colors">
              <Link2 className="w-4 h-4 text-gray-400 group-hover:text-cyan-400 transition-colors" />
            </div>
            <span className="font-medium">Connect Data</span>
          </button>
        )}

        {/* Team — admin/owner only */}
        {isAdmin && (
          <button
            onClick={() => {
              setIsOpen(false)
              navigate('/saas/team')
            }}
            className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm text-gray-300 hover:text-white hover:bg-navy-800/80 transition-all duration-150 group"
          >
            <div className="w-8 h-8 rounded-lg bg-navy-800/50 flex items-center justify-center group-hover:bg-blue-500/20 transition-colors">
              <Users className="w-4 h-4 text-gray-400 group-hover:text-blue-400 transition-colors" />
            </div>
            <span className="font-medium">Team</span>
          </button>
        )}

        {/* Admin Console — admin/owner only */}
        {isAdmin && (
          <button
            onClick={() => {
              setIsOpen(false)
              navigate('/saas/admin')
            }}
            className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm text-gray-300 hover:text-white hover:bg-navy-800/80 transition-all duration-150 group"
          >
            <div className="w-8 h-8 rounded-lg bg-navy-800/50 flex items-center justify-center group-hover:bg-amber-500/20 transition-colors">
              <Shield className="w-4 h-4 text-gray-400 group-hover:text-amber-400 transition-colors" />
            </div>
            <span className="font-medium">Admin Console</span>
          </button>
        )}

        {/* Audit Trail — admin/owner only */}
        {isAdmin && (
          <button
            onClick={() => {
              setIsOpen(false)
              navigate('/saas/audit')
            }}
            className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm text-gray-300 hover:text-white hover:bg-navy-800/80 transition-all duration-150 group"
          >
            <div className="w-8 h-8 rounded-lg bg-navy-800/50 flex items-center justify-center group-hover:bg-emerald-500/20 transition-colors">
              <FileText className="w-4 h-4 text-gray-400 group-hover:text-emerald-400 transition-colors" />
            </div>
            <span className="font-medium">Audit Trail</span>
          </button>
        )}

        {/* Settings */}
        <button
          onClick={() => {
            setIsOpen(false)
            navigate('/saas/profile')
          }}
          className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm text-gray-300 hover:text-white hover:bg-navy-800/80 transition-all duration-150 group"
        >
          <div className="w-8 h-8 rounded-lg bg-navy-800/50 flex items-center justify-center group-hover:bg-primary-500/20 transition-colors">
            <Settings className="w-4 h-4 text-gray-400 group-hover:text-primary-400 transition-colors" />
          </div>
          <span className="font-medium">Settings</span>
        </button>

        {/* Setup Progress */}
        {onShowChecklist && (
          <button
            onClick={() => {
              setIsOpen(false)
              onShowChecklist()
            }}
            className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm text-gray-300 hover:text-white hover:bg-navy-800/80 transition-all duration-150 group"
          >
            <div className="w-8 h-8 rounded-lg bg-navy-800/50 flex items-center justify-center group-hover:bg-emerald-500/20 transition-colors">
              <ListChecks className="w-4 h-4 text-gray-400 group-hover:text-emerald-400 transition-colors" />
            </div>
            <span className="font-medium">Setup Progress</span>
          </button>
        )}

        {/* Take a Tour */}
        {onStartTour && (
          <button
            onClick={() => {
              setIsOpen(false)
              onStartTour()
            }}
            className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm text-gray-300 hover:text-white hover:bg-navy-800/80 transition-all duration-150 group"
          >
            <div className="w-8 h-8 rounded-lg bg-navy-800/50 flex items-center justify-center group-hover:bg-cyan-500/20 transition-colors">
              <HelpCircle className="w-4 h-4 text-gray-400 group-hover:text-cyan-400 transition-colors" />
            </div>
            <span className="font-medium">Take a Tour</span>
          </button>
        )}

        {/* Divider */}
        <div className="h-px bg-navy-600/30 my-2"></div>

        {/* Logout */}
        <button
          onClick={handleLogout}
          className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm text-gray-300 hover:text-red-400 hover:bg-red-500/10 transition-all duration-150 group"
        >
          <div className="w-8 h-8 rounded-lg bg-navy-800/50 flex items-center justify-center group-hover:bg-red-500/20 transition-colors">
            <LogOut className="w-4 h-4 text-gray-400 group-hover:text-red-400 transition-colors" />
          </div>
          <span className="font-medium">Logout</span>
        </button>
      </div>
    </div>
  ) : null

  return (
    <>
      <button
        ref={buttonRef}
        onClick={() => setIsOpen(!isOpen)}
        data-tour="profile-button"
        className="flex items-center gap-2.5 px-3 py-2 rounded-xl bg-navy-800/50 hover:bg-navy-800 border border-navy-600/50 hover:border-navy-500 transition-all duration-200 group"
      >
        <div className="w-9 h-9 rounded-full bg-gradient-to-br from-primary-500 to-cyan-500 flex items-center justify-center ring-2 ring-primary-500/20 group-hover:ring-primary-500/40 transition-all">
          <User className="w-5 h-5 text-white" />
        </div>
        <div className="hidden lg:block text-left">
          <div className="text-sm font-semibold text-white group-hover:text-primary-400 transition-colors leading-tight">
            {displayName}
          </div>
          <div className="text-xs text-gray-400 leading-tight">{user.email}</div>
        </div>
        <ChevronDown className={`w-4 h-4 text-gray-400 transition-transform duration-200 hidden lg:block ${isOpen ? 'rotate-180' : ''}`} />
      </button>

      {dropdownMenu && createPortal(dropdownMenu, document.body)}
    </>
  )
}
