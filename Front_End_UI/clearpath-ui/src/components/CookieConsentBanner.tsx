import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { Settings, Check, X } from 'lucide-react'
import { COLOR, FONT, ROLE } from '../lib/clarion-tokens'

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
    saveConsent({
      necessary: true,
      analytics: true,
      marketing: true,
      consented_at: new Date().toISOString(),
    })
    setVisible(false)
    onClose?.()
  }

  const handleRejectNonEssential = () => {
    saveConsent({
      necessary: true,
      analytics: false,
      marketing: false,
      consented_at: new Date().toISOString(),
    })
    setVisible(false)
    onClose?.()
  }

  const handleSavePreferences = () => {
    saveConsent({
      necessary: true,
      analytics,
      marketing,
      consented_at: new Date().toISOString(),
    })
    setShowPreferences(false)
    setVisible(false)
    onClose?.()
  }

  if (!visible) return null

  // Inline styles for Clarion tokens (no Tailwind clarion- utilities for these
  // surfaces because the color values come from CSS vars driven by mode-dark).
  const card: React.CSSProperties = {
    background: COLOR.cardBg,
    border: `1px solid ${COLOR.cardBorder}`,
    borderRadius: 16,
    boxShadow: '0 1px 2px rgba(0,0,0,0.4), 0 32px 64px -20px rgba(0,0,0,0.55)',
    backdropFilter: 'blur(14px)',
    WebkitBackdropFilter: 'blur(14px)',
    fontFamily: FONT.sans,
  }

  const eyebrow: React.CSSProperties = {
    fontFamily: FONT.mono,
    fontSize: 10,
    fontWeight: 700,
    letterSpacing: '0.22em',
    textTransform: 'uppercase',
    color: ROLE.eyebrow,
    display: 'inline-flex',
    alignItems: 'center',
    gap: 8,
  }

  const eyebrowDot: React.CSSProperties = {
    width: 6,
    height: 6,
    borderRadius: '50%',
    background: ROLE.eyebrow,
    boxShadow: `0 0 10px ${ROLE.eyebrow}`,
    animation: 'auth-pulse 2.4s ease-in-out infinite',
  }

  const primaryBtn: React.CSSProperties = {
    background: ROLE.primaryCta,
    color: COLOR.inkOnTeal,
    border: 'none',
    borderRadius: 10,
    padding: '10px 16px',
    fontFamily: FONT.sans,
    fontSize: 13,
    fontWeight: 600,
    letterSpacing: '-0.005em',
    cursor: 'pointer',
    transition: '160ms ease',
    display: 'inline-flex',
    alignItems: 'center',
    gap: 6,
  }

  const secondaryBtn: React.CSSProperties = {
    background: 'transparent',
    color: COLOR.ink,
    border: `1px solid ${COLOR.divider}`,
    borderRadius: 10,
    padding: '10px 16px',
    fontFamily: FONT.sans,
    fontSize: 13,
    fontWeight: 600,
    letterSpacing: '-0.005em',
    cursor: 'pointer',
    transition: '160ms ease',
  }

  const ghostBtn: React.CSSProperties = {
    background: 'transparent',
    color: COLOR.inkSoft,
    border: 'none',
    borderRadius: 10,
    padding: '10px 12px',
    fontFamily: FONT.sans,
    fontSize: 13,
    fontWeight: 600,
    cursor: 'pointer',
    transition: '160ms ease',
    display: 'inline-flex',
    alignItems: 'center',
    gap: 6,
  }

  const linkStyle: React.CSSProperties = {
    color: ROLE.link,
    textDecoration: 'none',
    fontWeight: 600,
    cursor: 'pointer',
    background: 'none',
    border: 'none',
    padding: 0,
    fontSize: 'inherit',
  }

  return (
    <div className="fixed bottom-0 left-0 right-0 z-[9999] p-4 pointer-events-none">
      <div className="max-w-3xl mx-auto pointer-events-auto">
        <div style={card}>
          {!showPreferences ? (
            /* ── Simple banner ── */
            <div style={{ padding: '20px 22px' }}>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                <div style={eyebrow}>
                  <span style={eyebrowDot} />
                  Cookie preferences
                </div>
                <p style={{
                  margin: 0,
                  color: COLOR.inkSoft,
                  fontSize: 14,
                  lineHeight: 1.5,
                }}>
                  We use cookies to keep the platform secure and, with your consent, to measure
                  performance and ad attribution.{' '}
                  <button
                    onClick={() => navigate('/cookie-policy')}
                    style={linkStyle}
                    onMouseEnter={(e) => { e.currentTarget.style.opacity = '0.8' }}
                    onMouseLeave={(e) => { e.currentTarget.style.opacity = '1' }}
                  >
                    Cookie policy
                  </button>
                </p>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                  <button
                    onClick={handleAcceptAll}
                    style={primaryBtn}
                    onMouseEnter={(e) => { e.currentTarget.style.filter = 'brightness(1.08)' }}
                    onMouseLeave={(e) => { e.currentTarget.style.filter = 'none' }}
                  >
                    Accept all
                  </button>
                  <button
                    onClick={handleRejectNonEssential}
                    style={secondaryBtn}
                    onMouseEnter={(e) => {
                      e.currentTarget.style.borderColor = ROLE.primaryCta
                      e.currentTarget.style.background = 'var(--accent-soft)'
                    }}
                    onMouseLeave={(e) => {
                      e.currentTarget.style.borderColor = COLOR.divider
                      e.currentTarget.style.background = 'transparent'
                    }}
                  >
                    Reject non-essential
                  </button>
                  <button
                    onClick={() => setShowPreferences(true)}
                    style={ghostBtn}
                    onMouseEnter={(e) => { e.currentTarget.style.color = COLOR.ink }}
                    onMouseLeave={(e) => { e.currentTarget.style.color = COLOR.inkSoft }}
                  >
                    <Settings className="w-3.5 h-3.5" />
                    Customize
                  </button>
                </div>
              </div>
            </div>
          ) : (
            /* ── Preferences panel ── */
            <div style={{ padding: '20px 22px' }}>
              <div style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                marginBottom: 16,
              }}>
                <div style={eyebrow}>
                  <span style={eyebrowDot} />
                  Customize cookies
                </div>
                <button
                  onClick={() => {
                    setShowPreferences(false)
                    if (forceOpen) {
                      setVisible(false)
                      onClose?.()
                    }
                  }}
                  style={{
                    background: 'transparent',
                    border: 'none',
                    color: COLOR.inkMute,
                    cursor: 'pointer',
                    padding: 4,
                    transition: '160ms ease',
                    display: 'inline-flex',
                  }}
                  onMouseEnter={(e) => { e.currentTarget.style.color = COLOR.ink }}
                  onMouseLeave={(e) => { e.currentTarget.style.color = COLOR.inkMute }}
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginBottom: 18 }}>
                {/* Necessary — always on */}
                <div style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  padding: 14,
                  borderRadius: 10,
                  background: 'rgba(255,255,255,0.025)',
                  border: `1px solid ${COLOR.hairline}`,
                }}>
                  <div>
                    <p style={{ margin: 0, color: COLOR.ink, fontSize: 14, fontWeight: 600 }}>
                      Necessary
                    </p>
                    <p style={{ margin: '2px 0 0', color: COLOR.inkMute, fontSize: 12, lineHeight: 1.4 }}>
                      Authentication, security, and core functionality.
                    </p>
                  </div>
                  <span style={{
                    fontFamily: FONT.mono,
                    fontSize: 9.5,
                    fontWeight: 700,
                    letterSpacing: '0.20em',
                    textTransform: 'uppercase',
                    color: ROLE.indicator,
                    padding: '4px 10px',
                    borderRadius: 999,
                    background: 'var(--accent-soft)',
                    border: `1px solid var(--accent-line)`,
                  }}>
                    Always on
                  </span>
                </div>

                {/* Analytics */}
                <ToggleRow
                  label="Analytics"
                  description="Usage patterns, error tracking, performance metrics."
                  checked={analytics}
                  onChange={setAnalytics}
                />

                {/* Marketing */}
                <ToggleRow
                  label="Marketing"
                  description="Ad conversion tracking (Meta Pixel, Google Ads)."
                  checked={marketing}
                  onChange={setMarketing}
                />
              </div>

              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                <button
                  onClick={handleSavePreferences}
                  style={primaryBtn}
                  onMouseEnter={(e) => { e.currentTarget.style.filter = 'brightness(1.08)' }}
                  onMouseLeave={(e) => { e.currentTarget.style.filter = 'none' }}
                >
                  <Check className="w-3.5 h-3.5" />
                  Save preferences
                </button>
                <button
                  onClick={handleAcceptAll}
                  style={secondaryBtn}
                  onMouseEnter={(e) => {
                    e.currentTarget.style.borderColor = ROLE.primaryCta
                    e.currentTarget.style.background = 'var(--accent-soft)'
                  }}
                  onMouseLeave={(e) => {
                    e.currentTarget.style.borderColor = COLOR.divider
                    e.currentTarget.style.background = 'transparent'
                  }}
                >
                  Accept all
                </button>
              </div>

              <p style={{
                margin: '14px 0 0',
                color: COLOR.inkMute,
                fontSize: 12,
                lineHeight: 1.5,
              }}>
                Read our full{' '}
                <button
                  onClick={() => navigate('/cookie-policy')}
                  style={linkStyle}
                  onMouseEnter={(e) => { e.currentTarget.style.opacity = '0.8' }}
                  onMouseLeave={(e) => { e.currentTarget.style.opacity = '1' }}
                >
                  cookie policy
                </button>{' '}
                for detail on each cookie we set.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

