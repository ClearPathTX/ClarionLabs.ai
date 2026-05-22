import { useNavigate } from 'react-router-dom'
import { ArrowUpRight, AlertCircle, TrendingUp } from 'lucide-react'
import { FONT, useAuthPalette } from '../../../lib/clarion-tokens'
import { useReveal } from '../useReveal'

/* ============================================================
 * PulseTeaser — overnight-read snapshot.
 * ------------------------------------------------------------
 * Two stacked cards side-by-side: one critical insight (Spend
 * collapsed 57%) and one P1 action (Reactivate the paused
 * campaign). The whole thing sits inside a panel with a thin
 * gradient top bar and a "delivered 04:12 local" timestamp,
 * so it reads as an artifact, not a hypothetical.
 *
 * Sentiment colors are real CSS — critical tones in rose,
 * positive tones in teal — matching the in-product palette.
 * ============================================================ */

export function PulseTeaser() {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()
  const [ref, revealed] = useReveal<HTMLDivElement>()

  return (
    <section
      id="pulse"
      aria-labelledby="pulse-headline"
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(72px, 9vw, 128px) clamp(20px, 4vw, 56px)',
        background: COLOR.surface2,
        borderTop: `1px solid ${COLOR.hairline}`,
        borderBottom: `1px solid ${COLOR.hairline}`,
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
          06 /<br />Pulse
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 28, maxWidth: 980 }}>
          <h2
            id="pulse-headline"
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
            The standup,{' '}
            <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
              written overnight.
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
            What changed in the last 24 hours, paired with the recommended
            action. Four to six insights, two minutes to read, one tap to ask
            Clarion why.
          </p>

          <button
            type="button"
            onClick={() => navigate('/product/pulse')}
            aria-label="See a sample Pulse read"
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
            className="clarion-teaser-window"
          >
            {/* Top accent bar — teal gradient */}
            <div
              aria-hidden
              style={{
                height: 2,
                background:
                  'linear-gradient(90deg, transparent 0%, var(--accent) 20%, var(--accent) 80%, transparent 100%)',
              }}
            />

            {/* Header strip */}
            <div
              style={{
                padding: '14px clamp(18px, 2vw, 28px)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 14,
                flexWrap: 'wrap',
                borderBottom: `1px solid ${COLOR.hairline}`,
              }}
            >
              <div style={{ display: 'inline-flex', alignItems: 'center', gap: 10 }}>
                <span
                  aria-hidden
                  style={{
                    position: 'relative',
                    width: 10,
                    height: 10,
                  }}
                >
                  <span
                    style={{
                      position: 'absolute',
                      inset: 0,
                      borderRadius: '50%',
                      background: 'var(--accent)',
                      opacity: 0.5,
                      animation: 'clarion-pulse-ring 2.2s ease-out infinite',
                    }}
                  />
                  <span
                    style={{
                      position: 'absolute',
                      inset: 2,
                      borderRadius: '50%',
                      background: 'var(--accent)',
                      boxShadow: '0 0 10px var(--accent)',
                    }}
                  />
                </span>
                <span
                  style={{
                    fontFamily: FONT.mono,
                    fontSize: 10.5,
                    fontWeight: 700,
                    letterSpacing: '0.22em',
                    textTransform: 'uppercase',
                    color: 'var(--accent)',
                  }}
                >
                  Pulse · Overnight Read
                </span>
              </div>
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
                Delivered 04:12 · 7 Insights · 6 Actions
              </span>
            </div>

            {/* Two-card grid */}
            <div
              className="clarion-teaser-grid-2"
              style={{
                display: 'grid',
                gridTemplateColumns: '1fr 1fr',
                gap: 1,
                background: COLOR.hairline,
              }}
            >
              {/* Critical insight card */}
              <div
                style={{
                  padding: 'clamp(18px, 2vw, 28px)',
                  background: COLOR.surface,
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 12,
                  position: 'relative',
                }}
              >
                <span
                  aria-hidden
                  style={{
                    position: 'absolute',
                    left: 0,
                    top: 'clamp(18px, 2vw, 28px)',
                    bottom: 'clamp(18px, 2vw, 28px)',
                    width: 3,
                    borderRadius: '0 2px 2px 0',
                    background: 'var(--accent-2)',
                  }}
                />
                <div style={{ paddingLeft: 14, display: 'flex', flexDirection: 'column', gap: 10 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <Pill tone="critical" icon={<AlertCircle size={11} />}>
                      Critical · Google
                    </Pill>
                    <span
                      style={{
                        fontFamily: FONT.mono,
                        fontSize: 9.5,
                        fontWeight: 600,
                        letterSpacing: '0.16em',
                        color: COLOR.inkMute,
                      }}
                    >
                      30D
                    </span>
                  </div>
                  <p
                    style={{
                      margin: 0,
                      fontFamily: FONT.body,
                      fontSize: 15,
                      fontWeight: 600,
                      lineHeight: 1.4,
                      color: COLOR.ink,
                      letterSpacing: '-0.005em',
                    }}
                  >
                    Spend collapsed{' '}
                    <span style={{ color: 'var(--accent-2)', fontWeight: 700 }}>57%</span> — one
                    active campaign carrying all load.
                  </p>
                  <p
                    style={{
                      margin: 0,
                      fontFamily: FONT.body,
                      fontSize: 13,
                      lineHeight: 1.5,
                      color: COLOR.inkSoft,
                    }}
                  >
                    Total spend fell from $291K to $124K. Any disruption leaves no pipeline coverage.
                  </p>

                  {/* Mini delta strip */}
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'baseline',
                      gap: 14,
                      paddingTop: 4,
                      borderTop: `1px solid ${COLOR.hairline}`,
                      marginTop: 4,
                    }}
                  >
                    <DeltaStat label="Spend" value="$124K" tone="critical" />
                    <DeltaStat label="vs. prior" value="−57%" tone="critical" arrow="down" />
                  </div>
                </div>
              </div>

              {/* Action card */}
              <div
                style={{
                  padding: 'clamp(18px, 2vw, 28px)',
                  background: COLOR.surface,
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 12,
                  position: 'relative',
                }}
              >
                <span
                  aria-hidden
                  style={{
                    position: 'absolute',
                    left: 0,
                    top: 'clamp(18px, 2vw, 28px)',
                    bottom: 'clamp(18px, 2vw, 28px)',
                    width: 3,
                    borderRadius: '0 2px 2px 0',
                    background: 'var(--accent)',
                  }}
                />
                <div style={{ paddingLeft: 14, display: 'flex', flexDirection: 'column', gap: 10 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <Pill tone="action" icon={<TrendingUp size={11} />}>
                      P1 · This week
                    </Pill>
                    <span
                      style={{
                        fontFamily: FONT.mono,
                        fontSize: 9.5,
                        fontWeight: 600,
                        letterSpacing: '0.16em',
                        color: COLOR.inkMute,
                      }}
                    >
                      OWNER · MKTG
                    </span>
                  </div>
                  <p
                    style={{
                      margin: 0,
                      fontFamily: FONT.body,
                      fontSize: 15,
                      fontWeight: 600,
                      lineHeight: 1.4,
                      color: COLOR.ink,
                      letterSpacing: '-0.005em',
                    }}
                  >
                    Reactivate the paused 12-Step campaign before Friday.
                  </p>
                  <p
                    style={{
                      margin: 0,
                      fontFamily: FONT.body,
                      fontSize: 13,
                      lineHeight: 1.5,
                      color: COLOR.inkSoft,
                    }}
                  >
                    Restores redundancy and prevents pipeline collapse if the active campaign trips.
                  </p>

                  {/* Ask Clarion chip */}
                  <div
                    style={{
                      paddingTop: 4,
                      borderTop: `1px solid ${COLOR.hairline}`,
                      marginTop: 4,
                      display: 'flex',
                      alignItems: 'center',
                      gap: 10,
                    }}
                  >
                    <span
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 6,
                        fontFamily: FONT.mono,
                        fontSize: 9.5,
                        fontWeight: 700,
                        letterSpacing: '0.18em',
                        textTransform: 'uppercase',
                        color: 'var(--accent)',
                        padding: '3px 8px',
                        borderRadius: 4,
                        border: '1px solid color-mix(in oklab, var(--accent) 36%, transparent)',
                        background: 'color-mix(in oklab, var(--accent) 8%, transparent)',
                      }}
                    >
                      Ask Clarion ⌘
                    </span>
                    <span
                      style={{
                        fontFamily: FONT.mono,
                        fontSize: 9.5,
                        fontWeight: 600,
                        letterSpacing: '0.16em',
                        color: COLOR.inkMute,
                      }}
                    >
                      EST. IMPACT · +$24K pipeline
                    </span>
                  </div>
                </div>
              </div>
            </div>

            {/* CTA strip */}
            <div
              style={{
                borderTop: `1px solid ${COLOR.hairline}`,
                padding: '12px clamp(18px, 2vw, 28px)',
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
                + 5 more insights · 5 more actions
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
                See a sample Pulse
                <ArrowUpRight size={14} />
              </span>
            </div>
          </button>
        </div>
      </div>
    </section>
  )
}

