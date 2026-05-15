import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { useReveal } from './useReveal'

/* ============================================================
 * ClarionLabs · Connected Systems — The Wedge
 * ------------------------------------------------------------
 * The page's strongest argument, illustrated. Five upstream
 * sources draw inward to one reconciled lead-level identity.
 * Custom SVG (not LiveProductStage). Lines animate stroke-draw
 * on viewport-enter; the convergence point pulses on a loop.
 * ============================================================ */

interface Source {
  label: string
  sub: string
  color: string
  /* Source point Y position (out of 100) */
  y: number
}

export function ConnectedSystems() {
  const { COLOR } = useAuthPalette()
  const [headRef, headRevealed] = useReveal<HTMLDivElement>()
  const [diagramRef, diagramRevealed] = useReveal<HTMLDivElement>(0.12)

  const sources: Source[] = [
    { label: 'GOOGLE ADS',    sub: 'Spend, conversions',     color: '#4285f4', y: 12 },
    { label: 'META ADS',      sub: 'Insights, attribution',  color: '#a855f7', y: 30 },
    { label: 'GA4',           sub: 'Events, sessions',       color: '#f59e0b', y: 50 },
    { label: 'SALESFORCE',    sub: 'Leads, admissions',      color: '#22d3a3', y: 70 },
    { label: 'CALL TRACKING', sub: 'Calls, intent',          color: '#34d39a', y: 88 },
  ]

  return (
    <section
      aria-labelledby="wedge-headline"
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(96px, 12vw, 180px) clamp(20px, 4vw, 56px)',
        background: COLOR.canvas,
      }}
    >
      <div style={{ maxWidth: 1280, margin: '0 auto', display: 'flex', flexDirection: 'column', gap: 'clamp(48px, 6vw, 88px)' }}>
        {/* Numbered editorial header */}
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
            03 /<br />The signal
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
              <span
                style={{
                  width: 7,
                  height: 7,
                  borderRadius: '50%',
                  background: 'var(--accent)',
                  boxShadow: '0 0 10px var(--accent)',
                }}
              />
              The wedge
            </div>
            <h2
              id="wedge-headline"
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
              Five disconnected systems.{' '}
              <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
                One stitched signal.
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
              Spend, leads, calls, and admissions reconciled to a single lead-level
              identity — so the answer to every question lives in one place, not five.
            </p>
          </div>
        </div>

        {/* Diagram */}
        <div
          ref={diagramRef}
          className={`clarion-reveal${diagramRevealed ? ' is-revealed' : ''}`}
          style={{
            position: 'relative',
            background: COLOR.surface,
            border: `1px solid ${COLOR.hairline}`,
            borderRadius: 24,
            padding: 'clamp(32px, 4vw, 56px)',
            minHeight: 480,
            overflow: 'hidden',
            boxShadow: 'var(--shadow-md)',
          }}
        >
          {/* Glow behind convergence point */}
          <div
            aria-hidden
            style={{
              position: 'absolute',
              left: '72%',
              top: '50%',
              transform: 'translate(-50%, -50%)',
              width: 320,
              height: 320,
              borderRadius: '50%',
              background: 'radial-gradient(circle, var(--accent) 0%, transparent 60%)',
              opacity: 0.20,
              filter: 'blur(60px)',
              pointerEvents: 'none',
            }}
          />

          <svg
            viewBox="0 0 1000 460"
            preserveAspectRatio="none"
            style={{
              position: 'absolute',
              inset: 'clamp(32px, 4vw, 56px)',
              width: 'calc(100% - clamp(64px, 8vw, 112px))',
              height: 'calc(100% - clamp(64px, 8vw, 112px))',
            }}
          >
            <defs>
              {sources.map((s, i) => (
                <linearGradient key={i} id={`cs-line-${i}`} x1="0%" y1="50%" x2="100%" y2="50%">
                  <stop offset="0%"   stopColor={s.color} stopOpacity="0.85" />
                  <stop offset="100%" stopColor="var(--accent)" stopOpacity="0.65" />
                </linearGradient>
              ))}
            </defs>
            {sources.map((s, i) => {
              const x1 = 60
              const y1 = (s.y / 100) * 460
              const x2 = 720
              const y2 = 230
              const cx = 380
              const cy = (y1 + y2) / 2
              const path = `M ${x1} ${y1} Q ${cx} ${cy} ${x2} ${y2}`
              return (
                <g key={s.label}>
                  <path
                    className="clarion-line"
                    d={path}
                    fill="none"
                    stroke={`url(#cs-line-${i})`}
                    strokeWidth="1.6"
                    strokeLinecap="round"
                    pathLength="100"
                    strokeDasharray="100"
                    style={{
                      animation: diagramRevealed
                        ? `clarion-line-draw 1400ms cubic-bezier(0.2, 0.8, 0.2, 1) ${200 + i * 90}ms both`
                        : 'none',
                    }}
                  />
                </g>
              )
            })}
          </svg>

          {/* Source labels (positioned absolutely on top of the SVG) */}
          <div
            style={{
              position: 'relative',
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'space-between',
              height: 400,
              width: '36%',
              maxWidth: 280,
              zIndex: 1,
            }}
          >
            {sources.map((s, i) => (
              <div
                key={s.label}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 12,
                  opacity: diagramRevealed ? 1 : 0,
                  transform: diagramRevealed ? 'translateX(0)' : 'translateX(-10px)',
                  transition: `opacity 500ms ease ${i * 80}ms, transform 500ms cubic-bezier(0.2, 0.8, 0.2, 1) ${i * 80}ms`,
                }}
              >
                <span
                  aria-hidden
                  style={{
                    width: 12,
                    height: 12,
                    borderRadius: '50%',
                    background: s.color,
                    boxShadow: `0 0 12px ${s.color}`,
                    flexShrink: 0,
                  }}
                />
                <div style={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}>
                  <span
                    style={{
                      fontFamily: FONT.mono,
                      fontSize: 11,
                      fontWeight: 700,
                      letterSpacing: '0.20em',
                      textTransform: 'uppercase',
                      color: COLOR.ink,
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {s.label}
                  </span>
                  <span
                    style={{
                      fontFamily: FONT.mono,
                      fontSize: 10,
                      fontWeight: 500,
                      letterSpacing: '0.14em',
                      color: COLOR.inkMute,
                    }}
                  >
                    {s.sub}
                  </span>
                </div>
              </div>
            ))}
          </div>

          {/* Convergence point (right side) */}
          <div
            style={{
              position: 'absolute',
              right: 'clamp(56px, 8vw, 120px)',
              top: '50%',
              transform: 'translateY(-50%)',
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              gap: 18,
              zIndex: 1,
            }}
          >
            <div style={{ position: 'relative', width: 64, height: 64 }}>
              {/* Outer pulse */}
              <span
                aria-hidden
                className="clarion-signal"
                style={{
                  position: 'absolute',
                  inset: 0,
                  borderRadius: '50%',
                  background: 'var(--accent)',
                  animation: diagramRevealed
                    ? 'clarion-signal-pulse 2.2s ease-out infinite'
                    : 'none',
                }}
              />
              <span
                aria-hidden
                style={{
                  position: 'absolute',
                  inset: 8,
                  borderRadius: '50%',
                  background: COLOR.surface,
                  border: `2px solid var(--accent)`,
                }}
              />
              <span
                aria-hidden
                className="clarion-node"
                style={{
                  position: 'absolute',
                  inset: 20,
                  borderRadius: '50%',
                  background: 'var(--accent)',
                  boxShadow: '0 0 14px var(--accent)',
                  animation: diagramRevealed
                    ? 'clarion-node-pulse 2.2s ease-in-out infinite'
                    : 'none',
                }}
              />
            </div>
            <div style={{ textAlign: 'center', maxWidth: 200 }}>
              <div
                style={{
                  fontFamily: FONT.mono,
                  fontSize: 10,
                  fontWeight: 700,
                  letterSpacing: '0.24em',
                  textTransform: 'uppercase',
                  color: 'var(--accent)',
                  marginBottom: 6,
                }}
              >
                One signal
              </div>
              <div
                style={{
                  fontFamily: FONT.display,
                  fontSize: 18,
                  fontWeight: 600,
                  letterSpacing: '-0.01em',
                  color: COLOR.ink,
                  lineHeight: 1.2,
                  marginBottom: 4,
                }}
              >
                Lead-level identity
              </div>
              <div
                style={{
                  fontFamily: FONT.mono,
                  fontSize: 10,
                  fontWeight: 500,
                  letterSpacing: '0.16em',
                  textTransform: 'uppercase',
                  color: COLOR.inkMute,
                }}
              >
                Reconciled · per-tenant
              </div>
            </div>
          </div>

          {/* Bottom legend */}
          <div
            style={{
              position: 'absolute',
              left: 'clamp(32px, 4vw, 56px)',
              right: 'clamp(32px, 4vw, 56px)',
              bottom: 'clamp(20px, 2.4vw, 32px)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 16,
              flexWrap: 'wrap',
              zIndex: 1,
            }}
          >
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
              <span
                style={{
                  fontFamily: FONT.mono,
                  fontSize: 10,
                  fontWeight: 700,
                  letterSpacing: '0.22em',
                  textTransform: 'uppercase',
                  color: COLOR.inkMute,
                }}
              >
                Reconciled overnight, every night
              </span>
            </span>
            <span
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 8,
                padding: '8px 14px',
                background: 'var(--accent-soft)',
                border: `1px solid var(--accent-line)`,
                borderRadius: 999,
                fontFamily: FONT.mono,
                fontSize: 10,
                fontWeight: 700,
                letterSpacing: '0.20em',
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
              Live · per-tenant pipeline
            </span>
          </div>
        </div>
      </div>
    </section>
  )
}

export default ConnectedSystems
