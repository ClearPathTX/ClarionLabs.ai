import { useNavigate } from 'react-router-dom'
import { ArrowUpRight } from 'lucide-react'
import { FONT, useAuthPalette } from '../../../lib/clarion-tokens'
import { useReveal } from '../useReveal'

/* ============================================================
 * ConnectedSystemsTeaser — radial source-stitching diagram.
 * ------------------------------------------------------------
 * A compact left/right split: copy on the left, a small bespoke
 * SVG diagram on the right. Five source dots arranged in a half-
 * circle on the left edge, each connected via a gradient curve
 * to a pulsing convergence node on the right. The center node
 * sits inside a glow that bleeds through the panel — a hint at
 * the reconciliation pitch without recreating the full wedge.
 *
 * Distinct from the other teasers in vertical rhythm: this one
 * is wider in landscape than tall, so it breaks the "stacked
 * cards" pattern that dominates the page.
 * ============================================================ */

const SOURCES = [
  { label: 'Google Ads', color: '#4285f4', y: 12 },
  { label: 'Meta Ads', color: '#a855f7', y: 30 },
  { label: 'GA4', color: '#f59e0b', y: 50 },
  { label: 'Salesforce', color: '#22d3a3', y: 70 },
  { label: 'Call Tracking', color: '#34d39a', y: 88 },
]

