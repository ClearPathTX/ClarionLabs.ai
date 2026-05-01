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
import { SignUpConnect, type SourceId, type ConnectionState } from '../../components/auth/SignUpConnect'
import { AuthFrame } from '../../components/auth/AuthFrame'
import { Btn, Eyebrow } from '../../components/auth/AuthPrimitives'
import { LoginSplash } from '../../components/auth/LoginSplash'
import { useToast } from '../../components/ui/Toast'
import { saasApi } from '../../services/saasApi'
import type { DiscoveredGoogleAdsAccount, DiscoveredGA4Property, DiscoveryPlatformStatus } from '../../services/saasApi'
import { validatePassword } from '../../lib/passwordValidation'
import { BILLING_ENABLED } from '../../lib/featureFlags'
import { AccountPicker } from '../../components/saas/AccountPicker'
import { CTMCredentialsModal } from '../../components/saas/CTMCredentialsModal'

// Lazy-init Stripe.js. While billing is disabled we never load it, so the
// SDK isn't pulled into the bundle's runtime path and there's no console
// warning from passing an empty publishable key.
const stripePromise: Promise<Stripe | null> | null = BILLING_ENABLED
  ? loadStripe(import.meta.env.VITE_STRIPE_PUBLISHABLE_KEY || '')
  : null

