import React from 'react';
import { FONT, TYPE, useAuthPalette } from '../../lib/clarion-tokens';
import { AuthFrame, useAuthCompact } from './AuthFrame';
import { Field, Input, Btn, Eyebrow } from './AuthPrimitives';

/* ============================================================
 * ClarionLabs Auth · Sign Up · Step 2 (Connect first sources)
 * ------------------------------------------------------------
 * Multi-select tile picker. Users can connect 0+ providers via
 * real OAuth (Meta / Google Ads / GA4 / Salesforce) or API key
 * (CTM). Each tile owns its own state (idle / connecting /
 * connected / error) so the user can connect several in any
 * order. Skip + Continue both advance to step 3 — the workspace
 * is provisioned regardless.
 *
 * The actual OAuth redirect / credentials modal is owned by the
 * parent (SaaSRegister) via the `onConnect(id)` callback.
 * ============================================================ */

export type SourceId = 'meta_ads' | 'google_ads' | 'ga4' | 'salesforce' | 'ctm';

export type ConnectionStatus = 'idle' | 'connecting' | 'connected' | 'error';

export interface ConnectionState {
  status: ConnectionStatus;
  /** Number of accounts/properties the user activated for this provider. */
  accounts?: number;
  /** Error message if status === 'error'. */
  error?: string;
}

interface Source {
  id: SourceId;
  label: string;
  hint: string;
  /** Path under /public for a brand SVG. Falls back to inline glyph if missing. */
  brandSvg?: string;
  /** True for OAuth, false for API-key (CTM). */
  oauth: boolean;
}

const SOURCES: Source[] = [
  { id: 'meta_ads',   label: 'Meta Ads',          hint: 'Audiences + spend',         oauth: true,  brandSvg: '/brand/meta.svg' },
  { id: 'google_ads', label: 'Google Ads',        hint: 'Search + Performance Max',  oauth: true,  brandSvg: '/brand/google-ads.svg' },
  { id: 'ga4',        label: 'Google Analytics',  hint: 'GA4 properties',            oauth: true },
  { id: 'salesforce', label: 'Salesforce',        hint: 'Leads, opportunities',      oauth: true },
  { id: 'ctm',        label: 'Call Tracking',     hint: 'CallRail, CTM',             oauth: false },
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
    case 'meta_ads':
      return (<svg {...props}><path d="M3 12c2-6 6-6 9 0s7 6 9 0" /></svg>);
    case 'google_ads':
      return (<svg {...props}><circle cx="12" cy="12" r="9" /><path d="M12 12h9" /><path d="M12 12V3" /></svg>);
    case 'ga4':
      return (
        <svg {...props}>
          <rect x="14" y="3" width="6" height="18" rx="2" />
          <rect x="9" y="10" width="6" height="11" rx="2" />
          <rect x="4" y="15" width="6" height="6" rx="2" />
        </svg>
      );
    case 'salesforce':
      return (
        <svg {...props}>
          <path d="M5 14a4 4 0 0 1 4-4 5 5 0 0 1 9 0 4 4 0 1 1 .5 8H6a3 3 0 0 1-1-5.8" />
        </svg>
      );
    case 'ctm':
      return (<svg {...props}><path d="M5 4h4l2 5-3 2a11 11 0 0 0 5 5l2-3 5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z" /></svg>);
    default:
      return null;
  }
}

/* Status badge in the top-right of each tile. Shape changes based on state:
 *  - idle      → "+ Connect" pill in accent ink
 *  - connecting → spinning ring + "Connecting…"
 *  - connected → check + "Connected" pill in accent ink
 *  - error     → red dot + "Retry"
 */
interface StatusBadgeProps {
  status: ConnectionStatus;
  accent: string;
  inkOnAccent: string;
  critColor: string;
  inkMute: string;
}
function StatusBadge({ status, accent, inkOnAccent, critColor, inkMute }: StatusBadgeProps) {
  const baseStyle: React.CSSProperties = {
    display: 'inline-flex',
    alignItems: 'center',
    gap: 5,
    padding: '3px 8px 3px 6px',
    borderRadius: 999,
    fontFamily: FONT.mono,
    fontSize: 9.5,
    fontWeight: 700,
    letterSpacing: '0.12em',
    textTransform: 'uppercase',
    border: '1px solid',
    whiteSpace: 'nowrap',
  };
  if (status === 'connected') {
    return (
      <span style={{ ...baseStyle, background: accent, color: inkOnAccent, borderColor: accent }}>
        <svg width="10" height="10" viewBox="0 0 24 24" fill="none"
          stroke={inkOnAccent} strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round">
          <polyline points="5,12 10,17 19,7" />
        </svg>
        Connected
      </span>
    );
  }
  if (status === 'connecting') {
    return (
      <span style={{
        ...baseStyle,
        background: 'transparent',
        color: inkMute,
        borderColor: 'currentColor',
      }}>
        <span style={{
          width: 9, height: 9, borderRadius: '50%',
          border: `1.5px solid ${inkMute}`,
          borderTopColor: accent,
          animation: 'auth-spin 800ms linear infinite',
        }} />
        Connecting
      </span>
    );
  }
  if (status === 'error') {
    return (
      <span style={{
        ...baseStyle,
        background: 'rgba(214,31,31,0.10)',
        color: critColor,
        borderColor: 'rgba(214,31,31,0.34)',
      }}>
        <span style={{
          width: 6, height: 6, borderRadius: '50%', background: critColor,
        }} />
        Retry
      </span>
    );
  }
  // idle
  return (
    <span style={{
      ...baseStyle,
      background: 'transparent',
      color: accent,
      borderColor: 'currentColor',
    }}>
      + Connect
    </span>
  );
}

