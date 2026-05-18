import React from 'react'
import { useNavigate } from 'react-router-dom'
import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { Btn } from '../auth/AuthPrimitives'
import { CLARION_GEOMETRY } from '../brand/ClarionMark'

/* ============================================================
 * ClarionLabs · Marketing Hero — Editorial v5
 * ------------------------------------------------------------
 * The hero pairs the editorial copy column with a custom
 * animated rendering of the Clarion Mark. The artifact uses
 * the brand-locked geometry (CLARION_GEOMETRY from
 * components/brand/ClarionMark.tsx) but choreographs it
 * uniquely for the hero — different motion language from the
 * stitch diagram in the section below, so the page doesn't
 * repeat itself.
 *
 *   - LEFT  copy column (unchanged: issue line, oversized
 *           headline, lede, two CTAs, trust strip)
 *   - RIGHT animated logo composition:
 *              1.  outer gradient aperture (counter-rotating)
 *              2.  four ring arcs (alternating drift)
 *              3.  six gradient blades (subtle breathing)
 *              4.  pulsing pupil with glow
 *              5.  four corner spec labels with hairline ticks
 *
 * Below 1100px the artifact reflows below the copy.
 * ============================================================ */

interface MarketingHeroProps {
  onDemoClick: () => void
  isDemoLoading?: boolean
  errorMsg?: string | null
}

