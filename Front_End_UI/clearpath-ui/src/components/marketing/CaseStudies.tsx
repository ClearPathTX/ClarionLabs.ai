import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { useReveal } from './useReveal'

/* ============================================================
 * ClarionLabs · Case Studies
 * ------------------------------------------------------------
 * Three anonymized proof tiles. Each tile has a hero metric, a
 * one-line outcome, a description of the org, and a "scope" line
 * stating which products were used and the time-to-result. Names
 * are anonymized; the founder can swap in real customer names
 * later by editing the CASES array.
 * ============================================================ */

interface Case {
  metric: string
  metricUnit: string
  outcome: string
  facility: string
  scope: string
  timeframe: string
}

const CASES: Case[] = [
  {
    metric: '-37%',
    metricUnit: 'Cost / Admission',
    outcome: 'Cut cost-per-admission by reallocating Meta prospecting spend into branded Google retargeting.',
    facility: 'Multi-state recovery network · 240 beds',
    scope: 'Pulse + Analyst + per-tenant ML',
    timeframe: '90-day window',
  },
  {
    metric: '14×',
    metricUnit: 'Faster reporting',
    outcome: 'Replaced a weekly 6-hour spreadsheet reconciliation with a daily 20-minute SynthReport review.',
    facility: 'Boutique residential facility · 28 beds',
    scope: 'SynthReport + Pulse',
    timeframe: 'From day 14',
  },
  {
    metric: '+22%',
    metricUnit: 'Admit-rate lift',
    outcome: 'Lifted admit rate across paid channels after isolating low-intent conversion events from the optimization model.',
    facility: 'IOP / PHP operator · 5 locations',
    scope: 'Per-tenant ML + Analyst tool-call transparency',
    timeframe: '60-day window',
  },
]

export function CaseStudies() {
  const { COLOR } = useAuthPalette()
  const [headRef, headRevealed] = useReveal<HTMLDivElement>()
  return (
    <section
      id="proof"
      aria-labelledby="proof-headline"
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
            10 /<br />Proof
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
              From the field
            </div>
            <h2
              id="proof-headline"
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
              Real facilities,{' '}
              <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
                measurable outcomes.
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
              Anonymized so we can talk about the numbers; real enough that the buyer on
              the other side of the table will recognize their own facility.
            </p>
          </div>
        </div>

        <style>{`
          @media (min-width: 900px) {
            .clarion-cases-grid { grid-template-columns: 1fr 1fr 1fr !important; }
          }
        `}</style>
        <div
          className="clarion-cases-grid"
          style={{
            display: 'grid',
            gridTemplateColumns: '1fr',
            gap: 'clamp(16px, 1.6vw, 24px)',
          }}
        >
          {CASES.map((c, i) => (
            <CaseCard key={c.facility} c={c} delay={i * 100} />
          ))}
        </div>
      </div>
    </section>
  )
}

function CaseCard({ c, delay }: { c: Case; delay: number }) {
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
        overflow: 'hidden',
      }}
    >
      {/* Subtle aurora behind the metric */}
      <div
        aria-hidden
        style={{
          position: 'absolute',
          top: -40,
          right: -40,
          width: 220,
          height: 220,
          borderRadius: '50%',
          background: 'radial-gradient(circle, var(--accent) 0%, transparent 60%)',
          opacity: 0.08,
          filter: 'blur(40px)',
          pointerEvents: 'none',
        }}
      />

      {/* Hero metric */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4, position: 'relative' }}>
        <span
          style={{
            fontFamily: FONT.display,
            fontSize: 'clamp(48px, 6vw, 72px)',
            fontWeight: 700,
            letterSpacing: '-0.045em',
            lineHeight: 0.95,
            color: COLOR.ink,
          }}
        >
          {c.metric}
        </span>
        <span
          style={{
            fontFamily: FONT.mono,
            fontSize: 10,
            fontWeight: 700,
            letterSpacing: '0.26em',
            textTransform: 'uppercase',
            color: 'var(--accent)',
          }}
        >
          {c.metricUnit}
        </span>
      </div>

      {/* Outcome */}
      <p
        style={{
          margin: 0,
          fontFamily: FONT.display,
          fontStyle: 'italic',
          fontSize: 'clamp(16px, 1.4vw, 19px)',
          fontWeight: 500,
          lineHeight: 1.4,
          color: COLOR.ink,
          letterSpacing: '-0.005em',
          flex: 1,
          paddingLeft: 14,
          borderLeft: `1px solid var(--accent)`,
        }}
      >
        {c.outcome}
      </p>

      {/* Facility + scope */}
      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          gap: 6,
          paddingTop: 16,
          borderTop: `1px solid ${COLOR.hairline}`,
        }}
      >
        <span
          style={{
            fontFamily: FONT.sans,
            fontSize: 13,
            fontWeight: 600,
            color: COLOR.ink,
            letterSpacing: '-0.005em',
          }}
        >
          {c.facility}
        </span>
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
          {c.scope}
        </span>
        <span
          style={{
            fontFamily: FONT.mono,
            fontSize: 10,
            fontWeight: 600,
            letterSpacing: '0.16em',
            textTransform: 'uppercase',
            color: COLOR.inkMute,
          }}
        >
          {c.timeframe}
        </span>
      </div>
    </div>
  )
}

export default CaseStudies
