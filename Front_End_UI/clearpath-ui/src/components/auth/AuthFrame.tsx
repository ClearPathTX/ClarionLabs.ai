import React from 'react';
import { FONT, LAYOUT, useAuthPalette } from '../../lib/clarion-tokens';
import { useTheme } from '../../context/ThemeContext';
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
  const { COLOR, ROLE } = useAuthPalette();
  const { theme } = useTheme();
  const isDark = theme === 'dark';
  // `tall` is retained for caller compatibility; LAYOUT.heightShort/Tall
  // are no longer applied as `min-height` because that forced page-level
  // scroll on 13" laptops (762px viewport vs. 820/920 floor). Inner panes
  // get `overflow: auto` instead so content can scroll within if needed.
  void tall;

  // Per-theme atmospheric values. Halos are tuned a bit hotter on dark
  // canvas (the absorbing navy needs more lift than the bright canvas
  // does) and the grain flips polarity so the multiply→screen swap
  // keeps it visible in both modes.
  const stageHalos = isDark
    ? `radial-gradient(900px 600px at 18% 32%, rgba(0,195,180,0.20), transparent 60%),
       radial-gradient(700px 500px at 82% 78%, rgba(255,71,137,0.15), transparent 65%),
       radial-gradient(1200px 800px at 50% 100%, rgba(0,195,180,0.08), transparent 70%)`
    : `radial-gradient(900px 600px at 18% 32%, rgba(0,139,130,0.16), transparent 60%),
       radial-gradient(700px 500px at 82% 78%, rgba(224,23,102,0.10), transparent 65%),
       radial-gradient(1200px 800px at 50% 100%, rgba(12,26,42,0.05), transparent 70%)`;

  const formPaneBg = isDark
    ? 'linear-gradient(135deg, #060d1a 0%, #0d1d35 50%, #060d1a 100%)'
    : 'linear-gradient(135deg, #ffffff 0%, #f2f7fb 50%, #e8f1f6 100%)';

  const formPaneTint = isDark
    ? 'radial-gradient(ellipse 80% 50% at 80% 110%, rgba(0,195,180,0.12), transparent 70%)'
    : 'radial-gradient(ellipse 80% 50% at 80% 110%, rgba(0,139,130,0.14), transparent 70%)';

  // Theme is now global — ThemeContext owns the body class and the auth
  // surface follows along. The auth palette (COLOR/ROLE) is wired through
  // useAuthPalette() inside the components below so colors flip with the
  // user's saved theme.

  // Mobile-first SSR-safe: assume narrow until mount confirms otherwise.
  const [isWide, setIsWide] = React.useState<boolean>(false);
  // Compact = stage IS visible (≥1100) but viewport is tight (≤1280 wide
  // OR ≤800 tall). Tightens internal padding, font sizes, and chart heights
  // so the split-screen comfortably fits on a 13" laptop without scroll.
  const [isCompact, setIsCompact] = React.useState<boolean>(false);

  React.useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mqlWide = window.matchMedia('(min-width: 1100px)');
    const mqlCompact = window.matchMedia('(max-width: 1280px), (max-height: 800px)');
    const handleWide = (e: MediaQueryListEvent | MediaQueryList) => setIsWide(e.matches);
    const handleCompact = (e: MediaQueryListEvent | MediaQueryList) => setIsCompact(e.matches);
    handleWide(mqlWide);
    handleCompact(mqlCompact);
    const add = (mql: MediaQueryList, fn: (e: MediaQueryListEvent) => void) => {
      if (typeof mql.addEventListener === 'function') mql.addEventListener('change', fn);
      else mql.addListener(fn);
    };
    const rm = (mql: MediaQueryList, fn: (e: MediaQueryListEvent) => void) => {
      if (typeof mql.removeEventListener === 'function') mql.removeEventListener('change', fn);
      else mql.removeListener(fn);
    };
    add(mqlWide, handleWide as (e: MediaQueryListEvent) => void);
    add(mqlCompact, handleCompact as (e: MediaQueryListEvent) => void);
    return () => {
      rm(mqlWide, handleWide as (e: MediaQueryListEvent) => void);
      rm(mqlCompact, handleCompact as (e: MediaQueryListEvent) => void);
    };
  }, []);

  // Wide: split-screen. Narrow: form-only fallback. minHeight removed —
  // the inner panes get overflow:auto instead so they scroll independently
  // if a particular form happens to exceed the viewport.
  const outerStyle: React.CSSProperties = isWide
    ? {
        position: 'relative', width: '100%', height: '100vh', overflow: 'hidden',
        background: COLOR.canvas, color: COLOR.ink,
        fontFamily: FONT.sans,
        display: 'grid', gridTemplateColumns: LAYOUT.splitColumns,
      }
    : {
        position: 'relative', width: '100%', minHeight: '100vh', overflow: 'visible',
        background: COLOR.canvas, color: COLOR.ink,
        fontFamily: FONT.sans,
        display: 'grid', gridTemplateColumns: '1fr',
      };

  const framePad = isCompact ? 20 : LAYOUT.framePad;
  const rightPaneFormPadX = isWide ? (isCompact ? 32 : LAYOUT.formPadX) : 24;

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
          position: 'relative', overflow: 'auto',
          borderRight: `1px solid ${COLOR.hairline}`,
          background: COLOR.stageGrad,
          display: 'grid',
          gridTemplateRows: 'auto 1fr auto',
          padding: framePad,
          gap: isCompact ? 12 : 0,
        }}>
          {/* Ambient glow background — three radial halos along a
              diagonal. Tuned per-theme so warmth reads correctly on
              both canvases (light: deeper accents for AAA contrast;
              dark: hotter alpha so the navy doesn't absorb them). */}
          <div style={{
            position: 'absolute', inset: 0, pointerEvents: 'none',
            background: stageHalos,
          }} />

          {/* Top — lockup, left-aligned. `sm` size in compact mode so the
              brand doesn't dominate cramped 13" stages. */}
          <div style={{ position: 'relative', zIndex: 2 }}>
            <AuthLockup accent={ROLE.logo} size={isCompact ? 'sm' : 'md'} animated />
          </div>

          {/* Middle — briefing card + module strip + demo CTA, centered. */}
          <div style={{
            position: 'relative', zIndex: 2,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            width: '100%',
            minHeight: 0,
          }}>
            <div style={{ width: '100%', maxWidth: isCompact ? 560 : 720 }}>
              <LiveProductStage
                accent={ROLE.eyebrow}
                indicator={ROLE.indicator}
                showDemo
                onDemoClick={onDemoClick}
                compact={isCompact}
              />
            </div>
          </div>

          {/* Bottom — tagline + compliance line, left-aligned */}
          <div style={{ position: 'relative', zIndex: 2, display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div style={{
              fontFamily: FONT.sans,
              fontSize: 'clamp(16px, 1.6vw, 22px)', fontWeight: 600, letterSpacing: '-0.015em',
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

      {/* RIGHT — Form pane. Gradient + tint flip per theme; grain
          polarity flips too (black/multiply on light → white/screen
          on dark) so the texture stays visible in both modes.
          overflow:auto so a tall form scrolls inside the pane rather
          than pushing the page below the fold. */}
      <div style={{
        position: 'relative', overflow: 'auto',
        width: isWide ? undefined : '100%',
        display: 'flex', flexDirection: 'column', justifyContent: 'center',
        background: formPaneBg,
      }}>
        {/* Color tint — soft teal pulled in from the bottom-right */}
        <div style={{
          position: 'absolute', inset: 0, pointerEvents: 'none',
          background: formPaneTint,
        }} />
        {/* SVG grain — black/multiply on light, white/screen on dark
            so the texture remains a subtle warming layer in both modes
            instead of disappearing or over-darkening on the navy. */}
        <svg style={{
          position: 'absolute', inset: 0, width: '100%', height: '100%',
          pointerEvents: 'none',
          opacity: isDark ? 0.06 : 0.10,
          mixBlendMode: isDark ? 'screen' : 'multiply',
        }}>
          <filter id="auth-grain">
            <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves={2} seed={3} stitchTiles="stitch" />
            {isDark
              ? <feColorMatrix values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 0.5 0" />
              : <feColorMatrix values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 0.5 0" />}
          </filter>
          <rect width="100%" height="100%" filter="url(#auth-grain)" />
        </svg>
        <div style={{
          flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center',
          padding: `clamp(16px, 2vw, 36px) ${rightPaneFormPadX}px`, position: 'relative', zIndex: 2,
        }}>
          {children}
        </div>
      </div>
    </div>
  );
}

export default AuthFrame;
