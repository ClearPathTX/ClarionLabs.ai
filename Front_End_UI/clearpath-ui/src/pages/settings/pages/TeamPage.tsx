import { useEffect, useMemo, useState } from 'react'
import { Loader2, Trash2, UserPlus } from 'lucide-react'
import { PageBar } from '../SettingsShell'
import { Icon } from '../Icon'
import {
  saasApi,
  type TenantFacility,
  type MemberCapabilitiesResponse,
  type MemberCapabilityItem,
} from '../../../services/saasApi'

interface MemberRow {
  id: string
  user_id: number
  email: string
  name?: string | null
  role: string
  status: string
  joined_at?: string | null
  last_login?: string | null
  // Epic 12 Phase 8b unified-scope fields. Empty facility_ids = org-wide
  // scope (sees every facility); non-empty = scoped to those facilities.
  facility_ids?: string[]
  facility_names?: string[]
  scope?: 'all' | 'specific'
}
interface InvitationRow {
  id: string
  email: string
  role: string
  status?: string
  expires_at?: string
  created_at?: string
  invited_by_name?: string | null
}

type RosterTab = 'all' | 'owners' | 'admins' | 'managers' | 'reps' | 'billers' | 'inactive'

const TAB_DEFS: { key: RosterTab; label: string }[] = [
  { key: 'all',      label: 'All' },
  { key: 'owners',   label: 'Owners' },
  { key: 'admins',   label: 'Admins' },
  { key: 'managers', label: 'Managers' },
  { key: 'reps',     label: 'Reps' },
  { key: 'billers',  label: 'Billers' },
  { key: 'inactive', label: 'Inactive' },
]

// Canonical role labels. `member`/`viewer` are legacy aliases retained so
// stale invitation rows still render rather than blanking — migration 194
// renamed the underlying `organization_members.role` but pending invitations
// keep their original role strings until accepted.
const ROLE_LABELS: Record<string, string> = {
  owner: 'Owner',
  admin: 'Admin',
  manager: 'Manager',
  rep: 'Rep',
  biller: 'Biller',
  member: 'Member (legacy)',
  viewer: 'Viewer (legacy)',
}

// "Leader" set used by the stats tile (owner + admin + manager). Each role
// has its own filter tab in the roster; this set is for the elevated-access
// roll-up count only.
const LEADER_ROLES = new Set(['owner', 'admin', 'manager'])

/**
 * Treat any member whose `last_login` is within the trailing 7 days as
 * active. Uses the wall-clock now, not a server timestamp — close enough
 * for a dashboard stat tile (off-by-an-hour at midnight is fine).
 */
function activeInLast7Days(members: MemberRow[]): number {
  const cutoff = Date.now() - 7 * 24 * 60 * 60 * 1000
  return members.filter((m) => {
    if (!m.last_login) return false
    const t = new Date(m.last_login).getTime()
    return Number.isFinite(t) && t >= cutoff
  }).length
}

/**
 * "Online · now" if last_login is within ~5 minutes, otherwise a coarse
 * relative-time string. The 5-minute window mirrors the heartbeat used by
 * the rest of the app — close enough to read as "currently here".
 */
function lastActiveLabel(iso?: string | null): { label: string; online: boolean } {
  if (!iso) return { label: 'Never signed in', online: false }
  const t = new Date(iso).getTime()
  if (!Number.isFinite(t)) return { label: 'Never signed in', online: false }
  const diff = Date.now() - t
  if (diff < 5 * 60 * 1000) return { label: 'Online · now', online: true }
  const minutes = Math.floor(diff / 60_000)
  if (minutes < 60) return { label: `${minutes} min ago`, online: false }
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return { label: `${hours} hours ago`, online: false }
  const days = Math.floor(hours / 24)
  if (days === 1) return { label: '1 day ago', online: false }
  if (days < 30) return { label: `${days} days ago`, online: false }
  const months = Math.floor(days / 30)
  if (months < 12) return { label: `${months} months ago`, online: false }
  return { label: `${Math.floor(months / 12)} years ago`, online: false }
}

/** Human "expires in N days" / "expired" label for a pending invite. */
function expiryLabel(iso?: string): { label: string; expired: boolean } {
  if (!iso) return { label: 'No expiry', expired: false }
  const t = new Date(iso).getTime()
  if (!Number.isFinite(t)) return { label: 'No expiry', expired: false }
  const diff = t - Date.now()
  if (diff <= 0) return { label: 'Expired', expired: true }
  const days = Math.floor(diff / 86_400_000)
  if (days >= 1) return { label: `Expires in ${days} day${days === 1 ? '' : 's'}`, expired: false }
  const hours = Math.floor(diff / 3_600_000)
  if (hours >= 1) return { label: `Expires in ${hours} hour${hours === 1 ? '' : 's'}`, expired: false }
  return { label: 'Expires soon', expired: false }
}

/**
 * Per-role permission chip set, derived from the capability catalog's
 * ROLE_DEFAULTS shape. We render only the *categories* a role can act in
 * so the roster reads at a glance — full per-capability toggling lives
 * on the User Groups tab.
 *
 * Keep aligned with `app/core/capability_catalog.py` ROLE_DEFAULTS.
 */
function permissionChipsFor(role: string): string[] {
  if (role === 'owner')   return ['Billing', 'BAA', 'Mapping', 'Team', 'Integrations', 'Export']
  if (role === 'admin')   return ['Billing', 'BAA', 'Mapping', 'Team', 'Integrations', 'Export']
  if (role === 'manager') return ['Dialer admin', 'CRM', 'BAA', 'Export', 'Audit']
  if (role === 'rep')     return ['CRM', 'Dialer', 'B.E.N.', 'Reports']
  if (role === 'biller')  return ['B.E.N. (VOB only)']
  // Legacy roles still appearing on pending invites.
  if (role === 'member' || role === 'editor') return ['CRM', 'Reports']
  if (role === 'viewer') return ['Reports (read-only)']
  return []
}

function initialsOf(m: MemberRow): string {
  const src = (m.name || m.email || '').trim()
  if (!src) return '?'
  const parts = src.split(/\s+/).filter(Boolean)
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase()
  return src.slice(0, 2).toUpperCase()
}

/**
 * Stable avatar color per member. Hash the user_id so the same person
 * keeps the same chip color across renders without a theme dependency.
 */
