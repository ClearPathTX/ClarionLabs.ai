import React from 'react'
import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { Btn, Field, Input } from '../auth/AuthPrimitives'

/* ============================================================
 * <CTMCredentialsModal> — shared compact API-key form for the
 * CTM "connection type". CTM uses an API key + secret instead of
 * OAuth, so this modal lets the user paste credentials and submit.
 *
 * Used by:
 *   - Registration step 2 (SaaSRegister) when the user clicks the
 *     CTM tile
 *   - Settings → Connections page (SaaSConnections) when the user
 *     clicks Connect / Reconnect on the CTM service
 *
 * Both call sites pipe submit through saasApi.connectCTM(...) which
 * posts to /saas/connections/ctm. Per-page state (api key, secret,
 * account id, submitting flag) lives in the parent — this component
 * is presentational + controlled.
 *
 * Visual: matches the auth design system — surface tile, hairline
 * border, JetBrains Mono eyebrow, AuthPrimitives Field/Input/Btn.
 * Backdrop click + Escape both close.
 * ============================================================ */
export interface CTMCredentialsModalProps {
  open: boolean
  apiKey: string
  apiSecret: string
  accountId: string
  submitting: boolean
  onApiKeyChange: (v: string) => void
  onApiSecretChange: (v: string) => void
  onAccountIdChange: (v: string) => void
  onCancel: () => void
  onSubmit: () => void
  /** Optional: customize the headline (e.g. "Reconnect" vs "Connect"). */
  reconnect?: boolean
}

export function CTMCredentialsModal({
  open, apiKey, apiSecret, accountId, submitting,
  onApiKeyChange, onApiSecretChange, onAccountIdChange,
  onCancel, onSubmit, reconnect = false,
}: CTMCredentialsModalProps) {
  const { COLOR, ROLE } = useAuthPalette()

  React.useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onCancel()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onCancel])

  if (!open) return null

  return (
    <div
      onClick={onCancel}
      style={{
        position: 'fixed', inset: 0, zIndex: 60,
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        background: 'rgba(0,0,0,0.5)',
        backdropFilter: 'blur(4px)', WebkitBackdropFilter: 'blur(4px)',
        padding: 24,
      }}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          width: '100%', maxWidth: 460,
          background: 'var(--surface)',
          border: '1px solid var(--hairline)',
          borderRadius: 14,
          boxShadow: '0 24px 48px -12px rgba(0,0,0,0.55)',
          padding: '22px 24px 20px',
          fontFamily: FONT.sans,
          color: COLOR.ink,
        }}
      >
        <div style={{ marginBottom: 18 }}>
          <div style={{
            fontFamily: FONT.mono, fontSize: 10, fontWeight: 700,
            letterSpacing: '0.20em', textTransform: 'uppercase',
            color: ROLE.eyebrow, marginBottom: 6,
          }}>
            CTM credentials
          </div>
          <div style={{ fontSize: 18, fontWeight: 600, letterSpacing: '-0.005em' }}>
            {reconnect ? 'Reconnect' : 'Connect'} Call Tracking Metrics
          </div>
          <div style={{ marginTop: 4, fontSize: 12.5, color: COLOR.inkSoft, lineHeight: 1.45 }}>
            CTM uses an API key + secret instead of OAuth. Find these in your CTM
            account at <em>Settings → API Integration</em>.
          </div>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <Field label="API key">
            <Input
              icon="key"
              name="api_key"
              autoComplete="off"
              placeholder="Your CTM API key"
              value={apiKey}
              onChange={(e: React.ChangeEvent<HTMLInputElement>) => onApiKeyChange(e.target.value)}
              accent={ROLE.focus}
            />
          </Field>
          <Field label="API secret">
            <Input
              icon="lock"
              type="password"
              name="api_secret"
              autoComplete="off"
              placeholder="Your CTM API secret"
              value={apiSecret}
              onChange={(e: React.ChangeEvent<HTMLInputElement>) => onApiSecretChange(e.target.value)}
              accent={ROLE.focus}
            />
          </Field>
          <Field
            label="Account ID"
            hint="Optional — auto-detected when blank. Add explicitly only for multi-account agencies."
          >
            <Input
              name="account_id"
              autoComplete="off"
              placeholder="e.g. 12345"
              value={accountId}
              onChange={(e: React.ChangeEvent<HTMLInputElement>) => onAccountIdChange(e.target.value)}
              accent={ROLE.focus}
            />
          </Field>
        </div>

        <div style={{ display: 'flex', gap: 10, marginTop: 18 }}>
          <Btn kind="secondary" onClick={onCancel}>Cancel</Btn>
          <Btn
            kind="primary"
            full
            accent={ROLE.primaryCta}
            iconRight={submitting ? undefined : 'arrow-right'}
            onClick={onSubmit}
          >
            {submitting ? 'Connecting…' : reconnect ? 'Reconnect CTM' : 'Connect CTM'}
          </Btn>
        </div>
      </div>
    </div>
  )
}

export default CTMCredentialsModal
