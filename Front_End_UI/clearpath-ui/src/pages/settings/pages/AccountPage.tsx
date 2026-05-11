import { useState } from 'react'
import { Loader2 } from 'lucide-react'
import { PageBar } from '../SettingsShell'
import { Icon } from '../Icon'
import { authApi } from '../../../services/authApi'
import { saasApi } from '../../../services/saasApi'
import { validatePassword } from '../../../lib/passwordValidation'
import { DataExportButton } from '../../../components/settings/DataExportButton'

interface Props {
  /** Initial user values; the parent passes these in to keep state ownership clear. */
  initialFullName: string
  initialEmail: string
  isEmailVerified: boolean | undefined
}

function initials(name: string, email: string): string {
  const t = (name || email).trim()
  if (!t) return '·'
  const parts = t.split(/\s+/).slice(0, 2)
  return parts.map((p) => p[0]?.toUpperCase() ?? '').join('') || t[0].toUpperCase()
}

export function AccountPage({ initialFullName, initialEmail, isEmailVerified }: Props) {
  const [fullName, setFullName] = useState(initialFullName)
  const [email] = useState(initialEmail)
  const [savingProfile, setSavingProfile] = useState(false)
  const [profileMsg, setProfileMsg] = useState<{ kind: 'success' | 'error'; text: string } | null>(null)

  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [savingPassword, setSavingPassword] = useState(false)
  const [passwordMsg, setPasswordMsg] = useState<{ kind: 'success' | 'error'; text: string } | null>(null)

  const pwValidation = validatePassword(newPassword)
  const pwStrengthBuckets = newPassword.length === 0 ? 0
    : pwValidation.allMet ? 4
    : Math.min(3, Math.max(1, Math.floor(newPassword.length / 4)))
  const pwLabel = pwStrengthBuckets >= 4 ? 'Strong' : pwStrengthBuckets >= 3 ? 'OK' : pwStrengthBuckets >= 2 ? 'Weak' : pwStrengthBuckets >= 1 ? 'Very weak' : ''

  const handleUpdateProfile = async () => {
    if (!fullName.trim()) {
      setProfileMsg({ kind: 'error', text: 'Full name is required' })
      return
    }
    setSavingProfile(true)
    setProfileMsg(null)
    try {
      await saasApi.updateProfile({ full_name: fullName })
      setProfileMsg({ kind: 'success', text: 'Profile updated successfully' })
      setTimeout(() => setProfileMsg(null), 3000)
    } catch (err) {
      setProfileMsg({ kind: 'error', text: err instanceof Error ? err.message : 'Failed to update profile' })
    } finally {
      setSavingProfile(false)
    }
  }

  const handleChangePassword = async () => {
    setPasswordMsg(null)
    if (!currentPassword || !newPassword || !confirmPassword) {
      setPasswordMsg({ kind: 'error', text: 'All password fields are required' })
      return
    }
    if (!pwValidation.allMet) {
      setPasswordMsg({ kind: 'error', text: 'New password does not meet all complexity requirements' })
      return
    }
    if (newPassword !== confirmPassword) {
      setPasswordMsg({ kind: 'error', text: 'New passwords do not match' })
      return
    }
    setSavingPassword(true)
    try {
      await saasApi.changePassword(currentPassword, newPassword)
      setPasswordMsg({ kind: 'success', text: 'Password changed successfully' })
      setCurrentPassword('')
      setNewPassword('')
      setConfirmPassword('')
      setTimeout(() => setPasswordMsg(null), 3000)
    } catch (err) {
      setPasswordMsg({
        kind: 'error',
        text: err instanceof Error ? err.message : 'Failed to change password. Check your current password.',
      })
    } finally {
      setSavingPassword(false)
    }
  }

  return (
    <>
      <PageBar
        eyebrow="01 · Identity"
        title="Account"
        tag="Your profile, credentials, sessions, and personal data. Workspace-level config lives under Organization."
      />

      {/* HERO */}
      <div className="acct-hero">
        <div className="acct-hero-avatar">
          <span>{initials(fullName, email)}</span>
        </div>
        <div className="acct-hero-body">
          <div className="acct-hero-eye">
            <span className="acct-hero-eye-dot" /> Account · Active
          </div>
          <h2 className="acct-hero-name">{fullName || 'You'}</h2>
          <div className="acct-hero-mail">{email}</div>
          <div className="acct-hero-meta">
            <span>{authApi.isAdmin() ? <><b>Admin</b> · </> : null}Clarion workspace</span>
          </div>
        </div>
        <div className="acct-hero-aside">
          <div className="acct-pill mute">
            <Icon name="shield" size={11} /> 2FA pending
          </div>
          <div className={`acct-pill ${isEmailVerified ? 'ok' : 'mute'}`}>
            <Icon name={isEmailVerified ? 'check' : 'alert'} size={11} />
            {isEmailVerified ? 'Email verified' : 'Email unverified'}
          </div>
        </div>
      </div>

      {/* Profile */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon">
            <Icon name="user" size={20} />
          </div>
          <div className="card-titles">
            <div className="card-eyebrow">A.1 · Profile</div>
            <h3 className="card-title">Identity</h3>
            <p className="card-sub">How you appear in mentions, audit logs, and shared briefings.</p>
          </div>
          <div className="card-aside">
            <button
              className="btn btn-primary btn-sm"
              onClick={handleUpdateProfile}
              disabled={savingProfile}
            >
              {savingProfile ? <Loader2 size={14} className="animate-spin" /> : <Icon name="save" size={14} />}
              Update profile
            </button>
          </div>
        </div>
        {profileMsg && (
          <div className={`msg ${profileMsg.kind}`}>
            <Icon name={profileMsg.kind === 'success' ? 'check' : 'alert'} size={14} />
            {profileMsg.text}
          </div>
        )}
        <div className="form-grid">
          <div className="field">
            <label>Full name</label>
            <input value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="Your full name" />
          </div>
          <div className="field">
            <label>Email</label>
            <input value={email} disabled />
            <span className="field-help">Email changes require contacting support.</span>
          </div>
        </div>
        <div
          style={{ marginTop: 14, fontSize: 12.5, color: 'var(--ink-mute)' }}
        >
          Timezone is set under <b>Organization</b> — it drives the data range every report
          queries against.
        </div>
      </div>

      {/* Security split — 2FA scaffold + Password (wired) */}
      <div className="acct-split">
        <div className="card">
          <div className="card-head">
            <div className="card-icon rose">
              <Icon name="shield" size={20} />
            </div>
            <div className="card-titles">
              <div className="card-eyebrow">A.2 · Two-factor <span className="preview-chip">Preview</span></div>
              <h3 className="card-title">Authentication</h3>
              <p className="card-sub">Second factor required for sign-in &amp; sensitive actions. Backend rolling out.</p>
            </div>
          </div>
          <div className="acct-2fa">
            <div className="acct-2fa-row">
              <div className="acct-2fa-icon"><Icon name="bolt" size={16} /></div>
              <div style={{ flex: 1 }}>
                <div className="acct-2fa-name">Authenticator app</div>
                <div className="acct-2fa-sub">Connect Google Authenticator, 1Password, or Authy</div>
              </div>
              <span className="badge badge-mute">Coming soon</span>
            </div>
            <div className="acct-2fa-row">
              <div className="acct-2fa-icon"><Icon name="mail" size={16} /></div>
              <div style={{ flex: 1 }}>
                <div className="acct-2fa-name">SMS backup</div>
                <div className="acct-2fa-sub">Receive codes via text message</div>
              </div>
              <span className="badge badge-mute">Coming soon</span>
            </div>
            <div className="acct-2fa-row muted">
              <div className="acct-2fa-icon"><Icon name="settings" size={16} /></div>
              <div style={{ flex: 1 }}>
                <div className="acct-2fa-name">Hardware key</div>
                <div className="acct-2fa-sub">YubiKey / Titan supported</div>
              </div>
              <span className="badge badge-mute">Coming soon</span>
            </div>
          </div>
        </div>

        <div className="card">
          <div className="card-head">
            <div className="card-icon">
              <Icon name="settings" size={20} />
            </div>
            <div className="card-titles">
              <div className="card-eyebrow">A.3 · Credentials</div>
              <h3 className="card-title">Change password</h3>
              <p className="card-sub">Minimum 12 characters with mixed case, numbers, and symbols.</p>
            </div>
          </div>
          {passwordMsg && (
            <div className={`msg ${passwordMsg.kind}`}>
              <Icon name={passwordMsg.kind === 'success' ? 'check' : 'alert'} size={14} />
              {passwordMsg.text}
            </div>
          )}
          <div className="form-grid full">
            <div className="field">
              <label>Current password</label>
              <input
                type="password"
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                placeholder="Enter current password"
              />
            </div>
            <div className="field">
              <label>New password</label>
              <input
                type="password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="Create a strong password"
              />
              {newPassword.length > 0 && (
                <div className="acct-pw-strength">
                  <span className={pwStrengthBuckets >= 1 ? 'on' : ''} />
                  <span className={pwStrengthBuckets >= 2 ? 'on' : ''} />
                  <span className={pwStrengthBuckets >= 3 ? 'on' : ''} />
                  <span className={pwStrengthBuckets >= 4 ? 'on' : ''} />
                  <span className="acct-pw-strength-label">{pwLabel}</span>
                </div>
              )}
            </div>
            <div className="field">
              <label>Confirm new password</label>
              <input
                type="password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Re-enter new password"
              />
            </div>
          </div>
          <div style={{ marginTop: 16 }}>
            <button className="btn btn-primary" onClick={handleChangePassword} disabled={savingPassword}>
              {savingPassword ? <Loader2 size={14} className="animate-spin" /> : <Icon name="shield" size={14} />}
              Change password
            </button>
          </div>
        </div>
      </div>

      {/* Active sessions — preview */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon"><Icon name="activity" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">A.4 · Access <span className="preview-chip">Preview</span></div>
            <h3 className="card-title">Active sessions</h3>
            <p className="card-sub">Devices currently signed in. Session management is rolling out — see your future home for revocation here.</p>
          </div>
        </div>
        <div className="acct-sessions">
          <div className="acct-session current">
            <div className="acct-session-icon"><Icon name="settings" size={16} /></div>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div className="acct-session-name">This device</div>
              <div className="acct-session-meta">Active right now</div>
            </div>
            <span className="badge badge-ok"><span className="dot" />Current</span>
          </div>
        </div>
      </div>

      {/* Notifications + Data Export */}
      <div className="acct-split">
        <div className="card">
          <div className="card-head">
            <div className="card-icon warm"><Icon name="mail" size={20} /></div>
            <div className="card-titles">
              <div className="card-eyebrow">A.5 · Notifications <span className="preview-chip">Preview</span></div>
              <h3 className="card-title">Delivery preferences</h3>
              <p className="card-sub">Per-event channel rules are rolling out. Today, your existing notification preferences live under each module.</p>
            </div>
          </div>
          <div className="acct-notify">
            {[
              { label: 'Daily briefing', sub: 'Morning summary of pipeline movements' },
              { label: 'Pulse alerts', sub: 'P1 / P2 anomalies on tracked metrics' },
              { label: 'Salesforce sync errors', sub: 'Field mapping or push failures' },
              { label: 'Weekly digest', sub: 'Friday recap, recommended moves' },
            ].map((row) => (
              <div key={row.label} className="acct-notify-row">
                <div className="acct-notify-meta">
                  <div className="acct-notify-label">{row.label}</div>
                  <div className="acct-notify-sub">{row.sub}</div>
                </div>
                <div className="acct-notify-channels">
                  <span className="acct-channel"><Icon name="mail" size={11} />Email</span>
                  <span className="acct-channel"><Icon name="activity" size={11} />In-app</span>
                  <span className="acct-channel"><Icon name="bolt" size={11} />Push</span>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="card">
          <div className="card-head">
            <div className="card-icon"><Icon name="download" size={20} /></div>
            <div className="card-titles">
              <div className="card-eyebrow">A.6 · Portability</div>
              <h3 className="card-title">Your data</h3>
              <p className="card-sub">A copy of your profile, conversations, alerts, tasks, and audit summary. GDPR Article 15 / CCPA right to know.</p>
            </div>
          </div>
          <div style={{ marginTop: 12 }}>
            <DataExportButton authMode="internal" />
          </div>
        </div>
      </div>

      {/* Danger zone — preview */}
      <div className="card acct-danger">
        <div className="card-head">
          <div className="card-icon rose"><Icon name="alert" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow" style={{ color: 'var(--accent-2)' }}>
              A.7 · Danger zone <span className="preview-chip">Preview</span>
            </div>
            <h3 className="card-title">Close this account</h3>
            <p className="card-sub">Self-serve account close is rolling out. For now, contact support to close your account.</p>
          </div>
          <div className="card-aside">
            <a className="btn btn-rose btn-sm" href="mailto:support@clarionlabs.io?subject=Close%20my%20account">
              Contact support
            </a>
          </div>
        </div>
      </div>
    </>
  )
}
