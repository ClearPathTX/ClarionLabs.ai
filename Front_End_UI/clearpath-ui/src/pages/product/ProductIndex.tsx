import { useNavigate } from 'react-router-dom'
import { ArrowUpRight } from 'lucide-react'
import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { MarketingLayout } from '../../layouts/MarketingLayout'
import { ClosingCall } from '../../components/marketing/ClosingCall'
import { useReveal } from '../../components/marketing/useReveal'
import { useDemoLogin } from '../../hooks/useDemoLogin'
import { LoginSplash } from '../../components/auth/LoginSplash'

/* ============================================================
 * /product — the catalog spread.
 * ------------------------------------------------------------
 * An exhibition of Clarion's four product surfaces. Reads like
 * the centerfold of an annual report:
 *
 *   01  Hero spread        — issue line, oversized title, lede,
 *                            and the surface index strip
 *   02  Topology figure    — how the four surfaces relate to
 *                            the stitched dataset (small SVG)
 *   03  Analyst panel      — hero card, full-width, mini mock
 *   04  Three small panels — Pulse / SynthReport / Connected
 *                            Systems, each with its own glyph
 *   05  Closing CTA
 *
 * Every surface card carries its own visual identity — a
 * miniature instrument that echoes its landing-page teaser
 * without recreating it.
 * ============================================================ */

export const ProductIndex = () => {
  return (
    <MarketingLayout>
      <PageHero />
      <Topology />
      <Spread />
      <DeepClosing />
    </MarketingLayout>
  )
}

/* ============================================================
 * 01 — Page hero
 * ============================================================ */
function PageHero() {
  const { COLOR } = useAuthPalette()
  const [ref, revealed] = useReveal<HTMLDivElement>()

  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(120px, 14vw, 200px) clamp(20px, 4vw, 56px) clamp(40px, 5vw, 72px)',
        overflow: 'hidden',
      }}
    >
      <div className="clarion-aurora" aria-hidden style={{ opacity: 0.55 }} />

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

        <div style={{ display: 'flex', flexDirection: 'column', gap: 'clamp(24px, 3vw, 40px)', maxWidth: 1000 }}>
          {/* Issue line */}
          <div style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap' }}>
            <span
              aria-hidden
              style={{
                width: 'clamp(28px, 3vw, 44px)',
                height: 1,
                background: COLOR.ink,
                opacity: 0.45,
              }}
            />
            <span
              style={{
                fontFamily: FONT.mono,
                fontSize: 10.5,
                fontWeight: 700,
                letterSpacing: '0.26em',
                textTransform: 'uppercase',
                color: 'var(--accent)',
              }}
            >
              The Surface Catalog
            </span>
            <span aria-hidden style={{ opacity: 0.45, color: COLOR.inkMute }}>·</span>
            <span
              style={{
                fontFamily: FONT.mono,
                fontSize: 10.5,
                fontWeight: 700,
                letterSpacing: '0.26em',
                textTransform: 'uppercase',
                color: COLOR.inkMute,
              }}
            >
              Volume 01 · 2025
            </span>
          </div>

          {/* Title */}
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
            Four instruments.{' '}
            <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
              One dataset.
            </em>
          </h1>

          {/* Lede */}
          <p
            style={{
              margin: 0,
              fontFamily: FONT.body,
              fontSize: 'clamp(16px, 1.4vw, 20px)',
              fontWeight: 400,
              lineHeight: 1.5,
              color: COLOR.inkSoft,
              maxWidth: '60ch',
              letterSpacing: '-0.005em',
            }}
          >
            Every Clarion surface reads from the same stitched dataset.
            The Analyst answers questions. Pulse reads overnight.
            SynthReport publishes monthly. Connected Systems keeps the source.
            Pick the instrument; the data is shared.
          </p>

          {/* Index strip — the table of contents */}
          <IndexStrip />
        </div>
      </div>
    </section>
  )
}