export function MarketingHero({ onDemoClick, isDemoLoading, errorMsg }: MarketingHeroProps) {
  const { COLOR } = useAuthPalette()
  const navigate = useNavigate()
  const [isWide, setIsWide] = React.useState(false)

  React.useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return
    const mql = window.matchMedia('(min-width: 1100px)')
    const handle = (e: MediaQueryListEvent | MediaQueryList) => setIsWide(e.matches)
    handle(mql)
    if (typeof mql.addEventListener === 'function') {
      mql.addEventListener('change', handle as (e: MediaQueryListEvent) => void)
      return () => mql.removeEventListener('change', handle as (e: MediaQueryListEvent) => void)
    }
    mql.addListener(handle as (e: MediaQueryListEvent) => void)
    return () => mql.removeListener(handle as (e: MediaQueryListEvent) => void)
  }, [])

  const lines: { text: string; delay: number; emphasis?: boolean }[] = [
    { text: 'Fourteen days.', delay: 80 },
    { text: 'One call.', delay: 260, emphasis: true },
    { text: 'Every channel.', delay: 440 },
  ]

  return (
    <section
      aria-labelledby="hero-headline"
      style={{
        position: 'relative',
        width: '100%',
        minHeight: 'clamp(640px, 88vh, 920px)',
        display: 'flex',
        alignItems: 'center',
        overflow: 'hidden',
        paddingTop: 'clamp(72px, 9vw, 128px)',
        paddingBottom: 'clamp(64px, 8vw, 112px)',
      }}
    >
      <div className="clarion-aurora" aria-hidden />

      <div
        style={{
          position: 'relative',
          zIndex: 1,
          maxWidth: 1280,
          width: '100%',
          margin: '0 auto',
          padding: '0 clamp(20px, 4vw, 56px)',
          display: 'grid',
          gridTemplateColumns: isWide ? '1fr 1fr' : '1fr',
          gap: 'clamp(48px, 5vw, 96px)',
          alignItems: 'center',
        }}
      >
        {/* ─────────── LEFT: copy column ─────────── */}
        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            gap: 'clamp(24px, 2.6vw, 40px)',
          }}
        >
          {/* Issue line */}
          <div style={{ display: 'flex', alignItems: 'center', gap: 18, flexWrap: 'wrap' }}>
            <span
              aria-hidden
              style={{
                width: 'clamp(28px, 4vw, 56px)',
                height: 1,
                background: COLOR.ink,
                opacity: 0.5,
              }}
            />
            <span className="clarion-issue">Behavioral Health · 2025</span>
            <span aria-hidden style={{ opacity: 0.45, color: COLOR.inkMute }}>·</span>
            <span className="clarion-issue">Built for treatment centers</span>
          </div>

          {/* Headline */}
          <h1
            id="hero-headline"
            style={{
              margin: 0,
              fontFamily: FONT.display,
              fontSize: 'clamp(40px, 5.6vw, 84px)',
              fontWeight: 700,
              letterSpacing: '-0.035em',
              lineHeight: 1.02,
              color: COLOR.ink,
              maxWidth: '11ch',
            }}
          >
            {lines.map((l) => (
              <span
                key={l.text}
                className="clarion-headline-line"
                style={{ animationDelay: `${l.delay}ms` }}
              >
                {l.emphasis ? (
                  <em
                    style={{
                      fontStyle: 'italic',
                      fontWeight: 600,
                      color: 'var(--accent)',
                    }}
                  >
                    {l.text}
                  </em>
                ) : (
                  l.text
                )}
              </span>
            ))}
          </h1>

          {/* Lede + CTAs + trust strip */}
          <div
            style={{
              display: 'flex',
              flexDirection: 'column',
              gap: 22,
              animation: 'clarion-mask-reveal 800ms cubic-bezier(0.2, 0.8, 0.2, 1) 620ms both',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'flex-start', gap: 20 }}>
              <span
                aria-hidden
                style={{
                  marginTop: 14,
                  flexShrink: 0,
                  width: 36,
                  height: 1,
                  background: COLOR.ink,
                  opacity: 0.45,
                }}
              />
              <p
                style={{
                  margin: 0,
                  fontFamily: FONT.body,
                  fontSize: 'clamp(16px, 1.5vw, 20px)',
                  fontWeight: 400,
                  lineHeight: 1.45,
                  color: COLOR.inkSoft,
                  maxWidth: '52ch',
                  letterSpacing: '-0.005em',
                }}
              >
                From first ad impression to admission is two weeks. The phone, not the
                form, is the conversion. Clarion stitches Google Ads, Meta, GA4, CTM, and
                Salesforce into one signal your marketing and admissions teams act on
                together — so nothing is lost between the click and the bed.
              </p>
            </div>

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 14, alignItems: 'center' }}>
              <Btn kind="primary" iconRight="arrow-right" onClick={onDemoClick}>
                {isDemoLoading ? 'Loading demo…' : 'Try the interactive demo'}
              </Btn>
              <Btn kind="secondary" onClick={() => navigate('/login')}>
                Sign in
              </Btn>
            </div>

            {errorMsg && (
              <p
                role="alert"
                style={{
                  margin: 0,
                  fontSize: 13,
                  color: 'var(--crit)',
                  fontFamily: FONT.sans,
                }}
              >
                {errorMsg}
              </p>
            )}

            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 14,
                flexWrap: 'wrap',
                fontFamily: FONT.mono,
                fontSize: 10.5,
                fontWeight: 600,
                letterSpacing: '0.24em',
                textTransform: 'uppercase',
                color: COLOR.inkMute,
                paddingTop: 12,
                borderTop: `1px solid ${COLOR.hairline}`,
              }}
            >
              <span>HIPAA</span>
              <span style={{ opacity: 0.4 }}>/</span>
              <span>SOC 2 Type II</span>
              <span style={{ opacity: 0.4 }}>/</span>
              <span>No credit card</span>
            </div>
          </div>
        </div>

        {/* ─────────── RIGHT: animated Clarion logo ─────────── */}
        <LogoArtifact />
      </div>
    </section>
  )
}

/* ============================================================
 * LogoArtifact
 * ------------------------------------------------------------
 * A choreographed, brand-locked rendering of the Clarion Mark.
 *
 * Motion layers (all gated by prefers-reduced-motion):
 *   - Outer dashed aperture rotates clockwise on a 90s loop
 *   - Inner dashed ring drifts counter-clockwise on a 140s loop
 *   - Ring arcs (the 4 strokes that form the mark's frame) pop
 *     in on entrance via a stroke-dasharray draw, then settle
 *   - Six blades fade in sequentially, then breathe with a
 *     subtle scale (one full breath every 8s)
 *   - Pupil pulses a teal glow on a slow heartbeat (3.2s)
 *   - 4 corner spec labels anchor the composition
 *
 * Geometry is imported from components/brand/ClarionMark.tsx —
 * the mark is brand-locked and never modified, only animated
 * around. The accent blade (index 0) keeps the rose colour to
 * preserve brand identity.
 * ============================================================ */
