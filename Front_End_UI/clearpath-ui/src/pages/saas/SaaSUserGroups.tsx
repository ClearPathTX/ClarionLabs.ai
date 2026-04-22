import { useState, useEffect, useCallback } from 'react'
import { UserCog, Plus, Trash2, UserPlus, X, Edit2, Check } from 'lucide-react'
import { saasApi } from '../../services/saasApi'
import type { UserGroup, UserGroupMember, MyUserGroup } from '../../services/saasApi'

interface OrgMember {
  id: string
  user_id: number
  email: string
  name: string | null
  role: string
  status: string
}

/**
 * Embeddable admin panel for managing organization user groups.
 * Used inline in the Admin Console "User Groups" tab. Admin/owner only.
 */
export const UserGroupsPanel = () => {
  const [groups, setGroups] = useState<UserGroup[]>([])
  const [orgMembers, setOrgMembers] = useState<OrgMember[]>([])
  const [selectedGroupId, setSelectedGroupId] = useState<string | null>(null)
  const [groupMembers, setGroupMembers] = useState<UserGroupMember[]>([])
  const [loading, setLoading] = useState(true)
  const [membersLoading, setMembersLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)

  // Create form
  const [showCreate, setShowCreate] = useState(false)
  const [newName, setNewName] = useState('')
  const [newDescription, setNewDescription] = useState('')
  const [creating, setCreating] = useState(false)

  // Rename
  const [renamingId, setRenamingId] = useState<string | null>(null)
  const [renameValue, setRenameValue] = useState('')

  // Add member
  const [showAddMember, setShowAddMember] = useState(false)
  const [addMemberUserId, setAddMemberUserId] = useState<number | ''>('')

  const loadGroups = useCallback(async () => {
    try {
      const [groupsData, membersData] = await Promise.all([
        saasApi.getUserGroups(),
        saasApi.getMembers(),
      ])
      setGroups(groupsData.groups)
      setOrgMembers(membersData)
    } catch (err: any) {
      setError(err.message || 'Failed to load user groups')
    } finally {
      setLoading(false)
    }
  }, [])

  const loadGroupMembers = useCallback(async (groupId: string) => {
    setMembersLoading(true)
    try {
      const data = await saasApi.getUserGroupMembers(groupId)
      setGroupMembers(data.members)
    } catch (err: any) {
      setError(err.message || 'Failed to load group members')
    } finally {
      setMembersLoading(false)
    }
  }, [])

  useEffect(() => { loadGroups() }, [loadGroups])

  useEffect(() => {
    if (selectedGroupId) loadGroupMembers(selectedGroupId)
    else setGroupMembers([])
  }, [selectedGroupId, loadGroupMembers])

  const clearMessages = () => {
    setError(null)
    setSuccess(null)
  }

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    clearMessages()
    setCreating(true)
    try {
      const created = await saasApi.createUserGroup(newName.trim(), newDescription.trim() || null)
      setSuccess(`Created group "${created.name}"`)
      setNewName('')
      setNewDescription('')
      setShowCreate(false)
      await loadGroups()
      setSelectedGroupId(created.id)
    } catch (err: any) {
      setError(err.message || 'Failed to create group')
    } finally {
      setCreating(false)
    }
  }

  const handleDelete = async (group: UserGroup) => {
    if (!confirm(`Delete group "${group.name}"? All memberships will be removed.`)) return
    clearMessages()
    try {
      await saasApi.deleteUserGroup(group.id)
      setSuccess(`Deleted group "${group.name}"`)
      if (selectedGroupId === group.id) setSelectedGroupId(null)
      loadGroups()
    } catch (err: any) {
      setError(err.message || 'Failed to delete group')
    }
  }

  const startRename = (group: UserGroup) => {
    setRenamingId(group.id)
    setRenameValue(group.name)
  }

  const submitRename = async (group: UserGroup) => {
    const name = renameValue.trim()
    if (!name || name === group.name) {
      setRenamingId(null)
      return
    }
    clearMessages()
    try {
      await saasApi.updateUserGroup(group.id, { name })
      setRenamingId(null)
      loadGroups()
    } catch (err: any) {
      setError(err.message || 'Failed to rename group')
    }
  }

  const handleAddMember = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!selectedGroupId || addMemberUserId === '') return
    clearMessages()
    try {
      await saasApi.addUserGroupMember(selectedGroupId, Number(addMemberUserId))
      setShowAddMember(false)
      setAddMemberUserId('')
      await Promise.all([loadGroupMembers(selectedGroupId), loadGroups()])
    } catch (err: any) {
      setError(err.message || 'Failed to add member')
    }
  }

  const handleRemoveMember = async (userId: number) => {
    if (!selectedGroupId) return
    if (!confirm('Remove this user from the group?')) return
    clearMessages()
    try {
      await saasApi.removeUserGroupMember(selectedGroupId, userId)
      await Promise.all([loadGroupMembers(selectedGroupId), loadGroups()])
    } catch (err: any) {
      setError(err.message || 'Failed to remove member')
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-16">
        <div className="w-10 h-10 border-4 border-cyan-500 border-t-transparent rounded-full animate-spin" />
      </div>
    )
  }

  const selectedGroup = groups.find((g) => g.id === selectedGroupId) || null
  const memberIdSet = new Set(groupMembers.map((m) => m.user_id))
  const addableMembers = orgMembers.filter((m) => !memberIdSet.has(m.user_id))

  return (
    <div className="space-y-6">
      {error && (
        <div className="p-3 bg-red-500/10 border border-red-500/30 rounded-lg text-sm text-red-300">{error}</div>
      )}
      {success && (
        <div className="p-3 bg-emerald-500/10 border border-emerald-500/30 rounded-lg text-sm text-emerald-300">{success}</div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Groups list */}
        <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-6">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-lg font-bold text-white flex items-center gap-2">
              <UserCog className="w-5 h-5 text-cyan-400" />
              User Groups ({groups.length})
            </h2>
            <button
              onClick={() => {
                setShowCreate((v) => !v)
                clearMessages()
              }}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-white text-xs font-semibold rounded-lg transition-all"
            >
              <Plus className="w-4 h-4" /> New Group
            </button>
          </div>

          {showCreate && (
            <form onSubmit={handleCreate} className="mb-4 p-4 bg-navy-900/40 border border-navy-700/40 rounded-lg space-y-3">
              <input
                type="text"
                placeholder="Group name (e.g. Sales Reps)"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                required
                maxLength={120}
                className="w-full px-3 py-2 bg-navy-900/60 border border-navy-600/50 rounded-lg text-white text-sm placeholder-gray-500 focus:border-cyan-500/50 focus:outline-none"
              />
              <input
                type="text"
                placeholder="Description (optional)"
                value={newDescription}
                onChange={(e) => setNewDescription(e.target.value)}
                className="w-full px-3 py-2 bg-navy-900/60 border border-navy-600/50 rounded-lg text-white text-sm placeholder-gray-500 focus:border-cyan-500/50 focus:outline-none"
              />
              <div className="flex gap-2">
                <button
                  type="submit"
                  disabled={creating || !newName.trim()}
                  className="px-4 py-2 bg-gradient-to-r from-cyan-500 to-blue-600 text-white text-sm font-semibold rounded-lg disabled:opacity-50"
                >
                  {creating ? 'Creating...' : 'Create'}
                </button>
                <button
                  type="button"
                  onClick={() => setShowCreate(false)}
                  className="px-4 py-2 text-sm text-gray-400 hover:text-white"
                >
                  Cancel
                </button>
              </div>
            </form>
          )}

          {groups.length === 0 ? (
            <div className="text-sm text-gray-400 py-6 text-center">
              No user groups yet. Create one to start organizing your team.
            </div>
          ) : (
            <div className="space-y-2">
              {groups.map((group) => {
                const isSelected = group.id === selectedGroupId
                const isRenaming = group.id === renamingId
                return (
                  <div
                    key={group.id}
                    className={`flex items-center gap-3 px-4 py-3 rounded-lg border transition-colors ${
                      isSelected
                        ? 'bg-cyan-500/10 border-cyan-500/40'
                        : 'bg-navy-900/30 border-navy-700/30 hover:border-navy-600/60'
                    }`}
                  >
                    <button
                      onClick={() => setSelectedGroupId(group.id)}
                      className="flex-1 min-w-0 text-left"
                    >
                      {isRenaming ? (
                        <input
                          autoFocus
                          value={renameValue}
                          onChange={(e) => setRenameValue(e.target.value)}
                          onClick={(e) => e.stopPropagation()}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') submitRename(group)
                            if (e.key === 'Escape') setRenamingId(null)
                          }}
                          className="w-full px-2 py-1 bg-navy-900/60 border border-cyan-500/40 rounded text-sm text-white"
                        />
                      ) : (
                        <>
                          <div className="text-sm font-semibold text-white truncate">{group.name}</div>
                          {group.description && (
                            <div className="text-xs text-gray-400 truncate">{group.description}</div>
                          )}
                        </>
                      )}
                    </button>
                    <div className="text-xs text-gray-500 shrink-0">
                      {group.member_count} {group.member_count === 1 ? 'member' : 'members'}
                    </div>
                    {isRenaming ? (
                      <>
                        <button
                          onClick={() => submitRename(group)}
                          className="p-1.5 rounded-lg text-emerald-400 hover:bg-emerald-500/10"
                          title="Save"
                        >
                          <Check className="w-4 h-4" />
                        </button>
                        <button
                          onClick={() => setRenamingId(null)}
                          className="p-1.5 rounded-lg text-gray-500 hover:text-white hover:bg-white/5"
                          title="Cancel"
                        >
                          <X className="w-4 h-4" />
                        </button>
                      </>
                    ) : (
                      <>
                        <button
                          onClick={() => startRename(group)}
                          className="p-1.5 rounded-lg text-gray-500 hover:text-cyan-400 hover:bg-cyan-500/10"
                          title="Rename"
                        >
                          <Edit2 className="w-4 h-4" />
                        </button>
                        <button
                          onClick={() => handleDelete(group)}
                          className="p-1.5 rounded-lg text-gray-500 hover:text-red-400 hover:bg-red-500/10"
                          title="Delete"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </>
                    )}
                  </div>
                )
              })}
            </div>
          )}
        </div>

        {/* Members of selected group */}
        <div className="bg-navy-800/50 border border-navy-600/30 rounded-xl p-6">
          {!selectedGroup ? (
            <div className="text-sm text-gray-400 py-6 text-center">
              Select a group to view and manage its members.
            </div>
          ) : (
            <>
              <div className="flex items-center justify-between mb-4">
                <div className="min-w-0">
                  <h2 className="text-lg font-bold text-white truncate">{selectedGroup.name}</h2>
                  {selectedGroup.description && (
                    <p className="text-xs text-gray-400 truncate">{selectedGroup.description}</p>
                  )}
                </div>
                <button
                  onClick={() => {
                    setShowAddMember((v) => !v)
                    clearMessages()
                  }}
                  disabled={addableMembers.length === 0}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-white text-xs font-semibold rounded-lg transition-all disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  <UserPlus className="w-4 h-4" /> Add Member
                </button>
              </div>

              {showAddMember && addableMembers.length > 0 && (
                <form onSubmit={handleAddMember} className="mb-4 p-4 bg-navy-900/40 border border-navy-700/40 rounded-lg flex flex-wrap gap-3">
                  <select
                    value={addMemberUserId}
                    onChange={(e) => setAddMemberUserId(e.target.value === '' ? '' : Number(e.target.value))}
                    required
                    className="flex-1 min-w-[200px] px-3 py-2 bg-navy-900/60 border border-navy-600/50 rounded-lg text-white text-sm focus:border-cyan-500/50 focus:outline-none"
                  >
                    <option value="">Select an org member...</option>
                    {addableMembers.map((m) => (
                      <option key={m.user_id} value={m.user_id}>
                        {m.name || m.email} ({m.email})
                      </option>
                    ))}
                  </select>
                  <button
                    type="submit"
                    disabled={addMemberUserId === ''}
                    className="px-4 py-2 bg-gradient-to-r from-cyan-500 to-blue-600 text-white text-sm font-semibold rounded-lg disabled:opacity-50"
                  >
                    Add
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowAddMember(false)}
                    className="px-4 py-2 text-sm text-gray-400 hover:text-white"
                  >
                    Cancel
                  </button>
                </form>
              )}

              {membersLoading ? (
                <div className="flex items-center justify-center py-8">
                  <div className="w-6 h-6 border-2 border-cyan-500 border-t-transparent rounded-full animate-spin" />
                </div>
              ) : groupMembers.length === 0 ? (
                <div className="text-sm text-gray-400 py-6 text-center">
                  No members yet. Add an org member to this group.
                </div>
              ) : (
                <div className="space-y-2">
                  {groupMembers.map((m) => (
                    <div key={m.id} className="flex items-center gap-3 px-4 py-3 rounded-lg bg-navy-900/30 border border-navy-700/30">
                      <div className="w-9 h-9 rounded-full bg-gradient-to-br from-primary-500/30 to-cyan-500/30 flex items-center justify-center">
                        <span className="text-sm font-bold text-white">
                          {(m.full_name || m.email || '?')[0].toUpperCase()}
                        </span>
                      </div>
                      <div className="flex-1 min-w-0">
                        <div className="text-sm font-semibold text-white truncate">
                          {m.full_name || m.email}
                        </div>
                        {m.email && <div className="text-xs text-gray-400 truncate">{m.email}</div>}
                      </div>
                      <button
                        onClick={() => handleRemoveMember(m.user_id)}
                        className="p-1.5 rounded-lg text-gray-500 hover:text-red-400 hover:bg-red-500/10"
                        title="Remove from group"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  )
}

/**
 * Read-only view of the current user's groups and their members.
 * Visible to any authenticated org member (non-admins included).
 */
export const MyGroupsPanel = () => {
  const [groups, setGroups] = useState<MyUserGroup[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const data = await saasApi.getMyUserGroups()
        if (!cancelled) setGroups(data.groups)
      } catch (err: any) {
        if (!cancelled) setError(err.message || 'Failed to load your groups')
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => { cancelled = true }
  }, [])

  return (
    <div className="bg-gradient-to-br from-navy-800/80 to-navy-900/50 rounded-3xl p-6 backdrop-blur-sm">
      <div className="flex items-center gap-3 mb-5">
        <div className="w-10 h-10 rounded-2xl bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center shadow-lg shadow-cyan-500/20">
          <UserCog className="w-5 h-5 text-white" />
        </div>
        <div>
          <h3 className="text-lg font-semibold text-white">My Groups</h3>
          <p className="text-xs text-gray-400">
            User groups you belong to in this organization. Admins manage groups in the Admin Console.
          </p>
        </div>
      </div>

      {loading ? (
        <div className="flex items-center justify-center py-12">
          <div className="w-8 h-8 border-4 border-cyan-500 border-t-transparent rounded-full animate-spin" />
        </div>
      ) : error ? (
        <div className="text-sm text-red-400 py-8 text-center">{error}</div>
      ) : groups.length === 0 ? (
        <div className="text-sm text-gray-400 py-8 text-center">
          You're not a member of any user groups yet.
        </div>
      ) : (
        <div className="space-y-3">
          {groups.map((g) => (
            <div key={g.id} className="rounded-xl bg-navy-900/40 border border-navy-700/30 overflow-hidden">
              <div className="flex items-center gap-4 px-4 py-3">
                <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-cyan-500/20 to-blue-600/20 flex items-center justify-center">
                  <UserCog className="w-5 h-5 text-cyan-400" />
                </div>
                <div className="flex-1 min-w-0">
                  <div className="text-sm font-semibold text-white truncate">{g.name}</div>
                  {g.description && (
                    <div className="text-xs text-gray-400 truncate">{g.description}</div>
                  )}
                </div>
                <div className="text-xs text-gray-500 shrink-0 text-right">
                  {g.added_at && <div>Added {new Date(g.added_at).toLocaleDateString()}</div>}
                  <div>{g.members.length} {g.members.length === 1 ? 'member' : 'members'}</div>
                </div>
              </div>
              {g.members.length > 0 && (
                <div className="border-t border-navy-700/30 bg-navy-950/30 px-4 py-3">
                  <div className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-2">Members</div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-2">
                    {g.members.map((m) => (
                      <div key={m.id} className="flex items-center gap-2 min-w-0">
                        <div className="w-7 h-7 rounded-full bg-gradient-to-br from-cyan-500/30 to-blue-600/30 flex items-center justify-center text-xs font-semibold text-cyan-300 shrink-0">
                          {(m.full_name || m.email || '?').trim().charAt(0).toUpperCase()}
                        </div>
                        <div className="min-w-0">
                          <div className="text-sm text-white truncate">{m.full_name || m.email || 'Unknown user'}</div>
                          {m.full_name && m.email && (
                            <div className="text-xs text-gray-500 truncate">{m.email}</div>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
