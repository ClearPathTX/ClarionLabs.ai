import { useEffect, useState } from 'react'
import { Settings, Plus, Trash2, ChevronDown, ChevronRight, Save, Zap, ToggleLeft, ToggleRight, Users } from 'lucide-react'
import { CRMLayout, TeamGroupManager } from '../components/crm'
import { crmApi } from '../services/crmApi'
import type { PicklistValue, CustomFieldDef, WorkflowRule } from '../services/crmApi'

// =========================================================================
// Picklist Manager
// =========================================================================

const PicklistManager = () => {
  const [picklists, setPicklists] = useState<Record<string, PicklistValue[]>>({})
  const [loading, setLoading] = useState(true)
  const [expandedList, setExpandedList] = useState<string | null>(null)
  const [newValue, setNewValue] = useState<Record<string, { value: string; label: string }>>({})
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    crmApi.getPicklists()
      .then((data) => setPicklists(data as any))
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
      })
      setPicklists({ ...picklists, [listName]: [...(picklists[listName] || []), created] })
      setNewValue({ ...newValue, [listName]: { value: '', label: '' } })
    } catch { /* ignore */ }
    setSaving(false)
  }

  const handleDelete = async (listName: string, id: string) => {
    await crmApi.deletePicklistValue(id)
    setPicklists({ ...picklists, [listName]: picklists[listName].filter((v) => v.id !== id) })
  }

  if (loading) return <div className="p-8 text-center text-cyan-400 animate-pulse">Loading picklists…</div>

  return (
    <div className="space-y-2">
      {listNames.map((name) => {
        const items = picklists[name] || []
        const open = expandedList === name
        return (
          <div key={name} className="rounded-lg border border-navy-700/40 bg-navy-800/40 overflow-hidden">
            <button
              onClick={() => setExpandedList(open ? null : name)}
              className="w-full flex items-center gap-2 px-4 py-3 hover:bg-navy-700/30 transition-colors"
            >
              {open ? <ChevronDown className="w-3.5 h-3.5 text-cyan-400" /> : <ChevronRight className="w-3.5 h-3.5 text-gray-500" />}
              <span className="text-sm font-medium text-white">{name.replace(/_/g, ' ')}</span>
              <span className="text-[11px] text-gray-500 ml-auto">{items.length} values</span>
            </button>
            {open && (
              <div className="px-4 pb-4 space-y-2">
                {items.map((v) => (
                  <div key={v.id} className="flex items-center gap-2 px-3 py-2 rounded-md bg-navy-900/40 border border-navy-700/50 text-xs">
                    {v.color && <div className="w-3 h-3 rounded-full shrink-0" style={{ backgroundColor: v.color }} />}
                    <span className="text-white flex-1">{v.label}</span>
                    <span className="text-gray-500">{v.value}</span>
                    {v.is_default && <span className="text-[9px] px-1.5 py-0.5 rounded-full bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">Default</span>}
                    {!v.is_system && (
                      <button onClick={() => handleDelete(name, v.id)} className="text-gray-600 hover:text-rose-400">
                        <Trash2 className="w-3 h-3" />
                      </button>
                    )}
                  </div>
                ))}
                {/* Add new value */}
                <div className="flex items-center gap-2 mt-2">
                  <input
                    value={newValue[name]?.value || ''}
                    onChange={(e) => setNewValue({ ...newValue, [name]: { ...newValue[name], value: e.target.value, label: newValue[name]?.label || '' } })}
                    placeholder="Value"
                    className="flex-1 px-2 py-1.5 rounded-md bg-navy-900/70 border border-navy-700/50 text-white text-xs placeholder-gray-600 focus:outline-none focus:border-cyan-500/50"
                  />
                  <input
                    value={newValue[name]?.label || ''}
                    onChange={(e) => setNewValue({ ...newValue, [name]: { ...newValue[name], label: e.target.value, value: newValue[name]?.value || '' } })}
                    placeholder="Label (optional)"
                    className="flex-1 px-2 py-1.5 rounded-md bg-navy-900/70 border border-navy-700/50 text-white text-xs placeholder-gray-600 focus:outline-none focus:border-cyan-500/50"
                  />
                  <button
                    onClick={() => handleAdd(name)}
                    disabled={saving || !newValue[name]?.value?.trim()}
                    className="px-3 py-1.5 rounded-md bg-cyan-500 text-white text-xs font-medium hover:bg-cyan-600 disabled:opacity-40 flex items-center gap-1"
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
                ? 'bg-cyan-500/20 border border-cyan-500/40 text-cyan-300'
                : 'bg-navy-800/60 border border-navy-700/50 text-gray-400 hover:text-white'
            }`}
          >
            {t.charAt(0).toUpperCase() + t.slice(1)} Fields
          </button>
        ))}
      </div>

      {loading ? (
        <div className="p-8 text-center text-cyan-400 animate-pulse">Loading…</div>
      ) : (
        <>
          {fields.length === 0 && !showNew && (
            <p className="text-xs text-gray-500 text-center py-8">No custom fields for {objectType}s. Click below to add one.</p>
          )}
          {fields.map((f) => (
            <div key={f.id} className="flex items-center gap-3 px-4 py-3 rounded-lg bg-navy-800/40 border border-navy-700/40">
              <div className="flex-1 min-w-0">
                <p className="text-sm text-white font-medium">{f.field_label}</p>
                <p className="text-[10px] text-gray-500">{f.field_name} • {f.field_type}{f.is_required ? ' • Required' : ''}{f.section_name ? ` • ${f.section_name}` : ''}</p>
                {f.options && f.options.length > 0 && (
                  <p className="text-[10px] text-gray-600 mt-0.5">Options: {f.options.join(', ')}</p>
                )}
              </div>
              <button onClick={() => handleDelete(f.id)} className="text-gray-600 hover:text-rose-400">
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          ))}

          {/* Add new field */}
          {showNew ? (
            <div className="p-4 rounded-lg bg-navy-800/60 border border-cyan-500/30 space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-[10px] uppercase tracking-wider text-gray-400">Field Name (key)</label>
                  <input value={newField.field_name} onChange={(e) => setNewField({ ...newField, field_name: e.target.value })}
                    placeholder="e.g. referral_source" className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm placeholder-gray-600 focus:outline-none focus:border-cyan-500/50" />
                </div>
                <div>
                  <label className="text-[10px] uppercase tracking-wider text-gray-400">Label</label>
                  <input value={newField.field_label} onChange={(e) => setNewField({ ...newField, field_label: e.target.value })}
                    placeholder="e.g. Referral Source" className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm placeholder-gray-600 focus:outline-none focus:border-cyan-500/50" />
                </div>
                <div>
                  <label className="text-[10px] uppercase tracking-wider text-gray-400">Type</label>
                  <select value={newField.field_type} onChange={(e) => setNewField({ ...newField, field_type: e.target.value })}
                    className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm focus:outline-none focus:border-cyan-500/50">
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
                    <label className="text-[10px] uppercase tracking-wider text-gray-400">Options (comma-separated)</label>
                    <input value={newField.options} onChange={(e) => setNewField({ ...newField, options: e.target.value })}
                      placeholder="Option A, Option B, Option C" className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm placeholder-gray-600 focus:outline-none focus:border-cyan-500/50" />
                  </div>
                )}
              </div>
              <div className="flex justify-end gap-2">
                <button onClick={() => setShowNew(false)} className="px-3 py-1.5 rounded-lg text-gray-400 hover:text-white text-sm">Cancel</button>
                <button onClick={handleCreate} disabled={saving} className="px-4 py-1.5 rounded-lg bg-cyan-500 text-white text-sm font-medium hover:bg-cyan-600 disabled:opacity-40 flex items-center gap-1.5">
                  <Save className="w-3.5 h-3.5" /> {saving ? 'Creating…' : 'Create Field'}
                </button>
              </div>
            </div>
          ) : (
            <button onClick={() => setShowNew(true)} className="w-full py-3 rounded-lg border-2 border-dashed border-navy-700/50 text-gray-500 hover:text-cyan-400 hover:border-cyan-500/30 text-xs flex items-center justify-center gap-1.5 transition-colors">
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

  if (loading) return <div className="p-8 text-center text-cyan-400 animate-pulse">Loading workflows…</div>

  const Lbl = ({ children }: { children: React.ReactNode }) => <label className="text-[10px] uppercase tracking-wider text-gray-400">{children}</label>
  const Inp = ({ value, onChange, placeholder }: { value: string; onChange: (v: string) => void; placeholder?: string }) => (
    <input value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder}
      className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm placeholder-gray-600 focus:outline-none focus:border-cyan-500/50" />
  )
  const Sel = ({ value, onChange, children }: { value: string; onChange: (v: string) => void; children: React.ReactNode }) => (
    <select value={value} onChange={(e) => onChange(e.target.value)}
      className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm focus:outline-none focus:border-cyan-500/50">{children}</select>
  )

  return (
    <div className="space-y-4">
      {rules.map((r) => (
        <div key={r.id} className={`flex items-center gap-3 px-4 py-3 rounded-lg border ${r.is_active ? 'bg-navy-800/40 border-cyan-500/20' : 'bg-navy-900/30 border-navy-700/30 opacity-60'}`}>
          <button onClick={() => toggleActive(r)} title={r.is_active ? 'Deactivate' : 'Activate'}>
            {r.is_active ? <ToggleRight className="w-5 h-5 text-cyan-400" /> : <ToggleLeft className="w-5 h-5 text-gray-500" />}
          </button>
          <div className="flex-1 min-w-0">
            <p className="text-sm text-white font-medium">{r.name}</p>
            <p className="text-[10px] text-gray-500">
              When <span className="text-cyan-300">{r.trigger_field}</span> {r.trigger_operator} {r.trigger_value ? <span className="text-emerald-300">"{r.trigger_value}"</span> : ''} → <span className="text-amber-300">{r.action_type.replace('_', ' ')}</span>
            </p>
          </div>
          <span className="text-[10px] text-gray-500">{r.execution_count} runs</span>
          <button onClick={() => handleDelete(r.id)} className="text-gray-600 hover:text-rose-400"><Trash2 className="w-3.5 h-3.5" /></button>
        </div>
      ))}

      {showNew ? (
        <div className="p-4 rounded-lg bg-navy-800/60 border border-amber-500/30 space-y-3">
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
            <button onClick={() => setShowNew(false)} className="px-3 py-1.5 rounded-lg text-gray-400 hover:text-white text-sm">Cancel</button>
            <button onClick={handleCreate} disabled={saving} className="px-4 py-1.5 rounded-lg bg-amber-500 text-white text-sm font-medium hover:bg-amber-600 disabled:opacity-40 flex items-center gap-1.5">
              <Zap className="w-3.5 h-3.5" /> {saving ? 'Creating…' : 'Create Rule'}
            </button>
          </div>
        </div>
      ) : (
        <button onClick={() => setShowNew(true)} className="w-full py-3 rounded-lg border-2 border-dashed border-navy-700/50 text-gray-500 hover:text-amber-400 hover:border-amber-500/30 text-xs flex items-center justify-center gap-1.5 transition-colors">
          <Plus className="w-3.5 h-3.5" /> Add Workflow Rule
        </button>
      )}
    </div>
  )
}

// =========================================================================
// Main Settings Page
// =========================================================================

export const CRMSettings = () => {
  const [tab, setTab] = useState<'picklists' | 'fields' | 'workflows' | 'groups'>('picklists')

  return (
    <CRMLayout title="CRM Settings" subtitle="Configure picklists, custom fields, and workflow automation">
      <div className="p-6 max-w-4xl mx-auto">
        {/* Tabs */}
        <div className="flex gap-2 mb-6">
          <button
            onClick={() => setTab('picklists')}
            className={`px-5 py-2 rounded-lg text-sm font-medium transition-colors ${
              tab === 'picklists'
                ? 'bg-cyan-500/20 border border-cyan-500/40 text-cyan-300'
                : 'bg-navy-800/60 border border-navy-700/50 text-gray-400 hover:text-white'
            }`}
          >
            <Settings className="w-3.5 h-3.5 inline mr-1.5" />
            Picklist Values
          </button>
          <button
            onClick={() => setTab('fields')}
            className={`px-5 py-2 rounded-lg text-sm font-medium transition-colors ${
              tab === 'fields'
                ? 'bg-cyan-500/20 border border-cyan-500/40 text-cyan-300'
                : 'bg-navy-800/60 border border-navy-700/50 text-gray-400 hover:text-white'
            }`}
          >
            <Plus className="w-3.5 h-3.5 inline mr-1.5" />
            Custom Fields
          </button>
          <button
            onClick={() => setTab('workflows')}
            className={`px-5 py-2 rounded-lg text-sm font-medium transition-colors ${
              tab === 'workflows'
                ? 'bg-amber-500/20 border border-amber-500/40 text-amber-300'
                : 'bg-navy-800/60 border border-navy-700/50 text-gray-400 hover:text-white'
            }`}
          >
            <Zap className="w-3.5 h-3.5 inline mr-1.5" />
            Workflows
          </button>
          <button
            onClick={() => setTab('groups')}
            className={`px-5 py-2 rounded-lg text-sm font-medium transition-colors ${
              tab === 'groups'
                ? 'bg-purple-500/20 border border-purple-500/40 text-purple-300'
                : 'bg-navy-800/60 border border-navy-700/50 text-gray-400 hover:text-white'
            }`}
          >
            <Users className="w-3.5 h-3.5 inline mr-1.5" />
            Team Groups
          </button>
        </div>

        {tab === 'picklists' && <PicklistManager />}
        {tab === 'fields' && <CustomFieldsManager />}
        {tab === 'workflows' && <WorkflowManager />}
        {tab === 'groups' && <TeamGroupManager />}
      </div>
    </CRMLayout>
  )
}
