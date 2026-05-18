import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { useReveal } from './useReveal'

/* ============================================================
 * ClarionLabs · SynthReport Section
 * ------------------------------------------------------------
 * Editorial spread for SynthReport. Right column: a compact,
 * page-feeling in-product mock — chrome strip, hero metric
 * callout, single ad-spend trend chart with dual-line legend,
 * and the five-stage lead funnel pill row. Visually distinct
 * from the Pulse mock (which is a side-by-side card grid).
 * Left column: copy + numbered bullets.
 * ============================================================ */

interface Bullet {
  num: string
  title: string
  body: string
}

const BULLETS: Bullet[] = [
  {
    num: '01',
    title: 'Headline metrics first',
    body: 'Total spend, leads, admit rate, CAC, pipeline, and win rate — across every platform.',
  },
  {
    num: '02',
    title: 'Stage-by-stage funnel',
    body: 'Lead funnel and opportunity funnel side by side — see exactly where volume converts and where it leaks.',
  },
  {
    num: '03',
    title: 'PDF-ready, stakeholder-ready',
    body: 'Branded, paginated, and citable. Drop it into the Tuesday board email.',
  },
]

export function SynthReportSection() {
  const { COLOR } = useAuthPalette()
  const [headRef, headRevealed] = useReveal<HTMLDivElement>()
  const [mockRef, mockRevealed] = useReveal<HTMLDivElement>(0.12)

  return (
    <section
      id="synth"
      aria-labelledby="synth-headline"
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(96px, 12vw, 180px) clamp(20px, 4vw, 56px)',
        background: COLOR.canvas,
      }}
    >
      <div style={{ maxWidth: 1280, margin: '0 auto', display: 'flex', flexDirection: 'column', gap: 'clamp(48px, 6vw, 96px)' }}>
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
            07 /<br />SynthReport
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
              The full performance read
            </div>
            <h2
              id="synth-headline"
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
              The board report{' '}
              <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
                writes itself.
              </em>
            </h2>
          </div>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr', gap: 'clamp(48px, 6vw, 88px)', alignItems: 'center' }}>
          <style>{`
            @media (min-width: 900px) {
              .clarion-synth-spread {
                grid-template-columns: 1fr 1.4fr !important;
              }
            }
          `}</style>
          <div className="clarion-synth-spread" style={{ display: 'grid', gridTemplateColumns: '1fr', gap: 'clamp(48px, 6vw, 88px)', alignItems: 'center' }}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 28, maxWidth: 520 }}>
              <p
                style={{
                  margin: 0,
                  fontFamily: FONT.display,
                  fontStyle: 'italic',
                  fontSize: 'clamp(22px, 2.4vw, 28px)',
                  fontWeight: 500,
                  letterSpacing: '-0.01em',
                  lineHeight: 1.4,
                  color: COLOR.ink,
                  paddingLeft: 16,
                  borderLeft: `1px solid var(--accent)`,
                }}
              >
                Spend. Leads. Admissions.
                <br />
                One report. Every channel.
              </p>
              <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: 14 }}>
                {BULLETS.map((b, i) => (
                  <Row key={b.num} bullet={b} delay={i * 60} />
                ))}
              </ul>
            </div>

            <SynthReportMock mockRef={mockRef} revealed={mockRevealed} />
          </div>
        </div>
      </div>
    </section>
  )
}

function Row({ bullet, delay }: { bullet: Bullet; delay: number }) {
  const { COLOR } = useAuthPalette()
  const [ref, revealed] = useReveal<HTMLLIElement>()
  return (
    <li
      ref={ref}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        display: 'grid',
        gridTemplateColumns: '36px 1fr',
        gap: 16,
        padding: '14px 0',
        borderBottom: `1px solid ${COLOR.hairline}`,
        transitionDelay: `${delay}ms`,
      }}
    >
      <span style={{ fontFamily: FONT.mono, fontSize: 11, fontWeight: 700, letterSpacing: '0.22em', color: COLOR.inkMute, paddingTop: 2 }}>
        {bullet.num}
      </span>
      <div>
        <div style={{ fontFamily: FONT.sans, fontSize: 15, fontWeight: 600, color: COLOR.ink, letterSpacing: '-0.01em', marginBottom: 4 }}>
          {bullet.title}
        </div>
        <div style={{ fontFamily: FONT.body, fontSize: 14, fontWeight: 400, color: COLOR.inkSoft, lineHeight: 1.5 }}>
          {bullet.body}
        </div>
      </div>
    </li>
  )
}

