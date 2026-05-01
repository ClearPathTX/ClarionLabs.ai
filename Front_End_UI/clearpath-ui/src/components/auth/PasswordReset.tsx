import React from 'react';
import { TYPE, useAuthPalette } from '../../lib/clarion-tokens';
import { AuthFrame, useAuthCompact } from './AuthFrame';
import { Field, Input, Btn, Eyebrow, Icon } from './AuthPrimitives';

/* ============================================================
 * ClarionLabs Auth · Password Reset
 * ------------------------------------------------------------
 * Recovery flow. A keyhole glyph in a tinted square anchors the
 * page; copy is short and reassuring. The shielded callout
 * directly below the actions covers the security promise — link
 * is single-use, region-locked, 15-minute TTL — without making
 * the user feel like they did something wrong.
 *
 * "Cancel" returns to sign-in; "Send reset link" is primary.
 * No "back arrow" — this is a leaf page in the auth flow, not
 * a step in a wizard.
 * ============================================================ */
export interface PasswordResetProps {
  onSubmit?: () => void;
  onCancel?: () => void;
}

export function PasswordReset({ onSubmit, onCancel }: PasswordResetProps) {
  const { COLOR, ROLE } = useAuthPalette();
  const compact = useAuthCompact();
  // Tinted halo behind the keyhole — derived from the eyebrow
  // accent so it stays visually grouped with the page chrome.
  const ringTint = ROLE.eyebrow === COLOR.rose
    ? 'rgba(224,23,102,0.10)' : 'rgba(0,139,130,0.10)';
  const ringEdge = ROLE.eyebrow === COLOR.rose
    ? 'rgba(224,23,102,0.26)' : 'rgba(0,139,130,0.26)';
  return (
    <AuthFrame label="Reset password" tall={false}>
      <div style={{ width: '100%', maxWidth: 420, display: 'flex', flexDirection: 'column', gap: compact ? 16 : 24 }}>
        <div style={{
          width: compact ? 44 : 52, height: compact ? 44 : 52, borderRadius: 14,
          background: ringTint, border: `1px solid ${ringEdge}`,
          display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
          color: ROLE.eyebrow,
        }}>
          <Icon name="key" size={compact ? 18 : 22} color={ROLE.eyebrow} />
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: compact ? 4 : 8 }}>
          <Eyebrow accent={ROLE.eyebrow}>Recovery</Eyebrow>
          <h1 style={{
            margin: 0,
            fontSize: compact ? 'clamp(20px, 2vw, 26px)' : 'clamp(22px, 2.2vw, 36px)',
            fontWeight: TYPE.h1Compact.weight,
            letterSpacing: TYPE.h1Compact.tracking, lineHeight: TYPE.h1Compact.leading,
            color: COLOR.ink,
          }}>
            Lost your way in?
          </h1>
          <p style={{
            margin: '4px 0 0',
            fontSize: TYPE.bodySm.size, color: COLOR.inkSoft, lineHeight: 1.55,
          }}>
            Enter the email tied to your ClarionLabs workspace. We'll send a one-time link that expires in 15 minutes.
          </p>
        </div>

        <form
          onSubmit={(e: React.FormEvent<HTMLFormElement>) => { e.preventDefault(); onSubmit && onSubmit(); }}
          style={{ display: 'flex', flexDirection: 'column', gap: compact ? 12 : 16 }}
        >
          <Field label="Work email">
            <Input icon="mail" type="email" name="email" autoComplete="email"
              placeholder="you@yourfacility.com" accent={ROLE.focus} />
          </Field>

          <div style={{ display: 'flex', gap: 10 }}>
            <Btn kind="secondary" onClick={onCancel}>Cancel</Btn>
            <Btn kind="primary" full accent={ROLE.primaryCta} type="submit" iconRight="arrow-right">
              Send reset link
            </Btn>
          </div>

          <div style={{
            display: 'flex', alignItems: 'flex-start', gap: 10,
            padding: 14, borderRadius: 10,
            background: COLOR.cardBg,
            border: `1px solid ${COLOR.hairline}`,
            fontSize: 12, color: COLOR.inkMute, lineHeight: 1.55,
          }}>
            <span style={{
              color: ROLE.indicator, flexShrink: 0, marginTop: 2, display: 'inline-flex',
            }}>
              <Icon name="shield-check" size={14} color={ROLE.indicator} />
            </span>
            <span>Reset links are single-use, region-locked, and expire in 15 minutes. We'll never email you a password.</span>
          </div>
        </form>
      </div>
    </AuthFrame>
  );
}

export default PasswordReset;
