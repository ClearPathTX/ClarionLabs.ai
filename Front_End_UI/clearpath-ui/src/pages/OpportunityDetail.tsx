import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Plus,
  Edit,
  Trash2,
  Phone,
  ChevronRight,
  ChevronDown,
  CheckCircle2,
  Trophy,
  DollarSign,
  Calendar,
  Target,
  Megaphone,
  Users,
  Activity,
  Settings,
  ListChecks,
  FileText,
  UserPlus,
  X,
  MapPin,
  Shield,
  MessageSquare,
  ClipboardList,
} from 'lucide-react'
import { CRMLayout, getCrmBase } from '../components/crm'
import { LeadDetailSalesforce } from './LeadDetailSalesforce'
import { crmApi } from '../services/crmApi'
import type { OpportunityItem, LeadNote, CRMTask, TeamMember, PicklistValue } from '../services/crmApi'
import { usePicklists } from '../hooks/usePicklists'

// ---------------------------------------------------------------------------
// Stage pipeline helpers
// ---------------------------------------------------------------------------

const FALLBACK_STAGES = ['Pending VOB', 'Needs Assessment', 'Approved to Admit', 'Rebook', 'Pending Transport', 'Closed Won', 'Closed']

function buildStageMaps(pipelineValues: PicklistValue[]) {
  if (!pipelineValues.length) return { STAGES: FALLBACK_STAGES }
  return { STAGES: pipelineValues.map(v => v.label) }
}

// ---------------------------------------------------------------------------
// Generic helpers
// ---------------------------------------------------------------------------

function renderMentions(content: string) {
  const parts = content.split(/(@[A-Za-z0-9][A-Za-z0-9_.]*)/g)
  return parts.map((part, i) =>
    part.startsWith('@') ? (
      <span key={i} className="inline-flex items-center px-1 py-0.5 rounded bg-cyan-500/15 text-cyan-300 text-[11px] font-medium border border-cyan-500/20">
        {part}
      </span>
    ) : (
      <span key={i}>{part}</span>
    ),
  )
}

const MiniAvatar = ({ name }: { name: string }) => {
  const initials = name.split(' ').map(w => w[0]).filter(Boolean).slice(0, 2).join('').toUpperCase()
  let hash = 0
  for (let i = 0; i < name.length; i++) hash = name.charCodeAt(i) + ((hash << 5) - hash)
  const hue = Math.abs(hash) % 360
  return (
    <div
      className="w-6 h-6 rounded-full flex items-center justify-center text-[9px] font-bold text-white shrink-0"
      style={{ backgroundColor: `hsl(${hue}, 55%, 45%)` }}
      title={name}
    >
      {initials || '?'}
    </div>
  )
}

const formatAmount = (amount: number | null | undefined) => {
  if (!amount) return null
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(amount)
}

// ---------------------------------------------------------------------------
// Section layout components
// ---------------------------------------------------------------------------

const SECTION_ACCENTS: Record<string, { border: string; icon: string; bg: string }> = {
  cyan:    { border: 'border-l-cyan-500',    icon: 'text-cyan-400',    bg: 'bg-cyan-500/5' },
  emerald: { border: 'border-l-emerald-500', icon: 'text-emerald-400', bg: 'bg-emerald-500/5' },
  amber:   { border: 'border-l-amber-500',   icon: 'text-amber-400',   bg: 'bg-amber-500/5' },
  rose:    { border: 'border-l-rose-500',    icon: 'text-rose-400',    bg: 'bg-rose-500/5' },
  purple:  { border: 'border-l-purple-500',  icon: 'text-purple-400',  bg: 'bg-purple-500/5' },
  slate:   { border: 'border-l-slate-500',   icon: 'text-slate-400',   bg: 'bg-slate-500/5' },
}

const SectionHeader = ({
  icon: Icon, title, collapsed, onToggle, accent = 'cyan',
}: {
  icon: React.ComponentType<any>; title: string; collapsed: boolean; onToggle: () => void; accent?: string
}) => {
  const a = SECTION_ACCENTS[accent] || SECTION_ACCENTS.cyan
  return (
    <button
      onClick={onToggle}
      className={`w-full flex items-center gap-2 px-4 py-2.5 border-b border-navy-700/30 hover:bg-navy-700/40 transition-colors ${collapsed ? 'bg-navy-800/30' : a.bg}`}
    >
      {collapsed ? <ChevronRight className="w-3.5 h-3.5 text-gray-500" /> : <ChevronDown className={`w-3.5 h-3.5 ${a.icon}`} />}
      <Icon className={`w-3.5 h-3.5 ${a.icon}`} />
      <span className="text-xs font-semibold text-white uppercase tracking-wide">{title}</span>
    </button>
  )
}