/* Index strip — small mono ToC across the four surfaces */
function IndexStrip() {
  const { COLOR } = useAuthPalette()
  const items = [
    { id: '01', name: 'AI Analyst',        page: 'p.04', to: '#analyst' },
    { id: '02', name: 'Pulse',             page: 'p.05', to: '#pulse' },
    { id: '03', name: 'SynthReport',       page: 'p.06', to: '#synth-report' },
    { id: '04', name: 'Connected Systems', page: 'p.07', to: '#connected-systems' },
  ]
  return (
    <div
      style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
        gap: 0,
        marginTop: 8,
        borderTop: `1px solid ${COLOR.hairline}`,
        borderBottom: `1px solid ${COLOR.hairline}`,
      }}
    >
      {items.map((it, i) => (
        <a
          key={it.id}
          href={it.to}
          style={{
            padding: '14px 16px 12px',
            borderLeft: i === 0 ? 'none' : `1px solid ${COLOR.hairline}`,
            display: 'flex',
            flexDirection: 'column',
            gap: 4,
            textDecoration: 'none',
            transition: 'background 200ms ease',
          }}
          onMouseEnter={(e) => {
            ;(e.currentTarget as HTMLAnchorElement).style.background =
              'color-mix(in oklab, var(--accent) 5%, transparent)'
          }}
          onMouseLeave={(e) => {
            ;(e.currentTarget as HTMLAnchorElement).style.background = 'transparent'
          }}
        >
          <span
            style={{
              fontFamily: FONT.mono,
              fontSize: 10,
              fontWeight: 700,
              letterSpacing: '0.22em',
              color: 'var(--accent)',
            }}
          >
            {it.id}
          </span>
          <span
            style={{
              fontFamily: FONT.sans,
              fontSize: 14,
              fontWeight: 600,
              color: COLOR.ink,
              letterSpacing: '-0.005em',
            }}
          >
            {it.name}
          </span>
          <span
            style={{
              fontFamily: FONT.mono,
              fontSize: 9.5,
              fontWeight: 600,
              letterSpacing: '0.18em',
              color: COLOR.inkMute,
              textTransform: 'uppercase',
            }}
          >
            {it.page}
          </span>
        </a>
      ))}
    </div>
  )
}

/* ============================================================
 * 02 — Topology figure
 * ------------------------------------------------------------
 * A compact SVG showing the four surfaces orbiting the stitched
 * dataset core. Echoes the ConnectedSystemsTeaser language at
 * smaller scale.
 * ============================================================ */
