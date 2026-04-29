/* ============================================================
 * Clarion · Lens Aperture Mark (locked)
 * ------------------------------------------------------------
 * Single-export extraction of the final Clarion mark from the
 * unification explorations. Geometry is frozen:
 *
 *   - 6 blades, r = 21, one accent (rose) blade at north (index 0)
 *   - Pupil r = 5.5 (fills with ink on light surfaces, with navy
 *     on dark surfaces so it reads as a "hole")
 *   - 4 overlapping ring arcs, r = 27, stroke 6.5, graduated
 *     opacity (0.55 → 0.80 → 1.00 → 0.95) with ~15° overlap
 *     so the rounded caps stack visibly.
 *
 * Exported as window.Mark_LensAperture for consumption by the
 * brand sheet and any downstream page.
 * ============================================================ */

const Mark_LensAperture = ({ ink = '#0a1628', accent = '#ff4789', size = 64 }) => {
  // Light ink = we're rendering on a dark surface; pupil should
  // be deeper than ink so it still reads as a hole.
  const isOnDark = /^#(f|e|d)/i.test(ink) || ink === '#ffffff' || ink === 'white';
  const pupilFill = isOnDark ? '#0a1628' : ink;
  const ringStroke = ink;

  const blades = [];
  const cx = 32, cy = 32, r = 21, n = 6;
  const rotate = 0;
  const accentIndex = 0;
  const inset = 0;
  for (let i = 0; i < n; i++) {
    const a0 = (i / n) * Math.PI * 2 + rotate - Math.PI / 2;
    const a1 = ((i + 1) / n) * Math.PI * 2 + rotate - Math.PI / 2;
    const x0 = cx + Math.cos(a0) * r;
    const y0 = cy + Math.sin(a0) * r;
    const x1 = cx + Math.cos(a1) * r;
    const y1 = cy + Math.sin(a1) * r;
    const am = (a0 + a1) / 2;
    const ix = cx + Math.cos(am) * inset;
    const iy = cy + Math.sin(am) * inset;
    const isAccent = i === accentIndex;
    const op = isAccent ? 1 : 0.9 - (i % 2) * 0.18;
    blades.push(
      <path
        key={i}
        d={`M ${ix.toFixed(2)} ${iy.toFixed(2)} L ${x0.toFixed(2)} ${y0.toFixed(2)} L ${x1.toFixed(2)} ${y1.toFixed(2)} Z`}
        fill={isAccent ? accent : ink}
        opacity={op}
      />
    );
  }
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} xmlns="http://www.w3.org/2000/svg" style={{ display: 'block' }}>
      {/* 4 overlapping ring arcs with rounded caps and graduated opacity */}
      <g fill="none" stroke={ringStroke} strokeWidth="6.5" strokeLinecap="round">
        <path d="M 25.0 5.91 A 27 27 0 0 1 58.1 39.0" opacity="0.55" />
        <path d="M 58.1 25.0 A 27 27 0 0 1 25.0 58.1" opacity="0.80" />
        <path d="M 39.0 58.1 A 27 27 0 0 1 5.92 25.0" opacity="1.00" />
        <path d="M 5.92 39.0 A 27 27 0 0 1 39.0 5.91" opacity="0.95" />
      </g>
      {blades}
      <circle cx="32" cy="32" r="5.5" fill={pupilFill} />
    </svg>
  );
};

Object.assign(window, { Mark_LensAperture });
