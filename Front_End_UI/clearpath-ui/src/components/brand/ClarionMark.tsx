import React from 'react';

/* ============================================================
 * Clarion Mark — Production React Component
 * v1.0 · Locked geometry, do not modify
 * ------------------------------------------------------------
 * Geometry:
 *   - 6 blades, r = 21, accent (rose) at index 0 (north position)
 *   - Pupil r = 5.5
 *   - 4 ring arcs, r = 27, stroke 6.5, graduated opacity
 *
 * Variants exported:
 *   <ClarionMark>           — Default. Filled blades + ring arcs.
 *   <ClarionMarkOutlined>   — Line-only. For dense UI / tags.
 *   <ClarionMarkGradient>   — Teal→rose gradient fill.
 *   <ClarionMarkKnockout>   — White mark inside a colored disc.
 *   <ClarionMarkBoot>       — Animated. Scanning rings, loop.
 *   <ClarionMarkReveal>     — Animated. One-shot brand reveal.
 *   <ClarionMarkSpin>       — Animated. Loading state.
 *
 * For ambient motion on a static mark, add className:
 *   "float-mark"      — 3s gentle Y bob
 *   "pulse-glow-mark" — 2.4s drop-shadow pulse (teal)
 *
 * All keyframes live in scripts/clarion-anim.css.
 * ============================================================ */

interface Blade {
  i: number;
  d: string;
  isAccent: boolean;
  op: number;
}

interface Ring {
  d: string;
  op: number;
}

export const CLARION_GEOMETRY: { blades: Blade[]; rings: Ring[]; cx: number; cy: number } = (() => {
  const cx = 32, cy = 32, r = 21, n = 6;
  const blades: Blade[] = [];
  for (let i = 0; i < n; i++) {
    const a0 = (i / n) * Math.PI * 2 - Math.PI / 2;
    const a1 = ((i + 1) / n) * Math.PI * 2 - Math.PI / 2;
    const x0 = cx + Math.cos(a0) * r;
    const y0 = cy + Math.sin(a0) * r;
    const x1 = cx + Math.cos(a1) * r;
    const y1 = cy + Math.sin(a1) * r;
    const isAccent = i === 0;
    const op = isAccent ? 1 : 0.9 - (i % 2) * 0.18;
    blades.push({
      i,
      d: `M ${cx} ${cy} L ${x0.toFixed(2)} ${y0.toFixed(2)} L ${x1.toFixed(2)} ${y1.toFixed(2)} Z`,
      isAccent,
      op,
    });
  }
  const rings: Ring[] = [
    { d: "M 25.0 5.91 A 27 27 0 0 1 58.1 39.0", op: 0.55 },
    { d: "M 58.1 25.0 A 27 27 0 0 1 25.0 58.1", op: 0.80 },
    { d: "M 39.0 58.1 A 27 27 0 0 1 5.92 25.0", op: 1.00 },
    { d: "M 5.92 39.0 A 27 27 0 0 1 39.0 5.91", op: 0.95 },
  ];
  return { blades, rings, cx, cy };
})();

/* ------------------------------------------------------------
 * DESIGN-SYSTEM RULE — logo polarity follows the surface:
 *   - Light mode: dark blades on light canvas (navy ink)
 *   - Dark  mode: light blades on dark  canvas (white ink)
 * The mark must NEVER be rendered with the same polarity as its
 * surface, or it disappears (white-on-white, navy-on-navy).
 *
 * The defaults below resolve to var(--ink), which the design-
 * system tokens flip per mode (#0c1a2a in light, #ffffff in
 * dark). Callers should only override `ink` for special cases
 * (e.g., knockouts, marketing hero treatments). If you find
 * yourself passing a hardcoded color, ask first whether you
 * actually want the variant to follow the theme.
 * ------------------------------------------------------------ */
interface ClarionMarkProps {
  ink?: string;
  accent?: string;
  size?: number;
  className?: string;
  style?: React.CSSProperties;
}

interface ClarionMarkKnockoutProps extends ClarionMarkProps {
  bg?: string;
  radius?: number;
}

interface ClarionMarkAnimatedProps extends ClarionMarkProps {
  replayKey?: string | number;
}