function Topology() {
  const { COLOR } = useAuthPalette()
  const [ref, revealed] = useReveal<HTMLDivElement>()

  const W = 880
  const H = 220
  const cx = W / 2
  const cy = H / 2

  const nodes = [
    { id: 'analyst', label: 'Analyst',     angle: 200, color: '#7ab2ff' },
    { id: 'pulse',   label: 'Pulse',       angle: 240, color: 'var(--accent-2)' },
    { id: 'synth',   label: 'SynthReport', angle: 300, color: '#a855f7' },
    { id: 'cs',      label: 'Connected',   angle: 340, color: '#22d3a3' },
  ].map((n) => {
    const rad = (n.angle * Math.PI) / 180
    const r = 140
    return { ...n, x: cx + Math.cos(rad) * r, y: cy + Math.sin(rad) * r * 0.7 }
  })

  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(40px, 5vw, 80px) clamp(20px, 4vw, 56px) clamp(24px, 3vw, 48px)',
      }}
    >
      <div
        ref={ref}
        className={`clarion-reveal${revealed ? ' is-revealed' : ''}`}
        style={{
          maxWidth: 1280,
          margin: '0 auto',
        }}
      >
        {/* Caption strip */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 14,
            paddingBottom: 16,
            borderBottom: `1px solid ${COLOR.hairline}`,
          }}
        >
          <span
            style={{
              fontFamily: FONT.mono,
              fontSize: 10,
              fontWeight: 700,
              letterSpacing: '0.26em',
              textTransform: 'uppercase',
              color: COLOR.inkMute,
            }}
          >
            Figure 01 · Topology
          </span>
          <span aria-hidden style={{ flex: 1, height: 1, background: COLOR.hairline }} />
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
            One stitched core · Four reading surfaces
          </span>
        </div>

        {/* SVG figure */}
        <div
          style={{
            paddingTop: 24,
            paddingBottom: 8,
            display: 'flex',
            justifyContent: 'center',
          }}
        >
          <svg
            viewBox={`0 0 ${W} ${H}`}
            style={{ width: '100%', maxWidth: 880, height: 'auto', display: 'block' }}
            aria-hidden
          >
            <defs>
              {nodes.map((n) => (
                <linearGradient key={n.id} id={`pi-topo-${n.id}`} x1="0" x2="1">
                  <stop offset="0%" stopColor="var(--accent)" stopOpacity="0.7" />
                  <stop offset="100%" stopColor={n.color} stopOpacity="0.85" />
                </linearGradient>
              ))}
            </defs>

            {/* Curves from core to each surface */}
            {nodes.map((n, i) => (
              <path
                key={n.id}
                d={`M ${cx} ${cy} Q ${(cx + n.x) / 2} ${cy} ${n.x} ${n.y}`}
                fill="none"
                stroke={`url(#pi-topo-${n.id})`}
                strokeWidth="1.4"
                strokeLinecap="round"
                pathLength="100"
                strokeDasharray="100"
                style={{
                  animation: revealed
                    ? `clarion-line-draw 1200ms cubic-bezier(0.2,0.8,0.2,1) ${200 + i * 110}ms both`
                    : 'none',
                }}
              />
            ))}

            {/* Surface end-nodes */}
            {nodes.map((n, i) => (
              <g
                key={`node-${n.id}`}
                style={{
                  opacity: revealed ? 1 : 0,
                  transition: `opacity 400ms ease ${500 + i * 110}ms`,
                }}
              >
                <circle cx={n.x} cy={n.y} r="6" fill={n.color}
                  style={{ filter: `drop-shadow(0 0 8px ${n.color})` }}
                />
                <text
                  x={n.x}
                  y={n.y + 22}
                  textAnchor="middle"
                  style={{
                    fontFamily: FONT.mono,
                    fontSize: 10,
                    fontWeight: 700,
                    letterSpacing: '0.22em',
                    fill: COLOR.ink,
                    textTransform: 'uppercase',
                  }}
                >
                  {n.label}
                </text>
              </g>
            ))}

            {/* Core "stitched dataset" */}
            <g>
              <circle cx={cx} cy={cy} r="34" fill="none" stroke={COLOR.divider} strokeDasharray="2 4" />
              <circle cx={cx} cy={cy} r="20" fill={COLOR.surface} stroke="var(--accent)" strokeWidth="1.4" />
              <circle cx={cx} cy={cy} r="7" fill="var(--accent)"
                style={{ filter: 'drop-shadow(0 0 8px var(--accent))' }}
              />
              <text
                x={cx}
                y={cy + 56}
                textAnchor="middle"
                style={{
                  fontFamily: FONT.mono,
                  fontSize: 10,
                  fontWeight: 700,
                  letterSpacing: '0.24em',
                  fill: 'var(--accent)',
                  textTransform: 'uppercase',
                }}
              >
                Stitched Dataset
              </text>
              <text
                x={cx}
                y={cy + 74}
                textAnchor="middle"
                style={{
                  fontFamily: FONT.mono,
                  fontSize: 9,
                  fontWeight: 600,
                  letterSpacing: '0.20em',
                  fill: COLOR.inkMute,
                  textTransform: 'uppercase',
                }}
              >
                Lead-level · Per facility
              </text>
            </g>

            {/* Upstream tick marks on the left edge — 5 sources feeding in */}
            {[0.18, 0.32, 0.46, 0.60, 0.74].map((p, i) => (
              <g key={i} style={{ opacity: revealed ? 1 : 0, transition: `opacity 400ms ease ${i * 60}ms` }}>
                <line x1={20} y1={H * p} x2={cx - 28} y2={cy}
                  stroke={COLOR.hairline} strokeWidth="1" strokeDasharray="1 4" />
                <circle cx={20} cy={H * p} r="2.5" fill={COLOR.inkMute} />
              </g>
            ))}
            <text
              x={12}
              y={H - 8}
              style={{
                fontFamily: FONT.mono,
                fontSize: 9,
                fontWeight: 700,
                letterSpacing: '0.22em',
                fill: COLOR.inkMute,
                textTransform: 'uppercase',
              }}
            >
              ↑ 5 sources
            </text>
          </svg>
        </div>
      </div>
    </section>
  )
}

/* ============================================================
 * 03–04 — The spread: one hero card + three small instruments
 * ============================================================ */
function Spread() {
  const { COLOR } = useAuthPalette()

  return (
    <section
      style={{
        position: 'relative',
        width: '100%',
        padding: 'clamp(48px, 7vw, 120px) clamp(20px, 4vw, 56px) clamp(96px, 12vw, 160px)',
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
          gap: 'clamp(20px, 2.4vw, 32px)',
        }}
      >
        <AnalystHeroCard />
        <div
          className="clarion-spread-grid"
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(3, 1fr)',
            gap: 'clamp(20px, 2.4vw, 32px)',
          }}
        >
          <PulseCard />
          <SynthCard />
          <ConnectedCard />
        </div>
      </div>

      <style>{`
        @media (max-width: 960px) {
          .clarion-spread-grid {
            grid-template-columns: 1fr !important;
          }
          .clarion-analyst-hero-grid {
            grid-template-columns: 1fr !important;
          }
        }
      `}</style>
    </section>
  )
}

