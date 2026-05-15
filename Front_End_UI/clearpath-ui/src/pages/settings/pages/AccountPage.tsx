import { useState } from 'react'
import { Loader2 } from 'lucide-react'
import { PageBar } from '../SettingsShell'
import { Icon } from '../Icon'
import { authApi } from '../../../services/authApi'
import { saasApi } from '../../../services/saasApi'
import { validatePassword } from '../../../lib/passwordValidation'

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
        tag="Your profile and credentials. Workspace-level config lives under Organization."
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

      {/* Credentials — Change password (wired) */}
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

      {/* DEFERRED (Epic 07 — Design System Rollout, archived ClickUp tickets):
          - A.2 Two-factor Authentication      (ticket 86e1ajk4n)
          - A.4 Active sessions                (ticket 86e1ajk4w)
          - A.5 Notification delivery prefs    (ticket 86e1ajk5d)
          - A.6 Your data (per-category export) (ticket 86e1ajk5h)
          Restore from git history when the backend work is scheduled. */}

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