/* ------------------------------------------------------------
 * Default — filled blades + ring arcs
 * ------------------------------------------------------------ */
export const ClarionMark: React.FC<ClarionMarkProps> = ({
  ink = 'var(--ink)',
  accent = 'var(--accent-2)',
  size = 64,
  className,
  style,
}) => {
  // Pupil reads as a physical hole in the aperture — always paints the
  // current surface color so the open-center treatment matches the auth
  // lockup in both light and dark modes. Theme-aware callers pass
  // ink="var(--ink)"; the canvas token follows the same theme switch.
  const pupilFill = 'var(--canvas)';
  return (
    <svg
      viewBox="0 0 64 64"
      width={size}
      height={size}
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      style={{ display: 'block', ...style }}
    >
      <g fill="none" stroke={ink} strokeWidth="6.5" strokeLinecap="round">
        {CLARION_GEOMETRY.rings.map((r, i) => (
          <path key={i} d={r.d} opacity={r.op} />
        ))}
      </g>
      {CLARION_GEOMETRY.blades.map((b) => (
        <path
          key={b.i}
          d={b.d}
          fill={b.isAccent ? accent : ink}
          opacity={b.op}
        />
      ))}
      <circle cx="32" cy="32" r="5.5" fill={pupilFill} />
    </svg>
  );
};

/* ------------------------------------------------------------
 * Outlined — for dense UI, tags, small contexts
 * ------------------------------------------------------------ */
export const ClarionMarkOutlined: React.FC<ClarionMarkProps> = ({
  ink = 'var(--ink)',
  accent = 'var(--accent-2)',
  size = 64,
  className,
  style,
}) => (
  <svg
    viewBox="0 0 64 64"
    width={size}
    height={size}
    className={className}
    style={{ display: 'block', ...style }}
  >
    <g fill="none" stroke={ink} strokeWidth="2" strokeLinecap="round">
      {CLARION_GEOMETRY.rings.map((r, i) => (
        <path key={i} d={r.d} opacity={r.op} />
      ))}
      {CLARION_GEOMETRY.blades.map((b) => (
        <path key={b.i} d={b.d} stroke={b.isAccent ? accent : ink} opacity={b.op} />
      ))}
      <circle cx="32" cy="32" r="5.5" />
    </g>
  </svg>
);

/* ------------------------------------------------------------
 * Gradient — teal → rose. Marketing hero only.
 * ------------------------------------------------------------ */
export const ClarionMarkGradient: React.FC<ClarionMarkProps> = ({ size = 64, className, style }) => {
  const gid = `cl-grad-${Math.random().toString(36).slice(2, 8)}`;
  return (
    <svg
      viewBox="0 0 64 64"
      width={size}
      height={size}
      className={className}
      style={{ display: 'block', ...style }}
    >
      <defs>
        <linearGradient id={gid} x1="0" y1="0" x2="64" y2="64" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#00c3b4" />
          <stop offset="100%" stopColor="#ff4789" />
        </linearGradient>
      </defs>
      <g fill="none" stroke={`url(#${gid})`} strokeWidth="6.5" strokeLinecap="round">
        {CLARION_GEOMETRY.rings.map((r, i) => (
          <path key={i} d={r.d} opacity={r.op} />
        ))}
      </g>
      {CLARION_GEOMETRY.blades.map((b) => (
        <path key={b.i} d={b.d} fill={`url(#${gid})`} opacity={b.op} />
      ))}
      <circle cx="32" cy="32" r="5.5" fill="#0a1628" />
    </svg>
  );
};

/* ------------------------------------------------------------
 * Knockout — white mark inside a colored disc (favicon, app icon)
 * ------------------------------------------------------------ */
export const ClarionMarkKnockout: React.FC<ClarionMarkKnockoutProps> = ({
  bg = '#ff4789',
  ink = '#ffffff',
  accent = '#ffffff',
  size = 64,
  radius = 16,
  className,
  style,
}) => (
  <div
    className={className}
    style={{
      width: size,
      height: size,
      background: bg,
      borderRadius: radius,
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      boxShadow: 'inset 0 1px 0 rgba(255,255,255,0.15)',
      ...style,
    }}
  >
    <ClarionMark ink={ink} accent={accent} size={Math.round(size * 0.7)} />
  </div>
);

