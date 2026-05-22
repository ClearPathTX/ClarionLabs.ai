import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { MarketingLayout } from '../../layouts/MarketingLayout'
import { SynthReportSection } from '../../components/marketing/SynthReportSection'
import { ClosingCall } from '../../components/marketing/ClosingCall'
import { useReveal } from '../../components/marketing/useReveal'
import { useDemoLogin } from '../../hooks/useDemoLogin'
import { LoginSplash } from '../../components/auth/LoginSplash'

/* ============================================================
 * /product/synth-report — SynthReport deep dive.
 * ------------------------------------------------------------
 * Composition:
 *   01  PageHero          kicker + headline + lede
 *   02  SynthReportSection in-product mock at full size
 *   03  WhatsInside        sections of the report
 *   04  HowItDiffers       contrast vs. exporting a dashboard
 *   05  ClosingCall        demo CTA
 * ============================================================ */
export const ProductSynthReport = () => {
  return (
    <MarketingLayout>
      <PageHero />
      <SynthReportSection />
      <WhatsInside />
      <HowItDiffers />
      <DeepClosing />
    </MarketingLayout>
  )
}

/* ─────────────── 01 · Page hero ─────────────── */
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
          01 /<br />Product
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
            SynthReport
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
            The board deck,{' '}
            <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
              written for you.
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
            Monthly performance, every channel, every funnel stage, on a single
            export-ready report. Spend, leads, admissions, cost per admit, and
            the funnel transitions between them — synthesised, captioned, and
            cited.
          </p>
        </div>
      </div>
    </section>
  )
}

/* ─────────────── 03 · What's inside ─────────────── */
const SECTIONS = [
  {
    num: '01',
    title: 'Headline KPIs',
    body: 'Spend, leads, admits, cost per admit — month-over-month deltas captioned in plain English. No reading the chart to figure out the story.',
  },
  {
    num: '02',
    title: 'Cross-channel trend',
    body: 'Google + Meta in one chart. Where the volume is, where it\'s growing, where the gap is widening or closing.',
  },
  {
    num: '03',
    title: 'Admissions funnel',
    body: 'New → Pending VOB → Viable → Admitted. Conversion rate at every transition, with the count and the percentage.',
  },
  {
    num: '04',
    title: 'Insight callouts',
    body: 'Three to five takeaways Clarion thinks matter most this month, each with the rows it pulled to back the claim.',
  },
  {
    num: '05',
    title: 'Channel breakdown',
    body: 'Per-channel spend, leads, and admits. Where each dollar went and what came back.',
  },
  {
    num: '06',
    title: 'PDF export',
    body: 'One click to a board-ready PDF. The same layout, the same numbers, branded for your facility.',
  },
]

function WhatsInside() {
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
            03 /<br />Inside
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
            What's in every report.
          </h2>
        </div>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))',
            gap: 'clamp(20px, 2vw, 32px)',
          }}
        >
          {SECTIONS.map((s) => (
            <SectionCard key={s.num} card={s} />
          ))}
        </div>
      </div>
    </section>
  )
}

function SectionCard({ card }: { card: (typeof SECTIONS)[number] }) {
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
        {card.num}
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
        {card.title}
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
        {card.body}
      </p>
    </div>
  )
}

/* ─────────────── 04 · How it differs ─────────────── */
const DIFFERS = [
  {
    not: 'A dashboard export.',
    is: 'A narrative. Numbers in service of an argument, not a wall of tiles.',
  },
  {
    not: 'A Looker / Tableau template.',
    is: 'Treatment-center-specific layout. VOB stages, call-as-conversion, admissions funnel — out of the box.',
  },
  {
    not: 'Generated once a quarter for the board.',
    is: 'Available the first of every month, automatically. The board deck is a download, not a project.',
  },
]

function HowItDiffers() {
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
            04 /<br />Contrast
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
            What it is not.
          </h2>
        </div>

        <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 0 }}>
          {DIFFERS.map((d, i) => (
            <DiffersRow key={i} row={d} />
          ))}
        </ul>
      </div>
    </section>
  )
}

function DiffersRow({ row }: { row: (typeof DIFFERS)[number] }) {
  const { COLOR } = useAuthPalette()
  const [ref, revealed] = useReveal<HTMLLIElement>()
  return (
    <li
      ref={ref}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        display: 'grid',
        gridTemplateColumns: '1fr 1fr',
        gap: 'clamp(20px, 3vw, 48px)',
        padding: '24px 0',
        borderTop: `1px solid ${COLOR.hairline}`,
        alignItems: 'baseline',
      }}
    >
      <div
        style={{
          fontFamily: FONT.body,
          fontSize: 'clamp(15px, 1.3vw, 18px)',
          color: COLOR.inkMute,
          textDecoration: 'line-through',
          textDecorationColor: 'color-mix(in oklab, var(--ink) 24%, transparent)',
          lineHeight: 1.45,
        }}
      >
        {row.not}
      </div>
      <div
        style={{
          fontFamily: FONT.body,
          fontSize: 'clamp(15px, 1.3vw, 18px)',
          color: COLOR.ink,
          fontWeight: 500,
          lineHeight: 1.45,
        }}
      >
        {row.is}
      </div>
    </li>
  )
}

/* ─────────────── 05 · Closing ─────────────── */
function DeepClosing() {
  const { handleDemoClick, isDemoLoading, showSplash } = useDemoLogin()
  return (
    <>
      <ClosingCall onDemoClick={handleDemoClick} isDemoLoading={isDemoLoading} />
      {showSplash && <LoginSplash />}
    </>
  )
}

export default ProductSynthReport