/* ─────────────── Hero: AI Analyst (full width) ─────────────── */
function AnalystHeroCard() {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()
  const [ref, revealed] = useReveal<HTMLButtonElement>()

  return (
    <button
      ref={ref}
      type="button"
      onClick={() => navigate('/product/analyst')}
      id="analyst"
      aria-label="See how the AI Analyst thinks"
      className={`clarion-teaser-window clarion-reveal${revealed ? ' is-revealed' : ''}`}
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
        transition:
          'transform 240ms cubic-bezier(0.2, 0.8, 0.2, 1), border-color 240ms ease, box-shadow 240ms ease',
      }}
    >
      {/* Card chrome strip */}
      <div
        style={{
          padding: '12px clamp(18px, 2vw, 28px)',
          borderBottom: `1px solid ${COLOR.hairline}`,
          display: 'flex',
          alignItems: 'center',
          gap: 14,
          flexWrap: 'wrap',
        }}
      >
        <span
          style={{
            fontFamily: FONT.mono,
            fontSize: 10,
            fontWeight: 700,
            letterSpacing: '0.24em',
            color: 'var(--accent)',
            textTransform: 'uppercase',
          }}
        >
          01 · Hero instrument
        </span>
        <span aria-hidden style={{ width: 18, height: 1, background: COLOR.hairline }} />
        <span
          style={{
            fontFamily: FONT.mono,
            fontSize: 10,
            fontWeight: 700,
            letterSpacing: '0.20em',
            color: COLOR.inkMute,
            textTransform: 'uppercase',
          }}
        >
          AI Analyst · the one most operators try first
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

      {/* Two-column body */}
      <div
        className="clarion-analyst-hero-grid"
        style={{
          display: 'grid',
          gridTemplateColumns: '1.05fr 1fr',
          minHeight: 280,
        }}
      >
        {/* Left: copy */}
        <div
          style={{
            padding: 'clamp(28px, 3.4vw, 48px)',
            display: 'flex',
            flexDirection: 'column',
            gap: 18,
            borderRight: `1px solid ${COLOR.hairline}`,
          }}
        >
          <span
            style={{
              fontFamily: FONT.mono,
              fontSize: 10,
              fontWeight: 700,
              letterSpacing: '0.24em',
              color: COLOR.inkMute,
              textTransform: 'uppercase',
            }}
          >
            Surface 01
          </span>
          <h2
            style={{
              margin: 0,
              fontFamily: FONT.display,
              fontSize: 'clamp(32px, 3.6vw, 52px)',
              fontWeight: 700,
              letterSpacing: '-0.025em',
              lineHeight: 1.06,
              color: COLOR.ink,
            }}
          >
            AI Analyst.{' '}
            <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
              Cited, not credulous.
            </em>
          </h2>
          <p
            style={{
              margin: 0,
              fontFamily: FONT.body,
              fontSize: 15.5,
              lineHeight: 1.55,
              color: COLOR.inkSoft,
              letterSpacing: '-0.005em',
              maxWidth: '46ch',
            }}
          >
            A tool-using agent that reads your account, picks the right sources,
            runs the queries, and answers takeaway-first — with the rows it
            pulled to back the claim.
          </p>

          {/* Stat strip */}
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(3, 1fr)',
              gap: 0,
              marginTop: 'auto',
              paddingTop: 16,
              borderTop: `1px solid ${COLOR.hairline}`,
            }}
          >
            <MiniStat val="6" label="Live sources" />
            <MiniStat val="<5s" label="Median answer" divider />
            <MiniStat val="100%" label="Cited" divider />
          </div>
        </div>

        {/* Right: micro-mock — a single answer block */}
        <div
          style={{
            position: 'relative',
            padding: 'clamp(28px, 3.4vw, 48px)',
            display: 'flex',
            flexDirection: 'column',
            gap: 14,
            background:
              'linear-gradient(140deg, color-mix(in oklab, var(--accent) 5%, transparent) 0%, transparent 60%)',
          }}
        >
          {/* Question line */}
          <span
            style={{
              fontFamily: FONT.mono,
              fontSize: 9.5,
              fontWeight: 700,
              letterSpacing: '0.22em',
              color: COLOR.inkMute,
              textTransform: 'uppercase',
            }}
          >
            Q · 09:42
          </span>
          <p
            style={{
              margin: 0,
              fontFamily: FONT.body,
              fontSize: 15,
              fontWeight: 500,
              color: COLOR.ink,
              letterSpacing: '-0.005em',
            }}
          >
            How did Meta vs Google perform last month?
          </p>

          {/* Answer block */}
          <div
            style={{
              padding: 'clamp(14px, 1.6vw, 18px)',
              background: COLOR.surface2,
              border: `1px solid ${COLOR.hairline}`,
              borderRadius: 12,
              position: 'relative',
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
                background:
                  'linear-gradient(90deg, transparent 0%, var(--accent) 30%, var(--accent) 70%, transparent 100%)',
              }}
            />
            <span
              style={{
                display: 'inline-block',
                marginBottom: 8,
                fontFamily: FONT.mono,
                fontSize: 9.5,
                fontWeight: 700,
                letterSpacing: '0.22em',
                color: 'var(--accent)',
                textTransform: 'uppercase',
              }}
            >
              Clarion's Read · 3 cited
            </span>
            <p
              style={{
                margin: 0,
                fontFamily: FONT.body,
                fontSize: 14,
                lineHeight: 1.55,
                color: COLOR.ink,
              }}
            >
              Google delivered{' '}
              <em style={{ fontStyle: 'italic', fontWeight: 600, color: 'var(--accent)' }}>2.3×</em>{' '}
              the qualified leads per dollar.{' '}
              <strong style={{ fontWeight: 700, color: COLOR.ink }}>
                Shift $32K from Meta prospecting to Google branded retargeting.
              </strong>
            </p>
            <div style={{ display: 'flex', gap: 6, marginTop: 10, flexWrap: 'wrap' }}>
              {[
                { l: 'GOOGLE ADS', c: '#7ab2ff' },
                { l: 'META ADS', c: '#c4a8ff' },
                { l: 'SALESFORCE', c: '#34d39a' },
              ].map((c) => (
                <span
                  key={c.l}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 4,
                    fontFamily: FONT.mono,
                    fontSize: 8.5,
                    fontWeight: 700,
                    letterSpacing: '0.18em',
                    padding: '3px 7px',
                    borderRadius: 4,
                    color: c.c,
                    background: `color-mix(in oklab, ${c.c} 10%, transparent)`,
                    border: `1px solid color-mix(in oklab, ${c.c} 32%, transparent)`,
                  }}
                >
                  <span aria-hidden style={{ width: 3, height: 3, borderRadius: '50%', background: c.c }} />
                  {c.l}
                </span>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Footer CTA strip */}
      <div
        style={{
          borderTop: `1px solid ${COLOR.hairline}`,
          padding: '12px clamp(18px, 2vw, 28px)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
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
          Tool-using · cross-platform · grounded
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
          Inside the Analyst
          <ArrowUpRight size={14} />
        </span>
      </div>
    </button>
  )
}

