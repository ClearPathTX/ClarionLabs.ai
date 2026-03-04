import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { saasApi } from '../../services/saasApi'
import type { SaaSUser } from '../../services/saasApi'
import {
  ArrowLeft,
  Mail,
  Building2,
  Calendar,
  Loader2,
  CheckCircle2,
  Zap,
  ExternalLink,
} from 'lucide-react'
import { SaaSProfileButton } from '../../components/saas/SaaSProfileButton'

const formatDate = (dateString?: string) => {
  if (!dateString) return 'N/A'
  return new Date(dateString).toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  })
}

export const SaaSProfile = () => {
  const navigate = useNavigate()
  const [user, setUser] = useState<SaaSUser | null>(null)
  const [loading, setLoading] = useState(true)
  const [checkoutLoading, setCheckoutLoading] = useState(false)
  const [portalLoading, setPortalLoading] = useState(false)

  useEffect(() => {
    loadProfile()
  }, [])

  const loadProfile = async () => {
    try {
      const profile = await saasApi.getProfile()
      setUser(profile)
    } catch (error) {
      console.error('Failed to load profile:', error)
    } finally {
      setLoading(false)
    }
  }

  if (loading) {
    return (
      <div className="min-h-screen bg-navy-900 flex items-center justify-center">
        <div className="text-center">
          <Loader2 className="w-8 h-8 text-cyan-500 animate-spin mx-auto mb-3" />
          <p className="text-gray-500 text-sm">Loading profile...</p>
        </div>
      </div>
    )
  }

  const initials = user
    ? `${(user.first_name || '')[0] || ''}${(user.last_name || '')[0] || ''}`.toUpperCase()
    : '?'

  const fullName = user ? `${user.first_name || ''} ${user.last_name || ''}`.trim() : ''

  const planFeatures = [
    'Connect up to 4 data sources',
    'Real-time data synchronization',
    'Marketing analytics dashboard',
  ]

  return (
    <div className="min-h-screen bg-navy-900">
      {/* Header */}
      <div className="border-b border-navy-700/50 bg-navy-900/80 backdrop-blur-md sticky top-0 z-10">
        <div className="max-w-2xl mx-auto px-6 py-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <button
                onClick={() => navigate('/saas/dashboard')}
                className="p-1.5 rounded-lg hover:bg-navy-800 transition-colors"
              >
                <ArrowLeft className="w-5 h-5 text-gray-500" />
              </button>
              <h1 className="text-lg font-semibold text-white">Settings</h1>
            </div>
            <SaaSProfileButton />
          </div>
        </div>
      </div>

      {/* Content */}
      <div className="max-w-2xl mx-auto px-6 py-10">
        {/* Profile Hero */}
        <div className="flex items-center gap-4 mb-10">
          <div className="w-16 h-16 rounded-2xl bg-gradient-to-br from-cyan-500/20 to-blue-500/20 border border-cyan-500/20 flex items-center justify-center flex-shrink-0">
            <span className="text-xl font-bold text-cyan-400">{initials}</span>
          </div>
          <div>
            <h2 className="text-xl font-semibold text-white">{fullName}</h2>
            <p className="text-sm text-gray-500">{user?.email}</p>
          </div>
        </div>

        {/* Account Details */}
        <div className="mb-8">
          <h3 className="text-xs font-medium text-gray-500 uppercase tracking-wider mb-4">Account</h3>
          <div className="rounded-xl border border-navy-700/40 bg-navy-800/20 divide-y divide-navy-700/30">
            <div className="flex items-center justify-between px-5 py-3.5">
              <div className="flex items-center gap-3">
                <Mail className="w-4 h-4 text-gray-600" />
                <span className="text-sm text-gray-400">Email</span>
              </div>
              <span className="text-sm text-white">{user?.email}</span>
            </div>
            <div className="flex items-center justify-between px-5 py-3.5">
              <div className="flex items-center gap-3">
                <Building2 className="w-4 h-4 text-gray-600" />
                <span className="text-sm text-gray-400">Company</span>
              </div>
              <span className="text-sm text-white">{user?.company_name}</span>
            </div>
            <div className="flex items-center justify-between px-5 py-3.5">
              <div className="flex items-center gap-3">
                <Calendar className="w-4 h-4 text-gray-600" />
                <span className="text-sm text-gray-400">Member since</span>
              </div>
              <span className="text-sm text-gray-300">{formatDate(user?.created_at)}</span>
            </div>
          </div>
        </div>

        {/* Subscription */}
        <div className="mb-8">
          <h3 className="text-xs font-medium text-gray-500 uppercase tracking-wider mb-4">Subscription</h3>
          <div className="rounded-xl border border-navy-700/40 bg-navy-800/20 p-5">
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-3">
                <div className="p-2 rounded-lg bg-gradient-to-br from-cyan-500/10 to-blue-500/10">
                  <Zap className="w-4 h-4 text-cyan-400" />
                </div>
                <div>
                  <span className="text-base font-semibold text-white capitalize">{user?.subscription_tier}</span>
                  <span className="text-xs text-gray-600 ml-2">plan</span>
                </div>
              </div>
              <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium ${
                user?.subscription_status === 'active'
                  ? 'bg-green-500/10 text-green-400 border border-green-500/20'
                  : 'bg-gray-500/10 text-gray-400 border border-gray-500/20'
              }`}>
                <div className={`w-1.5 h-1.5 rounded-full ${
                  user?.subscription_status === 'active' ? 'bg-green-400' : 'bg-gray-400'
                }`} />
                {user?.subscription_status}
              </span>
            </div>

            <div className="space-y-2 pt-3 border-t border-navy-700/30">
              {planFeatures.map((feature, i) => (
                <div key={i} className="flex items-center gap-2 text-xs text-gray-500">
                  <CheckCircle2 className="w-3.5 h-3.5 text-green-500/60 flex-shrink-0" />
                  {feature}
                </div>
              ))}
            </div>

            {/* Upgrade / Manage buttons */}
            <div className="pt-4 border-t border-navy-700/30 mt-4">
              {(user?.subscription_tier === 'free' || user?.subscription_status === 'trialing') ? (
                <button
                  onClick={async () => {
                    setCheckoutLoading(true)
                    try {
                      const { checkout_url } = await saasApi.createCheckoutSession(
                        `${window.location.origin}/saas/profile`,
                        `${window.location.origin}/saas/profile`,
                      )
                      window.location.href = checkout_url
                    } catch {
                      setCheckoutLoading(false)
                    }
                  }}
                  disabled={checkoutLoading}
                  className="w-full flex items-center justify-center gap-2 px-4 py-2.5 bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-white text-sm font-semibold rounded-lg transition-all disabled:opacity-50"
                >
                  {checkoutLoading ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <Zap className="w-4 h-4" />
                  )}
                  {checkoutLoading ? 'Redirecting...' : 'Upgrade to Standard — $500/mo'}
                </button>
              ) : user?.subscription_status === 'active' ? (
                <button
                  onClick={async () => {
                    setPortalLoading(true)
                    try {
                      const { portal_url } = await saasApi.createPortalSession(
                        `${window.location.origin}/saas/profile`
                      )
                      window.location.href = portal_url
                    } catch {
                      setPortalLoading(false)
                    }
                  }}
                  disabled={portalLoading}
                  className="w-full flex items-center justify-center gap-2 px-4 py-2.5 bg-navy-700/50 hover:bg-navy-700/70 text-white text-sm font-medium rounded-lg border border-navy-600/50 transition-colors disabled:opacity-50"
                >
                  {portalLoading ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <ExternalLink className="w-4 h-4" />
                  )}
                  {portalLoading ? 'Opening portal...' : 'Manage Subscription'}
                </button>
              ) : null}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
