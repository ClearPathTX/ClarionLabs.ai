import React from 'react';
import { FONT, TYPE, useAuthPalette } from '../../lib/clarion-tokens';
import { AuthFrame, useAuthCompact } from './AuthFrame';
import { Field, Input, Btn, Eyebrow, PasswordRules } from './AuthPrimitives';

/* ============================================================
 * ClarionLabs Auth · Sign Up · Step 1 (Account)
 * ------------------------------------------------------------
 * Two paths through this screen:
 *   - Self-serve (no invitation): the user is creating a new
 *     organization. The "Bring your facility online" headline
 *     and the Company / facility input are shown.
 *   - Team invitation (parent passes an `invitation` prop): the
 *     user is joining an existing org. Headline becomes
 *     "Join {orgName}", the company-input field is hidden, and
 *     the email field is pre-filled and read-only because the
 *     invitation is bound to that exact address (the backend
 *     rejects mismatches via `app/routes/saas_api.py`).
 *
 * Live password rules update as the user types; meeting all
 * three flips the dots to teal.
 * ============================================================ */
export interface InvitationContext {
  orgName: string;
  role: string;            // 'admin' | 'member' | 'viewer' | …
  inviterName?: string | null;
  lockedEmail: string;
}

export interface SignUpAccountProps {
  onContinue?: () => void;
  onSignInLink?: () => void;
  invitation?: InvitationContext;
}

export function SignUpAccount({ onContinue, onSignInLink, invitation }: SignUpAccountProps) {
  const { COLOR, ROLE } = useAuthPalette();
  const compact = useAuthCompact();
  const [pwd, setPwd] = React.useState('');
  const isInvite = !!invitation;
  return (
    <AuthFrame label="Sign up · Step 1" tall>
      <div style={{ width: '100%', maxWidth: 460, display: 'flex', flexDirection: 'column', gap: compact ? 14 : 22 }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: compact ? 6 : 10 }}>
          {/* Progress — segment 1 of 2 active */}
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <div style={{ display: 'flex', gap: 6, flex: 1 }}>
              <span style={{ flex: 1, height: 3, background: ROLE.primaryCta, borderRadius: 2 }} />
              <span style={{ flex: 1, height: 3, background: COLOR.hairline, borderRadius: 2 }} />
            </div>
            <span style={{
              fontFamily: FONT.mono,
              fontSize: 10, fontWeight: 700, letterSpacing: '0.20em',
              textTransform: 'uppercase', color: COLOR.inkMute,
            }}>Step 1 · Account</span>
          </div>

          <Eyebrow accent={ROLE.eyebrow}>{isInvite ? 'Team invitation' : 'New workspace'}</Eyebrow>
          <h1 style={{
            margin: 0,
            fontSize: compact ? 'clamp(20px, 2vw, 26px)' : 'clamp(22px, 2.2vw, 36px)',
            fontWeight: TYPE.h1Compact.weight,
            letterSpacing: TYPE.h1Compact.tracking, lineHeight: TYPE.h1Compact.leading,
            color: COLOR.ink,
          }}>
            {isInvite ? `Join ${invitation!.orgName}.` : 'Bring your facility online.'}
          </h1>
          <p style={{
            margin: '4px 0 0',
            fontSize: TYPE.bodySm.size, color: COLOR.inkSoft, lineHeight: TYPE.bodySm.leading,
          }}>
            {isInvite
              ? `${invitation!.inviterName ?? 'A team member'} invited you to join as ${invitation!.role}.`
              : 'Two short steps. The signal you saw on the left is yours after.'}
          </p>
        </div>

        <form
          onSubmit={(e: React.FormEvent<HTMLFormElement>) => { e.preventDefault(); onContinue && onContinue(); }}
          style={{ display: 'flex', flexDirection: 'column', gap: compact ? 10 : 16 }}
        >
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: compact ? 10 : 16 }}>
            <Field label="First name">
              <Input icon="user" name="firstName" autoComplete="given-name"
                placeholder="Kevin" accent={ROLE.focus} />
            </Field>
            <Field label="Last name">
              <Input name="lastName" autoComplete="family-name"
                placeholder="Reed" accent={ROLE.focus} />
            </Field>
          </div>

          {!isInvite && (
            <Field label="Company / facility">
              <Input icon="building" name="org" autoComplete="organization"
                placeholder="ClearPath Behavioral Health" accent={ROLE.focus} />
            </Field>
          )}

          <Field label={isInvite ? 'Work email (from invitation)' : 'Work email'}>
            <Input
              icon="mail"
              type="email"
              name="email"
              autoComplete="email"
              placeholder="kevin@clearpathtx.com"
              accent={ROLE.focus}
              defaultValue={isInvite ? invitation!.lockedEmail : undefined}
              readOnly={isInvite}
              aria-readonly={isInvite ? true : undefined}
            />
          </Field>

          <Field label="Password">
            <Input icon="lock" type="password" name="password" autoComplete="new-password"
              placeholder="Create a strong password" accent={ROLE.focus}
              value={pwd} onChange={(e: React.ChangeEvent<HTMLInputElement>) => setPwd(e.target.value)} />
            <PasswordRules value={pwd} accent={ROLE.primaryCta} />
          </Field>

          <Field label="Confirm password">
            <Input icon="lock" type="password" name="passwordConfirm" autoComplete="new-password"
              placeholder="Repeat your password" accent={ROLE.focus} />
          </Field>

          <p style={{ margin: 0, fontSize: 12, color: COLOR.inkMute, lineHeight: 1.55 }}>
            By continuing you agree to our{' '}
            <a style={{ color: ROLE.link, cursor: 'pointer' }}>Terms</a> and{' '}
            <a style={{ color: ROLE.link, cursor: 'pointer' }}>Privacy Policy</a>.
          </p>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <Btn kind="primary" full accent={ROLE.primaryCta} type="submit" iconRight="arrow-right">
              {isInvite ? 'Accept & continue' : 'Continue'}
            </Btn>
            <p style={{
              margin: 0, textAlign: 'center',
              fontSize: 11.5, color: COLOR.inkMute, lineHeight: 1.5,
              fontFamily: FONT.mono,
              fontWeight: 600, letterSpacing: '0.14em', textTransform: 'uppercase',
            }}>
              {isInvite
                ? `${invitation!.role} access · invited by ${invitation!.inviterName ?? 'a teammate'}`
                : 'Provisioned in 60s · No card required'}
            </p>
          </div>
        </form>

        <div style={{ fontSize: 13, color: COLOR.inkMute, paddingTop: compact ? 0 : 8 }}>
          Already on Clarion?{' '}
          <a onClick={(e: React.MouseEvent<HTMLAnchorElement>) => { e.preventDefault(); onSignInLink && onSignInLink(); }}
            style={{ color: ROLE.link, fontWeight: 700, textDecoration: 'none', cursor: 'pointer' }}>
            Sign in →
          </a>
        </div>
      </div>
    </AuthFrame>
  );
}

export default SignUpAccount;