/* ─────────────── Small card: Pulse (heartbeat glyph) ─────────────── */
function PulseCard() {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()
  const [ref, revealed] = useReveal<HTMLButtonElement>()

  return (
    <button
      ref={ref}
      type="button"
      onClick={() => navigate('/product/pulse')}
      id="pulse"
      aria-label="See a sample Pulse"
      className={`clarion-teaser-window clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        all: 'unset',
        cursor: 'pointer',
        display: 'flex',
        flexDirection: 'column',
        position: 'relative',
        borderRadius: 18,
        border: `1px solid ${COLOR.divider}`,
        background: COLOR.surface,
        overflow: 'hidden',
        boxShadow: 'var(--shadow-sm)',
        minHeight: 320,
        transition: 'transform 240ms cubic-bezier(0.2,0.8,0.2,1), border-color 240ms ease, box-shadow 240ms ease',
      }}
    >
      {/* Top accent bar */}
      <div
        aria-hidden
        style={{
          height: 2,
          background:
            'linear-gradient(90deg, transparent 0%, var(--accent-2) 30%, var(--accent) 70%, transparent 100%)',
        }}
      />

      <div style={{ padding: 'clamp(20px, 2.4vw, 28px)', display: 'flex', flexDirection: 'column', gap: 14, flex: 1 }}>
        <NumKicker num="02" label="Pulse" />
        <h3
          style={{
            margin: 0,
            fontFamily: FONT.display,
            fontSize: 'clamp(22px, 2.2vw, 28px)',
            fontWeight: 700,
            letterSpacing: '-0.02em',
            lineHeight: 1.1,
            color: COLOR.ink,
          }}
        >
          The standup,{' '}
          <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
            written overnight.
          </em>
        </h3>

        {/* Heartbeat glyph */}
        <Heartbeat />

        {/* Critical insight teaser */}
        <div
          style={{
            position: 'relative',
            padding: '10px 12px 10px 18px',
            background: 'color-mix(in oklab, var(--accent-2) 5%, transparent)',
            border: `1px solid color-mix(in oklab, var(--accent-2) 24%, transparent)`,
            borderRadius: 8,
          }}
        >
          <span
            aria-hidden
            style={{
              position: 'absolute',
              left: 0,
              top: 6,
              bottom: 6,
              width: 3,
              background: 'var(--accent-2)',
              borderRadius: '0 2px 2px 0',
            }}
          />
          <span
            style={{
              fontFamily: FONT.mono,
              fontSize: 9,
              fontWeight: 700,
              letterSpacing: '0.20em',
              textTransform: 'uppercase',
              color: 'var(--accent-2)',
            }}
          >
            Critical · Google
          </span>
          <p style={{ margin: '4px 0 0', fontFamily: FONT.body, fontSize: 13, lineHeight: 1.45, color: COLOR.ink, fontWeight: 600 }}>
            Spend collapsed <span style={{ color: 'var(--accent-2)' }}>57%</span> — one campaign carrying all load.
          </p>
        </div>
      </div>

      <CardFooter telemetry="7 insights · 6 actions · 04:12 local" cta="Inside Pulse" />
    </button>
  )
}

/* Tiny heartbeat-style trend trace for the Pulse card */
function Heartbeat() {
  const { COLOR } = useAuthPalette()
  return (
    <svg
      viewBox="0 0 240 50"
      style={{ width: '100%', height: 50, display: 'block' }}
      aria-hidden
    >
      <defs>
        <linearGradient id="pi-pulse-grad" x1="0" x2="1">
          <stop offset="0%" stopColor="var(--accent)" stopOpacity="0" />
          <stop offset="25%" stopColor="var(--accent)" stopOpacity="0.8" />
          <stop offset="60%" stopColor="var(--accent-2)" stopOpacity="0.9" />
          <stop offset="100%" stopColor="var(--accent)" stopOpacity="0" />
        </linearGradient>
      </defs>
      {[0.5].map((p) => (
        <line key={p} x1={0} y1={50 * p} x2={240} y2={50 * p}
          stroke={COLOR.hairline} strokeDasharray="2 4"
        />
      ))}
      <path
        d="M 0 25 L 40 25 L 50 25 L 60 12 L 70 38 L 80 8 L 90 42 L 100 25 L 140 25 L 150 25 L 160 18 L 170 32 L 180 25 L 240 25"
        fill="none"
        stroke="url(#pi-pulse-grad)"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      {/* Live dot at the end */}
      <circle cx="232" cy="25" r="3.5" fill="var(--accent)"
        style={{ filter: 'drop-shadow(0 0 6px var(--accent))' }}
      />
    </svg>
  )
}

/* ─────────────── Small card: SynthReport (page-fragment glyph) ─────────────── */
function SynthCard() {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()
  const [ref, revealed] = useReveal<HTMLButtonElement>()

  return (
    <button
      ref={ref}
      type="button"
      onClick={() => navigate('/product/synth-report')}
      id="synth-report"
      aria-label="See what's in every SynthReport"
      className={`clarion-teaser-window clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        all: 'unset',
        cursor: 'pointer',
        display: 'flex',
        flexDirection: 'column',
        position: 'relative',
        borderRadius: 18,
        border: `1px solid ${COLOR.divider}`,
        background: COLOR.surface,
        overflow: 'hidden',
        boxShadow: 'var(--shadow-sm)',
        minHeight: 320,
        transition: 'transform 240ms cubic-bezier(0.2,0.8,0.2,1), border-color 240ms ease, box-shadow 240ms ease',
      }}
    >
      <div
        aria-hidden
        style={{
          height: 2,
          background:
            'linear-gradient(90deg, transparent 0%, #4285f4 25%, #a855f7 75%, transparent 100%)',
        }}
      />

      <div style={{ padding: 'clamp(20px, 2.4vw, 28px)', display: 'flex', flexDirection: 'column', gap: 14, flex: 1 }}>
        <NumKicker num="03" label="SynthReport" />
        <h3
          style={{
            margin: 0,
            fontFamily: FONT.display,
            fontSize: 'clamp(22px, 2.2vw, 28px)',
            fontWeight: 700,
            letterSpacing: '-0.02em',
            lineHeight: 1.1,
            color: COLOR.ink,
          }}
        >
          The board deck,{' '}
          <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
            written for you.
          </em>
        </h3>

        {/* KPI ribbon */}
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(3, 1fr)',
            gap: 1,
            background: COLOR.hairline,
            border: `1px solid ${COLOR.hairline}`,
            borderRadius: 8,
            overflow: 'hidden',
          }}
        >
          <KPICell label="Spend" val="$210K" delta="+12%" />
          <KPICell label="Admits" val="299" delta="+22%" />
          <KPICell label="Cost/admit" val="$704" delta="−9%" />
        </div>

        {/* Mini funnel pills */}
        <div style={{ display: 'flex', gap: 4, alignItems: 'center' }}>
          {[
            { g: 'linear-gradient(135deg, #5b8eff 0%, #2c4f8f 100%)', w: 28 },
            { g: 'linear-gradient(135deg, #f59e0b 0%, #7a4a05 100%)', w: 18 },
            { g: 'linear-gradient(135deg, #06b6d4 0%, #0e6a7e 100%)', w: 14 },
            { g: 'linear-gradient(135deg, #a855f7 0%, #5a2789 100%)', w: 12 },
            { g: 'linear-gradient(135deg, #34d39a 0%, #0d6e4d 100%)', w: 10 },
          ].map((f, i) => (
            <div
              key={i}
              style={{
                height: 10,
                width: `${f.w}%`,
                background: f.g,
                borderRadius: 3,
                boxShadow: '0 1px 4px rgba(0,0,0,0.16)',
              }}
            />
          ))}
        </div>
        <span
          style={{
            fontFamily: FONT.mono,
            fontSize: 9.5,
            fontWeight: 700,
            letterSpacing: '0.20em',
            color: COLOR.inkMute,
            textTransform: 'uppercase',
          }}
        >
          NEW → ADMITTED · 5 stages
        </span>
      </div>

      <CardFooter telemetry="12 pages · captioned · PDF" cta="Inside SynthReport" />
    </button>
  )
}

