import { useNavigate } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { useReveal } from './useReveal'

/* ============================================================
 * SectionTeaser — compact landing-page teaser for sections that
 * have a deep page on the multi-page site.
 * ------------------------------------------------------------
 * Replaces the full-screen Analyst/Pulse/SynthReport/Connected-
 * Systems sections on the landing. Each teaser is a single
 * grid row: numbered kicker, headline, body, and a small set of
 * bullet leaders that hint at the depth on the deep page.
 *
 * Use:
 *   <SectionTeaser
 *     num="05"
 *     kicker="AI Analyst"
 *     headline="Ask the data anything."
 *     body="Natural language, cited sources, no benchmark hallucination."
 *     bullets={["Tool-using agent", "Six live data sources", ...]}
 *     ctaLabel="See how it thinks"
 *     ctaTo="/product/analyst"
 *     anchorId="analyst"
 *   />
 * ============================================================ */

export interface SectionTeaserProps {
  /** Two-digit section number to keep the landing in lock-step. */
  num: string
  /** Caps mono kicker line. */
  kicker: string
  /** Short headline — supports an inline emphasis chunk via `headlineEm`. */
  headline: string
  /** Optional accent-italic tail clause for the headline. */
  headlineEm?: string
  /** One-paragraph body, ~30-40 words. */
  body: string
  /** Three short proof leaders. Each renders as a single line. */
  bullets: string[]
  /** CTA label, e.g. "See how it thinks". */
  ctaLabel: string
  /** Route the CTA navigates to. */
  ctaTo: string
  /** Anchor id (kept for in-page nav from the header/footer). */
  anchorId: string
}

export function SectionTeaser({
  num,
  kicker,
  headline,
  headlineEm,
  body,
  bullets,
  ctaLabel,
  ctaTo,
  anchorId,
}: SectionTeaserProps) {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()
  const [ref, revealed] = useReveal<HTMLDivElement>()
  return (
    <section
      id={anchorId}
      aria-labelledby={`${anchorId}-headline`}
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(72px, 9vw, 128px) clamp(20px, 4vw, 56px)',
        background: COLOR.canvas,
      }}
    >
      <div
        ref={ref}
        className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
        style={{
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
          {num} /<br />
          {kicker}
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 22, maxWidth: 760 }}>
          <h2
            id={`${anchorId}-headline`}
            style={{
              margin: 0,
              fontFamily: FONT.display,
              fontSize: 'clamp(28px, 3.8vw, 52px)',
              fontWeight: 700,
              letterSpacing: '-0.025em',
              lineHeight: 1.08,
              color: COLOR.ink,
            }}
          >
            {headline}
            {headlineEm ? (
              <>
                {' '}
                <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
                  {headlineEm}
                </em>
              </>
            ) : null}
          </h2>
          <p
            style={{
              margin: 0,
              fontFamily: FONT.body,
              fontSize: 'clamp(16px, 1.3vw, 19px)',
              lineHeight: 1.55,
              color: COLOR.inkSoft,
              letterSpacing: '-0.005em',
              maxWidth: '60ch',
            }}
          >
            {body}
          </p>
          <ul
            style={{
              listStyle: 'none',
              margin: 0,
              padding: 0,
              display: 'flex',
              flexDirection: 'column',
              gap: 8,
            }}
          >
            {bullets.map((b) => (
              <li
                key={b}
                style={{
                  display: 'grid',
                  gridTemplateColumns: '14px 1fr',
                  gap: 12,
                  alignItems: 'baseline',
                  fontFamily: FONT.body,
                  fontSize: 14,
                  lineHeight: 1.55,
                  color: COLOR.ink,
                }}
              >
                <span aria-hidden style={{ color: 'var(--accent)' }}>
                  ·
                </span>
                <span>{b}</span>
              </li>
            ))}
          </ul>
          <button
            type="button"
            onClick={() => navigate(ctaTo)}
            style={{
              alignSelf: 'flex-start',
              marginTop: 8,
              display: 'inline-flex',
              alignItems: 'center',
              gap: 8,
              background: 'transparent',
              border: 'none',
              padding: '10px 4px',
              fontFamily: FONT.sans,
              fontSize: 14,
              fontWeight: 600,
              color: 'var(--accent)',
              cursor: 'pointer',
              letterSpacing: '-0.005em',
            }}
          >
            {ctaLabel}
            <ArrowRight size={14} />
          </button>
        </div>
      </div>
    </section>
  )
}

export default SectionTeaser
