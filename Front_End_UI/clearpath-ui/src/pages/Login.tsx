import React, { useState, useEffect, useRef } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { TYPE, useAuthPalette } from '../lib/clarion-tokens'
import { AuthFrame } from '../components/auth/AuthFrame'
import { Field, Input, Btn, Eyebrow, Icon } from '../components/auth/AuthPrimitives'
import { LoginSplash } from '../components/auth/LoginSplash'
import { saasApi } from '../services/saasApi'

export const Login = () => {
  const { COLOR, ROLE } = useAuthPalette()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const redirectPath = searchParams.get('redirect')

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [isDemoLoading, setIsDemoLoading] = useState(false)
  const [showSplash, setShowSplash] = useState(false)
  const [errors, setErrors] = useState<{ email?: string; password?: string }>({})

  // SSO state
  const [ssoInfo, setSsoInfo] = useState<{
    sso_enabled: boolean
    provider_type: string | null
    org_slug: string | null
  } | null>(null)
  const [checkingSso, setCheckingSso] = useState(false)
  const [showPasswordFallback, setShowPasswordFallback] = useState(false)
  const ssoCheckTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  // Surface sso_error URL param into errors state
  useEffect(() => {
    const ssoError = searchParams.get('sso_error')
    if (ssoError) {
      setErrors({ password: decodeURIComponent(ssoError) })
    }
  }, [searchParams])

  // Surface session-expired notice. Set by apiFetch's 401 interceptor in
  // App.tsx — the user was bounced here after their token aged out and the
  // sliding-window renewal couldn't keep them logged in (e.g. they hit the
  // 24h absolute session cap, or were idle past the next renewal window).
  const sessionExpired = searchParams.get('session_expired') === '1'

  // Clear ALL auth data on mount to ensure fresh login
  useEffect(() => {
    localStorage.removeItem('auth_token')
    localStorage.removeItem('auth_user')
    localStorage.removeItem('saas_token')
    localStorage.removeItem('saas_refresh_token')
    localStorage.removeItem('saas_user')
    localStorage.removeItem('is_saas_user')
    localStorage.removeItem('is_demo_user')
    return () => {
      if (ssoCheckTimerRef.current) clearTimeout(ssoCheckTimerRef.current)
    }
  }, [])

  // Check if email domain has SSO configured (debounced on blur)
  const checkSSODomain = async (emailValue: string) => {
    if (!emailValue || !emailValue.includes('@')) {
      setSsoInfo(null)
      return
    }
    setCheckingSso(true)
    try {
      const result = await saasApi.checkSSODomain(emailValue)
      setSsoInfo(result)
      if (result.sso_enabled) {
        setShowPasswordFallback(false)
      }
    } catch {
      setSsoInfo(null)
    } finally {
      setCheckingSso(false)
    }
  }

  const handleSSOLogin = () => {
    if (!ssoInfo?.org_slug || !ssoInfo?.provider_type) return
    window.location.href = saasApi.getSSOLoginUrl(ssoInfo.org_slug, ssoInfo.provider_type)
  }

  const handleDemoLogin = async () => {
    setIsDemoLoading(true)
    setErrors({})
    try {
      const result = await saasApi.demoLogin()

      // Store SaaS auth data for SaaSProtectedRoute bridging
      localStorage.setItem('saas_token', result.access_token)
      localStorage.setItem('saas_user', JSON.stringify({
        user_id: result.user_id,
        email: 'demo@clarionlabs.ai',
        first_name: 'Demo',
        last_name: 'User',
        company_name: 'Serenity Springs Recovery',
        subscription_tier: 'professional',
        subscription_status: 'active',
      }))
      localStorage.setItem('is_saas_user', 'true')
      localStorage.setItem('is_demo_user', 'true')

      setShowSplash(true)
      setTimeout(() => navigate('/saas/dashboard'), 2400)
    } catch (error) {
      setErrors({ password: error instanceof Error ? error.message : 'Demo unavailable' })
      setIsDemoLoading(false)
    }
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setErrors({})

    const newErrors: { email?: string; password?: string } = {}
    if (!email) newErrors.email = 'Email is required'
    if (!password) newErrors.password = 'Password is required'

    if (Object.keys(newErrors).length > 0) {
      setErrors(newErrors)
      return
    }

    setIsLoading(true)

    try {
      const response = await saasApi.login(email, password)

      // Navigate to redirect path if provided (only relative paths), otherwise by user type
      const destination = (redirectPath && redirectPath.startsWith('/'))
        ? redirectPath
        : (response.user_type === 'saas' ? '/saas/dashboard' : '/home')

      setShowSplash(true)
      setTimeout(() => navigate(destination), 2400)
    } catch (error) {
      const errorMessage = error instanceof Error ? error.message : 'Login failed'
      setErrors({ password: errorMessage })
      setIsLoading(false)
    }
  }

  const primaryDisabledStyle: React.CSSProperties = isLoading
    ? { pointerEvents: 'none', opacity: 0.6 }
    : {}

  return (
    <>
      <AuthFrame label="Sign in" tall={false} onDemoClick={handleDemoLogin}>
        <div style={{ width: '100%', maxWidth: 420, display: 'flex', flexDirection: 'column', gap: 28 }}>
          {/* Eyebrow + headline */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <Eyebrow accent={ROLE.eyebrow}>Sign in</Eyebrow>
            <h1
              style={{
                margin: 0,
                fontSize: 'clamp(24px, 2.4vw, 38px)',
                fontWeight: TYPE.h1.weight,
                letterSpacing: TYPE.h1.tracking,
                lineHeight: TYPE.h1.leading,
                color: COLOR.ink,
              }}
            >
              Welcome back.
            </h1>
            <p
              style={{
                margin: '4px 0 0',
                fontSize: TYPE.body.size,
                color: COLOR.inkSoft,
                lineHeight: TYPE.body.leading,
              }}
            >
              Sign in to your ClarionLabs workspace.
            </p>
          </div>

          {sessionExpired && (
            <div
              role="status"
              style={{
                padding: '10px 14px',
                borderRadius: 8,
                background: 'rgba(244, 162, 97, 0.12)',
                border: '1px solid rgba(244, 162, 97, 0.35)',
                color: COLOR.ink,
                fontSize: TYPE.body.size,
                lineHeight: TYPE.body.leading,
              }}
            >
              Your session expired. Sign in again to pick up where you left off.
            </div>
          )}

          <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
            <Field label="Work email">
              <Input
                icon="mail"
                type="email"
                name="email"
                autoComplete="email"
                placeholder="you@yourfacility.com"
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value)
                  if (ssoInfo) setSsoInfo(null)
                }}
                onBlur={() => {
                  if (ssoCheckTimerRef.current) clearTimeout(ssoCheckTimerRef.current)
                  ssoCheckTimerRef.current = setTimeout(() => checkSSODomain(email), 300)
                }}
                accent={ROLE.focus}
              />
            </Field>

            {errors.email && (
              <p style={{ margin: 0, fontSize: 12, color: COLOR.rose }}>{errors.email}</p>
            )}

            {/* SSO branch */}
            {ssoInfo?.sso_enabled && !showPasswordFallback ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 10,
                    padding: 14,
                    borderRadius: 10,
                    background: 'rgba(0,139,130,0.10)',
                    border: '1px solid rgba(0,139,130,0.26)',
                    fontSize: 13,
                    color: COLOR.ink,
                  }}
                >
                  <Icon name="shield-check" size={16} color={ROLE.indicator} />
                  <span>Your organization uses Single Sign-On.</span>
                </div>
                <div style={primaryDisabledStyle}>
                  <Btn
                    kind="primary"
                    full
                    accent={ROLE.primaryCta}
                    type="button"
                    iconRight="arrow-right"
                    onClick={handleSSOLogin}
                  >
                    Continue with SSO
                  </Btn>
                </div>
                <button
                  type="button"
                  onClick={() => setShowPasswordFallback(true)}
                  style={{
                    background: 'transparent',
                    border: 'none',
                    color: COLOR.inkMute,
                    fontSize: 12,
                    cursor: 'pointer',
                    padding: 6,
                  }}
                >
                  Use password instead
                </button>
              </div>
            ) : (
              <>
                {checkingSso && (
                  <p style={{ fontSize: 12, color: COLOR.inkMute, margin: 0 }}>Checking SSO…</p>
                )}

                <Field
                  label="Password"
                  side={
                    <a
                      onClick={(e) => {
                        e.preventDefault()
                        navigate('/forgot-password')
                      }}
                      style={{
                        color: ROLE.link,
                        textDecoration: 'none',
                        fontWeight: 600,
                        cursor: 'pointer',
                      }}
                    >
                      Forgot?
                    </a>
                  }
                >
                  <Input
                    icon="lock"
                    type="password"
                    name="password"
                    autoComplete="current-password"
                    placeholder="••••••••••••"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    accent={ROLE.focus}
                  />
                </Field>
                {errors.password && (
                  <p style={{ margin: 0, fontSize: 12, color: COLOR.rose }}>{errors.password}</p>
                )}
                <div style={primaryDisabledStyle}>
                  <Btn
                    kind="primary"
                    full
                    accent={ROLE.primaryCta}
                    type="submit"
                    iconRight="arrow-right"
                  >
                    {isLoading ? 'Signing in…' : 'Sign in'}
                  </Btn>
                </div>
              </>
            )}
          </form>

          {/* Secondary actions */}
          <div
            style={{
              display: 'flex',
              flexDirection: 'column',
              gap: 10,
              paddingTop: 14,
              borderTop: `1px solid ${COLOR.hairline}`,
            }}
          >
            <Btn kind="secondary" type="button" onClick={() => navigate('/saas/register')}>
              Sign up for ClarionLabs
            </Btn>
            <button
              type="button"
              onClick={handleDemoLogin}
              disabled={isDemoLoading}
              style={{
                background: 'transparent',
                border: 'none',
                color: COLOR.inkMute,
                fontSize: 12,
                cursor: isDemoLoading ? 'not-allowed' : 'pointer',
                padding: 6,
                opacity: isDemoLoading ? 0.6 : 1,
              }}
            >
              {isDemoLoading ? 'Loading demo…' : 'Try interactive demo · No sign-up'}
            </button>
          </div>
        </div>
      </AuthFrame>

      {showSplash && <LoginSplash />}
    </>
  )
}
