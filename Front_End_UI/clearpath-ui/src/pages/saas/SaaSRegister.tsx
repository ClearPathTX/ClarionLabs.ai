import React, { useState, useEffect, useRef } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  Elements,
  PaymentElement,
  useStripe,
  useElements,
} from '@stripe/react-stripe-js'
import { loadStripe, type Stripe } from '@stripe/stripe-js'
import { FONT, TYPE, useAuthPalette } from '../../lib/clarion-tokens'
import { SignUpAccount } from '../../components/auth/SignUpAccount'
import { SignUpConnect } from '../../components/auth/SignUpConnect'
import { AuthFrame } from '../../components/auth/AuthFrame'
import { Btn, Eyebrow } from '../../components/auth/AuthPrimitives'
import { LoginSplash } from '../../components/auth/LoginSplash'
import { useToast } from '../../components/ui/Toast'
import { saasApi } from '../../services/saasApi'
import { validatePassword } from '../../lib/passwordValidation'
import { BILLING_ENABLED } from '../../lib/featureFlags'

// Lazy-init Stripe.js. While billing is disabled we never load it, so the
// SDK isn't pulled into the bundle's runtime path and there's no console
// warning from passing an empty publishable key.
const stripePromise: Promise<Stripe | null> | null = BILLING_ENABLED
  ? loadStripe(import.meta.env.VITE_STRIPE_PUBLISHABLE_KEY || '')
  : null

type Step = 1 | 2 | 3

interface AccountFormData {
  firstName: string
  lastName: string
  companyName: string
  email: string
  password: string
}

/* ============================================================
 * Step 3 — Embedded Stripe payment
 *  Reskinned to match the auth-redesign visual language while
 *  preserving the original Stripe Elements + clientSecret flow.
 * ============================================================ */
interface PaymentStepProps {
  onBack: () => void
  onSuccess: () => void
}

