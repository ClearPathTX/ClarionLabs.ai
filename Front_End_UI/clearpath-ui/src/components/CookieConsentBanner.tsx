import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { Cookie, Settings, Check, X } from 'lucide-react'

const STORAGE_KEY = 'cookie_consent'
const API_BASE = import.meta.env.VITE_API_URL || ''

interface CookieConsent {
  necessary: boolean
  analytics: boolean
  marketing: boolean
  consented_at: string
}

function getStoredConsent(): CookieConsent | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    // Re-prompt if consent is older than 12 months
    if (parsed.consented_at) {
      const consentDate = new Date(parsed.consented_at)
      const twelveMonthsAgo = new Date()
      twelveMonthsAgo.setMonth(twelveMonthsAgo.getMonth() - 12)
      if (consentDate < twelveMonthsAgo) return null
    }
    return parsed
  } catch {
    return null
  }
}

function saveConsent(consent: CookieConsent) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(consent))

  // Fire-and-forget POST to backend for audit trail
  fetch(`${API_BASE}/legal/cookie-consent`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Requested-With': 'XMLHttpRequest',
      // Include auth token if available (works for both auth states)
      ...(localStorage.getItem('saas_token')
        ? { Authorization: `Bearer ${localStorage.getItem('saas_token')}` }
        : localStorage.getItem('auth_token')
          ? { Authorization: `Bearer ${localStorage.getItem('auth_token')}` }
          : {}),
    },
    body: JSON.stringify({
      necessary: consent.necessary,
      analytics: consent.analytics,
      marketing: consent.marketing,
    }),
  }).catch(() => {
    // Silently fail — localStorage is the primary store
  })
}

/**
 * Read the current cookie consent from localStorage.
 * Useful for gating analytics/marketing scripts elsewhere in the app.
 */
export function getCookieConsent(): CookieConsent | null {
  return getStoredConsent()
}

interface CookieConsentBannerProps {
  /** Set to true to force the preferences panel open (for "Manage Cookies" link) */
  forceOpen?: boolean
  onClose?: () => void
}