/* ------------------------------------------------------------
 * ANIMATED — Boot (rings scan, blades pop, pupil locks; infinite)
 * Use for splash / first-load. Pair with .boot-line caret if desired.
 * ------------------------------------------------------------ */
export const ClarionMarkBoot: React.FC<ClarionMarkAnimatedProps> = ({
  size = 200,
  ink = 'var(--ink)',
  accent = 'var(--accent-2)',
  replayKey = 0,
  className,
  style,
}) => (
  <svg
    viewBox="0 0 64 64"
    width={size}
    height={size}
    key={replayKey}
    className={className}
    style={{ display: 'block', overflow: 'visible', ...style }}
  >
    <g fill="none" stroke={ink} strokeWidth="6.5" strokeLinecap="round">
      {CLARION_GEOMETRY.rings.map((r, i) => (
        <path
          key={i}
          className="boot-ring"
          d={r.d}
          pathLength="35"
          strokeDasharray="35"
          style={{ animationDelay: `${i * 80}ms`, opacity: r.op }}
        />
      ))}
    </g>
    {CLARION_GEOMETRY.blades.map((b) => (
      <path
        key={b.i}
        className={`boot-blade boot-blade-${b.i}`}
        d={b.d}
        fill={b.isAccent ? accent : ink}
      />
    ))}
    <circle className="boot-pupil" cx="32" cy="32" r="5.5" fill="#0a1628" />
  </svg>
);

/* ------------------------------------------------------------
 * ANIMATED — Reveal (blades pop, pupil pops, rings draw; ONE-SHOT)
 * Use for marketing hero entrance. Bump replayKey to re-trigger.
 * ------------------------------------------------------------ */
export const ClarionMarkReveal: React.FC<ClarionMarkAnimatedProps> = ({
  size = 200,
  ink = 'var(--ink)',
  accent = 'var(--accent-2)',
  replayKey = 0,
  className,
  style,
}) => (
  <svg
    viewBox="0 0 64 64"
    width={size}
    height={size}
    key={replayKey}
    className={className}
    style={{ display: 'block', overflow: 'visible', ...style }}
  >
    {CLARION_GEOMETRY.blades.map((b) => (
      <path
        key={b.i}
        className={`reveal-blade reveal-blade-${b.i}`}
        d={b.d}
        fill={b.isAccent ? accent : ink}
        style={{ opacity: b.op }}
      />
    ))}
    <circle className="reveal-pupil" cx="32" cy="32" r="5.5" fill="var(--canvas)" />
    <g fill="none" stroke={ink} strokeWidth="6.5" strokeLinecap="round">
      {CLARION_GEOMETRY.rings.map((r, i) => (
        <path
          key={i}
          className={`reveal-ring reveal-ring-${i}`}
          d={r.d}
          pathLength="35"
          strokeDasharray="35"
        />
      ))}
    </g>
  </svg>
);

/* ------------------------------------------------------------
 * ANIMATED — Spin (each blade pops in sequence, infinite)
 * Use for loading state.
 * ------------------------------------------------------------ */
export const ClarionMarkSpin: React.FC<ClarionMarkProps> = ({
  size = 200,
  ink = 'var(--ink)',
  accent = 'var(--accent-2)',
  className,
  style,
}) => (
  <svg
    viewBox="0 0 64 64"
    width={size}
    height={size}
    className={className}
    style={{ display: 'block', overflow: 'visible', ...style }}
  >
    <g fill="none" stroke={ink} strokeWidth="6.5" strokeLinecap="round">
      {CLARION_GEOMETRY.rings.map((r, i) => (
        <path key={i} d={r.d} opacity={r.op} />
      ))}
    </g>
    {CLARION_GEOMETRY.blades.map((b) => (
      <path
        key={b.i}
        className={`spin-blade spin-blade-${b.i}`}
        d={b.d}
        fill={b.isAccent ? accent : ink}
      />
    ))}
    <circle cx="32" cy="32" r="5.5" fill="#0a1628" />
  </svg>
);

export default ClarionMark;