function LogoArtifact() {
  const { COLOR } = useAuthPalette()
  const gid = React.useId().replace(/:/g, '')

  return (
    <div
      aria-hidden
      style={{
        position: 'relative',
        width: '100%',
        maxWidth: 600,
        aspectRatio: '1 / 1',
        justifySelf: 'center',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
      }}
    >
      {/* Outer dashed aperture — rotates slowly clockwise */}
      <svg
        viewBox="0 0 400 400"
        style={{
          position: 'absolute',
          inset: 0,
          width: '100%',
          height: '100%',
          animation: 'clarion-orbit 90s linear infinite',
          pointerEvents: 'none',
        }}
      >
        <defs>
          <linearGradient id={`hero-aperture-${gid}`} x1="0" y1="0" x2="400" y2="400" gradientUnits="userSpaceOnUse">
            <stop offset="0%"  stopColor="var(--accent)"   stopOpacity="0.65" />
            <stop offset="55%" stopColor="var(--accent-2)" stopOpacity="0.45" />
            <stop offset="100%" stopColor="var(--accent)"  stopOpacity="0.10" />
          </linearGradient>
        </defs>

        {/* Outer dashed circle */}
        <circle
          cx="200"
          cy="200"
          r="186"
          fill="none"
          stroke={`url(#hero-aperture-${gid})`}
          strokeWidth="1"
          strokeDasharray="2 7"
        />

        {/* 12 hairline tick marks every 30° */}
        {Array.from({ length: 12 }).map((_, idx) => {
          const deg = idx * 30
          const rad = (deg * Math.PI) / 180
          const r1 = 184
          const r2 = idx % 3 === 0 ? 168 : 176
          const x1 = 200 + Math.cos(rad) * r1
          const y1 = 200 + Math.sin(rad) * r1
          const x2 = 200 + Math.cos(rad) * r2
          const y2 = 200 + Math.sin(rad) * r2
          return (
            <line
              key={idx}
              x1={x1}
              y1={y1}
              x2={x2}
              y2={y2}
              stroke={idx % 3 === 0 ? 'var(--accent)' : COLOR.hairline}
              strokeWidth={idx % 3 === 0 ? 1.5 : 1}
              strokeLinecap="round"
              opacity={idx % 3 === 0 ? 0.85 : 0.55}
            />
          )
        })}
      </svg>

      {/* Inner dashed ring — counter-rotates */}
      <svg
        viewBox="0 0 400 400"
        style={{
          position: 'absolute',
          inset: 0,
          width: '100%',
          height: '100%',
          animation: 'clarion-orbit-reverse 140s linear infinite',
          pointerEvents: 'none',
        }}
      >
        <circle
          cx="200"
          cy="200"
          r="148"
          fill="none"
          stroke={COLOR.divider}
          strokeWidth="1"
          strokeDasharray="1 5"
        />
      </svg>

      {/* Soft glow disc behind the mark */}
      <div
        aria-hidden
        style={{
          position: 'absolute',
          width: '46%',
          aspectRatio: '1 / 1',
          borderRadius: '50%',
          background: 'radial-gradient(circle, var(--accent) 0%, transparent 60%)',
          opacity: 0.28,
          filter: 'blur(56px)',
          pointerEvents: 'none',
        }}
      />

      {/* The mark itself — 240px viewBox 64, scaled to fit ~58% of the artifact.
       * Slowly rotates around its own center on a long loop. The
       * outer aperture / inner dashed ring above already counter-
       * rotate independently, so the mark itself adds a third motion
       * layer that's tied directly to the brand. */}
      <svg
        viewBox="0 0 64 64"
        style={{
          position: 'relative',
          zIndex: 2,
          width: '58%',
          height: '58%',
          overflow: 'visible',
          transformOrigin: '50% 50%',
          animation: 'hero-mark-spin 60s linear infinite',
        }}
      >
        <defs>
          <linearGradient id={`hero-blades-${gid}`} x1="0" y1="0" x2="64" y2="64" gradientUnits="userSpaceOnUse">
            <stop offset="0%"  stopColor="var(--accent)" />
            <stop offset="100%" stopColor="var(--accent-2)" />
          </linearGradient>
          <linearGradient id={`hero-rings-${gid}`} x1="0" y1="0" x2="64" y2="64" gradientUnits="userSpaceOnUse">
            <stop offset="0%"  stopColor="var(--accent)" stopOpacity="0.95" />
            <stop offset="100%" stopColor="var(--accent-2)" stopOpacity="0.75" />
          </linearGradient>
        </defs>

        {/* The 4 ring-arcs — draw in on mount, then breathe.
         * The breathing scale runs continuously while the whole logo
         * rotates (see <g> below): the rings appear to expand and
         * contract slightly as the mark turns. */}
        <g fill="none" stroke={`url(#hero-rings-${gid})`} strokeWidth="6.5" strokeLinecap="round">
          {CLARION_GEOMETRY.rings.map((r, i) => (
            <path
              key={i}
              className="hero-mark-ring"
              d={r.d}
              opacity={r.op}
              pathLength="35"
              strokeDasharray="35"
              style={{
                transformOrigin: '32px 32px',
                transformBox: 'fill-box',
                animation: `hero-mark-ring-draw 1100ms cubic-bezier(0.2, 0.8, 0.2, 1) ${200 + i * 130}ms both, hero-mark-ring-breathe 5s ease-in-out ${1500 + i * 130}ms infinite`,
              }}
            />
          ))}
        </g>

        {/* The 6 blades — sequenced pop-in, then breathing scale */}
        <g style={{ transformOrigin: '32px 32px', transformBox: 'fill-box' }}>
          {CLARION_GEOMETRY.blades.map((b) => (
            <path
              key={b.i}
              d={b.d}
              fill={b.isAccent ? 'var(--accent-2)' : `url(#hero-blades-${gid})`}
              opacity={b.op}
              style={{
                transformOrigin: '32px 32px',
                transformBox: 'fill-box',
                animation: `hero-mark-blade-in 700ms cubic-bezier(0.34, 1.56, 0.64, 1) ${260 + b.i * 100}ms both, hero-mark-blade-breathe 8s ease-in-out ${1200 + b.i * 90}ms infinite`,
              }}
            />
          ))}
        </g>

        {/* Pupil — static, the still center of the aperture */}
        <circle cx="32" cy="32" r="5.5" fill={COLOR.canvas} />
      </svg>

      {/* Corner spec labels */}
      <SpecLabel position="top-left"     prefix="01" label="Mark · Locked" />
      <SpecLabel position="top-right"    prefix="02" label="Six · Blades" />
      <SpecLabel position="bottom-left"  prefix="03" label="Aperture · Live" />
      <SpecLabel position="bottom-right" prefix="04" label="Identity · Clarion" />
    </div>
  )
}

