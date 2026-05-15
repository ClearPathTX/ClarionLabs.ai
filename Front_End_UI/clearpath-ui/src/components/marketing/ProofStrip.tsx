import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { useReveal } from './useReveal'

/* ============================================================
 * ClarionLabs · Trust Grid
 * ------------------------------------------------------------
 * Replaces the editorial stat-table proof. Editorial header on
 * top, then a four-card trust grid below — each card lists a
 * trust claim, a numbered prefix, body copy, and a mono "badge"
 * footer line. Aurora is invoked once more here as the section's
 * atmospheric anchor.
 * ============================================================ */

interface TrustCard {
  num: string
  title: string
  titleEm?: string
  body: string
  badge: string
}

const CARDS: TrustCard[] = [
  {
    num: '01',
    title: 'HIPAA-compliant',
    titleEm: 'by design',
    body: 'Every record, every query, every audit trail.',
    badge: 'BAA on request',
  },
  {
    num: '02',
    title: 'SOC 2 Type II',
    body: 'Verified by an independent third-party assessor. Renewed annually.',
    badge: 'Audited Q3',
  },
  {
    num: '03',
    title: 'Row-Level Security',
    body: 'Postgres RLS enforced at the database, every query. Not bolted on at the app layer.',
    badge: 'Database-native',
  },
  {
    num: '04',
    title: 'Per-tenant ML',
    titleEm: 'No pooling.',
    body: 'Your data trains your model. No cross-tenant signal. No exceptions.',
    badge: 'Tenant-isolated',
  },
]

export function ProofStrip() {
  const { COLOR } = useAuthPalette()
  const [headRef, headRevealed] = useReveal<HTMLDivElement>()
  return (
    <section
      id="evidence"
      aria-labelledby="trust-headline"
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(96px, 12vw, 180px) clamp(20px, 4vw, 56px)',
        background: COLOR.canvas,
        overflow: 'hidden',
      }}
    >
      <div className="clarion-aurora" aria-hidden style={{ opacity: 0.6 }} />

      <div style={{ position: 'relative', zIndex: 1, maxWidth: 1280, margin: '0 auto', display: 'flex', flexDirection: 'column', gap: 'clamp(56px, 7vw, 96px)' }}>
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
            08 /<br />Trust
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
              An industry where every record matters
            </div>
            <h2
              id="trust-headline"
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
              Built compliant{' '}
              <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
                from the database up.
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
              Marketing tools fail in healthcare for the same reason every quarter — they
              bolt compliance on at the end. Clarion doesn't.
            </p>
          </div>
        </div>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(min(260px, 100%), 1fr))',
            gap: 0,
            border: `1px solid ${COLOR.hairline}`,
            background: COLOR.surface,
            borderRadius: 0,
          }}
        >
          {CARDS.map((c, i) => (
            <Card key={c.num} card={c} delay={i * 80} isFirst={i === 0} isLast={i === CARDS.length - 1} />
          ))}
        </div>
      </div>
    </section>
  )
}

function Card({ card, delay, isLast }: { card: TrustCard; delay: number; isFirst: boolean; isLast: boolean }) {
  const { COLOR } = useAuthPalette()
  const [ref, revealed] = useReveal<HTMLDivElement>()
  return (
    <div
      ref={ref}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        padding: 'clamp(28px, 3vw, 44px)',
        borderRight: isLast ? 'none' : `1px solid ${COLOR.hairline}`,
        display: 'flex',
        flexDirection: 'column',
        gap: 18,
        minHeight: 240,
        transitionDelay: `${delay}ms`,
      }}
    >
      <span
        style={{
          fontFamily: FONT.mono,
          fontSize: 11,
          fontWeight: 700,
          letterSpacing: '0.26em',
          textTransform: 'uppercase',
          color: COLOR.inkMute,
        }}
      >
        {card.num}
      </span>
      <h3
        style={{
          margin: 0,
          fontFamily: FONT.display,
          fontSize: 'clamp(20px, 1.8vw, 24px)',
          fontWeight: 600,
          letterSpacing: '-0.015em',
          lineHeight: 1.2,
          color: COLOR.ink,
        }}
      >
        {card.title}
        {card.titleEm && (
          <>
            {' '}
            <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>{card.titleEm}</em>
          </>
        )}
      </h3>
      <p
        style={{
          margin: 0,
          fontFamily: FONT.body,
          fontSize: 14,
          lineHeight: 1.5,
          color: COLOR.inkSoft,
          flex: 1,
        }}
      >
        {card.body}
      </p>
      <span
        style={{
          fontFamily: FONT.mono,
          fontSize: 10,
          fontWeight: 700,
          letterSpacing: '0.22em',
          textTransform: 'uppercase',
          color: 'var(--accent)',
          paddingTop: 12,
          borderTop: `1px solid ${COLOR.hairline}`,
        }}
      >
        {card.badge}
      </span>
    </div>
  )
}

export default ProofStrip
