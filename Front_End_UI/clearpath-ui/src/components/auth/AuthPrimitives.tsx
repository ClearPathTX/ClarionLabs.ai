import React from 'react';
import { FONT, useAuthPalette } from '../../lib/clarion-tokens';
import { validatePassword } from '../../lib/passwordValidation';

/* ============================================================
 * ClarionLabs Auth · Form Primitives
 * ------------------------------------------------------------
 * Field, Input, Button, Eyebrow, Divider, PasswordRules, and a
 * minimal stroked icon set scoped to what auth needs. Theme is
 * locked to LIGHT mode for the auth surface — see lib/clarion-tokens
 * (COLOR_AUTH/ROLE_AUTH) for the active palette. Re-flipping is a
 * one-line change in tokens, not a sweep here.
 * ============================================================ */

export type IconName =
  | 'mail'
  | 'lock'
  | 'user'
  | 'building'
  | 'arrow-right'
  | 'play'
  | 'shield-check'
  | 'key';

const iconBase = (size: number, stroke: string) => ({
  width: size, height: size, viewBox: '0 0 24 24',
  fill: 'none', stroke, strokeWidth: 2,
  strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const,
  style: { display: 'inline-block', flexShrink: 0 },
});

export interface IconProps {
  name: IconName;
  size?: number;
  color?: string;
}

