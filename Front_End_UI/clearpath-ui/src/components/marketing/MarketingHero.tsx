import React from 'react'
import { useNavigate } from 'react-router-dom'
import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { Btn } from '../auth/AuthPrimitives'
import { ClarionMarkGradient } from '../brand/ClarionMark'

/* ============================================================
 * ClarionLabs · Marketing Hero — Editorial v3
 * ------------------------------------------------------------
 * Quiet-luminescence direction with a brand artifact on the
 * right. Left column: issue line, oversized stacked headline,
 * hairline-led lede, two CTAs, trust line. Right column: an
 * animated brand artifact (gradient ClarionMark, slowly
 * rotating outer ring, mono spec labels). Aurora drifts behind
 * the entire section.
 *
 * Below 1100px the brand artifact moves below the copy.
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

  // Per-line animation delays so the three headline lines reveal
  // in sequence on first paint. Clip-path mask; content stays
  // visible if the animation fails.
  //
  // Copy frames the operator's real reality: a 14-day window from
  // ad-impression to admission, the call as the actual conversion,
  // and the channel sprawl Clarion unifies. Pulled forward from
  // IndustrySection's propositions so readers see themselves in
  // the hero instead of section 11.
  const lines: { text: string; delay: number; emphasis?: boolean }[] = [
    { text: 'Fourteen days.', delay: 80 },
    { text: 'One call.',      delay: 260, emphasis: true },
    { text: 'Every channel.', delay: 440 },
  ]

  return (
    <section
      aria-labelledby="hero-headline"
      style={{
        position: 'relative',
        width: '100%',
        minHeight: 'clamp(560px, 82vh, 820px)',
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
          gap: 'clamp(48px, 6vw, 112px)',
          alignItems: 'center',
        }}
      >
        {/* LEFT — copy column */}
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

          {/* Lede */}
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

        {/* RIGHT — brand artifact */}
        <HeroArtifact />
      </div>
    </section>
  )
}

/* ============================================================
 * HeroArtifact — animated brand piece
 * ------------------------------------------------------------
 * Composition:
 *   - Outer dashed ring slowly rotates (60s)
 *   - Inner gradient ClarionMark gently floats up/down (4s)
 *   - 4 corner mono spec labels anchor the composition with
 *     a "technical drawing" feel (Issue · Channels · Tenants · Live)
 * Theme-aware: tokens stay legal, no hardcoded inks except the
 * mark's gradient (which is intentional per its spec).
 * ============================================================ */

function HeroArtifact() {
  const { COLOR } = useAuthPalette()
  return (
    <div
      aria-hidden
      style={{
        position: 'relative',
        width: '100%',
        maxWidth: 560,
        aspectRatio: '1 / 1',
        justifySelf: 'center',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
      }}
    >
      {/* Outer rotating dashed ring */}
      <svg
        viewBox="0 0 400 400"
        style={{
          position: 'absolute',
          inset: 0,
          width: '100%',
          height: '100%',
          animation: 'clarion-orbit 120s linear infinite',
        }}
      >
        <defs>
          <linearGradient id="hero-ring-grad" x1="0" y1="0" x2="400" y2="400" gradientUnits="userSpaceOnUse">
            <stop offset="0%"  stopColor="var(--accent)"   stopOpacity="0.6" />
            <stop offset="60%" stopColor="var(--accent-2)" stopOpacity="0.4" />
            <stop offset="100%" stopColor="var(--accent)"  stopOpacity="0.1" />
          </linearGradient>
        </defs>
        <circle
          cx="200"
          cy="200"
          r="180"
          fill="none"
          stroke="url(#hero-ring-grad)"
          strokeWidth="1"
          strokeDasharray="2 6"
        />
        {/* 4 tick marks at cardinal points */}
        {[0, 90, 180, 270].map((deg) => {
          const rad = (deg * Math.PI) / 180
          const x1 = 200 + Math.cos(rad) * 178
          const y1 = 200 + Math.sin(rad) * 178
          const x2 = 200 + Math.cos(rad) * 168
          const y2 = 200 + Math.sin(rad) * 168
          return (
            <line key={deg} x1={x1} y1={y1} x2={x2} y2={y2} stroke="var(--accent)" strokeWidth="1.5" strokeLinecap="round" />
          )
        })}
      </svg>

      {/* Inner static dashed ring */}
      <svg
        viewBox="0 0 400 400"
        style={{ position: 'absolute', inset: 0, width: '100%', height: '100%' }}
      >
        <circle
          cx="200"
          cy="200"
          r="130"
          fill="none"
          stroke={COLOR.divider}
          strokeWidth="1"
        />
      </svg>

      {/* Soft glow disc behind the mark */}
      <div
        aria-hidden
        style={{
          position: 'absolute',
          width: '38%',
          aspectRatio: '1 / 1',
          borderRadius: '50%',
          background: 'radial-gradient(circle, var(--accent) 0%, transparent 65%)',
          opacity: 0.28,
          filter: 'blur(40px)',
          pointerEvents: 'none',
        }}
      />

      {/* Floating gradient ClarionMark */}
      <div
        style={{
          position: 'relative',
          animation: 'clarion-float 7s ease-in-out infinite',
          zIndex: 2,
        }}
      >
        <ClarionMarkGradient size={170} />
      </div>

      {/* Corner spec labels */}
      <SpecLabel position="top-left"     prefix="01" label="Issue · 002" />
      <SpecLabel position="top-right"    prefix="02" label="Channels · 5" />
      <SpecLabel position="bottom-left"  prefix="03" label="Tenants · isolated" />
      <SpecLabel position="bottom-right" prefix="04" label="Live · per-tenant" />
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
  }
  const placement: Record<typeof position, React.CSSProperties> = {
    'top-left':     { top: '6%',  left: '4%' },
    'top-right':    { top: '6%',  right: '4%' },
    'bottom-left':  { bottom: '6%', left: '4%' },
    'bottom-right': { bottom: '6%', right: '4%' },
  }
  return (
    <span style={{ ...base, ...placement[position] }}>
      <span style={{ color: 'var(--accent)' }}>{prefix}</span>
      <span style={{ width: 14, height: 1, background: COLOR.hairline }} />
      <span>{label}</span>
    </span>
  )
}

export default MarketingHero