export function ConnectedSystemsTeaser() {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()
  const [ref, revealed] = useReveal<HTMLDivElement>()

  return (
    <section
      id="connected"
      aria-labelledby="connected-headline"
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(72px, 9vw, 128px) clamp(20px, 4vw, 56px)',
        background: COLOR.surface2,
        borderTop: `1px solid ${COLOR.hairline}`,
        borderBottom: `1px solid ${COLOR.hairline}`,
        overflow: 'hidden',
      }}
    >
      {/* Background aurora bloom (subtle) */}
      <div className="clarion-aurora" aria-hidden style={{ opacity: 0.5 }} />

      <div
        ref={ref}
        className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
        style={{
          position: 'relative',
          zIndex: 1,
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
          03 /<br />Connected
        </div>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1.1fr)',
            gap: 'clamp(28px, 4vw, 64px)',
            alignItems: 'center',
          }}
          className="clarion-cs-teaser-grid"
        >
          {/* Copy column */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
            <h2
              id="connected-headline"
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
              Six platforms.{' '}
              <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
                One source of truth.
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
                maxWidth: '52ch',
              }}
            >
              Google Ads, Meta, GA4, CTM, Salesforce — connected once,
              reconciled into a single lead-level view your marketing and
              admissions teams share.
            </p>

            {/* Inline stat strip */}
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(3, 1fr)',
                gap: 0,
                marginTop: 6,
                borderTop: `1px solid ${COLOR.hairline}`,
                paddingTop: 16,
              }}
            >
              <Stat val="6" label="Live integrations" />
              <Stat val="< 10min" label="Time to first sync" divider />
              <Stat val="0" label="CSVs required" divider />
            </div>
          </div>

          {/* Diagram column */}
          <button
            type="button"
            onClick={() => navigate('/product/connected-systems')}
            aria-label="See every integration"
            className="clarion-teaser-window"
            style={{
              all: 'unset',
              cursor: 'pointer',
              display: 'block',
              position: 'relative',
              borderRadius: 18,
              border: `1px solid ${COLOR.divider}`,
              background: COLOR.surface,
              padding: 0,
              overflow: 'hidden',
              boxShadow: 'var(--shadow-md)',
              transition: 'transform 240ms cubic-bezier(0.2, 0.8, 0.2, 1), border-color 240ms ease',
            }}
          >
            {/* Mini chrome */}
            <div
              style={{
                padding: '10px 16px',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                borderBottom: `1px solid ${COLOR.hairline}`,
              }}
            >
              <span
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 8,
                  fontFamily: FONT.mono,
                  fontSize: 10,
                  fontWeight: 700,
                  letterSpacing: '0.22em',
                  textTransform: 'uppercase',
                  color: 'var(--accent)',
                }}
              >
                <span
                  aria-hidden
                  style={{
                    width: 6,
                    height: 6,
                    borderRadius: '50%',
                    background: 'var(--accent)',
                    boxShadow: '0 0 8px var(--accent)',
                  }}
                />
                Reconciliation graph
              </span>
              <span
                style={{
                  fontFamily: FONT.mono,
                  fontSize: 9.5,
                  fontWeight: 700,
                  letterSpacing: '0.18em',
                  color: COLOR.inkMute,
                }}
              >
                5 sources → 1 identity
              </span>
            </div>

            {/* The diagram */}
            <div
              style={{
                position: 'relative',
                padding: '24px 20px',
                minHeight: 320,
              }}
            >
              {/* Glow behind convergence */}
              <div
                aria-hidden
                style={{
                  position: 'absolute',
                  right: '14%',
                  top: '50%',
                  transform: 'translate(50%, -50%)',
                  width: 200,
                  height: 200,
                  borderRadius: '50%',
                  background: 'radial-gradient(circle, var(--accent) 0%, transparent 65%)',
                  opacity: 0.22,
                  filter: 'blur(36px)',
                  pointerEvents: 'none',
                }}
              />

              {/* SVG wedge */}
              <svg
                viewBox="0 0 500 320"
                preserveAspectRatio="xMidYMid meet"
                style={{
                  position: 'absolute',
                  inset: 24,
                  width: 'calc(100% - 48px)',
                  height: 'calc(100% - 48px)',
                  overflow: 'visible',
                }}
              >
                <defs>
                  {SOURCES.map((s, i) => (
                    <linearGradient key={i} id={`cs-tw-${i}`} x1="0%" y1="50%" x2="100%" y2="50%">
                      <stop offset="0%" stopColor={s.color} stopOpacity="0.95" />
                      <stop offset="100%" stopColor="var(--accent)" stopOpacity="0.55" />
                    </linearGradient>
                  ))}
                </defs>

                {/* Curves */}
                {SOURCES.map((s, i) => {
                  const x1 = 30
                  const y1 = (s.y / 100) * 320
                  const x2 = 410
                  const y2 = 160
                  const cx = 200
                  const cy = (y1 + y2) / 2
                  const path = `M ${x1} ${y1} Q ${cx} ${cy} ${x2} ${y2}`
                  return (
                    <g key={s.label}>
                      <path
                        d={path}
                        fill="none"
                        stroke={`url(#cs-tw-${i})`}
                        strokeWidth="1.6"
                        strokeLinecap="round"
                        pathLength="100"
                        strokeDasharray="100"
                        style={{
                          animation: revealed
                            ? `clarion-line-draw 1400ms cubic-bezier(0.2, 0.8, 0.2, 1) ${250 + i * 90}ms both`
                            : 'none',
                        }}
                      />
                      {/* Source dot */}
                      <circle
                        cx={x1}
                        cy={y1}
                        r="5"
                        fill={s.color}
                        style={{
                          filter: `drop-shadow(0 0 6px ${s.color})`,
                          opacity: revealed ? 1 : 0,
                          transition: `opacity 360ms ease ${i * 90}ms`,
                        }}
                      />
                    </g>
                  )
                })}

                {/* Convergence: outer ring */}
                <circle
                  cx="410"
                  cy="160"
                  r="22"
                  fill="none"
                  stroke="var(--accent)"
                  strokeWidth="1"
                  strokeOpacity="0.4"
                />
                {/* Convergence: hollow surface */}
                <circle
                  cx="410"
                  cy="160"
                  r="14"
                  fill={COLOR.surface}
                  stroke="var(--accent)"
                  strokeWidth="1.4"
                />
                {/* Convergence: inner accent */}
                <circle
                  cx="410"
                  cy="160"
                  r="5"
                  fill="var(--accent)"
                  style={{
                    filter: 'drop-shadow(0 0 8px var(--accent))',
                  }}
                />
              </svg>

              {/* Source labels (absolutely positioned over SVG) */}
              <div
                style={{
                  position: 'relative',
                  zIndex: 1,
                  height: 272,
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'space-between',
                  pointerEvents: 'none',
                  width: 'fit-content',
                }}
              >
                {SOURCES.map((s, i) => (
                  <div
                    key={s.label}
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 10,
                      paddingLeft: 22,
                      opacity: revealed ? 1 : 0,
                      transform: revealed ? 'translateX(0)' : 'translateX(-8px)',
                      transition: `opacity 420ms ease ${100 + i * 80}ms, transform 420ms cubic-bezier(0.2, 0.8, 0.2, 1) ${100 + i * 80}ms`,
                    }}
                  >
                    <span
                      style={{
                        fontFamily: FONT.mono,
                        fontSize: 10,
                        fontWeight: 700,
                        letterSpacing: '0.18em',
                        textTransform: 'uppercase',
                        color: COLOR.ink,
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {s.label}
                    </span>
                  </div>
                ))}
              </div>

              {/* "Identity" label near convergence */}
              <div
                aria-hidden
                style={{
                  position: 'absolute',
                  right: 'calc(14% - 18px)',
                  top: 'calc(50% + 26px)',
                  transform: 'translateX(50%)',
                  fontFamily: FONT.mono,
                  fontSize: 9,
                  fontWeight: 700,
                  letterSpacing: '0.22em',
                  textTransform: 'uppercase',
                  color: 'var(--accent)',
                  whiteSpace: 'nowrap',
                  opacity: revealed ? 1 : 0,
                  transition: 'opacity 520ms ease 700ms',
                }}
              >
                Lead identity
              </div>
            </div>

            {/* CTA strip */}
            <div
              style={{
                borderTop: `1px solid ${COLOR.hairline}`,
                padding: '12px 16px',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 12,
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
                Stitched per lead, per facility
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
                See every integration
                <ArrowUpRight size={14} />
              </span>
            </div>
          </button>
        </div>
      </div>

      {/* Local style — collapse the diagram grid below 920px */}
      <style>{`
        @media (max-width: 920px) {
          .clarion-cs-teaser-grid {
            grid-template-columns: 1fr !important;
          }
        }
      `}</style>
    </section>
  )
}

function Stat({ val, label, divider }: { val: string; label: string; divider?: boolean }) {
  const { COLOR } = useAuthPalette()
  return (
    <div
      style={{
        display: 'flex',
        flexDirection: 'column',
        gap: 4,
        paddingLeft: divider ? 18 : 0,
        borderLeft: divider ? `1px solid ${COLOR.hairline}` : 'none',
      }}
    >
      <span
        style={{
          fontFamily: FONT.display,
          fontSize: 'clamp(18px, 1.6vw, 22px)',
          fontWeight: 700,
          letterSpacing: '-0.02em',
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
          letterSpacing: '0.18em',
          textTransform: 'uppercase',
          color: COLOR.inkMute,
        }}
      >
        {label}
      </span>
    </div>
  )
}

export default ConnectedSystemsTeaser
