import { useEffect, useMemo, useState } from 'react'
import { Loader2, Trash2, Sun, UserPlus } from 'lucide-react'
import { PageBar } from '../SettingsShell'
import { Icon } from '../Icon'
import { saasApi, type TenantFacility } from '../../../services/saasApi'

interface MemberRow {
  id: string
  user_id: number
  email: string
  name?: string | null
  role: string
  status: string
  joined_at?: string | null
  last_login?: string | null
}
interface InvitationRow {
  status?: string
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

  // Filtered roster.
  const filtered = useMemo(() => {
    if (!members) return []
    const inactiveCutoff = Date.now() - 7 * 24 * 60 * 60 * 1000
    return members.filter((m) => {
      if (tab === 'owners')   return m.role === 'owner'
      if (tab === 'admins')   return m.role === 'admin'
      if (tab === 'managers') return m.role === 'manager'
      // Reps absorb the legacy `member`/`editor` invitation strings — they
      // map to `rep` after migration 194 but pending invites still carry
      // the old values.
      if (tab === 'reps')     return m.role === 'rep' || m.role === 'member' || m.role === 'editor'
      if (tab === 'billers')  return m.role === 'biller'
      if (tab === 'inactive') {
        if (!m.last_login) return true
        const t = new Date(m.last_login).getTime()
        return !Number.isFinite(t) || t < inactiveCutoff
      }
      return true
    })
  }, [members, tab])

  const handleInvite = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!inviteEmail.trim()) return
    setInviting(true)
    setInviteMsg(null)
    try {
      await saasApi.createInvitation(inviteEmail.trim(), inviteRole)
      // Note: per-facility assignment is a UI-only opt-in today. The
      // invitation row is unchanged on the backend; once the
      // invitee accepts, an admin can promote them to additional
      // facilities from the (forthcoming) member detail view. We
      // surface the selection so admins can mentally batch the work.
      setInviteMsg({ kind: 'ok', text: `Invitation sent to ${inviteEmail.trim()}` })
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
  const showFacilityPicker = activeFacilities.length >= 2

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

      {/* Invite hero strip — single-row layout from the mockup */}
      <form className="team-invite" onSubmit={handleInvite}>
        <div className="team-invite-icon">
          <UserPlus size={20} />
        </div>
        <div>
          <div className="text-base font-semibold" style={{ color: 'var(--ink)' }}>Invite a teammate</div>
          <div className="text-xs" style={{ color: 'var(--ink-mute)' }}>
            They&apos;ll receive an email invitation with a 7-day expiry.
          </div>
        </div>
        <div className="team-invite-fields">
          <input
            type="email"
            required
            placeholder="them@flagler.com"
            value={inviteEmail}
            onChange={(e) => setInviteEmail(e.target.value)}
            className="input input-bordered"
            style={{
              background: 'var(--surface)',
              border: '1px solid var(--hairline)',
              borderRadius: 'var(--r-md)',
              padding: '8px 12px',
              fontSize: 13,
              color: 'var(--ink)',
              width: '100%',
            }}
          />
          <select
            value={inviteRole}
            onChange={(e) => setInviteRole(e.target.value)}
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
        </div>
        <button type="submit" className="btn btn-primary" disabled={inviting}>
          {inviting ? <><Loader2 size={14} className="animate-spin" /> Sending…</> : 'Send invite'}
        </button>
      </form>

      {showFacilityPicker && (
        <div
          className="team-invite-facilities"
          style={{
            display: 'flex',
            gap: 8,
            alignItems: 'center',
            flexWrap: 'wrap',
            padding: '8px 12px',
            marginTop: -12,
            marginBottom: 16,
            background: 'var(--surface)',
            border: '1px solid var(--hairline)',
            borderRadius: 'var(--r-md)',
          }}
        >
          <span style={{ fontSize: 12, color: 'var(--ink-mute)', fontWeight: 500 }}>
            Facility access (optional):
          </span>
          {activeFacilities.map((f) => {
            const checked = inviteFacilityIds.has(f.id)
            return (
              <button
                type="button"
                key={f.id}
                onClick={() => toggleFacility(f.id)}
                className="team-perm-chip"
                aria-pressed={checked}
                style={{
                  cursor: 'pointer',
                  background: checked ? 'color-mix(in srgb, var(--accent) 14%, transparent)' : undefined,
                  borderColor: checked ? 'var(--accent)' : undefined,
                  color: checked ? 'var(--accent)' : undefined,
                  fontWeight: checked ? 600 : undefined,
                }}
              >
                {f.is_default ? `${f.name} · default` : f.name}
              </button>
            )
          })}
          {inviteFacilityIds.size === 0 && (
            <span style={{ fontSize: 11, color: 'var(--ink-mute)', fontStyle: 'italic' }}>
              None selected → assigned to default facility on accept.
            </span>
          )}
        </div>
      )}

      {inviteMsg && (
        <div className={`msg ${inviteMsg.kind === 'ok' ? 'success' : 'error'}`} role="alert" style={{ marginTop: -12, marginBottom: 24 }}>
          <Icon name={inviteMsg.kind === 'ok' ? 'check' : 'alert'} size={14} /> {inviteMsg.text}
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
              {tab === 'inactive' ? 'No inactive members.' : 'No members match this filter.'}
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
                    <span className={`team-role-pill ${rolePill}`}>
                      {rolePill === 'owner' && <Icon name="crown" size={10} />}
                      {rolePill === 'admin' && <Icon name="shield" size={10} />}
                      {rolePill === 'manager' && <Icon name="shield" size={10} />}
                      {rolePill === 'rep' && <Icon name="user" size={10} />}
                      {rolePill === 'biller' && <Icon name="user" size={10} />}
                      {roleLabel}
                    </span>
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
                    {/* Decorative theme toggle — the mockup shows it, but acting on
                        per-row theme preference is owned by the user, not an admin. */}
                    <button
                      type="button"
                      className="team-roster-action"
                      aria-label="Theme preview (placeholder)"
                      tabIndex={-1}
                      disabled
                    >
                      <Sun size={14} />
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
    </>
  )
}
