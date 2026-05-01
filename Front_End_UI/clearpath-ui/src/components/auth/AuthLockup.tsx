import { FONT, useAuthPalette } from '../../lib/clarion-tokens';
import { LensMark } from './LensMark';

/* ============================================================
 * ClarionLabs · Auth Lockup
 * ------------------------------------------------------------
 * Lens mark + "ClarionLabs" wordmark with tagline. Single-accent
 * spec — the accent color is applied identically to:
 *   - the mark's accent blade
 *   - the "a" letterform in "Clarion"
 *   - the dot of the "i"
 *   - the stem of the "i"
 *   - "Labs"
 *
 * The wordmark "i" is rendered as a custom two-piece glyph
 * (dot + stem) so the accent applies uniformly. Inter at this
 * size has a tighter dot than we want, so the manual treatment
 * is intentional.
 *
 * Props:
 *   accent — single accent color (defaults to ROLE.logo = rose)
 *   size   — 'sm' | 'md' | 'lg'
 * ============================================================ */
export interface AuthLockupProps {
  accent?: string;
  size?: 'sm' | 'md' | 'lg';
  /** When true, the lens iris rotates, the accent blade pulses, and the
   *  wordmark + halo run an entrance animation. Used on the auth stage. */
  animated?: boolean;
  /** Optional override for the tagline-to-wordmark size ratio. Default
   *  is 0.30 — bigger than the original 0.18 (which was anemic) and the
   *  v2.3a 0.22 (still small in chrome). Drop to 0.18 to restore the
   *  legacy auth-page scale. Pass null/0 to hide the tagline entirely
   *  (e.g. for ultra-compact headers). */
  taglineScale?: number | null;
  /** Override the ink color (mark fill + wordmark color). Defaults to
   *  the design-system COLOR.ink, which is hardcoded white (the auth
   *  page sits on a dark stage). Pass `var(--ink)` from a theme-aware
   *  caller to follow light/dark mode automatically. */
  ink?: string;
}

export function AuthLockup({
  accent: accentProp,
  size = 'md',
  animated = false,
  taglineScale = 0.30,
  ink: inkProp,
}: AuthLockupProps) {
  const { COLOR, ROLE } = useAuthPalette();
  const accent = accentProp ?? ROLE.logo;
  const ink    = inkProp    ?? COLOR.ink;
  const markSize = size === 'sm' ? 36 : size === 'lg' ? 88 : 56;
  const wmSize   = size === 'sm' ? 22 : size === 'lg' ? 56 : 36;
  const tagline = 'AI for Behavioral Health Marketing';
  const taglineIndent = wmSize * 0.1;
  const taglineFontSize = taglineScale && taglineScale > 0 ? wmSize * taglineScale : 0;
  const haloSize = markSize * 2.1;

  const accentShimmer: React.CSSProperties = animated
    ? { animation: 'auth-accent-shimmer 3.2s ease-in-out infinite' }
    : {};

  const SoloI = ({ emSize }: { emSize: number }) => {
    const stemW = emSize * 0.13;
    const stemH = emSize * 0.58;
    const dotD  = emSize * 0.19;
    const gap   = emSize * 0.08;
    return (
      <span style={{
        display: 'inline-block', position: 'relative',
        width: stemW + emSize * 0.08,
        verticalAlign: 'baseline',
        transform: `translateY(${emSize * 0.02}px)`,
      }}>
        <span style={{
          position: 'absolute', left: '50%',
          bottom: stemH + gap, transform: 'translateX(-50%)',
          width: dotD, height: dotD, borderRadius: '50%',
          background: accent,
          ...accentShimmer,
        }} />
        <span style={{
          position: 'absolute', left: '50%', bottom: 0,
          transform: 'translateX(-50%)',
          width: stemW, height: stemH,
          background: accent, borderRadius: stemW * 0.15,
          ...accentShimmer,
        }} />
      </span>
    );
  };

  return (
    <div style={{ display: 'inline-flex', alignItems: 'center', gap: markSize * 0.36 }}>
      {/* Mark + breathing halo. Halo lives behind the mark and shares the
          rose accent — sits underneath the LiveProductStage glows so the
          composition reads as one ambient system, not competing layers. */}
      <span style={{
        position: 'relative',
        display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
        width: markSize, height: markSize,
        animation: animated ? 'auth-mark-rise 900ms cubic-bezier(0.34, 1.56, 0.64, 1) both' : undefined,
      }}>
        {animated ? (
          <span aria-hidden="true" style={{
            position: 'absolute', top: '50%', left: '50%',
            width: haloSize, height: haloSize, borderRadius: '50%',
            background: `radial-gradient(circle, ${accent}33 0%, ${accent}10 45%, transparent 70%)`,
            filter: 'blur(8px)',
            transform: 'translate(-50%, -50%)',
            animation: 'auth-halo-breathe 4.8s ease-in-out infinite',
            pointerEvents: 'none',
          }} />
        ) : null}
        <LensMark ink={ink} accent={accent} size={markSize} animated={animated} />
      </span>
      <span style={{
        position: 'relative',
        fontFamily: FONT.sans,
        fontSize: wmSize, fontWeight: 700,
        letterSpacing: '-0.035em',
        color: ink, lineHeight: 1, whiteSpace: 'nowrap',
        display: 'inline-block',
        animation: animated ? 'auth-wordmark-rise 1100ms 200ms cubic-bezier(0.2, 0.8, 0.2, 1) both' : undefined,
      }}>
        <span style={{ display: 'inline-block', lineHeight: 1 }}>
          Cl<span style={{ color: accent, ...accentShimmer }}>a</span>r<SoloI emSize={wmSize} />on<span style={{ color: accent, ...accentShimmer }}>Labs</span>
        </span>
        {taglineFontSize > 0 && (
          <span style={{
            position: 'absolute', top: '100%', left: taglineIndent,
            marginTop: wmSize * 0.12,
            fontFamily: FONT.sans,
            fontSize: taglineFontSize, fontWeight: 500,
            letterSpacing: '0.02em',
            color: ink, opacity: 0.62, lineHeight: 1.15,
            whiteSpace: 'nowrap',
          }}>{tagline}</span>
        )}
      </span>
    </div>
  );
}

export default AuthLockup;
