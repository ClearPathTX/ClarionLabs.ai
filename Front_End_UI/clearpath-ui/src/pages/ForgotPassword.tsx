import { useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { authApi } from '../services/authApi'
import { useToast } from '../components/ui/Toast'
import { PasswordReset } from '../components/auth/PasswordReset'
import { AuthFrame } from '../components/auth/AuthFrame'
import { TYPE, FONT, useAuthPalette } from '../lib/clarion-tokens'
import { Btn, Eyebrow, Icon } from '../components/auth/AuthPrimitives'

/* ============================================================
 * /forgot-password — entry-point page where the user requests a
 * password reset email. Wraps the redesigned PasswordReset form
 * (auth/PasswordReset.tsx) and wires the authApi.forgotPassword
 * call. On success, swaps to a confirmation state in the same
 * AuthFrame chrome so the user keeps the visual continuity.
 *
 * NOT to be confused with /reset-password — that's the destination
 * for the link in the email (validates ?token= and lets the user
 * pick a new password).
 * ============================================================ */
export const ForgotPassword = () => {
  const navigate = useNavigate()
  const toast = useToast()
  const formRef = useRef<HTMLDivElement>(null)
  const [submittedEmail, setSubmittedEmail] = useState<string | null>(null)
  const [isLoading, setIsLoading] = useState(false)

  const handleSubmit = async () => {
    const input = formRef.current?.querySelector(
      'input[name="email"], input[type="email"]'
    ) as HTMLInputElement | null
    const email = input?.value?.trim() ?? ''
    if (!email) {
      toast.error('Email is required')
      return
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      toast.error('Please enter a valid email address')
      return
    }
    setIsLoading(true)
    try {
      await authApi.forgotPassword(email)
    } catch {
      // Show success anyway to prevent email enumeration.
    } finally {
      setIsLoading(false)
      setSubmittedEmail(email)
    }
  }

  const handleCancel = () => navigate('/login')

  if (submittedEmail) {
    return <ForgotPasswordSent email={submittedEmail} onBack={handleCancel} />
  }

  return (
    <div ref={formRef} style={{ width: '100%' }}>
      <PasswordReset onSubmit={handleSubmit} onCancel={handleCancel} />
      {isLoading ? (
        <div style={{
          position: 'fixed', inset: 0, background: 'rgba(10,22,40,0.55)',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          color: 'var(--ink)', fontFamily: 'inherit', fontSize: 14, zIndex: 50,
        }}>
          Sending reset link…
        </div>
      ) : null}
    </div>
  )
}

/* ============================================================
 * Success state — keeps the AuthFrame chrome but swaps the body
 * to "Check your email." with the email address echoed back. Same
 * visual primitives as PasswordReset so the transition feels like
 * a state change, not a different page.
 * ============================================================ */
const ForgotPasswordSent = ({ email, onBack }: { email: string; onBack: () => void }) => {
  const { COLOR, ROLE } = useAuthPalette()
  const ringTint = ROLE.eyebrow === COLOR.rose
    ? 'rgba(224,23,102,0.10)' : 'rgba(0,139,130,0.10)'
  const ringEdge = ROLE.eyebrow === COLOR.rose
    ? 'rgba(224,23,102,0.26)' : 'rgba(0,139,130,0.26)'
  return (
    <AuthFrame label="Reset link sent" tall={false}>
      <div style={{ width: '100%', maxWidth: 420, display: 'flex', flexDirection: 'column', gap: 24 }}>
        <div style={{
          width: 52, height: 52, borderRadius: 14,
          background: ringTint, border: `1px solid ${ringEdge}`,
          display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
          color: ROLE.eyebrow,
        }}>
          <Icon name="mail" size={22} color={ROLE.eyebrow} />
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <Eyebrow accent={ROLE.eyebrow}>Check your email</Eyebrow>
          <h1 style={{
            margin: 0,
            fontSize: 'clamp(22px, 2.2vw, 36px)', fontWeight: TYPE.h1Compact.weight,
            letterSpacing: TYPE.h1Compact.tracking, lineHeight: TYPE.h1Compact.leading,
            color: COLOR.ink,
          }}>
            Reset link sent.
          </h1>
          <p style={{
            margin: '4px 0 0',
            fontSize: TYPE.bodySm.size, color: COLOR.inkSoft, lineHeight: 1.55,
          }}>
            If an account exists for{' '}
            <strong style={{ color: COLOR.ink, fontWeight: 600 }}>{email}</strong>, you'll receive a password reset link shortly. The link expires in 15 minutes — check your spam folder if you don't see it.
          </p>
        </div>

        <div style={{
          display: 'flex', alignItems: 'flex-start', gap: 10,
          padding: 14, borderRadius: 10,
          background: COLOR.cardBg,
          border: `1px solid ${COLOR.hairline}`,
          fontSize: 12, color: COLOR.inkMute, lineHeight: 1.55,
        }}>
          <span style={{
            color: ROLE.indicator, flexShrink: 0, marginTop: 2, display: 'inline-flex',
          }}>
            <Icon name="shield-check" size={14} color={ROLE.indicator} />
          </span>
          <span>
            Reset links are single-use, region-locked, and expire in 15 minutes. We'll never email you a password.
          </span>
        </div>

        <div style={{ display: 'flex', gap: 10 }}>
          <Btn kind="secondary" full onClick={onBack}>
            Return to sign in
          </Btn>
        </div>

        <p style={{
          margin: 0, textAlign: 'center',
          fontSize: 11.5, color: COLOR.inkMute, lineHeight: 1.5,
          fontFamily: FONT.mono,
          fontWeight: 600, letterSpacing: '0.14em', textTransform: 'uppercase',
        }}>
          Didn't get the email? Try again from sign-in.
        </p>
      </div>
    </AuthFrame>
  )
}

export default ForgotPassword
