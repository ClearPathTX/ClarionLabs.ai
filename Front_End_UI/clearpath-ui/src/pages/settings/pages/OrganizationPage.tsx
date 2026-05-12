import { useEffect, useMemo, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { PageBar } from '../SettingsShell'
import { Icon } from '../Icon'
import { saasApi, type AuditLogItem } from '../../../services/saasApi'
import { authApi } from '../../../services/authApi'
import { TIMEZONES } from '../../../constants/timezones'

interface OrgSettings {
  timezone: string
}

// DEFERRED (Epic 07 — Design System Rollout, archived ClickUp ticket 86e1ajk81):
// O.2 Data lifecycle / retention configuration. Restore RetentionRow + RETENTION
// from git history when backend retention APIs are scheduled.

const fmtRelative = (iso?: string) => {
  if (!iso) return ''
  const t = new Date(iso).getTime()
  const now = Date.now()
  const diff = Math.max(0, now - t)
  const s = Math.floor(diff / 1000)
  if (s < 60) return `${s}s ago`
  const m = Math.floor(s / 60)
  if (m < 60) return `${m} min ago`
  const h = Math.floor(m / 60)
  if (h < 24) return `${h} hr ago`
  const d = Math.floor(h / 24)
  if (d < 7) return `${d}d ago`
  return new Date(iso).toLocaleDateString()
}

const fmtAction = (a: AuditLogItem) => {
  const verb = a.action.replace(/_/g, ' ')
  const noun = a.resource_type.replace(/_/g, ' ')
  return a.resource_id ? `${verb} ${noun} · ${a.resource_id}` : `${verb} ${noun}`
}

const isoDaysAgo = (days: number) => {
  const d = new Date()
  d.setDate(d.getDate() - days)
  return d.toISOString().slice(0, 10)
}

export function OrganizationPage() {
  const user = authApi.getUser()
  const initials = ((user?.full_name || user?.email || 'CL')[0] || 'C').toUpperCase() +
    ((user?.full_name || user?.email || 'C').split(/\s+/)[1]?.[0] || 'L').toUpperCase()

  const [orgSettings, setOrgSettings] = useState<OrgSettings | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [msg, setMsg] = useState<{ kind: 'success' | 'error'; text: string } | null>(null)

  // Audit stream
  const [auditItems, setAuditItems] = useState<AuditLogItem[]>([])
  const [auditLoading, setAuditLoading] = useState(false)
  const [auditError, setAuditError] = useState<string | null>(null)
  const [downloading, setDownloading] = useState(false)
  // Filters — bound to the /saas/admin/audit/logs query params
  const [filterAction, setFilterAction] = useState<string>('')
  const [filterResource, setFilterResource] = useState<string>('')
  const [filterDays, setFilterDays] = useState<number>(90)

  // Transfer ownership modal
  const [showTransfer, setShowTransfer] = useState(false)
  const [transferEmail, setTransferEmail] = useState('')
  const [transferConfirm, setTransferConfirm] = useState('')
  const [transferring, setTransferring] = useState(false)
  const [transferErr, setTransferErr] = useState<string | null>(null)

  const isOwner = useMemo(() => {
    const u = authApi.getUser() as { role?: string } | null
    return u?.role === 'owner'
  }, [])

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

  // Load audit entries — re-runs when any filter changes
  useEffect(() => {
    let cancelled = false
    setAuditLoading(true)
    setAuditError(null)
    saasApi.getAuditLogs({
      date_from: isoDaysAgo(filterDays),
      date_to: new Date().toISOString().slice(0, 10),
      action: filterAction || undefined,
      resource_type: filterResource || undefined,
      page: 1,
      page_size: 20,
    })
      .then((resp) => {
        if (cancelled) return
        setAuditItems(resp.items || [])
      })
      .catch((e) => {
        if (cancelled) return
        // 403 (non-admin) is expected for some users — leave audit empty quietly
        const msg = e instanceof Error ? e.message : String(e)
        if (!/forbidden|403/i.test(msg)) setAuditError(msg)
      })
      .finally(() => { if (!cancelled) setAuditLoading(false) })
    return () => { cancelled = true }
  }, [filterAction, filterResource, filterDays])

  const handleDownloadAudit = async () => {
    setDownloading(true)
    try {
      await saasApi.downloadAuditExport({
        date_from: isoDaysAgo(filterDays),
        date_to: new Date().toISOString().slice(0, 10),
        format: 'csv',
      })
    } catch (e) {
      setAuditError(e instanceof Error ? e.message : 'Failed to download audit export')
    } finally {
      setDownloading(false)
    }
  }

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

  const handleConfirmTransfer = async () => {
    setTransferErr(null)
    if (!transferEmail.trim()) {
      setTransferErr('Enter the new owner’s email')
      return
    }
    if (transferEmail.trim().toLowerCase() !== transferConfirm.trim().toLowerCase()) {
      setTransferErr('Confirmation email does not match')
      return
    }
    setTransferring(true)
    try {
      await saasApi.transferOrganizationOwnership(transferEmail.trim(), transferConfirm.trim())
      setShowTransfer(false)
      setTransferEmail('')
      setTransferConfirm('')
      setMsg({
        kind: 'success',
        text: `Ownership transferred to ${transferEmail.trim()}. You are now an admin.`,
      })
      setTimeout(() => window.location.reload(), 2500)
    } catch (e) {
      setTransferErr(e instanceof Error ? e.message : 'Failed to transfer ownership')
    } finally {
      setTransferring(false)
    }
  }

  return (
    <>
      <PageBar
        eyebrow="09 · Workspace"
        title="Organization"
        tag="The workspace itself — identity, audit, danger zone. Settings here apply to every member."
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

      {/* DEFERRED: O.2 Data lifecycle (retention) — see ClickUp 86e1ajk81 */}

      {/* Audit — wired to /saas/admin/audit/logs */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon"><Icon name="activity" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">O.3 · Audit</div>
            <h3 className="card-title">Recent activity</h3>
            <p className="card-sub">Workspace-level audit stream — HIPAA-aligned immutable log. Filter by action, resource, or window.</p>
          </div>
          <div className="card-aside">
            <button
              className="btn btn-ghost btn-sm"
              onClick={handleDownloadAudit}
              disabled={downloading}
              title="Download CSV export for the selected window"
            >
              {downloading ? <Loader2 size={12} className="animate-spin" /> : <Icon name="download" size={12} />}
              Export CSV<Icon name="chevron_r" size={12} />
            </button>
          </div>
        </div>

        {/* Filter strip */}
        <div className="audit-filters">
          <label className="audit-filter">
            <span>Window</span>
            <select value={filterDays} onChange={(e) => setFilterDays(Number(e.target.value))}>
              <option value={7}>Last 7 days</option>
              <option value={30}>Last 30 days</option>
              <option value={90}>Last 90 days</option>
              <option value={365}>Last 365 days</option>
            </select>
          </label>
          <label className="audit-filter">
            <span>Action</span>
            <select value={filterAction} onChange={(e) => setFilterAction(e.target.value)}>
              <option value="">All actions</option>
              <option value="create">create</option>
              <option value="update">update</option>
              <option value="delete">delete</option>
              <option value="view">view</option>
              <option value="export">export</option>
              <option value="login_success">login (success)</option>
              <option value="login_failure">login (failure)</option>
            </select>
          </label>
          <label className="audit-filter">
            <span>Resource</span>
            <input
              type="text"
              placeholder="e.g. salesforce_mapping_fields"
              value={filterResource}
              onChange={(e) => setFilterResource(e.target.value)}
            />
          </label>
          {(filterAction || filterResource || filterDays !== 90) && (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => { setFilterAction(''); setFilterResource(''); setFilterDays(90) }}
            >
              Reset
            </button>
          )}
        </div>

        {auditError && (
          <div className="msg error" style={{ marginTop: 12 }}>
            <Icon name="alert" size={14} /> {auditError}
          </div>
        )}
        <div>
          {auditLoading ? (
            <div style={{ display: 'flex', justifyContent: 'center', padding: 24 }}>
              <Loader2 className="animate-spin" size={18} />
            </div>
          ) : auditItems.length === 0 ? (
            <div
              style={{
                padding: 24,
                textAlign: 'center',
                color: 'var(--ink-mute)',
                fontSize: 13,
                fontStyle: 'italic',
              }}
            >
              No recent audit events.
            </div>
          ) : (
            auditItems.map((a) => (
              <div key={a.id} className="org-audit-row">
                <div className="org-audit-dot" />
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div className="org-audit-what">
                    <b>{a.user_name || a.user_email || 'System'}</b> · {fmtAction(a)}
                  </div>
                </div>
                <div className="org-audit-when" title={a.created_at}>{fmtRelative(a.created_at)}</div>
              </div>
            ))
          )}
        </div>
      </div>

      {/* Danger zone — transfer only (no pause / delete is contact-support) */}
      <div className="card acct-danger">
        <div className="card-head">
          <div className="card-icon rose"><Icon name="alert" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow" style={{ color: 'var(--accent-2)' }}>
              O.4 · Danger zone
            </div>
            <h3 className="card-title">Workspace operations</h3>
            <p className="card-sub">High-impact actions. Transfer is self-serve; deletion still goes through support.</p>
          </div>
        </div>
        <div className="org-danger">
          <div className="org-danger-row">
            <div>
              <div className="org-danger-name">Transfer ownership</div>
              <div className="org-danger-sub">
                Hand the keys to another active member. You become an Admin in their place.
                {!isOwner && <> Only the current owner can perform this transfer.</>}
              </div>
            </div>
            <button
              className="btn btn-secondary btn-sm"
              onClick={() => setShowTransfer(true)}
              disabled={!isOwner}
              title={!isOwner ? 'Only the current owner can transfer ownership' : 'Transfer ownership'}
            >
              Transfer
            </button>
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

      {showTransfer && (
        <div
          className="pb-delete-overlay"
          role="dialog"
          aria-modal="true"
          aria-labelledby="transfer-title"
          onClick={(e) => {
            if (e.target === e.currentTarget && !transferring) setShowTransfer(false)
          }}
        >
          <div className="pb-delete-modal" style={{ maxWidth: 480 }}>
            <h3 id="transfer-title">Transfer ownership</h3>
            <p>
              The new owner gains full control of this workspace, including billing and danger-zone actions.
              You’ll be reduced to an Admin. The new owner must already be an active member.
            </p>
            <div className="form-grid full" style={{ gap: 12 }}>
              <div className="field">
                <label>New owner email</label>
                <input
                  type="email"
                  value={transferEmail}
                  onChange={(e) => setTransferEmail(e.target.value)}
                  placeholder="member@yourco.com"
                  autoFocus
                  disabled={transferring}
                />
              </div>
              <div className="field">
                <label>Confirm new owner email</label>
                <input
                  type="email"
                  value={transferConfirm}
                  onChange={(e) => setTransferConfirm(e.target.value)}
                  placeholder="member@yourco.com"
                  disabled={transferring}
                />
                <span className="field-help">Re-type to guard against typos.</span>
              </div>
            </div>
            {transferErr && (
              <div className="msg error" style={{ marginTop: 14, marginBottom: 0 }}>
                <Icon name="alert" size={14} /> {transferErr}
              </div>
            )}
            <div className="pb-delete-actions" style={{ marginTop: 18 }}>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setShowTransfer(false)}
                disabled={transferring}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-rose btn-sm"
                onClick={handleConfirmTransfer}
                disabled={transferring || !transferEmail.trim() || !transferConfirm.trim()}
              >
                {transferring ? 'Transferring…' : 'Transfer ownership'}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