/* ──────────────────────────────────────────────────────────────
 * ToggleRow — labeled cookie-category toggle. Custom switch so
 * we can hit the Clarion teal accent without DaisyUI utilities.
 * ────────────────────────────────────────────────────────────── */
interface ToggleRowProps {
  label: string
  description: string
  checked: boolean
  onChange: (next: boolean) => void
}

function ToggleRow({ label, description, checked, onChange }: ToggleRowProps) {
  return (
    <label style={{
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'space-between',
      padding: 14,
      borderRadius: 10,
      background: 'rgba(255,255,255,0.025)',
      border: `1px solid ${COLOR.hairline}`,
      cursor: 'pointer',
      transition: '160ms ease',
    }}>
      <div>
        <p style={{ margin: 0, color: COLOR.ink, fontSize: 14, fontWeight: 600 }}>
          {label}
        </p>
        <p style={{ margin: '2px 0 0', color: COLOR.inkMute, fontSize: 12, lineHeight: 1.4 }}>
          {description}
        </p>
      </div>
      <span style={{
        position: 'relative',
        width: 38,
        height: 22,
        flexShrink: 0,
        marginLeft: 12,
      }}>
        <input
          type="checkbox"
          checked={checked}
          onChange={(e) => onChange(e.target.checked)}
          style={{ position: 'absolute', opacity: 0, width: '100%', height: '100%', cursor: 'pointer', margin: 0 }}
        />
        <span
          aria-hidden
          style={{
            position: 'absolute',
            inset: 0,
            borderRadius: 999,
            background: checked ? ROLE.primaryCta : COLOR.surface3,
            transition: '160ms ease',
          }}
        />
        <span
          aria-hidden
          style={{
            position: 'absolute',
            top: 3,
            left: checked ? 19 : 3,
            width: 16,
            height: 16,
            borderRadius: '50%',
            background: checked ? COLOR.inkOnTeal : COLOR.ink,
            transition: '160ms ease',
            boxShadow: '0 1px 3px rgba(0,0,0,0.3)',
          }}
        />
      </span>
    </label>
  )
}
