import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { useReveal } from './useReveal'

/* ============================================================
 * ClarionLabs · Dual Audience
 * ------------------------------------------------------------
 * Split-screen section that names the two buyers/users:
 *   - Marketing Directors   (spend, attribution, optimization)
 *   - Directors of Admissions (Pulse for the team, lead routing,
 *                              outcome reporting)
 *
 * Each side has its own kicker, headline, four-bullet payoff
 * list, and persona-anchored quote. The vertical divider is the
 * signature 1px hairline so the two halves read as one spread.
 * ============================================================ */

interface Audience {
  num: string
  kicker: string
  role: string
  headline: string
  headlineEm: string
  body: string
  bullets: string[]
  quote: string
  quoteAttribution: string
}

const AUDIENCES: Audience[] = [
  {
    num: '01',
    kicker: 'For marketing',
    role: 'Marketing Directors & CMOs',
    headline: 'The reconciliation tax,',
    headlineEm: 'finally paid off.',
    body:
      'Spend, conversions, and attribution stitched across every paid channel. The weekly performance read writes itself; the model handles the bid-and-budget grind.',
    bullets: [
      'Per-tenant ML for Google Ads and Meta',
      'Cross-platform attribution to admission',
      'SynthReport for stakeholders, on schedule',
      'Anomaly alerts before the standup',
    ],
    quote:
      'We stopped reconciling spreadsheets the week we turned Clarion on. The briefing finds the lever before the standup does.',
    quoteAttribution: 'Marketing Director · Multi-state recovery network',
  },
  {
    num: '02',
    kicker: 'For admissions',
    role: 'Directors of Admissions',
    headline: 'A team that already knows',
    headlineEm: 'what to do next.',
    body:
      'Pulse reads overnight; recommended actions land before the morning huddle. Reps inherit the context the marketing team built, with citations back to the data row that justified the call.',
    bullets: [
      'Insights paired with recommended actions',
      'VOB-aware lead routing across sources',
      'Salesforce sync for the queue your team already runs',
      'Outcome tracking back to the ad that started it',
    ],
    quote:
      'Our reps walk into the morning huddle with the why already loaded. They\'re not chasing context — they\'re working the queue.',
    quoteAttribution: 'Director of Admissions · 240-bed IOP network',
  },
]

export function DualAudience() {
  const { COLOR } = useAuthPalette()
  const [headRef, headRevealed] = useReveal<HTMLDivElement>()
  return (
    <section
      id="audience"
      aria-labelledby="audience-headline"
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(96px, 12vw, 180px) clamp(20px, 4vw, 56px)',
        background: COLOR.surface2,
        borderTop: `1px solid ${COLOR.hairline}`,
        borderBottom: `1px solid ${COLOR.hairline}`,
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
            09 /<br />Built for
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
              Two teams. One product.
            </div>
            <h2
              id="audience-headline"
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
              Marketing leads.{' '}
              <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
                Admissions delivers.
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
              Clarion is the shared surface — the marketing team's signal becomes the
              admissions team's queue. One source of truth, two workflows, zero handoff loss.
            </p>
          </div>
        </div>

        <div style={{ position: 'relative' }}>
          <style>{`
            @media (min-width: 900px) {
              .clarion-dual-grid { grid-template-columns: 1fr 1fr !important; }
              .clarion-dual-divider { display: block !important; }
            }
          `}</style>

          {/* Vertical divider — only at desktop */}
          <div
            className="clarion-dual-divider"
            aria-hidden
            style={{
              display: 'none',
              position: 'absolute',
              left: '50%',
              top: 24,
              bottom: 24,
              width: 1,
              background: COLOR.hairline,
            }}
          />

          <div
            className="clarion-dual-grid"
            style={{
              display: 'grid',
              gridTemplateColumns: '1fr',
              gap: 'clamp(48px, 6vw, 80px)',
              alignItems: 'stretch',
            }}
          >
            {AUDIENCES.map((a, i) => (
              <AudienceColumn key={a.num} audience={a} delay={i * 100} />
            ))}
          </div>
        </div>
      </div>
    </section>
  )
}

