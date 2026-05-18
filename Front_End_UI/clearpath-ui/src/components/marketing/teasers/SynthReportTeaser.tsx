import { useNavigate } from 'react-router-dom'
import { ArrowUpRight, FileDown } from 'lucide-react'
import { FONT, useAuthPalette } from '../../../lib/clarion-tokens'
import { useReveal } from '../useReveal'

/* ============================================================
 * SynthReportTeaser — board-deck tear-out.
 * ------------------------------------------------------------
 * A landscape-oriented page preview that feels like a printed
 * report fragment: facility name in the corner, four KPIs across
 * the top, a small dual-line sparkline (Google vs Meta), and the
 * funnel pills strip beneath. The whole thing is bordered like
 * a torn page edge — dashed margin guide on the left, "PAGE 1
 * OF 12" mono stamp bottom-right.
 *
 * Funnel pills use the saturated gradients from SynthReportSection.
 * Sparkline is drawn from compact 12-point series so it reads as
 * a thumbnail, not a full chart.
 * ============================================================ */

const FUNNEL = [
  { label: 'NEW', val: '3,269', grad: 'linear-gradient(135deg, #5b8eff 0%, #2c4f8f 100%)' },
  { label: 'PENDING', val: '969', grad: 'linear-gradient(135deg, #f59e0b 0%, #7a4a05 100%)' },
  { label: 'VIABLE', val: '308', grad: 'linear-gradient(135deg, #06b6d4 0%, #0e6a7e 100%)' },
  { label: 'PITCHED', val: '300', grad: 'linear-gradient(135deg, #a855f7 0%, #5a2789 100%)' },
  { label: 'ADMITTED', val: '299', grad: 'linear-gradient(135deg, #34d39a 0%, #0d6e4d 100%)' },
]

const GOOGLE_SERIES = [38, 42, 40, 48, 52, 50, 58, 56, 62, 66, 64, 70]
const META_SERIES = [20, 24, 28, 26, 24, 26, 28, 30, 28, 25, 23, 22]

