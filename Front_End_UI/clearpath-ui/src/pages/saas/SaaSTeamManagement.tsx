import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { Users, Mail, Shield, Crown, Eye, Trash2, UserPlus, ArrowLeft, Clock, XCircle } from 'lucide-react'
import { saasApi } from '../../services/saasApi'
import { SaaSProfileButton } from '../../components/saas/SaaSProfileButton'

interface Member {
  id: string
  user_id: number
  email: string
  name: string | null
  role: string
  status: string
  joined_at: string | null
}

interface Invitation {
  id: string
  email: string
  role: string
  status: string
  expires_at: string
  created_at: string
  invited_by_name: string | null
}

const ROLE_CONFIG: Record<string, { icon: React.ComponentType<{ className?: string }>; color: string; label: string }> = {
  owner: { icon: Crown, color: 'text-amber-400', label: 'Owner' },
  admin: { icon: Shield, color: 'text-cyan-400', label: 'Admin' },
  member: { icon: Users, color: 'text-blue-400', label: 'Member' },
  viewer: { icon: Eye, color: 'text-gray-400', label: 'Viewer' },
}

/**
 * Embeddable team management panel — no page wrapper / header.
 * Used inline in the Admin Console "Team" tab.
 */
export const TeamPanel = () => {
  const [members, setMembers] = useState<Member[]>([])
  const [invitations, setInvitations] = useState<Invitation[]>([])
  const [loading, setLoading] = useState(true)
  const [inviteEmail, setInviteEmail] = useState('')
  const [inviteRole, setInviteRole] = useState('member')
  const [inviting, setInviting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)

  useEffect(() => { loadData() }, [])

  const loadData = async () => {
    try {
      const [membersData, invitationsData] = await Promise.all([
        saasApi.getMembers(),
        saasApi.getInvitations(),
      ])
      setMembers(membersData)
      setInvitations(invitationsData)
    } catch {
      setError('Failed to load team data')
    } finally {
      setLoading(false)
    }
  }

  const handleInvite = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setSuccess(null)
    setInviting(true)

    try {
      await saasApi.createInvitation(inviteEmail, inviteRole)
      setSuccess(`Invitation sent to ${inviteEmail}`)
      setInviteEmail('')
      loadData()
    } catch (err: any) {
      setError(err.message || 'Failed to send invitation')
    } finally {
      setInviting(false)
    }
  }

  const handleRevokeInvitation = async (id: string) => {
    try {
      await saasApi.revokeInvitation(id)
      loadData()
    } catch (err: any) {
      setError(err.message || 'Failed to revoke invitation')
    }
  }

  const handleRemoveMember = async (id: string) => {
    if (!confirm('Are you sure you want to remove this team member?')) return
    try {
      await saasApi.removeMember(id)
      loadData()
    } catch (err: any) {
      setError(err.message || 'Failed to remove member')
    }
  }

  const handleUpdateRole = async (id: string, role: string) => {
    try {
      await saasApi.updateMemberRole(id, role)
      loadData()
    } catch (err: any) {
      setError(err.message || 'Failed to update role')
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-16">
        <div className="w-10 h-10 border-4 border-cyan-500 border-t-transparent rounded-full animate-spin" />
      </div>
    )
  }

  const pendingInvitations = invitations.filter(i => i.status === 'pending')

  return (
    <div className="space-y-6">
      {/* Status messages */}
      {error && (
        <div className="p-3 bg-red-500/10 border border-red-500/30 rounded-lg text-sm text-red-300">{error}</div>
      )}
      {success && (
        <div className="p-3 bg-emerald-500/10 border border-emerald-500/30 rounded-lg text-sm text-emerald-300">{success}</div>
      )}

      {/* Invite Form */}
      <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-6">
        <h2 className="text-lg font-bold text-white mb-4 flex items-center gap-2">
          <UserPlus className="w-5 h-5 text-cyan-400" />
          Invite Team Member
        </h2>
        <form onSubmit={handleInvite} className="flex flex-wrap gap-3">
          <input
            type="email"
            placeholder="Email address"
            value={inviteEmail}
            onChange={(e) => setInviteEmail(e.target.value)}
            required
            className="flex-1 min-w-[250px] px-4 py-2.5 bg-navy-900/50 border border-navy-600/50 rounded-lg text-white text-sm placeholder-gray-500 focus:border-cyan-500/50 focus:outline-none"
          />
          <select
            value={inviteRole}
            onChange={(e) => setInviteRole(e.target.value)}
            className="px-4 py-2.5 bg-navy-900/50 border border-navy-600/50 rounded-lg text-white text-sm focus:border-cyan-500/50 focus:outline-none"
          >
            <option value="member">Member</option>
            <option value="admin">Admin</option>
            <option value="viewer">Viewer</option>
          </select>
          <button
            type="submit"
            disabled={inviting}
            className="px-6 py-2.5 bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-white text-sm font-semibold rounded-lg transition-all disabled:opacity-50"
          >
            {inviting ? 'Sending...' : 'Send Invite'}
          </button>
        </form>
      </div>

      {/* Members List */}
      <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-6">
        <h2 className="text-lg font-bold text-white mb-4 flex items-center gap-2">
          <Users className="w-5 h-5 text-cyan-400" />
          Team Members ({members.length})
        </h2>
        <div className="space-y-2">
          {members.map((member) => {
            const roleConfig = ROLE_CONFIG[member.role] || ROLE_CONFIG.member
            const RoleIcon = roleConfig.icon
            return (
              <div key={member.id} className="flex items-center gap-4 px-4 py-3 rounded-lg bg-navy-900/30 border border-navy-700/30">
                <div className="w-10 h-10 rounded-full bg-gradient-to-br from-primary-500/30 to-cyan-500/30 flex items-center justify-center">
                  <span className="text-sm font-bold text-white">
                    {(member.name || member.email)[0].toUpperCase()}
                  </span>
                </div>
                <div className="flex-1 min-w-0">
                  <div className="text-sm font-semibold text-white truncate">
                    {member.name || member.email}
                  </div>
                  <div className="text-xs text-gray-400 truncate">{member.email}</div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-navy-800/50 border border-navy-600/30">
                    <RoleIcon className={`w-3.5 h-3.5 ${roleConfig.color}`} />
                    <span className={`text-xs font-medium ${roleConfig.color}`}>{roleConfig.label}</span>
                  </div>
                  {member.role !== 'owner' && (
                    <>
                      <select
                        value={member.role}
                        onChange={(e) => handleUpdateRole(member.id, e.target.value)}
                        className="px-2 py-1 bg-navy-900/50 border border-navy-600/50 rounded text-xs text-gray-300 focus:outline-none"
                      >
                        <option value="admin">Admin</option>
                        <option value="member">Member</option>
                        <option value="viewer">Viewer</option>
                      </select>
                      <button
                        onClick={() => handleRemoveMember(member.id)}
                        className="p-1.5 rounded-lg text-gray-500 hover:text-red-400 hover:bg-red-500/10 transition-colors"
                        title="Remove member"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      </div>

      {/* Pending Invitations */}
      {pendingInvitations.length > 0 && (
        <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-6">
          <h2 className="text-lg font-bold text-white mb-4 flex items-center gap-2">
            <Mail className="w-5 h-5 text-amber-400" />
            Pending Invitations ({pendingInvitations.length})
          </h2>
          <div className="space-y-2">
            {pendingInvitations.map((inv) => (
              <div key={inv.id} className="flex items-center gap-4 px-4 py-3 rounded-lg bg-navy-900/30 border border-amber-500/10">
                <div className="w-10 h-10 rounded-full bg-amber-500/10 flex items-center justify-center">
                  <Mail className="w-5 h-5 text-amber-400" />
                </div>
                <div className="flex-1 min-w-0">
                  <div className="text-sm font-medium text-white truncate">{inv.email}</div>
                  <div className="flex items-center gap-2 text-xs text-gray-400">
                    <span className="capitalize">{inv.role}</span>
                    <span>&middot;</span>
                    <Clock className="w-3 h-3" />
                    <span>Expires {new Date(inv.expires_at).toLocaleDateString()}</span>
                  </div>
                </div>
                <button
                  onClick={() => handleRevokeInvitation(inv.id)}
                  className="flex items-center gap-1.5 px-3 py-1.5 text-xs text-red-400 hover:bg-red-500/10 rounded-lg border border-red-500/20 transition-colors"
                >
                  <XCircle className="w-3.5 h-3.5" />
                  Revoke
                </button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

/**
 * Full-page team management (standalone /saas/team route)
 */
export const SaaSTeamManagement = () => {
  const navigate = useNavigate()

  return (
    <div className="min-h-screen hexagon-bg">
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-50">
        <div className="max-w-5xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-4">
            <button onClick={() => navigate('/saas/dashboard')} className="p-2 rounded-lg hover:bg-navy-800 transition-colors">
              <ArrowLeft className="w-5 h-5 text-gray-400" />
            </button>
            <div>
              <h1 className="text-xl font-bold text-white">Team Management</h1>
              <p className="text-sm text-gray-400">Manage members and invitations</p>
            </div>
          </div>
          <SaaSProfileButton />
        </div>
      </header>

      <main className="max-w-5xl mx-auto px-6 py-8">
        <TeamPanel />
      </main>
    </div>
  )
}
