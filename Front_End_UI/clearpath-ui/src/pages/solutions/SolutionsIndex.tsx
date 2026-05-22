import { useNavigate } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { MarketingLayout } from '../../layouts/MarketingLayout'
import { ClosingCall } from '../../components/marketing/ClosingCall'
import { useReveal } from '../../components/marketing/useReveal'
import { useDemoLogin } from '../../hooks/useDemoLogin'
import { LoginSplash } from '../../components/auth/LoginSplash'

/* ============================================================
 * /solutions — persona hub.
 * ------------------------------------------------------------
 * Lands the visitor on a hub instead of dropping them straight
 * into the marketing-teams page. Two cards, each linking to a
 * persona-specific deep page.
 * ============================================================ */

interface PersonaCard {
  num: string
  audience: string
  role: string
  tagline: string
  body: string
  to: string
}

const PERSONAS: PersonaCard[] = [
  {
    num: '01',
    audience: 'For marketing',
    role: 'Marketing Directors & CMOs',
    tagline: 'The reconciliation tax, finally paid off.',
    body:
      'Spend, conversions, and attribution stitched across every paid channel. The weekly performance read writes itself; the bid-and-budget grind belongs to the model.',
    to: '/solutions/marketing-teams',
  },
  {
    num: '02',
    audience: 'For admissions',
    role: 'Directors of Admissions',
    tagline: 'A team that already knows what to do next.',
    body:
      'Pulse reads your account overnight; recommended actions land before the morning huddle. Reps inherit the context the marketing team built — every claim cited.',
    to: '/solutions/admissions-teams',
  },
]

export const SolutionsIndex = () => {
  return (
    <MarketingLayout>
      <PageHero />
      <PersonaGrid />
      <DeepClosing />
    </MarketingLayout>
  )
}

/* ─────────────── Hero ─────────────── */
function PageHero() {
  const { COLOR } = useAuthPalette()
  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(120px, 14vw, 200px) clamp(20px, 4vw, 56px) clamp(48px, 6vw, 88px)',
        overflow: 'hidden',
      }}
    >
      <div className="clarion-aurora" aria-hidden style={{ opacity: 0.55 }} />
      <div
        style={{
          position: 'relative',
          zIndex: 1,
          maxWidth: 1280,
          margin: '0 auto',
          display: 'grid',
          gridTemplateColumns: 'minmax(80px, 120px) 1fr',
          gap: 'clamp(20px, 4vw, 56px)',
          alignItems: 'baseline',
        }}
      >
        <div
          style={{
            fontFamily: FONT.mono,
            fontSize: 11,
            fontWeight: 700,
            letterSpacing: '0.26em',
            textTransform: 'uppercase',
            color: COLOR.inkMute,
            lineHeight: 1.4,
          }}
        >
          01 /<br />Solutions
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 24, maxWidth: 900 }}>
          <span
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 10,
              fontFamily: FONT.mono,
              fontSize: 11,
              fontWeight: 700,
              letterSpacing: '0.26em',
              textTransform: 'uppercase',
              color: 'var(--accent)',
            }}
          >
            <span
              style={{
                width: 7,
                height: 7,
                borderRadius: '50%',
                background: 'var(--accent)',
                boxShadow: '0 0 10px var(--accent)',
              }}
            />
            Two desks
          </span>
          <h1
            style={{
              margin: 0,
              fontFamily: FONT.display,
              fontSize: 'clamp(44px, 6.2vw, 92px)',
              fontWeight: 700,
              letterSpacing: '-0.035em',
              lineHeight: 1.02,
              color: COLOR.ink,
            }}
          >
            One product.{' '}
            <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
              Two seats at the table.
            </em>
          </h1>
          <p
            style={{
              margin: 0,
              fontFamily: FONT.body,
              fontSize: 'clamp(17px, 1.5vw, 21px)',
              fontWeight: 400,
              lineHeight: 1.5,
              color: COLOR.inkSoft,
              maxWidth: '60ch',
              letterSpacing: '-0.005em',
            }}
          >
            Marketing and admissions look at the same dataset and read different
            pages of it. Pick the seat you're in — the pitch is tailored from
            there.
          </p>
        </div>
      </div>
    </section>
  )
}