function AudienceColumn({ audience, delay }: { audience: Audience; delay: number }) {
  const { COLOR } = useAuthPalette()
  const [ref, revealed] = useReveal<HTMLDivElement>()
  return (
    <div
      ref={ref}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        display: 'flex',
        flexDirection: 'column',
        gap: 28,
        padding: 'clamp(8px, 1vw, 24px) clamp(0px, 2vw, 24px)',
        transitionDelay: `${delay}ms`,
      }}
    >
      {/* Number + kicker */}
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 16 }}>
        <span
          aria-hidden
          style={{
            fontFamily: FONT.display,
            fontSize: 42,
            fontWeight: 700,
            letterSpacing: '-0.04em',
            color: 'transparent',
            WebkitTextStroke: `1px ${COLOR.divider}`,
            lineHeight: 1,
          }}
        >
          {audience.num}
        </span>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          <span
            style={{
              fontFamily: FONT.mono,
              fontSize: 11,
              fontWeight: 700,
              letterSpacing: '0.26em',
              textTransform: 'uppercase',
              color: 'var(--accent)',
            }}
          >
            {audience.kicker}
          </span>
          <span
            style={{
              fontFamily: FONT.sans,
              fontSize: 13,
              fontWeight: 500,
              color: COLOR.inkMute,
              letterSpacing: '-0.005em',
            }}
          >
            {audience.role}
          </span>
        </div>
      </div>

      {/* Headline */}
      <h3
        style={{
          margin: 0,
          fontFamily: FONT.display,
          fontSize: 'clamp(28px, 3.4vw, 44px)',
          fontWeight: 600,
          letterSpacing: '-0.03em',
          lineHeight: 1.05,
          color: COLOR.ink,
        }}
      >
        {audience.headline}
        <br />
        <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>{audience.headlineEm}</em>
      </h3>

      {/* Body */}
      <p
        style={{
          margin: 0,
          fontFamily: FONT.body,
          fontSize: 15,
          lineHeight: 1.55,
          color: COLOR.inkSoft,
          maxWidth: '52ch',
        }}
      >
        {audience.body}
      </p>

      {/* Bullets */}
      <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: 10 }}>
        {audience.bullets.map((b) => (
          <li key={b} style={{ display: 'flex', gap: 12, alignItems: 'flex-start' }}>
            <span
              aria-hidden
              style={{
                marginTop: 8,
                flexShrink: 0,
                width: 5,
                height: 5,
                borderRadius: '50%',
                background: 'var(--accent)',
                boxShadow: '0 0 8px var(--accent)',
              }}
            />
            <span style={{ fontFamily: FONT.body, fontSize: 14, lineHeight: 1.5, color: COLOR.ink }}>{b}</span>
          </li>
        ))}
      </ul>

      {/* Quote */}
      <blockquote
        style={{
          margin: 0,
          paddingLeft: 18,
          borderLeft: `1px solid var(--accent)`,
          display: 'flex',
          flexDirection: 'column',
          gap: 12,
        }}
      >
        <p
          style={{
            margin: 0,
            fontFamily: FONT.display,
            fontStyle: 'italic',
            fontSize: 'clamp(16px, 1.4vw, 19px)',
            fontWeight: 500,
            lineHeight: 1.45,
            color: COLOR.ink,
            letterSpacing: '-0.005em',
          }}
        >
          "{audience.quote}"
        </p>
        <cite
          style={{
            fontStyle: 'normal',
            fontFamily: FONT.mono,
            fontSize: 10,
            fontWeight: 700,
            letterSpacing: '0.22em',
            textTransform: 'uppercase',
            color: COLOR.inkMute,
          }}
        >
          — {audience.quoteAttribution}
        </cite>
      </blockquote>
    </div>
  )
}

export default DualAudience
