import React from 'react'
import { ClarionMarkReveal } from '../brand/ClarionMark'
import { COLOR_AUTH as COLOR, FONT, ROLE_AUTH as ROLE, MOTION } from '../../lib/clarion-tokens'

/* ============================================================
 * LoginSplash — full-screen post-login transition
 * ------------------------------------------------------------
 * Shown for ~2.4s after a successful sign-in / sign-up / demo.
 * Replaces the legacy cyan/blue "Welcome Back" overlay with the
 * brand-locked ClarionMarkReveal animation, eyebrow, headline,
 * and a thin loading bar.
 *
 * Usage:
 *   const [showSplash, setShowSplash] = useState(false)
 *   ...
 *   await login()
 *   setShowSplash(true)
 *   setTimeout(() => navigate('/dashboard'), 2400)
 *   ...
 *   {showSplash && <LoginSplash />}
 *
 * The reveal animation is one-shot; bumping `replayKey` re-fires
 * it (used when the same component instance handles multiple
 * sign-in attempts on the demo button + form submit path).
 * ============================================================ */

export interface LoginSplashProps {
  /** Eyebrow line above the headline. Default: 'WORKSPACE READY' */
  eyebrow?: string
  /** Big headline below the mark. Default: 'Welcome back.' */
  headline?: string
  /** Sub-line under the headline. Default: 'Loading your briefing…' */
  subtitle?: string
  /** Bump to re-trigger the reveal animation on the same mount. */
  replayKey?: string | number
}

export const LoginSplash: React.FC<LoginSplashProps> = ({
  eyebrow = 'Workspace ready',
  headline = 'Welcome back.',
  subtitle = 'Loading your briefing…',
  replayKey = 0,
}) => {
  // Splash is part of the auth surface — keep light mode for the
  // ~2.4s lifetime so var(--canvas) inside the lens mark resolves
  // to the light palette and the chrome stays consistent with the
  // form pages the user just left.
  //
  // Snapshot the prior mode class and restore it exactly on unmount
  // — never leave the body with no class (would unstyle the whole
  // dashboard on the way out).
  React.useEffect(() => {
    if (typeof document === 'undefined') return;
    const body = document.body;
    const hadLight = body.classList.contains('mode-light');
    const hadDark = body.classList.contains('mode-dark');
    body.classList.add('mode-light');
    body.classList.remove('mode-dark');
    return () => {
      if (!hadLight) body.classList.remove('mode-light');
      if (hadDark) body.classList.add('mode-dark');
    };
  }, []);

  return (
    <div
      role="status"
      aria-live="polite"
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 9999,
        background: COLOR.canvas,
        color: COLOR.ink,
        fontFamily: FONT.sans,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        overflow: 'hidden',
        animation: `auth-fade-in 360ms ${MOTION.ease} both`,
      }}
    >
      {/* Ambient teal + rose halos — deeper accents to retain presence on
          the light canvas (light mode uses #008b82 / #e01766). */}
      <div
        aria-hidden
        style={{
          position: 'absolute',
          inset: 0,
          pointerEvents: 'none',
          background: `
            radial-gradient(900px 600px at 30% 35%, rgba(0,139,130,0.16), transparent 60%),
            radial-gradient(700px 500px at 70% 70%, rgba(224,23,102,0.10), transparent 65%),
            radial-gradient(1400px 900px at 50% 110%, rgba(12,26,42,0.06), transparent 70%)
          `,
        }}
      />

      {/* SVG grain — same recipe as the auth form pane */}
      <svg
        aria-hidden
        style={{
          position: 'absolute',
          inset: 0,
          width: '100%',
          height: '100%',
          pointerEvents: 'none',
          opacity: 0.10,
          mixBlendMode: 'multiply',
        }}
      >
        <filter id="login-splash-grain">
          <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves={2} seed={3} stitchTiles="stitch" />
          <feColorMatrix values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 0.5 0" />
        </filter>
        <rect width="100%" height="100%" filter="url(#login-splash-grain)" />
      </svg>

      {/* Center stack */}
      <div
        style={{
          position: 'relative',
          zIndex: 2,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          gap: 28,
          padding: 24,
        }}
      >
        {/* The animated mark — one-shot reveal */}
        <ClarionMarkReveal
          replayKey={replayKey}
          size={180}
          ink={COLOR.ink}
          accent={ROLE.logo}
          className="pulse-glow-mark"
        />

        {/* Eyebrow */}
        <div
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 10,
            fontFamily: FONT.mono,
            fontSize: 11,
            fontWeight: 700,
            letterSpacing: '0.28em',
            textTransform: 'uppercase',
            color: ROLE.eyebrow,
            // Animate in slightly after the mark settles
            animation: `auth-fade-in 700ms ${MOTION.ease} 800ms both`,
            opacity: 0,
          }}
        >
          <span
            aria-hidden
            style={{
              width: 6,
              height: 6,
              borderRadius: '50%',
              background: ROLE.eyebrow,
              boxShadow: `0 0 10px ${ROLE.eyebrow}`,
              animation: 'auth-pulse 2.4s ease-in-out infinite',
            }}
          />
          {eyebrow}
        </div>

        {/* Headline */}
        <h1
          style={{
            margin: 0,
            fontFamily: FONT.sans,
            fontSize: 56,
            fontWeight: 700,
            letterSpacing: '-0.03em',
            lineHeight: 1.05,
            color: COLOR.ink,
            textAlign: 'center',
            animation: `auth-fade-in 700ms ${MOTION.ease} 1000ms both`,
            opacity: 0,
          }}
        >
          {headline}
        </h1>

        {/* Subtitle */}
        <p
          style={{
            margin: 0,
            fontSize: 15,
            color: COLOR.inkSoft,
            lineHeight: 1.5,
            textAlign: 'center',
            animation: `auth-fade-in 700ms ${MOTION.ease} 1200ms both`,
            opacity: 0,
          }}
        >
          {subtitle}
        </p>

        {/* Loading bar — fills left-to-right over ~1.4s, sits at the bottom of the stack */}
        <div
          style={{
            width: 280,
            height: 3,
            borderRadius: 999,
            background: 'rgba(12,26,42,0.08)',
            overflow: 'hidden',
            marginTop: 4,
            animation: `auth-fade-in 500ms ${MOTION.ease} 1300ms both`,
            opacity: 0,
          }}
          aria-hidden
        >
          <div
            style={{
              width: '100%',
              height: '100%',
              background: `linear-gradient(90deg, transparent 0%, ${ROLE.primaryCta} 50%, transparent 100%)`,
              animation: 'login-splash-bar 1.4s ease-in-out infinite',
              transformOrigin: 'left center',
            }}
          />
        </div>
      </div>

      {/* Local keyframes — scoped to this component so the bar
          sweep doesn't collide with anything else. */}
      <style>{`
        @keyframes login-splash-bar {
          0%   { transform: translateX(-100%); }
          100% { transform: translateX(100%); }
        }
      `}</style>
    </div>
  )
}

export default LoginSplash
