/**
 * TeamGroupManager — Admin UI for team group CRUD.
 * Renders as a tab inside CRMSettings.
 */
import { useEffect, useState, useCallback } from 'react'
import { Plus, Trash2, Users, UserPlus, X, ChevronDown, ChevronRight, Loader2 } from 'lucide-react'
import { crmApi } from '../../services/crmApi'
import type { TeamGroup, TeamGroupMember, TeamMember } from '../../services/crmApi'

export default function TeamGroupManager() {
  const [groups, setGroups] = useState<TeamGroup[]>([])
  const [loading, setLoading] = useState(true)
  const [expanded, setExpanded] = useState<number | null>(null)
  const [members, setMembers] = useState<Record<number, TeamGroupMember[]>>({})
  const [orgUsers, setOrgUsers] = useState<TeamMember[]>([])
  const [saving, setSaving] = useState(false)

  // Create form
  const [showCreate, setShowCreate] = useState(false)
  const [newName, setNewName] = useState('')
  const [newDesc, setNewDesc] = useState('')
  const [createError, setCreateError] = useState('')

  // Add member
  const [addingTo, setAddingTo] = useState<number | null>(null)
  const [selectedUserId, setSelectedUserId] = useState<number | null>(null)

  useEffect(() => {
    Promise.all([
      crmApi.getTeamGroups(true),
      crmApi.getTeamMembers(),
    ]).then(([g, u]) => {
      setGroups(g)
      setOrgUsers(u)
    }).catch(() => {}).finally(() => setLoading(false))
  }, [])

  const loadMembers = useCallback(async (groupId: number) => {
    const m = await crmApi.getTeamGroupMembers(groupId)
    setMembers((prev) => ({ ...prev, [groupId]: m }))
  }, [])

  const toggleExpand = useCallback((id: number) => {
    if (expanded === id) {
      setExpanded(null)
    } else {
      setExpanded(id)
      if (!members[id]) loadMembers(id)
    }
  }, [expanded, members, loadMembers])

  const handleCreate = async () => {
    if (!newName.trim()) return
    setSaving(true)
    setCreateError('')
    try {
      const created = await crmApi.createTeamGroup({ name: newName.trim(), description: newDesc.trim() || undefined })
      setGroups([...groups, created])
      setNewName('')
      setNewDesc('')
      setShowCreate(false)
    } catch (e: any) {
      setCreateError(e.message || 'Failed to create group')
    }
    setSaving(false)
  }

  const handleDelete = async (id: number) => {
    if (!window.confirm('Delete this team group? This cannot be undone.')) return
    try {
      await crmApi.deleteTeamGroup(id)
      setGroups(groups.filter((g) => g.id !== id))
    } catch { /* group may already be deleted */ }
  }

  const handleToggleActive = async (group: TeamGroup) => {
    const updated = await crmApi.updateTeamGroup(group.id, { is_active: !group.is_active })
    setGroups(groups.map((g) => (g.id === group.id ? updated : g)))
  }

  const [memberError, setMemberError] = useState('')

  const handleAddMember = async (groupId: number) => {
    if (!selectedUserId) return
    setSaving(true)
    setMemberError('')
    try {
      await crmApi.addTeamGroupMembers(groupId, [selectedUserId])
      await loadMembers(groupId)
      setGroups(groups.map((g) =>
        g.id === groupId ? { ...g, member_count: g.member_count + 1 } : g
      ))
      setSelectedUserId(null)
      setAddingTo(null)
    } catch (e: any) {
      setMemberError(e.message || 'Failed to add member')
    }
    setSaving(false)
  }

  const handleRemoveMember = async (groupId: number, userId: number) => {
    try {
      await crmApi.removeTeamGroupMember(groupId, userId)
      setMembers((prev) => ({
        ...prev,
        [groupId]: (prev[groupId] || []).filter((m) => m.user_id !== userId),
      }))
      setGroups(groups.map((g) =>
        g.id === groupId ? { ...g, member_count: Math.max(0, g.member_count - 1) } : g
      ))
    } catch { /* member may already be removed */ }
  }

  if (loading) {
    return <div className="p-8 text-center text-cyan-400 animate-pulse">Loading team groups…</div>
  }

  return (
    <div className="space-y-3">
      {/* Header */}
      <div className="flex items-center justify-between mb-4">
        <p className="text-sm text-gray-400">
          Team groups let you @mention entire teams in notes and chatter.
        </p>
        <button
          onClick={() => setShowCreate(!showCreate)}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 border border-cyan-500/30 text-cyan-300 text-sm font-medium hover:bg-cyan-500/25 transition-colors"
        >
          <Plus className="w-3.5 h-3.5" /> New Group
        </button>
      </div>

      {/* Create form */}
      {showCreate && (
        <div className="rounded-lg border border-cyan-500/30 bg-navy-800/60 p-4 space-y-3">
          <input
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="Group name (e.g. Closers, Clinical Team)"
            className="w-full px-3 py-2 rounded-lg bg-navy-900/50 border border-navy-700/50 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-cyan-500/40"
          />
          <input
            value={newDesc}
            onChange={(e) => setNewDesc(e.target.value)}
            placeholder="Description (optional)"
            className="w-full px-3 py-2 rounded-lg bg-navy-900/50 border border-navy-700/50 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-cyan-500/40"
          />
          {createError && <p className="text-xs text-rose-400">{createError}</p>}
          <div className="flex gap-2 justify-end">
            <button onClick={() => setShowCreate(false)} className="px-3 py-1.5 text-sm text-gray-400 hover:text-white">
              Cancel
            </button>
            <button
              onClick={handleCreate}
              disabled={saving || !newName.trim()}
              className="px-4 py-1.5 rounded-lg bg-cyan-500 text-white text-sm font-medium hover:bg-cyan-600 disabled:opacity-40 transition-colors"
            >
              {saving ? 'Creating…' : 'Create'}
            </button>
          </div>
        </div>
      )}

      {/* Group list */}
      {groups.length === 0 && !showCreate ? (
        <div className="text-center py-12 text-gray-500 text-sm">
          No team groups yet. Create one to enable @mention notifications.
        </div>
      ) : (
        groups.map((group) => {
          const isOpen = expanded === group.id
          const groupMembers = members[group.id] || []
          const existingUserIds = new Set(groupMembers.map((m) => m.user_id))
          const availableUsers = orgUsers.filter((u) => !existingUserIds.has(u.user_id))

          return (
            <div
              key={group.id}
              className={`rounded-lg border overflow-hidden transition-colors ${
                group.is_active
                  ? 'border-navy-700/40 bg-navy-800/40'
                  : 'border-navy-700/20 bg-navy-900/30 opacity-60'
              }`}
            >
              {/* Group header */}
              <div className="flex items-center gap-2 px-4 py-3">
                <button onClick={() => toggleExpand(group.id)} className="shrink-0 text-gray-400 hover:text-white">
                  {isOpen ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
                </button>
                <Users className="w-4 h-4 text-purple-400 shrink-0" />
                <span className="text-sm font-medium text-white flex-1">{group.name}</span>
                <span className="text-xs text-gray-500">{group.member_count} member{group.member_count !== 1 ? 's' : ''}</span>
                {!group.is_active && (
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-gray-600/30 text-gray-400 border border-gray-600/30">
                    Inactive
                  </span>
                )}
                <button
                  onClick={() => handleToggleActive(group)}
                  className="text-xs text-gray-400 hover:text-cyan-300 transition-colors"
                  title={group.is_active ? 'Deactivate' : 'Activate'}
                >
                  {group.is_active ? 'Deactivate' : 'Activate'}
                </button>
                <button
                  onClick={() => handleDelete(group.id)}
                  className="text-gray-500 hover:text-rose-400 transition-colors"
                  title="Delete group"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>

              {/* Expanded: member list */}
              {isOpen && (
                <div className="border-t border-navy-700/40 px-4 py-3">
                  {group.description && (
                    <p className="text-xs text-gray-500 mb-3">{group.description}</p>
                  )}

                  {groupMembers.length === 0 ? (
                    <p className="text-xs text-gray-500 italic">No members yet.</p>
                  ) : (
                    <ul className="space-y-1.5 mb-3">
                      {groupMembers.map((m) => (
                        <li key={m.user_id} className="flex items-center gap-2 text-sm group/member">
                          <div className="w-5 h-5 rounded-full bg-cyan-500/20 border border-cyan-500/30 flex items-center justify-center text-[9px] text-cyan-300 font-semibold shrink-0">
                            {(m.user_name || 'U').charAt(0).toUpperCase()}
                          </div>
                          <span className="text-gray-300 flex-1 truncate">{m.user_name || m.user_email}</span>
                          <button
                            onClick={() => handleRemoveMember(group.id, m.user_id)}
                            className="opacity-0 group-hover/member:opacity-100 text-gray-500 hover:text-rose-400 transition-all"
                            title="Remove"
                          >
                            <X className="w-3.5 h-3.5" />
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}

                  {/* Add member */}
                  {memberError && addingTo === group.id && (
                    <p className="text-xs text-rose-400 mt-1">{memberError}</p>
                  )}
                  {addingTo === group.id ? (
                    <div className="flex items-center gap-2 mt-2">
                      <select
                        value={selectedUserId ?? ''}
                        onChange={(e) => setSelectedUserId(Number(e.target.value) || null)}
                        className="flex-1 px-2 py-1.5 rounded bg-navy-900/60 border border-navy-700/50 text-white text-xs focus:outline-none focus:border-cyan-500/40"
                      >
                        <option value="">Select user…</option>
                        {availableUsers.map((u) => (
                          <option key={u.user_id} value={u.user_id}>
                            {[u.first_name, u.last_name].filter(Boolean).join(' ') || u.email}
                          </option>
                        ))}
                      </select>
                      <button
                        onClick={() => handleAddMember(group.id)}
                        disabled={!selectedUserId || saving}
                        className="px-2.5 py-1.5 rounded bg-cyan-500/20 border border-cyan-500/30 text-cyan-300 text-xs hover:bg-cyan-500/30 disabled:opacity-40 transition-colors"
                      >
                        {saving ? <Loader2 className="w-3 h-3 animate-spin" /> : 'Add'}
                      </button>
                      <button
                        onClick={() => { setAddingTo(null); setSelectedUserId(null) }}
                        className="text-gray-500 hover:text-white text-xs"
                      >
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <button
                      onClick={() => setAddingTo(group.id)}
                      className="flex items-center gap-1 text-xs text-cyan-400 hover:text-cyan-300 mt-2 transition-colors"
                    >
                      <UserPlus className="w-3 h-3" /> Add member
                    </button>
                  )}
                </div>
              )}
            </div>
          )
        })
      )}
    </div>
  )
}