const Section = ({
  icon, title, defaultOpen = true, accent = 'cyan', children,
}: {
  icon: React.ComponentType<any>; title: string; defaultOpen?: boolean; accent?: string; children: React.ReactNode
}) => {
  const [open, setOpen] = useState(defaultOpen)
  const a = SECTION_ACCENTS[accent] || SECTION_ACCENTS.cyan
  return (
    <div className={`rounded-xl border border-navy-700/50 bg-navy-900/40 backdrop-blur-sm overflow-hidden mb-4 border-l-[3px] ${a.border}`}>
      <SectionHeader icon={icon} title={title} collapsed={!open} onToggle={() => setOpen(!open)} accent={accent} />
      {open && <div className="grid grid-cols-1 md:grid-cols-2">{children}</div>}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Inline-editable Field
// ---------------------------------------------------------------------------

type OppFieldKey = keyof OpportunityItem

const Field = ({
  label, value, editable = true, fieldKey, fieldType = 'text', prefix, suffix, options, onSave, span2 = false,
}: {
  label: string
  value: React.ReactNode
  editable?: boolean
  fieldKey?: OppFieldKey
  fieldType?: 'text' | 'textarea' | 'number' | 'date' | 'boolean' | 'select'
  prefix?: string
  suffix?: string
  options?: { value: string; label: string }[]
  onSave?: (key: OppFieldKey, value: any) => Promise<void>
  span2?: boolean
}) => {
  const canEdit = editable && !!fieldKey && !!onSave
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState<string>(value == null ? '' : String(value))
  const [saving, setSaving] = useState(false)

  const rawValue = (() => {
    if (value == null) return ''
    let s = String(value)
    if (prefix && s.startsWith(prefix)) s = s.slice(prefix.length)
    if (suffix && s.endsWith(suffix)) s = s.slice(0, -suffix.length)
    return s
  })()

  const start = () => { setDraft(rawValue); setEditing(true) }
  const cancel = () => setEditing(false)
  const save = async () => {
    if (!fieldKey || !onSave) return
    setSaving(true)
    try {
      let typed: any = draft
      if (fieldType === 'number') typed = draft === '' ? null : Number(draft)
      if (fieldType === 'boolean') typed = draft === 'true'
      if (fieldType === 'select') typed = draft || null
      await onSave(fieldKey, typed)
      setEditing(false)
    } finally {
      setSaving(false)
    }
  }

  const renderDisplay = () => {
    if (fieldType === 'boolean') {
      const str = String(value).toLowerCase()
      if (str === 'true' || str === 'yes') return <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">Yes</span>
      if (str === 'false' || str === 'no') return <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-500/15 text-slate-400 border border-slate-500/30">No</span>
      return <span className="text-gray-600">—</span>
    }
    if (value == null || value === '') return <span className="text-gray-600">—</span>
    return <span className="text-sm text-white">{value}</span>
  }

  return (
    <div className={`group flex items-start justify-between gap-3 px-4 py-2.5 border-b border-navy-700/30 hover:bg-navy-800/30 transition-colors ${span2 || fieldType === 'textarea' ? 'md:col-span-2' : ''}`}>
      <div className="min-w-0 flex-1">
        <p className="text-[11px] uppercase tracking-wider text-gray-500 mb-0.5">{label}</p>
        {editing ? (
          <div className="flex items-center gap-2 mt-1">
            {fieldType === 'textarea' ? (
              <textarea autoFocus value={draft} onChange={(e) => setDraft(e.target.value)} rows={3}
                className="flex-1 px-2 py-1.5 rounded-md bg-navy-900/70 border border-cyan-500/40 text-white text-sm focus:outline-none resize-none" />
            ) : fieldType === 'boolean' ? (
              <select autoFocus value={draft} onChange={(e) => setDraft(e.target.value)}
                className="flex-1 px-2 py-1 rounded-md bg-navy-900/70 border border-cyan-500/40 text-white text-sm focus:outline-none">
                <option value="">—</option>
                <option value="true">Yes</option>
                <option value="false">No</option>
              </select>
            ) : fieldType === 'select' && options ? (
              <select autoFocus value={draft} onChange={(e) => setDraft(e.target.value)}
                className="flex-1 px-2 py-1 rounded-md bg-navy-900/70 border border-cyan-500/40 text-white text-sm focus:outline-none">
                <option value="">—</option>
                {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
              </select>
            ) : (
              <div className="flex-1 relative">
                {prefix && <span className="absolute left-2 top-1/2 -translate-y-1/2 text-gray-500 text-sm pointer-events-none">{prefix}</span>}
                <input autoFocus
                  type={fieldType === 'number' ? 'number' : fieldType === 'date' ? 'date' : 'text'}
                  value={draft} onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => { if (e.key === 'Enter') save(); if (e.key === 'Escape') cancel() }}
                  className={`w-full py-1 rounded-md bg-navy-900/70 border border-cyan-500/40 text-white text-sm focus:outline-none ${prefix ? 'pl-5 pr-2' : 'px-2'}`} />
                {suffix && <span className="absolute right-2 top-1/2 -translate-y-1/2 text-gray-500 text-sm pointer-events-none">{suffix}</span>}
              </div>
            )}
            <button onClick={save} disabled={saving} className="px-2.5 py-1 rounded-md bg-cyan-500 text-white text-xs font-medium hover:bg-cyan-600 disabled:opacity-40">
              {saving ? '…' : 'Save'}
            </button>
            <button onClick={cancel} className="px-2 py-1 rounded-md text-xs text-gray-400 hover:text-white hover:bg-navy-700/50">Cancel</button>
          </div>
        ) : (
          <div className="truncate">{renderDisplay()}</div>
        )}
      </div>
      {canEdit && !editing && (
        <button onClick={start} className="opacity-0 group-hover:opacity-100 transition-opacity text-gray-400 hover:text-cyan-400 shrink-0 mt-4">
          <Edit className="w-3.5 h-3.5" />
        </button>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Custom Fields
// ---------------------------------------------------------------------------

const CustomFieldsEditor = ({
  fields, onSave,
}: {
  fields: Record<string, unknown> | null
  onSave: (updated: Record<string, unknown>) => Promise<void>
}) => {
  const entries = Object.entries(fields || {})
  const [adding, setAdding] = useState(false)
  const [newKey, setNewKey] = useState('')
  const [newVal, setNewVal] = useState('')
  const [editingKey, setEditingKey] = useState<string | null>(null)
  const [editMode, setEditMode] = useState<'value' | 'name'>('value')
  const [editDraft, setEditDraft] = useState('')
  const [saving, setSaving] = useState(false)

  const handleAdd = async () => {
    const key = newKey.trim()
    if (!key) return
    setSaving(true)
    try { await onSave({ [key]: newVal.trim() || '' }); setNewKey(''); setNewVal(''); setAdding(false) }
    catch (e) { console.error(e) }
    finally { setSaving(false) }
  }

  const handleEditValueSave = async (key: string) => {
    setSaving(true)
    try { await onSave({ [key]: editDraft }); setEditingKey(null) }
    catch (e) { console.error(e) }
    finally { setSaving(false) }
  }

  const handleRenameSave = async (oldKey: string) => {
    const newName = editDraft.trim()
    if (!newName || newName === oldKey) { setEditingKey(null); return }
    setSaving(true)
    try {
      const oldVal = (fields || {})[oldKey]
      await onSave({ [oldKey]: null, [newName]: oldVal ?? '' })
      setEditingKey(null)
    } catch (e) { console.error(e) }
    finally { setSaving(false) }
  }

  const handleDelete = async (key: string) => {
    setSaving(true)
    try { await onSave({ [key]: null }) }
    catch (e) { console.error(e) }
    finally { setSaving(false) }
  }

  return (
    <div>
      {entries.length === 0 && !adding && (
        <div className="px-4 py-6 text-center">
          <p className="text-sm text-gray-400 mb-3">No custom fields yet</p>
          <button onClick={() => setAdding(true)} className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-cyan-500/10 border border-cyan-500/30 text-cyan-300 hover:bg-cyan-500/20 text-sm font-medium transition-colors">
            <Plus className="w-4 h-4" /> Add Field
          </button>
        </div>
      )}
      {entries.map(([key, val]) => (
        <div key={key} className="group flex items-start justify-between gap-3 px-4 py-2.5 border-b border-navy-700/30 hover:bg-navy-800/30 transition-colors">
          <div className="min-w-0 flex-1">
            {editingKey === key && editMode === 'name' ? (
              <div className="flex items-center gap-2 mb-1">
                <input autoFocus value={editDraft} onChange={(e) => setEditDraft(e.target.value)}
                  onKeyDown={(e) => { if (e.key === 'Enter') handleRenameSave(key); if (e.key === 'Escape') setEditingKey(null) }}
                  className="flex-1 px-2 py-0.5 rounded bg-navy-900/70 border border-cyan-500/50 text-cyan-200 text-xs font-medium focus:outline-none" />
                <button onClick={() => handleRenameSave(key)} disabled={saving} className="px-2 py-0.5 rounded bg-cyan-500 text-white text-[10px] font-medium hover:bg-cyan-600 disabled:opacity-40">
                  {saving ? '…' : 'Rename'}
                </button>
                <button onClick={() => setEditingKey(null)} className="text-[10px] text-gray-400 hover:text-white">Cancel</button>
              </div>
            ) : (
              <p onClick={() => { setEditingKey(key); setEditMode('name'); setEditDraft(key) }}
                className="text-[11px] uppercase tracking-wider text-gray-500 mb-0.5 cursor-pointer hover:text-cyan-400 transition-colors" title="Click to rename">
                {key}
              </p>
            )}
            {editingKey === key && editMode === 'value' ? (
              <div className="flex items-center gap-2 mt-1">
                <input autoFocus value={editDraft} onChange={(e) => setEditDraft(e.target.value)}
                  onKeyDown={(e) => { if (e.key === 'Enter') handleEditValueSave(key); if (e.key === 'Escape') setEditingKey(null) }}
                  className="flex-1 px-2 py-1 rounded bg-navy-900/70 border border-cyan-500/40 text-white text-sm focus:outline-none" />
                <button onClick={() => handleEditValueSave(key)} disabled={saving} className="px-2 py-1 rounded bg-cyan-500 text-white text-xs font-medium hover:bg-cyan-600 disabled:opacity-40">
                  {saving ? '…' : 'Save'}
                </button>
                <button onClick={() => setEditingKey(null)} className="px-2 py-1 rounded text-xs text-gray-400 hover:text-white">Cancel</button>
              </div>
            ) : (editingKey !== key || editMode !== 'name') && (
              <p onClick={() => { setEditingKey(key); setEditMode('value'); setEditDraft(val != null ? String(val) : '') }}
                className="text-sm text-white truncate cursor-pointer hover:text-cyan-300 transition-colors" title="Click to edit">
                {val != null && val !== '' ? String(val) : <span className="text-gray-600 italic">Click to set value</span>}
              </p>
            )}
          </div>
          {editingKey !== key && (
            <button onClick={() => handleDelete(key)} disabled={saving}
              className="opacity-0 group-hover:opacity-100 transition-opacity text-gray-400 hover:text-rose-400 disabled:opacity-40 shrink-0 mt-4" title="Delete field">
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      ))}
      {adding ? (
        <div className="px-4 py-3 border-b border-navy-700/30 bg-navy-800/30">
          <div className="grid grid-cols-2 gap-2 mb-2">
            <div>
              <label className="text-[10px] uppercase tracking-wider text-gray-500">Field Name</label>
              <input autoFocus value={newKey} onChange={(e) => setNewKey(e.target.value)} placeholder="e.g. Contract Type"
                className="mt-0.5 w-full px-2 py-1 rounded bg-navy-900/70 border border-cyan-500/40 text-white text-sm focus:outline-none" />
            </div>
            <div>
              <label className="text-[10px] uppercase tracking-wider text-gray-500">Value</label>
              <input value={newVal} onChange={(e) => setNewVal(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter') handleAdd(); if (e.key === 'Escape') { setAdding(false); setNewKey(''); setNewVal('') } }}
                placeholder="Value" className="mt-0.5 w-full px-2 py-1 rounded bg-navy-900/70 border border-cyan-500/40 text-white text-sm focus:outline-none" />
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button onClick={() => { setAdding(false); setNewKey(''); setNewVal('') }} className="px-3 py-1 rounded text-xs text-gray-400 hover:text-white">Cancel</button>
            <button onClick={handleAdd} disabled={saving || !newKey.trim()}
              className="px-3 py-1 rounded bg-cyan-500 text-white text-xs font-medium hover:bg-cyan-600 disabled:opacity-40 flex items-center gap-1">
              {saving ? '…' : <><Plus className="w-3 h-3" /> Add</>}
            </button>
          </div>
        </div>
      ) : entries.length > 0 && (
        <div className="px-4 py-2.5">
          <button onClick={() => setAdding(true)}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-dashed border-gray-600 text-xs text-gray-400 hover:text-cyan-300 hover:border-cyan-500/40 transition-colors">
            <Plus className="w-3.5 h-3.5" /> Add Another Field
          </button>
        </div>
      )}
    </div>
  )
}

const CustomFieldsSection = ({
  fields, onSave,
}: {
  fields: Record<string, unknown> | null
  onSave: (patch: Record<string, unknown>) => Promise<void>
}) => {
  const [open, setOpen] = useState(true)
  return (
    <div className="rounded-xl border border-navy-700/50 bg-navy-900/40 backdrop-blur-sm overflow-hidden mb-4">
      <SectionHeader icon={Settings} title="Custom Fields" collapsed={!open} onToggle={() => setOpen(!open)} />
      {open && <CustomFieldsEditor fields={fields} onSave={onSave} />}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Stage pipeline chevron bar
// ---------------------------------------------------------------------------

const StagePipeline = ({ currentStage, stages, onStageClick }: {
  currentStage: string; stages: string[]; onStageClick?: (stage: string) => void
}) => {
  const currentIdx = stages.indexOf(currentStage)
  return (
    <div className="flex items-center gap-0 w-full overflow-x-auto">
      {stages.map((stage, i) => {
        const isDone = currentIdx >= 0 && i < currentIdx
        const isCurrent = i === currentIdx
        const isLast = i === stages.length - 1
        return (
          <div key={stage} className="relative flex-1 min-w-[90px]">
            <div
              onClick={() => onStageClick?.(stage)}
              className={`relative px-3 py-2 text-xs font-medium text-center whitespace-nowrap cursor-pointer transition-all hover:brightness-125 ${
                isCurrent
                  ? 'bg-gradient-to-r from-cyan-500 to-blue-600 text-white shadow-lg shadow-cyan-500/20'
                  : isDone
                  ? 'bg-emerald-600/30 text-emerald-200 border border-emerald-500/30'
                  : 'bg-navy-800/60 text-gray-400 border border-navy-700/50 hover:text-white hover:border-cyan-500/40'
              } ${i === 0 ? 'rounded-l-lg' : ''} ${isLast ? 'rounded-r-lg' : ''}`}
              style={
                !isLast
                  ? { clipPath: i === 0 ? 'polygon(0 0, calc(100% - 12px) 0, 100% 50%, calc(100% - 12px) 100%, 0 100%)' : 'polygon(0 0, calc(100% - 12px) 0, 100% 50%, calc(100% - 12px) 100%, 0 100%, 12px 50%)', marginRight: '-8px' }
                  : i !== 0 ? { clipPath: 'polygon(0 0, 100% 0, 100% 100%, 0 100%, 12px 50%)' } : undefined
              }
            >
              {isDone && <CheckCircle2 className="inline w-3 h-3 mr-1" />}
              {stage}
            </div>
          </div>
        )
      })}
    </div>
  )
}

// ---------------------------------------------------------------------------
// New Task Modal
// ---------------------------------------------------------------------------

const NewTaskModal = ({
  onClose, onCreate,
}: {
  onClose: () => void
  onCreate: (data: { task_text: string; priority?: 'low' | 'medium' | 'high'; due_date?: string }) => Promise<void>
}) => {
  const [text, setText] = useState('')
  const [priority, setPriority] = useState<'low' | 'medium' | 'high' | ''>('')
  const [dueDate, setDueDate] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async () => {
    if (!text.trim()) { setError('Task description is required'); return }
    setSaving(true); setError(null)
    try {
      await onCreate({ task_text: text.trim(), priority: priority || undefined, due_date: dueDate || undefined })
    } catch (e: any) {
      setError(e?.message || 'Failed to create task')
      setSaving(false)
    }
  }

  return (
    <div onClick={() => !saving && onClose()} className="fixed inset-0 z-[100] flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
      <div onClick={(e) => e.stopPropagation()} className="w-full max-w-md rounded-2xl border-2 border-cyan-500/30 bg-navy-800/50 shadow-2xl shadow-cyan-500/20">
        <div className="px-5 py-4 border-b border-navy-700/50 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-cyan-500/20 border border-cyan-500/30 flex items-center justify-center">
              <ListChecks className="w-4 h-4 text-cyan-400" />
            </div>
            <h3 className="text-sm font-bold text-white">New Task</h3>
          </div>
          <button onClick={onClose} className="text-gray-400 hover:text-white"><X className="w-5 h-5" /></button>
        </div>
        <div className="p-5 space-y-4">
          <div>
            <label className="text-[11px] uppercase tracking-wider text-gray-400">Task <span className="text-rose-400">*</span></label>
            <input autoFocus value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && submit()}
              placeholder="e.g. Follow up on VOB"
              className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-cyan-500/40 focus:ring-2 focus:ring-cyan-500/50 transition-all" />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-[11px] uppercase tracking-wider text-gray-400">Priority</label>
              <select value={priority} onChange={(e) => setPriority(e.target.value as any)}
                className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm focus:outline-none focus:border-cyan-500/40">
                <option value="">—</option>
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
              </select>
            </div>
            <div>
              <label className="text-[11px] uppercase tracking-wider text-gray-400">Due Date</label>
              <input type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)}
                className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm focus:outline-none focus:border-cyan-500/40" />
            </div>
          </div>
          {error && <div className="px-3 py-2 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs">{error}</div>}
        </div>
        <div className="px-5 py-4 border-t border-navy-700/50 flex items-center justify-end gap-2">
          <button onClick={onClose} disabled={saving} className="px-4 py-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-navy-700/50 text-sm disabled:opacity-40">Cancel</button>
          <button onClick={submit} disabled={saving} className="px-4 py-1.5 rounded-lg bg-cyan-500 text-white text-sm font-medium hover:bg-cyan-600 transition-colors disabled:opacity-40 flex items-center gap-1.5">
            {saving ? 'Creating…' : <><Plus className="w-4 h-4" /> Create Task</>}
          </button>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Main Component
// ---------------------------------------------------------------------------

export const OpportunityDetail = () => {
  const navigate = useNavigate()
  const { id } = useParams<{ id: string }>()
  const crmBase = getCrmBase()
  const { getOptions } = usePicklists()

  const { STAGES } = useMemo(() => buildStageMaps(getOptions('pipeline_stage')), [getOptions])

  const [opp, setOpp] = useState<OpportunityItem | null>(null)
  const [notes, setNotes] = useState<LeadNote[]>([])
  const [tasks, setTasks] = useState<CRMTask[]>([])
  const [loading, setLoading] = useState(true)
  const [teamMembers, setTeamMembers] = useState<TeamMember[]>([])
  const [deleting, setDeleting] = useState(false)
  const [newNote, setNewNote] = useState('')
  const [posting, setPosting] = useState(false)
  const [showNewTask, setShowNewTask] = useState(false)

  const oppId = id || ''

  useEffect(() => {
    if (!oppId) return
    let cancelled = false
    ;(async () => {
      setLoading(true)
      try {
        const [o, team] = await Promise.all([
          crmApi.getOpportunity(oppId),
          crmApi.getTeamMembers().catch(() => [] as TeamMember[]),
        ])
        if (cancelled) return
        setOpp(o)
        setTeamMembers(team)
        // Load notes + tasks if linked to a lead
        if (o.lead_id) {
          const [n, t] = await Promise.all([
            crmApi.getLeadNotes(o.lead_id, { pageSize: 50 }).catch(() => ({ notes: [] })),
            crmApi.getLeadTasks(o.lead_id, { pageSize: 50, includeDone: true }).catch(() => ({ tasks: [] })),
          ])
          if (!cancelled) {
            setNotes((n as any).notes || [])
            setTasks((t as any).tasks || [])
          }
        }
      } catch (e) {
        console.error(e)
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => { cancelled = true }
  }, [oppId])

  const opportunityName = useMemo(() => {
    if (!opp) return ''
    return opp.name || opp.contact_name || `Opportunity ${opp.id.slice(0, 8)}`
  }, [opp])

  const currentStage = opp?.stage_name || STAGES[0] || 'Pending VOB'

  const resolveUserName = (userId: number | null | undefined): string => {
    if (!userId) return '—'
    const member = teamMembers.find((m) => m.user_id === userId)
    if (!member) return `User #${userId}`
    return [member.first_name, member.last_name].filter(Boolean).join(' ') || member.email
  }

  const ownerName = resolveUserName(opp?.owner_user_id)

  // --- Lead-backed opportunity helpers ---
  const isLead = opp?.source_crm === 'lead'
  const leadData = (opp as any)?.lead_data as Record<string, any> | undefined

  const handleFieldSave = async (key: OppFieldKey, value: any) => {
    if (!oppId || !opp) return
    // For lead-backed records, route edits to the lead update API
    if (isLead && opp.lead_id) {
      const prev = opp
      setOpp({ ...opp, [key]: value })
      try {
        await crmApi.updateLeadStatus(opp.lead_id, { [key]: value } as any)
      } catch (e) {
        console.error('Save failed', e)
        setOpp(prev)
        alert('Failed to save. Change rolled back.')
        throw e
      }
      return
    }
    const prev = opp
    setOpp({ ...opp, [key]: value })
    try {
      const updated = await crmApi.updateOpportunity(oppId, { [key]: value } as any)
      setOpp(updated)
    } catch (e) {
      console.error('Save failed', e)
      setOpp(prev)
      alert('Failed to save. Change rolled back.')
      throw e
    }
  }

  const handleLeadFieldSave = async (fieldKey: string, value: any) => {
    if (!opp?.lead_id || !leadData) return
    const prevOpp = opp
    // Optimistic update of lead_data
    const updatedLeadData = { ...leadData, [fieldKey]: value }
    setOpp({ ...opp, lead_data: updatedLeadData } as any)
    try {
      await crmApi.updateLeadStatus(opp.lead_id, { [fieldKey]: value } as any)
    } catch (e) {
      console.error('Lead field save failed', e)
      setOpp(prevOpp)
      alert('Failed to save. Change rolled back.')
      throw e
    }
  }

  const handleStageClick = async (stage: string) => {
    if (!opp || stage === currentStage) return
    if (isLead && opp.lead_id) {
      const prev = opp
      setOpp({ ...opp, stage_name: stage })
      try {
        await crmApi.updateLeadStatus(opp.lead_id, { status: stage } as any)
      } catch (e) {
        setOpp(prev)
        throw e
      }
      return
    }
    await handleFieldSave('stage_name', stage)
  }

  const handleCustomFieldsSave = async (patch: Record<string, unknown>) => {
    if (!oppId || !opp) return
    const prev = opp
    const merged = { ...(opp.custom_fields || {}), ...patch }
    const cleaned = Object.fromEntries(Object.entries(merged).filter(([, v]) => v != null))
    setOpp({ ...opp, custom_fields: cleaned })
    try {
      const updated = await crmApi.updateOpportunity(oppId, { custom_fields: patch } as any)
      setOpp(updated)
    } catch (e) {
      console.error('Custom fields save failed', e)
      setOpp(prev)
      alert('Failed to save custom field. Change rolled back.')
      throw e
    }
  }

  const handleDelete = async () => {
    if (!oppId || !opp) return
    if (!confirm(`Delete "${opportunityName}"? This can be restored.`)) return
    setDeleting(true)
    try {
      await crmApi.deleteOpportunity(oppId)
      navigate(`${crmBase}/opportunities`)
    } catch (e) {
      console.error(e)
      alert('Failed to delete.')
      setDeleting(false)
    }
  }

  const postNote = async () => {
    if (!newNote.trim() || !opp?.lead_id) return
    setPosting(true)
    try {
      const note = await crmApi.createLeadNote(opp.lead_id, { content: newNote.trim(), note_type: 'comment' })
      setNotes([note, ...notes])
      setNewNote('')
    } catch (e) {
      console.error(e)
    } finally {
      setPosting(false)
    }
  }

  const handleCreateTask = async (data: { task_text: string; priority?: 'low' | 'medium' | 'high'; due_date?: string }) => {
    if (!opp?.lead_id) return
    const task = await crmApi.createLeadTask(opp.lead_id, { task_text: data.task_text, priority: data.priority, due_date: data.due_date, bucket: 'today' })
    setTasks([task, ...tasks])
    setShowNewTask(false)
  }

  const handleToggleTask = async (task: CRMTask) => {
    if (!opp?.lead_id) return
    const newStatus = task.status === 'done' ? 'active' : 'done'
    const updated = await crmApi.updateLeadTask(opp.lead_id, task.id, { status: newStatus })
    setTasks(tasks.map((t) => (t.id === task.id ? updated : t)))
  }

  const handleDeleteNote = async (noteId: string) => {
    if (!opp?.lead_id) return
    try {
      await crmApi.deleteLeadNote(opp.lead_id, noteId)
      setNotes(notes.filter((n) => n.id !== noteId))
    } catch { /* ignore */ }
  }

  const stageOptions = STAGES.map((s) => ({ value: s, label: s }))
  const leadSourceOptions = [
    { value: 'Google Ads', label: 'Google Ads' },
    { value: 'Meta Ads', label: 'Meta Ads' },
    { value: 'Referral', label: 'Referral' },
    { value: 'Inbound Call', label: 'Inbound Call' },
    { value: 'Website', label: 'Website' },
    { value: 'Manual Entry', label: 'Manual Entry' },
    { value: 'Salesforce', label: 'Salesforce' },
    { value: 'Other', label: 'Other' },
  ]

  // -------------------------------------------------------------------------
  // Render
  // -------------------------------------------------------------------------

  if (loading) {
    return (
      <CRMLayout loading loadingMessage="Loading opportunity..."
        breadcrumbs={[
          { label: 'Sales Hub', path: crmBase },
          { label: 'Opportunities', path: `${crmBase}/opportunities` },
          { label: `Opportunity` },
        ]}
      >
        <></>
      </CRMLayout>
    )
  }

  if (!opp) {
    return (
      <CRMLayout breadcrumbs={[
        { label: 'Sales Hub', path: crmBase },
        { label: 'Opportunities', path: `${crmBase}/opportunities` },
        { label: 'Not Found' },
      ]}>
        <div className="flex flex-col items-center justify-center gap-4 py-24">
          <p className="text-white">Opportunity not found.</p>
          <button onClick={() => navigate(`${crmBase}/opportunities`)}
            className="px-4 py-2 rounded-lg bg-cyan-500/10 border border-cyan-500/30 text-cyan-300 hover:bg-cyan-500/20">
            Back to Opportunities
          </button>
        </div>
      </CRMLayout>
    )
  }

  // Lead-backed records: render the full Salesforce-parity detail page
  // which has 80+ editable fields, tabs for notes/tasks/timeline/files, and
  // B.E.N. eligibility integration — everything the old lead detail had.
  if (isLead && opp.lead_id) {
    return <LeadDetailSalesforce leadIdProp={String(opp.lead_id)} />
  }

  const pendingTasks = tasks.filter((t) => t.status !== 'done')
  const doneTasks = tasks.filter((t) => t.status === 'done')
  const amount = formatAmount(opp.amount)

  return (
    <CRMLayout breadcrumbs={[
      { label: 'Sales Hub', path: crmBase },
      { label: 'Opportunities', path: `${crmBase}/opportunities` },
      { label: opportunityName },
    ]}>
      <div className="p-6 max-w-[1400px] mx-auto">

        {/* ================================================================
            TOP HEADER CARD
        ================================================================ */}
        <div className="rounded-xl border border-navy-700/40 bg-navy-800/50 overflow-hidden mb-6">
          {/* Breadcrumb action bar */}
          <div className="px-5 py-3 border-b border-navy-700/30 flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-lg bg-emerald-500/10 flex items-center justify-center">
                <Trophy className="w-4.5 h-4.5 text-emerald-400" />
              </div>
              <div>
                <p className="text-xs text-emerald-300 font-medium uppercase tracking-wider">Opportunity</p>
                <h1 className="text-white font-semibold text-sm truncate max-w-[480px]">{opportunityName}</h1>
              </div>
              {opp.is_won && (
                <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/20 text-emerald-300 border border-emerald-500/40">Won</span>
              )}
              {opp.is_closed && !opp.is_won && (
                <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-gray-500/20 text-gray-400 border border-gray-500/40">Closed</span>
              )}
              {opp.source_crm === 'salesforce' && (
                <span className="px-2 py-0.5 rounded-full text-[10px] font-medium bg-blue-500/10 text-blue-300 border border-blue-500/30">Salesforce</span>
              )}
            </div>

            <div className="flex items-center gap-2">
              {opp.contact_phone && (
                <a href={`tel:${opp.contact_phone}`}
                  className="p-2 rounded-lg hover:bg-navy-700/50 text-gray-400 hover:text-emerald-400 transition-colors" title="Call">
                  <Phone className="w-4 h-4" />
                </a>
              )}
              <button
                onClick={handleDelete} disabled={deleting}
                className="p-2 rounded-lg hover:bg-navy-700/50 text-gray-400 hover:text-rose-400 transition-colors disabled:opacity-40" title="Delete">
                <Trash2 className="w-4 h-4" />
              </button>
            </div>
          </div>

          {/* Key metrics strip */}
          <div className="px-5 py-3 border-b border-navy-700/30 flex items-center gap-6 flex-wrap">
            {amount && (
              <div className="flex items-center gap-1.5">
                <DollarSign className="w-3.5 h-3.5 text-emerald-400" />
                <span className="text-emerald-400 font-semibold text-sm">{amount}</span>
              </div>
            )}
            {opp.probability != null && (
              <div className="flex items-center gap-1.5">
                <Target className="w-3.5 h-3.5 text-cyan-400" />
                <span className="text-cyan-400 text-sm font-medium">{opp.probability}%</span>
              </div>
            )}
            {opp.close_date && (
              <div className="flex items-center gap-1.5">
                <Calendar className="w-3.5 h-3.5 text-gray-400" />
                <span className="text-gray-300 text-sm">{new Date(opp.close_date).toLocaleDateString()}</span>
              </div>
            )}
            {ownerName !== '—' && (
              <div className="flex items-center gap-1.5">
                <MiniAvatar name={ownerName} />
                <span className="text-gray-300 text-sm">{ownerName}</span>
              </div>
            )}
          </div>

          {/* Stage pipeline */}
          <div className="px-5 py-3">
            <StagePipeline currentStage={currentStage} stages={STAGES} onStageClick={handleStageClick} />
          </div>
        </div>

        {/* ================================================================
            TWO-COLUMN BODY
        ================================================================ */}
        <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">

          {/* LEFT: Main detail sections */}
          <div className="xl:col-span-2 space-y-0">

            {/* Opportunity Details */}
            <Section icon={Trophy} title="Opportunity Details" accent="emerald">
              <Field label="Name" value={opp.name} fieldKey="name" onSave={handleFieldSave} />
              <Field label="Stage" value={currentStage} fieldKey="stage_name" fieldType="select" options={stageOptions} onSave={handleFieldSave} />
              <Field label="Amount" value={opp.amount != null ? String(opp.amount) : null} fieldKey="amount" fieldType="number" prefix="$" onSave={handleFieldSave} />
              <Field label="Probability" value={opp.probability != null ? String(opp.probability) : null} fieldKey="probability" fieldType="number" suffix="%" onSave={handleFieldSave} />
              <Field label="Expected Revenue" value={opp.expected_revenue != null ? String(opp.expected_revenue) : null} fieldKey="expected_revenue" fieldType="number" prefix="$" onSave={handleFieldSave} />
              <Field label="Close Date" value={opp.close_date ? new Date(opp.close_date).toLocaleDateString() : null} fieldKey="close_date" fieldType="date" onSave={handleFieldSave} />
              <Field label="Is Won" value={opp.is_won ? 'Yes' : 'No'} fieldKey="is_won" fieldType="boolean" onSave={handleFieldSave} />
              <Field label="Is Closed" value={opp.is_closed ? 'Yes' : 'No'} fieldKey="is_closed" fieldType="boolean" onSave={handleFieldSave} />
              <Field label="Opportunity Type" value={opp.opportunity_type} fieldKey="opportunity_type" onSave={handleFieldSave} />
              <Field label="Lead Source" value={opp.lead_source} fieldKey="lead_source" fieldType="select" options={leadSourceOptions} onSave={handleFieldSave} />
              <Field label="Next Step" value={opp.next_step} fieldKey="next_step" onSave={handleFieldSave} span2 />
              <Field label="Description" value={opp.description} fieldKey="description" fieldType="textarea" onSave={handleFieldSave} span2 />
            </Section>

            {/* Contact Information */}
            <Section icon={Users} title="Contact Information" accent="cyan">
              <Field label="Contact Name" value={opp.contact_name} fieldKey="contact_name" onSave={handleFieldSave} />
              <Field label="Facility / Account" value={opp.facility_name} fieldKey="facility_name" onSave={handleFieldSave} />
              <Field label="Phone" value={opp.contact_phone} fieldKey="contact_phone" onSave={handleFieldSave} />
              <Field label="Email" value={opp.contact_email} fieldKey="contact_email" onSave={handleFieldSave} />
            </Section>

            {/* ---- Lead-specific sections (only for lead-backed records) ---- */}
            {isLead && leadData && (
              <>
                {/* Lead Info */}
                <Section icon={ClipboardList} title="Lead Information" accent="emerald">
                  <Field label="Lead Status" value={leadData.status}
                    editable fieldKey={'status' as any} fieldType="select"
                    options={[
                      { value: 'new', label: 'New' }, { value: 'open', label: 'Open' },
                      { value: 'contacted', label: 'Contacted' }, { value: 'qualified', label: 'Qualified' },
                      { value: 'vob', label: 'VOB' }, { value: 'admitted', label: 'Admitted' },
                      { value: 'lost', label: 'Lost' },
                    ]}
                    onSave={(_, v) => handleLeadFieldSave('status', v)} />
                  <Field label="Disposition" value={leadData.disposition}
                    editable fieldKey={'disposition' as any} fieldType="select"
                    options={[
                      { value: '', label: '--None--' },
                      { value: 'no_answer', label: 'No Answer' }, { value: 'left_voicemail', label: 'Left Voicemail' },
                      { value: 'callback_scheduled', label: 'Callback Scheduled' }, { value: 'not_interested', label: 'Not Interested' },
                      { value: 'wrong_number', label: 'Wrong Number' }, { value: 'qualified', label: 'Qualified' },
                      { value: 'appointment_set', label: 'Appointment Set' }, { value: 'admitted', label: 'Admitted' },
                    ]}
                    onSave={(_, v) => handleLeadFieldSave('disposition', v)} />
                  <Field label="Facility" value={leadData.facility_name}
                    editable fieldKey={'facility_name' as any}
                    onSave={(_, v) => handleLeadFieldSave('facility_name', v)} />
                  <Field label="VOB Verified" value={leadData.vob_verified ? 'Yes' : 'No'}
                    editable fieldKey={'vob_verified' as any} fieldType="boolean"
                    onSave={(_, v) => handleLeadFieldSave('vob_verified', v)} />
                  <Field label="VOB Status" value={leadData.vob_status}
                    editable fieldKey={'vob_status' as any}
                    onSave={(_, v) => handleLeadFieldSave('vob_status', v)} />
                  <Field label="Admitted" value={leadData.admitted ? 'Yes' : 'No'}
                    editable fieldKey={'admitted' as any} fieldType="boolean"
                    onSave={(_, v) => handleLeadFieldSave('admitted', v)} />
                  <Field label="Rate" value={leadData.rate != null ? String(leadData.rate) : null}
                    editable fieldKey={'rate' as any} fieldType="number" prefix="$"
                    onSave={(_, v) => handleLeadFieldSave('rate', v)} />
                  <Field label="Lead Score" value={leadData.lead_score != null ? String(leadData.lead_score) : '0'} editable={false} />
                  <Field label="Status Flag" value={
                    leadData.lead_status_flag && leadData.lead_status_flag !== 'none' ? (
                      <span className={`inline-block w-3 h-3 rounded-full ${
                        leadData.lead_status_flag === 'red' ? 'bg-red-500' :
                        leadData.lead_status_flag === 'yellow' ? 'bg-yellow-500' :
                        leadData.lead_status_flag === 'green' ? 'bg-green-500' : ''
                      }`} />
                    ) : 'None'
                  } editable={false} />
                  <Field label="Assigned To" value={resolveUserName(leadData.assigned_to_user_id)} editable={false} />
                  <Field label="Closer" value={resolveUserName(leadData.closer_user_id)} editable={false} />
                  <Field label="Next Follow-up" value={leadData.next_follow_up_at ? new Date(leadData.next_follow_up_at).toLocaleString() : null}
                    editable fieldKey={'next_follow_up_at' as any} fieldType="date"
                    onSave={(_, v) => handleLeadFieldSave('next_follow_up_at', v)} />
                  <Field label="Follow-up Notes" value={leadData.follow_up_notes}
                    editable fieldKey={'follow_up_notes' as any} fieldType="textarea"
                    onSave={(_, v) => handleLeadFieldSave('follow_up_notes', v)} />
                  <Field label="Last Activity" value={leadData.last_activity_at ? new Date(leadData.last_activity_at).toLocaleString() : null} editable={false} />
                </Section>

                {/* Patient Address */}
                <Section icon={MapPin} title="Patient Address" accent="cyan">
                  <Field label="Street Address" value={leadData.contact_address}
                    editable fieldKey={'contact_address' as any}
                    onSave={(_, v) => handleLeadFieldSave('contact_address', v)} span2 />
                  <Field label="City" value={leadData.contact_city}
                    editable fieldKey={'contact_city' as any}
                    onSave={(_, v) => handleLeadFieldSave('contact_city', v)} />
                  <Field label="State" value={leadData.contact_state}
                    editable fieldKey={'contact_state' as any}
                    onSave={(_, v) => handleLeadFieldSave('contact_state', v)} />
                  <Field label="ZIP Code" value={leadData.contact_zip}
                    editable fieldKey={'contact_zip' as any}
                    onSave={(_, v) => handleLeadFieldSave('contact_zip', v)} />
                </Section>

                {/* Call / Chat Info */}
                <Section icon={MessageSquare} title="Call & Chat" defaultOpen={false} accent="amber">
                  <Field label="Call Note" value={leadData.call_note}
                    editable fieldKey={'call_note' as any} fieldType="textarea"
                    onSave={(_, v) => handleLeadFieldSave('call_note', v)} />
                  <Field label="Chat ID" value={leadData.chat_id}
                    editable fieldKey={'chat_id' as any}
                    onSave={(_, v) => handleLeadFieldSave('chat_id', v)} />
                </Section>

                {/* VOB / Insurance (B.E.N.) */}
                {(leadData.ben_payer_name || leadData.ben_coverage_status || leadData.vob_verified) && (
                  <Section icon={Shield} title="VOB / Insurance" defaultOpen={false} accent="rose">
                    <Field label="Payer" value={leadData.ben_payer_name} editable={false} />
                    <Field label="Plan" value={leadData.ben_plan_name} editable={false} />
                    <Field label="Coverage Status" value={leadData.ben_coverage_status} editable={false} />
                    <Field label="Active" value={leadData.ben_is_active != null ? (leadData.ben_is_active ? 'Yes' : 'No') : null} editable={false} />
                    <Field label="Deductible Remaining" value={leadData.ben_deductible_remaining != null ? `$${leadData.ben_deductible_remaining.toFixed(2)}` : null} editable={false} />
                    <Field label="OOP Remaining" value={leadData.ben_oop_remaining != null ? `$${leadData.ben_oop_remaining.toFixed(2)}` : null} editable={false} />
                    <Field label="Copay" value={leadData.ben_copay_amount != null ? `$${leadData.ben_copay_amount.toFixed(2)}` : null} editable={false} />
                    <Field label="Prior Auth Required" value={leadData.ben_prior_auth_required != null ? (leadData.ben_prior_auth_required ? 'Yes' : 'No') : null} editable={false} />
                  </Section>
                )}
              </>
            )}

            {/* Marketing Attribution */}
            <Section icon={Megaphone} title="Marketing Attribution" defaultOpen={false} accent="purple">
              <Field label="UTM Source" value={opp.utm_source} fieldKey="utm_source" onSave={handleFieldSave} />
              <Field label="UTM Medium" value={opp.utm_medium} fieldKey="utm_medium" onSave={handleFieldSave} />
              <Field label="UTM Campaign" value={opp.utm_campaign} fieldKey="utm_campaign" onSave={handleFieldSave} />
              <Field label="GCLID" value={opp.gclid} fieldKey="gclid" onSave={handleFieldSave} />
            </Section>

            {/* Custom Fields */}
            <CustomFieldsSection fields={opp.custom_fields} onSave={handleCustomFieldsSave} />

            {/* Tasks (only if linked to a lead) */}
            {opp.lead_id && (
              <div className="rounded-xl border border-navy-700/50 bg-navy-900/40 backdrop-blur-sm overflow-hidden mb-4 border-l-[3px] border-l-cyan-500">
                <div className="flex items-center justify-between px-4 py-2.5 border-b border-navy-700/30 bg-cyan-500/5">
                  <div className="flex items-center gap-2">
                    <ListChecks className="w-3.5 h-3.5 text-cyan-400" />
                    <span className="text-xs font-semibold text-white uppercase tracking-wide">Tasks</span>
                    {pendingTasks.length > 0 && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-cyan-500/20 text-cyan-300 font-medium">{pendingTasks.length} pending</span>
                    )}
                  </div>
                  <button onClick={() => setShowNewTask(true)} className="text-cyan-400 hover:text-cyan-300 transition-colors" title="New Task">
                    <Plus className="w-4 h-4" />
                  </button>
                </div>
                <div className="p-3 space-y-1.5">
                  {tasks.length === 0 && (
                    <p className="text-xs text-gray-500 py-2 text-center">No tasks yet</p>
                  )}
                  {pendingTasks.map((task) => (
                    <div key={task.id} className="flex items-center gap-2 px-3 py-2 rounded-md bg-navy-800/40 border border-navy-700/40 group">
                      <button onClick={() => handleToggleTask(task)} className="text-gray-500 hover:text-emerald-400 shrink-0 transition-colors">
                        <CheckCircle2 className="w-4 h-4" />
                      </button>
                      <span className="text-xs text-white flex-1 truncate">{task.task_text}</span>
                      {task.priority === 'high' && <span className="text-[9px] px-1.5 py-0.5 rounded-full bg-rose-500/20 text-rose-300">High</span>}
                      {task.due_date && <span className="text-[10px] text-gray-500">{new Date(task.due_date).toLocaleDateString()}</span>}
                    </div>
                  ))}
                  {doneTasks.length > 0 && (
                    <p className="text-[10px] text-gray-600 px-3 pt-1">{doneTasks.length} completed</p>
                  )}
                </div>
              </div>
            )}

            {/* Notes feed (only if linked to a lead) */}
            {opp.lead_id && (
              <div className="rounded-xl border border-navy-700/50 bg-navy-900/40 backdrop-blur-sm overflow-hidden mb-4 border-l-[3px] border-l-amber-500">
                <div className="px-4 py-2.5 border-b border-navy-700/30 bg-amber-500/5 flex items-center gap-2">
                  <FileText className="w-3.5 h-3.5 text-amber-400" />
                  <span className="text-xs font-semibold text-white uppercase tracking-wide">Activity &amp; Notes</span>
                  <span className="text-[10px] text-gray-500">({notes.length})</span>
                </div>

                {/* Compose */}
                <div className="px-4 pt-3 pb-2 border-b border-navy-700/30">
                  <textarea
                    value={newNote}
                    onChange={(e) => setNewNote(e.target.value)}
                    rows={2}
                    placeholder="Add a note… @mention a teammate"
                    className="w-full px-3 py-2 rounded-lg bg-navy-800/60 border border-navy-700/40 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-cyan-500/40 focus:ring-1 focus:ring-cyan-500/30 transition-all resize-none"
                  />
                  <div className="flex justify-end mt-1.5">
                    <button
                      onClick={postNote}
                      disabled={posting || !newNote.trim()}
                      className="px-3 py-1.5 rounded-lg bg-cyan-500 text-white text-xs font-medium hover:bg-cyan-600 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                    >
                      {posting ? 'Posting…' : 'Post Note'}
                    </button>
                  </div>
                </div>

                {/* Note list */}
                <div className="p-3 space-y-2 max-h-[400px] overflow-y-auto">
                  {notes.length === 0 && (
                    <p className="text-xs text-gray-500 py-4 text-center">No notes yet</p>
                  )}
                  {notes.map((note) => (
                    <div key={note.id} className="group px-3 py-2 rounded-md bg-navy-800/40 border border-navy-700/40 text-xs">
                      <div className="flex items-center justify-between mb-1">
                        <span className="text-[10px] font-medium text-gray-400">{note.user_name || 'System'}</span>
                        <div className="flex items-center gap-2">
                          <span className="text-[10px] text-gray-600">{new Date(note.created_at).toLocaleString()}</span>
                          <button
                            onClick={() => handleDeleteNote(note.id)}
                            className="opacity-0 group-hover:opacity-100 transition-opacity text-gray-500 hover:text-rose-400"
                          >
                            <Trash2 className="w-3 h-3" />
                          </button>
                        </div>
                      </div>
                      <p className="text-white whitespace-pre-wrap leading-relaxed">{renderMentions(note.content)}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* RIGHT: Sidebar */}
          <div className="space-y-4">

            {/* Owner card */}
            <div className="rounded-xl border border-navy-700/50 bg-navy-900/40 backdrop-blur-sm overflow-hidden">
              <div className="px-4 py-2.5 border-b border-navy-700/30 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <UserPlus className="w-3.5 h-3.5 text-cyan-400" />
                  <span className="text-xs font-semibold text-white uppercase tracking-wide">Owner</span>
                </div>
              </div>
              <div className="p-4">
                {ownerName !== '—' ? (
                  <div className="flex items-center gap-2">
                    <MiniAvatar name={ownerName} />
                    <span className="text-sm text-white">{ownerName}</span>
                  </div>
                ) : (
                  <div>
                    <p className="text-xs text-gray-500 mb-2">Unassigned</p>
                  </div>
                )}
                <div className="mt-3">
                  <label className="text-[10px] uppercase tracking-wider text-gray-500">Reassign</label>
                  <select
                    value={opp.owner_user_id ? String(opp.owner_user_id) : ''}
                    onChange={(e) => handleFieldSave('owner_user_id', e.target.value ? Number(e.target.value) : null)}
                    className="mt-1 w-full px-2 py-1.5 rounded-lg bg-navy-800/60 border border-navy-700/40 text-white text-xs focus:outline-none focus:border-cyan-500/40"
                  >
                    <option value="">— Unassigned —</option>
                    {teamMembers.map((m) => {
                      const name = [m.first_name, m.last_name].filter(Boolean).join(' ') || m.email
                      return <option key={m.user_id} value={String(m.user_id)}>{name}</option>
                    })}
                  </select>
                </div>
              </div>
            </div>

            {/* Record info */}
            <div className="rounded-xl border border-navy-700/50 bg-navy-900/40 backdrop-blur-sm overflow-hidden">
              <div className="px-4 py-2.5 border-b border-navy-700/30 flex items-center gap-2">
                <Activity className="w-3.5 h-3.5 text-gray-400" />
                <span className="text-xs font-semibold text-white uppercase tracking-wide">Record Info</span>
              </div>
              <div className="divide-y divide-navy-700/30">
                <div className="px-4 py-2">
                  <p className="text-[10px] uppercase tracking-wider text-gray-500">Source</p>
                  <p className="text-xs text-white mt-0.5">{opp.source_crm || 'Manual'}</p>
                </div>
                {opp.salesforce_id && (
                  <div className="px-4 py-2">
                    <p className="text-[10px] uppercase tracking-wider text-gray-500">Salesforce ID</p>
                    <p className="text-xs text-cyan-400 font-mono mt-0.5">{opp.salesforce_id}</p>
                  </div>
                )}
                <div className="px-4 py-2">
                  <p className="text-[10px] uppercase tracking-wider text-gray-500">Created</p>
                  <p className="text-xs text-gray-300 mt-0.5">{opp.created_at ? new Date(opp.created_at).toLocaleDateString() : '—'}</p>
                </div>
                <div className="px-4 py-2">
                  <p className="text-[10px] uppercase tracking-wider text-gray-500">Last Updated</p>
                  <p className="text-xs text-gray-300 mt-0.5">{opp.updated_at ? new Date(opp.updated_at).toLocaleDateString() : '—'}</p>
                </div>
                {opp.lead_id && (
                  <div className="px-4 py-2">
                    <p className="text-[10px] uppercase tracking-wider text-gray-500">Linked Lead</p>
                    <button
                      onClick={() => navigate(`${crmBase}/opportunities/${opp.lead_id}`)}
                      className="text-xs text-cyan-400 hover:text-cyan-300 mt-0.5 flex items-center gap-1"
                    >
                      Lead #{opp.lead_id}
                    </button>
                  </div>
                )}
              </div>
            </div>

            {/* Quick stats */}
            {(opp.amount || opp.probability != null || opp.expected_revenue) && (
              <div className="rounded-xl border border-navy-700/50 bg-navy-900/40 backdrop-blur-sm overflow-hidden">
                <div className="px-4 py-2.5 border-b border-navy-700/30 flex items-center gap-2">
                  <DollarSign className="w-3.5 h-3.5 text-emerald-400" />
                  <span className="text-xs font-semibold text-white uppercase tracking-wide">Pipeline Value</span>
                </div>
                <div className="divide-y divide-navy-700/30">
                  {opp.amount && (
                    <div className="px-4 py-2">
                      <p className="text-[10px] uppercase tracking-wider text-gray-500">Amount</p>
                      <p className="text-sm text-emerald-400 font-semibold mt-0.5">{amount}</p>
                    </div>
                  )}
                  {opp.probability != null && (
                    <div className="px-4 py-2">
                      <p className="text-[10px] uppercase tracking-wider text-gray-500">Probability</p>
                      <div className="flex items-center gap-2 mt-1">
                        <div className="flex-1 h-1.5 rounded-full bg-navy-700/60">
                          <div className="h-1.5 rounded-full bg-cyan-500" style={{ width: `${opp.probability}%` }} />
                        </div>
                        <span className="text-xs text-cyan-400 font-medium">{opp.probability}%</span>
                      </div>
                    </div>
                  )}
                  {opp.expected_revenue && (
                    <div className="px-4 py-2">
                      <p className="text-[10px] uppercase tracking-wider text-gray-500">Expected Revenue</p>
                      <p className="text-sm text-gray-300 font-medium mt-0.5">{formatAmount(opp.expected_revenue)}</p>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>

        </div>
      </div>

      {/* Modals */}
      {showNewTask && opp.lead_id && (
        <NewTaskModal onClose={() => setShowNewTask(false)} onCreate={handleCreateTask} />
      )}
    </CRMLayout>
  )
}
