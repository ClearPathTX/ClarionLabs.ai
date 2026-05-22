import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { Loader2 } from 'lucide-react'
import { Icon } from '../Icon'
import { useToast } from '../../../components/ui/Toast'
import type {
  UFARole,
  UserFacilityAssignment,
} from '../../../services/saasApi'
import type { UseFacilitiesMappingDataResult } from './useFacilitiesMappingData'

interface Props {
  data: UseFacilitiesMappingDataResult
}

const ROLE_OPTIONS: UFARole[] = ['viewer', 'editor', 'admin']

/**
 * Section 07 — User Access.
 *
 * Block A: read-only info card explaining org-level access.
 * Block B: per-facility user assignment CRUD.
 *
 * NOTE: `data.orgMembers` is currently `[]` (hook TODO). Until the org
 * members endpoint is wired up, the "Add user" form accepts a raw
 * `user_id` integer. Replace with a typed autocomplete once orgMembers
 * is populated.
 */
export function UserAccessBody({ data }: Props) {
  const toast = useToast()
  const { facilities } = data

  const activeFacilities = useMemo(
    () => facilities.filter((f) => f.is_active),
    [facilities],
  )

  // --- Local state for Block B (facility selector + loaded UFAs)
  const [selectedFacilityId, setSelectedFacilityId] = useState<string>(
    () => activeFacilities[0]?.id ?? '',
  )
  const [assignments, setAssignments] = useState<UserFacilityAssignment[]>([])
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  // If facilities arrive after first mount, seed the selector.
  useEffect(() => {
    if (!selectedFacilityId && activeFacilities.length > 0) {
      setSelectedFacilityId(activeFacilities[0].id)
    }
  }, [activeFacilities, selectedFacilityId])

  // Load UFAs whenever the selected facility changes.
  useEffect(() => {
    if (!selectedFacilityId) {
      setAssignments([])
      return
    }
    let cancelled = false
    setLoading(true)
    setLoadError(null)
    data
      .loadFacilityUsers(selectedFacilityId)
      .then((rows) => {
        if (!cancelled) setAssignments(rows)
      })
      .catch((e: unknown) => {
        if (!cancelled) {
          setLoadError(e instanceof Error ? e.message : 'Failed to load facility users')
          setAssignments([])
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [selectedFacilityId, data])

  const selectedFacility = activeFacilities.find((f) => f.id === selectedFacilityId)

  // --- Add-user form state
  const [showAddForm, setShowAddForm] = useState(false)
  const [newUserId, setNewUserId] = useState('')
  const [newRole, setNewRole] = useState<UFARole>('viewer')
  const [submitting, setSubmitting] = useState(false)

  const [updatingId, setUpdatingId] = useState<string | null>(null)
  const [removingId, setRemovingId] = useState<string | null>(null)

  const handleAdd = async (e: FormEvent) => {
    e.preventDefault()
    const parsed = parseInt(newUserId.trim(), 10)
    if (!selectedFacilityId || !Number.isFinite(parsed) || parsed <= 0) {
      toast.error('User ID must be a positive integer')
      return
    }
    setSubmitting(true)
    try {
      const created = await data.assignUserToFacility(selectedFacilityId, {
        user_id: parsed,
        role: newRole,
      })
      setAssignments((prev) => [...prev, created])
      toast.success('User added to facility')
      setNewUserId('')
      setNewRole('viewer')
      setShowAddForm(false)
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to add user')
    } finally {
      setSubmitting(false)
    }
  }

  const handleRoleChange = async (assignment: UserFacilityAssignment, role: UFARole) => {
    if (role === assignment.role) return
    setUpdatingId(assignment.id)
    try {
      const updated = await data.updateUserAssignment(selectedFacilityId, assignment.id, { role })
      setAssignments((prev) => prev.map((a) => (a.id === assignment.id ? updated : a)))
      toast.success('Role updated')
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to update role')
    } finally {
      setUpdatingId(null)
    }
  }

  const handleRemove = async (assignment: UserFacilityAssignment) => {
    const label = assignment.user_email ?? assignment.user_full_name ?? `user #${assignment.user_id}`
    if (!window.confirm(`Remove ${label} from this facility?`)) return
    setRemovingId(assignment.id)
    try {
      await data.removeUserAssignment(selectedFacilityId, assignment.id)
      setAssignments((prev) => prev.filter((a) => a.id !== assignment.id))
      toast.success('User removed from facility')
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to remove user')
    } finally {
      setRemovingId(null)
    }
  }

  return (
    <div style={{ display: 'grid', gap: 16 }}>
      {/* ------------------------------------------------------------------
       * Block A — Org-level access (read-only info card)
       * ------------------------------------------------------------------ */}
      <div
        className="card"
        style={{
          padding: 16,
          background: 'var(--surface-2)',
          display: 'flex',
          gap: 12,
          alignItems: 'flex-start',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            width: 32,
            height: 32,
            borderRadius: 'var(--r-md)',
            background: 'var(--surface-1, transparent)',
            border: '1px solid var(--hairline)',
            color: 'var(--accent)',
            flexShrink: 0,
          }}
        >
          <Icon name="info" size={16} />
        </div>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontWeight: 600, color: 'var(--ink)', marginBottom: 4 }}>
            Org admins see every facility automatically
          </div>
          <p
            style={{
              margin: 0,
              fontSize: 13,
              color: 'var(--ink-soft)',
              lineHeight: 1.5,
            }}
          >
            Users with Admin or Owner role at the organization level have implicit access to every
            facility. The table below scopes <em>non-admin</em> users to specific facilities. To
            manage org-level membership, go to{' '}
            <a
              href="/settings/team"
              style={{
                color: 'var(--accent)',
                textDecoration: 'underline',
                textUnderlineOffset: 2,
              }}
            >
              Settings → Team
            </a>
            .
          </p>
        </div>
      </div>

      {/* ------------------------------------------------------------------
       * Block B — Per-facility users
       * ------------------------------------------------------------------ */}
      <div className="card" style={{ padding: 0 }}>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '12px 16px',
            borderBottom: '1px solid var(--hairline)',
            gap: 12,
            flexWrap: 'wrap',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flex: 1, minWidth: 220 }}>
            <span
              style={{
                fontFamily: 'var(--f-mono)',
                fontSize: 11,
                letterSpacing: '0.14em',
                textTransform: 'uppercase',
                color: 'var(--ink-mute)',
              }}
            >
              Facility
            </span>
            <select
              value={selectedFacilityId}
              onChange={(e) => setSelectedFacilityId(e.target.value)}
              disabled={activeFacilities.length === 0}
              aria-label="Choose facility"
              style={{
                background: 'var(--surface-2)',
                border: '1px solid var(--hairline)',
                borderRadius: 'var(--r-md)',
                color: 'var(--ink)',
                fontSize: 13,
                padding: '6px 8px',
                outline: 'none',
                minWidth: 200,
              }}
            >
              {activeFacilities.length === 0 ? (
                <option value="">No facilities</option>
              ) : (
                activeFacilities.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name}
                  </option>
                ))
              )}
            </select>
            {selectedFacility && (
              <span style={{ fontSize: 12, color: 'var(--ink-mute)' }}>
                {assignments.length} scoped user{assignments.length === 1 ? '' : 's'}
              </span>
            )}
          </div>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={() => setShowAddForm((s) => !s)}
            disabled={!selectedFacilityId}
          >
            <Icon name={showAddForm ? 'x' : 'plus'} size={13} />
            {showAddForm ? 'Cancel' : 'Add user'}
          </button>
        </div>

        {/* Add-user form */}
        {showAddForm && selectedFacilityId && (
          <form
            onSubmit={handleAdd}
            style={{
              display: 'flex',
              gap: 8,
              padding: 12,
              borderBottom: '1px solid var(--hairline)',
              background: 'var(--surface-2)',
              flexWrap: 'wrap',
              alignItems: 'center',
            }}
          >
            {/* TODO(epic-12-phase-8b): replace user_id text input with a typed
                autocomplete once orgMembers endpoint exists in saasApi. */}
            <input
              type="number"
              min={1}
              value={newUserId}
              onChange={(e) => setNewUserId(e.target.value)}
              placeholder="User ID (numeric)"
              disabled={submitting}
              required
              style={{
                background: 'var(--surface-1, var(--surface-2))',
                border: '1px solid var(--hairline)',
                borderRadius: 'var(--r-md)',
                color: 'var(--ink)',
                fontSize: 13,
                padding: '6px 10px',
                outline: 'none',
                flex: 1,
                minWidth: 160,
                fontFamily: 'var(--f-mono)',
              }}
            />
            <select
              value={newRole}
              onChange={(e) => setNewRole(e.target.value as UFARole)}
              disabled={submitting}
              aria-label="Role"
              style={{
                background: 'var(--surface-1, var(--surface-2))',
                border: '1px solid var(--hairline)',
                borderRadius: 'var(--r-md)',
                color: 'var(--ink)',
                fontSize: 13,
                padding: '6px 8px',
                outline: 'none',
                minWidth: 120,
              }}
            >
              {ROLE_OPTIONS.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
            <button
              type="submit"
              className="btn btn-primary btn-sm"
              disabled={submitting || !newUserId.trim()}
            >
              {submitting ? (
                <>
                  <Loader2 size={13} className="animate-spin" /> Adding…
                </>
              ) : (
                <>
                  <Icon name="check" size={13} /> Add
                </>
              )}
            </button>
          </form>
        )}

        {/* Body */}
        {!selectedFacilityId ? (
          <div
            style={{
              padding: 24,
              textAlign: 'center',
              color: 'var(--ink-mute)',
              fontStyle: 'italic',
              fontSize: 13,
            }}
          >
            Create a facility in Section 01 first to scope users.
          </div>
        ) : loading ? (
          <div
            style={{
              padding: 24,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: 8,
              color: 'var(--ink-soft)',
              fontSize: 13,
            }}
          >
            <Loader2 size={14} className="animate-spin" style={{ color: 'var(--accent)' }} />
            Loading users…
          </div>
        ) : loadError ? (
          <div style={{ padding: 16 }}>
            <div className="msg error">
              <Icon name="alert" size={14} /> {loadError}
            </div>
          </div>
        ) : assignments.length === 0 ? (
          <div
            style={{
              padding: 24,
              textAlign: 'center',
              color: 'var(--ink-mute)',
              fontStyle: 'italic',
              fontSize: 13,
            }}
          >
            No facility-scoped users yet. Click <strong>+ Add user</strong> to scope a non-admin
            user to {selectedFacility?.name ?? 'this facility'}.
          </div>
        ) : (
          <div role="table" aria-label="Facility users">
            <div role="row" style={userRowStyle(true)}>
              <div role="columnheader">User</div>
              <div role="columnheader">Role</div>
              <div role="columnheader" style={{ textAlign: 'right' }}>
                Actions
              </div>
            </div>
            {assignments.map((a) => {
              const isUpdating = updatingId === a.id
              const isRemoving = removingId === a.id
              return (
                <div key={a.id} role="row" style={userRowStyle(false)}>
                  <div role="cell">
                    <div style={{ fontWeight: 600, color: 'var(--ink)' }}>
                      {a.user_email ?? (
                        <em style={{ color: 'var(--ink-mute)' }}>(no email on file)</em>
                      )}
                    </div>
                    <div
                      style={{
                        fontSize: 12,
                        color: 'var(--ink-mute)',
                        marginTop: 2,
                      }}
                    >
                      {a.user_full_name ?? (
                        <span style={{ fontFamily: 'var(--f-mono)' }}>user #{a.user_id}</span>
                      )}
                    </div>
                  </div>
                  <div role="cell" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <select
                      value={a.role}
                      disabled={isUpdating || isRemoving}
                      onChange={(e) => void handleRoleChange(a, e.target.value as UFARole)}
                      aria-label={`Role for ${a.user_email ?? a.user_id}`}
                      style={{
                        background: 'var(--surface-2)',
                        border: '1px solid var(--hairline)',
                        borderRadius: 'var(--r-md)',
                        color: 'var(--ink)',
                        fontSize: 13,
                        padding: '4px 8px',
                        outline: 'none',
                      }}
                    >
                      {ROLE_OPTIONS.map((r) => (
                        <option key={r} value={r}>
                          {r}
                        </option>
                      ))}
                    </select>
                    {isUpdating && (
                      <Loader2
                        size={13}
                        className="animate-spin"
                        style={{ color: 'var(--accent)' }}
                      />
                    )}
                  </div>
                  <div role="cell" style={{ textAlign: 'right' }}>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => void handleRemove(a)}
                      disabled={isRemoving || isUpdating}
                      style={{ color: 'var(--danger, #c44)' }}
                    >
                      {isRemoving ? (
                        <Loader2 size={12} className="animate-spin" />
                      ) : (
                        <Icon name="trash" size={12} />
                      )}
                      Remove
                    </button>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}

function userRowStyle(isHead: boolean): React.CSSProperties {
  return {
    display: 'grid',
    gridTemplateColumns: '1.8fr 1fr 0.8fr',
    gap: 12,
    padding: '10px 16px',
    borderBottom: '1px solid var(--hairline)',
    alignItems: 'center',
    fontSize: isHead ? 11 : 13,
    color: isHead ? 'var(--ink-mute)' : 'var(--ink)',
    textTransform: isHead ? 'uppercase' : undefined,
    fontWeight: isHead ? 600 : undefined,
    letterSpacing: isHead ? '0.04em' : undefined,
    fontFamily: isHead ? 'var(--f-mono)' : undefined,
  }
}