/* ─────────────── Persona grid ─────────────── */
function PersonaGrid() {
  const { COLOR } = useAuthPalette()
  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(64px, 8vw, 128px) clamp(20px, 4vw, 56px) clamp(96px, 12vw, 180px)',
        background: COLOR.surface2,
        borderTop: `1px solid ${COLOR.hairline}`,
        borderBottom: `1px solid ${COLOR.hairline}`,
      }}
    >
      <div
        style={{
          maxWidth: 1280,
          margin: '0 auto',
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))',
          gap: 'clamp(20px, 2.4vw, 40px)',
        }}
      >
        {PERSONAS.map((p) => (
          <PersonaCardView key={p.num} persona={p} />
        ))}
      </div>
    </section>
  )
}

function PersonaCardView({ persona }: { persona: PersonaCard }) {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()
  const [ref, revealed] = useReveal<HTMLDivElement>()
  return (
    <div
      ref={ref}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        background: COLOR.surface,
        border: `1px solid ${COLOR.hairline}`,
        borderRadius: 18,
        padding: 'clamp(32px, 3.4vw, 48px)',
        display: 'flex',
        flexDirection: 'column',
        gap: 20,
        cursor: 'pointer',
        transition: 'border-color 200ms ease',
      }}
      onClick={() => navigate(persona.to)}
      onMouseEnter={(e) => {
        ;(e.currentTarget as HTMLDivElement).style.borderColor = 'var(--accent)'
      }}
      onMouseLeave={(e) => {
        ;(e.currentTarget as HTMLDivElement).style.borderColor = COLOR.hairline
      }}
      role="link"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          navigate(persona.to)
        }
      }}
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        <span
          style={{
            fontFamily: FONT.mono,
            fontSize: 11,
            fontWeight: 700,
            letterSpacing: '0.24em',
            color: 'var(--accent)',
          }}
        >
          {persona.num} · {persona.audience}
        </span>
        <span
          style={{
            fontFamily: FONT.mono,
            fontSize: 10.5,
            fontWeight: 600,
            letterSpacing: '0.18em',
            textTransform: 'uppercase',
            color: COLOR.inkMute,
          }}
        >
          {persona.role}
        </span>
      </div>
      <h2
        style={{
          margin: 0,
          fontFamily: FONT.display,
          fontSize: 'clamp(26px, 2.6vw, 34px)',
          fontWeight: 600,
          letterSpacing: '-0.02em',
          color: COLOR.ink,
        }}
      >
        {persona.tagline}
      </h2>
      <p
        style={{
          margin: 0,
          fontFamily: FONT.body,
          fontSize: 15,
          lineHeight: 1.6,
          color: COLOR.inkSoft,
        }}
      >
        {persona.body}
      </p>
      <span
        style={{
          marginTop: 'auto',
          paddingTop: 12,
          display: 'inline-flex',
          alignItems: 'center',
          gap: 8,
          fontFamily: FONT.sans,
          fontSize: 14,
          fontWeight: 600,
          color: 'var(--accent)',
          letterSpacing: '-0.005em',
        }}
      >
        See the full pitch <ArrowRight size={14} />
      </span>
    </div>
  )
}

/* ─────────────── Closing ─────────────── */
function DeepClosing() {
  const { handleDemoClick, isDemoLoading, showSplash } = useDemoLogin()
  return (
    <>
      <ClosingCall onDemoClick={handleDemoClick} isDemoLoading={isDemoLoading} />
      {showSplash && <LoginSplash />}
    </>
  )
}

export default SolutionsIndex
