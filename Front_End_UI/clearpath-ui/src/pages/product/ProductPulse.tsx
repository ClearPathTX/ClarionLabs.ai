import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { MarketingLayout } from '../../layouts/MarketingLayout'
import { PulseSection } from '../../components/marketing/PulseSection'
import { ClosingCall } from '../../components/marketing/ClosingCall'
import { useReveal } from '../../components/marketing/useReveal'
import { useDemoLogin } from '../../hooks/useDemoLogin'
import { LoginSplash } from '../../components/auth/LoginSplash'

/* ============================================================
 * /product/pulse — Pulse deep dive.
 * ------------------------------------------------------------
 * Composition:
 *   01  PageHero        kicker + headline + lede
 *   02  PulseSection    full landing-grade mock + bullets
 *   03  WhatItReplaces  the standup, the dashboard refresh, the export
 *   04  WhenItRuns      overnight read, batched, audit-logged
 *   05  ClosingCall     demo CTA
 *
 * The PulseMock is theme-aware (Phase 0 work) so it renders cleanly
 * in both modes.
 * ============================================================ */
export const ProductPulse = () => {
  return (
    <MarketingLayout>
      <PageHero />
      <PulseSection />
      <WhatItReplaces />
      <WhenItRuns />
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
            Pulse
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
            What changed overnight,{' '}
            <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
              and what to do about it.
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
            Pulse is the read your team should be doing every morning, written
            by Clarion the night before. Insights on one side, recommended
            actions on the other. One tap to ask Clarion why.
          </p>
        </div>
      </div>
    </section>
  )
}

/* ─────────────── 03 · What it replaces ─────────────── */
const REPLACES = [
  {
    not: 'The 9 a.m. standup.',
    is: 'A two-minute read everyone has already done by 8:55. The standup becomes "anything to add?" instead of "what happened yesterday?"',
  },
  {
    not: 'The dashboard refresh.',
    is: 'Clarion has already looked at the dashboards. You read what changed, not what stayed the same.',
  },
  {
    not: 'The Monday-morning export.',
    is: 'No CSVs. No pivot tables. The numbers, the context, and the recommended action — all in one paragraph.',
  },
]

function WhatItReplaces() {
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
            03 /<br />Replaces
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
            Three meetings you can stop having.
          </h2>
        </div>

        <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 0 }}>
          {REPLACES.map((r, i) => (
            <ReplacesRow key={i} row={r} />
          ))}
        </ul>
      </div>
    </section>
  )
}

function ReplacesRow({ row }: { row: (typeof REPLACES)[number] }) {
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

/* ─────────────── 04 · When it runs ─────────────── */
const RHYTHM = [
  {
    num: '01',
    when: 'Overnight',
    body: 'Clarion ingests yesterday\'s data from every connected source and runs anomaly detection, attribution recalculations, and conversion-rate windowing.',
  },
  {
    num: '02',
    when: 'Pre-dawn',
    body: 'Insights are scored, ranked, and paired with recommended actions. Anything below the relevance threshold is dropped — Pulse is a tight read, not a kitchen sink.',
  },
  {
    num: '03',
    when: 'First open',
    body: 'You read four to six insights with their actions. Tap an "Ask Clarion" handle on any of them to dig in without leaving the page.',
  },
]

function WhenItRuns() {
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
            04 /<br />Rhythm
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
            Written overnight. Read in two minutes.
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
          {RHYTHM.map((r) => (
            <RhythmCard key={r.num} step={r} />
          ))}
        </ol>
      </div>
    </section>
  )
}

function RhythmCard({ step }: { step: (typeof RHYTHM)[number] }) {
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

export default ProductPulse
