import { useNavigate } from 'react-router-dom'
import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { MarketingLayout } from '../../layouts/MarketingLayout'
import { ClosingCall } from '../../components/marketing/ClosingCall'
import { useReveal } from '../../components/marketing/useReveal'
import { useDemoLogin } from '../../hooks/useDemoLogin'
import { LoginSplash } from '../../components/auth/LoginSplash'
import { Btn } from '../../components/auth/AuthPrimitives'

/* ============================================================
 * SolutionPage — shared template for persona-targeted pitches.
 * ------------------------------------------------------------
 * Both /solutions/marketing-teams and /solutions/admissions-teams
 * follow the same shape: kicker, headline, lede, four payoffs,
 * a workflow walkthrough, a "talk to sales" close.
 *
 * Quotes from DualAudience.tsx are deliberately not lifted — they
 * are anonymized personas, not real customer references, and this
 * site doesn't carry unbacked attributions.
 * ============================================================ */

export interface SolutionContent {
  /** "01", "02" etc — section number paired with the kicker. */
  num: string
  /** Caps mono kicker line. */
  kicker: string
  /** Persona — "Marketing Directors & CMOs". */
  role: string
  /** First half of the headline; renders in ink. */
  headline: string
  /** Italic emphasis tail; renders in accent. */
  headlineEm: string
  /** One-paragraph lede. */
  lede: string
  /** Four payoff bullets — short, scannable. */
  payoffs: { title: string; body: string }[]
  /** 3-step workflow specific to this persona. */
  workflow: { num: string; when: string; body: string }[]
  /** Optional cross-link tagline pointing at the other persona. */
  crossLink: { label: string; to: string }
}

export function SolutionPage({ content }: { content: SolutionContent }) {
  return (
    <MarketingLayout>
      <PageHero content={content} />
      <Payoffs content={content} />
      <Workflow content={content} />
      <CrossLink content={content} />
      <DeepClosing />
    </MarketingLayout>
  )
}

/* ─────────────── Page hero ─────────────── */
function PageHero({ content }: { content: SolutionContent }) {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()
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
          {content.num} /<br />Solutions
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
            {content.kicker} · {content.role}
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
            {content.headline}{' '}
            <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
              {content.headlineEm}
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
            {content.lede}
          </p>
          <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'center', paddingTop: 8 }}>
            <Btn kind="primary" iconRight="arrow-right" onClick={() => navigate('/company/contact')}>
              Talk to sales
            </Btn>
          </div>
        </div>
      </div>
    </section>
  )
}

/* ─────────────── Payoffs ─────────────── */
function Payoffs({ content }: { content: SolutionContent }) {
  const { COLOR } = useAuthPalette()
  const [headRef, headRevealed] = useReveal<HTMLDivElement>()
  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(96px, 12vw, 180px) clamp(20px, 4vw, 56px)',
        background: COLOR.surface2,
        borderTop: `1px solid ${COLOR.hairline}`,
        borderBottom: `1px solid ${COLOR.hairline}`,
      }}
    >
      <div
        style={{
          maxWidth: 1280,
          margin: '0 auto',
          display: 'flex',
          flexDirection: 'column',
          gap: 'clamp(48px, 6vw, 88px)',
        }}
      >
        <div
          ref={headRef}
          className={`clarion-reveal${headRevealed ? ' is-revealed' : ''}`}
          style={{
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
            02 /<br />Payoffs
          </div>
          <h2
            style={{
              margin: 0,
              fontFamily: FONT.display,
              fontSize: 'clamp(32px, 4.6vw, 64px)',
              fontWeight: 700,
              letterSpacing: '-0.03em',
              lineHeight: 1.05,
              color: COLOR.ink,
              maxWidth: 900,
            }}
          >
            Four things change on day one.
          </h2>
        </div>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))',
            gap: 'clamp(20px, 2vw, 32px)',
          }}
        >
          {content.payoffs.map((p, i) => (
            <PayoffCard key={p.title} payoff={p} num={`0${i + 1}`} />
          ))}
        </div>
      </div>
    </section>
  )
}

function PayoffCard({ payoff, num }: { payoff: { title: string; body: string }; num: string }) {
  const { COLOR } = useAuthPalette()
  const [ref, revealed] = useReveal<HTMLDivElement>()
  return (
    <div
      ref={ref}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        background: COLOR.surface,
        border: `1px solid ${COLOR.hairline}`,
        borderRadius: 14,
        padding: 'clamp(20px, 2vw, 28px)',
        display: 'flex',
        flexDirection: 'column',
        gap: 12,
      }}
    >
      <span
        style={{
          fontFamily: FONT.mono,
          fontSize: 10.5,
          fontWeight: 700,
          letterSpacing: '0.24em',
          color: 'var(--accent)',
        }}
      >
        {num}
      </span>
      <div
        style={{
          fontFamily: FONT.sans,
          fontSize: 17,
          fontWeight: 600,
          color: COLOR.ink,
          letterSpacing: '-0.01em',
        }}
      >
        {payoff.title}
      </div>
      <p
        style={{
          margin: 0,
          fontFamily: FONT.body,
          fontSize: 14,
          lineHeight: 1.55,
          color: COLOR.inkSoft,
        }}
      >
        {payoff.body}
      </p>
    </div>
  )
}

