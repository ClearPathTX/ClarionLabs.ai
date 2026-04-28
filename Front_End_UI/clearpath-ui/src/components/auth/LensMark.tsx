import React from 'react';
import { COLOR } from '../../lib/clarion-tokens';

/* ============================================================
 * ClarionLabs · Lens Aperture Mark
 * ------------------------------------------------------------
 * Geometry is FROZEN. Do not adjust blade count, ring overlap,
 * or pupil radius without sign-off from brand.
 *
 *   - 6 blades, r = 21
 *   - One accent (rose) blade at north (index 0)
 *   - Pupil r = 5.5, fills with the surface color so it reads
 *     as a physical hole, not a colored disk
 *   - 4 overlapping ring arcs, r = 27, stroke 6.5, graduated
 *     opacity (0.55 → 0.80 → 1.00 → 0.95) with ~15° overlap
 *
 * Used inside `AuthLockup` — the ClarionLabs auth wordmark
 * intentionally re-styles the wordmark glyphs so the auth
 * surface needs its own dedicated mark wrapper. For all
 * non-auth chrome use `components/brand/ClarionMark`.
 * ============================================================ */
export interface LensMarkProps {
  ink?: string;
  accent?: string;
  size?: number;
}

export function LensMark({ ink = COLOR.ink, accent = COLOR.rose, size = 64 }: LensMarkProps) {
  const isOnDark = /^#(f|e|d)/i.test(ink) || ink === '#ffffff' || ink === 'white';
  const pupilFill = isOnDark ? COLOR.canvas : ink;

  const cx = 32, cy = 32, r = 21, n = 6;
  const blades: React.ReactNode[] = [];
  for (let i = 0; i < n; i++) {
    const a0 = (i / n) * Math.PI * 2 - Math.PI / 2;
    const a1 = ((i + 1) / n) * Math.PI * 2 - Math.PI / 2;
    const x0 = cx + Math.cos(a0) * r;
    const y0 = cy + Math.sin(a0) * r;
    const x1 = cx + Math.cos(a1) * r;
    const y1 = cy + Math.sin(a1) * r;
    const isAccent = i === 0;
    const op = isAccent ? 1 : 0.9 - (i % 2) * 0.18;
    blades.push(
      <path
        key={i}
        d={`M ${cx} ${cy} L ${x0.toFixed(2)} ${y0.toFixed(2)} L ${x1.toFixed(2)} ${y1.toFixed(2)} Z`}
        fill={isAccent ? accent : ink}
        opacity={op}
      />
    );
  }

  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <g fill="none" stroke={ink} strokeWidth="6.5" strokeLinecap="round">
        <path d="M 25.0 5.91 A 27 27 0 0 1 58.1 39.0" opacity="0.55" />
        <path d="M 58.1 25.0 A 27 27 0 0 1 25.0 58.1" opacity="0.80" />
        <path d="M 39.0 58.1 A 27 27 0 0 1 5.92 25.0" opacity="1.00" />
        <path d="M 5.92 39.0 A 27 27 0 0 1 39.0 5.91" opacity="0.95" />
      </g>
      {blades}
      <circle cx={cx} cy={cy} r="5.5" fill={pupilFill} />
    </svg>
  );
}

export default LensMark;