function avatarColor(m: MemberRow): string {
  const palette = ['#5B7CFA', '#2DBE7B', '#F39A1F', '#E0476A', '#7B4FE0', '#0B8AAA', '#D44C8A']
  const seed = m.user_id ?? m.email.split('').reduce((a, c) => a + c.charCodeAt(0), 0)
  return palette[Math.abs(Number(seed)) % palette.length]
}

function downloadRosterCsv(rows: MemberRow[]) {
  const header = ['Name', 'Email', 'Role', 'Status', 'Last login', 'Joined']
  const escape = (v: string) => {
    if (/[",\n]/.test(v)) return `"${v.replace(/"/g, '""')}"`
    return v
  }
  const lines = [
    header.join(','),
    ...rows.map((m) => [
      m.name || '',
      m.email,
      m.role,
      m.status,
      m.last_login || '',
      m.joined_at || '',
    ].map((v) => escape(String(v))).join(',')),
  ]
  const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `roster-${new Date().toISOString().slice(0, 10)}.csv`
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

export function TeamPage() {
  const [members, setMembers] = useState<MemberRow[] | null>(null)
  const [invitations, setInvitations] = useState<InvitationRow[] | null>(null)
  const [loading, setLoading] = useState(true)

  // Manage Role + Scope modal target. null when closed.
  const [manageTarget, setManageTarget] = useState<MemberRow | null>(null)

  // Invite form state
  const [inviteEmail, setInviteEmail] = useState('')
  const [inviteRole, setInviteRole] = useState('rep')
  const [inviting, setInviting] = useState(false)
  const [inviteMsg, setInviteMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null)

  // Epic 12 Phase 2b — per-facility role assignments on invite.
  // Hidden when the org has 0 or 1 facilities (the default facility
  // already anchors all access). When multiple facilities exist the
  // inviter can opt-in granular access via the facility chips below
  // the role select; selecting none defaults to the org's default
  // facility on the backend.
  const [tenantFacilities, setTenantFacilities] = useState<TenantFacility[]>([])
  const [inviteFacilityIds, setInviteFacilityIds] = useState<Set<string>>(new Set())

  // Roster filter
  const [tab, setTab] = useState<RosterTab>('all')
  const [rosterSearch, setRosterSearch] = useState('')

  const refresh = () => {
    setLoading(true)
    Promise.all([
      saasApi.getMembers().catch(() => []) as Promise<MemberRow[]>,
      saasApi.getInvitations('pending').catch(() => []) as Promise<InvitationRow[]>,
    ])
      .then(([m, inv]) => {
        setMembers(m || [])
        setInvitations(inv || [])
      })
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    Promise.all([
      saasApi.getMembers().catch(() => []) as Promise<MemberRow[]>,
      saasApi.getInvitations('pending').catch(() => []) as Promise<InvitationRow[]>,
      // Tenant-tier facilities power the per-facility invite picker.
      // Silently fall back to an empty list if the user lacks permission —
      // the picker simply hides itself for single-facility orgs.
      saasApi.listTenantFacilities().catch(() => []) as Promise<TenantFacility[]>,
    ])
      .then(([m, inv, facs]) => {
        if (cancelled) return
        setMembers(m || [])
        setInvitations(inv || [])
        setTenantFacilities(facs || [])
      })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [])

  // Stats. `leaderCount` counts roles with elevated access (owner / admin /
  // manager) — replaces the legacy "Admins & Owners" tile.
  const memberCount = members?.length ?? null
  const leaderCount = members
    ? members.filter((m) => LEADER_ROLES.has(m.role)).length
    : null
  const pendingInvites = invitations?.length ?? null
  const active7d = members ? activeInLast7Days(members) : null

  const valueOrDash = (n: number | null) =>
    n === null ? (loading ? <Loader2 size={18} className="animate-spin" /> : '—') : n

  // Filtered roster — tab + free-text search applied together.
  const filtered = useMemo(() => {
    if (!members) return []
    const inactiveCutoff = Date.now() - 7 * 24 * 60 * 60 * 1000
    const q = rosterSearch.trim().toLowerCase()
    const matchesSearch = (m: MemberRow) => {
      if (!q) return true
      const haystack = [
        m.name ?? '',
        m.email,
        m.role,
        ...(m.facility_names ?? []),
      ]
        .join(' ')
        .toLowerCase()
      return haystack.includes(q)
    }
    return members.filter((m) => {
      const tabOk =
        tab === 'all'      ? true
        : tab === 'owners'   ? m.role === 'owner'
        : tab === 'admins'   ? m.role === 'admin'
        : tab === 'managers' ? m.role === 'manager'
        // Reps absorb the legacy `member`/`editor` invitation strings — they
        // map to `rep` after migration 194 but pending invites still carry
        // the old values.
        : tab === 'reps'     ? (m.role === 'rep' || m.role === 'member' || m.role === 'editor')
        : tab === 'billers'  ? m.role === 'biller'
        : tab === 'inactive' ? (
            !m.last_login
              ? true
              : (() => {
                  const t = new Date(m.last_login).getTime()
                  return !Number.isFinite(t) || t < inactiveCutoff
                })()
          )
        : true
      return tabOk && matchesSearch(m)
    })
  }, [members, tab, rosterSearch])

  const handleInvite = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!inviteEmail.trim()) return
    setInviting(true)
    setInviteMsg(null)
    try {
      // Per-facility scope is now persisted on the invitation (Epic 12
      // Phase 8b) — the accept flow creates UserFacilityAssignment rows
      // automatically. Empty list = org-wide scope.
      const facilityIds = Array.from(inviteFacilityIds)
      await saasApi.createInvitation(
        inviteEmail.trim(),
        inviteRole as any,
        facilityIds,
      )
      const scopeNote =
        facilityIds.length === 0
          ? 'org-wide access'
          : `${facilityIds.length} facilit${facilityIds.length === 1 ? 'y' : 'ies'}`
      setInviteMsg({
        kind: 'ok',
        text: `Invitation sent to ${inviteEmail.trim()} (${scopeNote})`,
      })
      setInviteEmail('')
      setInviteFacilityIds(new Set())
      refresh()
    } catch (err: any) {
      setInviteMsg({ kind: 'err', text: err?.message || 'Failed to send invitation' })
    } finally {
      setInviting(false)
    }
  }

  const activeFacilities = useMemo(
    () => tenantFacilities.filter((f) => f.is_active),
    [tenantFacilities],
  )

  const toggleFacility = (id: string) => {
    setInviteFacilityIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const handleRemove = async (m: MemberRow) => {
    if (m.role === 'owner') return
    if (!confirm(`Remove ${m.name || m.email} from the workspace?`)) return
    try {
      await saasApi.removeMember(m.id)
      refresh()
    } catch (err: any) {
      alert(err?.message || 'Failed to remove member')
    }
  }

  // Pending-invite management. `inviteBusy` holds the id of the invite
  // currently mutating so we can disable just its buttons.
  const [inviteBusy, setInviteBusy] = useState<string | null>(null)

  const handleRevokeInvite = async (inv: InvitationRow) => {
    if (!confirm(`Revoke the pending invite for ${inv.email}?`)) return
    setInviteBusy(inv.id)
    try {
      await saasApi.revokeInvitation(inv.id)
      refresh()
    } catch (err: any) {
      alert(err?.message || 'Failed to revoke invitation')
    } finally {
      setInviteBusy(null)
    }
  }

  const handleResendInvite = async (inv: InvitationRow) => {
    setInviteBusy(inv.id)
    try {
      await saasApi.resendInvitation(inv.id)
      setInviteMsg({ kind: 'ok', text: `Invitation re-sent to ${inv.email}` })
      refresh()
    } catch (err: any) {
      setInviteMsg({ kind: 'err', text: err?.message || 'Failed to resend invitation' })
    } finally {
      setInviteBusy(null)
    }
  }

  return (
    <>
      <PageBar
        eyebrow="05 · Access"
        title="Team"
        tag="Invite teammates and manage their workspace roles, permissions, and access scopes."
        right={
          members && members.length > 0 ? (
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => downloadRosterCsv(members)}
            >
              <Icon name="download" size={14} /> Export roster
            </button>
          ) : null
        }
      />

      {/* Stats tiles — live counts derived from the members + invitations endpoints */}
      <div className="team-grid">
        <div className="team-stat">
          <div className="team-stat-eye"><Icon name="users" size={12} />Members</div>
          <div className="team-stat-val">{valueOrDash(memberCount)}</div>
          <div className="team-stat-sub">Active in the workspace</div>
        </div>
        <div className="team-stat">
          <div className="team-stat-eye"><Icon name="crown" size={12} />Owners · Admins · Managers</div>
          <div className="team-stat-val">{valueOrDash(leaderCount)}</div>
          <div className="team-stat-sub">
            {memberCount && leaderCount !== null
              ? `${Math.round((leaderCount / Math.max(1, memberCount)) * 100)}% of roster`
              : 'Roles with elevated access'}
          </div>
        </div>
        <div className="team-stat">
          <div className="team-stat-eye"><Icon name="mail" size={12} />Pending invites</div>
          <div className="team-stat-val">{valueOrDash(pendingInvites)}</div>
          <div className="team-stat-sub">
            {pendingInvites === 0 ? 'None outstanding' : 'Sent but not yet accepted'}
          </div>
        </div>
        <div className="team-stat">
          <div className="team-stat-eye"><Icon name="activity" size={12} />Active · 7d</div>
          <div className="team-stat-val">{valueOrDash(active7d)}</div>
          <div className="team-stat-sub">
            {memberCount && active7d !== null
              ? `${Math.round((active7d / Math.max(1, memberCount)) * 100)}% of roster`
              : 'Signed in within 7 days'}
          </div>
        </div>
      </div>

      {/* Unified invite card — email + role + facility scope in one
          flow so the scope feels like part of the invite, not a separate
          decision. The scope toggle replaces the old chip strip with
          explicit "All facilities" vs "Specific facilities" intent. */}
      <InviteCard
        email={inviteEmail}
        onEmailChange={setInviteEmail}
        role={inviteRole}
        onRoleChange={setInviteRole}
        facilities={activeFacilities}
        selectedFacilityIds={inviteFacilityIds}
        onToggleFacility={toggleFacility}
        onSetAllFacilities={() => setInviteFacilityIds(new Set())}
        submitting={inviting}
        onSubmit={handleInvite}
      />

      {inviteMsg && (
        <div className={`msg ${inviteMsg.kind === 'ok' ? 'success' : 'error'}`} role="alert" style={{ marginTop: -12, marginBottom: 24 }}>
          <Icon name={inviteMsg.kind === 'ok' ? 'check' : 'alert'} size={14} /> {inviteMsg.text}
        </div>
      )}

      {/* Pending invitations — sent but not yet accepted. Revoke or resend
          each. The data was already fetched for the stats tile; here we
          actually render it so admins can manage outstanding invites. */}
      {invitations && invitations.length > 0 && (
        <div className="team-invites">
          <div className="team-invites-head">
            <Icon name="mail" size={16} />
            Pending invitations
            <span className="team-invites-count">· {invitations.length}</span>
          </div>
          <div className="team-invites-list">
            {invitations.map((inv) => {
              const expiry = expiryLabel(inv.expires_at)
              const busy = inviteBusy === inv.id
              return (
                <div key={inv.id} className="team-invite-row">
                  <div className="team-invite-main">
                    <span className="team-invite-email">{inv.email}</span>
                    <span className="team-invite-meta">
                      <span className={`team-role-pill ${inv.role}`}>
                        {ROLE_LABELS[inv.role] || inv.role}
                      </span>
                      {inv.invited_by_name && (
                        <span className="team-invite-by">invited by {inv.invited_by_name}</span>
                      )}
                      <span className={`team-invite-expiry${expiry.expired ? ' is-expired' : ''}`}>
                        {expiry.label}
                      </span>
                    </span>
                  </div>
                  <div className="team-invite-actions">
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      disabled={busy}
                      onClick={() => handleResendInvite(inv)}
                    >
                      {busy ? <Loader2 size={13} className="animate-spin" /> : <Icon name="refresh" size={13} />}
                      Resend
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm team-invite-revoke"
                      disabled={busy}
                      onClick={() => handleRevokeInvite(inv)}
                    >
                      <Icon name="x" size={13} /> Revoke
                    </button>
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}

      {/* Roster — tab-filtered table with the columns from the mockup */}
      <div className="team-roster-wrap">
        <div className="team-roster-head">
          <div className="team-roster-title">
            <Icon name="users" size={18} />
            Roster
            <span className="team-roster-count">· {filtered.length}</span>
          </div>
          <div className="team-roster-tabs" role="tablist">
            {TAB_DEFS.map((t) => (
              <button
                key={t.key}
                type="button"
                role="tab"
                aria-selected={tab === t.key}
                className={`team-roster-tab ${tab === t.key ? 'is-active' : ''}`}
                onClick={() => setTab(t.key)}
              >
                {t.label}
              </button>
            ))}
          </div>
        </div>

        {/* Search bar — filters the current tab by name, email, or facility. */}
        <div
          style={{
            padding: '10px 16px',
            borderBottom: '1px solid var(--hairline)',
            display: 'flex',
            alignItems: 'center',
            gap: 8,
            background: 'var(--surface-2)',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              flex: 1,
              background: 'var(--surface, white)',
              border: '1px solid var(--hairline)',
              borderRadius: 'var(--r-md)',
              padding: '6px 10px',
            }}
          >
            <Icon name="search" size={14} />
            <input
              type="text"
              value={rosterSearch}
              onChange={(e) => setRosterSearch(e.target.value)}
              placeholder="Search by name, email, role, or facility…"
              aria-label="Search team roster"
              style={{
                flex: 1,
                border: 'none',
                background: 'transparent',
                outline: 'none',
                fontSize: 13,
                color: 'var(--ink)',
              }}
            />
            {rosterSearch && (
              <button
                type="button"
                onClick={() => setRosterSearch('')}
                aria-label="Clear search"
                style={{
                  background: 'transparent',
                  border: 'none',
                  color: 'var(--ink-mute)',
                  cursor: 'pointer',
                  padding: 2,
                  fontSize: 12,
                }}
              >
                ✕
              </button>
            )}
          </div>
          {rosterSearch && (
            <span style={{ fontSize: 12, color: 'var(--ink-mute)' }}>
              {filtered.length} match{filtered.length === 1 ? '' : 'es'}
            </span>
          )}
        </div>

        <div className="team-roster-table" role="table">
          <div className="team-roster-thead" role="row">
            <div role="columnheader">Member</div>
            <div role="columnheader">Role</div>
            <div role="columnheader">Last active</div>
            <div role="columnheader">Permissions</div>
            <div role="columnheader" style={{ textAlign: 'right' }}>Actions</div>
          </div>

          {loading && !members ? (
            <div className="team-roster-empty">
              <Loader2 size={18} className="animate-spin" /> Loading roster…
            </div>
          ) : filtered.length === 0 ? (
            <div className="team-roster-empty">
              {rosterSearch
                ? `No members match "${rosterSearch}".`
                : tab === 'inactive'
                  ? 'No inactive members.'
                  : 'No members match this filter.'}
            </div>
          ) : (
            filtered.map((m) => {
              const active = lastActiveLabel(m.last_login)
              // Pill style class: known roles map 1:1; anything else (legacy
              // `member`/`viewer`/`editor` still on a pending invite) falls back
              // to `rep` since that's what migration 194 renamed them to.
              const PILL_CLASS_BY_ROLE: Record<string, string> = {
                owner: 'owner',
                admin: 'admin',
                manager: 'manager',
                rep: 'rep',
                biller: 'biller',
              }
              const rolePill = PILL_CLASS_BY_ROLE[m.role] ?? 'rep'
              const chips = permissionChipsFor(m.role)
              const roleLabel = ROLE_LABELS[m.role] ?? m.role
              return (
                <div className="team-roster-row" role="row" key={m.id}>
                  <div className="team-roster-member" role="cell">
                    <div
                      className={`team-roster-avatar ${active.online ? 'is-online' : ''}`}
                      style={{ background: avatarColor(m) }}
                    >
                      {initialsOf(m)}
                    </div>
                    <div style={{ minWidth: 0 }}>
                      <div className="team-roster-name">{m.name || m.email}</div>
                      <div className="team-roster-email">{m.email}</div>
                    </div>
                  </div>
                  <div role="cell">
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                      <span className={`team-role-pill ${rolePill}`}>
                        {rolePill === 'owner' && <Icon name="crown" size={10} />}
                        {rolePill === 'admin' && <Icon name="shield" size={10} />}
                        {rolePill === 'manager' && <Icon name="shield" size={10} />}
                        {rolePill === 'rep' && <Icon name="user" size={10} />}
                        {rolePill === 'biller' && <Icon name="user" size={10} />}
                        {roleLabel}
                      </span>
                      <ScopeChip
                        scope={m.scope}
                        facilityNames={m.facility_names ?? []}
                      />
                    </div>
                  </div>
                  <div role="cell" className={`team-roster-last ${active.online ? 'is-online' : ''}`}>
                    {active.label}
                  </div>
                  <div role="cell" className="team-roster-perms">
                    {chips.map((c) => (
                      <span className="team-perm-chip" key={c}>{c}</span>
                    ))}
                  </div>
                  <div role="cell" className="team-roster-actions">
                    <button
                      type="button"
                      className="team-roster-action"
                      aria-label={`Manage role and scope for ${m.name || m.email}`}
                      title="Manage role + facility scope"
                      disabled={m.role === 'owner'}
                      onClick={() => setManageTarget(m)}
                    >
                      <Icon name="settings" size={14} />
                    </button>
                    <button
                      type="button"
                      className="team-roster-action is-danger"
                      aria-label={`Remove ${m.name || m.email}`}
                      disabled={m.role === 'owner'}
                      onClick={() => handleRemove(m)}
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
              )
            })
          )}
        </div>
      </div>

      {manageTarget && (
        <ManageMemberModal
          member={manageTarget}
          facilities={activeFacilities}
          onClose={() => setManageTarget(null)}
          onSaved={() => {
            setManageTarget(null)
            refresh()
          }}
        />
      )}
    </>
  )
}

// ---------------------------------------------------------------------------
// ScopeChip — small line under the role pill summarizing facility scope
// ---------------------------------------------------------------------------

function ScopeChip({
  scope,
  facilityNames,
}: {
  scope?: 'all' | 'specific'
  facilityNames: string[]
}) {
  // Default to 'all' when the server hasn't supplied scope (old API
  // shape or owner/admin rows that never get explicit assignments).
  const effective = scope ?? (facilityNames.length === 0 ? 'all' : 'specific')
  if (effective === 'all') {
    return (
      <span
        style={{
          fontSize: 10,
          color: 'var(--ink-mute)',
          fontFamily: 'var(--f-mono)',
          letterSpacing: '0.04em',
        }}
        title="Sees every facility in the org"
      >
        All facilities
      </span>
    )
  }
  const summary =
    facilityNames.length === 0
      ? 'No facilities'
      : facilityNames.length === 1
      ? facilityNames[0]
      : `${facilityNames[0]} + ${facilityNames.length - 1} more`
  return (
    <span
      style={{
        fontSize: 10,
        color: 'var(--ink-mute)',
      }}
      title={facilityNames.join(', ')}
    >
      {summary}
    </span>
  )
}

// ---------------------------------------------------------------------------
// Manage Member — tabbed modal (Role · Access · Permissions). See
// ManageMemberModal below; shared role metadata first.
// ---------------------------------------------------------------------------

const ROLE_OPTIONS: { value: 'rep' | 'manager' | 'admin' | 'biller'; label: string; sub: string }[] = [
  { value: 'rep',     label: 'Rep',     sub: 'Front-line: claim leads, log calls, run the dialer' },
  { value: 'manager', label: 'Manager', sub: 'Rep capabilities + manage rep queues + team reports' },
  { value: 'admin',   label: 'Admin',   sub: 'Manager capabilities + users, billing, settings' },
  { value: 'biller',  label: 'Biller',  sub: 'Billing-only: queues, invoices, payments' },
]

// ---------------------------------------------------------------------------
// InviteCard — single, sectioned card combining email + role + scope
// ---------------------------------------------------------------------------

function InviteCard({
  email,
  onEmailChange,
  role,
  onRoleChange,
  facilities,
  selectedFacilityIds,
  onToggleFacility,
  onSetAllFacilities,
  submitting,
  onSubmit,
}: {
  email: string
  onEmailChange: (v: string) => void
  role: string
  onRoleChange: (v: string) => void
  facilities: TenantFacility[]
  selectedFacilityIds: Set<string>
  onToggleFacility: (id: string) => void
  onSetAllFacilities: () => void
  submitting: boolean
  onSubmit: (e: React.FormEvent) => void
}) {
  // Scope here is the segmented-toggle's own state. We can't derive it
  // from selectedFacilityIds anymore because "specific with 0 selected"
  // is a valid intermediate state the operator wants to land in.
  const [scopeMode, setScopeMode] = useState<'all' | 'specific'>(
    selectedFacilityIds.size === 0 ? 'all' : 'specific',
  )
  const scope = scopeMode
  const showFacilityRow = facilities.length >= 1
  // Admin/owner roles always see every facility regardless of the scope
  // toggle — surface that as a disabled "all facilities" hint instead of
  // letting the operator pick a narrower scope that won't actually apply.
  const roleIsImplicitAll = role === 'admin' || role === 'owner'

  return (
    <form
      onSubmit={onSubmit}
      style={{
        background: 'color-mix(in srgb, var(--accent) 6%, var(--surface))',
        border: '1px solid color-mix(in srgb, var(--accent) 20%, var(--hairline))',
        borderRadius: 'var(--r-lg, 12px)',
        padding: 18,
        marginBottom: 24,
        display: 'grid',
        gap: 16,
      }}
    >
      {/* Header row */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
        <div
          style={{
            width: 36,
            height: 36,
            borderRadius: 8,
            background: 'color-mix(in srgb, var(--accent) 18%, transparent)',
            color: 'var(--accent)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            flexShrink: 0,
          }}
        >
          <UserPlus size={18} />
        </div>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontWeight: 700, color: 'var(--ink)', fontSize: 14 }}>
            Invite a teammate
          </div>
          <div style={{ fontSize: 12, color: 'var(--ink-mute)' }}>
            One step: set their email, role, and which facilities they can see.
            They&apos;ll get an email link with a 7-day expiry.
          </div>
        </div>
      </div>

      {/* Email + role + submit */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'minmax(0, 1fr) 160px auto',
          gap: 10,
          alignItems: 'center',
        }}
      >
        <input
          type="email"
          required
          placeholder="them@flagler.com"
          value={email}
          onChange={(e) => onEmailChange(e.target.value)}
          style={{
            background: 'var(--surface)',
            border: '1px solid var(--hairline)',
            borderRadius: 'var(--r-md)',
            padding: '8px 12px',
            fontSize: 13,
            color: 'var(--ink)',
            width: '100%',
            outline: 'none',
          }}
        />
        <select
          value={role}
          onChange={(e) => onRoleChange(e.target.value)}
          style={{
            background: 'var(--surface)',
            border: '1px solid var(--hairline)',
            borderRadius: 'var(--r-md)',
            padding: '8px 12px',
            fontSize: 13,
            color: 'var(--ink)',
          }}
        >
          <option value="rep">Rep</option>
          <option value="manager">Manager</option>
          <option value="admin">Admin</option>
          <option value="biller">Biller (VOB only)</option>
        </select>
        <button
          type="submit"
          className="btn btn-primary"
          disabled={
            submitting ||
            // Block submit when the operator picked "Specific facilities"
            // but hasn't actually checked any. Admin/owner roles bypass
            // since their scope is implicit org-wide.
            (!roleIsImplicitAll && scope === 'specific' && selectedFacilityIds.size === 0)
          }
          style={{ whiteSpace: 'nowrap' }}
        >
          {submitting ? (
            <>
              <Loader2 size={14} className="animate-spin" /> Sending…
            </>
          ) : (
            'Send invite'
          )}
        </button>
      </div>

      {/* Facility scope */}
      {showFacilityRow && (
        <div
          style={{
            paddingTop: 12,
            borderTop: '1px solid color-mix(in srgb, var(--accent) 14%, var(--hairline))',
            display: 'grid',
            gap: 10,
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'baseline',
              justifyContent: 'space-between',
              gap: 12,
              flexWrap: 'wrap',
            }}
          >
            <div>
              <div
                style={{
                  fontFamily: 'var(--f-mono)',
                  fontSize: 10,
                  letterSpacing: '0.14em',
                  textTransform: 'uppercase',
                  color: 'var(--ink-mute)',
                }}
              >
                Facility access
              </div>
              <div style={{ fontSize: 12, color: 'var(--ink-soft)', marginTop: 4 }}>
                {roleIsImplicitAll ? (
                  <>
                    Admins always see every facility in the org. Facility scope below is informational only.
                  </>
                ) : scope === 'all' ? (
                  <>
                    This member will see <strong>all facilities</strong> in the org, including ones added later.
                  </>
                ) : selectedFacilityIds.size === 0 ? (
                  <span style={{ color: 'var(--warn, #d97706)' }}>
                    Pick at least one facility below before sending the invite.
                  </span>
                ) : (
                  <>
                    This member will only see the <strong>{selectedFacilityIds.size}</strong> facilit
                    {selectedFacilityIds.size === 1 ? 'y' : 'ies'} selected below.
                  </>
                )}
              </div>
            </div>

            {/* Scope segmented toggle */}
            <div
              style={{
                display: 'inline-flex',
                background: 'var(--surface)',
                border: '1px solid var(--hairline)',
                borderRadius: 'var(--r-md)',
                padding: 2,
              }}
            >
              <button
                type="button"
                onClick={() => {
                  // Switching to "all" clears any per-facility selections
                  // so they don't silently come back if the operator
                  // toggles back to "specific" later.
                  setScopeMode('all')
                  onSetAllFacilities()
                }}
                disabled={roleIsImplicitAll}
                style={{
                  padding: '4px 10px',
                  fontSize: 12,
                  fontWeight: 600,
                  background:
                    scope === 'all' ? 'var(--surface-1, white)' : 'transparent',
                  color: scope === 'all' ? 'var(--ink)' : 'var(--ink-mute)',
                  border: 'none',
                  borderRadius: 'var(--r-sm, 4px)',
                  cursor: roleIsImplicitAll ? 'not-allowed' : 'pointer',
                  opacity: roleIsImplicitAll ? 0.6 : 1,
                }}
              >
                All facilities
              </button>
              <button
                type="button"
                onClick={() => setScopeMode('specific')}
                disabled={roleIsImplicitAll || facilities.length === 0}
                style={{
                  padding: '4px 10px',
                  fontSize: 12,
                  fontWeight: 600,
                  background:
                    scope === 'specific' ? 'var(--surface-1, white)' : 'transparent',
                  color: scope === 'specific' ? 'var(--ink)' : 'var(--ink-mute)',
                  border: 'none',
                  borderRadius: 'var(--r-sm, 4px)',
                  cursor:
                    roleIsImplicitAll || facilities.length === 0
                      ? 'not-allowed'
                      : 'pointer',
                  opacity: roleIsImplicitAll || facilities.length === 0 ? 0.6 : 1,
                }}
              >
                Specific facilities
              </button>
            </div>
          </div>

          {/* Facility chip grid — only shown when scope is 'specific'.
              Hidden in 'all' mode to avoid the visual noise of a long
              chip list that doesn't actually apply. */}
          {scope === 'specific' && !roleIsImplicitAll && (
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))',
                gap: 6,
                maxHeight: 220,
                overflowY: 'auto',
                background: 'var(--surface)',
                border: '1px solid var(--hairline)',
                borderRadius: 'var(--r-md)',
                padding: 10,
              }}
            >
              {facilities.map((f) => {
                const checked = selectedFacilityIds.has(f.id)
                return (
                  <label
                    key={f.id}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: 6,
                      padding: '6px 8px',
                      border: `1px solid ${checked ? 'var(--accent)' : 'var(--hairline)'}`,
                      background: checked
                        ? 'color-mix(in srgb, var(--accent) 12%, transparent)'
                        : 'transparent',
                      borderRadius: 6,
                      fontSize: 12,
                      cursor: 'pointer',
                      color: checked ? 'var(--accent)' : 'var(--ink)',
                      fontWeight: checked ? 600 : 500,
                    }}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => onToggleFacility(f.id)}
                    />
                    <span
                      style={{
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                      title={f.name}
                    >
                      {f.name}
                    </span>
                  </label>
                )
              })}
            </div>
          )}
        </div>
      )}
    </form>
  )
}

// CapToggle — quiet-default permission control. A row that follows the role
// default shows a muted dash; an explicit Grant/Deny lights up as a colored
// chip. Clicking opens a small Default/Grant/Deny popover. This keeps a screen
// of ~30 capabilities calm — only the overrides draw the eye.
function CapToggle({
  baseline,
  override,
  busy,
  onChange,
}: {
  baseline: boolean
  override: boolean | null
  busy: boolean
  onChange: (val: boolean | null) => void
}) {
  const [open, setOpen] = useState(false)
  const state: 'default' | 'grant' | 'deny' =
    override === null ? 'default' : override ? 'grant' : 'deny'

  // Close on outside click.
  useEffect(() => {
    if (!open) return
    const close = () => setOpen(false)
    // defer so the opening click doesn't immediately close it
    const id = window.setTimeout(() => document.addEventListener('click', close), 0)
    return () => { window.clearTimeout(id); document.removeEventListener('click', close) }
  }, [open])

  const pick = (val: boolean | null) => {
    setOpen(false)
    onChange(val)
  }

  return (
    <div className="cap-toggle">
      <button
        type="button"
        className={`cap-chip is-${state}${busy ? ' is-busy' : ''}`}
        disabled={busy}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={(e) => { e.stopPropagation(); setOpen((v) => !v) }}
        title={
          state === 'default'
            ? `Follows role · currently ${baseline ? 'allowed' : 'blocked'}`
            : state === 'grant' ? 'Granted for this person' : 'Denied for this person'
        }
      >
        {busy ? (
          <Loader2 size={11} className="animate-spin" />
        ) : state === 'grant' ? (
          <><Icon name="check" size={11} /> Granted</>
        ) : state === 'deny' ? (
          <><Icon name="x" size={11} /> Denied</>
        ) : (
          <><span className="cap-chip-dash" /> {baseline ? 'Allowed' : 'Blocked'}</>
        )}
        <Icon name="chevron_d" size={11} />
      </button>

      {open && (
        <div className="cap-menu" role="menu" onClick={(e) => e.stopPropagation()}>
          <button
            type="button"
            className={`cap-menu-item${state === 'default' ? ' on' : ''}`}
            onClick={() => pick(null)}
          >
            <span className="cap-menu-dot default" />
            <span className="cap-menu-text">
              <b>Follow role</b>
              <em>{baseline ? 'Allowed by their role' : 'Blocked by their role'}</em>
            </span>
            {state === 'default' && <Icon name="check" size={13} />}
          </button>
          <button
            type="button"
            className={`cap-menu-item${state === 'grant' ? ' on' : ''}`}
            onClick={() => pick(true)}
          >
            <span className="cap-menu-dot grant" />
            <span className="cap-menu-text">
              <b>Grant</b>
              <em>Always allow, regardless of role</em>
            </span>
            {state === 'grant' && <Icon name="check" size={13} />}
          </button>
          <button
            type="button"
            className={`cap-menu-item${state === 'deny' ? ' on' : ''}`}
            onClick={() => pick(false)}
          >
            <span className="cap-menu-dot deny" />
            <span className="cap-menu-text">
              <b>Deny</b>
              <em>Always block, regardless of role</em>
            </span>
            {state === 'deny' && <Icon name="check" size={13} />}
          </button>
        </div>
      )}
    </div>
  )
}

// MemberPermissionsBody — the Permissions tab. Per-user capability overrides on
// top of the role default; quiet rows for "follows role", loud chips for an
// explicit Grant/Deny. Filter box + reset-all for the long catalog. Each row
// auto-saves independently of the modal's Save (role/scope) button.
function MemberPermissionsBody({ member }: { member: MemberRow }) {
  const [data, setData] = useState<MemberCapabilitiesResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState<string | null>(null)
  const [busyKey, setBusyKey] = useState<string | null>(null)
  const [filter, setFilter] = useState('')

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    saasApi
      .getMemberCapabilities(member.user_id)
      .then((d) => { if (!cancelled) setData(d) })
      .catch((e) => { if (!cancelled) setErr(e?.message || 'Failed to load permissions') })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [member.user_id])

  const setOverride = async (key: string, allowed: boolean | null) => {
    setBusyKey(key)
    setErr(null)
    setData((prev) => prev && {
      ...prev,
      capabilities: prev.capabilities.map((c) =>
        c.key === key
          ? { ...c, override: allowed, effective: allowed === null ? c.baseline : allowed }
          : c,
      ),
    })
    try {
      await saasApi.setMemberCapability(member.user_id, key, allowed)
    } catch (e: any) {
      setErr(e?.message || 'Failed to update permission')
      try {
        const fresh = await saasApi.getMemberCapabilities(member.user_id)
        setData(fresh)
      } catch { /* keep optimistic state */ }
    } finally {
      setBusyKey(null)
    }
  }

  const resetAll = async () => {
    const overridden = data?.capabilities.filter((c) => c.override !== null) ?? []
    if (!overridden.length) return
    if (!confirm(`Reset ${overridden.length} custom permission${overridden.length === 1 ? '' : 's'} back to role default?`)) return
    for (const c of overridden) {
      // sequential — keeps the optimistic UI honest and avoids hammering
      // eslint-disable-next-line no-await-in-loop
      await setOverride(c.key, null)
    }
  }

  const q = filter.trim().toLowerCase()
  const grouped = useMemo(() => {
    const out: { category: string; items: MemberCapabilityItem[] }[] = []
    const idx = new Map<string, number>()
    for (const c of data?.capabilities ?? []) {
      if (q && !(`${c.label} ${c.description ?? ''} ${c.category}`.toLowerCase().includes(q))) continue
      if (!idx.has(c.category)) {
        idx.set(c.category, out.length)
        out.push({ category: c.category, items: [] })
      }
      out[idx.get(c.category)!].items.push(c)
    }
    return out
  }, [data, q])

  const overrideCount = data?.capabilities.filter((c) => c.override !== null).length ?? 0

  if (data?.is_owner) {
    return (
      <div className="mm-perms-owner">
        <Icon name="crown" size={22} />
        <div>
          <div className="mm-perms-owner-title">Owners have every permission</div>
          <p>To limit what this person can access, change their role first.</p>
        </div>
      </div>
    )
  }

  if (loading) {
    return <div className="mm-tab-loading"><Loader2 size={18} className="animate-spin" /> Loading permissions…</div>
  }
  if (err && !data) {
    return <div className="msg error"><Icon name="alert" size={13} /> {err}</div>
  }

  return (
    <div className="mm-perms">
      <div className="mm-perms-bar">
        <div className="mm-perms-search">
          <Icon name="search" size={14} />
          <input
            type="text"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Filter permissions…"
            aria-label="Filter permissions"
          />
        </div>
        <div className="mm-perms-summary">
          {overrideCount > 0 ? (
            <>
              <span className="mm-perms-count">{overrideCount} custom</span>
              <button type="button" className="mm-perms-reset" onClick={() => void resetAll()}>
                Reset all
              </button>
            </>
          ) : (
            <span className="mm-perms-alldefault">All following role</span>
          )}
        </div>
      </div>

      {err && <div className="msg error" style={{ marginBottom: 10 }}><Icon name="alert" size={13} /> {err}</div>}

      <div className="mm-perms-scroll">
        {grouped.length === 0 ? (
          <div className="mm-perms-empty">No permissions match “{filter}”.</div>
        ) : (
          grouped.map((g) => (
            <div key={g.category} className="mm-perms-group">
              <div className="mm-perms-cat">{g.category}</div>
              {g.items.map((c) => {
                const overridden = c.override !== null
                return (
                  <div key={c.key} className={`mm-cap-row${overridden ? ' is-override' : ''}`}>
                    <div className="mm-cap-info">
                      <span className="mm-cap-label">{c.label}</span>
                      {c.description && <span className="mm-cap-desc">{c.description}</span>}
                    </div>
                    <CapToggle
                      baseline={c.baseline}
                      override={c.override}
                      busy={busyKey === c.key}
                      onChange={(val) => void setOverride(c.key, val)}
                    />
                  </div>
                )
              })}
            </div>
          ))
        )}
      </div>
    </div>
  )
}

type ManageTab = 'role' | 'access' | 'permissions'

function ManageMemberModal({
  member,
  facilities,
  onClose,
  onSaved,
}: {
  member: MemberRow
  facilities: TenantFacility[]
  onClose: () => void
  onSaved: () => void
}) {
  const [tab, setTab] = useState<ManageTab>('role')
  const [role, setRole] = useState<'rep' | 'manager' | 'admin' | 'biller'>(
    (member.role === 'manager' || member.role === 'admin' || member.role === 'biller'
      ? member.role
      : 'rep') as 'rep' | 'manager' | 'admin' | 'biller',
  )
  const [scope, setScope] = useState<'all' | 'specific'>(
    member.scope ?? (member.facility_ids?.length ? 'specific' : 'all'),
  )
  const [picked, setPicked] = useState<Set<string>>(new Set(member.facility_ids ?? []))
  const [saving, setSaving] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  const isOwner = member.role === 'owner'

  // Dirty tracking for role/scope (permissions auto-save independently).
  const initialScope = member.scope ?? (member.facility_ids?.length ? 'specific' : 'all')
  const initialPicked = new Set(member.facility_ids ?? [])
  const roleDirty = !isOwner && role !== (
    member.role === 'manager' || member.role === 'admin' || member.role === 'biller' ? member.role : 'rep'
  )
  const scopeDirty =
    scope !== initialScope ||
    (scope === 'specific' && (
      picked.size !== initialPicked.size ||
      Array.from(picked).some((id) => !initialPicked.has(id))
    ))
  const dirty = roleDirty || scopeDirty

  const togglePicked = (id: string) => {
    setPicked((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const handleSave = async () => {
    setSaving(true)
    setErr(null)
    try {
      const facilityIds = scope === 'all' ? [] : Array.from(picked)
      await saasApi.updateMemberRole(member.id, role, facilityIds)
      onSaved()
    } catch (e: any) {
      setErr(e?.message || 'Failed to save changes')
    } finally {
      setSaving(false)
    }
  }

  const scopeSummary = scope === 'all'
    ? 'All facilities'
    : `${picked.size} facilit${picked.size === 1 ? 'y' : 'ies'}`

  const TABS: { id: ManageTab; label: string; badge?: number }[] = [
    { id: 'role', label: 'Role' },
    { id: 'access', label: 'Access' },
    { id: 'permissions', label: 'Permissions' },
  ]

  return (
    <div
      className="mm-overlay"
      role="dialog"
      aria-modal="true"
      onClick={(e) => { if (e.target === e.currentTarget) onClose() }}
    >
      <div className="mm-modal">
        {/* Identity header */}
        <div className="mm-head">
          <span className="mm-avatar" style={{ background: avatarColor(member) }}>
            {initialsOf(member)}
          </span>
          <div className="mm-head-id">
            <div className="mm-head-name">{member.name || member.email}</div>
            <div className="mm-head-meta">
              <span>{member.email}</span>
              <span className={`team-role-pill ${role}`}>{ROLE_LABELS[role] || role}</span>
              <span className="mm-head-scope">{scopeSummary}</span>
            </div>
          </div>
          <button type="button" className="mm-close" onClick={onClose} aria-label="Close">
            <Icon name="x" size={16} />
          </button>
        </div>

        {/* Tabs */}
        <div className="mm-tabs" role="tablist">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={tab === t.id}
              className={`mm-tab${tab === t.id ? ' on' : ''}`}
              onClick={() => setTab(t.id)}
            >
              {t.label}
            </button>
          ))}
        </div>

        {/* Body */}
        <div className="mm-body">
          {tab === 'role' && (
            isOwner ? (
              <div className="mm-perms-owner">
                <Icon name="crown" size={22} />
                <div>
                  <div className="mm-perms-owner-title">This person is an Owner</div>
                  <p>Owners have full control. Transfer ownership from the Organization settings to change this.</p>
                </div>
              </div>
            ) : (
              <div className="mm-cards">
                {ROLE_OPTIONS.map((opt) => (
                  <label key={opt.value} className={`mm-card${role === opt.value ? ' on' : ''}`}>
                    <input
                      type="radio"
                      name="manage-role"
                      checked={role === opt.value}
                      onChange={() => setRole(opt.value)}
                    />
                    <span className="mm-card-radio" aria-hidden />
                    <span className="mm-card-text">
                      <span className="mm-card-title">{opt.label}</span>
                      <span className="mm-card-sub">{opt.sub}</span>
                    </span>
                  </label>
                ))}
              </div>
            )
          )}

          {tab === 'access' && (
            <div className="mm-cards">
              <label className={`mm-card${scope === 'all' ? ' on' : ''}`}>
                <input
                  type="radio"
                  name="manage-scope"
                  checked={scope === 'all'}
                  onChange={() => setScope('all')}
                />
                <span className="mm-card-radio" aria-hidden />
                <span className="mm-card-text">
                  <span className="mm-card-title">All facilities (org-wide)</span>
                  <span className="mm-card-sub">Sees every facility in the org, including ones added later.</span>
                </span>
              </label>

              <label className={`mm-card${scope === 'specific' ? ' on' : ''}`}>
                <input
                  type="radio"
                  name="manage-scope"
                  checked={scope === 'specific'}
                  onChange={() => setScope('specific')}
                />
                <span className="mm-card-radio" aria-hidden />
                <span className="mm-card-text">
                  <span className="mm-card-title">Specific facilities</span>
                  <span className="mm-card-sub">Only sees the facilities checked below.</span>
                </span>
              </label>

              {scope === 'specific' && (
                <div className="mm-fac-grid">
                  {facilities.length === 0 ? (
                    <span className="mm-fac-empty">No facilities exist yet.</span>
                  ) : (
                    facilities.map((f) => {
                      const checked = picked.has(f.id)
                      return (
                        <label key={f.id} className={`mm-fac${checked ? ' on' : ''}`}>
                          <input type="checkbox" checked={checked} onChange={() => togglePicked(f.id)} />
                          <span title={f.name}>{f.name}</span>
                        </label>
                      )
                    })
                  )}
                </div>
              )}
            </div>
          )}

          {tab === 'permissions' && <MemberPermissionsBody member={member} />}
        </div>

        {/* Footer */}
        <div className="mm-foot">
          <div className="mm-foot-status">
            {tab === 'permissions' ? (
              <span className="mm-foot-hint">Permissions save automatically</span>
            ) : dirty ? (
              <span className="mm-foot-dirty"><span className="mm-foot-dot" /> Unsaved changes</span>
            ) : null}
            {err && <span className="mm-foot-err"><Icon name="alert" size={12} /> {err}</span>}
          </div>
          <div className="mm-foot-actions">
            <button type="button" className="btn btn-ghost" onClick={onClose} disabled={saving}>
              {tab === 'permissions' && !dirty ? 'Done' : 'Cancel'}
            </button>
            {tab !== 'permissions' && (
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => void handleSave()}
                disabled={saving || !dirty || (scope === 'specific' && picked.size === 0)}
              >
                {saving ? 'Saving…' : 'Save changes'}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