export function SynthReportTeaser() {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()
  const [ref, revealed] = useReveal<HTMLDivElement>()

  // Sparkline coordinates
  const W = 480
  const H = 70
  const maxG = 80
  const maxM = 40
  const stepX = W / (GOOGLE_SERIES.length - 1)
  const yG = (v: number) => H - (v / maxG) * (H - 8) - 4
  const yM = (v: number) => H - (v / maxM) * (H - 8) - 4
  const pathG = GOOGLE_SERIES.map((v, i) => `${i === 0 ? 'M' : 'L'} ${(i * stepX).toFixed(1)} ${yG(v).toFixed(1)}`).join(' ')
  const pathM = META_SERIES.map((v, i) => `${i === 0 ? 'M' : 'L'} ${(i * stepX).toFixed(1)} ${yM(v).toFixed(1)}`).join(' ')
  const fillG = `${pathG} L ${W} ${H} L 0 ${H} Z`

  return (
    <section
      id="synth"
      aria-labelledby="synth-headline"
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
          alignItems: 'start',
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
            paddingTop: 10,
          }}
        >
          07 /<br />SynthReport
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 28, maxWidth: 980 }}>
          <h2
            id="synth-headline"
            style={{
              margin: 0,
              fontFamily: FONT.display,
              fontSize: 'clamp(28px, 3.8vw, 52px)',
              fontWeight: 700,
              letterSpacing: '-0.025em',
              lineHeight: 1.08,
              color: COLOR.ink,
              maxWidth: 720,
            }}
          >
            The board deck,{' '}
            <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
              written for you.
            </em>
          </h2>

          <p
            style={{
              margin: 0,
              fontFamily: FONT.body,
              fontSize: 'clamp(16px, 1.3vw, 19px)',
              lineHeight: 1.55,
              color: COLOR.inkSoft,
              letterSpacing: '-0.005em',
              maxWidth: '58ch',
            }}
          >
            Monthly performance across every channel, every funnel stage.
            Captioned, cited, PDF-ready.
          </p>

          {/* The page preview */}
          <button
            type="button"
            onClick={() => navigate('/product/synth-report')}
            aria-label="See what's in every SynthReport"
            className="clarion-teaser-window"
            style={{
              all: 'unset',
              cursor: 'pointer',
              display: 'block',
              position: 'relative',
              borderRadius: 18,
              border: `1px solid ${COLOR.divider}`,
              background: COLOR.surface,
              overflow: 'hidden',
              boxShadow: 'var(--shadow-md)',
              transition: 'transform 240ms cubic-bezier(0.2, 0.8, 0.2, 1), border-color 240ms ease',
            }}
          >
            {/* Page margin guide — dashed left line, like a print mark */}
            <span
              aria-hidden
              style={{
                position: 'absolute',
                left: 20,
                top: 64,
                bottom: 56,
                width: 1,
                backgroundImage: `repeating-linear-gradient(to bottom, ${COLOR.divider} 0 4px, transparent 4px 10px)`,
                opacity: 0.7,
              }}
            />
            <span
              aria-hidden
              style={{
                position: 'absolute',
                left: 4,
                top: 20,
                fontFamily: FONT.mono,
                fontSize: 8,
                fontWeight: 700,
                letterSpacing: '0.20em',
                color: COLOR.inkMute,
                writingMode: 'vertical-rl',
                transform: 'rotate(180deg)',
              }}
            >
              NOV · 2025
            </span>

            {/* Header */}
            <div
              style={{
                padding: 'clamp(20px, 2.4vw, 32px) clamp(20px, 2vw, 32px) 16px clamp(40px, 3.6vw, 56px)',
                display: 'flex',
                alignItems: 'flex-end',
                justifyContent: 'space-between',
                gap: 16,
                flexWrap: 'wrap',
                borderBottom: `1px solid ${COLOR.hairline}`,
              }}
            >
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                <span
                  style={{
                    fontFamily: FONT.mono,
                    fontSize: 9.5,
                    fontWeight: 700,
                    letterSpacing: '0.22em',
                    textTransform: 'uppercase',
                    color: 'var(--accent)',
                  }}
                >
                  SynthReport · November 2025
                </span>
                <span
                  style={{
                    fontFamily: FONT.display,
                    fontSize: 'clamp(20px, 2.2vw, 28px)',
                    fontWeight: 700,
                    letterSpacing: '-0.02em',
                    color: COLOR.ink,
                    lineHeight: 1,
                  }}
                >
                  Serenity Springs Recovery
                </span>
              </div>
              <span
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 8,
                  fontFamily: FONT.mono,
                  fontSize: 10,
                  fontWeight: 700,
                  letterSpacing: '0.18em',
                  textTransform: 'uppercase',
                  color: COLOR.inkMute,
                }}
              >
                <FileDown size={11} />
                Page 1 / 12 · PDF
              </span>
            </div>

            {/* KPI row */}
            <div
              style={{
                padding: '20px clamp(20px, 2vw, 32px) 8px clamp(40px, 3.6vw, 56px)',
                display: 'grid',
                gridTemplateColumns: 'repeat(4, 1fr)',
                gap: 0,
              }}
            >
              <KPI label="TOTAL SPEND" val="$210,777" delta="+12%" positive />
              <KPI label="TOTAL LEADS" val="4,256" delta="+18%" positive divider />
              <KPI label="ADMITTED" val="299" delta="+22%" positive divider />
              <KPI label="COST / ADMIT" val="$704.94" delta="−9%" positive divider />
            </div>

            {/* Sparkline */}
            <div
              style={{
                padding: '12px clamp(20px, 2vw, 32px) 20px clamp(40px, 3.6vw, 56px)',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 12, marginBottom: 10 }}>
                <span
                  style={{
                    fontFamily: FONT.mono,
                    fontSize: 9.5,
                    fontWeight: 700,
                    letterSpacing: '0.20em',
                    textTransform: 'uppercase',
                    color: COLOR.inkMute,
                  }}
                >
                  Cross-channel trend · 30 days
                </span>
                <div style={{ display: 'inline-flex', alignItems: 'center', gap: 12 }}>
                  <Legend label="Google" color="#4285f4" />
                  <Legend label="Meta" color="#a855f7" />
                </div>
              </div>
              <svg
                viewBox={`0 0 ${W} ${H}`}
                preserveAspectRatio="none"
                style={{ width: '100%', height: 70, display: 'block' }}
              >
                <defs>
                  <linearGradient id="teaser-syn-g" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#4285f4" stopOpacity="0.3" />
                    <stop offset="100%" stopColor="#4285f4" stopOpacity="0" />
                  </linearGradient>
                </defs>
                {[0.25, 0.5, 0.75].map((p) => (
                  <line
                    key={p}
                    x1={0}
                    y1={H * p}
                    x2={W}
                    y2={H * p}
                    stroke={COLOR.hairline}
                    strokeDasharray="2 4"
                  />
                ))}
                <path d={fillG} fill="url(#teaser-syn-g)" />
                <path d={pathG} fill="none" stroke="#4285f4" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
                <path d={pathM} fill="none" stroke="#a855f7" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </div>

            {/* Funnel */}
            <div
              style={{
                padding: '0 clamp(20px, 2vw, 32px) 16px clamp(40px, 3.6vw, 56px)',
                display: 'grid',
                gridTemplateColumns: 'repeat(5, 1fr)',
                gap: 8,
              }}
            >
              {FUNNEL.map((f, i) => (
                <div
                  key={f.label}
                  style={{
                    position: 'relative',
                    overflow: 'hidden',
                    borderRadius: 8,
                    padding: '8px 10px',
                    background: f.grad,
                    color: 'rgba(255,255,255,0.96)',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 2,
                    boxShadow: '0 2px 8px rgba(0,0,0,0.18)',
                    transform: `translateY(${i * 0}px)`,
                  }}
                >
                  <span
                    aria-hidden
                    style={{
                      position: 'absolute',
                      inset: 0,
                      background:
                        'linear-gradient(135deg, rgba(255,255,255,0.12) 0%, transparent 60%)',
                      pointerEvents: 'none',
                    }}
                  />
                  <span
                    style={{
                      position: 'relative',
                      fontFamily: FONT.display,
                      fontSize: 'clamp(13px, 1.3vw, 16px)',
                      fontWeight: 700,
                      letterSpacing: '-0.02em',
                      lineHeight: 1,
                    }}
                  >
                    {f.val}
                  </span>
                  <span
                    style={{
                      position: 'relative',
                      fontFamily: FONT.mono,
                      fontSize: 7.5,
                      fontWeight: 700,
                      letterSpacing: '0.16em',
                      opacity: 0.92,
                    }}
                  >
                    {f.label}
                  </span>
                </div>
              ))}
            </div>

            {/* CTA strip */}
            <div
              style={{
                borderTop: `1px solid ${COLOR.hairline}`,
                padding: '12px clamp(20px, 2vw, 32px) 12px clamp(40px, 3.6vw, 56px)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 12,
                background:
                  'linear-gradient(90deg, transparent 0%, color-mix(in oklab, var(--accent) 4%, transparent) 100%)',
              }}
            >
              <span
                style={{
                  fontFamily: FONT.mono,
                  fontSize: 10.5,
                  fontWeight: 700,
                  letterSpacing: '0.22em',
                  textTransform: 'uppercase',
                  color: COLOR.inkMute,
                }}
              >
                + 11 more pages · captioned · cited
              </span>
              <span
                className="clarion-teaser-arrow"
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 6,
                  fontFamily: FONT.sans,
                  fontSize: 13,
                  fontWeight: 600,
                  color: 'var(--accent)',
                  letterSpacing: '-0.005em',
                  transition: 'transform 240ms cubic-bezier(0.2, 0.8, 0.2, 1)',
                }}
              >
                See what's in every report
                <ArrowUpRight size={14} />
              </span>
            </div>
          </button>
        </div>
      </div>
    </section>
  )
}