export function Icon({ name, size = 16, color = 'currentColor' }: IconProps) {
  const p = iconBase(size, color);
  switch (name) {
    case 'mail':         return (<svg {...p}><path d="M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z" /><polyline points="22,6 12,13 2,6" /></svg>);
    case 'lock':         return (<svg {...p}><rect x="3" y="11" width="18" height="11" rx="2" ry="2" /><path d="M7 11V7a5 5 0 0 1 10 0v4" /></svg>);
    case 'user':         return (<svg {...p}><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" /><circle cx="12" cy="7" r="4" /></svg>);
    case 'building':     return (<svg {...p}><path d="M6 22V4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v18Z" /><path d="M6 12h12" /><path d="M6 6h12" /><path d="M6 18h12" /></svg>);
    case 'arrow-right':  return (<svg {...p}><line x1="5" y1="12" x2="19" y2="12" /><polyline points="12,5 19,12 12,19" /></svg>);
    case 'play':         return (<svg {...p}><circle cx="12" cy="12" r="10" /><polygon points="10,8 16,12 10,16 10,8" fill={color} stroke="none" /></svg>);
    case 'shield-check': return (<svg {...p}><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" /><polyline points="9,12 11,14 15,10" /></svg>);
    case 'key':          return (<svg {...p}><circle cx="7" cy="15" r="4" /><path d="M21 2l-9.6 9.6" /><path d="M15.5 7.5l3 3L22 7l-3-3" /></svg>);
    default: return null;
  }
}

/* ──────────────────────────────────────────────────────────── */
export interface FieldProps {
  label: string;
  hint?: React.ReactNode;
  children: React.ReactNode;
  side?: React.ReactNode;
}

export function Field({ label, hint, children, side }: FieldProps) {
  const { COLOR } = useAuthPalette();
  return (
    <label style={{ display: 'flex', flexDirection: 'column', gap: 9, width: '100%' }}>
      <span style={{
        display: 'flex', justifyContent: 'space-between', alignItems: 'baseline',
        fontFamily: FONT.sans,
        fontSize: 12, fontWeight: 600, letterSpacing: '0.02em',
        color: COLOR.ink, lineHeight: 1.2,
      }}>
        <span>{label}</span>
        {side ? <span style={{ color: COLOR.inkMute, fontSize: 11, fontWeight: 500 }}>{side}</span> : null}
      </span>
      {children}
      {hint ? <span style={{ fontSize: 11, color: COLOR.inkMute, lineHeight: 1.5 }}>{hint}</span> : null}
    </label>
  );
}

export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  icon?: IconName;
  accent?: string;
}

export function Input({ icon, accent: accentProp, ...rest }: InputProps) {
  const { COLOR, ROLE } = useAuthPalette();
  const accent = accentProp ?? ROLE.focus;
  const [focused, setFocused] = React.useState(false);
  const padY = 'clamp(9px, 0.95vw, 13px)';
  const padX = 'clamp(11px, 1vw, 14px)';
  const padL = icon ? `calc(${padX} + 22px)` : padX;
  return (
    <div style={{ position: 'relative', width: '100%' }}>
      {icon ? (
        <span style={{
          position: 'absolute', left: padX, top: '50%', transform: 'translateY(-50%)',
          color: focused ? accent : COLOR.inkMute, transition: '160ms',
          display: 'inline-flex', width: 14, height: 14,
        }}>
          <Icon name={icon} size={14} color={focused ? accent : COLOR.inkMute} />
        </span>
      ) : null}
      <input
        onFocus={() => setFocused(true)} onBlur={() => setFocused(false)}
        {...rest}
        style={{
          width: '100%', boxSizing: 'border-box',
          padding: `${padY} ${padX} ${padY} ${padL}`,
          background: COLOR.inputBg, color: COLOR.ink,
          border: `1px solid ${focused ? accent : COLOR.hairline}`,
          borderRadius: 10,
          fontFamily: FONT.sans,
          fontSize: 'clamp(13px, 1vw, 14px)', fontWeight: 400, letterSpacing: '-0.005em',
          outline: 'none',
          boxShadow: focused
            ? `0 0 0 4px ${accent === COLOR.rose ? 'rgba(224,23,102,0.15)' : 'rgba(0,139,130,0.15)'}`
            : 'inset 0 1px 0 rgba(255,255,255,0.6)',
          transition: '160ms ease',
        }}
      />
    </div>
  );
}

export interface BtnProps {
  kind?: 'primary' | 'secondary';
  children: React.ReactNode;
  accent?: string;
  iconRight?: IconName;
  full?: boolean;
  type?: 'button' | 'submit';
  onClick?: () => void;
}

export function Btn({
  kind = 'primary', children, accent: accentProp,
  iconRight, full, type = 'button', onClick,
}: BtnProps) {
  const { COLOR, ROLE } = useAuthPalette();
  const accent = accentProp ?? ROLE.primaryCta;
  const padY = 'clamp(10px, 1vw, 14px)';
  const padX = 'clamp(14px, 1.6vw, 22px)';
  const inkOnAccent = accent === COLOR.rose ? COLOR.inkOnRose : COLOR.inkOnTeal;
  const base: React.CSSProperties = {
    display: 'inline-flex', alignItems: 'center', justifyContent: 'center', gap: 10,
    padding: `${padY} ${padX}`, borderRadius: 10,
    fontFamily: FONT.sans, fontSize: 'clamp(13px, 1vw, 14px)', fontWeight: 600,
    letterSpacing: '-0.005em', cursor: 'pointer', border: 'none', transition: '160ms ease',
    width: full ? '100%' : 'auto', boxSizing: 'border-box',
  };
  const variants: Record<'primary' | 'secondary', React.CSSProperties> = {
    primary:   { background: accent, color: inkOnAccent },
    secondary: { background: 'transparent', color: COLOR.ink, border: `1px solid ${COLOR.divider}` },
  };
  return (
    <button type={type} onClick={onClick}
      style={{ ...base, ...variants[kind] }}
      onMouseEnter={(e) => { if (kind === 'primary') (e.currentTarget as HTMLButtonElement).style.filter = 'brightness(1.08)'; }}
      onMouseLeave={(e) => { (e.currentTarget as HTMLButtonElement).style.filter = 'none'; }}
    >
      <span>{children}</span>
      {iconRight ? <Icon name={iconRight} size={15} color={kind === 'primary' ? inkOnAccent : COLOR.ink} /> : null}
    </button>
  );
}

export interface EyebrowProps {
  accent?: string;
  children: React.ReactNode;
  dot?: boolean;
}

export function Eyebrow({ accent: accentProp, children, dot = true }: EyebrowProps) {
  const { ROLE } = useAuthPalette();
  const accent = accentProp ?? ROLE.eyebrow;
  return (
    <div style={{
      display: 'inline-flex', alignItems: 'center', gap: 10,
      fontFamily: FONT.mono,
      fontSize: 10.5, fontWeight: 700, letterSpacing: '0.22em',
      textTransform: 'uppercase', color: accent,
    }}>
      {dot ? <span style={{
        width: 6, height: 6, borderRadius: '50%', background: accent,
        boxShadow: `0 0 10px ${accent}`,
        animation: 'auth-pulse 2.4s infinite ease-in-out',
      }} /> : null}
      {children}
    </div>
  );
}

export interface PasswordRulesProps {
  value?: string;
  accent?: string;
}

/* Live password rules — checkmarks fill as each rule is met. Rules
 * come from lib/passwordValidation so the widget can't drift away
 * from the validator the form actually submits against (which itself
 * mirrors the backend password_validation.py). */
export function PasswordRules({ value = '', accent: accentProp }: PasswordRulesProps) {
  const { COLOR, ROLE } = useAuthPalette();
  const accent = accentProp ?? ROLE.primaryCta;
  const rules = validatePassword(value).checks.map((c, i) => ({
    id: String(i),
    label: c.label,
    pass: c.met,
  }));
  const inkOnAccent = accent === COLOR.rose ? COLOR.inkOnRose : COLOR.inkOnTeal;
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 14, marginTop: 2 }}>
      {rules.map((r) => (
        <span key={r.id} style={{
          display: 'inline-flex', alignItems: 'center', gap: 6,
          fontSize: 11.5, lineHeight: 1.2,
          color: r.pass ? accent : COLOR.inkMute,
          transition: 'color 200ms ease',
        }}>
          <span style={{
            width: 14, height: 14, borderRadius: '50%',
            border: `1.5px solid ${r.pass ? accent : COLOR.divider}`,
            background: r.pass ? accent : 'transparent',
            display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
            transition: '200ms ease', flexShrink: 0,
          }}>
            {r.pass ? (
              <svg width="9" height="9" viewBox="0 0 24 24" fill="none"
                stroke={inkOnAccent}
                strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round">
                <polyline points="5,12 10,17 19,7" />
              </svg>
            ) : null}
          </span>
          {r.label}
        </span>
      ))}
    </div>
  );
}