function Pill({
  tone,
  icon,
  children,
}: {
  tone: 'critical' | 'action'
  icon?: React.ReactNode
  children: React.ReactNode
}) {
  const isCritical = tone === 'critical'
  const color = isCritical ? 'var(--accent-2)' : 'var(--accent)'
  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 6,
        fontFamily: FONT.mono,
        fontSize: 9.5,
        fontWeight: 700,
        letterSpacing: '0.18em',
        textTransform: 'uppercase',
        color,
        padding: '3px 8px',
        borderRadius: 4,
        border: `1px solid color-mix(in oklab, ${color} 36%, transparent)`,
        background: `color-mix(in oklab, ${color} 10%, transparent)`,
      }}
    >
      {icon}
      {children}
    </span>
  )
}

function DeltaStat({
  label,
  value,
  tone,
  arrow,
}: {
  label: string
  value: string
  tone: 'critical' | 'positive'
  arrow?: 'down' | 'up'
}) {
  const { COLOR } = useAuthPalette()
  const color = tone === 'critical' ? 'var(--accent-2)' : 'var(--accent)'
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
      <span
        style={{
          fontFamily: FONT.mono,
          fontSize: 9,
          fontWeight: 700,
          letterSpacing: '0.18em',
          textTransform: 'uppercase',
          color: COLOR.inkMute,
        }}
      >
        {label}
      </span>
      <span
        style={{
          fontFamily: FONT.display,
          fontSize: 18,
          fontWeight: 700,
          letterSpacing: '-0.02em',
          color,
          lineHeight: 1,
          display: 'inline-flex',
          alignItems: 'baseline',
          gap: 4,
        }}
      >
        {arrow === 'down' && <span aria-hidden style={{ fontSize: 12 }}>▼</span>}
        {arrow === 'up' && <span aria-hidden style={{ fontSize: 12 }}>▲</span>}
        {value}
      </span>
    </div>
  )
}

export default PulseTeaser