function KPI({
  label,
  val,
  delta,
  positive,
  divider,
}: {
  label: string
  val: string
  delta: string
  positive?: boolean
  divider?: boolean
}) {
  const { COLOR } = useAuthPalette()
  return (
    <div
      style={{
        display: 'flex',
        flexDirection: 'column',
        gap: 4,
        paddingLeft: divider ? 16 : 0,
        borderLeft: divider ? `1px solid ${COLOR.hairline}` : 'none',
      }}
    >
      <span
        style={{
          fontFamily: FONT.mono,
          fontSize: 9,
          fontWeight: 700,
          letterSpacing: '0.20em',
          color: COLOR.inkMute,
        }}
      >
        {label}
      </span>
      <span
        style={{
          fontFamily: FONT.display,
          fontSize: 'clamp(20px, 2vw, 26px)',
          fontWeight: 700,
          letterSpacing: '-0.025em',
          color: COLOR.ink,
          lineHeight: 1,
        }}
      >
        {val}
      </span>
      <span
        style={{
          fontFamily: FONT.mono,
          fontSize: 9.5,
          fontWeight: 700,
          letterSpacing: '0.16em',
          color: positive ? 'var(--accent)' : COLOR.inkMute,
          display: 'inline-flex',
          alignItems: 'baseline',
          gap: 3,
        }}
      >
        <span aria-hidden style={{ fontSize: 8 }}>{positive ? '▲' : '▼'}</span>
        {delta} MoM
      </span>
    </div>
  )
}

function Legend({ label, color }: { label: string; color: string }) {
  const { COLOR } = useAuthPalette()
  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 5,
        fontFamily: FONT.mono,
        fontSize: 9,
        fontWeight: 700,
        letterSpacing: '0.18em',
        textTransform: 'uppercase',
        color: COLOR.inkSoft,
      }}
    >
      <span aria-hidden style={{ width: 8, height: 2, background: color, borderRadius: 2 }} />
      {label}
    </span>
  )
}

export default SynthReportTeaser
