import { useState, useEffect } from 'react'
import { useNavigate, useSearchParams, Link } from 'react-router-dom'
import { FONT, TYPE, useAuthPalette } from '../../lib/clarion-tokens'
import { AuthFrame } from '../../components/auth/AuthFrame'
import { Btn, Eyebrow } from '../../components/auth/AuthPrimitives'
import { LoginSplash } from '../../components/auth/LoginSplash'
import { useTheme } from '../../context/ThemeContext'
import { saasApi } from '../../services/saasApi'

/* ============================================================
 * SaaSAcceptInvitation — Clarion-themed invitation landing page
 * ------------------------------------------------------------
 * Lives at /saas/invite/accept?token=...; reached from the
 * "Accept Invitation" CTA in the team-invite email.
 *
 * Two flows:
 *   - Already signed in: auto-call /saas/invitations/accept and
 *     splash → /saas/dashboard.
 *   - Not signed in: show invitation context (org, role, inviter)
 *     and offer a primary "Create your account" CTA that routes
 *     to /saas/register?invitation_token=... where SignUpAccount
 *     renders its invitation-aware variant.
 *
 * All visuals use Clarion design tokens via useAuthPalette() so
 * the screen flips cleanly between dark and light mode.
 * ============================================================ */

type Status =
  | 'loading'
  | 'no-token'
  | 'invalid'
  | 'expired'
  | 'accepted-already'
  | 'revoked'
  | 'unauthenticated'
  | 'accepting'
  | 'success'
  | 'accept-error'

interface Preview {
  org_name: string
  role: string
  inviter_name: string | null
  email: string
  expires_at: string
  status: string
}

export const SaaSAcceptInvitation = () => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const token = searchParams.get('token')
  const { setTheme } = useTheme()

  const [status, setStatus] = useState<Status>('loading')
  const [preview, setPreview] = useState<Preview | null>(null)
  const [errorMessage, setErrorMessage] = useState('')

  // Invitation accept is the first impression for invitees coming from email —
  // force light mode for that audience so the page matches the design default.
  // Authenticated users (rare here — they only hit this page when re-accepting
  // their own invitation) keep their saved preference.
  useEffect(() => {
    if (!localStorage.getItem('saas_token')) {
      setTheme('light')
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    if (!token) {
      setStatus('no-token')
      return
    }
    const saasToken = localStorage.getItem('saas_token')

    let cancelled = false
    saasApi.previewInvitation(token)
      .then((p) => {
        if (cancelled) return
        setPreview(p)
        if (saasToken) {
          // Authenticated: accept immediately.
          setStatus('accepting')
          saasApi.acceptInvitation(token)
            .then(() => {
              if (cancelled) return
              setStatus('success')
              setTimeout(() => navigate('/saas/dashboard'), 1800)
            })
            .catch((err) => {
              if (cancelled) return
              setErrorMessage(err instanceof Error ? err.message : 'Failed to accept invitation')
              setStatus('accept-error')
            })
        } else {
          setStatus('unauthenticated')
        }
      })
      .catch((err: Error & { status?: number }) => {
        if (cancelled) return
        if (err.status === 404) {
          setStatus('invalid')
        } else if (err.status === 410) {
          const detail = (err.message || '').toLowerCase()
          if (detail === 'expired') setStatus('expired')
          else if (detail === 'accepted') setStatus('accepted-already')
          else if (detail === 'revoked') setStatus('revoked')
          else setStatus('invalid')
        } else {
          setErrorMessage(err.message || 'Could not load invitation')
          setStatus('invalid')
        }
      })
    return () => { cancelled = true }
  }, [token, navigate])

  if (status === 'success') {
    return (
      <LoginSplash
        eyebrow="Welcome to the team"
        headline="You're in."
        subtitle="Spinning up your dashboard…"
      />
    )
  }

  return (
    <AuthFrame label="Accept invitation">
      <Body
        status={status}
        token={token}
        preview={preview}
        errorMessage={errorMessage}
        onSignIn={() =>
          navigate(
            token
              ? `/login?redirect=${encodeURIComponent(`/saas/invite/accept?token=${token}`)}`
              : '/login'
          )
        }
      />
    </AuthFrame>
  )
}

interface BodyProps {
  status: Status
  token: string | null
  preview: Preview | null
  errorMessage: string
  onSignIn: () => void
}