function SpecLabel({
  position,
  prefix,
  label,
}: {
  position: 'top-left' | 'top-right' | 'bottom-left' | 'bottom-right'
  prefix: string
  label: string
}) {
  const { COLOR } = useAuthPalette()
  const base: React.CSSProperties = {
    position: 'absolute',
    display: 'inline-flex',
    alignItems: 'center',
    gap: 8,
    fontFamily: FONT.mono,
    fontSize: 10,
    fontWeight: 700,
    letterSpacing: '0.22em',
    textTransform: 'uppercase',
    color: COLOR.inkMute,
    whiteSpace: 'nowrap',
    zIndex: 3,
    pointerEvents: 'none',
  }
  const placement: Record<typeof position, React.CSSProperties> = {
    'top-left':     { top: '4%',  left: '2%' },
    'top-right':    { top: '4%',  right: '2%' },
    'bottom-left':  { bottom: '4%', left: '2%' },
    'bottom-right': { bottom: '4%', right: '2%' },
  }
  return (
    <span style={{ ...base, ...placement[position] }}>
      <span style={{ color: 'var(--accent)', fontWeight: 700 }}>{prefix}</span>
      <span style={{ width: 14, height: 1, background: COLOR.hairline }} />
      <span>{label}</span>
    </span>
  )
}

export default MarketingHero
