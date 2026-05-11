import { useEffect, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { PageBar } from '../SettingsShell'
import { Icon } from '../Icon'
import { saasApi } from '../../../services/saasApi'
import { authApi } from '../../../services/authApi'
import { TIMEZONES } from '../../../constants/timezones'

interface OrgSettings {
  timezone: string
}

interface RetentionRow {
  label: string
  val: string
  desc: string
  tone: 'accent' | 'rose' | 'mute'
}
const RETENTION: RetentionRow[] = [
  { label: 'Salesforce snapshots',  val: 'Indefinite',  desc: 'Daily snapshots of mapped objects', tone: 'accent' },
  { label: 'Conversation history',  val: '12 months',   desc: 'Auto-purged or export beforehand',  tone: 'accent' },
  { label: 'Pulse insight history', val: '24 months',   desc: 'Generated insights & explanations', tone: 'accent' },
  { label: 'Audit log',             val: '7 years',     desc: 'Immutable · HIPAA aligned',         tone: 'rose'   },
  { label: 'Call recordings',       val: 'Never stored', desc: 'CTM holds source recordings',      tone: 'mute'   },
  { label: 'Deleted member data',   val: '30 days',     desc: 'Grace window · then purge per CCPA', tone: 'mute' },
]

const AUDIT_SAMPLES = [
  { who: 'Kevin R.',  what: 'Updated Salesforce field mapping · added "Patient Phone"', when: '12 min ago' },
  { who: 'Owner',     what: 'Invited 3 members to Performance Marketing group',         when: '2 hr ago' },
  { who: 'You',       what: 'Rotated production API key',                                when: 'Yesterday' },
  { who: 'Kevin R.',  what: 'Connected Meta Ads · 2 ad accounts',                        when: '2 days ago' },
]

export function OrganizationPage() {
  const user = authApi.getUser()
  const initials = ((user?.full_name || user?.email || 'CL')[0] || 'C').toUpperCase() +
    ((user?.full_name || user?.email || 'C').split(/\s+/)[1]?.[0] || 'L').toUpperCase()

  const [orgSettings, setOrgSettings] = useState<OrgSettings | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [msg, setMsg] = useState<{ kind: 'success' | 'error'; text: string } | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    saasApi.getOrgSettings()
      .then((data) => {
        if (cancelled) return
        const raw = (data as { settings?: { timezone?: string }; timezone?: string }).settings || data
        setOrgSettings({ timezone: (raw as { timezone?: string }).timezone || 'America/New_York' })
      })
      .catch(() => {
        if (cancelled) return
        setError('Failed to load org settings. Showing defaults.')
        setOrgSettings({ timezone: 'America/New_York' })
      })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [])

  const handleSave = async () => {
    if (!orgSettings) return
    setSaving(true)
    setMsg(null)
    try {
      await saasApi.updateOrgSettings({ settings: { timezone: orgSettings.timezone } })
      setMsg({ kind: 'success', text: 'Organization settings saved' })
      setTimeout(() => setMsg(null), 3000)
    } catch (err) {
      setMsg({ kind: 'error', text: err instanceof Error ? err.message : 'Failed to save' })
    } finally {
      setSaving(false)
    }
  }

  return (
    <>
      <PageBar
        eyebrow="09 · Workspace"
        title="Organization"
        tag="The workspace itself — identity, retention policies, audit, danger zone. Settings here apply to every member."
        right={
          <button className="btn btn-primary btn-sm" onClick={handleSave} disabled={saving || loading}>
            {saving ? <Loader2 size={14} className="animate-spin" /> : <Icon name="save" size={14} />}
            Save changes
          </button>
        }
      />

      {msg && (
        <div className={`msg ${msg.kind}`}>
          <Icon name={msg.kind === 'success' ? 'check' : 'alert'} size={14} />
          {msg.text}
        </div>
      )}
      {error && (
        <div className="msg error">
          <Icon name="alert" size={14} /> {error}
        </div>
      )}

      {/* Identity hero */}
      <div className="org-identity">
        <div className="org-identity-logo"><span>{initials}</span></div>
        <div className="org-identity-body">
          <div className="org-identity-eye">Workspace · Production</div>
          <h2 className="org-identity-name">{user?.company_name || 'Your Workspace'}<span className="dot">.</span></h2>
          <div className="org-identity-meta">
            <span>Healthcare</span>
            <span className="org-identity-dot">·</span>
            <span>{authApi.isInternal() ? 'Internal org' : 'SaaS org'}</span>
          </div>
        </div>
        <div className="org-identity-aside">
          <div className="org-stat">
            <div className="org-stat-val">—</div>
            <div className="org-stat-eye">On Clarion</div>
          </div>
          <div className="org-stat">
            <div className="org-stat-val">99.97%</div>
            <div className="org-stat-eye">Uptime · 30d</div>
          </div>
        </div>
      </div>

      {/* Identity form */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon"><Icon name="settings" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">O.1 · Identity</div>
            <h3 className="card-title">Workspace details</h3>
          </div>
        </div>
        {loading || !orgSettings ? (
          <div style={{ display: 'flex', justifyContent: 'center', padding: 32 }}>
            <Loader2 className="animate-spin" />
          </div>
        ) : (
          <div className="form-grid">
            <div className="field">
              <label>Workspace name</label>
              <input defaultValue={user?.company_name || ''} disabled />
              <span className="field-help">Workspace renaming is rolling out — contact support to change.</span>
            </div>
            <div className="field">
              <label>Primary timezone</label>
              <select
                value={orgSettings.timezone}
                onChange={(e) => setOrgSettings({ ...orgSettings, timezone: e.target.value })}
                aria-describedby={authApi.isInternal() ? 'tz-blast-radius' : undefined}
              >
                {TIMEZONES.map((tz) => (
                  <option key={tz.value} value={tz.value}>{tz.label}</option>
                ))}
              </select>
              <span className="field-help" id="tz-blast-radius">
                {authApi.isInternal()
                  ? 'Shared across all Clarion internal users — changing it shifts everyone’s reports and the time window queried from the warehouse.'
                  : 'Used for report scheduling and data display.'}
              </span>
            </div>
          </div>
        )}
      </div>

      {/* Retention — preview */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon rose"><Icon name="shield" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">O.2 · Retention <span className="preview-chip">Preview</span></div>
            <h3 className="card-title">Data lifecycle</h3>
            <p className="card-sub">How long Clarion keeps each category. PHI defaults are HIPAA-aligned. Configuration is rolling out.</p>
          </div>
        </div>
        <div className="org-retention">
          {RETENTION.map((r) => (
            <div key={r.label} className={`org-retention-row ${r.tone}`}>
              <div className="org-retention-label">{r.label}</div>
              <div className="org-retention-val">{r.val}</div>
              <div className="org-retention-desc">{r.desc}</div>
              <button className="btn btn-ghost btn-sm" disabled>Edit</button>
            </div>
          ))}
        </div>
      </div>

      {/* Audit — preview */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon"><Icon name="activity" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">O.3 · Audit <span className="preview-chip">Preview</span></div>
            <h3 className="card-title">Recent activity</h3>
            <p className="card-sub">Workspace-level audit stream is rolling out.</p>
          </div>
          <div className="card-aside">
            <button className="btn btn-ghost btn-sm" disabled>View all<Icon name="chevron_r" size={12} /></button>
          </div>
        </div>
        <div>
          {AUDIT_SAMPLES.map((a, i) => (
            <div key={i} className="org-audit-row">
              <div className="org-audit-dot" />
              <div style={{ flex: 1, minWidth: 0 }}>
                <div className="org-audit-what"><b>{a.who}</b> · {a.what}</div>
              </div>
              <div className="org-audit-when">{a.when}</div>
            </div>
          ))}
        </div>
      </div>

      {/* Danger zone — preview */}
      <div className="card acct-danger">
        <div className="card-head">
          <div className="card-icon rose"><Icon name="alert" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow" style={{ color: 'var(--accent-2)' }}>
              O.4 · Danger zone <span className="preview-chip">Preview</span>
            </div>
            <h3 className="card-title">Workspace operations</h3>
            <p className="card-sub">High-impact actions. Self-serve transfer / pause / delete is rolling out.</p>
          </div>
        </div>
        <div className="org-danger">
          <div className="org-danger-row">
            <div>
              <div className="org-danger-name">Transfer ownership</div>
              <div className="org-danger-sub">Hand the keys to another Admin. You become an Admin in their place.</div>
            </div>
            <button className="btn btn-secondary btn-sm" disabled>Transfer</button>
          </div>
          <div className="org-danger-row">
            <div>
              <div className="org-danger-name">Pause workspace</div>
              <div className="org-danger-sub">Suspend syncs &amp; alerts. Data stays put. Reversible.</div>
            </div>
            <button className="btn btn-secondary btn-sm" disabled>Pause</button>
          </div>
          <div className="org-danger-row danger">
            <div>
              <div className="org-danger-name">Delete workspace</div>
              <div className="org-danger-sub">After 30 days everything is purged. BAA terminates on confirmation.</div>
            </div>
            <a className="btn btn-rose btn-sm" href="mailto:support@clarionlabs.io?subject=Delete%20workspace">
              Contact support
            </a>
          </div>
        </div>
      </div>
    </>
  )
}
