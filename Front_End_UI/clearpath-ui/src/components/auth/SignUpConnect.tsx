import React from 'react';
import { FONT, TYPE, useAuthPalette } from '../../lib/clarion-tokens';
import { AuthFrame, useAuthCompact } from './AuthFrame';
import { Field, Input, Btn, Eyebrow } from './AuthPrimitives';

/* ============================================================
 * ClarionLabs Auth · Sign Up · Step 2 (Connect first source)
 * ------------------------------------------------------------
 * Final provisioning step. The user picks one of four data
 * sources to seed the workspace, optionally invites teammates,
 * then launches. Both progress segments are active.
 *
 * The four sources are deliberate, not exhaustive — these are
 * the four channels Clarion needs to produce a first briefing.
 * If the user wants to skip, the microline below the CTA tells
 * them the workspace stays either way.
 *
 * Source glyphs are abstract, not vendor logos — keeping the
 * tile artwork brand-owned avoids the "logo soup" trap.
 * ============================================================ */

type SourceId = 'meta' | 'google' | 'crm' | 'ctm';

interface Source {
  id: SourceId;
  label: string;
  hint: string;
  badge: string;
}

const SOURCES: Source[] = [
  { id: 'meta',   label: 'Meta Ads',     hint: 'Audiences + spend',           badge: '' },
  { id: 'google', label: 'Google Ads',   hint: 'Search + Performance Max',    badge: '' },
  { id: 'crm',    label: 'CRM',          hint: 'Leads, conversions',          badge: 'HubSpot · Salesforce' },
  { id: 'ctm',    label: 'Call Tracking',hint: 'Call attribution',            badge: 'CallRail · CTM' },
];

interface SourceGlyphProps {
  id: SourceId;
  color: string;
}

function SourceGlyph({ id, color }: SourceGlyphProps) {
  const props = {
    width: 22, height: 22, viewBox: '0 0 24 24', fill: 'none',
    stroke: color, strokeWidth: 1.8,
    strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const,
  };
  switch (id) {
    case 'meta':   return (<svg {...props}><path d="M3 12c2-6 6-6 9 0s7 6 9 0" /></svg>);
    case 'google': return (<svg {...props}><circle cx="12" cy="12" r="9" /><path d="M12 12h9" /><path d="M12 12V3" /></svg>);
    case 'crm':    return (<svg {...props}><circle cx="9" cy="8" r="3" /><circle cx="17" cy="14" r="3" /><path d="M11 10l4 2" /></svg>);
    case 'ctm':    return (<svg {...props}><path d="M5 4h4l2 5-3 2a11 11 0 0 0 5 5l2-3 5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z" /></svg>);
    default:       return null;
  }
}

interface SourceTileProps {
  source: Source;
  active: boolean;
  onClick: () => void;
  compact?: boolean;
}

