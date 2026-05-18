import { useNavigate } from 'react-router-dom'
import { ArrowUpRight } from 'lucide-react'
import { FONT, useAuthPalette } from '../../../lib/clarion-tokens'
import { useReveal } from '../useReveal'

/* ============================================================
 * AnalystTeaser — terminal-style landing preview.
 * ------------------------------------------------------------
 * A small, two-pane window: left = the user's typed question
 * with a blinking caret; right = a stylised "Clarion's Read"
 * answer with a streaming sentence, citation pills, and a single
 * tucked KPI tile. Hover over any part of the panel and the
 * whole thing becomes the CTA into /product/analyst.
 *
 * Pulled visually from AnalystSection.tsx but shrunken to a
 * single static frame — no animation loop, just a polished
 * snapshot of the most interesting moment.
 * ============================================================ */

const QUESTION = 'How did Meta vs Google perform last month?'
const CITATIONS = [
  { label: 'GOOGLE ADS', color: '#7ab2ff' },
  { label: 'META ADS', color: '#c4a8ff' },
  { label: 'SALESFORCE', color: '#34d39a' },
]

export function AnalystTeaser() {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()
  const [ref, revealed] = useReveal<HTMLDivElement>()

  return (
    <section
      id="analyst"
      aria-labelledby="analyst-headline"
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
        {/* Numbered kicker */}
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
          05 /<br />AI Analyst
        </div>

        {/* Right column: copy + visual */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 28, maxWidth: 980 }}>
          <h2
            id="analyst-headline"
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
            Ask the data anything.{' '}
            <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
              Get a cited answer.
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
            Claude reads your question, picks the right tools, and answers
            takeaway-first — with the source rows it pulled to back the claim.
          </p>

          {/* The interactive window */}
          <button
            type="button"
            onClick={() => navigate('/product/analyst')}
            aria-label="See how Clarion's AI Analyst thinks"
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
              transition: 'transform 240ms cubic-bezier(0.2, 0.8, 0.2, 1), border-color 240ms ease, box-shadow 240ms ease',
            }}
          >
            {/* Chrome */}
            <Chrome />

            {/* Two-pane body */}
            <div
              className="clarion-teaser-panes"
              style={{
                display: 'grid',
                gridTemplateColumns: '1fr 1.4fr',
                minHeight: 240,
              }}
            >
              {/* Left pane: question */}
              <div
                style={{
                  padding: 'clamp(18px, 2vw, 28px)',
                  borderRight: `1px solid ${COLOR.hairline}`,
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 14,
                  background:
                    'linear-gradient(180deg, color-mix(in oklab, var(--accent) 4%, transparent) 0%, transparent 80%)',
                }}
              >
                <Eyebrow label="Question · 09:42" tone="mute" />
                <p
                  style={{
                    margin: 0,
                    fontFamily: FONT.body,
                    fontSize: 17,
                    fontWeight: 500,
                    lineHeight: 1.45,
                    color: COLOR.ink,
                    letterSpacing: '-0.01em',
                  }}
                >
                  {QUESTION}
                  <span
                    aria-hidden
                    style={{
                      display: 'inline-block',
                      width: 7,
                      height: 16,
                      marginLeft: 3,
                      verticalAlign: '-3px',
                      background: 'var(--accent)',
                      animation: 'clarion-caret-blink 1s steps(1) infinite',
                    }}
                  />
                </p>

                {/* Tool chips that "lit up" */}
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 'auto', paddingTop: 12 }}>
                  {['fetch_google_ads', 'fetch_meta_ads', 'fetch_salesforce'].map((t) => (
                    <span
                      key={t}
                      style={{
                        fontFamily: FONT.mono,
                        fontSize: 9.5,
                        fontWeight: 600,
                        letterSpacing: '0.10em',
                        color: 'var(--accent)',
                        padding: '3px 8px',
                        borderRadius: 999,
                        border: '1px solid color-mix(in oklab, var(--accent) 38%, transparent)',
                        background: 'color-mix(in oklab, var(--accent) 8%, transparent)',
                      }}
                    >
                      {t}
                    </span>
                  ))}
                </div>
              </div>

              {/* Right pane: answer */}
              <div
                style={{
                  padding: 'clamp(18px, 2vw, 28px)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 12,
                }}
              >
                <Eyebrow label="Clarion's Read · Cited 3 sources" tone="accent" />

                <p
                  style={{
                    margin: 0,
                    fontFamily: FONT.body,
                    fontSize: 14.5,
                    lineHeight: 1.55,
                    color: COLOR.ink,
                    letterSpacing: '-0.003em',
                  }}
                >
                  Google delivered{' '}
                  <em
                    style={{
                      fontStyle: 'italic',
                      fontWeight: 600,
                      color: 'var(--accent)',
                    }}
                  >
                    2.3×
                  </em>{' '}
                  the qualified leads per dollar this month.{' '}
                  <strong style={{ fontWeight: 700, color: COLOR.ink }}>
                    Shift $32K from Meta prospecting to Google branded retargeting
                  </strong>{' '}
                  to protect the trend.
                </p>

                {/* Citation pills */}
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                  {CITATIONS.map((c) => (
                    <span
                      key={c.label}
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 5,
                        fontFamily: FONT.mono,
                        fontSize: 9,
                        fontWeight: 700,
                        letterSpacing: '0.18em',
                        padding: '3px 8px',
                        borderRadius: 4,
                        color: c.color,
                        background: `color-mix(in oklab, ${c.color} 10%, transparent)`,
                        border: `1px solid color-mix(in oklab, ${c.color} 32%, transparent)`,
                      }}
                    >
                      <span
                        aria-hidden
                        style={{ width: 4, height: 4, borderRadius: '50%', background: c.color }}
                      />
                      {c.label}
                    </span>
                  ))}
                </div>

                {/* Inline KPI tile */}
                <div
                  style={{
                    marginTop: 'auto',
                    paddingTop: 12,
                    display: 'grid',
                    gridTemplateColumns: '1fr 1fr',
                    gap: 10,
                  }}
                >
                  <KPIChip label="GOOGLE · CPL" val="−$28.70" delta="positive" />
                  <KPIChip label="ADMITS WK 4" val="11" delta="positive" />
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
                background:
                  'linear-gradient(90deg, transparent 0%, color-mix(in oklab, var(--accent) 5%, transparent) 100%)',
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
                Answered in 4.2s · ground truth · 12,847 rows scanned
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
                See how it thinks
                <ArrowUpRight size={14} />
              </span>
            </div>
          </button>
        </div>
      </div>
    </section>
  )
}