/* ─────────────── Small card: Connected Systems (radial glyph) ─────────────── */
function ConnectedCard() {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()
  const [ref, revealed] = useReveal<HTMLButtonElement>()

  const sources = [
    { color: '#4285f4', y: 14 },
    { color: '#a855f7', y: 34 },
    { color: '#f59e0b', y: 54 },
    { color: '#22d3a3', y: 74 },
    { color: '#34d39a', y: 92 },
  ]

  return (
    <button
      ref={ref}
      type="button"
      onClick={() => navigate('/product/connected-systems')}
      id="connected-systems"
      aria-label="See every integration"
      className={`clarion-teaser-window clarion-reveal${revealed ? ' is-revealed' : ''}`}
      style={{
        all: 'unset',
        cursor: 'pointer',
        display: 'flex',
        flexDirection: 'column',
        position: 'relative',
        borderRadius: 18,
        border: `1px solid ${COLOR.divider}`,
        background: COLOR.surface,
        overflow: 'hidden',
        boxShadow: 'var(--shadow-sm)',
        minHeight: 320,
        transition: 'transform 240ms cubic-bezier(0.2,0.8,0.2,1), border-color 240ms ease, box-shadow 240ms ease',
      }}
    >
      <div
        aria-hidden
        style={{
          height: 2,
          background:
            'linear-gradient(90deg, #4285f4 0%, #a855f7 25%, #f59e0b 50%, #22d3a3 75%, var(--accent) 100%)',
        }}
      />

      <div style={{ padding: 'clamp(20px, 2.4vw, 28px)', display: 'flex', flexDirection: 'column', gap: 14, flex: 1 }}>
        <NumKicker num="04" label="Connected" />
        <h3
          style={{
            margin: 0,
            fontFamily: FONT.display,
            fontSize: 'clamp(22px, 2.2vw, 28px)',
            fontWeight: 700,
            letterSpacing: '-0.02em',
            lineHeight: 1.1,
            color: COLOR.ink,
          }}
        >
          Six platforms.{' '}
          <em style={{ fontStyle: 'italic', fontWeight: 500, color: 'var(--accent)' }}>
            One identity.
          </em>
        </h3>

        {/* Mini radial stitch */}
        <div style={{ flex: 1, minHeight: 120, position: 'relative' }}>
          <svg viewBox="0 0 240 120" style={{ width: '100%', height: '100%', display: 'block' }} aria-hidden>
            <defs>
              {sources.map((s, i) => (
                <linearGradient key={i} id={`pi-cs-${i}`} x1="0" x2="1">
                  <stop offset="0%" stopColor={s.color} stopOpacity="0.95" />
                  <stop offset="100%" stopColor="var(--accent)" stopOpacity="0.5" />
                </linearGradient>
              ))}
            </defs>
            {sources.map((s, i) => {
              const y1 = (s.y / 100) * 120
              return (
                <g key={i}>
                  <path
                    d={`M 10 ${y1} Q 100 ${y1 * 0.6 + 30} 200 60`}
                    fill="none"
                    stroke={`url(#pi-cs-${i})`}
                    strokeWidth="1.4"
                    strokeLinecap="round"
                    pathLength="100"
                    strokeDasharray="100"
                    style={{
                      animation: revealed
                        ? `clarion-line-draw 1100ms cubic-bezier(0.2,0.8,0.2,1) ${200 + i * 80}ms both`
                        : 'none',
                    }}
                  />
                  <circle cx="10" cy={y1} r="3" fill={s.color}
                    style={{ filter: `drop-shadow(0 0 5px ${s.color})`, opacity: revealed ? 1 : 0,
                      transition: `opacity 300ms ease ${i * 80}ms` }}
                  />
                </g>
              )
            })}
            <circle cx="200" cy="60" r="14" fill="none" stroke="var(--accent)" strokeWidth="1" strokeOpacity="0.4" />
            <circle cx="200" cy="60" r="9" fill={COLOR.surface} stroke="var(--accent)" strokeWidth="1.4" />
            <circle cx="200" cy="60" r="3.5" fill="var(--accent)"
              style={{ filter: 'drop-shadow(0 0 6px var(--accent))' }}
            />
          </svg>
        </div>

        <div style={{ display: 'flex', gap: 14, alignItems: 'baseline', flexWrap: 'wrap' }}>
          <MiniStat val="6" label="Live" />
          <span aria-hidden style={{ width: 1, height: 22, background: COLOR.hairline }} />
          <MiniStat val="< 10m" label="Connect" />
          <span aria-hidden style={{ width: 1, height: 22, background: COLOR.hairline }} />
          <MiniStat val="0" label="CSVs" />
        </div>
      </div>

      <CardFooter telemetry="Stitched per lead · per facility" cta="Inside Connected Systems" />
    </button>
  )
}