function Body({ status, token, preview, errorMessage, onSignIn }: BodyProps) {
  const { COLOR, ROLE } = useAuthPalette()

  const wrap: React.CSSProperties = {
    width: '100%',
    maxWidth: 460,
    display: 'flex',
    flexDirection: 'column',
    gap: 22,
  }

  if (status === 'loading' || status === 'accepting') {
    return (
      <div style={wrap}>
        <Eyebrow accent={ROLE.eyebrow}>
          {status === 'accepting' ? 'Joining the team' : 'Checking your invitation'}
        </Eyebrow>
        <Heading>
          {status === 'accepting' ? 'Adding you to the workspace…' : 'One moment…'}
        </Heading>
        <p style={{ margin: 0, fontSize: TYPE.bodySm.size, color: COLOR.inkSoft }}>
          {status === 'accepting'
            ? 'Linking your account to the inviting organization.'
            : 'Verifying your invitation token.'}
        </p>
        <Microline mono>One sec · Invitation tokens expire 7 days after sending</Microline>
      </div>
    )
  }

  if (status === 'no-token' || status === 'invalid') {
    return (
      <ErrorPane
        eyebrow="Invitation"
        heading="We couldn't find that invitation."
        body={
          status === 'no-token'
            ? 'No token was provided in the link. Open the original invitation email and try again.'
            : errorMessage || 'The invitation link is invalid. Open the original email and try again, or ask the inviter to resend.'
        }
        onSignIn={onSignIn}
      />
    )
  }

  if (status === 'expired') {
    return (
      <ErrorPane
        eyebrow="Invitation expired"
        heading="This invitation has expired."
        body="Invitations are valid for 7 days. Ask the inviter to send a new one — your spot is still waiting."
        onSignIn={onSignIn}
      />
    )
  }

  if (status === 'revoked') {
    return (
      <ErrorPane
        eyebrow="Invitation revoked"
        heading="This invitation was revoked."
        body="The inviter cancelled this invitation. If you still need access, reach out and ask them to send a new one."
        onSignIn={onSignIn}
      />
    )
  }

  if (status === 'accepted-already') {
    return (
      <ErrorPane
        eyebrow="Already accepted"
        heading="This invitation was already used."
        body="If that was you, sign in below. If not, ask the inviter to send a fresh invitation."
        onSignIn={onSignIn}
        signInLabel="Sign in"
      />
    )
  }

  if (status === 'accept-error') {
    return (
      <ErrorPane
        eyebrow="Hmm — something went wrong"
        heading="We couldn't add you to the team."
        body={errorMessage || 'Please try again, or contact the inviter for help.'}
        onSignIn={onSignIn}
      />
    )
  }

  // status === 'unauthenticated'  ·  preview must be loaded by now
  const orgName = preview?.org_name ?? 'this team'
  const role = preview?.role ?? 'member'
  const inviter = preview?.inviter_name || 'A teammate'

  return (
    <div style={wrap}>
      <Eyebrow accent={ROLE.eyebrow}>You're invited</Eyebrow>
      <Heading>{`Join ${orgName}.`}</Heading>
      <p style={{ margin: 0, fontSize: TYPE.bodySm.size, color: COLOR.inkSoft, lineHeight: TYPE.bodySm.leading }}>
        {`${inviter} invited you to join ${orgName} as ${role}. Create your account to accept.`}
      </p>

      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          gap: 6,
          padding: '14px 16px',
          background: COLOR.cardBg,
          border: `1px solid ${COLOR.hairline}`,
          borderRadius: 12,
        }}
      >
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
          Invited as
        </span>
        <span style={{ color: COLOR.ink, fontWeight: 600, fontSize: 15, letterSpacing: '-0.005em' }}>
          {preview?.email}
        </span>
        <span style={{ color: COLOR.inkSoft, fontSize: 12 }}>{`Role: ${role}`}</span>
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <Link to={`/saas/register?invitation_token=${token ?? ''}`} style={{ textDecoration: 'none' }}>
          <Btn kind="primary" full accent={ROLE.primaryCta} iconRight="arrow-right">
            Create your account
          </Btn>
        </Link>
        <Btn kind="secondary" full onClick={onSignIn}>
          Already have an account? Sign in
        </Btn>
      </div>

      <Microline mono>{`Invitation expires in ≤ 7 days · Bound to ${preview?.email ?? 'your email'}`}</Microline>
    </div>
  )
}

function Heading({ children }: { children: React.ReactNode }) {
  const { COLOR } = useAuthPalette()
  return (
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
      {children}
    </h1>
  )
}

function Microline({ children, mono }: { children: React.ReactNode; mono?: boolean }) {
  const { COLOR } = useAuthPalette()
  return (
    <p
      style={{
        margin: 0,
        textAlign: 'center',
        fontSize: 11.5,
        color: COLOR.inkMute,
        lineHeight: 1.5,
        fontFamily: mono ? FONT.mono : FONT.sans,
        fontWeight: mono ? 600 : 400,
        letterSpacing: mono ? '0.14em' : 'normal',
        textTransform: mono ? 'uppercase' : 'none',
      }}
    >
      {children}
    </p>
  )
}

interface ErrorPaneProps {
  eyebrow: string
  heading: string
  body: string
  onSignIn: () => void
  signInLabel?: string
}

function ErrorPane({ eyebrow, heading, body, onSignIn, signInLabel }: ErrorPaneProps) {
  const { COLOR, ROLE } = useAuthPalette()
  return (
    <div style={{ width: '100%', maxWidth: 460, display: 'flex', flexDirection: 'column', gap: 18 }}>
      <Eyebrow accent={ROLE.logo}>{eyebrow}</Eyebrow>
      <Heading>{heading}</Heading>
      <p style={{ margin: 0, fontSize: TYPE.bodySm.size, color: COLOR.inkSoft, lineHeight: TYPE.bodySm.leading }}>
        {body}
      </p>
      <Btn kind="secondary" full onClick={onSignIn}>
        {signInLabel ?? 'Go to sign in'}
      </Btn>
    </div>
  )
}

export default SaaSAcceptInvitation