/* ─────────────── Helpers ─────────────── */
function Chrome() {
  const { COLOR } = useAuthPalette()
  return (
    <div
      style={{
        padding: '10px clamp(18px, 2vw, 28px)',
        borderBottom: `1px solid ${COLOR.hairline}`,
        display: 'flex',
        alignItems: 'center',
        gap: 14,
      }}
    >
      <div style={{ display: 'flex', gap: 6 }}>
        <Dot />
        <Dot />
        <Dot />
      </div>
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
        clarion · analyst · session 01
      </span>
      <span
        style={{
          marginLeft: 'auto',
          display: 'inline-flex',
          alignItems: 'center',
          gap: 6,
          fontFamily: FONT.mono,
          fontSize: 9.5,
          fontWeight: 700,
          letterSpacing: '0.20em',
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
            boxShadow: '0 0 10px var(--accent)',
          }}
        />
        LIVE
      </span>
    </div>
  )
}

function Dot() {
  const { COLOR } = useAuthPalette()
  return (
    <span
      aria-hidden
      style={{
        width: 9,
        height: 9,
        borderRadius: '50%',
        background: COLOR.divider,
      }}
    />
  )
}

function Eyebrow({ label, tone }: { label: string; tone: 'accent' | 'mute' }) {
  const { COLOR } = useAuthPalette()
  return (
    <span
      style={{
        fontFamily: FONT.mono,
        fontSize: 9.5,
        fontWeight: 700,
        letterSpacing: '0.22em',
        textTransform: 'uppercase',
        color: tone === 'accent' ? 'var(--accent)' : COLOR.inkMute,
      }}
    >
      {label}
    </span>
  )
}

function KPIChip({ label, val, delta }: { label: string; val: string; delta: 'positive' | 'neutral' }) {
  const { COLOR } = useAuthPalette()
  return (
    <div
      style={{
        position: 'relative',
        padding: '8px 10px',
        borderRadius: 8,
        border: `1px solid ${COLOR.hairline}`,
        background: 'color-mix(in oklab, var(--ink) 3%, transparent)',
        display: 'flex',
        flexDirection: 'column',
        gap: 2,
        overflow: 'hidden',
      }}
    >
      <span
        aria-hidden
        style={{
          position: 'absolute',
          top: 0,
          left: 0,
          right: 0,
          height: 2,
          background: delta === 'positive' ? 'var(--accent)' : COLOR.divider,
        }}
      />
      <span
        style={{
          fontFamily: FONT.mono,
          fontSize: 8.5,
          fontWeight: 700,
          letterSpacing: '0.18em',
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
          color: COLOR.ink,
          lineHeight: 1,
        }}
      >
        {val}
      </span>
    </div>
  )
}

export default AnalystTeaser