/* ─────────────── Helpers ─────────────── */
function NumKicker({ num, label }: { num: string; label: string }) {
  const { COLOR } = useAuthPalette()
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
      <span
        style={{
          fontFamily: FONT.mono,
          fontSize: 11,
          fontWeight: 700,
          letterSpacing: '0.24em',
          color: 'var(--accent)',
        }}
      >
        {num}
      </span>
      <span aria-hidden style={{ width: 16, height: 1, background: COLOR.hairline }} />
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
        {label}
      </span>
    </div>
  )
}

function MiniStat({ val, label, divider }: { val: string; label: string; divider?: boolean }) {
  const { COLOR } = useAuthPalette()
  return (
    <div
      style={{
        display: 'flex',
        flexDirection: 'column',
        gap: 2,
        paddingLeft: divider ? 14 : 0,
        borderLeft: divider ? `1px solid ${COLOR.hairline}` : 'none',
      }}
    >
      <span
        style={{
          fontFamily: FONT.display,
          fontSize: 'clamp(18px, 1.7vw, 22px)',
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

function KPICell({ label, val, delta }: { label: string; val: string; delta: string }) {
  const { COLOR } = useAuthPalette()
  return (
    <div style={{ background: COLOR.surface, padding: '8px 10px', display: 'flex', flexDirection: 'column', gap: 2 }}>
      <span
        style={{
          fontFamily: FONT.mono,
          fontSize: 8.5,
          fontWeight: 700,
          letterSpacing: '0.18em',
          color: COLOR.inkMute,
          textTransform: 'uppercase',
        }}
      >
        {label}
      </span>
      <span
        style={{
          fontFamily: FONT.display,
          fontSize: 16,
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
          fontSize: 8.5,
          fontWeight: 700,
          letterSpacing: '0.14em',
          color: 'var(--accent)',
        }}
      >
        {delta}
      </span>
    </div>
  )
}

function CardFooter({ telemetry, cta }: { telemetry: string; cta: string }) {
  const { COLOR } = useAuthPalette()
  return (
    <div
      style={{
        borderTop: `1px solid ${COLOR.hairline}`,
        padding: '10px clamp(20px, 2.4vw, 28px)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: 12,
        background: 'linear-gradient(90deg, transparent 0%, color-mix(in oklab, var(--accent) 5%, transparent) 100%)',
      }}
    >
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
        {telemetry}
      </span>
      <span
        className="clarion-teaser-arrow"
        style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: 5,
          fontFamily: FONT.sans,
          fontSize: 12.5,
          fontWeight: 600,
          color: 'var(--accent)',
          letterSpacing: '-0.005em',
          transition: 'transform 240ms cubic-bezier(0.2, 0.8, 0.2, 1)',
        }}
      >
        {cta}
        <ArrowUpRight size={13} />
      </span>
    </div>
  )
}

/* ============================================================
 * 05 — Closing
 * ============================================================ */
function DeepClosing() {
  const { handleDemoClick, isDemoLoading, showSplash } = useDemoLogin()
  return (
    <>
      <ClosingCall onDemoClick={handleDemoClick} isDemoLoading={isDemoLoading} />
      {showSplash && <LoginSplash />}
    </>
  )
}

export default ProductIndex
