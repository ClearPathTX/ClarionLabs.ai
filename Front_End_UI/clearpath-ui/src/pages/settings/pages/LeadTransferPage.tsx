import { useEffect, useState } from 'react'
import { Loader2, Plus, Power, Play, Edit2, Trash2, RefreshCw } from 'lucide-react'
import { PageBar } from '../SettingsShell'
import { Icon } from '../Icon'
import { authApi } from '../../../services/authApi'
import { API_URL } from '../../../config'

interface TransferConfig {
  org_id: string
  org_name: string
  enabled: boolean
  source_lead_sources: string[]
}
interface TransferStatus {
  org_id: string
  pending_count: number
  last_run?: { ran_at: string; transferred: number; skipped_dup: number }
}

/**
 * Internal-only admin tab. Lifted from the legacy Settings.tsx lead-transfer
 * tab. Functional CRUD preserved; visual treatment matches the new shell.
 *
 * A redesign of this surface is scheduled — see the ClickUp ticket for the
 * follow-up. Don't gold-plate here.
 */
export function LeadTransferPage() {
  const [configs, setConfigs] = useState<TransferConfig[]>([])
  const [statuses, setStatuses] = useState<TransferStatus[]>([])
  const [availableOrgs, setAvailableOrgs] = useState<{ id: string; name: string }[]>([])
  const [availableSources, setAvailableSources] = useState<string[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  // Structured error breakdown — captured when the trigger or any backend
  // op returns a richer payload than a plain string. Surfaces status code,
  // backend error type, and any per-record failure list so the user can
  // see WHY a transfer failed rather than the generic "Failed to ___".
  const [errorDetail, setErrorDetail] = useState<{
    operation: string
    status?: number
    errorType?: string
    message: string
    failures?: Array<{ record_id?: string; reason: string }>
    hint?: string
  } | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const [showAdd, setShowAdd] = useState(false)
  const [newOrgId, setNewOrgId] = useState('')
  const [newSources, setNewSources] = useState<string[]>([])
  const [editingOrgId, setEditingOrgId] = useState<string | null>(null)
  const [editingSources, setEditingSources] = useState<string[]>([])
  const [triggering, setTriggering] = useState<string | null>(null)

  const headers = () => ({
    Authorization: `Bearer ${authApi.getToken()}`,
    'Content-Type': 'application/json',
  })

  const fetchAll = async () => {
    setLoading(true)
    setError(null)
    try {
      const [cfg, st, orgs, src] = await Promise.all([
        fetch(`${API_URL}/admin/sf-lead-transfer/configs`, { headers: headers() }),
        fetch(`${API_URL}/admin/sf-lead-transfer/status`, { headers: headers() }),
        fetch(`${API_URL}/admin/sf-lead-transfer/available-orgs`, { headers: headers() }),
        fetch(`${API_URL}/admin/sf-lead-transfer/available-lead-sources`, { headers: headers() }),
      ])
      if (cfg.ok) setConfigs((await cfg.json()).configs || [])
      if (st.ok) setStatuses((await st.json()).statuses || [])
      if (orgs.ok) setAvailableOrgs((await orgs.json()).orgs || [])
      if (src.ok) setAvailableSources((await src.json()).lead_sources || [])
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load transfer data')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { fetchAll() }, [])

  const handleCreate = async () => {
    if (!newOrgId || newSources.length === 0) {
      setError('Select a target org and at least one lead source')
      return
    }
    try {
      const r = await fetch(`${API_URL}/admin/sf-lead-transfer/configs`, {
        method: 'POST', headers: headers(),
        body: JSON.stringify({ target_org_id: newOrgId, source_lead_sources: newSources }),
      })
      if (r.ok) {
        setSuccess('Transfer configuration created')
        setShowAdd(false); setNewOrgId(''); setNewSources([])
        fetchAll()
      } else {
        const err = await r.json().catch(() => ({}))
        setError(err.detail || 'Failed to create config')
      }
    } catch { setError('Failed to create config') }
  }

  const handleUpdate = async (orgId: string, sources?: string[], enabled?: boolean) => {
    try {
      const body: Record<string, unknown> = {}
      if (sources) body.source_lead_sources = sources
      if (enabled !== undefined) body.enabled = enabled
      const r = await fetch(`${API_URL}/admin/sf-lead-transfer/configs/${orgId}`, {
        method: 'PUT', headers: headers(), body: JSON.stringify(body),
      })
      if (r.ok) {
        setSuccess('Transfer configuration updated')
        setEditingOrgId(null)
        fetchAll()
      } else {
        const err = await r.json().catch(() => ({}))
        setError(err.detail || 'Failed to update config')
      }
    } catch { setError('Failed to update config') }
  }

  const handleDelete = async (orgId: string) => {
    if (!confirm('Remove this transfer configuration?')) return
    try {
      const r = await fetch(`${API_URL}/admin/sf-lead-transfer/configs/${orgId}`, {
        method: 'DELETE', headers: headers(),
      })
      if (r.ok) {
        setSuccess('Transfer configuration removed')
        fetchAll()
      } else setError('Failed to delete config')
    } catch { setError('Failed to delete config') }
  }

  const handleTrigger = async (orgId?: string) => {
    setError(null)
    setErrorDetail(null)
    try {
      setTriggering(orgId || 'all')
      const r = await fetch(`${API_URL}/admin/sf-lead-transfer/trigger`, {
        method: 'POST', headers: headers(),
        body: JSON.stringify({ target_org_id: orgId || null, dry_run: false }),
      })
      if (r.ok) {
        const data = await r.json()
        setSuccess(`Transfer dispatched (task: ${data.task_id?.slice(0, 8)}…)`)
        setTimeout(fetchAll, 3000)
        return
      }
      // Failure — try to parse a structured backend error so the user
      // can see WHY rather than just a generic message.
      let body: unknown = null
      try { body = await r.json() } catch { /* non-JSON */ }
      const op = orgId ? `Run transfer for org ${orgId.slice(0, 8)}…` : 'Run all transfers'
      const detail = (body as { detail?: unknown })?.detail
      const errorType = (body as { error_type?: string })?.error_type
      const failures = (body as { failures?: Array<{ record_id?: string; reason: string }> })?.failures
      const hint = (body as { hint?: string })?.hint

      if (typeof detail === 'string') {
        setError(detail)
      } else if (detail && typeof detail === 'object') {
        // FastAPI sometimes returns detail as an object with its own message field
        const d = detail as { message?: string; reason?: string }
        setError(d.message || d.reason || 'Transfer failed')
      } else {
        setError(r.status >= 500 ? 'Transfer worker error' : 'Transfer failed')
      }
      setErrorDetail({
        operation: op,
        status: r.status,
        errorType,
        message: typeof detail === 'string' ? detail : ((detail as { message?: string })?.message || `HTTP ${r.status}`),
        failures: Array.isArray(failures) ? failures : undefined,
        hint,
      })
    } catch (e) {
      setError('Failed to trigger transfer')
      setErrorDetail({
        operation: orgId ? 'Run transfer' : 'Run all transfers',
        message: e instanceof Error ? e.message : 'Network error',
      })
    } finally { setTriggering(null) }
  }

  const toggleSource = (s: string, arr: string[], setArr: (next: string[]) => void) => {
    if (arr.includes(s)) setArr(arr.filter((x) => x !== s))
    else setArr([...arr, s])
  }

  return (
    <>
      <PageBar
        eyebrow="10 · Internal · Routing"
        title="Lead Transfer"
        tag="Forward Meta-originated Salesforce leads to external tenant orgs. Internal-org admin only."
        right={
          <>
            <button className="btn btn-secondary btn-sm" onClick={fetchAll} title="Refresh">
              <RefreshCw size={14} />
            </button>
            <button
              className="btn btn-secondary btn-sm"
              onClick={() => handleTrigger()}
              disabled={triggering === 'all'}
            >
              {triggering === 'all' ? 'Running…' : 'Run All Now'}
            </button>
            <button className="btn btn-primary btn-sm" onClick={() => { setShowAdd(true); setNewOrgId(''); setNewSources([]) }}>
              <Plus size={14} /> Add config
            </button>
          </>
        }
      />

      {error && (
        <div className="msg error">
          <Icon name="alert" size={14} /> {error}
          <button
            className="btn btn-ghost btn-sm"
            style={{ marginLeft: 'auto' }}
            onClick={() => { setError(null); setErrorDetail(null) }}
          >
            Dismiss
          </button>
        </div>
      )}
      {errorDetail && (
        <div className="lt-error-detail" role="alert">
          <div className="lt-error-detail-head">
            <Icon name="alert" size={14} />
            <span><b>{errorDetail.operation}</b> failed</span>
            {errorDetail.status && (
              <span className="lt-error-detail-tag">HTTP {errorDetail.status}</span>
            )}
            {errorDetail.errorType && (
              <span className="lt-error-detail-tag">{errorDetail.errorType}</span>
            )}
          </div>
          <div className="lt-error-detail-msg">{errorDetail.message}</div>
          {errorDetail.failures && errorDetail.failures.length > 0 && (
            <div className="lt-error-detail-failures">
              <div className="lt-error-detail-failures-eye">
                {errorDetail.failures.length} record{errorDetail.failures.length === 1 ? '' : 's'} failed
              </div>
              <ul>
                {errorDetail.failures.slice(0, 8).map((f, i) => (
                  <li key={i}>
                    {f.record_id && <span className="lt-error-detail-rid">{f.record_id}</span>}
                    {f.reason}
                  </li>
                ))}
                {errorDetail.failures.length > 8 && (
                  <li className="lt-error-detail-more">
                    +{errorDetail.failures.length - 8} more — check the audit log for the full list
                  </li>
                )}
              </ul>
            </div>
          )}
          {errorDetail.hint && (
            <div className="lt-error-detail-hint">
              <Icon name="info" size={11} /> {errorDetail.hint}
            </div>
          )}
        </div>
      )}
      {success && (
        <div className="msg success">
          <Icon name="check" size={14} /> {success}
          <button className="btn btn-ghost btn-sm" style={{ marginLeft: 'auto' }} onClick={() => setSuccess(null)}>Dismiss</button>
        </div>
      )}

      <div className="card">
        <div className="card-head">
          <div className="card-icon"><Icon name="shuffle" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">LT.1 · Active routes</div>
            <h3 className="card-title">Transfer configurations</h3>
            <p className="card-sub">
              Each target org receives the listed lead sources on a recurring schedule.
              {configs.length > 0 && <> {configs.length} {configs.length === 1 ? 'route' : 'routes'} configured.</>}
            </p>
          </div>
        </div>
        {loading ? (
          <div style={{ display: 'flex', justifyContent: 'center', padding: 24, color: 'var(--ink-mute)' }}>
            <Loader2 className="animate-spin" />
          </div>
        ) : configs.length === 0 && !showAdd ? (
          <div
            style={{
              padding: 32,
              textAlign: 'center',
              color: 'var(--ink-mute)',
              fontSize: 13,
              background: 'var(--surface-2)',
              border: '1px dashed var(--hairline)',
              borderRadius: 'var(--r-md)',
            }}
          >
            No transfer configurations yet. Click <b>Add config</b> to set one up.
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {configs.map((c) => {
              const st = statuses.find((s) => s.org_id === c.org_id)
              const isEditing = editingOrgId === c.org_id
              return (
                <div key={c.org_id} className="lt-config-row">
                  <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 8 }}>
                    <div className="lt-config-name">
                      {c.org_name}
                    </div>
                    <span className={`badge ${c.enabled ? 'badge-ok' : 'badge-mute'}`}>
                      {c.enabled ? <><span className="dot" /> Active</> : 'Disabled'}
                    </span>
                    <button
                      className="btn btn-secondary btn-sm btn-icon"
                      onClick={() => handleUpdate(c.org_id, undefined, !c.enabled)}
                      title={c.enabled ? 'Disable' : 'Enable'}
                    >
                      <Power size={14} />
                    </button>
                    <button
                      className="btn btn-secondary btn-sm btn-icon"
                      onClick={() => { setEditingOrgId(c.org_id); setEditingSources(c.source_lead_sources || []) }}
                      title="Edit sources"
                    >
                      <Edit2 size={14} />
                    </button>
                    <button
                      className="btn btn-secondary btn-sm btn-icon"
                      onClick={() => handleTrigger(c.org_id)}
                      disabled={triggering === c.org_id}
                      title="Run now"
                    >
                      <Play size={14} />
                    </button>
                    <button
                      className="btn btn-secondary btn-sm btn-icon"
                      onClick={() => handleDelete(c.org_id)}
                      style={{ color: 'var(--accent-2)' }}
                      title="Remove"
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                  {!isEditing && c.source_lead_sources?.length > 0 && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 6 }}>
                      {c.source_lead_sources.map((s) => (
                        <span key={s} className="badge badge-warn">{s}</span>
                      ))}
                    </div>
                  )}
                  {isEditing && (
                    <div style={{ marginTop: 10 }}>
                      <div style={{ fontSize: 12, color: 'var(--ink-mute)', marginBottom: 6 }}>Select lead sources:</div>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                        {availableSources.map((s) => (
                          <button
                            key={s}
                            type="button"
                            className={`badge ${editingSources.includes(s) ? 'badge-warn' : 'badge-mute'}`}
                            onClick={() => toggleSource(s, editingSources, setEditingSources)}
                            style={{ cursor: 'pointer' }}
                          >
                            {s}
                          </button>
                        ))}
                      </div>
                      <div style={{ display: 'flex', gap: 8, marginTop: 12 }}>
                        <button className="btn btn-primary btn-sm" onClick={() => handleUpdate(c.org_id, editingSources)}>
                          Save
                        </button>
                        <button className="btn btn-ghost btn-sm" onClick={() => setEditingOrgId(null)}>Cancel</button>
                      </div>
                    </div>
                  )}
                  {st?.last_run && (
                    <div style={{ marginTop: 10, display: 'flex', gap: 18, fontSize: 12, color: 'var(--ink-mute)', fontFamily: 'var(--f-mono)' }}>
                      <span>Last run: {new Date(st.last_run.ran_at).toLocaleString()}</span>
                      <span>Transferred: {st.last_run.transferred}</span>
                      <span>Skipped: {st.last_run.skipped_dup}</span>
                      {st.pending_count > 0 && (
                        <span style={{ color: 'var(--warn)' }}>{st.pending_count} pending</span>
                      )}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </div>

      {showAdd && (
        <div className="card">
          <div className="card-head">
            <div className="card-icon"><Plus size={20} /></div>
            <div className="card-titles">
              <div className="card-eyebrow">New configuration</div>
              <h3 className="card-title">Add target org</h3>
            </div>
          </div>
          <div className="form-grid full">
            <div className="field">
              <label>Target organization</label>
              <select value={newOrgId} onChange={(e) => setNewOrgId(e.target.value)}>
                <option value="">Select an organization…</option>
                {availableOrgs
                  .filter((org) => !configs.some((c) => c.org_id === org.id))
                  .map((org) => (
                    <option key={org.id} value={org.id}>{org.name}</option>
                  ))}
              </select>
            </div>
            <div className="field">
              <label>Lead sources to transfer</label>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, padding: '8px 0' }}>
                {availableSources.map((s) => (
                  <button
                    key={s}
                    type="button"
                    className={`badge ${newSources.includes(s) ? 'badge-warn' : 'badge-mute'}`}
                    onClick={() => toggleSource(s, newSources, setNewSources)}
                    style={{ cursor: 'pointer' }}
                  >
                    {s}
                  </button>
                ))}
                {availableSources.length === 0 && (
                  <span style={{ fontSize: 12, color: 'var(--ink-mute)' }}>
                    No lead sources available.
                  </span>
                )}
              </div>
            </div>
          </div>
          <div style={{ display: 'flex', gap: 10, marginTop: 14 }}>
            <button
              className="btn btn-primary"
              onClick={handleCreate}
              disabled={!newOrgId || newSources.length === 0}
            >
              Create configuration
            </button>
            <button className="btn btn-ghost" onClick={() => setShowAdd(false)}>Cancel</button>
          </div>
        </div>
      )}
    </>
  )
}