/* ─────────────── Workflow ─────────────── */
function Workflow({ content }: { content: SolutionContent }) {
  const { COLOR } = useAuthPalette()
  const [headRef, headRevealed] = useReveal<HTMLDivElement>()
  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(96px, 12vw, 180px) clamp(20px, 4vw, 56px)',
      }}
    >
      <div
        style={{
          maxWidth: 1280,
          margin: '0 auto',
          display: 'flex',
          flexDirection: 'column',
          gap: 'clamp(48px, 6vw, 88px)',
        }}
      >
        <div
          ref={headRef}
          className={`clarion-reveal${headRevealed ? ' is-revealed' : ''}`}
          style={{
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
            03 /<br />Day in the life
          </div>
          <h2
            style={{
              margin: 0,
              fontFamily: FONT.display,
              fontSize: 'clamp(32px, 4.6vw, 64px)',
              fontWeight: 700,
              letterSpacing: '-0.03em',
              lineHeight: 1.05,
              color: COLOR.ink,
              maxWidth: 900,
            }}
          >
            How it actually plays out.
          </h2>
        </div>

        <ol
          style={{
            listStyle: 'none',
            margin: 0,
            padding: 0,
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
            gap: 'clamp(20px, 2vw, 32px)',
          }}
        >
          {content.workflow.map((w) => (
            <WorkflowCard key={w.num} step={w} />
          ))}
        </ol>
      </div>
    </section>
  )
}

function WorkflowCard({ step }: { step: { num: string; when: string; body: string } }) {
  const { COLOR } = useAuthPalette()
  const [ref, revealed] = useReveal<HTMLLIElement>()
  return (
    <li
      ref={ref}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        background: COLOR.surface,
        border: `1px solid ${COLOR.hairline}`,
        borderRadius: 14,
        padding: 'clamp(20px, 2vw, 28px)',
        display: 'flex',
        flexDirection: 'column',
        gap: 12,
      }}
    >
      <span
        style={{
          fontFamily: FONT.mono,
          fontSize: 10.5,
          fontWeight: 700,
          letterSpacing: '0.24em',
          color: 'var(--accent)',
        }}
      >
        {step.num}
      </span>
      <div
        style={{
          fontFamily: FONT.sans,
          fontSize: 17,
          fontWeight: 600,
          color: COLOR.ink,
          letterSpacing: '-0.01em',
        }}
      >
        {step.when}
      </div>
      <p
        style={{
          margin: 0,
          fontFamily: FONT.body,
          fontSize: 14,
          lineHeight: 1.55,
          color: COLOR.inkSoft,
        }}
      >
        {step.body}
      </p>
    </li>
  )
}

/* ─────────────── Cross-link to the other persona ─────────────── */
function CrossLink({ content }: { content: SolutionContent }) {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()
  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(64px, 8vw, 128px) clamp(20px, 4vw, 56px)',
        background: COLOR.surface2,
        borderTop: `1px solid ${COLOR.hairline}`,
        borderBottom: `1px solid ${COLOR.hairline}`,
      }}
    >
      <div
        style={{
          maxWidth: 1280,
          margin: '0 auto',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 24,
          flexWrap: 'wrap',
        }}
      >
        <p
          style={{
            margin: 0,
            fontFamily: FONT.display,
            fontStyle: 'italic',
            fontSize: 'clamp(20px, 2vw, 28px)',
            fontWeight: 500,
            letterSpacing: '-0.01em',
            color: COLOR.ink,
            lineHeight: 1.4,
            maxWidth: 760,
          }}
        >
          On the other side of the desk:
        </p>
        <button
          type="button"
          onClick={() => navigate(content.crossLink.to)}
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 10,
            background: 'transparent',
            border: `1px solid ${COLOR.hairline}`,
            padding: '14px 22px',
            borderRadius: 10,
            fontFamily: FONT.sans,
            fontSize: 15,
            fontWeight: 600,
            color: COLOR.ink,
            cursor: 'pointer',
            letterSpacing: '-0.005em',
          }}
        >
          {content.crossLink.label} →
        </button>
      </div>
    </section>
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

export default SolutionPage