const PaymentStep = ({ onBack, onSuccess }: PaymentStepProps) => {
  const { COLOR, ROLE } = useAuthPalette()
  const stripe = useStripe()
  const elements = useElements()
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!stripe || !elements) return

    setIsLoading(true)
    setError('')

    const { error: stripeError, paymentIntent } = await stripe.confirmPayment({
      elements,
      confirmParams: {
        return_url: `${window.location.origin}/saas/dashboard`,
      },
      redirect: 'if_required',
    })

    if (stripeError) {
      setError(stripeError.message || 'Payment failed')
      setIsLoading(false)
      return
    }

    if (paymentIntent?.status === 'succeeded' || paymentIntent?.status === 'processing') {
      onSuccess()
    } else {
      setError('Payment could not be confirmed. Please try again.')
      setIsLoading(false)
    }
  }

  return (
    <form
      onSubmit={handleSubmit}
      style={{ width: '100%', maxWidth: 460, display: 'flex', flexDirection: 'column', gap: 22 }}
    >
      {/* Progress strip — both segments active */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <div style={{ display: 'flex', gap: 6, flex: 1 }}>
            <span style={{ flex: 1, height: 3, background: ROLE.primaryCta, borderRadius: 2 }} />
            <span style={{ flex: 1, height: 3, background: ROLE.primaryCta, borderRadius: 2 }} />
          </div>
          <span
            style={{
              fontFamily: FONT.mono,
              fontSize: 10,
              fontWeight: 700,
              letterSpacing: '0.20em',
              textTransform: 'uppercase',
              color: COLOR.inkMute,
            }}
          >
            Step 3 · Payment
          </span>
        </div>

        <Eyebrow accent={ROLE.eyebrow}>Final step</Eyebrow>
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
          Confirm your subscription.
        </h1>
        <p
          style={{
            margin: '4px 0 0',
            fontSize: TYPE.bodySm.size,
            color: COLOR.inkSoft,
            lineHeight: TYPE.bodySm.leading,
          }}
        >
          $500/month · 14-day free trial · cancel anytime.
        </p>
      </div>

      {/* Plan summary card */}
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          padding: '16px 18px',
          background: COLOR.cardBg,
          border: `1px solid ${COLOR.hairline}`,
          borderRadius: 12,
        }}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          <span style={{ color: COLOR.ink, fontSize: 15, fontWeight: 600, letterSpacing: '-0.005em' }}>
            ClarionLabs Pro
          </span>
          <span style={{ color: COLOR.inkMute, fontSize: 11.5 }}>
            Billed monthly · cancel anytime
          </span>
        </div>
        <div style={{ textAlign: 'right' }}>
          <div style={{ color: COLOR.ink, fontSize: 22, fontWeight: 700, letterSpacing: '-0.02em' }}>
            $500
          </div>
          <div style={{ color: COLOR.inkMute, fontSize: 11 }}>/month</div>
        </div>
      </div>

      {/* Stripe Payment Element — themed to match the dark auth surface */}
      <div
        style={{
          padding: '14px 14px',
          background: COLOR.inputBg,
          border: `1px solid ${COLOR.hairline}`,
          borderRadius: 10,
        }}
      >
        <PaymentElement
          options={{
            layout: 'tabs',
          }}
        />
      </div>

      {error ? (
        <div
          style={{
            padding: '10px 12px',
            background: 'rgba(224,23,102,0.08)',
            border: '1px solid rgba(224,23,102,0.30)',
            borderRadius: 10,
            color: COLOR.rose,
            fontSize: 13,
            textAlign: 'center',
          }}
        >
          {error}
        </div>
      ) : null}

      <div style={{ display: 'flex', gap: 10 }}>
        <Btn kind="secondary" onClick={onBack}>
          Back
        </Btn>
        <Btn
          kind="primary"
          full
          accent={ROLE.primaryCta}
          iconRight="arrow-right"
          type="submit"
        >
          {isLoading ? 'Processing…' : 'Start free trial'}
        </Btn>
      </div>

      <p
        style={{
          margin: 0,
          textAlign: 'center',
          fontSize: 11.5,
          color: COLOR.inkMute,
          lineHeight: 1.5,
          fontFamily: FONT.mono,
          fontWeight: 600,
          letterSpacing: '0.14em',
          textTransform: 'uppercase',
        }}
      >
        Secured by Stripe · 256-bit encryption
      </p>
    </form>
  )
}

/* ============================================================
 * SaaSRegister — Three-step provisioning
 *   Step 1 — Account (SignUpAccount)
 *   Step 2 — Connect first source (SignUpConnect)
 *   Step 3 — Payment (Stripe Elements, preserved from prior impl)
 * ============================================================ */