function SourceTile({ source, active, onClick, compact = false }: SourceTileProps) {
  const { COLOR, ROLE } = useAuthPalette();
  const inkOnAccent = ROLE.primaryCta === COLOR.rose ? COLOR.inkOnRose : COLOR.inkOnTeal;
  const tintBg = ROLE.primaryCta === COLOR.rose
    ? 'rgba(224,23,102,0.08)' : 'rgba(0,139,130,0.08)';
  return (
    <button type="button" onClick={onClick} style={{
      textAlign: 'left',
      padding: compact ? '10px 12px' : '14px 14px',
      borderRadius: 12,
      background: active ? tintBg : COLOR.surface,
      border: `1.5px solid ${active ? ROLE.primaryCta : COLOR.hairline}`,
      cursor: 'pointer',
      display: 'flex', flexDirection: 'column', gap: compact ? 5 : 8,
      transition: '160ms ease',
      fontFamily: 'inherit',
    }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <span style={{
          width: 32, height: 32, borderRadius: 8,
          background: active ? ROLE.primaryCta : COLOR.surface3,
          color: active ? inkOnAccent : COLOR.ink,
          display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
          transition: '160ms ease',
        }}>
          <SourceGlyph id={source.id} color={active ? inkOnAccent : COLOR.ink} />
        </span>
        {active ? (
          <span style={{
            width: 18, height: 18, borderRadius: '50%', background: ROLE.primaryCta,
            display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
          }}>
            <svg width="10" height="10" viewBox="0 0 24 24" fill="none"
              stroke={inkOnAccent}
              strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round">
              <polyline points="5,12 10,17 19,7" />
            </svg>
          </span>
        ) : null}
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
        <span style={{
          fontSize: 14, fontWeight: 600, color: COLOR.ink,
          letterSpacing: '-0.005em',
        }}>{source.label}</span>
        <span style={{ fontSize: 11.5, color: COLOR.inkMute, lineHeight: 1.4 }}>{source.hint}</span>
        {source.badge ? (
          <span style={{
            marginTop: 2, fontSize: 10, color: COLOR.inkMute,
            fontFamily: FONT.mono,
            fontWeight: 600, letterSpacing: '0.12em', textTransform: 'uppercase',
          }}>{source.badge}</span>
        ) : null}
      </div>
    </button>
  );
}

export interface SignUpConnectProps {
  onLaunch?: () => void;
  onBack?: () => void;
  defaultPicked?: SourceId;
}

export function SignUpConnect({ onLaunch, onBack, defaultPicked = 'meta' }: SignUpConnectProps) {
  const { COLOR, ROLE } = useAuthPalette();
  const compact = useAuthCompact();
  const [picked, setPicked] = React.useState<SourceId>(defaultPicked);
  const [invites, setInvites] = React.useState('');
  return (
    <AuthFrame label="Sign up · Step 2" tall>
      <div style={{ width: '100%', maxWidth: 480, display: 'flex', flexDirection: 'column', gap: compact ? 14 : 22 }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: compact ? 6 : 10 }}>
          {/* Progress — both segments active */}
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <div style={{ display: 'flex', gap: 6, flex: 1 }}>
              <span style={{ flex: 1, height: 3, background: ROLE.primaryCta, borderRadius: 2 }} />
              <span style={{ flex: 1, height: 3, background: ROLE.primaryCta, borderRadius: 2 }} />
            </div>
            <span style={{
              fontFamily: FONT.mono,
              fontSize: 10, fontWeight: 700, letterSpacing: '0.20em',
              textTransform: 'uppercase', color: COLOR.inkMute,
            }}>Step 2 · Connect</span>
          </div>

          <Eyebrow accent={ROLE.eyebrow}>Almost live</Eyebrow>
          <h1 style={{
            margin: 0,
            fontSize: compact ? 'clamp(18px, 1.8vw, 24px)' : 'clamp(20px, 2vw, 32px)',
            fontWeight: TYPE.h1Step2.weight,
            letterSpacing: TYPE.h1Step2.tracking, lineHeight: TYPE.h1Step2.leading,
            color: COLOR.ink,
          }}>
            Plug in your first source.
          </h1>
          <p style={{
            margin: '4px 0 0',
            fontSize: TYPE.bodySm.size, color: COLOR.inkSoft, lineHeight: TYPE.bodySm.leading,
          }}>
            Pick one to start. Clarion needs 24 hours of data before the first briefing — you'll get a notification when it's ready.
          </p>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: compact ? 10 : 16 }}>
          {SOURCES.map((s) => (
            <SourceTile key={s.id} source={s}
              active={picked === s.id}
              onClick={() => setPicked(s.id)}
              compact={compact} />
          ))}
        </div>

        <Field
          label="Invite teammates"
          hint="Comma-separated. They'll get viewer access by default — you can change roles later."
        >
          <Input icon="user" placeholder="alex@clearpathtx.com, jordan@clearpathtx.com"
            value={invites} onChange={(e: React.ChangeEvent<HTMLInputElement>) => setInvites(e.target.value)}
            accent={ROLE.focus} />
        </Field>

        <div style={{ display: 'flex', gap: 10 }}>
          <Btn kind="secondary" onClick={onBack}>Back</Btn>
          <Btn kind="primary" full accent={ROLE.primaryCta} iconRight="arrow-right" onClick={onLaunch}>
            Launch workspace
          </Btn>
        </div>

        <p style={{
          margin: 0, textAlign: 'center',
          fontSize: 11.5, color: COLOR.inkMute, lineHeight: 1.5,
          fontFamily: FONT.mono,
          fontWeight: 600, letterSpacing: '0.14em', textTransform: 'uppercase',
        }}>
          Skip and connect later — your workspace stays.
        </p>
      </div>
    </AuthFrame>
  );
}

export default SignUpConnect;
