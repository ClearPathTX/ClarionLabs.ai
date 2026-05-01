import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { TYPE, useAuthPalette } from '../../lib/clarion-tokens'
import { Btn, Eyebrow } from '../../components/auth/AuthPrimitives'
import { ClarionMark, ClarionMarkSpin } from '../../components/brand/ClarionMark'
import { saasApi } from '../../services/saasApi'

/* ============================================================
 * SaaSVerifyEmail — leaf transactional confirmation screen
 * ------------------------------------------------------------
 * Calls saasApi.verifyEmail(token) on mount. No AuthFrame here
 * — this is a one-off confirmation page, not part of a multi-
 * step flow. Minimal centered shell on var(--canvas). The mark
 * is shown on every state at 56px so the brand identity holds.
 *
 * When a SaaS session token is already present, we treat verify
 * as inline confirmation and auto-redirect into /saas/dashboard
 * after REDIRECT_DELAY_MS instead of asking the user to click
 * through to sign-in.
 * ============================================================ */

const REDIRECT_DELAY_MS = 1500

const friendlyErrorCopy = (raw: string): string => {
  // Backend returns "Invalid or expired verification token" for the truly-invalid
  // case and "Verification token has expired..." for the actually-expired case.
  // Both contain "expired", so check for "invalid" first to distinguish them.
  const lowered = (raw ?? '').toLowerCase()
  if (lowered.includes('invalid')) {
    return 'This verification link is invalid. It may have already been used or copied incorrectly.'
  }
  if (lowered.includes('expired')) {
    return 'This verification link has expired. Request a new one from the login page.'
  }
  return raw || 'Verification failed. The link may have expired.'
}

export const SaaSVerifyEmail = () => {
  const { COLOR, ROLE } = useAuthPalette()
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const token = searchParams.get('token')
  const hasSession =
    typeof window !== 'undefined' && !!window.localStorage.getItem('saas_token')

  const [status, setStatus] = useState<'verifying' | 'success' | 'error'>('verifying')
  const [message, setMessage] = useState('')

  // Auth surface is locked to light mode — match the form pages.
  // Snapshot prior mode class precisely; never leave the body without
  // one or the next page's CSS vars all fall back to undefined.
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

  useEffect(() => {
    if (!token) {
      setStatus('error')
      setMessage('No verification token provided.')
      return
    }

    let redirectTimer: ReturnType<typeof setTimeout> | undefined
    let cancelled = false

    saasApi
      .verifyEmail(token)
      .then((result) => {
        if (cancelled) return
        setStatus('success')
        setMessage(result.message || 'Your email has been verified!')
        if (hasSession) {
          redirectTimer = setTimeout(
            () => navigate('/saas/dashboard'),
            REDIRECT_DELAY_MS,
          )
        }
      })
      .catch((err) => {
        if (cancelled) return
        setStatus('error')
        setMessage(friendlyErrorCopy(err?.message ?? ''))
      })

    return () => {
      cancelled = true
      if (redirectTimer) clearTimeout(redirectTimer)
    }
  }, [token, hasSession, navigate])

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
          alignItems: 'flex-start',
          gap: 18,
          padding: 32,
          background: COLOR.cardBg,
          border: `1px solid ${COLOR.cardBorder}`,
          borderRadius: 16,
        }}
      >
        {status === 'verifying' && (
          <>
            <ClarionMarkSpin size={56} ink={COLOR.ink} accent={COLOR.rose} />
            <Eyebrow accent={ROLE.eyebrow}>VERIFYING</Eyebrow>
            <p
              style={{
                margin: 0,
                fontSize: TYPE.bodySm.size,
                color: COLOR.inkSoft,
                lineHeight: 1.55,
              }}
            >
              Confirming your email...
            </p>
          </>
        )}

        {status === 'success' && (
          <>
            <ClarionMark size={56} ink={COLOR.ink} accent={COLOR.rose} />
            <Eyebrow accent={ROLE.eyebrow}>VERIFIED</Eyebrow>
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
              You're in.
            </h1>
            <p
              style={{
                margin: 0,
                fontSize: TYPE.bodySm.size,
                color: COLOR.inkSoft,
                lineHeight: 1.55,
              }}
            >
              {hasSession ? 'Taking you to your dashboard…' : message}
            </p>
            {!hasSession && (
              <div style={{ width: '100%', marginTop: 6 }}>
                <Btn
                  kind="primary"
                  full
                  accent={ROLE.primaryCta}
                  iconRight="arrow-right"
                  onClick={() => navigate('/login')}
                >
                  Continue to sign-in
                </Btn>
              </div>
            )}
          </>
        )}

        {status === 'error' && (
          <>
            <ClarionMark size={56} ink={COLOR.ink} accent={COLOR.rose} />
            <Eyebrow accent={COLOR.rose}>FAILED</Eyebrow>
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
              We couldn't verify.
            </h1>
            <p
              style={{
                margin: 0,
                fontSize: TYPE.bodySm.size,
                color: COLOR.inkSoft,
                lineHeight: 1.55,
              }}
            >
              {message}
            </p>
            <div style={{ width: '100%', marginTop: 6 }}>
              <Btn
                kind="primary"
                full
                accent={ROLE.primaryCta}
                iconRight="arrow-right"
                onClick={() => navigate('/login')}
              >
                Back to sign-in
              </Btn>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

export default SaaSVerifyEmail