export const SaaSRegister = () => {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const invitationToken = searchParams.get('invitation_token')
  const toast = useToast()

  const [step, setStep] = useState<Step>(1)
  const [isLoading, setIsLoading] = useState(false)
  const [formData, setFormData] = useState<AccountFormData | null>(null)
  const [clientSecret, setClientSecret] = useState('')
  const [showSplash, setShowSplash] = useState(false)

  // Loaded once on mount when ?invitation_token=... is present. Drives the
  // invitation-aware version of SignUpAccount (locked email, hidden company
  // field, "Join {org}" headline). Null until resolved; on error we redirect
  // to /saas/invite/accept so the dedicated error UI shows the right copy.
  const [invitationPreview, setInvitationPreview] = useState<{
    org_name: string
    role: string
    inviter_name: string | null
    email: string
    expires_at: string
    status: string
  } | null>(null)

  // Refs used to read uncontrolled values from the design components.
  const step1Ref = useRef<HTMLDivElement>(null)
  const step2Ref = useRef<HTMLDivElement>(null)

  // Clear any existing SaaS auth data on mount so registration is fresh.
  useEffect(() => {
    localStorage.removeItem('saas_token')
    localStorage.removeItem('saas_refresh_token')
    localStorage.removeItem('saas_user')
  }, [])

  // Resolve invitation metadata for invitee registrations. On any failure
  // (404 invalid, 410 expired/accepted/revoked) bounce to the dedicated
  // accept page so the user sees the right error state instead of a
  // half-broken registration form.
  useEffect(() => {
    if (!invitationToken) return
    let cancelled = false
    saasApi.previewInvitation(invitationToken)
      .then((preview) => {
        if (!cancelled) setInvitationPreview(preview)
      })
      .catch((err) => {
        if (cancelled) return
        const msg = err instanceof Error ? err.message : 'Invalid invitation'
        toast.error(msg)
        navigate(`/saas/invite/accept?token=${encodeURIComponent(invitationToken)}`)
      })
    return () => { cancelled = true }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [invitationToken])

  // ----- Step 1 submit: read fields from SignUpAccount's internal <form>
  const handleStep1Continue = async () => {
    const form = step1Ref.current?.querySelector('form') as HTMLFormElement | null
    if (!form) {
      toast.error('Could not read account form. Please refresh and try again.')
      return
    }
    const fd = new FormData(form)
    const firstName = String(fd.get('firstName') || '').trim()
    const lastName = String(fd.get('lastName') || '').trim()
    const companyName = String(fd.get('org') || '').trim()
    // For invited users the email field is readOnly and the invitation is
    // bound to that exact address — trust the preview, not the FormData
    // (defends against devtools tampering; backend would reject mismatches
    // anyway, but this gives a clearer client-side experience).
    const email = invitationPreview
      ? invitationPreview.email
      : String(fd.get('email') || '').trim()
    const password = String(fd.get('password') || '')
    const confirm = String(fd.get('passwordConfirm') || '')

    // Validation — same rules the original page enforced.
    if (!firstName) {
      toast.error('First name is required')
      return
    }
    if (!lastName) {
      toast.error('Last name is required')
      return
    }
    if (!invitationToken && !companyName) {
      toast.error('Company name is required')
      return
    }
    if (!email) {
      toast.error('Email is required')
      return
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      toast.error('Invalid email format')
      return
    }
    if (!password) {
      toast.error('Password is required')
      return
    }
    if (!validatePassword(password).allMet) {
      toast.error('Password does not meet all requirements')
      return
    }
    if (password !== confirm) {
      toast.error('Passwords do not match')
      return
    }

    // Persist the account form so we can submit when the user reaches payment.
    setFormData({ firstName, lastName, companyName, email, password })

    // Invitation users skip both connect + payment — they join an existing org.
    if (invitationToken) {
      setIsLoading(true)
      try {
        await saasApi.register({
          email,
          password,
          company_name: companyName,
          first_name: firstName,
          last_name: lastName,
          invitation_token: invitationToken,
        } as Parameters<typeof saasApi.register>[0])
        toast.success('Welcome aboard!')
        setShowSplash(true)
        setTimeout(() => navigate('/saas/dashboard'), 2400)
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Registration failed'
        toast.error(msg)
      } finally {
        setIsLoading(false)
      }
      return
    }

    // Move to step 2 — connect first source.
    setStep(2)
  }

  // ----- Step 2 submit: register the account, then create subscription, then advance to payment
  // NOTE: The first-source picker inside SignUpConnect is internal state with no callback.
  // We do not capture which source the user picked here; they will be prompted again
  // post-registration via the standard OAuth-connect flow on the dashboard onboarding.
  // TODO: Once SignUpConnect exposes the picked source via callback or hidden input,
  //       wire it through to a saasApi method that records the preferred first source.
  const handleStep2Launch = async () => {
    if (!formData) {
      toast.error('Account details missing — returning to step 1.')
      setStep(1)
      return
    }

    // (Best-effort) capture invites textarea value for later — currently unused server-side.
    // The invites field has no `name`, so we read by placeholder match.
    const form2 = step2Ref.current
    let invites = ''
    if (form2) {
      const inviteInput = form2.querySelector(
        'input[placeholder*="@"]'
      ) as HTMLInputElement | null
      invites = inviteInput?.value?.trim() || ''
    }
    if (invites) {
      // TODO: forward `invites` to a teammate-invitation endpoint once available.
    }

    setIsLoading(true)
    try {
      // Register the user (no Stripe customer yet — only created when subscribing).
      await saasApi.register({
        email: formData.email,
        password: formData.password,
        company_name: formData.companyName,
        first_name: formData.firstName,
        last_name: formData.lastName,
      } as Parameters<typeof saasApi.register>[0])

      // Billing disabled: skip Step 3 entirely and land the user on the
      // dashboard. The org is already in trialing status from /register so
      // the 14-day trial is active. Re-enables when VITE_BILLING_ENABLED=true.
      if (!BILLING_ENABLED) {
        handlePaymentSuccess()
        return
      }

      // Create subscription and get client_secret for embedded payment.
      const { client_secret } = await saasApi.createSubscription()
      setClientSecret(client_secret)
      setStep(3)
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Registration failed'
      toast.error(msg)
    } finally {
      setIsLoading(false)
    }
  }

  // ----- Final success after Stripe confirms
  const handlePaymentSuccess = () => {
    toast.success('Welcome to ClarionLabs!')
    setShowSplash(true)
    setTimeout(() => navigate('/saas/dashboard'), 2400)
  }

  // ============================================================
  // Render — one step at a time. AuthFrame wraps each step.
  // ============================================================
  if (step === 1) {
    return (
      <>
        <div ref={step1Ref}>
          <SignUpAccount
            onContinue={handleStep1Continue}
            onSignInLink={() => navigate('/saas/login')}
            invitation={invitationPreview ? {
              orgName: invitationPreview.org_name,
              role: invitationPreview.role,
              inviterName: invitationPreview.inviter_name,
              lockedEmail: invitationPreview.email,
            } : undefined}
          />
          {isLoading ? (
            <div
              style={{
                position: 'fixed',
                inset: 0,
                background: 'rgba(10,22,40,0.55)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: COLOR.ink,
                fontFamily: FONT.sans,
                fontSize: 14,
                zIndex: 50,
              }}
            >
              Provisioning your workspace…
            </div>
          ) : null}
        </div>
        {showSplash && (
          <LoginSplash
            eyebrow="Workspace provisioned"
            headline="You're in."
            subtitle="Spinning up your dashboard…"
          />
        )}
      </>
    )
  }

  if (step === 2) {
    return (
      <div ref={step2Ref}>
        <SignUpConnect
          onLaunch={handleStep2Launch}
          onBack={() => setStep(1)}
        />
        {isLoading ? (
          <div
            style={{
              position: 'fixed',
              inset: 0,
              background: 'rgba(10,22,40,0.55)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: COLOR.ink,
              fontFamily: FONT.sans,
              fontSize: 14,
              zIndex: 50,
            }}
          >
            Setting up your subscription…
          </div>
        ) : null}
      </div>
    )
  }

  // step === 3
  return (
    <>
      <AuthFrame label="Sign up · Step 3" tall>
        {clientSecret ? (
          <Elements stripe={stripePromise} options={{ clientSecret }}>
            <PaymentStep
              onBack={() => setStep(2)}
              onSuccess={handlePaymentSuccess}
            />
          </Elements>
        ) : (
          <div
            style={{
              width: '100%',
              maxWidth: 460,
              display: 'flex',
              flexDirection: 'column',
              gap: 16,
              color: COLOR.inkSoft,
              fontFamily: FONT.sans,
              fontSize: 14,
              textAlign: 'center',
            }}
          >
            Setting up payment…
            <Btn kind="secondary" onClick={handlePaymentSuccess}>
              Start 14-day free trial instead
            </Btn>
          </div>
        )}
      </AuthFrame>
      {showSplash && (
        <LoginSplash
          eyebrow="Workspace ready"
          headline="Welcome to ClarionLabs."
          subtitle="Loading your dashboard…"
        />
      )}
    </>
  )
}

export default SaaSRegister