export function CookieConsentBanner({ forceOpen, onClose }: CookieConsentBannerProps) {
  const navigate = useNavigate()
  const [visible, setVisible] = useState(false)
  const [showPreferences, setShowPreferences] = useState(false)
  const [analytics, setAnalytics] = useState(false)
  const [marketing, setMarketing] = useState(false)

  useEffect(() => {
    if (forceOpen) {
      const existing = getStoredConsent()
      if (existing) {
        setAnalytics(existing.analytics)
        setMarketing(existing.marketing)
      }
      setShowPreferences(true)
      setVisible(true)
      return
    }

    const existing = getStoredConsent()
    if (!existing) {
      setVisible(true)
    }
  }, [forceOpen])

  const handleAcceptAll = () => {
    const consent: CookieConsent = {
      necessary: true,
      analytics: true,
      marketing: true,
      consented_at: new Date().toISOString(),
    }
    saveConsent(consent)
    setVisible(false)
    onClose?.()
  }

  const handleRejectNonEssential = () => {
    const consent: CookieConsent = {
      necessary: true,
      analytics: false,
      marketing: false,
      consented_at: new Date().toISOString(),
    }
    saveConsent(consent)
    setVisible(false)
    onClose?.()
  }

  const handleSavePreferences = () => {
    const consent: CookieConsent = {
      necessary: true,
      analytics,
      marketing,
      consented_at: new Date().toISOString(),
    }
    saveConsent(consent)
    setShowPreferences(false)
    setVisible(false)
    onClose?.()
  }

  if (!visible) return null

  return (
    <div className="fixed bottom-0 left-0 right-0 z-[9999] p-4 pointer-events-none">
      <div className="max-w-4xl mx-auto pointer-events-auto">
        <div className="bg-navy-900 border border-navy-700/50 rounded-xl shadow-2xl shadow-black/40 backdrop-blur-sm">
          {!showPreferences ? (
            /* ── Simple banner ── */
            <div className="p-5">
              <div className="flex items-start gap-4">
                <div className="flex-shrink-0 w-10 h-10 rounded-lg bg-cyan-500/10 flex items-center justify-center mt-0.5">
                  <Cookie className="w-5 h-5 text-cyan-400" />
                </div>
                <div className="flex-1 min-w-0">
                  <h3 className="text-white font-semibold text-sm mb-1">Cookie Preferences</h3>
                  <p className="text-slate-400 text-sm leading-relaxed">
                    We use cookies to ensure essential functionality and, with your consent, for analytics
                    and marketing purposes.{' '}
                    <button
                      onClick={() => navigate('/cookie-policy')}
                      className="text-cyan-400 hover:text-cyan-300 underline underline-offset-2"
                    >
                      Cookie Policy
                    </button>
                  </p>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2 mt-4 ml-14">
                <button
                  onClick={handleAcceptAll}
                  className="px-4 py-2 bg-cyan-600 hover:bg-cyan-500 text-white text-sm font-medium rounded-lg transition-colors"
                >
                  Accept All
                </button>
                <button
                  onClick={handleRejectNonEssential}
                  className="px-4 py-2 bg-navy-800 hover:bg-navy-700 text-slate-300 text-sm font-medium rounded-lg border border-navy-600/50 transition-colors"
                >
                  Reject Non-Essential
                </button>
                <button
                  onClick={() => setShowPreferences(true)}
                  className="px-4 py-2 text-slate-400 hover:text-white text-sm font-medium transition-colors flex items-center gap-1.5"
                >
                  <Settings className="w-3.5 h-3.5" />
                  Customize
                </button>
              </div>
            </div>
          ) : (
            /* ── Preferences panel ── */
            <div className="p-5">
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center gap-3">
                  <Settings className="w-5 h-5 text-cyan-400" />
                  <h3 className="text-white font-semibold">Cookie Preferences</h3>
                </div>
                <button
                  onClick={() => {
                    setShowPreferences(false)
                    if (forceOpen) {
                      setVisible(false)
                      onClose?.()
                    }
                  }}
                  className="text-slate-500 hover:text-white transition-colors"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div className="space-y-3 mb-5">
                {/* Necessary — always on */}
                <div className="flex items-center justify-between p-3 bg-navy-800/50 rounded-lg border border-navy-700/30">
                  <div>
                    <p className="text-white text-sm font-medium">Necessary</p>
                    <p className="text-slate-500 text-xs mt-0.5">Authentication, security, and core functionality</p>
                  </div>
                  <div className="px-3 py-1 bg-cyan-500/10 text-cyan-400 text-xs font-medium rounded-full">
                    Always On
                  </div>
                </div>

                {/* Analytics */}
                <label className="flex items-center justify-between p-3 bg-navy-800/50 rounded-lg border border-navy-700/30 cursor-pointer hover:border-navy-600/50 transition-colors">
                  <div>
                    <p className="text-white text-sm font-medium">Analytics</p>
                    <p className="text-slate-500 text-xs mt-0.5">Usage patterns, error tracking, performance metrics</p>
                  </div>
                  <input
                    type="checkbox"
                    checked={analytics}
                    onChange={(e) => setAnalytics(e.target.checked)}
                    className="toggle toggle-sm toggle-info"
                  />
                </label>

                {/* Marketing */}
                <label className="flex items-center justify-between p-3 bg-navy-800/50 rounded-lg border border-navy-700/30 cursor-pointer hover:border-navy-600/50 transition-colors">
                  <div>
                    <p className="text-white text-sm font-medium">Marketing</p>
                    <p className="text-slate-500 text-xs mt-0.5">Ad conversion tracking (Meta Pixel, Google Ads)</p>
                  </div>
                  <input
                    type="checkbox"
                    checked={marketing}
                    onChange={(e) => setMarketing(e.target.checked)}
                    className="toggle toggle-sm toggle-info"
                  />
                </label>
              </div>

              <div className="flex items-center gap-2">
                <button
                  onClick={handleSavePreferences}
                  className="px-4 py-2 bg-cyan-600 hover:bg-cyan-500 text-white text-sm font-medium rounded-lg transition-colors flex items-center gap-1.5"
                >
                  <Check className="w-3.5 h-3.5" />
                  Save Preferences
                </button>
                <button
                  onClick={handleAcceptAll}
                  className="px-4 py-2 bg-navy-800 hover:bg-navy-700 text-slate-300 text-sm font-medium rounded-lg border border-navy-600/50 transition-colors"
                >
                  Accept All
                </button>
              </div>

              <p className="text-slate-500 text-xs mt-3">
                Read our full{' '}
                <button
                  onClick={() => navigate('/cookie-policy')}
                  className="text-cyan-400 hover:text-cyan-300 underline underline-offset-2"
                >
                  Cookie Policy
                </button>{' '}
                for more details.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
