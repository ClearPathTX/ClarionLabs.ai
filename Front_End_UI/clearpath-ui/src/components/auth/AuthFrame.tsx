import React from 'react';
import { COLOR_AUTH as COLOR, FONT, ROLE_AUTH as ROLE, LAYOUT } from '../../lib/clarion-tokens';
import { AuthLockup } from './AuthLockup';
import { LiveProductStage } from './LiveProductStage';

/* ============================================================
 * ClarionLabs Auth · Frame
 * ------------------------------------------------------------
 * Locked split-screen frame:
 *   - LEFT  (1.05fr) Stage — lockup + LiveProductStage + tagline
 *   - RIGHT (0.95fr) Form pane — gradient + grain treatment
 *
 * The right pane uses a locked "Gradient + grain" treatment:
 * a 135° gradient over the navy canvas with a subtle radial
 * teal tint pulled in from the bottom-right and a soft-light
 * SVG grain overlay. Form sits centered inside.
 *
 * Below 1100px viewport width the LEFT stage drops out and the
 * form pane renders full-width.
 *
 * Props:
 *   label    — data-screen-label for routing/comments
 *   tall     — true → 920px tall (sign-up), false → 820px
 *   children — form content for the right pane
 * ============================================================ */
export interface AuthFrameProps {
  label?: string;
  tall?: boolean;
  children?: React.ReactNode;
  onDemoClick?: () => void;
}

