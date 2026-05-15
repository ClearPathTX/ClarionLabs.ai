import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { useReveal } from './useReveal'

/* ============================================================
 * ClarionLabs · How It Works
 * ------------------------------------------------------------
 * Three-step process spread. Each step is a tall card on a hair-
 * line background with a giant numeral, a kicker, a title, and a
 * body. The dashed connector between steps reinforces the
 * pipeline metaphor without being literal.
 *
 * Goal: answer the question "what actually happens between
 * day-one and the morning briefing?" in one section.
 * ============================================================ */

interface Step {
  num: string
  kicker: string
  title: string
  body: string
  duration: string
}

const STEPS: Step[] = [
  {
    num: '01',
    kicker: 'Connect',
    title: 'Plug in your sources.',
    body:
      'Google Ads, Meta, GA4, Salesforce, and your call-tracking source — each via OAuth or API token. No spreadsheets, no SFTP dumps, no professional services.',
    duration: 'Day 1',
  },
  {
    num: '02',
    kicker: 'Reconcile',
    title: 'Clarion stitches the signal.',
    body:
      'Overnight, every source is normalized to a single lead-level identity, isolated to your tenant. Per-tenant ML models begin training on your account from the first sync.',
    duration: 'Day 2 — 14',
  },
  {
    num: '03',
    kicker: 'Act',
    title: 'Read the briefing. Move.',
    body:
      'Pulse arrives every morning. Insights and recommended actions are paired and cited. The Analyst is one tap away when the team asks why.',
    duration: 'Day 15 onward',
  },
]

export function HowItWorks() {
  const { COLOR } = useAuthPalette()
  const [headRef, headRevealed] = useReveal<HTMLDivElement>()
  return (
    <section
      id="how"
      aria-labelledby="how-headline"
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(96px, 12vw, 180px) clamp(20px, 4vw, 56px)',
        background: COLOR.canvas,
      }}
    >
      <div style={{ maxWidth: 1280, margin: '0 auto', display: 'flex', flexDirection: 'column', gap: 'clamp(56px, 7vw, 96px)' }}>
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
            04 /<br />Process
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 900 }}>
            <div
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
              <span style={{ width: 7, height: 7, borderRadius: '50%', background: 'var(--accent)', boxShadow: '0 0 10px var(--accent)' }} />
              From connect to briefing
            </div>
            <h2
              id="how-headline"
              style={{
                margin: 0,
                fontFamily: FONT.display,
                fontSize: 'clamp(36px, 5.6vw, 80px)',
                fontWeight: 700,
                letterSpacing: '-0.035em',
                lineHeight: 1.02,
                color: COLOR.ink,
              }}
            >
              Three steps.{' '}
              <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
                Two weeks to ROI.
              </em>
            </h2>
            <p
              style={{
                margin: 0,
                fontFamily: FONT.body,
                fontSize: 'clamp(16px, 1.3vw, 19px)',
                lineHeight: 1.55,
                color: COLOR.inkSoft,
                maxWidth: '58ch',
              }}
            >
              No professional services. No data migration. No discovery sprint. Connect
              your sources on day one; read the morning briefing by the end of week two.
            </p>
          </div>
        </div>

        <div style={{ position: 'relative' }}>
          {/* Connector line — runs behind the cards at desktop */}
          <style>{`
            @media (min-width: 900px) {
              .clarion-how-connector { display: block !important; }
              .clarion-how-grid { grid-template-columns: 1fr 1fr 1fr !important; }
            }
          `}</style>
          <div
            className="clarion-how-connector"
            aria-hidden
            style={{
              display: 'none',
              position: 'absolute',
              top: 84,
              left: '16%',
              right: '16%',
              height: 1,
              borderTop: `1px dashed ${COLOR.divider}`,
              zIndex: 0,
            }}
          />

          <div
            className="clarion-how-grid"
            style={{
              display: 'grid',
              gridTemplateColumns: '1fr',
              gap: 'clamp(20px, 2vw, 28px)',
              position: 'relative',
              zIndex: 1,
            }}
          >
            {STEPS.map((s, i) => (
              <StepCard key={s.num} step={s} delay={i * 100} />
            ))}
          </div>
        </div>
      </div>
    </section>
  )
}

function StepCard({ step, delay }: { step: Step; delay: number }) {
  const { COLOR } = useAuthPalette()
  const [ref, revealed] = useReveal<HTMLDivElement>()
  return (
    <div
      ref={ref}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        background: COLOR.surface,
        border: `1px solid ${COLOR.hairline}`,
        borderRadius: 20,
        padding: 'clamp(28px, 3vw, 44px)',
        display: 'flex',
        flexDirection: 'column',
        gap: 20,
        minHeight: 360,
        boxShadow: 'var(--shadow-sm)',
        transitionDelay: `${delay}ms`,
        position: 'relative',
      }}
    >
      {/* Big numeral — hollow stroke */}
      <div
        aria-hidden
        style={{
          fontFamily: FONT.display,
          fontSize: 'clamp(80px, 9vw, 120px)',
          fontWeight: 700,
          letterSpacing: '-0.045em',
          lineHeight: 0.85,
          color: 'transparent',
          WebkitTextStroke: `1px ${COLOR.divider}`,
          marginBottom: -8,
        }}
      >
        {step.num}
      </div>

      {/* Kicker */}
      <span
        style={{
          fontFamily: FONT.mono,
          fontSize: 11,
          fontWeight: 700,
          letterSpacing: '0.28em',
          textTransform: 'uppercase',
          color: 'var(--accent)',
        }}
      >
        {step.kicker}
      </span>

      {/* Title */}
      <h3
        style={{
          margin: 0,
          fontFamily: FONT.display,
          fontSize: 'clamp(22px, 2.2vw, 28px)',
          fontWeight: 600,
          letterSpacing: '-0.025em',
          lineHeight: 1.15,
          color: COLOR.ink,
        }}
      >
        {step.title}
      </h3>

      {/* Body */}
      <p
        style={{
          margin: 0,
          fontFamily: FONT.body,
          fontSize: 14.5,
          lineHeight: 1.55,
          color: COLOR.inkSoft,
          flex: 1,
        }}
      >
        {step.body}
      </p>

      {/* Duration badge */}
      <span
        style={{
          alignSelf: 'flex-start',
          fontFamily: FONT.mono,
          fontSize: 10,
          fontWeight: 700,
          letterSpacing: '0.22em',
          textTransform: 'uppercase',
          color: COLOR.inkMute,
          padding: '6px 10px',
          background: COLOR.surface2,
          border: `1px solid ${COLOR.hairline}`,
          borderRadius: 4,
        }}
      >
        {step.duration}
      </span>
    </div>
  )
}

export default HowItWorks
