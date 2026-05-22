import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { useReveal } from './useReveal'

/* ============================================================
 * ClarionLabs · Industry — Manifesto
 * ------------------------------------------------------------
 * Replaces the generic two-column "built for behavioral health"
 * panel with an editorial manifesto: three propositions, each
 * numbered, each set in oversized italic display type. Reads
 * like a publication's masthead statement, not a feature list.
 *
 * The aurora is invoked once here as the signature accent.
 * ============================================================ */

interface Proposition {
  num: string
  prop: string
  body: string
}

const PROPS: Proposition[] = [
  {
    num: 'I.',
    prop: 'The decision window is fourteen days.',
    body: 'From first ad impression to admission is two weeks at the high end. Every signal must travel that distance intact, or it is noise.',
  },
  {
    num: 'II.',
    prop: 'Calls are the conversion.',
    body: 'Treatment-center leads convert by phone, not by form. The product that ignores the call is the product that misses the point.',
  },
  {
    num: 'III.',
    prop: 'Generic tools were built for a different problem.',
    body: 'Verification of benefits. Clinical-fit gating. HIPAA exposure on every record. None of this is in the marketing-analytics playbook.',
  },
]

export function IndustrySection() {
  const { COLOR } = useAuthPalette()
  const [headRef, headRevealed] = useReveal<HTMLDivElement>()
  return (
    <section
      id="industry"
      aria-labelledby="industry-headline"
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(96px, 12vw, 180px) clamp(20px, 4vw, 56px)',
        background: COLOR.surface2,
        borderTop: `1px solid ${COLOR.hairline}`,
        borderBottom: `1px solid ${COLOR.hairline}`,
        overflow: 'hidden',
      }}
    >
      <div className="clarion-aurora" aria-hidden style={{ opacity: 0.6 }} />

      <div style={{ position: 'relative', zIndex: 1, maxWidth: 1280, margin: '0 auto', display: 'flex', flexDirection: 'column', gap: 'clamp(56px, 8vw, 120px)' }}>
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
            11 /<br />Vertical
          </div>
          <div style={{ maxWidth: 900, display: 'flex', flexDirection: 'column', gap: 20 }}>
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
              The case for vertical
            </div>
            <h2
              id="industry-headline"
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
              A manifesto, in three{' '}
              <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>propositions.</em>
            </h2>
          </div>
        </div>

        <ol
          style={{
            listStyle: 'none',
            margin: 0,
            padding: 0,
            display: 'flex',
            flexDirection: 'column',
            gap: 'clamp(48px, 6vw, 88px)',
          }}
        >
          {PROPS.map((p, i) => (
            <Proposition key={p.num} prop={p} index={i} />
          ))}
        </ol>
      </div>
    </section>
  )
}

function Proposition({ prop, index }: { prop: Proposition; index: number }) {
  const { COLOR } = useAuthPalette()
  const [ref, revealed] = useReveal<HTMLLIElement>()
  return (
    <li
      ref={ref}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        display: 'grid',
        gridTemplateColumns: 'auto 1fr',
        gap: 'clamp(20px, 3vw, 56px)',
        alignItems: 'baseline',
        transitionDelay: `${index * 80}ms`,
      }}
    >
      <span
        aria-hidden
        style={{
          fontFamily: FONT.display,
          fontStyle: 'italic',
          fontSize: 'clamp(40px, 5vw, 68px)',
          fontWeight: 500,
          letterSpacing: '-0.02em',
          color: 'var(--accent)',
          lineHeight: 1,
          minWidth: 'clamp(48px, 5vw, 88px)',
        }}
      >
        {prop.num}
      </span>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 18, maxWidth: 820 }}>
        <p
          style={{
            margin: 0,
            fontFamily: FONT.display,
            fontSize: 'clamp(26px, 3.6vw, 48px)',
            fontWeight: 600,
            letterSpacing: '-0.025em',
            lineHeight: 1.1,
            color: COLOR.ink,
          }}
        >
          {prop.prop}
        </p>
        <p
          style={{
            margin: 0,
            fontFamily: FONT.body,
            fontSize: 'clamp(15px, 1.2vw, 18px)',
            lineHeight: 1.55,
            color: COLOR.inkSoft,
            maxWidth: '56ch',
          }}
        >
          {prop.body}
        </p>
      </div>
    </li>
  )
}

export default IndustrySection