export function AuthFrame({ label, tall = false, children, onDemoClick }: AuthFrameProps) {
  const h = tall ? LAYOUT.heightTall : LAYOUT.heightShort;

  // Auth surface is locked to light mode. Force the design-system body
  // class for the duration of the mount so var(--canvas)/var(--ink)/etc.
  // resolve to the light palette regardless of the user's saved theme.
  //
  // On unmount, snapshot whichever mode class was on the body BEFORE we
  // touched it and put exactly that back — never leave the body with no
  // mode class, or every CSS var falls back to undefined and the whole
  // dashboard renders unstyled (the "glitched login → light dashboard"
  // bug). If the prior state had no class either, leave it alone.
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

  // Mobile-first SSR-safe: assume narrow until mount confirms otherwise.
  const [isWide, setIsWide] = React.useState<boolean>(false);

  React.useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mql = window.matchMedia('(min-width: 1100px)');
    const handle = (e: MediaQueryListEvent | MediaQueryList) => setIsWide(e.matches);
    handle(mql);
    if (typeof mql.addEventListener === 'function') {
      mql.addEventListener('change', handle as (e: MediaQueryListEvent) => void);
      return () => mql.removeEventListener('change', handle as (e: MediaQueryListEvent) => void);
    }
    // Safari fallback
    mql.addListener(handle as (e: MediaQueryListEvent) => void);
    return () => mql.removeListener(handle as (e: MediaQueryListEvent) => void);
  }, []);

  // Wide: fill the viewport, keep the locked column ratio.
  // Narrow: form-only fallback per the handoff spec.
  const outerStyle: React.CSSProperties = isWide
    ? {
        position: 'relative', width: '100%', height: '100vh', minHeight: h, overflow: 'hidden',
        background: COLOR.canvas, color: COLOR.ink,
        fontFamily: FONT.sans,
        display: 'grid', gridTemplateColumns: LAYOUT.splitColumns,
      }
    : {
        position: 'relative', width: '100%', height: '100vh', minHeight: h, overflow: 'hidden',
        background: COLOR.canvas, color: COLOR.ink,
        fontFamily: FONT.sans,
        display: 'grid', gridTemplateColumns: '1fr',
      };

  const rightPaneFormPadX = isWide ? LAYOUT.formPadX : 24;

  return (
    <div data-screen-label={label} style={outerStyle}>
      {/* LEFT — Stage (hidden on narrow viewports).
          Three rows:
            - top:    lockup, left-aligned in the gutter
            - middle: briefing card + module strip + demo CTA, centered and scaled up
            - bottom: tagline + compliance line, left-aligned in the gutter
       */}
      {isWide ? (
        <div style={{
          position: 'relative', overflow: 'hidden',
          borderRight: `1px solid ${COLOR.hairline}`,
          background: COLOR.stageGrad,
          display: 'grid',
          gridTemplateRows: 'auto 1fr auto',
          padding: LAYOUT.framePad,
        }}>
          {/* Ambient glow background — pulled toward warm white with deeper
              teal/rose tints for AAA contrast on light mode. */}
          <div style={{
            position: 'absolute', inset: 0, pointerEvents: 'none',
            background:
              `radial-gradient(900px 600px at 18% 32%, rgba(0,139,130,0.16), transparent 60%),
               radial-gradient(700px 500px at 82% 78%, rgba(224,23,102,0.10), transparent 65%),
               radial-gradient(1200px 800px at 50% 100%, rgba(12,26,42,0.05), transparent 70%)`,
          }} />

          {/* Top — lockup, left-aligned. Sized up + animated so the brand
              reads as the hero of the stage, layered on top of the existing
              ambient glows (not replacing them). */}
          <div style={{ position: 'relative', zIndex: 2 }}>
            <AuthLockup accent={ROLE.logo} size="lg" animated />
          </div>

          {/* Middle — briefing card + module strip + demo CTA, centered. */}
          <div style={{
            position: 'relative', zIndex: 2,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            width: '100%',
          }}>
            <div style={{ width: '100%', maxWidth: 720 }}>
              <LiveProductStage
                accent={ROLE.eyebrow}
                indicator={ROLE.indicator}
                showDemo
                onDemoClick={onDemoClick}
              />
            </div>
          </div>

          {/* Bottom — tagline + compliance line, left-aligned */}
          <div style={{ position: 'relative', zIndex: 2, display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div style={{
              fontFamily: FONT.sans,
              fontSize: 22, fontWeight: 600, letterSpacing: '-0.015em',
              lineHeight: 1.3, color: COLOR.ink, maxWidth: 480,
            }}>
              One signal. Every channel. Every facility.
            </div>
            <div style={{
              display: 'flex', alignItems: 'center', gap: 12,
              fontFamily: FONT.mono,
              fontSize: 10.5, fontWeight: 700, letterSpacing: '0.18em',
              textTransform: 'uppercase', color: COLOR.inkMute,
            }}>
              <span style={{ width: 24, height: 1, background: ROLE.indicator }} />
              HIPAA · SOC 2 Type II
            </div>
          </div>
        </div>
      ) : null}

      {/* RIGHT — Form pane (light gradient + grain) */}
      <div style={{
        position: 'relative', overflow: 'hidden',
        width: isWide ? undefined : '100%',
        display: 'flex', flexDirection: 'column', justifyContent: 'center',
        background: 'linear-gradient(135deg, #ffffff 0%, #f2f7fb 50%, #e8f1f6 100%)',
      }}>
        {/* Color tint — soft teal pulled in from the bottom-right */}
        <div style={{
          position: 'absolute', inset: 0, pointerEvents: 'none',
          background: 'radial-gradient(ellipse 80% 50% at 80% 110%, rgba(0,139,130,0.14), transparent 70%)',
        }} />
        {/* SVG grain — subtle, multiply blends well on light surfaces */}
        <svg style={{
          position: 'absolute', inset: 0, width: '100%', height: '100%',
          pointerEvents: 'none', opacity: 0.10, mixBlendMode: 'multiply',
        }}>
          <filter id="auth-grain">
            <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves={2} seed={3} stitchTiles="stitch" />
            <feColorMatrix values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 0.5 0" />
          </filter>
          <rect width="100%" height="100%" filter="url(#auth-grain)" />
        </svg>
        <div style={{
          flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center',
          padding: `40px ${rightPaneFormPadX}px`, position: 'relative', zIndex: 2,
        }}>
          {children}
        </div>
      </div>
    </div>
  );
}

export default AuthFrame;
