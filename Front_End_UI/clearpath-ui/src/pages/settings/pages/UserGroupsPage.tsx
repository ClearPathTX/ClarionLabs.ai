import { useEffect, useMemo, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { PageBar } from '../SettingsShell'
import { Icon } from '../Icon'
import { UserGroupsPanel } from '../../saas/SaaSUserGroups'
import { saasApi, type CapabilityMatrixResponse, type CapabilityCatalogItem } from '../../../services/saasApi'
import { authApi } from '../../../services/authApi'
import { refreshCapabilityMatrix } from '../../../hooks/useCapability'

export function UserGroupsPage() {
  const [matrix, setMatrix] = useState<CapabilityMatrixResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState<string | null>(null)
  const [savingCell, setSavingCell] = useState<string | null>(null) // key = `${role}|${capKey}`

  // PR 3+5 RBAC refactor: read the org-membership role, not the legacy
  // `User.role` axis. Owners of SaaS workspaces have `User.role === 'client'`
  // but `membership.role === 'owner'` — the old check returned false for
  // them, silently locking everyone out of the matrix editor.
  const saasUser = saasApi.getUser()
  const authUser = authApi.getUser()
  const effectiveRole =
    saasUser?.membership?.role
    ?? authUser?.membership?.role
    ?? saasUser?.role
    ?? authUser?.role
    ?? null
  const isOwner = effectiveRole === 'owner'

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setErr(null)
    saasApi.getCapabilityMatrix()
      .then((m) => { if (!cancelled) setMatrix(m) })
      .catch((e) => {
        if (cancelled) return
        const msg = e instanceof Error ? e.message : String(e)
        // Non-admin → no permission to view RBAC. Render the panel-only fallback.
        if (!/forbidden|403/i.test(msg)) setErr(msg)
      })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [])

  // Group capabilities by category for rendering
  const grouped = useMemo(() => {
    if (!matrix) return new Map<string, CapabilityCatalogItem[]>()
    const map = new Map<string, CapabilityCatalogItem[]>()
    for (const c of matrix.capabilities) {
      if (!map.has(c.category)) map.set(c.category, [])
      map.get(c.category)!.push(c)
    }
    return map
  }, [matrix])

  const handleToggleCell = async (role: string, capabilityKey: string, nextValue: boolean) => {
    if (!matrix) return
    if (role === 'owner') return  // owner column locked
    if (!isOwner && matrix.editable_roles.includes(role)) {
      // Admin can see but not edit the role matrix; only owner can.
      setErr('Only the owner can edit role permissions.')
      setTimeout(() => setErr(null), 4000)
      return
    }
    const cellKey = `${role}|${capabilityKey}`
    setSavingCell(cellKey)

    // Optimistic update
    setMatrix((prev) => {
      if (!prev) return prev
      const nextMatrix = { ...prev.matrix }
      nextMatrix[role] = { ...nextMatrix[role], [capabilityKey]: nextValue }
      return { ...prev, matrix: nextMatrix }
    })

    try {
      await saasApi.toggleRoleCapability(role, capabilityKey, nextValue)
      // Bust the app-wide useCapability cache so other gated UI elsewhere
      // in the app re-evaluates with the new value on their next render.
      refreshCapabilityMatrix()
    } catch (e) {
      // Roll back
      setMatrix((prev) => {
        if (!prev) return prev
        const nextMatrix = { ...prev.matrix }
        nextMatrix[role] = { ...nextMatrix[role], [capabilityKey]: !nextValue }
        return { ...prev, matrix: nextMatrix }
      })
      setErr(e instanceof Error ? e.message : 'Failed to update capability')
      setTimeout(() => setErr(null), 4000)
    } finally {
      setSavingCell(null)
    }
  }

  return (
    <>
      <PageBar
        eyebrow="06 · Access scopes"
        title="User Groups"
        tag="Bundle teammates into scoped groups. Role defaults can be tuned per workspace; per-group overrides land on top."
      />

      {err && (
        <div className="msg error" role="alert">
          <Icon name="alert" size={14} /> {err}
        </div>
      )}

      {/* G.1 — Existing group CRUD (wired) */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon"><Icon name="user_group" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">G.1 · Active groups</div>
            <h3 className="card-title">Groups</h3>
            <p className="card-sub">Each group has a base role and a data scope. Create, edit, and assign members below.</p>
          </div>
        </div>
        <UserGroupsPanel />
      </div>

      {/* G.2 — Editable capability matrix */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon warm"><Icon name="shield" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">G.2 · Capability matrix</div>
            <h3 className="card-title">Role permissions</h3>
            <p className="card-sub">
              What each role can do across the workspace.
              {isOwner
                ? ' Click a cell to toggle — only the owner can change role defaults.'
                : ' Only the workspace owner can edit role defaults.'}
            </p>
          </div>
        </div>

        {loading ? (
          <div style={{ display: 'flex', justifyContent: 'center', padding: 32 }}>
            <Loader2 className="animate-spin" />
          </div>
        ) : !matrix ? (
          <div style={{ padding: 24, color: 'var(--ink-mute)', fontSize: 13 }}>
            Capability matrix unavailable. You may need admin or owner permission to view it.
          </div>
        ) : (
          <div className="rbac-matrix">
            <div className="rbac-head">
              <span>Capability</span>
              {matrix.roles.map((r) => (
                <span key={r} className="rbac-role-col">
                  {r}
                  {r === 'owner' && <span className="rbac-lock" title="Owner has every capability"><Icon name="shield" size={9} /></span>}
                </span>
              ))}
            </div>
            {Array.from(grouped.entries()).map(([category, caps]) => (
              <div key={category} className="rbac-cat">
                <div className="rbac-cat-head">{category}</div>
                {caps.map((c) => (
                  <div key={c.key} className="rbac-row">
                    <span className="rbac-cap">
                      <span className="rbac-cap-label">{c.label}</span>
                      {c.description && <span className="rbac-cap-desc">{c.description}</span>}
                    </span>
                    {matrix.roles.map((role) => {
                      const on = !!matrix.matrix[role]?.[c.key]
                      const locked = role === 'owner' || !isOwner
                      const cellKey = `${role}|${c.key}`
                      const saving = savingCell === cellKey
                      return (
                        <button
                          key={role}
                          type="button"
                          className={`rbac-cell${on ? ' on' : ''}${locked ? ' locked' : ''}${saving ? ' saving' : ''}`}
                          onClick={() => handleToggleCell(role, c.key, !on)}
                          disabled={locked || saving}
                          aria-label={`${role} ${on ? 'allowed' : 'denied'} ${c.label}`}
                          title={locked
                            ? (role === 'owner' ? 'Owner has every capability' : 'Only the owner can change role permissions')
                            : `Click to ${on ? 'deny' : 'allow'} ${role} ${c.label.toLowerCase()}`}
                        >
                          <Icon name={on ? 'check' : 'x'} size={12} />
                        </button>
                      )
                    })}
                  </div>
                ))}
              </div>
            ))}
          </div>
        )}
      </div>
    </>
  )
}
