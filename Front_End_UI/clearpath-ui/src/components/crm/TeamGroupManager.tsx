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
    return <div className="p-8 text-center text-(--accent) animate-pulse">Loading team groups…</div>
  }

  return (
    <div className="space-y-3">
      {/* Header */}
      <div className="flex items-center justify-between mb-4">
        <p className="text-sm text-(--ink-soft)">
          Team groups let you @mention entire teams in notes and chatter.
        </p>
        <button
          onClick={() => setShowCreate(!showCreate)}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-(--accent-soft) border border-(--accent-line) text-(--accent) text-sm font-medium hover:bg-(--accent)/25 transition-colors"
        >
          <Plus className="w-3.5 h-3.5" /> New Group
        </button>
      </div>

      {/* Create form */}
      {showCreate && (
        <div className="rounded-lg border border-(--accent-line) bg-(--surface-2) p-4 space-y-3">
          <input
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="Group name (e.g. Closers, Clinical Team)"
            className="w-full px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline-2) text-(--ink) text-sm placeholder-gray-500 focus:outline-none focus:border-(--accent-line)"
          />
          <input
            value={newDesc}
            onChange={(e) => setNewDesc(e.target.value)}
            placeholder="Description (optional)"
            className="w-full px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline-2) text-(--ink) text-sm placeholder-gray-500 focus:outline-none focus:border-(--accent-line)"
          />
          {createError && <p className="text-xs text-(--accent-2)">{createError}</p>}
          <div className="flex gap-2 justify-end">
            <button onClick={() => setShowCreate(false)} className="px-3 py-1.5 text-sm text-(--ink-soft) hover:text-(--ink)">
              Cancel
            </button>
            <button
              onClick={handleCreate}
              disabled={saving || !newName.trim()}
              className="px-4 py-1.5 rounded-lg bg-(--accent) text-(--ink) text-sm font-medium hover:bg-(--accent) disabled:opacity-40 transition-colors"
            >
              {saving ? 'Creating…' : 'Create'}
            </button>
          </div>
        </div>
      )}

      {/* Group list */}
      {groups.length === 0 && !showCreate ? (
        <div className="text-center py-12 text-(--ink-mute) text-sm">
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
                  ? 'border-(--hairline) bg-(--surface-2)'
                  : 'border-(--hairline-2)/20 bg-(--surface) opacity-60'
              }`}
            >
              {/* Group header */}
              <div className="flex items-center gap-2 px-4 py-3">
                <button onClick={() => toggleExpand(group.id)} className="shrink-0 text-(--ink-soft) hover:text-(--ink)">
                  {isOpen ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
                </button>
                <Users className="w-4 h-4 text-(--accent-2) shrink-0" />
                <span className="text-sm font-medium text-(--ink) flex-1">{group.name}</span>
                <span className="text-xs text-(--ink-mute)">{group.member_count} member{group.member_count !== 1 ? 's' : ''}</span>
                {!group.is_active && (
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-gray-600/30 text-(--ink-soft) border border-(--hairline-2)/30">
                    Inactive
                  </span>
                )}
                <button
                  onClick={() => handleToggleActive(group)}
                  className="text-xs text-(--ink-soft) hover:text-(--accent) transition-colors"
                  title={group.is_active ? 'Deactivate' : 'Activate'}
                >
                  {group.is_active ? 'Deactivate' : 'Activate'}
                </button>
                <button
                  onClick={() => handleDelete(group.id)}
                  className="text-(--ink-mute) hover:text-(--accent-2) transition-colors"
                  title="Delete group"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>

              {/* Expanded: member list */}
              {isOpen && (
                <div className="border-t border-(--hairline) px-4 py-3">
                  {group.description && (
                    <p className="text-xs text-(--ink-mute) mb-3">{group.description}</p>
                  )}

                  {groupMembers.length === 0 ? (
                    <p className="text-xs text-(--ink-mute) italic">No members yet.</p>
                  ) : (
                    <ul className="space-y-1.5 mb-3">
                      {groupMembers.map((m) => (
                        <li key={m.user_id} className="flex items-center gap-2 text-sm group/member">
                          <div className="w-5 h-5 rounded-full bg-(--accent-soft) border border-(--accent-line) flex items-center justify-center text-[9px] text-(--accent) font-semibold shrink-0">
                            {(m.user_name || 'U').charAt(0).toUpperCase()}
                          </div>
                          <span className="text-(--ink-soft) flex-1 truncate">{m.user_name || m.user_email}</span>
                          <button
                            onClick={() => handleRemoveMember(group.id, m.user_id)}
                            className="opacity-0 group-hover/member:opacity-100 text-(--ink-mute) hover:text-(--accent-2) transition-all"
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
                    <p className="text-xs text-(--accent-2) mt-1">{memberError}</p>
                  )}
                  {addingTo === group.id ? (
                    <div className="flex items-center gap-2 mt-2">
                      <select
                        value={selectedUserId ?? ''}
                        onChange={(e) => setSelectedUserId(Number(e.target.value) || null)}
                        className="flex-1 px-2 py-1.5 rounded bg-(--surface) border border-(--hairline-2) text-(--ink) text-xs focus:outline-none focus:border-(--accent-line)"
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
                        className="px-2.5 py-1.5 rounded bg-(--accent-soft) border border-(--accent-line) text-(--accent) text-xs hover:bg-(--accent-soft) disabled:opacity-40 transition-colors"
                      >
                        {saving ? <Loader2 className="w-3 h-3 animate-spin" /> : 'Add'}
                      </button>
                      <button
                        onClick={() => { setAddingTo(null); setSelectedUserId(null) }}
                        className="text-(--ink-mute) hover:text-(--ink) text-xs"
                      >
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <button
                      onClick={() => setAddingTo(group.id)}
                      className="flex items-center gap-1 text-xs text-(--accent) hover:text-(--accent) mt-2 transition-colors"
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