interface SourceTileProps {
  source: Source;
  state: ConnectionState;
  onConnect: () => void;
  compact?: boolean;
}

function SourceTile({ source, state, onConnect, compact = false }: SourceTileProps) {
  const { COLOR, ROLE } = useAuthPalette();
  const inkOnAccent = ROLE.primaryCta === COLOR.rose ? COLOR.inkOnRose : COLOR.inkOnTeal;
  const tintBg = ROLE.primaryCta === COLOR.rose
    ? 'rgba(224,23,102,0.08)' : 'rgba(0,139,130,0.08)';
  const isActive = state.status === 'connected';
  const critColor = '#d61f1f';
  const [imgFailed, setImgFailed] = React.useState(false);
  const showBrand = source.brandSvg && !imgFailed;

  return (
    <button type="button" onClick={onConnect} disabled={state.status === 'connecting'} style={{
      textAlign: 'left',
      padding: compact ? '12px 12px' : '16px 14px',
      borderRadius: 12,
      background: isActive ? tintBg : COLOR.surface,
      border: `1.5px solid ${isActive ? ROLE.primaryCta : COLOR.hairline}`,
      cursor: state.status === 'connecting' ? 'progress' : 'pointer',
      display: 'flex', flexDirection: 'column', gap: compact ? 8 : 10,
      transition: '160ms ease',
      fontFamily: 'inherit',
      opacity: state.status === 'connecting' ? 0.85 : 1,
      minWidth: 0,
    }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <span style={{
          width: 36, height: 36, borderRadius: 9,
          background: isActive ? ROLE.primaryCta : COLOR.surface3,
          color: isActive ? inkOnAccent : COLOR.ink,
          display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
          transition: '160ms ease',
          flexShrink: 0,
          padding: showBrand ? 6 : 0,
        }}>
          {showBrand ? (
            <img
              src={source.brandSvg}
              alt=""
              width={22} height={22}
              onError={() => setImgFailed(true)}
              style={{ filter: isActive ? 'brightness(0) invert(1)' : 'none' }}
            />
          ) : (
            <SourceGlyph id={source.id} color={isActive ? inkOnAccent : COLOR.ink} />
          )}
        </span>
        <StatusBadge
          status={state.status}
          accent={ROLE.primaryCta}
          inkOnAccent={inkOnAccent}
          critColor={critColor}
          inkMute={COLOR.inkMute}
        />
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}>
        <span style={{
          fontSize: 14, fontWeight: 600, color: COLOR.ink,
          letterSpacing: '-0.005em',
          whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
        }}>{source.label}</span>
        <span style={{
          fontSize: 11.5, color: COLOR.inkMute, lineHeight: 1.4,
          whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
        }}>{source.hint}</span>
        {state.status === 'connected' && state.accounts != null ? (
          <span style={{
            marginTop: 2, fontSize: 10, color: ROLE.primaryCta,
            fontFamily: FONT.mono,
            fontWeight: 700, letterSpacing: '0.12em', textTransform: 'uppercase',
          }}>
            {state.accounts} {state.accounts === 1 ? 'account' : 'accounts'} active
          </span>
        ) : state.status === 'error' && state.error ? (
          <span style={{
            marginTop: 2, fontSize: 10, color: critColor,
            fontFamily: FONT.mono,
            fontWeight: 600, letterSpacing: '0.10em', textTransform: 'uppercase',
            whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
          }}>
            {state.error}
          </span>
        ) : null}
      </div>
    </button>
  );
}

export interface SignUpConnectProps {
  /** "Continue" — advance to next step (Step 3 / payment). */
  onLaunch?: () => void;
  /** Back to step 1. */
  onBack?: () => void;
  /** "Skip — connect later" — same advance as onLaunch but signals skip-intent. */
  onSkip?: () => void;
  /** Called when the user clicks a tile. Parent owns OAuth redirect /
   *  credentials modal. Should set the tile to 'connecting' before this
   *  resolves; the tile flips to 'connected' / 'error' via initialStates. */
  onConnect?: (id: SourceId) => void | Promise<void>;
  /** Pre-supplied connection states (e.g. parsed from URL after OAuth bounce). */
  initialStates?: Partial<Record<SourceId, ConnectionState>>;
}

