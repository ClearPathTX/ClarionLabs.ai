import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Settings, Plus, Trash2, ChevronDown, ChevronRight, Save, Zap, ToggleLeft, ToggleRight, Users, Bell, Mail, Building2, Eye, AlertTriangle, Pencil, ArchiveRestore } from 'lucide-react'
import { CRMLayout, TeamGroupManager, getCrmBase } from '../components/crm'
import { useCRM } from '../contexts/CRMContext'
import { crmApi } from '../services/crmApi'
import { saasApi } from '../services/saasApi'
import { useCapability } from '../hooks/useCapability'
import type { PicklistValue, CustomFieldDef, WorkflowRule, NotificationPrefItem, EmailTemplateItem } from '../services/crmApi'

// Roles assignable via the role-update endpoint. 'owner' is intentionally
// omitted — the backend rejects role-edit attempts on the last owner and
// transfer-ownership is a separate flow.
//
// Canonical roles after the PR 4 RBAC backfill: owner|admin|manager|rep|biller.
// `member`/`viewer` were retired by migration 194 and no longer appear on
// `organization_members.role`.
const ASSIGNABLE_ROLES = [
  { value: 'admin',   label: 'Admin' },
  { value: 'manager', label: 'Manager' },
  { value: 'rep',     label: 'Rep' },
  { value: 'biller',  label: 'Biller (VOB only)' },
]

interface OrgMember {
  id: string
  user_id: number
  email: string
  name: string | null
  role: string
  status: string
  joined_at: string | null
}

