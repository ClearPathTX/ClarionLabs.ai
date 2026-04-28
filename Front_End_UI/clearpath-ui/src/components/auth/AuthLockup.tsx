import { COLOR, ROLE, FONT } from '../../lib/clarion-tokens';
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
}

export function AuthLockup({ accent = ROLE.logo, size = 'md' }: AuthLockupProps) {
  const markSize = size === 'sm' ? 36 : size === 'lg' ? 88 : 56;
  const wmSize   = size === 'sm' ? 22 : size === 'lg' ? 56 : 36;
  const tagline = 'AI for Behavioral Health Marketing';
  const taglineIndent = wmSize * 0.1;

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
        }} />
        <span style={{
          position: 'absolute', left: '50%', bottom: 0,
          transform: 'translateX(-50%)',
          width: stemW, height: stemH,
          background: accent, borderRadius: stemW * 0.15,
        }} />
      </span>
    );
  };

  return (
    <div style={{ display: 'inline-flex', alignItems: 'center', gap: markSize * 0.36 }}>
      <LensMark ink={COLOR.ink} accent={accent} size={markSize} />
      <span style={{
        position: 'relative',
        fontFamily: FONT.sans,
        fontSize: wmSize, fontWeight: 700,
        letterSpacing: '-0.035em',
        color: COLOR.ink, lineHeight: 1, whiteSpace: 'nowrap',
        display: 'inline-block',
      }}>
        <span style={{ display: 'inline-block', lineHeight: 1 }}>
          Cl<span style={{ color: accent }}>a</span>r<SoloI emSize={wmSize} />on<span style={{ color: accent }}>Labs</span>
        </span>
        <span style={{
          position: 'absolute', top: '100%', left: taglineIndent,
          marginTop: wmSize * 0.12,
          fontFamily: FONT.sans,
          fontSize: wmSize * 0.18, fontWeight: 500,
          letterSpacing: '0.02em',
          color: COLOR.ink, opacity: 0.62, lineHeight: 1.15,
          whiteSpace: 'nowrap',
        }}>{tagline}</span>
      </span>
    </div>
  );
}

export default AuthLockup;