export function SignUpConnect({ onLaunch, onBack, onSkip, onConnect, initialStates }: SignUpConnectProps) {
  const { COLOR, ROLE } = useAuthPalette();
  const compact = useAuthCompact();
  const [states, setStates] = React.useState<Record<SourceId, ConnectionState>>(() => {
    const base: Record<SourceId, ConnectionState> = {
      meta_ads:   { status: 'idle' },
      google_ads: { status: 'idle' },
      ga4:        { status: 'idle' },
      salesforce: { status: 'idle' },
      ctm:        { status: 'idle' },
    };
    if (initialStates) {
      for (const k of Object.keys(initialStates) as SourceId[]) {
        const s = initialStates[k];
        if (s) base[k] = s;
      }
    }
    return base;
  });
  const [invites, setInvites] = React.useState('');

  // Re-sync from props when the parent updates initialStates (e.g. after OAuth callback).
  React.useEffect(() => {
    if (!initialStates) return;
    setStates((prev) => {
      const next = { ...prev };
      for (const k of Object.keys(initialStates) as SourceId[]) {
        const s = initialStates[k];
        if (s) next[k] = s;
      }
      return next;
    });
  }, [initialStates]);

  const handleConnect = (id: SourceId) => {
    // Optimistically mark as connecting; the parent's redirect / modal owns
    // the rest of the flow. If the parent throws synchronously we revert.
    setStates((prev) => ({ ...prev, [id]: { status: 'connecting' } }));
    try {
      const res = onConnect?.(id);
      if (res && typeof (res as Promise<void>).catch === 'function') {
        (res as Promise<void>).catch((err: Error) => {
          setStates((prev) => ({
            ...prev,
            [id]: { status: 'error', error: err?.message?.slice(0, 60) || 'Failed to connect' },
          }));
        });
      }
    } catch (err) {
      setStates((prev) => ({
        ...prev,
        [id]: { status: 'error', error: err instanceof Error ? err.message.slice(0, 60) : 'Failed' },
      }));
    }
  };

  const connectedCount = Object.values(states).filter((s) => s.status === 'connected').length;
  const continueLabel = connectedCount > 0
    ? `Continue with ${connectedCount} ${connectedCount === 1 ? 'source' : 'sources'}`
    : 'Continue';

  return (
    <AuthFrame label="Sign up · Step 2" tall>
      <div style={{ width: '100%', maxWidth: 540, display: 'flex', flexDirection: 'column', gap: compact ? 14 : 22 }}>
        {/* Spinner keyframes — local-scoped, won't pollute global. */}
        <style>{`@keyframes auth-spin { to { transform: rotate(360deg); } }`}</style>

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
            Plug in your sources.
          </h1>
          <p style={{
            margin: '4px 0 0',
            fontSize: TYPE.bodySm.size, color: COLOR.inkSoft, lineHeight: TYPE.bodySm.leading,
          }}>
            Connect any combination — Clarion stitches them together. Pick what's ready now; you can always add more from Settings later.
          </p>
        </div>

        {/* 5-tile catalog. 3 cols at full width, 2 cols on compact. */}
        <div style={{
          display: 'grid',
          gridTemplateColumns: compact ? 'repeat(2, 1fr)' : 'repeat(3, 1fr)',
          gap: compact ? 10 : 12,
        }}>
          {SOURCES.map((s) => (
            <SourceTile
              key={s.id}
              source={s}
              state={states[s.id]}
              onConnect={() => handleConnect(s.id)}
              compact={compact}
            />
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

        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <Btn kind="secondary" onClick={onBack}>Back</Btn>
          <Btn kind="secondary" onClick={onSkip}>
            Skip — connect later
          </Btn>
          <Btn
            kind="primary"
            full
            accent={ROLE.primaryCta}
            iconRight="arrow-right"
            onClick={onLaunch}
          >
            {continueLabel}
          </Btn>
        </div>

        <p style={{
          margin: 0, textAlign: 'center',
          fontSize: 11, color: COLOR.inkMute, lineHeight: 1.5,
          fontFamily: FONT.mono,
          fontWeight: 600, letterSpacing: '0.14em', textTransform: 'uppercase',
        }}>
          {connectedCount > 0
            ? `${connectedCount} of ${SOURCES.length} connected — connect more from Settings any time.`
            : 'Connect later from Settings — your workspace stays.'}
        </p>
      </div>
    </AuthFrame>
  );
}

export default SignUpConnect;