const TeamMembersManager = () => {
  const [members, setMembers] = useState<OrgMember[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [savingId, setSavingId] = useState<string | null>(null)
  const [savedId, setSavedId] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    saasApi
      .getMembers()
      .then((rows: any[]) => {
        if (!cancelled) setMembers(rows as OrgMember[])
      })
      .catch((e: any) => {
        if (!cancelled) setError(e?.message || 'Failed to load members')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  const handleRoleChange = async (member: OrgMember, newRole: string) => {
    if (newRole === member.role) return
    setSavingId(member.id)
    try {
      await saasApi.updateMemberRole(member.id, newRole)
      setMembers(curr => curr.map(m => (m.id === member.id ? { ...m, role: newRole } : m)))
      setSavedId(member.id)
      setTimeout(() => setSavedId(s => (s === member.id ? null : s)), 2000)
    } catch (e: any) {
      setError(e?.message || 'Failed to update role')
    } finally {
      setSavingId(null)
    }
  }

  if (loading) return <div className="p-8 text-center text-(--accent) animate-pulse">Loading members…</div>

  return (
    <div className="space-y-4 max-w-3xl">
      <div>
        <p className="text-xs text-(--ink-mute)">
          Set each team member's role. <strong>Biller</strong> users only see the VOB Queue —
          use this for external billing partners. Last owner cannot be downgraded.
        </p>
      </div>

      {error && (
        <div className="text-xs text-(--crit) bg-(--crit-soft) border border-(--crit-line) rounded-lg px-3 py-2">
          {error}
        </div>
      )}

      <div className="rounded-xl border border-(--hairline) bg-(--surface-2) overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-(--surface-3)">
            <tr className="text-left text-[10px] uppercase tracking-wider text-(--ink-mute)">
              <th className="px-4 py-2 font-medium">Name</th>
              <th className="px-4 py-2 font-medium">Email</th>
              <th className="px-4 py-2 font-medium">Role</th>
              <th className="px-4 py-2 font-medium w-16"></th>
            </tr>
          </thead>
          <tbody>
            {members.map(m => (
              <tr key={m.id} className="border-t border-(--hairline)">
                <td className="px-4 py-2 text-(--ink)">{m.name || '—'}</td>
                <td className="px-4 py-2 text-(--ink-soft) text-xs">{m.email}</td>
                <td className="px-4 py-2">
                  {m.role === 'owner' ? (
                    <span className="text-xs text-(--ink-soft) font-medium">Owner</span>
                  ) : (
                    <select
                      value={m.role}
                      disabled={savingId === m.id}
                      onChange={e => handleRoleChange(m, e.target.value)}
                      className="px-2 py-1 rounded-md bg-(--surface) border border-(--hairline) text-(--ink) text-xs focus:outline-none focus:border-(--accent) disabled:opacity-50"
                    >
                      {/* Include current role even if it's not in the assignable list (defensive) */}
                      {ASSIGNABLE_ROLES.some(r => r.value === m.role)
                        ? null
                        : <option value={m.role}>{m.role}</option>}
                      {ASSIGNABLE_ROLES.map(r => (
                        <option key={r.value} value={r.value}>{r.label}</option>
                      ))}
                    </select>
                  )}
                </td>
                <td className="px-4 py-2 text-right">
                  {savingId === m.id && <span className="text-[10px] text-(--accent)">Saving…</span>}
                  {savedId === m.id && <span className="text-[10px] text-(--ok)">Saved</span>}
                </td>
              </tr>
            ))}
            {members.length === 0 && (
              <tr><td colSpan={4} className="px-4 py-6 text-center text-xs text-(--ink-mute)">No members.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}

/* ============================================================
 * CRMSettings — picklists / custom fields / workflows / groups.
 * Tokenized against Clarion design system; light + dark resolve
 * via the global cascade (see clarion-tokens.css).
 * ============================================================ */

// Shared utility classes used many times below — keep them inline
// rather than extracting to CSS classes so the page stays a single
// hop away from "I want to change this color in dark mode."
const INPUT_CLS = 'mt-1 w-full px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline) text-(--ink) text-sm placeholder:text-(--ink-mute) focus:outline-none focus:border-(--accent)'
const INPUT_XS_CLS = 'flex-1 px-2 py-1.5 rounded-md bg-(--surface) border border-(--hairline) text-(--ink) text-xs placeholder:text-(--ink-mute) focus:outline-none focus:border-(--accent)'
const SELECT_CLS = 'mt-1 w-full px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline) text-(--ink) text-sm focus:outline-none focus:border-(--accent)'
const FIELD_LABEL_CLS = 'text-[10px] uppercase tracking-wider text-(--ink-mute)'

// =========================================================================
// Picklist Manager
// =========================================================================

const COLOR_PRESETS = [
  { label: 'Blue', value: '#3b82f6' },
  { label: 'Cyan', value: '#06b6d4' },
  { label: 'Green', value: '#22c55e' },
  { label: 'Emerald', value: '#10b981' },
  { label: 'Amber', value: '#f59e0b' },
  { label: 'Orange', value: '#f97316' },
  { label: 'Red', value: '#ef4444' },
  { label: 'Purple', value: '#a855f7' },
  { label: 'Pink', value: '#ec4899' },
  { label: 'Slate', value: '#64748b' },
]

const PicklistManager = () => {
  const [picklists, setPicklists] = useState<Record<string, PicklistValue[]>>({})
  const [loading, setLoading] = useState(true)
  const [expandedList, setExpandedList] = useState<string | null>(null)
  const [newValue, setNewValue] = useState<Record<string, { value: string; label: string; color: string }>>({})
  const [saving, setSaving] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editDraft, setEditDraft] = useState<{ label: string; color: string; metadata_json: Record<string, any> | null }>({ label: '', color: '', metadata_json: null })

  useEffect(() => {
    crmApi.getPicklists()
      .then((data) => setPicklists(data.picklists))
      .catch(() => {})
      .finally(() => setLoading(false))
  }, [])

  const listNames = Object.keys(picklists).sort()

  const handleAdd = async (listName: string) => {
    const draft = newValue[listName]
    if (!draft?.value?.trim()) return
    setSaving(true)
    try {
      const created = await crmApi.createPicklistValue({
        name: listName,
        value: draft.value.trim(),
        label: draft.label.trim() || draft.value.trim(),
        display_order: (picklists[listName]?.length || 0) + 1,
        color: draft.color || undefined,
      })
      setPicklists({ ...picklists, [listName]: [...(picklists[listName] || []), created] })
      setNewValue({ ...newValue, [listName]: { value: '', label: '', color: '' } })
    } catch { /* ignore */ }
    setSaving(false)
  }

  const handleDelete = async (listName: string, id: string) => {
    await crmApi.deletePicklistValue(id)
    setPicklists({ ...picklists, [listName]: picklists[listName].filter((v) => v.id !== id) })
  }

  const handleReorder = async (listName: string, index: number, direction: 'up' | 'down') => {
    const items = [...(picklists[listName] || [])]
    const swapIdx = direction === 'up' ? index - 1 : index + 1
    if (swapIdx < 0 || swapIdx >= items.length) return
    // Swap display_order values
    const orderA = items[index].display_order
    const orderB = items[swapIdx].display_order
    try {
      await Promise.all([
        crmApi.updatePicklistValue(items[index].id, { display_order: orderB }),
        crmApi.updatePicklistValue(items[swapIdx].id, { display_order: orderA }),
      ])
      items[index] = { ...items[index], display_order: orderB }
      items[swapIdx] = { ...items[swapIdx], display_order: orderA }
      items.sort((a, b) => a.display_order - b.display_order)
      setPicklists({ ...picklists, [listName]: items })
    } catch { /* ignore */ }
  }

  const startEdit = (v: PicklistValue) => {
    setEditingId(v.id)
    setEditDraft({ label: v.label, color: v.color || '', metadata_json: v.metadata_json ? { ...v.metadata_json } : null })
  }

  const cancelEdit = () => { setEditingId(null) }

  const saveEdit = async (listName: string, id: string) => {
    setSaving(true)
    try {
      const patch: any = { label: editDraft.label, color: editDraft.color || undefined }
      if (editDraft.metadata_json) patch.metadata_json = editDraft.metadata_json
      const updated = await crmApi.updatePicklistValue(id, patch)
      setPicklists({
        ...picklists,
        [listName]: picklists[listName].map((v) => v.id === id ? updated : v),
      })
      setEditingId(null)
    } catch { /* ignore */ }
    setSaving(false)
  }

  const isPipelineStage = (name: string) => name === 'pipeline_stage'

  if (loading) return <div className="p-8 text-center text-(--accent) animate-pulse">Loading picklists…</div>

  return (
    <div className="space-y-2">
      {listNames.map((name) => {
        const items = [...(picklists[name] || [])].sort((a, b) => a.display_order - b.display_order)
        const open = expandedList === name
        return (
          <div key={name} className="rounded-lg border border-(--hairline) bg-(--surface-2) overflow-hidden">
            <button
              onClick={() => setExpandedList(open ? null : name)}
              className="w-full flex items-center gap-2 px-4 py-3 hover:bg-(--surface-3) transition-colors"
            >
              {open ? <ChevronDown className="w-3.5 h-3.5 text-(--accent)" /> : <ChevronRight className="w-3.5 h-3.5 text-(--ink-mute)" />}
              <span className="text-sm font-medium text-(--ink)">{name.replace(/_/g, ' ')}</span>
              <span className="text-[11px] text-(--ink-mute) ml-auto">{items.length} values</span>
            </button>
            {open && (
              <div className="px-4 pb-4 space-y-2">
                {items.map((v, idx) => (
                  <div key={v.id} className="rounded-md bg-(--surface) border border-(--hairline) text-xs overflow-hidden">
                    {editingId === v.id ? (
                      /* ── Edit mode ── */
                      <div className="p-3 space-y-3">
                        <div className="flex items-center gap-2">
                          <span className="text-(--ink-mute) w-12 shrink-0">Label</span>
                          <input value={editDraft.label} onChange={e => setEditDraft({ ...editDraft, label: e.target.value })} className={INPUT_XS_CLS + ' flex-1'} />
                        </div>
                        <div className="flex items-center gap-2">
                          <span className="text-(--ink-mute) w-12 shrink-0">Color</span>
                          <div className="flex items-center gap-1.5 flex-wrap">
                            {COLOR_PRESETS.map(c => (
                              <button key={c.value} onClick={() => setEditDraft({ ...editDraft, color: c.value })}
                                className={`w-5 h-5 rounded-full border-2 transition-all ${editDraft.color === c.value ? 'border-white scale-110' : 'border-transparent'}`}
                                style={{ backgroundColor: c.value }} title={c.label} />
                            ))}
                          </div>
                        </div>
                        {/* Metadata editor for pipeline stages */}
                        {isPipelineStage(name) && (
                          <div className="space-y-2 pt-2 border-t border-(--hairline)">
                            <p className="text-[10px] text-(--ink-mute) font-medium uppercase tracking-wider">Stage Metadata</p>
                            <div className="grid grid-cols-2 gap-2">
                              <div className="flex items-center gap-2">
                                <span className="text-(--ink-mute) text-[10px] w-20 shrink-0">Maps to status</span>
                                <input value={editDraft.metadata_json?.maps_to_status || ''} onChange={e => setEditDraft({ ...editDraft, metadata_json: { ...(editDraft.metadata_json || {}), maps_to_status: e.target.value } })} placeholder="e.g. new" className={INPUT_XS_CLS + ' flex-1'} />
                              </div>
                              <div className="flex items-center gap-2">
                                <span className="text-(--ink-mute) text-[10px] w-20 shrink-0">Probability %</span>
                                <input type="number" min={0} max={100} value={editDraft.metadata_json?.probability ?? ''} onChange={e => setEditDraft({ ...editDraft, metadata_json: { ...(editDraft.metadata_json || {}), probability: e.target.value ? Number(e.target.value) : null } })} className={INPUT_XS_CLS + ' flex-1'} />
                              </div>
                              <label className="flex items-center gap-2 cursor-pointer">
                                <input type="checkbox" checked={!!editDraft.metadata_json?.is_closed} onChange={e => setEditDraft({ ...editDraft, metadata_json: { ...(editDraft.metadata_json || {}), is_closed: e.target.checked } })} className="accent-(--accent)" />
                                <span className="text-(--ink-mute) text-[10px]">Closed stage</span>
                              </label>
                              <label className="flex items-center gap-2 cursor-pointer">
                                <input type="checkbox" checked={!!editDraft.metadata_json?.is_won} onChange={e => setEditDraft({ ...editDraft, metadata_json: { ...(editDraft.metadata_json || {}), is_won: e.target.checked } })} className="accent-(--accent)" />
                                <span className="text-(--ink-mute) text-[10px]">Won stage</span>
                              </label>
                            </div>
                          </div>
                        )}
                        <div className="flex justify-end gap-2 pt-1">
                          <button onClick={cancelEdit} className="px-2.5 py-1 rounded text-(--ink-mute) hover:text-(--ink) hover:bg-(--surface-3) text-xs">Cancel</button>
                          <button onClick={() => saveEdit(name, v.id)} disabled={saving || !editDraft.label.trim()} className="px-2.5 py-1 rounded bg-(--accent) text-(--accent-ink) text-xs font-medium disabled:opacity-40"><Save className="w-3 h-3 inline mr-1" />Save</button>
                        </div>
                      </div>
                    ) : (
                      /* ── View mode ── */
                      <div className="flex items-center gap-2 px-3 py-2">
                        {/* Reorder arrows */}
                        <div className="flex flex-col gap-0.5 shrink-0">
                          <button onClick={() => handleReorder(name, idx, 'up')} disabled={idx === 0} className="text-(--ink-mute) hover:text-(--accent) disabled:opacity-20 disabled:cursor-default"><ChevronRight className="w-3 h-3 -rotate-90" /></button>
                          <button onClick={() => handleReorder(name, idx, 'down')} disabled={idx === items.length - 1} className="text-(--ink-mute) hover:text-(--accent) disabled:opacity-20 disabled:cursor-default"><ChevronRight className="w-3 h-3 rotate-90" /></button>
                        </div>
                        {v.color && <div className="w-3 h-3 rounded-full shrink-0" style={{ backgroundColor: v.color }} />}
                        <span className="text-(--ink) flex-1">{v.label}</span>
                        <span className="text-(--ink-mute)">{v.value}</span>
                        {v.is_default && <span className="text-[9px] px-1.5 py-0.5 rounded-full bg-(--accent-soft) text-(--accent) border border-(--accent-line)">Default</span>}
                        <button onClick={() => startEdit(v)} className="text-(--ink-mute) hover:text-(--accent)" title="Edit"><Pencil className="w-3 h-3" /></button>
                        {!v.is_system && (
                          <button onClick={() => handleDelete(name, v.id)} className="text-(--ink-mute) hover:text-(--crit)" title="Delete"><Trash2 className="w-3 h-3" /></button>
                        )}
                      </div>
                    )}
                  </div>
                ))}
                {/* Pipeline stage cap warning — Seller Hub renders only the canonical 7 */}
                {isPipelineStage(name) && items.length >= 7 && (
                  <div className={`mt-2 px-3 py-2 rounded-md text-[11px] flex items-start gap-2 ${
                    items.length > 7
                      ? 'bg-(--warn-soft) border border-(--warn-line) text-(--warn)'
                      : 'bg-(--accent-soft) border border-(--accent-line) text-(--accent)'
                  }`}>
                    <AlertTriangle className="w-3.5 h-3.5 mt-0.5 shrink-0" />
                    <span>
                      {items.length > 7
                        ? `You have ${items.length} pipeline stages. The Seller Hub bar shows only the first 7 (by display order); additional stages appear in Kanban only.`
                        : 'You’re at the 7-stage limit for the Seller Hub pipeline bar. Adding more will display in Kanban only.'}
                    </span>
                  </div>
                )}

                {/* Add new value */}
                <div className="flex items-center gap-2 mt-2">
                  <input
                    value={newValue[name]?.value || ''}
                    onChange={(e) => setNewValue({ ...newValue, [name]: { ...newValue[name], value: e.target.value, label: newValue[name]?.label || '', color: newValue[name]?.color || '' } })}
                    placeholder="Value (key)"
                    className={INPUT_XS_CLS}
                  />
                  <input
                    value={newValue[name]?.label || ''}
                    onChange={(e) => setNewValue({ ...newValue, [name]: { ...newValue[name], label: e.target.value, value: newValue[name]?.value || '', color: newValue[name]?.color || '' } })}
                    placeholder="Label"
                    className={INPUT_XS_CLS}
                  />
                  <div className="flex items-center gap-1">
                    {COLOR_PRESETS.slice(0, 5).map(c => (
                      <button key={c.value} onClick={() => setNewValue({ ...newValue, [name]: { ...newValue[name], value: newValue[name]?.value || '', label: newValue[name]?.label || '', color: c.value } })}
                        className={`w-4 h-4 rounded-full border-2 ${newValue[name]?.color === c.value ? 'border-white scale-110' : 'border-transparent'}`}
                        style={{ backgroundColor: c.value }} title={c.label} />
                    ))}
                  </div>
                  <button
                    onClick={() => handleAdd(name)}
                    disabled={saving || !newValue[name]?.value?.trim()}
                    className="px-3 py-1.5 rounded-md bg-(--accent) text-(--accent-ink) text-xs font-medium hover:brightness-110 disabled:opacity-40 flex items-center gap-1"
                  >
                    <Plus className="w-3 h-3" /> Add
                  </button>
                </div>
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

// =========================================================================
// Custom Fields Manager
// =========================================================================

const CustomFieldsManager = () => {
  const [fields, setFields] = useState<CustomFieldDef[]>([])
  const [loading, setLoading] = useState(true)
  const [objectType, setObjectType] = useState<'lead' | 'contact' | 'account'>('lead')
  const [showNew, setShowNew] = useState(false)
  const [newField, setNewField] = useState({ field_name: '', field_label: '', field_type: 'text', options: '' })
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    setLoading(true)
    crmApi.getCustomFieldDefs(objectType)
      .then(setFields)
      .catch(() => setFields([]))
      .finally(() => setLoading(false))
  }, [objectType])

  const handleCreate = async () => {
    if (!newField.field_name.trim() || !newField.field_label.trim()) return
    setSaving(true)
    try {
      const created = await crmApi.createCustomFieldDef({
        object_type: objectType,
        field_name: newField.field_name.trim().toLowerCase().replace(/\s+/g, '_'),
        field_label: newField.field_label.trim(),
        field_type: newField.field_type,
        options: newField.field_type === 'dropdown' || newField.field_type === 'multi_select'
          ? newField.options.split(',').map((o) => o.trim()).filter(Boolean)
          : undefined,
      })
      setFields([...fields, created])
      setNewField({ field_name: '', field_label: '', field_type: 'text', options: '' })
      setShowNew(false)
    } catch { /* ignore */ }
    setSaving(false)
  }

  const handleDelete = async (id: string) => {
    if (!confirm('Deactivate this field?')) return
    await crmApi.deleteCustomFieldDef(id)
    setFields(fields.filter((f) => f.id !== id))
  }

  return (
    <div className="space-y-4">
      {/* Object type tabs */}
      <div className="flex gap-2">
        {(['lead', 'contact', 'account'] as const).map((t) => (
          <button
            key={t}
            onClick={() => setObjectType(t)}
            className={`px-4 py-1.5 rounded-lg text-xs font-medium transition-colors ${
              objectType === t
                ? 'bg-(--accent-soft) border border-(--accent-line) text-(--accent)'
                : 'bg-(--surface-2) border border-(--hairline) text-(--ink-mute) hover:text-(--ink)'
            }`}
          >
            {t === 'lead' ? 'Prospect' : t.charAt(0).toUpperCase() + t.slice(1)} Fields
          </button>
        ))}
      </div>

      {loading ? (
        <div className="p-8 text-center text-(--accent) animate-pulse">Loading…</div>
      ) : (
        <>
          {fields.length === 0 && !showNew && (
            <p className="text-xs text-(--ink-mute) text-center py-8">No custom fields for {objectType === 'lead' ? 'prospect' : objectType}s. Click below to add one.</p>
          )}
          {fields.map((f) => (
            <div key={f.id} className="flex items-center gap-3 px-4 py-3 rounded-lg bg-(--surface-2) border border-(--hairline)">
              <div className="flex-1 min-w-0">
                <p className="text-sm text-(--ink) font-medium">{f.field_label}</p>
                <p className="text-[10px] text-(--ink-mute)">{f.field_name} • {f.field_type}{f.is_required ? ' • Required' : ''}{f.section_name ? ` • ${f.section_name}` : ''}</p>
                {f.options && f.options.length > 0 && (
                  <p className="text-[10px] text-(--ink-mute) mt-0.5">Options: {f.options.join(', ')}</p>
                )}
              </div>
              <button onClick={() => handleDelete(f.id)} className="text-(--ink-mute) hover:text-(--crit)">
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          ))}

          {/* Add new field */}
          {showNew ? (
            <div className="p-4 rounded-lg bg-(--surface-2) border border-(--accent-line) space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className={FIELD_LABEL_CLS}>Field Name (key)</label>
                  <input value={newField.field_name} onChange={(e) => setNewField({ ...newField, field_name: e.target.value })}
                    placeholder="e.g. referral_source" className={INPUT_CLS} />
                </div>
                <div>
                  <label className={FIELD_LABEL_CLS}>Label</label>
                  <input value={newField.field_label} onChange={(e) => setNewField({ ...newField, field_label: e.target.value })}
                    placeholder="e.g. Referral Source" className={INPUT_CLS} />
                </div>
                <div>
                  <label className={FIELD_LABEL_CLS}>Type</label>
                  <select value={newField.field_type} onChange={(e) => setNewField({ ...newField, field_type: e.target.value })}
                    className={SELECT_CLS}>
                    <option value="text">Text</option>
                    <option value="number">Number</option>
                    <option value="currency">Currency</option>
                    <option value="date">Date</option>
                    <option value="checkbox">Checkbox</option>
                    <option value="dropdown">Dropdown</option>
                    <option value="multi_select">Multi-Select</option>
                  </select>
                </div>
                {(newField.field_type === 'dropdown' || newField.field_type === 'multi_select') && (
                  <div>
                    <label className={FIELD_LABEL_CLS}>Options (comma-separated)</label>
                    <input value={newField.options} onChange={(e) => setNewField({ ...newField, options: e.target.value })}
                      placeholder="Option A, Option B, Option C" className={INPUT_CLS} />
                  </div>
                )}
              </div>
              <div className="flex justify-end gap-2">
                <button onClick={() => setShowNew(false)} className="px-3 py-1.5 rounded-lg text-(--ink-mute) hover:text-(--ink) text-sm">Cancel</button>
                <button onClick={handleCreate} disabled={saving} className="px-4 py-1.5 rounded-lg bg-(--accent) text-(--accent-ink) text-sm font-medium hover:brightness-110 disabled:opacity-40 flex items-center gap-1.5">
                  <Save className="w-3.5 h-3.5" /> {saving ? 'Creating…' : 'Create Field'}
                </button>
              </div>
            </div>
          ) : (
            <button onClick={() => setShowNew(true)} className="w-full py-3 rounded-lg border-2 border-dashed border-(--hairline) text-(--ink-mute) hover:text-(--accent) hover:border-(--accent-line) text-xs flex items-center justify-center gap-1.5 transition-colors">
              <Plus className="w-3.5 h-3.5" /> Add Custom Field
            </button>
          )}
        </>
      )}
    </div>
  )
}

// =========================================================================
// Workflow Rules Manager
// =========================================================================

const WorkflowManager = () => {
  const [rules, setRules] = useState<WorkflowRule[]>([])
  const [loading, setLoading] = useState(true)
  const [showNew, setShowNew] = useState(false)
  const [saving, setSaving] = useState(false)
  const [newRule, setNewRule] = useState({
    name: '', trigger_field: 'status', trigger_operator: 'equals', trigger_value: '',
    action_type: 'create_task', action_config_task_text: '', action_config_priority: 'medium',
    action_config_due_days: '1', action_config_title: '', action_config_message: '',
    action_config_field: '', action_config_value: '',
  })

  useEffect(() => {
    crmApi.getWorkflowRules().then(setRules).catch(() => setRules([])).finally(() => setLoading(false))
  }, [])

  const handleCreate = async () => {
    if (!newRule.name.trim() || !newRule.trigger_field.trim()) return
    setSaving(true)
    try {
      let config: Record<string, unknown> = {}
      if (newRule.action_type === 'create_task') {
        config = { task_text: newRule.action_config_task_text, priority: newRule.action_config_priority, due_days: Number(newRule.action_config_due_days) || 1, assignee_field: 'assigned_to_user_id' }
      } else if (newRule.action_type === 'send_notification') {
        config = { title: newRule.action_config_title, message: newRule.action_config_message, target_user_field: 'assigned_to_user_id' }
      } else if (newRule.action_type === 'change_field') {
        config = { field: newRule.action_config_field, value: newRule.action_config_value }
      }
      const created = await crmApi.createWorkflowRule({
        name: newRule.name.trim(),
        description: null,
        is_active: true,
        trigger_field: newRule.trigger_field,
        trigger_operator: newRule.trigger_operator,
        trigger_value: newRule.trigger_value || null,
        action_type: newRule.action_type,
        action_config: config,
      })
      setRules([created, ...rules])
      setShowNew(false)
    } catch { /* ignore */ }
    setSaving(false)
  }

  const toggleActive = async (rule: WorkflowRule) => {
    const updated = await crmApi.updateWorkflowRule(rule.id, { is_active: !rule.is_active })
    setRules(rules.map((r) => (r.id === rule.id ? updated : r)))
  }

  const handleDelete = async (id: string) => {
    if (!confirm('Delete this workflow rule?')) return
    await crmApi.deleteWorkflowRule(id)
    setRules(rules.filter((r) => r.id !== id))
  }

  if (loading) return <div className="p-8 text-center text-(--accent) animate-pulse">Loading workflows…</div>

  const Lbl = ({ children }: { children: React.ReactNode }) => <label className={FIELD_LABEL_CLS}>{children}</label>
  const Inp = ({ value, onChange, placeholder }: { value: string; onChange: (v: string) => void; placeholder?: string }) => (
    <input value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder}
      className={INPUT_CLS} />
  )
  const Sel = ({ value, onChange, children }: { value: string; onChange: (v: string) => void; children: React.ReactNode }) => (
    <select value={value} onChange={(e) => onChange(e.target.value)}
      className={SELECT_CLS}>{children}</select>
  )

  return (
    <div className="space-y-4">
      {rules.map((r) => (
        <div key={r.id} className={`flex items-center gap-3 px-4 py-3 rounded-lg border ${r.is_active ? 'bg-(--surface-2) border-(--accent-line)' : 'bg-(--surface) border-(--hairline) opacity-60'}`}>
          <button onClick={() => toggleActive(r)} title={r.is_active ? 'Deactivate' : 'Activate'}>
            {r.is_active ? <ToggleRight className="w-5 h-5 text-(--accent)" /> : <ToggleLeft className="w-5 h-5 text-(--ink-mute)" />}
          </button>
          <div className="flex-1 min-w-0">
            <p className="text-sm text-(--ink) font-medium">{r.name}</p>
            <p className="text-[10px] text-(--ink-mute)">
              When <span className="text-(--accent)">{r.trigger_field}</span> {r.trigger_operator} {r.trigger_value ? <span className="text-(--ok)">"{r.trigger_value}"</span> : ''} → <span className="text-(--warn)">{r.action_type.replace('_', ' ')}</span>
            </p>
          </div>
          <span className="text-[10px] text-(--ink-mute)">{r.execution_count} runs</span>
          <button onClick={() => handleDelete(r.id)} className="text-(--ink-mute) hover:text-(--crit)"><Trash2 className="w-3.5 h-3.5" /></button>
        </div>
      ))}

      {showNew ? (
        <div className="p-4 rounded-lg bg-(--surface-2) border border-(--warn-line) space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <div><Lbl>Rule Name</Lbl><Inp value={newRule.name} onChange={(v) => setNewRule({ ...newRule, name: v })} placeholder="e.g. Auto-task on VOB verified" /></div>
            <div><Lbl>Trigger Field</Lbl><Inp value={newRule.trigger_field} onChange={(v) => setNewRule({ ...newRule, trigger_field: v })} placeholder="e.g. status" /></div>
            <div><Lbl>Operator</Lbl>
              <Sel value={newRule.trigger_operator} onChange={(v) => setNewRule({ ...newRule, trigger_operator: v })}>
                <option value="equals">Equals</option><option value="not_equals">Not Equals</option>
                <option value="changed">Changed</option><option value="any_change">Any Change</option>
              </Sel>
            </div>
            <div><Lbl>Trigger Value</Lbl><Inp value={newRule.trigger_value} onChange={(v) => setNewRule({ ...newRule, trigger_value: v })} placeholder="e.g. vob_verified" /></div>
            <div className="col-span-2"><Lbl>Action Type</Lbl>
              <Sel value={newRule.action_type} onChange={(v) => setNewRule({ ...newRule, action_type: v })}>
                <option value="create_task">Create Task</option><option value="send_notification">Send Notification</option><option value="change_field">Change Field</option>
              </Sel>
            </div>
          </div>
          {/* Action-specific config */}
          {newRule.action_type === 'create_task' && (
            <div className="grid grid-cols-3 gap-3">
              <div className="col-span-2"><Lbl>Task Text</Lbl><Inp value={newRule.action_config_task_text} onChange={(v) => setNewRule({ ...newRule, action_config_task_text: v })} placeholder="Follow up on VOB approval" /></div>
              <div><Lbl>Priority</Lbl>
                <Sel value={newRule.action_config_priority} onChange={(v) => setNewRule({ ...newRule, action_config_priority: v })}>
                  <option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option>
                </Sel>
              </div>
              <div><Lbl>Due in (days)</Lbl><Inp value={newRule.action_config_due_days} onChange={(v) => setNewRule({ ...newRule, action_config_due_days: v })} placeholder="1" /></div>
            </div>
          )}
          {newRule.action_type === 'send_notification' && (
            <div className="grid grid-cols-2 gap-3">
              <div><Lbl>Title</Lbl><Inp value={newRule.action_config_title} onChange={(v) => setNewRule({ ...newRule, action_config_title: v })} /></div>
              <div><Lbl>Message</Lbl><Inp value={newRule.action_config_message} onChange={(v) => setNewRule({ ...newRule, action_config_message: v })} /></div>
            </div>
          )}
          {newRule.action_type === 'change_field' && (
            <div className="grid grid-cols-2 gap-3">
              <div><Lbl>Field to Change</Lbl><Inp value={newRule.action_config_field} onChange={(v) => setNewRule({ ...newRule, action_config_field: v })} placeholder="e.g. lead_status_flag" /></div>
              <div><Lbl>New Value</Lbl><Inp value={newRule.action_config_value} onChange={(v) => setNewRule({ ...newRule, action_config_value: v })} /></div>
            </div>
          )}
          <div className="flex justify-end gap-2">
            <button onClick={() => setShowNew(false)} className="px-3 py-1.5 rounded-lg text-(--ink-mute) hover:text-(--ink) text-sm">Cancel</button>
            <button onClick={handleCreate} disabled={saving} className="px-4 py-1.5 rounded-lg bg-(--warn) text-white text-sm font-medium hover:brightness-110 disabled:opacity-40 flex items-center gap-1.5">
              <Zap className="w-3.5 h-3.5" /> {saving ? 'Creating…' : 'Create Rule'}
            </button>
          </div>
        </div>
      ) : (
        <button onClick={() => setShowNew(true)} className="w-full py-3 rounded-lg border-2 border-dashed border-(--hairline) text-(--ink-mute) hover:text-(--warn) hover:border-(--warn-line) text-xs flex items-center justify-center gap-1.5 transition-colors">
          <Plus className="w-3.5 h-3.5" /> Add Workflow Rule
        </button>
      )}
    </div>
  )
}

// =========================================================================
// Notification Preferences Manager
// =========================================================================

const EVENT_TYPE_LABELS: Record<string, string> = {
  lead_assigned: 'Lead Assigned to You',
  status_changed: 'Lead Status Changed',
  task_due: 'Task Due',
  task_overdue: 'Task Overdue',
  no_activity: 'No Activity Warning',
  lead_created: 'New Lead Created',
  note_added: 'Note Added',
  vob_sent: 'VOB Sent to Biller',
  vob_in_progress: 'VOB In Progress',
  vob_pending_approval: 'VOB Ready for Approval',
  vob_approved: 'VOB Approved',
  vob_complete: 'VOB Complete (legacy)',
  vob_denied: 'VOB Denied',
  vob_assigned: 'VOB Assigned',
  mention: '@Mention',
  admit_pending: 'Admit Pending',
  clinical_review: 'Clinical Review Needed',
  clinical_cleared: 'Clinical Pre-Screen Cleared',
  workflow_action: 'Workflow Action Fired',
  lead_followed_update: 'Followed Lead Updated',
  messenger_message: 'New Chat Message',
  pitch_note_complete: 'Pitch Note Submitted',
  refer_out: 'Lead Referred Out',
}

const NotificationPrefsManager = () => {
  const [prefs, setPrefs] = useState<NotificationPrefItem[]>([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [dirty, setDirty] = useState<Record<string, { in_app_enabled?: boolean; email_enabled?: boolean }>>({})

  useEffect(() => {
    crmApi.getNotificationPrefs()
      .then(setPrefs)
      .catch(() => {})
      .finally(() => setLoading(false))
  }, [])

  const toggle = (eventType: string, field: 'in_app_enabled' | 'email_enabled') => {
    const current = prefs.find(p => p.event_type === eventType)
    if (!current) return
    const newValue = !(dirty[eventType]?.[field] ?? current[field])
    setDirty({
      ...dirty,
      [eventType]: { ...dirty[eventType], [field]: newValue },
    })
  }

  const getValue = (eventType: string, field: 'in_app_enabled' | 'email_enabled') => {
    if (dirty[eventType]?.[field] !== undefined) return dirty[eventType][field]!
    return prefs.find(p => p.event_type === eventType)?.[field] ?? false
  }

  const handleSave = async () => {
    const updates = Object.entries(dirty).map(([event_type, changes]) => ({ event_type, ...changes }))
    if (updates.length === 0) return
    setSaving(true)
    try {
      const updated = await crmApi.updateNotificationPrefs(updates)
      setPrefs(updated)
      setDirty({})
    } catch { /* ignore */ }
    setSaving(false)
  }

  if (loading) return <div className="p-8 text-center text-(--accent) animate-pulse">Loading preferences…</div>

  const hasDirty = Object.keys(dirty).length > 0

  return (
    <div className="space-y-4">
      <p className="text-xs text-(--ink-mute)">Choose which notifications you receive in-app and via email.</p>
      <div className="rounded-lg border border-(--hairline) overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-(--surface-2) border-b border-(--hairline)">
              <th className="text-left px-4 py-2.5 text-[10px] uppercase tracking-wider text-(--ink-mute) font-semibold">Event</th>
              <th className="w-24 text-center px-2 py-2.5 text-[10px] uppercase tracking-wider text-(--ink-mute) font-semibold">In-App</th>
              <th className="w-24 text-center px-2 py-2.5 text-[10px] uppercase tracking-wider text-(--ink-mute) font-semibold">Email</th>
            </tr>
          </thead>
          <tbody>
            {prefs.map(p => (
              <tr key={p.event_type} className="border-b border-(--hairline) hover:bg-(--surface-2) transition-colors">
                <td className="px-4 py-2.5 text-(--ink) text-xs">{EVENT_TYPE_LABELS[p.event_type] || p.event_type.replace(/_/g, ' ')}</td>
                <td className="text-center px-2 py-2.5">
                  <button onClick={() => toggle(p.event_type, 'in_app_enabled')}>
                    {getValue(p.event_type, 'in_app_enabled')
                      ? <ToggleRight className="w-5 h-5 text-(--accent) mx-auto" />
                      : <ToggleLeft className="w-5 h-5 text-(--ink-mute) mx-auto" />}
                  </button>
                </td>
                <td className="text-center px-2 py-2.5">
                  <button onClick={() => toggle(p.event_type, 'email_enabled')}>
                    {getValue(p.event_type, 'email_enabled')
                      ? <ToggleRight className="w-5 h-5 text-(--accent) mx-auto" />
                      : <ToggleLeft className="w-5 h-5 text-(--ink-mute) mx-auto" />}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {hasDirty && (
        <div className="flex justify-end">
          <button onClick={() => setDirty({})} className="px-4 py-2 text-xs text-(--ink-mute) hover:text-(--ink)">Discard</button>
          <button onClick={handleSave} disabled={saving}
            className="px-5 py-2 rounded-lg bg-(--accent) text-(--accent-ink) text-sm font-medium hover:brightness-110 disabled:opacity-40 flex items-center gap-1.5">
            <Save className="w-3.5 h-3.5" /> {saving ? 'Saving…' : 'Save Preferences'}
          </button>
        </div>
      )}
    </div>
  )
}

// =========================================================================
// Org CRM Config Manager
// =========================================================================

const OrgConfigManager = () => {
  const navigate = useNavigate()
  const crmBase = getCrmBase()
  const { orgCrmConfig } = useCRM()
  // PR 3 RBAC refactor: org CRM config edit is now gated by capability.
  // `orgCrmConfig.user_role === 'admin'` is the legacy axis (the backend
  // returns the org-membership role here). Both paths grant access during
  // dual-gating; PR 5 removes the role-string branch.
  const { allowed: canEditCrmSettings } = useCapability('crm.settings.edit')
  const isAdmin = canEditCrmSettings || orgCrmConfig?.user_role === 'admin'
  const [config, setConfig] = useState({
    skip_prospect_stage: false,
    disable_lead_delete: false,
    facility_contact_email: '',
    business_development_email: '',
    quarterly_admit_target: 18,
  })
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)

  useEffect(() => {
    // Populate from context (fetched on mount)
    setConfig({
      skip_prospect_stage: orgCrmConfig?.skip_prospect_stage ?? false,
      disable_lead_delete: orgCrmConfig?.disable_lead_delete ?? false,
      facility_contact_email: (orgCrmConfig as any)?.facility_contact_email || '',
      business_development_email: (orgCrmConfig as any)?.business_development_email || '',
      quarterly_admit_target: (orgCrmConfig as any)?.quarterly_admit_target || 18,
    })
    setLoading(false)
  }, [orgCrmConfig])

  const handleSave = async () => {
    setSaving(true)
    setSaved(false)
    try {
      await crmApi.updateOrgConfig({
        skip_prospect_stage: config.skip_prospect_stage,
        disable_lead_delete: config.disable_lead_delete,
        facility_contact_email: config.facility_contact_email || null,
        business_development_email: config.business_development_email || null,
        quarterly_admit_target: config.quarterly_admit_target,
      })
      setSaved(true)
      setTimeout(() => setSaved(false), 3000)
    } catch { /* ignore */ }
    setSaving(false)
  }

  if (loading) return <div className="p-8 text-center text-(--accent) animate-pulse">Loading…</div>

  return (
    <div className="space-y-6 max-w-xl">
      <p className="text-xs text-(--ink-mute)">Organization-wide CRM configuration. Changes affect all users.</p>

      {/* Toggle: Skip Prospect Stage */}
      <div className="flex items-center justify-between py-3 border-b border-(--hairline)">
        <div>
          <p className="text-sm font-medium text-(--ink)">Skip Prospect Stage</p>
          <p className="text-xs text-(--ink-mute) mt-0.5">New inbound leads enter the pipeline directly as "New" instead of requiring manual conversion.</p>
        </div>
        <button onClick={() => setConfig({ ...config, skip_prospect_stage: !config.skip_prospect_stage })}>
          {config.skip_prospect_stage
            ? <ToggleRight className="w-6 h-6 text-(--accent)" />
            : <ToggleLeft className="w-6 h-6 text-(--ink-mute)" />}
        </button>
      </div>

      {/* Toggle: Disable Delete */}
      <div className="flex items-center justify-between py-3 border-b border-(--hairline)">
        <div>
          <p className="text-sm font-medium text-(--ink)">Disable Lead Deletion</p>
          <p className="text-xs text-(--ink-mute) mt-0.5">Prevents all users from deleting leads. Use disposition instead (spam, wrong number, etc).</p>
        </div>
        <button onClick={() => setConfig({ ...config, disable_lead_delete: !config.disable_lead_delete })}>
          {config.disable_lead_delete
            ? <ToggleRight className="w-6 h-6 text-(--warn)" />
            : <ToggleLeft className="w-6 h-6 text-(--ink-mute)" />}
        </button>
      </div>

      {/* Recycle Bin — admin-only entry point for restoring deleted leads */}
      {isAdmin && (
        <button
          onClick={() => navigate(`${crmBase}/recycle-bin`)}
          className="w-full flex items-center justify-between py-3 border-b border-(--hairline) text-left hover:bg-(--surface-3)/40 transition-colors px-2 -mx-2 rounded-md"
        >
          <div>
            <p className="text-sm font-medium text-(--ink) flex items-center gap-2">
              <ArchiveRestore className="w-3.5 h-3.5 text-(--accent)" />
              Recycle Bin
            </p>
            <p className="text-xs text-(--ink-mute) mt-0.5">View and restore soft-deleted prospects.</p>
          </div>
          <ChevronRight className="w-4 h-4 text-(--ink-mute)" />
        </button>
      )}

      {/* Facility Contact Email */}
      <div className="py-3 border-b border-(--hairline)">
        <p className="text-sm font-medium text-(--ink)">Facility Contact Email</p>
        <p className="text-xs text-(--ink-mute) mt-0.5 mb-2">Admin alert emails are sent to this address when a patient is admitted.</p>
        <input
          value={config.facility_contact_email}
          onChange={e => setConfig({ ...config, facility_contact_email: e.target.value })}
          placeholder="intake@facility.com"
          className={INPUT_CLS}
        />
        {!config.facility_contact_email?.trim() && (
          <div className="mt-2 flex items-center gap-2 px-3 py-2 rounded-lg bg-amber-500/10 border border-amber-500/20 text-xs text-amber-400">
            <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
            <span>No facility email configured. Admin alert emails on admission will be skipped until this is set.</span>
          </div>
        )}
      </div>

      {/* Business Development Email — automatically notified on every
          Refer Out so BD can track outgoing referrals without depending
          on the rep to remember to cc them. */}
      <div className="py-3 border-b border-(--hairline)">
        <p className="text-sm font-medium text-(--ink)">Business Development Email</p>
        <p className="text-xs text-(--ink-mute) mt-0.5 mb-2">Auto-notified with the patient summary PDF every time a lead is referred out from this organization.</p>
        <input
          type="email"
          value={config.business_development_email}
          onChange={e => setConfig({ ...config, business_development_email: e.target.value })}
          placeholder="bd@yourorg.com"
          className={INPUT_CLS}
        />
        {!config.business_development_email?.trim() && (
          <div className="mt-2 flex items-center gap-2 px-3 py-2 rounded-lg bg-amber-500/10 border border-amber-500/20 text-xs text-amber-400">
            <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
            <span>No BD email configured. Refer-out events will not auto-notify Business Development until this is set.</span>
          </div>
        )}
      </div>

      {/* Quarterly Admit Target */}
      <div className="py-3 border-b border-(--hairline)">
        <p className="text-sm font-medium text-(--ink)">Quarterly Admit Target</p>
        <p className="text-xs text-(--ink-mute) mt-0.5 mb-2">Target number of admissions per quarter (used in Seller Hub dashboard).</p>
        <input
          type="number"
          value={config.quarterly_admit_target}
          onChange={e => setConfig({ ...config, quarterly_admit_target: Number(e.target.value) || 0 })}
          min={0}
          className={INPUT_CLS + ' max-w-[120px]'}
        />
      </div>

      <div className="flex items-center gap-3">
        <button onClick={handleSave} disabled={saving}
          className="px-5 py-2 rounded-lg bg-(--accent) text-(--accent-ink) text-sm font-medium hover:brightness-110 disabled:opacity-40 flex items-center gap-1.5">
          <Save className="w-3.5 h-3.5" /> {saving ? 'Saving…' : 'Save Config'}
        </button>
        {saved && <span className="text-xs text-(--ok) font-medium">Saved</span>}
      </div>
    </div>
  )
}

// =========================================================================
// Email Templates Manager
// =========================================================================

const TEMPLATE_TYPE_LABELS: Record<string, string> = {
  welcome_letter: 'Welcome Letter (Patient)',
  admin_alert: 'Admin Alert (Facility)',
  refer_out: 'Referral Notification',
}

const EmailTemplatesManager = () => {
  const [templates, setTemplates] = useState<EmailTemplateItem[]>([])
  const [loading, setLoading] = useState(true)
  const [editing, setEditing] = useState<EmailTemplateItem | null>(null)
  const [showNew, setShowNew] = useState(false)
  const [saving, setSaving] = useState(false)
  const [preview, setPreview] = useState<{ subject: string; body_html: string } | null>(null)
  const [previewLeadId, setPreviewLeadId] = useState('')

  const [newForm, setNewForm] = useState({ template_type: 'welcome_letter', facility_name: '', subject: '', body_html: '' })
  const [editForm, setEditForm] = useState({ subject: '', body_html: '', facility_name: '', is_active: true })

  useEffect(() => {
    crmApi.getEmailTemplates()
      .then(setTemplates)
      .catch(() => {})
      .finally(() => setLoading(false))
  }, [])

  const handleCreate = async () => {
    if (!newForm.subject.trim() || !newForm.body_html.trim()) return
    setSaving(true)
    try {
      const created = await crmApi.createEmailTemplate({
        template_type: newForm.template_type,
        facility_name: newForm.facility_name || undefined,
        subject: newForm.subject,
        body_html: newForm.body_html,
      })
      setTemplates([...templates, created])
      setShowNew(false)
      setNewForm({ template_type: 'welcome_letter', facility_name: '', subject: '', body_html: '' })
    } catch { /* ignore */ }
    setSaving(false)
  }

  const handleUpdate = async () => {
    if (!editing) return
    setSaving(true)
    try {
      const updated = await crmApi.updateEmailTemplate(editing.id, {
        subject: editForm.subject,
        body_html: editForm.body_html,
        facility_name: editForm.facility_name || null,
        is_active: editForm.is_active,
      })
      setTemplates(templates.map(t => t.id === editing.id ? updated : t))
      setEditing(null)
    } catch { /* ignore */ }
    setSaving(false)
  }

  const handleDelete = async (id: number) => {
    if (!confirm('Delete this email template?')) return
    await crmApi.deleteEmailTemplate(id)
    setTemplates(templates.filter(t => t.id !== id))
  }

  const handleSeedDefaults = async () => {
    setSaving(true)
    try {
      const result = await crmApi.seedEmailTemplates()
      if (result.seeded > 0) {
        const refreshed = await crmApi.getEmailTemplates()
        setTemplates(refreshed)
      }
    } catch { /* ignore */ }
    setSaving(false)
  }

  const handlePreview = async (template: EmailTemplateItem) => {
    const leadId = Number(previewLeadId)
    if (!leadId) return
    try {
      const result = await crmApi.previewEmailTemplate(template.id, leadId)
      setPreview(result)
    } catch { setPreview({ subject: 'Error', body_html: '<p>Failed to render preview. Check the lead ID.</p>' }) }
  }

  const startEdit = (t: EmailTemplateItem) => {
    setEditing(t)
    setEditForm({ subject: t.subject, body_html: t.body_html, facility_name: t.facility_name || '', is_active: t.is_active })
    setPreview(null)
  }

  if (loading) return <div className="p-8 text-center text-(--accent) animate-pulse">Loading templates…</div>

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <p className="text-xs text-(--ink-mute)">Email templates sent on admit, referral, etc. Use {'{{placeholder}}'} syntax for dynamic fields.</p>
        <button onClick={handleSeedDefaults} disabled={saving}
          className="px-3 py-1.5 rounded-lg bg-(--surface-2) border border-(--hairline) text-xs text-(--ink-mute) hover:text-(--ink) disabled:opacity-40">
          Seed Defaults
        </button>
      </div>

      {/* Template list */}
      {templates.map(t => (
        <div key={t.id} className={`rounded-lg border ${t.is_active ? 'border-(--hairline) bg-(--surface-2)' : 'border-(--hairline) bg-(--surface) opacity-60'} overflow-hidden`}>
          <div className="flex items-center gap-3 px-4 py-3">
            <Mail className="w-4 h-4 text-(--accent) shrink-0" />
            <div className="flex-1 min-w-0">
              <p className="text-sm font-medium text-(--ink)">{t.subject}</p>
              <p className="text-[10px] text-(--ink-mute)">
                {TEMPLATE_TYPE_LABELS[t.template_type] || t.template_type}
                {t.facility_name ? ` — ${t.facility_name}` : ' — All Facilities (default)'}
                {!t.is_active && ' — INACTIVE'}
              </p>
            </div>
            <button onClick={() => startEdit(t)} className="text-(--ink-mute) hover:text-(--accent) text-xs px-2 py-1">Edit</button>
            <button onClick={() => handleDelete(t.id)} className="text-(--ink-mute) hover:text-(--crit)"><Trash2 className="w-3.5 h-3.5" /></button>
          </div>

          {/* Edit mode */}
          {editing?.id === t.id && (
            <div className="px-4 pb-4 space-y-3 border-t border-(--hairline)">
              <div className="grid grid-cols-2 gap-3 mt-3">
                <div>
                  <label className={FIELD_LABEL_CLS}>Subject</label>
                  <input value={editForm.subject} onChange={e => setEditForm({ ...editForm, subject: e.target.value })} className={INPUT_CLS} />
                </div>
                <div>
                  <label className={FIELD_LABEL_CLS}>Facility Override (blank = all)</label>
                  <input value={editForm.facility_name} onChange={e => setEditForm({ ...editForm, facility_name: e.target.value })} className={INPUT_CLS} placeholder="Leave blank for org default" />
                </div>
              </div>
              <div>
                <label className={FIELD_LABEL_CLS}>HTML Body</label>
                <textarea value={editForm.body_html} onChange={e => setEditForm({ ...editForm, body_html: e.target.value })}
                  rows={10} className={INPUT_CLS + ' font-mono text-xs resize-y'} />
              </div>
              <div className="flex items-center gap-3">
                <label className="flex items-center gap-2 text-xs text-(--ink-soft) cursor-pointer">
                  <input type="checkbox" checked={editForm.is_active} onChange={e => setEditForm({ ...editForm, is_active: e.target.checked })}
                    className="rounded border-(--hairline-2) bg-(--surface-2) text-(--accent)" />
                  Active
                </label>
              </div>
              {/* Preview */}
              <div className="flex items-center gap-2">
                <input value={previewLeadId} onChange={e => setPreviewLeadId(e.target.value)} placeholder="Lead ID to preview"
                  className={INPUT_XS_CLS + ' max-w-[160px]'} type="number" />
                <button onClick={() => handlePreview(t)} disabled={!previewLeadId}
                  className="px-3 py-1.5 rounded-md bg-(--surface) border border-(--hairline) text-xs text-(--ink-mute) hover:text-(--ink) disabled:opacity-40 flex items-center gap-1">
                  <Eye className="w-3 h-3" /> Preview
                </button>
              </div>
              {preview && (
                <div className="rounded-lg border border-(--accent-line) bg-white p-4 max-h-[300px] overflow-auto">
                  <p className="text-xs font-bold text-gray-900 mb-2">Subject: {preview.subject}</p>
                  <div className="text-xs text-gray-800" dangerouslySetInnerHTML={{ __html: preview.body_html }} />
                </div>
              )}
              <div className="flex justify-end gap-2">
                <button onClick={() => { setEditing(null); setPreview(null) }} className="px-3 py-1.5 text-(--ink-mute) hover:text-(--ink) text-sm">Cancel</button>
                <button onClick={handleUpdate} disabled={saving}
                  className="px-4 py-1.5 rounded-lg bg-(--accent) text-(--accent-ink) text-sm font-medium hover:brightness-110 disabled:opacity-40 flex items-center gap-1.5">
                  <Save className="w-3.5 h-3.5" /> {saving ? 'Saving…' : 'Save'}
                </button>
              </div>
            </div>
          )}
        </div>
      ))}

      {/* Create new */}
      {showNew ? (
        <div className="p-4 rounded-lg bg-(--surface-2) border border-(--accent-line) space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={FIELD_LABEL_CLS}>Template Type</label>
              <select value={newForm.template_type} onChange={e => setNewForm({ ...newForm, template_type: e.target.value })} className={SELECT_CLS}>
                <option value="welcome_letter">Welcome Letter</option>
                <option value="admin_alert">Admin Alert</option>
                <option value="refer_out">Referral Notification</option>
              </select>
            </div>
            <div>
              <label className={FIELD_LABEL_CLS}>Facility (blank = default)</label>
              <input value={newForm.facility_name} onChange={e => setNewForm({ ...newForm, facility_name: e.target.value })} className={INPUT_CLS} placeholder="Leave blank for org default" />
            </div>
            <div className="col-span-2">
              <label className={FIELD_LABEL_CLS}>Subject</label>
              <input value={newForm.subject} onChange={e => setNewForm({ ...newForm, subject: e.target.value })} className={INPUT_CLS} placeholder="Welcome to {{facility_name}}" />
            </div>
            <div className="col-span-2">
              <label className={FIELD_LABEL_CLS}>HTML Body</label>
              <textarea value={newForm.body_html} onChange={e => setNewForm({ ...newForm, body_html: e.target.value })}
                rows={8} className={INPUT_CLS + ' font-mono text-xs resize-y'} placeholder="<p>Hi {{first_name_last_initial}},</p>" />
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button onClick={() => setShowNew(false)} className="px-3 py-1.5 text-(--ink-mute) hover:text-(--ink) text-sm">Cancel</button>
            <button onClick={handleCreate} disabled={saving || !newForm.subject.trim()}
              className="px-4 py-1.5 rounded-lg bg-(--accent) text-(--accent-ink) text-sm font-medium hover:brightness-110 disabled:opacity-40 flex items-center gap-1.5">
              <Save className="w-3.5 h-3.5" /> {saving ? 'Creating…' : 'Create Template'}
            </button>
          </div>
        </div>
      ) : (
        <button onClick={() => setShowNew(true)} className="w-full py-3 rounded-lg border-2 border-dashed border-(--hairline) text-(--ink-mute) hover:text-(--accent) hover:border-(--accent-line) text-xs flex items-center justify-center gap-1.5 transition-colors">
          <Plus className="w-3.5 h-3.5" /> Add Email Template
        </button>
      )}

      {/* Available placeholders hint */}
      <details className="text-xs text-(--ink-mute)">
        <summary className="cursor-pointer hover:text-(--ink)">Available placeholders</summary>
        <div className="mt-2 p-3 rounded-lg bg-(--surface-2) border border-(--hairline) grid grid-cols-3 gap-1 font-mono text-[10px]">
          {['patient_name', 'first_name_last_initial', 'phone', 'email', 'state', 'gender', 'date_of_birth',
            'insurance_provider', 'member_id', 'rx_bin', 'rx_group', 'rx_pcn',
            'facility_name', 'arrival_date_time', 'departure_date_time', 'travel_type', 'flight_numbers',
            'flight_route', 'confirmation_number', 'lead_source',
            'doc_or_mh', 'projected_loc', 'medical_conditions', 'medications', 'psych_diagnosis', 'los', 'special_notes',
          ].map(p => <span key={p}>{`{{${p}}}`}</span>)}
        </div>
      </details>
    </div>
  )
}

// =========================================================================
// Main Settings Page
// =========================================================================

type SettingsTab = 'picklists' | 'fields' | 'workflows' | 'groups' | 'notifications' | 'org_config' | 'templates' | 'members'

export const CRMSettings = () => {
  const [tab, setTab] = useState<SettingsTab>('org_config')

  const tabClass = (active: boolean, tone: 'accent' | 'warn' | 'accent-2' = 'accent') => {
    if (!active) return 'bg-(--surface-2) border border-(--hairline) text-(--ink-mute) hover:text-(--ink)'
    if (tone === 'warn')     return 'bg-(--warn-soft) border border-(--warn-line) text-(--warn)'
    if (tone === 'accent-2') return 'bg-(--accent-2-soft) border border-(--accent-2-line) text-(--accent-2)'
    return 'bg-(--accent-soft) border border-(--accent-line) text-(--accent)'
  }

  const tabs: { key: SettingsTab; label: string; icon: typeof Settings; tone?: 'accent' | 'warn' | 'accent-2' }[] = [
    { key: 'org_config', label: 'Organization', icon: Building2 },
    { key: 'members', label: 'Team Members', icon: Users },
    { key: 'notifications', label: 'Notifications', icon: Bell },
    { key: 'templates', label: 'Email Templates', icon: Mail },
    { key: 'picklists', label: 'Picklists', icon: Settings },
    { key: 'fields', label: 'Custom Fields', icon: Plus },
    { key: 'workflows', label: 'Workflows', icon: Zap, tone: 'warn' },
    { key: 'groups', label: 'Team Groups', icon: Users, tone: 'accent-2' },
  ]

  return (
    <CRMLayout title="CRM Settings" subtitle="Configure organization, notifications, email templates, and more">
      <div className="p-6 max-w-4xl mx-auto">
        {/* Tabs */}
        <div className="flex gap-2 mb-6 flex-wrap">
          {tabs.map(t => (
            <button key={t.key} onClick={() => setTab(t.key)}
              className={`px-4 py-2 rounded-lg text-sm font-medium transition-colors ${tabClass(tab === t.key, t.tone)}`}>
              <t.icon className="w-3.5 h-3.5 inline mr-1.5" />{t.label}
            </button>
          ))}
        </div>

        {tab === 'org_config' && <OrgConfigManager />}
        {tab === 'members' && <TeamMembersManager />}
        {tab === 'notifications' && <NotificationPrefsManager />}
        {tab === 'templates' && <EmailTemplatesManager />}
        {tab === 'picklists' && <PicklistManager />}
        {tab === 'fields' && <CustomFieldsManager />}
        {tab === 'workflows' && <WorkflowManager />}
        {tab === 'groups' && <TeamGroupManager />}
      </div>
    </CRMLayout>
  )
}
