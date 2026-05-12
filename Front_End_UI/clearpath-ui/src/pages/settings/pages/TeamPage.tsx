import { useEffect, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { PageBar } from '../SettingsShell'
import { Icon } from '../Icon'
import { TeamPanel } from '../../saas/SaaSTeamManagement'
import { saasApi } from '../../../services/saasApi'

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

export function TeamPage() {
  const [members, setMembers] = useState<MemberRow[] | null>(null)
  const [invitations, setInvitations] = useState<InvitationRow[] | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    Promise.all([
      // Members endpoint — any authed member can read.
      saasApi.getMembers().catch(() => []) as Promise<MemberRow[]>,
      // Invitations endpoint — admin-gated. Non-admins get 403; treat as 0.
      saasApi.getInvitations('pending').catch(() => []) as Promise<InvitationRow[]>,
    ])
      .then(([m, inv]) => {
        if (cancelled) return
        setMembers(m || [])
        setInvitations(inv || [])
      })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [])

  // Derived stats — when loading, render the dash placeholder; when loaded,
  // compute from the cached rosters.
  const memberCount = members?.length ?? null
  const adminCount = members
    ? members.filter((m) => m.role === 'owner' || m.role === 'admin').length
    : null
  const pendingInvites = invitations?.length ?? null
  const active7d = members ? activeInLast7Days(members) : null

  const valueOrDash = (n: number | null) =>
    n === null ? (loading ? <Loader2 size={18} className="animate-spin" /> : '—') : n

  return (
    <>
      <PageBar
        eyebrow="05 · Access"
        title="Team"
        tag="Invite teammates and manage their workspace roles, permissions, and access scopes."
      />

      {/* Stats tiles — live counts derived from the members + invitations endpoints */}
      <div className="team-grid">
        <div className="team-stat">
          <div className="team-stat-eye"><Icon name="users" size={12} />Members</div>
          <div className="team-stat-val">{valueOrDash(memberCount)}</div>
          <div className="team-stat-sub">Active in the workspace</div>
        </div>
        <div className="team-stat">
          <div className="team-stat-eye"><Icon name="crown" size={12} />Admins &amp; Owners</div>
          <div className="team-stat-val">{valueOrDash(adminCount)}</div>
          <div className="team-stat-sub">
            {memberCount && adminCount !== null
              ? `${Math.round((adminCount / Math.max(1, memberCount)) * 100)}% of roster`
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

      {/* Live roster — uses the existing TeamPanel */}
      <div className="team-roster-wrap">
        <div className="team-roster-head">
          <div className="team-roster-title">
            <Icon name="users" size={18} />
            Roster
          </div>
        </div>
        <div style={{ padding: 16 }}>
          <TeamPanel />
        </div>
      </div>
    </>
  )
}
