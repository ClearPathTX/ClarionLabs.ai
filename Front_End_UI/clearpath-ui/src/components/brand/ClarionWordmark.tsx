import React from 'react';
import { ClarionMark } from './ClarionMark';

/* ============================================================
 * Clarion Wordmark — Production React Component
 * v1.0 · Locked
 * ------------------------------------------------------------
 * The locked production wordmark is "Clarion." — Inter Bold,
 * letter-spacing -0.035em, with a rose period.
 *
 * Variants:
 *   <ClarionWordmark>      — Default: Clarion.
 *   <ClarionLockup>        — Mark + wordmark, horizontal.
 *
 * Both respect mode tokens; pass `ink` to override.
 * ============================================================ */

interface ClarionWordmarkProps {
  ink?: string;
  accent?: string;
  size?: number;
  showPeriod?: boolean;
  className?: string;
  style?: React.CSSProperties;
}

interface ClarionLockupProps {
  ink?: string;
  accent?: string;
  markSize?: number;
  wordSize?: number;
  gap?: number;
  showPeriod?: boolean;
  className?: string;
  style?: React.CSSProperties;
}

export const ClarionWordmark: React.FC<ClarionWordmarkProps> = ({
  ink,
  accent = '#ff4789',
  size = 56,
  showPeriod = true,
  className,
  style,
}) => {
  const color = ink || 'currentColor';
  return (
    <span
      className={className}
      style={{
        fontFamily: "'Inter', system-ui, -apple-system, sans-serif",
        fontSize: size,
        fontWeight: 700,
        letterSpacing: '-0.035em',
        color,
        lineHeight: 1,
        whiteSpace: 'nowrap',
        display: 'inline-flex',
        alignItems: 'baseline',
        ...style,
      }}
    >
      Clarion
      {showPeriod && (
        <span style={{ color: accent }}>.</span>
      )}
    </span>
  );
};

export const ClarionLockup: React.FC<ClarionLockupProps> = ({
  ink,
  accent = '#ff4789',
  markSize = 48,
  wordSize = 48,
  gap = 18,
  showPeriod = true,
  className,
  style,
}) => {
  const color = ink || 'currentColor';
  return (
    <span
      className={className}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap,
        ...style,
      }}
    >
      <ClarionMark
        ink={color === 'currentColor' ? '#ffffff' : color}
        accent={accent}
        size={markSize}
      />
      <ClarionWordmark
        ink={color}
        accent={accent}
        size={wordSize}
        showPeriod={showPeriod}
      />
    </span>
  );
};

export default ClarionWordmark;
