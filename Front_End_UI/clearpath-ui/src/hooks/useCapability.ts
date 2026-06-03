/**
 * useCapability — frontend gate on the RBAC capability matrix.
 *
 * Lazy-fetches the matrix once per session, caches it in a module-level
 * store, and exposes a hook that returns `{ allowed, loading, error }` for
 * a given capability key + the current user's role.
 *
 * Primary source: `GET /saas/user-groups/capabilities/me` returns the
 * CURRENT user's fully-resolved effective set (owner → per-user override →
 * per-group override → per-org role override → in-code default). When loaded,
 * the gate consults this set so the UI matches exactly what the backend
 * enforces — including per-user and per-group grants the role matrix can't see.
 *
 * Fallbacks (in order) if the effective set hasn't arrived: the admin-only
 * role × capability `matrix`, then in-code role-default heuristics. These only
 * cover the role dimension; the backend stays authoritative on writes.
 *
 * Cache lifetime: process. A page reload re-fetches. There's also a
 * `refreshCapabilityMatrix()` escape hatch to force-reload (e.g. after
 * the owner toggles a role permission in the matrix editor).
 *
 * Failure mode: if the matrix endpoint 403s (non-admins can't read it)
 * the hook falls back to role-default heuristics from the catalog — same
 * defaults the backend seeds — so non-admin users still get a sensible
 * gate before the catalog endpoint returns.
 */
import { useEffect, useState } from 'react'
import { saasApi, type CapabilityMatrixResponse, type SaaSUser } from '../services/saasApi'
import { authApi, type User as AuthUser } from '../services/authApi'

let _matrix: CapabilityMatrixResponse | null = null
let _matrixPromise: Promise<CapabilityMatrixResponse | null> | null = null
const _listeners = new Set<(m: CapabilityMatrixResponse | null) => void>()

// The current user's fully-resolved effective capability set. Primary gate
// source (authoritative for *this* user). `null` until loaded / on failure.
let _mine: Set<string> | null = null
let _minePromise: Promise<Set<string> | null> | null = null
const _mineListeners = new Set<(s: Set<string> | null) => void>()

async function loadMine(): Promise<Set<string> | null> {
  if (_mine) return _mine
  if (_minePromise) return _minePromise
  _minePromise = saasApi.getMyCapabilities()
    .then((r) => {
      // Owner: empty `allowed` is possible if the backend only lists explicit
      // keys, but owner sails through in the hook anyway. Store the set.
      _mine = new Set(r.allowed)
      _minePromise = null
      for (const fn of _mineListeners) fn(_mine)
      return _mine
    })
    .catch(() => {
      _minePromise = null
      return null
    })
  return _minePromise
}

async function loadMatrix(): Promise<CapabilityMatrixResponse | null> {
  if (_matrix) return _matrix
  if (_matrixPromise) return _matrixPromise
  _matrixPromise = saasApi.getCapabilityMatrix()
    .then((m) => {
      _matrix = m
      _matrixPromise = null
      for (const fn of _listeners) fn(m)
      return m
    })
    .catch(() => {
      // Endpoint blocked (e.g. non-admin) or failed — leave the cache empty
      // and let the hook fall back to role-default behavior. The catalog
      // would still need to come in via a separate code-side mirror; for
      // now non-admins simply don't see admin-gated UI.
      _matrixPromise = null
      return null
    })
  return _matrixPromise
}

/** Force-reload the matrix AND the current user's effective set (e.g. after
 *  an admin edits a role/group/per-user permission). */
export function refreshCapabilityMatrix(): void {
  _matrix = null
  _matrixPromise = null
  _mine = null
  _minePromise = null
  void loadMatrix().then((m) => {
    for (const fn of _listeners) fn(m)
  })
  void loadMine().then((s) => {
    for (const fn of _mineListeners) fn(s)
  })
}

export interface UseCapabilityResult {
  allowed: boolean
  loading: boolean
  /** True if the matrix couldn't be loaded — gate falls back to role defaults. */
  matrixMissing: boolean
}

/**
 * Returns whether the current user is allowed to perform a capability.
 *
 * - `'owner'` users get `allowed: true` for everything (the matrix locks
 *   the owner column to all-true).
 * - For other roles, looks up the cell in the loaded matrix.
 * - If the matrix isn't loaded yet OR couldn't be fetched, falls back to
 *   a conservative role heuristic: `admin` gets most things, `editor` gets
 *   CRM-mutating + dialer + dashboards, `viewer` is read-only.
 *
 * Pass `null` / undefined for `capabilityKey` to skip evaluation (returns
 * `allowed: false, loading: false`) — useful for conditional rendering
 * where the key isn't known yet.
 */
/** Resolve the current user's org-membership role for capability gating.
 *
 *  Reads `membership.role` from whichever auth store has a session
 *  (`saasApi` for SaaS tenants, `authApi` for internal users). Falls back
 *  to the legacy `User.role` only if `membership` is missing — that path
 *  remains until every backend deploy serves `/auth/me` with the
 *  membership join (PR 1 of the RBAC refactor). Defaults to `'rep'` so
 *  the fallback role-default heuristic still gives something sensible
 *  for unknown sessions. */
function getCurrentMembershipRole(): string {
  const saas = saasApi.getUser() as SaaSUser | null
  if (saas?.membership?.role) return saas.membership.role
  const auth = authApi.getUser() as AuthUser | null
  if (auth?.membership?.role) return auth.membership.role
  // Legacy fallback — pre-PR-1 sessions don't carry membership.
  return saas?.role || auth?.role || 'rep'
}