/* ============================================================
 * SynthReportMock — compact, page-feeling artifact
 * ------------------------------------------------------------
 * Distinct shape from Pulse:
 *   - Top chrome:  "SynthReport · Nov · Serenity Springs"
 *   - Hero block:  3 stacked KPI rows (Total Spend / Total Leads /
 *                  Admitted) with delta chips
 *   - Trend:       single full-width dual-line area chart
 *   - Funnel:      5 gradient pills (New → Admitted)
 *   - Bottom:      "Page 1 / 12 · Generated by Clarion" footer
 * ============================================================ */

function SynthReportMock({ mockRef, revealed }: { mockRef: React.RefObject<HTMLDivElement | null>; revealed: boolean }) {
  // Theme-aware palette so the mock looks intentional in both themes.
  const { COLOR } = useAuthPalette()
  const bg        = COLOR.canvas
  const panel     = COLOR.surface
  const hairline  = COLOR.hairline
  const hairline2 = COLOR.divider
  const ink       = COLOR.ink
  const inkSoft   = COLOR.inkSoft
  const inkMute   = COLOR.inkMute
  const teal      = 'var(--accent)'
  const googleBlue = '#4285f4'
  const metaPurple = '#a855f7'

  const heroKpis = [
    { label: 'Total spend',  val: '$210,777', delta: '+12% MoM', positive: true  },
    { label: 'Total leads',  val: '4,256',    delta: '+18% MoM', positive: true  },
    { label: 'Admitted',     val: '299',      delta: '+22% MoM', positive: true  },
    { label: 'Cost / admit', val: '$704.94',  delta: '−9% MoM',  positive: true  },
  ]

  const funnel = [
    { label: 'NEW',         val: '3,269', pct: '100%',           grad: 'linear-gradient(135deg, #5b8eff 0%, #2c4f8f 100%)' },
    { label: 'PENDING VOB', val: '969',   pct: '30% of New',     grad: 'linear-gradient(135deg, #f59e0b 0%, #7a4a05 100%)' },
    { label: 'VIABLE VOB',  val: '308',   pct: '32% of Pending', grad: 'linear-gradient(135deg, #06b6d4 0%, #0e6a7e 100%)' },
    { label: 'PITCHED',     val: '300',   pct: '97% of Viable',  grad: 'linear-gradient(135deg, #a855f7 0%, #5a2789 100%)' },
    { label: 'ADMITTED',    val: '299',   pct: '100% of Pitched', grad: 'linear-gradient(135deg, #34d39a 0%, #0d6e4d 100%)' },
  ]

  // Smoother trend lines than before (no zero-dropouts so the chart
  // reads as a clean board-report visual, not a "sync gap" graph).
  const googleSeries = [4400, 4800, 4600, 5100, 5400, 5200, 5800, 5600, 6100, 6400, 6200, 6500, 6300, 6700, 6900, 6800, 7100, 7000, 7200, 7400]
  const metaSeries   = [1900, 2100, 2400, 2600, 2300, 2500, 2700, 2900, 2700, 2400, 2500, 2700, 2800, 3000, 2900, 2600, 2400, 2200, 2100, 2000]
  const days = googleSeries.length
  const chartW = 740, chartH = 160
  const stepX = chartW / (days - 1)
  const maxG = 8000, maxM = 4000
  const yG = (v: number) => chartH - (v / maxG) * (chartH - 20) - 10
  const yM = (v: number) => chartH - (v / maxM) * (chartH - 20) - 10
  const pathG = googleSeries.map((v, i) => `${i === 0 ? 'M' : 'L'} ${(i * stepX).toFixed(1)} ${yG(v).toFixed(1)}`).join(' ')
  const pathM = metaSeries.map((v, i) => `${i === 0 ? 'M' : 'L'} ${(i * stepX).toFixed(1)} ${yM(v).toFixed(1)}`).join(' ')
  const fillG = `${pathG} L ${chartW} ${chartH} L 0 ${chartH} Z`

  return (
    <div
      ref={mockRef}
      className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        position: 'relative',
        background: bg,
        border: `1px solid ${hairline2}`,
        borderRadius: 18,
        padding: 'clamp(20px, 2.4vw, 32px)',
        boxShadow: 'var(--shadow-lg)',
        display: 'flex',
        flexDirection: 'column',
        gap: 14,
        overflow: 'hidden',
        minHeight: 560,
      }}
    >
      {/* Chrome */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
          <div style={{ display: 'flex', gap: 6 }}>
            <span style={{ width: 10, height: 10, borderRadius: '50%', background: hairline2 }} />
            <span style={{ width: 10, height: 10, borderRadius: '50%', background: hairline2 }} />
            <span style={{ width: 10, height: 10, borderRadius: '50%', background: hairline2 }} />
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
            <span
              style={{
                fontFamily: FONT.mono,
                fontSize: 9,
                fontWeight: 700,
                letterSpacing: '0.22em',
                textTransform: 'uppercase',
                color: teal,
              }}
            >
              SynthReport · November
            </span>
            <span
              style={{
                fontFamily: FONT.display,
                fontSize: 13,
                fontWeight: 600,
                color: ink,
                letterSpacing: '-0.01em',
                lineHeight: 1,
              }}
            >
              Serenity Springs Recovery
            </span>
          </div>
        </div>
        <span
          style={{
            fontFamily: FONT.mono,
            fontSize: 10,
            fontWeight: 700,
            letterSpacing: '0.20em',
            textTransform: 'uppercase',
            color: inkMute,
            whiteSpace: 'nowrap',
          }}
        >
          Page 1 / 12 · PDF →
        </span>
      </div>

      {/* Hero metrics row — 4 across */}
      <div
        style={{
          padding: 'clamp(14px, 1.6vw, 20px)',
          background: panel,
          border: `1px solid ${hairline}`,
          borderRadius: 12,
          display: 'grid',
          gridTemplateColumns: 'repeat(4, 1fr)',
          gap: 14,
          backdropFilter: 'blur(6px)',
          WebkitBackdropFilter: 'blur(6px)',
        }}
      >
        {heroKpis.map((k, i) => (
          <div
            key={k.label}
            style={{
              display: 'flex',
              flexDirection: 'column',
              gap: 6,
              borderLeft: i === 0 ? 'none' : `1px solid ${hairline}`,
              paddingLeft: i === 0 ? 0 : 14,
            }}
          >
            <span
              style={{
                fontFamily: FONT.mono,
                fontSize: 9,
                fontWeight: 700,
                letterSpacing: '0.22em',
                textTransform: 'uppercase',
                color: inkMute,
              }}
            >
              {k.label}
            </span>
            <span
              style={{
                fontFamily: FONT.display,
                fontSize: 'clamp(20px, 2.4vw, 28px)',
                fontWeight: 700,
                letterSpacing: '-0.025em',
                color: ink,
                lineHeight: 1,
              }}
            >
              {k.val}
            </span>
            <span
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 5,
                fontFamily: FONT.mono,
                fontSize: 9,
                fontWeight: 700,
                letterSpacing: '0.16em',
                textTransform: 'uppercase',
                color: k.positive ? teal : inkMute,
              }}
            >
              {k.delta}
            </span>
          </div>
        ))}
      </div>

      {/* Trend chart */}
      <div
        style={{
          padding: 'clamp(14px, 1.6vw, 20px)',
          background: panel,
          border: `1px solid ${hairline}`,
          borderRadius: 12,
          display: 'flex',
          flexDirection: 'column',
          gap: 10,
          backdropFilter: 'blur(6px)',
          WebkitBackdropFilter: 'blur(6px)',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}>
          <span
            style={{
              fontFamily: FONT.mono,
              fontSize: 9,
              fontWeight: 700,
              letterSpacing: '0.24em',
              textTransform: 'uppercase',
              color: teal,
            }}
          >
            Ad spend · 20-day window
          </span>
          <div style={{ display: 'flex', gap: 14 }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontFamily: FONT.sans, fontSize: 10, color: inkSoft }}>
              <span style={{ width: 12, height: 2, background: googleBlue, borderRadius: 1 }} />
              <span style={{ fontWeight: 600, color: ink }}>$125.5K</span>
              <span style={{ color: inkMute }}>Google</span>
            </span>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontFamily: FONT.sans, fontSize: 10, color: inkSoft }}>
              <span style={{ width: 12, height: 2, background: metaPurple, borderRadius: 1 }} />
              <span style={{ fontWeight: 600, color: ink }}>$85.2K</span>
              <span style={{ color: inkMute }}>Meta</span>
            </span>
          </div>
        </div>
        <svg viewBox={`0 0 ${chartW} ${chartH + 20}`} preserveAspectRatio="none" style={{ width: '100%', height: 160, display: 'block' }}>
          <defs>
            <linearGradient id="synth2-google-fill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={googleBlue} stopOpacity="0.32" />
              <stop offset="100%" stopColor={googleBlue} stopOpacity="0" />
            </linearGradient>
          </defs>
          {[0.25, 0.5, 0.75, 1].map((p) => (
            <line key={p} x1="0" y1={chartH * p} x2={chartW} y2={chartH * p} stroke={hairline} strokeDasharray="2 4" />
          ))}
          <path d={fillG} fill="url(#synth2-google-fill)" />
          <path d={pathG} fill="none" stroke={googleBlue} strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
          <path d={pathM} fill="none" stroke={metaPurple} strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" strokeDasharray="0" />
        </svg>
      </div>

      {/* Funnel pills */}
      <div
        style={{
          padding: 'clamp(14px, 1.6vw, 20px)',
          background: panel,
          border: `1px solid ${hairline}`,
          borderRadius: 12,
          display: 'flex',
          flexDirection: 'column',
          gap: 10,
          backdropFilter: 'blur(6px)',
          WebkitBackdropFilter: 'blur(6px)',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span
            style={{
              fontFamily: FONT.mono,
              fontSize: 9,
              fontWeight: 700,
              letterSpacing: '0.24em',
              textTransform: 'uppercase',
              color: teal,
            }}
          >
            Lead funnel · stage-by-stage
          </span>
          <span
            style={{
              fontFamily: FONT.mono,
              fontSize: 9,
              fontWeight: 700,
              letterSpacing: '0.20em',
              textTransform: 'uppercase',
              color: inkMute,
            }}
          >
            New → Admitted
          </span>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(5, 1fr)', gap: 6 }}>
          {funnel.map((f) => (
            <div
              key={f.label}
              style={{
                background: f.grad,
                borderRadius: 10,
                padding: '10px 12px',
                display: 'flex',
                flexDirection: 'column',
                gap: 2,
                color: 'rgba(255,255,255,0.96)',
                boxShadow: '0 4px 16px rgba(0,0,0,0.20)',
                position: 'relative',
                overflow: 'hidden',
              }}
            >
              <span aria-hidden style={{ position: 'absolute', inset: 0, background: 'linear-gradient(135deg, rgba(255,255,255,0.10) 0%, transparent 60%)', pointerEvents: 'none' }} />
              <span style={{ fontFamily: FONT.display, fontSize: 20, fontWeight: 700, letterSpacing: '-0.025em', position: 'relative' }}>
                {f.val}
              </span>
              <span style={{ fontFamily: FONT.mono, fontSize: 7.5, fontWeight: 700, letterSpacing: '0.16em', textTransform: 'uppercase', opacity: 0.92, position: 'relative' }}>
                {f.label}
              </span>
              <span style={{ fontFamily: FONT.mono, fontSize: 7, fontWeight: 600, letterSpacing: '0.10em', opacity: 0.70, position: 'relative' }}>
                {f.pct}
              </span>
            </div>
          ))}
        </div>
      </div>

      {/* Footer attribution */}
      <div
        style={{
          paddingTop: 6,
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          fontFamily: FONT.mono,
          fontSize: 9,
          fontWeight: 700,
          letterSpacing: '0.22em',
          textTransform: 'uppercase',
          color: inkMute,
        }}
      >
        <span>Generated by Clarion · 09:00 CST</span>
        <span>Page 1 / 12</span>
      </div>
    </div>
  )
}

export default SynthReportSection