type Step = 1 | 2 | 3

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

  // Dev/preview shortcut: ?step=2 jumps straight into SignUpConnect so the
  // page can be viewed without filling step 1. Submitting from there will
  // fail (no account data) — view-only.
  const stepParam = searchParams.get('step')
  // OAuth bounce-back: CPTS appends `?{service}=connected` to the redirect_after
  // URL. We pass an absolute origin URL with no query string (see handleStep2Connect)
  // so the result is `https://www.clarionlabs.ai/saas/register?google_ads=connected`
  // — no `?step=2`. Infer step 2 from any `*_connected` / `*_error` param so the
  // user lands back on the connect tiles instead of step 1.
  const hasOAuthBounceBack = (
    ['google_ads', 'ga4', 'meta_ads', 'salesforce', 'ctm'] as const
  ).some((s) => {
    const v = searchParams.get(s)
    return v === 'connected' || v === 'error'
  })
  // Refresh-on-step-2 survives via the JWT — once step 1 stores it, an in-flight
  // user refreshing the connect page should land back on step 2, not step 1.
  // Invitation flows skip step 2 entirely, so the token alone shouldn't promote
  // the step there.
  const hasExistingToken = (() => {
    try { return !!localStorage.getItem('saas_token') } catch { return false }
  })()
  const initialStep: Step =
    stepParam === '3' ? 3
    : stepParam === '2' || hasOAuthBounceBack || (hasExistingToken && !invitationToken) ? 2
    : 1
  const [step, setStep] = useState<Step>(initialStep)
  const [isLoading, setIsLoading] = useState(false)
  // formData was used to defer registration until step 2. Now we register
  // immediately on step 1 Continue, so the state isn't needed for resubmit.
  // Still tracked locally inside `handleStep1Continue` for the duration of
  // that one call. Type retained for invitation-token branch readability.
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

  // Connection state for step 2's tiles. Pre-populated from URL params after
  // an OAuth callback bounces back to /saas/register?step=2&{service}=connected.
  const [connectionStates, setConnectionStates] = useState<Partial<Record<SourceId, ConnectionState>>>({})

  // Account-picker modal state — mirrors SaaSConnections so the post-OAuth
  // flow renders the same picker either from registration or from Settings.
  const [showGoogleAdsPicker, setShowGoogleAdsPicker] = useState(false)
  const [discoveredGoogleAdsAccounts, setDiscoveredGoogleAdsAccounts] = useState<DiscoveredGoogleAdsAccount[]>([])
  const [selectedGoogleAdsIds, setSelectedGoogleAdsIds] = useState<Set<string>>(new Set())
  const [activatingGoogleAds, setActivatingGoogleAds] = useState(false)

  const [showGA4Picker, setShowGA4Picker] = useState(false)
  const [discoveredGA4Properties, setDiscoveredGA4Properties] = useState<DiscoveredGA4Property[]>([])
  const [selectedGA4Ids, setSelectedGA4Ids] = useState<Set<string>>(new Set())
  const [activatingGA4, setActivatingGA4] = useState(false)

  // CTM credentials modal — CTM uses an API key/secret pair, not OAuth.
  // Same /saas/connections/ctm endpoint as the Settings page; the modal is
  // a compact form using the auth design-system primitives.
  const [showCTMModal, setShowCTMModal] = useState(false)
  const [ctmApiKey, setCtmApiKey] = useState('')
  const [ctmApiSecret, setCtmApiSecret] = useState('')
  const [ctmAccountId, setCtmAccountId] = useState('')
  const [ctmSubmitting, setCtmSubmitting] = useState(false)

  // Refs used to read uncontrolled values from the design components.
  const step1Ref = useRef<HTMLDivElement>(null)
  const step2Ref = useRef<HTMLDivElement>(null)
  const discoveryPollRef = useRef<ReturnType<typeof setInterval> | null>(null)

  // Clear any existing SaaS auth data on mount so registration is fresh.
  // EXCEPT when this is an OAuth bounce-back, an explicit ?step=2, or the user
  // already has a token (refresh-during-step-2) — the user is already provisioned
  // and we need their JWT to fetch account counts.
  useEffect(() => {
    if (initialStep === 2 || initialStep === 3) return
    localStorage.removeItem('saas_token')
    localStorage.removeItem('saas_refresh_token')
    localStorage.removeItem('saas_user')
    // eslint-disable-next-line react-hooks/exhaustive-deps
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

  /* OAuth bounce-back parser — mirrors SaaSConnections lines 177-199.
   * The backend appends UNDERSCORED params (?google_ads=connected,
   * ?ga4=connected) after a successful OAuth callback. NOT hyphenated —
   * `getOAuthUrl()` accepts hyphens for the request URL but the callback
   * param key is the underscored connection-key. */
  const SLUG_TO_SOURCE_ID: Record<string, SourceId> = {
    google_ads: 'google_ads',
    ga4: 'ga4',
    meta_ads: 'meta_ads',
    salesforce: 'salesforce',
    ctm: 'ctm',
  }
  useEffect(() => {
    if (typeof window === 'undefined') return
    const sp = new URLSearchParams(window.location.search)
    const justConnected: SourceId[] = []
    for (const [slug, sourceId] of Object.entries(SLUG_TO_SOURCE_ID)) {
      if (sp.get(slug) === 'connected') {
        justConnected.push(sourceId)
        sp.delete(slug)
      } else if (sp.get(slug) === 'error') {
        setConnectionStates((prev) => ({
          ...prev,
          [sourceId]: { status: 'error', error: 'Connection failed — try again' },
        }))
        sp.delete(slug)
      }
    }
    if (justConnected.length > 0) {
      // Strip the per-service params from the URL but keep step=2 if present.
      const newQs = sp.toString()
      window.history.replaceState({}, '', `${window.location.pathname}${newQs ? '?' + newQs : ''}`)
      // Meta is owned by ClarionLabs (not CPTS) and finishes its account-picker
      // step server-side before bouncing back here, so it's already fully
      // connected at this point. The discovery-status endpoint only knows about
      // google_ads + ga4 — polling on meta_ads would never terminate.
      const metaJustConnected = justConnected.includes('meta_ads')
      const platformsToPoll = justConnected.filter((p) => p !== 'meta_ads')
      setConnectionStates((prev) => {
        const next = { ...prev }
        if (metaJustConnected) next.meta_ads = { status: 'connected' }
        for (const id of platformsToPoll) next[id] = { status: 'connecting' }
        return next
      })
      if (platformsToPoll.length > 0) startDiscoveryPolling(platformsToPoll)
    }
    return () => {
      if (discoveryPollRef.current) clearInterval(discoveryPollRef.current)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  /* On step 2 mount, seed connectionStates from the backend so prior
   * connections stay visible across OAuth bounce-backs. Without this, an
   * OAuth round-trip wipes React state and previously-connected tiles
   * revert to idle. The bounce-back parser above runs first; we don't
   * overwrite anything it already set. */
  useEffect(() => {
    if (initialStep !== 2 && !hasOAuthBounceBack) return
    let cancelled = false
    ;(async () => {
      try {
        const status = await saasApi.getConnectionStatus()
        if (cancelled) return
        const services: SourceId[] = ['google_ads', 'ga4', 'meta_ads', 'salesforce', 'ctm']
        setConnectionStates((prev) => {
          const next = { ...prev }
          for (const svc of services) {
            if (next[svc]) continue // bounce-back parser wins
            const s = (status as unknown as Record<string, { connected?: boolean }>)[svc]
            if (s?.connected) {
              const accounts = status.connections
                .filter((c) => c.service === svc && c.connected)
                .reduce((acc, c) => acc + (c.discovered_accounts_count || 0), 0)
              next[svc] = { status: 'connected', accounts: accounts || undefined }
            }
          }
          return next
        })
      } catch (err) {
        // Non-fatal: tiles render as idle and the user can click to connect.
        console.warn('[register] failed to load existing connections:', err)
      }
    })()
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  /* Discovery polling — mirrors SaaSConnections.startDiscoveryPolling.
   * Polls every 3s until all platforms hit a terminal status. For
   * google_ads + ga4 with status === 'pending_selection', opens the
   * AccountPicker modal with the discovered accounts. For everything
   * else, just flips the tile to 'connected'. */
  const startDiscoveryPolling = (platforms: SourceId[]) => {
    const poll = async () => {
      try {
        const resp = await saasApi.getDiscoveryStatus()
        const discovery = resp.discovery as Record<string, DiscoveryPlatformStatus | undefined>

        const allDone = platforms.every((p) => {
          const s = discovery[p]?.status
          return s === 'completed' || s === 'failed' || s === 'idle' || s === 'pending_selection'
        })
        if (!allDone) return

        if (discoveryPollRef.current) clearInterval(discoveryPollRef.current)
        discoveryPollRef.current = null

        const googleAdsPending = discovery['google_ads']?.status === 'pending_selection'
        const ga4Pending = discovery['ga4']?.status === 'pending_selection'

        if (googleAdsPending) {
          try {
            const accounts = await saasApi.getDiscoveredGoogleAdsAccounts(discovery['google_ads']?.connection_id)
            setDiscoveredGoogleAdsAccounts(accounts)
            // Pre-select non-MCC accounts that already have sync_enabled.
            const preselect = new Set(
              accounts.filter((a) => !a.is_manager_account && a.sync_enabled).map((a) => String(a.customer_id)),
            )
            setSelectedGoogleAdsIds(preselect)
            setShowGoogleAdsPicker(true)
          } catch {
            setConnectionStates((prev) => ({ ...prev, google_ads: { status: 'error', error: 'Failed to load accounts' } }))
          }
        }
        if (ga4Pending) {
          try {
            const props = await saasApi.getDiscoveredGA4Properties(discovery['ga4']?.connection_id)
            setDiscoveredGA4Properties(props)
            const preselect = new Set(props.filter((p) => p.sync_enabled).map((p) => p.property_id))
            setSelectedGA4Ids(preselect)
            setShowGA4Picker(true)
          } catch {
            setConnectionStates((prev) => ({ ...prev, ga4: { status: 'error', error: 'Failed to load properties' } }))
          }
        }

        // For platforms that completed without needing a picker (Salesforce,
        // Meta), just flip the tile to 'connected'.
        for (const p of platforms) {
          const s = discovery[p]?.status
          if (s === 'completed' || s === 'idle') {
            setConnectionStates((prev) => ({ ...prev, [p]: { status: 'connected' } }))
          } else if (s === 'failed') {
            setConnectionStates((prev) => ({
              ...prev,
              [p]: { status: 'error', error: discovery[p]?.error || 'Discovery failed' },
            }))
          }
        }
      } catch {
        // Silently ignore polling errors; useEffect cleanup will stop the loop.
      }
    }
    poll()
    discoveryPollRef.current = setInterval(poll, 3000)
  }

  const toggleGoogleAdsId = (id: string) =>
    setSelectedGoogleAdsIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id); else next.add(id)
      return next
    })

  const toggleGA4Id = (id: string) =>
    setSelectedGA4Ids((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id); else next.add(id)
      return next
    })

  const handleConfirmGoogleAds = async () => {
    setActivatingGoogleAds(true)
    try {
      const ids = [...selectedGoogleAdsIds].map(Number).filter((n) => !Number.isNaN(n))
      await saasApi.activateGoogleAdsAccounts(ids)
      setConnectionStates((prev) => ({
        ...prev,
        google_ads: { status: 'connected', accounts: ids.length },
      }))
      setShowGoogleAdsPicker(false)
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to activate accounts'
      toast.error(msg)
      setConnectionStates((prev) => ({ ...prev, google_ads: { status: 'error', error: msg.slice(0, 60) } }))
    } finally {
      setActivatingGoogleAds(false)
    }
  }

  const handleConfirmGA4 = async () => {
    setActivatingGA4(true)
    try {
      const ids = [...selectedGA4Ids]
      await saasApi.activateGA4Properties(ids)
      setConnectionStates((prev) => ({
        ...prev,
        ga4: { status: 'connected', accounts: ids.length },
      }))
      setShowGA4Picker(false)
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to activate properties'
      toast.error(msg)
      setConnectionStates((prev) => ({ ...prev, ga4: { status: 'error', error: msg.slice(0, 60) } }))
    } finally {
      setActivatingGA4(false)
    }
  }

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

    // Provision the account NOW so step 2 has a real session for live OAuth.
    // The Stripe subscription is created in the same call so step 3 already
    // has the clientSecret when the user lands there.
    setIsLoading(true)
    try {
      await saasApi.register({
        email,
        password,
        company_name: companyName,
        first_name: firstName,
        last_name: lastName,
      } as Parameters<typeof saasApi.register>[0])

      // Billing disabled: skip subscription creation, but still show step 2
      // so the user can connect services. Step 3 (Stripe payment) is skipped
      // by handleStep2Launch when BILLING_ENABLED is false.
      if (!BILLING_ENABLED) {
        setStep(2)
        return
      }

      // Create subscription and get client_secret for embedded payment.
      const { client_secret } = await saasApi.createSubscription()
      setClientSecret(client_secret)
      setStep(2)
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Registration failed'
      toast.error(msg)
    } finally {
      setIsLoading(false)
    }
  }

  // ----- Step 2 → Step 3 advance. No backend calls — provisioning + Stripe
  // subscription happened on step 1. This is a stateless transition.
  const handleStep2Launch = () => {
    // Billing disabled: there's no Stripe step; the trial is already active.
    // Skip step 3 and land on the dashboard.
    if (!BILLING_ENABLED) {
      handlePaymentSuccess()
      return
    }
    if (!clientSecret) {
      toast.error('Subscription not ready — returning to step 1.')
      setStep(1)
      return
    }
    setStep(3)
  }

  // ----- Step 2 Skip — same advance as launch but logs the intent.
  const handleStep2Skip = () => {
    handleStep2Launch()
  }

  // ----- Step 2 tile click — initiate OAuth (or open CTM credentials modal).
  const handleStep2Connect = async (id: SourceId) => {
    if (id === 'ctm') {
      // CTM is API-key, not OAuth. Open the credentials modal in-place;
      // submit posts to /saas/connections/ctm same as the Settings page.
      setShowCTMModal(true)
      return
    }
    const slugForId: Record<Exclude<SourceId, 'ctm'>, 'meta-ads' | 'google-ads' | 'ga4' | 'salesforce'> = {
      meta_ads: 'meta-ads',
      google_ads: 'google-ads',
      ga4: 'ga4',
      salesforce: 'salesforce',
    }
    try {
      const slug = slugForId[id as Exclude<SourceId, 'ctm'>]
      // Meta backend ignores `redirect_after` and always lands the user on
      // /saas/meta-accounts. Stash a flag in localStorage so the Meta picker
      // pages know to send the user back here when they finish (or cancel).
      // The flag is cleared by whichever picker page consumes it.
      if (id === 'meta_ads') {
        try { localStorage.setItem('meta_oauth_return', '/saas/register') } catch { /* noop */ }
      }
      // Salesforce: CPTS lands the user on /saas/salesforce-mapping post-OAuth.
      // Mapping setup is non-blocking for registration — the user can configure
      // it later from settings. The SalesforceMappingLanding route component
      // consumes this flag and redirects back here with ?salesforce=connected.
      if (id === 'salesforce') {
        try { localStorage.setItem('sf_oauth_return', '/saas/register') } catch { /* noop */ }
      }
      // CPTS appends `?{service}=connected` naively to redirect_after, so we
      // pass an absolute frontend URL with NO query string. A relative path
      // would get prepended with api.clarionlabs.ai (CPTS's own host); a path
      // with `?step=2` would yield `?step=2?google_ads=connected` (two `?`).
      // Step 2 is inferred from `*_connected` params — see initialStep.
      const redirectAfter = `${window.location.origin}/saas/register`
      const url = await saasApi.getOAuthUrl(slug, redirectAfter)
      window.location.href = url
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'OAuth not available'
      toast.error(msg)
      setConnectionStates((prev) => ({
        ...prev,
        [id]: { status: 'error', error: msg.slice(0, 60) },
      }))
    }
  }

  const handleSubmitCTM = async () => {
    if (!ctmApiKey || !ctmApiSecret) {
      toast.error('API key and secret are both required')
      return
    }
    setCtmSubmitting(true)
    setConnectionStates((prev) => ({ ...prev, ctm: { status: 'connecting' } }))
    try {
      await saasApi.connectCTM({
        api_key: ctmApiKey.trim(),
        api_secret: ctmApiSecret.trim(),
        account_id: ctmAccountId.trim() || undefined,
      })
      setConnectionStates((prev) => ({ ...prev, ctm: { status: 'connected' } }))
      setShowCTMModal(false)
      setCtmApiKey('')
      setCtmApiSecret('')
      setCtmAccountId('')
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to connect CTM'
      toast.error(msg)
      setConnectionStates((prev) => ({ ...prev, ctm: { status: 'error', error: msg.slice(0, 60) } }))
    } finally {
      setCtmSubmitting(false)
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
    // Filter MCC managers out of the picker — they can't sync ad data
    // themselves; only their child accounts can. Group label is the MCC
    // parent name when present.
    const googleAdsChildren = discoveredGoogleAdsAccounts.filter((a) => !a.is_manager_account)
    const mccById: Record<string, DiscoveredGoogleAdsAccount> = {}
    for (const a of discoveredGoogleAdsAccounts) {
      if (a.is_manager_account) mccById[String(a.customer_id)] = a
    }

    return (
      <div ref={step2Ref}>
        <SignUpConnect
          onLaunch={handleStep2Launch}
          onSkip={handleStep2Skip}
          onConnect={handleStep2Connect}
          initialStates={connectionStates}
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

        <AccountPicker<DiscoveredGoogleAdsAccount>
          open={showGoogleAdsPicker}
          title="Choose Google Ads accounts"
          subtitle="Pick which customers to sync. You can change this any time from Settings."
          brandIcon={<img src="/brand/google-ads.svg" alt="" width={20} height={20} />}
          accounts={googleAdsChildren}
          selectedIds={selectedGoogleAdsIds}
          idOf={(a) => String(a.customer_id)}
          onToggle={toggleGoogleAdsId}
          groupBy={(a) => {
            const ref = a.access_level || ''
            const m = ref.match(/^mcc_child:(.+)$/)
            if (m) {
              const parent = mccById[m[1]]
              return { key: `mcc-${m[1]}`, label: `MCC · ${parent?.customer_name || m[1]}` }
            }
            return { key: 'standalone', label: 'Standalone accounts' }
          }}
          renderRow={(a) => (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}>
              <span style={{
                fontSize: 14, fontWeight: 600, color: 'var(--ink)',
                whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
              }}>{a.customer_name || `Customer ${a.customer_id}`}</span>
              <span style={{ fontFamily: FONT.mono, fontSize: 11, color: 'var(--ink-mute)' }}>
                {String(a.customer_id).padStart(10, '0').replace(/(\d{3})(\d{3})(\d{4})/, '$1-$2-$3')}
              </span>
            </div>
          )}
          confirmLabel={`Activate ${selectedGoogleAdsIds.size}`}
          confirmBusy={activatingGoogleAds}
          onCancel={() => setShowGoogleAdsPicker(false)}
          onConfirm={handleConfirmGoogleAds}
          emptyMessage="No Google Ads accounts found on this connection."
        />

        <AccountPicker<DiscoveredGA4Property>
          open={showGA4Picker}
          title="Choose GA4 properties"
          subtitle="Pick which properties to sync into Pulse + SynthReport."
          accounts={discoveredGA4Properties}
          selectedIds={selectedGA4Ids}
          idOf={(p) => p.property_id}
          onToggle={toggleGA4Id}
          groupBy={(p) => ({
            key: p.account_id || 'unknown',
            label: p.account_name || 'GA4 properties',
          })}
          renderRow={(p) => (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}>
              <span style={{
                fontSize: 14, fontWeight: 600, color: 'var(--ink)',
                whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
              }}>{p.property_name || p.property_id}</span>
              <span style={{ fontFamily: FONT.mono, fontSize: 11, color: 'var(--ink-mute)' }}>
                {p.property_id.replace('properties/', '')}
              </span>
            </div>
          )}
          confirmLabel={`Activate ${selectedGA4Ids.size}`}
          confirmBusy={activatingGA4}
          onCancel={() => setShowGA4Picker(false)}
          onConfirm={handleConfirmGA4}
          emptyMessage="No GA4 properties found on this connection."
        />

        <CTMCredentialsModal
          open={showCTMModal}
          apiKey={ctmApiKey}
          apiSecret={ctmApiSecret}
          accountId={ctmAccountId}
          submitting={ctmSubmitting}
          onApiKeyChange={setCtmApiKey}
          onApiSecretChange={setCtmApiSecret}
          onAccountIdChange={setCtmAccountId}
          onCancel={() => setShowCTMModal(false)}
          onSubmit={handleSubmitCTM}
        />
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