export function useCapability(capabilityKey: string | null | undefined): UseCapabilityResult {
  const role = getCurrentMembershipRole()

  const [matrix, setMatrix] = useState<CapabilityMatrixResponse | null>(_matrix)
  const [mine, setMine] = useState<Set<string> | null>(_mine)
  // We're "loading" until the primary source (the user's effective set) has
  // either arrived or failed. The matrix is a secondary fallback.
  const [loading, setLoading] = useState<boolean>(_mine === null)

  useEffect(() => {
    if (!capabilityKey) return
    let cancelled = false
    let cleanupMine = () => {}
    let cleanupMatrix = () => {}

    // Primary: the current user's effective set.
    if (_mine) {
      setMine(_mine)
      setLoading(false)
    } else {
      setLoading(true)
      const onMine = (s: Set<string> | null) => {
        if (cancelled) return
        setMine(s)
        setLoading(false)
      }
      _mineListeners.add(onMine)
      void loadMine().then((s) => {
        if (cancelled) return
        setMine(s)
        setLoading(false)
      })
      cleanupMine = () => _mineListeners.delete(onMine)
    }

    // Secondary: the role matrix (used only as a fallback when the effective
    // set couldn't load). Kick it off in the background.
    if (!_matrix) {
      const onMatrix = (m: CapabilityMatrixResponse | null) => {
        if (cancelled) return
        setMatrix(m)
      }
      _listeners.add(onMatrix)
      void loadMatrix().then((m) => {
        if (cancelled) return
        setMatrix(m)
      })
      cleanupMatrix = () => _listeners.delete(onMatrix)
    } else {
      setMatrix(_matrix)
    }

    return () => {
      cancelled = true
      cleanupMine()
      cleanupMatrix()
    }
  }, [capabilityKey])

  if (!capabilityKey) {
    return { allowed: false, loading: false, matrixMissing: false }
  }

  // Owner sails through everything.
  if (role === 'owner') {
    return { allowed: true, loading: false, matrixMissing: false }
  }

  // Primary gate: the user's fully-resolved effective set. Authoritative —
  // includes per-user and per-group grants the matrix can't express.
  if (mine) {
    return { allowed: mine.has(capabilityKey), loading: false, matrixMissing: false }
  }

  // Fallback 1: role × capability matrix (role dimension only).
  if (matrix) {
    const allowed = !!matrix.matrix?.[role]?.[capabilityKey]
    return { allowed, loading, matrixMissing: false }
  }

  // Fallback 2: conservative role heuristics mirroring the in-code
  // ROLE_DEFAULTS in app/core/capability_catalog.py.
  return { allowed: roleDefault(role, capabilityKey), loading, matrixMissing: true }
}

// Fallback role-default sets — mirror `app/core/capability_catalog.py`. Used
// only when the matrix endpoint can't be loaded (e.g. non-admin user gets a
// 403 from `/saas/user-groups/capabilities/matrix`). The matrix-driven path
// is authoritative; these heuristics exist so non-admins still see sensible
// UI gating before the matrix arrives. Keep in sync with the backend
// `_<ROLE>_ALLOWED` constants.
const _ADMIN_ALLOW = new Set<string>([
  'crm.lead.view', 'crm.lead.edit', 'crm.lead.delete',
  'crm.opportunity.view', 'crm.opportunity.edit',
  'crm.settings.edit',
  'crm.notes.template.manage', 'crm.picklist.manage',
  'crm.team_group.manage', 'crm.workflow.manage',
  'dialer.session.start', 'dialer.session.supervise',
  'dialer.admin', 'dialer.kpi.view', 'dialer.rep.manage',
  'salesforce.mapping.view', 'salesforce.mapping.edit',
  'analytics.dashboard.view', 'analytics.export.run',
  'synth_report.view',
  'ben.vob.run', 'ben.policy.rank',
  'integrations.connect', 'integrations.disconnect',
  'settings.org.view', 'settings.org.edit',
  'settings.billing.view', 'settings.billing.manage',
  'settings.team.invite', 'settings.team.remove',
  'settings.team.role.assign',
  'settings.groups.manage', 'settings.rbac.manage',
  'settings.baa.view', 'settings.baa.sign',
  'audit.log.view',
])
const _MANAGER_ALLOW = new Set<string>([
  'crm.lead.view', 'crm.lead.edit', 'crm.lead.delete',
  'crm.opportunity.view', 'crm.opportunity.edit',
  'crm.settings.edit',
  'crm.notes.template.manage', 'crm.picklist.manage',
  'crm.team_group.manage', 'crm.workflow.manage',
  'dialer.session.start', 'dialer.session.supervise',
  'dialer.admin', 'dialer.kpi.view', 'dialer.rep.manage',
  'salesforce.mapping.view',
  'analytics.dashboard.view', 'analytics.export.run',
  'synth_report.view',
  'ben.vob.run', 'ben.policy.rank',
  'settings.org.view',
  'settings.baa.view',
  'audit.log.view',
])
const _REP_ALLOW = new Set<string>([
  'crm.lead.view', 'crm.lead.edit',
  'crm.opportunity.view', 'crm.opportunity.edit',
  'dialer.session.start',
  'ben.vob.run',
  'analytics.dashboard.view',
  'settings.org.view',
  'settings.baa.view',
])
const _BILLER_ALLOW = new Set<string>([
  'ben.vob.run',
  'settings.org.view',
  'settings.billing.view',
])
function roleDefault(role: string, capability: string): boolean {
  if (role === 'admin') return _ADMIN_ALLOW.has(capability)
  if (role === 'manager') return _MANAGER_ALLOW.has(capability)
  if (role === 'rep') return _REP_ALLOW.has(capability)
  if (role === 'biller') return _BILLER_ALLOW.has(capability)
  return false
}
