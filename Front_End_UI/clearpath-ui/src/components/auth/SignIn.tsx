import React from 'react';
import { TYPE, useAuthPalette } from '../../lib/clarion-tokens';
import { AuthFrame, useAuthCompact } from './AuthFrame';
import { Field, Input, Btn, Eyebrow } from './AuthPrimitives';

/* ============================================================
 * ClarionLabs Auth · Sign In
 * ------------------------------------------------------------
 * Returning user. Form sits on the right, briefing card on the
 * left answers "what's waiting for me?". Single primary action.
 * "Forgot?" rides inline on the password field. New-user link
 * lives below the divider hairline.
 * ============================================================ */
export interface SignInProps {
  onForgotClick?: () => void;
  onSubmit?: () => void;
  onCreateAccount?: () => void;
  onDemoClick?: () => void;
}

export function SignIn({ onForgotClick, onSubmit, onCreateAccount, onDemoClick }: SignInProps) {
  const { COLOR, ROLE } = useAuthPalette();
  const compact = useAuthCompact();
  return (
    <AuthFrame label="Sign in" tall={false} onDemoClick={onDemoClick}>
      <div style={{ width: '100%', maxWidth: 420, display: 'flex', flexDirection: 'column', gap: compact ? 18 : 28 }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: compact ? 4 : 8 }}>
          <Eyebrow accent={ROLE.eyebrow}>Sign in</Eyebrow>
          <h1 style={{
            margin: 0,
            fontSize: compact ? 'clamp(22px, 2.2vw, 28px)' : 'clamp(24px, 2.4vw, 38px)',
            fontWeight: TYPE.h1.weight,
            letterSpacing: TYPE.h1.tracking, lineHeight: TYPE.h1.leading,
            color: COLOR.ink,
          }}>
            Three things moved<br />while you were out.
          </h1>
          <p style={{
            margin: '4px 0 0',
            fontSize: TYPE.body.size, color: COLOR.inkSoft, lineHeight: TYPE.body.leading,
          }}>
            Your briefing is on the left. Step back in to act on it.
          </p>
        </div>

        <form
          onSubmit={(e: React.FormEvent<HTMLFormElement>) => { e.preventDefault(); onSubmit && onSubmit(); }}
          style={{ display: 'flex', flexDirection: 'column', gap: compact ? 12 : 18 }}
        >
          <Field label="Work email">
            <Input icon="mail" type="email" name="email" autoComplete="email"
              placeholder="you@yourfacility.com" accent={ROLE.focus} />
          </Field>

          <Field
            label="Password"
            side={
              <a onClick={(e: React.MouseEvent<HTMLAnchorElement>) => { e.preventDefault(); onForgotClick && onForgotClick(); }}
                style={{ color: ROLE.link, textDecoration: 'none', fontWeight: 600, cursor: 'pointer' }}>
                Forgot?
              </a>
            }
          >
            <Input icon="lock" type="password" name="password" autoComplete="current-password"
              placeholder="••••••••••••" accent={ROLE.focus} />
          </Field>

          <Btn kind="primary" full accent={ROLE.primaryCta} type="submit" iconRight="arrow-right">
            Sign in
          </Btn>
        </form>

        <div style={{
          fontSize: 13, color: COLOR.inkMute,
          paddingTop: compact ? 8 : 14, borderTop: `1px solid ${COLOR.hairline}`,
        }}>
          New to ClarionLabs?{' '}
          <a onClick={(e: React.MouseEvent<HTMLAnchorElement>) => { e.preventDefault(); onCreateAccount && onCreateAccount(); }}
            style={{ color: ROLE.link, fontWeight: 700, textDecoration: 'none', cursor: 'pointer' }}>
            Create an account →
          </a>
        </div>
      </div>
    </AuthFrame>
  );
}

export default SignIn;
