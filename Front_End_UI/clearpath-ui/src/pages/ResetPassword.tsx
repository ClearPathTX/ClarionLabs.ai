import React, { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { TYPE, useAuthPalette } from '../lib/clarion-tokens'
import { AuthFrame } from '../components/auth/AuthFrame'
import { Field, Input as AuthInput, Btn, Eyebrow, PasswordRules } from '../components/auth/AuthPrimitives'
import { ClarionMarkSpin } from '../components/brand/ClarionMark'
import { useToast } from '../components/ui/Toast'
import { authApi } from '../services/authApi'
import { validatePassword } from '../lib/passwordValidation'

type PageState = 'loading' | 'valid' | 'invalid' | 'success'

/* ============================================================
 * ResetPassword — token-based recovery flow
 * ------------------------------------------------------------
 * Wiring preserved: validateResetToken on mount, resetPassword
 * on submit. The /loading, /invalid, and /success states render
 * minimal centered cards on var(--canvas). The /valid state
 * uses AuthFrame + custom form (the redesign's PasswordReset
 * screen is the email-capture flow, not the password-update
 * one, so we build the update form by hand here).
 * ============================================================ */
export const ResetPassword = () => {
  const { COLOR, ROLE } = useAuthPalette()
  const navigate = useNavigate()
  const toast = useToast()
  const [searchParams] = useSearchParams()
  const token = searchParams.get('token')

  const [pageState, setPageState] = useState<PageState>('loading')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [errors, setErrors] = useState<{ password?: string; confirmPassword?: string }>({})

  // Auth surface is locked to light mode — the loading/invalid/success
  // states render outside AuthFrame so we flip the body class here too.
  // Snapshot prior mode class precisely and restore on unmount — never
  // strip mode-light when the user was already in light, or the dashboard
  // they navigate to renders with no theme class at all.
  useEffect(() => {
    if (typeof document === 'undefined') return
    const body = document.body
    const hadLight = body.classList.contains('mode-light')
    const hadDark = body.classList.contains('mode-dark')
    body.classList.add('mode-light')
    body.classList.remove('mode-dark')
    return () => {
      if (!hadLight) body.classList.remove('mode-light')
      if (hadDark) body.classList.add('mode-dark')
    }
  }, [])

  // Validate token on mount
  useEffect(() => {
    if (!token) {
      setPageState('invalid')
      return
    }

    const validateToken = async () => {
      try {
        const data = await authApi.validateResetToken(token)
        if (data.valid) {
          setEmail(data.email || '')
          setPageState('valid')
        } else {
          setPageState('invalid')
        }
      } catch (error) {
        setPageState('invalid')
      }
    }

    validateToken()
  }, [token])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setErrors({})

    const newErrors: { password?: string; confirmPassword?: string } = {}

    if (!password) {
      newErrors.password = 'Password is required'
    } else if (!validatePassword(password).allMet) {
      newErrors.password = 'Password does not meet all requirements'
    }

    if (!confirmPassword) {
      newErrors.confirmPassword = 'Please confirm your password'
    } else if (password !== confirmPassword) {
      newErrors.confirmPassword = 'Passwords do not match'
    }

    if (Object.keys(newErrors).length > 0) {
      setErrors(newErrors)
      if (newErrors.password) toast.error(newErrors.password)
      return
    }

    setIsLoading(true)
    try {
      await authApi.resetPassword(token!, password)
      setPageState('success')
    } catch (error) {
      const errorMessage = error instanceof Error ? error.message : 'Failed to reset password'
      toast.error(errorMessage)
      setErrors({ password: errorMessage })
    } finally {
      setIsLoading(false)
    }
  }

  const allRulesMet = validatePassword(password).allMet
  const canSubmit = allRulesMet && confirmPassword.length > 0 && password === confirmPassword

  // ──────────────────────────────────────────────────────────
  // Loading state
  // ──────────────────────────────────────────────────────────
  if (pageState === 'loading') {
    return (
      <div
        style={{
          minHeight: '100vh',
          background: 'var(--canvas)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          padding: 24,
        }}
      >
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 18 }}>
          <ClarionMarkSpin size={64} ink={COLOR.ink} accent={COLOR.rose} />
          <p
            style={{
              margin: 0,
              fontSize: TYPE.bodySm.size,
              color: 'var(--ink-soft)',
              lineHeight: TYPE.bodySm.leading,
            }}
          >
            Validating reset link...
          </p>
        </div>
      </div>
    )
  }

  // ──────────────────────────────────────────────────────────
  // Invalid token state
  // ──────────────────────────────────────────────────────────
  if (pageState === 'invalid') {
    return (
      <div
        style={{
          minHeight: '100vh',
          background: 'var(--canvas)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          padding: 24,
        }}
      >
        <div
          style={{
            width: '100%',
            maxWidth: 420,
            display: 'flex',
            flexDirection: 'column',
            gap: 16,
            padding: 32,
            background: COLOR.cardBg,
            border: `1px solid ${COLOR.cardBorder}`,
            borderRadius: 16,
          }}
        >
          <Eyebrow accent={ROLE.eyebrow}>EXPIRED</Eyebrow>
          <h1
            style={{
              margin: 0,
              fontSize: 'clamp(22px, 2.2vw, 36px)',
              fontWeight: TYPE.h1Compact.weight,
              letterSpacing: TYPE.h1Compact.tracking,
              lineHeight: TYPE.h1Compact.leading,
              color: COLOR.ink,
            }}
          >
            Link no longer valid.
          </h1>
          <p
            style={{
              margin: 0,
              fontSize: TYPE.bodySm.size,
              color: COLOR.inkSoft,
              lineHeight: 1.55,
            }}
          >
            This password reset link is invalid or has expired. Please request a new one.
          </p>
          <div style={{ marginTop: 8 }}>
            <Btn kind="primary" full accent={ROLE.primaryCta} onClick={() => navigate('/login')}>
              Return to login
            </Btn>
          </div>
        </div>
      </div>
    )
  }

  // ──────────────────────────────────────────────────────────
  // Success state
  // ──────────────────────────────────────────────────────────
  if (pageState === 'success') {
    return (
      <div
        style={{
          minHeight: '100vh',
          background: 'var(--canvas)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          padding: 24,
        }}
      >
        <div
          style={{
            width: '100%',
            maxWidth: 420,
            display: 'flex',
            flexDirection: 'column',
            gap: 16,
            padding: 32,
            background: COLOR.cardBg,
            border: `1px solid ${COLOR.cardBorder}`,
            borderRadius: 16,
          }}
        >
          <Eyebrow accent={ROLE.eyebrow}>DONE</Eyebrow>
          <h1
            style={{
              margin: 0,
              fontSize: 'clamp(22px, 2.2vw, 36px)',
              fontWeight: TYPE.h1Compact.weight,
              letterSpacing: TYPE.h1Compact.tracking,
              lineHeight: TYPE.h1Compact.leading,
              color: COLOR.ink,
            }}
          >
            Password reset.
          </h1>
          <p
            style={{
              margin: 0,
              fontSize: TYPE.bodySm.size,
              color: COLOR.inkSoft,
              lineHeight: 1.55,
            }}
          >
            Your password has been updated. Sign in with your new password.
          </p>
          <div style={{ marginTop: 8 }}>
            <Btn
              kind="primary"
              full
              accent={ROLE.primaryCta}
              iconRight="arrow-right"
              onClick={() => navigate('/login')}
            >
              Go to sign-in
            </Btn>
          </div>
        </div>
      </div>
    )
  }

  // ──────────────────────────────────────────────────────────
  // Valid token — show password update form inside AuthFrame
  // ──────────────────────────────────────────────────────────
  return (
    <AuthFrame label="Reset password" tall={false}>
      <div style={{ width: '100%', maxWidth: 420, display: 'flex', flexDirection: 'column', gap: 24 }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <Eyebrow accent={ROLE.eyebrow}>RECOVERY</Eyebrow>
          <h1
            style={{
              margin: 0,
              fontSize: 'clamp(22px, 2.2vw, 36px)',
              fontWeight: TYPE.h1Compact.weight,
              letterSpacing: TYPE.h1Compact.tracking,
              lineHeight: TYPE.h1Compact.leading,
              color: COLOR.ink,
            }}
          >
            Set a new password.
          </h1>
          <p
            style={{
              margin: '4px 0 0',
              fontSize: TYPE.bodySm.size,
              color: COLOR.inkSoft,
              lineHeight: 1.55,
            }}
          >
            for {email}
          </p>
        </div>

        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <Field label="New password">
            <AuthInput
              icon="lock"
              type="password"
              name="password"
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              accent={ROLE.focus}
            />
          </Field>

          <PasswordRules value={password} accent={ROLE.primaryCta} />

          <Field label="Confirm password">
            <AuthInput
              icon="lock"
              type="password"
              name="confirmPassword"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              accent={ROLE.focus}
            />
          </Field>

          {errors.confirmPassword ? (
            <p style={{ color: COLOR.rose, fontSize: 12, margin: '-8px 0 0' }}>
              {errors.confirmPassword}
            </p>
          ) : null}

          <div
            style={{
              opacity: canSubmit && !isLoading ? 1 : 0.5,
              pointerEvents: canSubmit && !isLoading ? 'auto' : 'none',
              marginTop: 4,
            }}
          >
            <Btn kind="primary" full accent={ROLE.primaryCta} type="submit" iconRight="arrow-right">
              {isLoading ? 'Resetting...' : 'Reset password'}
            </Btn>
          </div>
        </form>
      </div>
    </AuthFrame>
  )
}

export default ResetPassword
