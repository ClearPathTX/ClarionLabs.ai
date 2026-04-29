import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Plus,
  Edit,
  Trash2,
  FileText,
  Phone,
  CheckCircle2,
  ChevronRight,
  ChevronDown,
  Star,
  FileCheck,
  Clipboard,
  CalendarCheck,
  ListChecks,
  Files,
  HeartPulse,
  ShieldCheck,
  DollarSign,
  Plane,
  BadgeCheck,
  MapPin,
  Megaphone,
  Info,
  Settings,
  ArrowRightLeft,
  ExternalLink,
  MessageSquare,
  History,
  Send,
} from 'lucide-react'
import { CRMLayout, getCrmBase, MentionAutocomplete } from '../components/crm'
import { crmApi } from '../services/crmApi'
import type { LeadDetail, LeadNote, CRMTask, VOBRecord, TeamMember, PicklistValue, FieldChangeEntry, LeadFile, AdmitReadiness } from '../services/crmApi'
import { usePicklists } from '../hooks/usePicklists'

// ---------------------------------------------------------------------------
// Pipeline stage helpers — derived from org picklists at render time.
// ---------------------------------------------------------------------------

/** Render text with @mentions highlighted as styled spans. */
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

/** Admit Readiness panel — shows pre-admit checklist in the sidebar. */
function AdmitReadinessPanel({ leadId }: { leadId: number }) {
  const [readiness, setReadiness] = useState<AdmitReadiness | null>(null)
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    setLoading(true)
    crmApi.getAdmitReadiness(leadId)
      .then(setReadiness)
      .catch(() => setReadiness(null))
      .finally(() => setLoading(false))
  }, [leadId])

  if (loading) return null
  if (!readiness) return null

  return (
    <div className={`rounded-2xl border-2 ${readiness.all_met ? 'border-emerald-500/30' : 'border-amber-500/30'} bg-navy-800/80 shadow-lg backdrop-blur-sm overflow-hidden`}>
      <div className="px-4 py-3 border-b border-navy-700/50 flex items-center gap-2">
        <BadgeCheck className={`w-4 h-4 ${readiness.all_met ? 'text-emerald-400' : 'text-amber-400'}`} />
        <span className="text-sm font-semibold text-white">Admit Readiness</span>
        {readiness.all_met && (
          <span className="ml-auto text-[10px] px-1.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 font-medium">
            Ready
          </span>
        )}
      </div>
      <div className="p-3 space-y-2">
        {readiness.required_docs.map((item, i) => (
          <div key={i} className="flex items-center gap-2 text-xs">
            <CheckCircle2 className={`w-3.5 h-3.5 shrink-0 ${item.met ? 'text-emerald-400' : 'text-gray-600'}`} />
            <span className={item.met ? 'text-gray-300' : 'text-gray-500'}>{item.label}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

const FALLBACK_STAGES = ['Pending VOB', 'Needs Assessment', 'Approved to Admit', 'Rebook', 'Pending Transport', 'Waiting On', 'Already in Tx', 'Spanish Only', 'Closed']

function buildDetailStageMaps(pipelineValues: PicklistValue[]) {
  if (!pipelineValues.length) {
    return {
      STAGES: FALLBACK_STAGES,
      STATUS_TO_STAGE: { new: 'Pending VOB', contacted: 'Needs Assessment', qualified: 'Approved to Admit', vob_pending: 'Pending VOB', vob_verified: 'Approved to Admit', admitted: 'Closed', disqualified: 'Closed', closed_lost: 'Closed', follow_up: 'Rebook' } as Record<string, string>,
      STAGE_TO_STATUS: { 'Pending VOB': 'vob_pending', 'Needs Assessment': 'contacted', 'Approved to Admit': 'vob_verified', Rebook: 'follow_up', 'Pending Transport': 'qualified', 'Waiting On': 'contacted', 'Already in Tx': 'admitted', 'Spanish Only': 'contacted', Closed: 'closed_lost' } as Record<string, string>,
      STAGE_PROBABILITY: { 'Pending VOB': 10, 'Needs Assessment': 20, 'Approved to Admit': 50, Rebook: 30, 'Pending Transport': 70, 'Waiting On': 40, 'Already in Tx': 90, 'Spanish Only': 20, Closed: 0 } as Record<string, number>,
    }
  }

  const STAGES = pipelineValues.map(v => v.label)
  const STATUS_TO_STAGE: Record<string, string> = {}
  const STAGE_TO_STATUS: Record<string, string> = {}
  const STAGE_PROBABILITY: Record<string, number> = {}

  for (const v of pipelineValues) {
    const mapsTo = v.metadata_json?.maps_to_status as string | undefined
    if (mapsTo) {
      STATUS_TO_STAGE[mapsTo] = v.label
      STAGE_TO_STATUS[v.label] = mapsTo
    }
    STAGE_PROBABILITY[v.label] = (v.metadata_json?.probability as number) ?? 0
  }

  return { STAGES, STATUS_TO_STAGE, STAGE_TO_STATUS, STAGE_PROBABILITY }
}

// ---------------------------------------------------------------------------

const SECTION_ACCENTS: Record<string, { border: string; icon: string; bg: string }> = {
  cyan:    { border: 'border-l-cyan-500',    icon: 'text-cyan-400',    bg: 'bg-cyan-500/5' },
  emerald: { border: 'border-l-emerald-500', icon: 'text-emerald-400', bg: 'bg-emerald-500/5' },
  amber:   { border: 'border-l-amber-500',   icon: 'text-amber-400',   bg: 'bg-amber-500/5' },
  rose:    { border: 'border-l-rose-500',     icon: 'text-rose-400',    bg: 'bg-rose-500/5' },
  purple:  { border: 'border-l-purple-500',   icon: 'text-purple-400',  bg: 'bg-purple-500/5' },
  slate:   { border: 'border-l-slate-500',    icon: 'text-slate-400',   bg: 'bg-slate-500/5' },
}

const SectionHeader = ({
  icon: Icon,
  title,
  collapsed,
  onToggle,
  accent = 'cyan',
}: {
  icon: React.ComponentType<any>
  title: string
  collapsed: boolean
  onToggle: () => void
  accent?: string
}) => {
  const a = SECTION_ACCENTS[accent] || SECTION_ACCENTS.cyan
  return (
    <button
      onClick={onToggle}
      className={`w-full flex items-center gap-2 px-4 py-2.5 border-b border-navy-700/30 hover:bg-navy-700/40 transition-colors ${collapsed ? 'bg-navy-800/30' : a.bg}`}
    >
      {collapsed ? (
        <ChevronRight className="w-3.5 h-3.5 text-gray-500" />
      ) : (
        <ChevronDown className={`w-3.5 h-3.5 ${a.icon}`} />
      )}
      <Icon className={`w-3.5 h-3.5 ${a.icon}`} />
      <span className="text-xs font-semibold text-white uppercase tracking-wide">{title}</span>
    </button>
  )
}

type FieldKey = keyof import('../services/crmApi').LeadUpdateRequest

// Renders a boolean as a colored badge
const BoolBadge = ({ value }: { value: React.ReactNode }) => {
  const str = String(value).toLowerCase()
  if (str === 'yes' || str === 'true') {
    return <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">Yes</span>
  }
  if (str === 'no' || str === 'false') {
    return <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-500/15 text-slate-400 border border-slate-500/30">No</span>
  }
  return <span className="text-gray-600">—</span>
}

const Field = ({
  label,
  value,
  editable = true,
  fieldKey,
  fieldType = 'text',
  prefix,
  suffix,
  options,
  onSave,
  span2 = false,
}: {
  label: string
  value: React.ReactNode
  editable?: boolean
  fieldKey?: FieldKey
  fieldType?: 'text' | 'textarea' | 'number' | 'date' | 'boolean' | 'select'
  prefix?: string
  suffix?: string
  options?: { value: string; label: string }[]
  onSave?: (key: FieldKey, value: any) => Promise<void>
  span2?: boolean
}) => {
  const canEdit = editable && !!fieldKey && !!onSave
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState<string>(value == null ? '' : String(value))
  const [saving, setSaving] = useState(false)

  // Strip display prefix/suffix for the edit draft (e.g. "$1,200" → "1200")
  const rawValue = (() => {
    if (value == null) return ''
    let s = String(value)
    if (prefix && s.startsWith(prefix)) s = s.slice(prefix.length)
    if (suffix && s.endsWith(suffix)) s = s.slice(0, -suffix.length)
    return s
  })()

  const start = () => {
    setDraft(rawValue)
    setEditing(true)
  }
  const cancel = () => {
    setEditing(false)
  }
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

  // Display logic
  const renderDisplay = () => {
    if (fieldType === 'boolean') return <BoolBadge value={value} />
    if (value == null || value === '' || value === undefined) return <span className="text-gray-600">—</span>
    return <span className="text-sm text-white">{value}</span>
  }

  return (
    <div className={`group flex items-start justify-between gap-3 px-4 py-2.5 border-b border-navy-700/30 hover:bg-navy-800/30 transition-colors ${span2 || fieldType === 'textarea' ? 'md:col-span-2' : ''}`}>
      <div className="min-w-0 flex-1">
        <p className="text-[11px] uppercase tracking-wider text-gray-500 mb-0.5">{label}</p>
        {editing ? (
          <div className="flex items-center gap-2 mt-1">
            {fieldType === 'textarea' ? (
              <textarea
                autoFocus
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                rows={3}
                className="flex-1 px-2 py-1.5 rounded-md bg-navy-900/70 border border-cyan-500/40 text-white text-sm focus:outline-none focus:border-cyan-400 focus:ring-1 focus:ring-cyan-500/30 resize-none"
              />
            ) : fieldType === 'boolean' ? (
              <select
                autoFocus
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                className="flex-1 px-2 py-1 rounded-md bg-navy-900/70 border border-cyan-500/40 text-white text-sm focus:outline-none focus:border-cyan-400"
              >
                <option value="">—</option>
                <option value="true">Yes</option>
                <option value="false">No</option>
              </select>
            ) : fieldType === 'select' && options ? (
              <select
                autoFocus
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                className="flex-1 px-2 py-1 rounded-md bg-navy-900/70 border border-cyan-500/40 text-white text-sm focus:outline-none focus:border-cyan-400"
              >
                <option value="">—</option>
                {options.map((o) => (
                  <option key={o.value} value={o.value}>{o.label}</option>
                ))}
              </select>
            ) : (
              <div className="flex-1 relative">
                {prefix && <span className="absolute left-2 top-1/2 -translate-y-1/2 text-gray-500 text-sm pointer-events-none">{prefix}</span>}
                <input
                  autoFocus
                  type={fieldType === 'number' ? 'number' : fieldType === 'date' ? 'date' : 'text'}
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') save()
                    if (e.key === 'Escape') cancel()
                  }}
                  className={`w-full py-1 rounded-md bg-navy-900/70 border border-cyan-500/40 text-white text-sm focus:outline-none focus:border-cyan-400 focus:ring-1 focus:ring-cyan-500/30 ${prefix ? 'pl-5 pr-2' : 'px-2'}`}
                />
                {suffix && <span className="absolute right-2 top-1/2 -translate-y-1/2 text-gray-500 text-sm pointer-events-none">{suffix}</span>}
              </div>
            )}
            <button
              onClick={save}
              disabled={saving}
              className="px-2.5 py-1 rounded-md bg-cyan-500 text-white text-xs font-medium hover:bg-cyan-600 disabled:opacity-40 transition-colors"
            >
              {saving ? '…' : 'Save'}
            </button>
            <button
              onClick={cancel}
              className="px-2 py-1 rounded-md text-xs text-gray-400 hover:text-white hover:bg-navy-700/50 transition-colors"
            >
              Cancel
            </button>
          </div>
        ) : (
          <div className="truncate">
            {renderDisplay()}
          </div>
        )}
      </div>
      {canEdit && !editing && (
        <button
          onClick={start}
          className="opacity-0 group-hover:opacity-100 transition-opacity text-gray-400 hover:text-cyan-400 shrink-0 mt-4"
        >
          <Edit className="w-3.5 h-3.5" />
        </button>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Custom Fields Editor — add, edit value, rename, delete user-defined fields
// ---------------------------------------------------------------------------
const CustomFieldsEditor = ({
  fields,
  onSave,
}: {
  fields: Record<string, unknown> | null
  onSave: (updated: Record<string, unknown>) => Promise<void>
}) => {
  const entries = Object.entries(fields || {})
  const [adding, setAdding] = useState(false)
  const [newKey, setNewKey] = useState('')
  const [newVal, setNewVal] = useState('')
  // Editing mode: 'value' edits the value, 'name' edits the field name (rename)
  const [editingKey, setEditingKey] = useState<string | null>(null)
  const [editMode, setEditMode] = useState<'value' | 'name'>('value')
  const [editDraft, setEditDraft] = useState('')
  const [saving, setSaving] = useState(false)

  const handleAdd = async () => {
    const key = newKey.trim()
    const val = newVal.trim()
    if (!key) return
    setSaving(true)
    try {
      await onSave({ [key]: val || '' })
      setNewKey('')
      setNewVal('')
      setAdding(false)
    } catch (e) {
      console.error(e)
    } finally {
      setSaving(false)
    }
  }

  const handleEditValueSave = async (key: string) => {
    setSaving(true)
    try {
      await onSave({ [key]: editDraft })
      setEditingKey(null)
    } catch (e) {
      console.error(e)
    } finally {
      setSaving(false)
    }
  }

  const handleRenameSave = async (oldKey: string) => {
    const newName = editDraft.trim()
    if (!newName || newName === oldKey) { setEditingKey(null); return }
    setSaving(true)
    try {
      const oldVal = (fields || {})[oldKey]
      // Delete old key + create new key in one call
      await onSave({ [oldKey]: null, [newName]: oldVal ?? '' })
      setEditingKey(null)
    } catch (e) {
      console.error(e)
    } finally {
      setSaving(false)
    }
  }

  const handleDelete = async (key: string) => {
    setSaving(true)
    try {
      await onSave({ [key]: null })
    } catch (e) {
      console.error(e)
    } finally {
      setSaving(false)
    }
  }

  const startEditValue = (key: string, val: unknown) => {
    setEditingKey(key)
    setEditMode('value')
    setEditDraft(val != null ? String(val) : '')
  }

  const startRename = (key: string) => {
    setEditingKey(key)
    setEditMode('name')
    setEditDraft(key)
  }

  return (
    <div>
      {entries.length === 0 && !adding && (
        <div className="px-4 py-6 text-center">
          <p className="text-sm text-gray-400 mb-3">No custom fields yet</p>
          <button
            onClick={() => setAdding(true)}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-cyan-500/10 border border-cyan-500/30 text-cyan-300 hover:bg-cyan-500/20 text-sm font-medium transition-colors"
          >
            <Plus className="w-4 h-4" /> Add Your First Field
          </button>
        </div>
      )}
      {entries.map(([key, val]) => (
        <div
          key={key}
          className="group flex items-start justify-between gap-3 px-4 py-2.5 border-b border-navy-700/30 hover:bg-navy-800/30 transition-colors"
        >
          <div className="min-w-0 flex-1">
            {/* Field name — click to rename */}
            {editingKey === key && editMode === 'name' ? (
              <div className="flex items-center gap-2 mb-1">
                <input
                  autoFocus
                  value={editDraft}
                  onChange={(e) => setEditDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') handleRenameSave(key)
                    if (e.key === 'Escape') setEditingKey(null)
                  }}
                  className="flex-1 px-2 py-0.5 rounded bg-navy-900/70 border border-cyan-500/50 text-cyan-200 text-xs font-medium focus:outline-none focus:border-cyan-400"
                />
                <button
                  onClick={() => handleRenameSave(key)}
                  disabled={saving}
                  className="px-2 py-0.5 rounded bg-cyan-500 text-white text-[10px] font-medium hover:bg-cyan-600 disabled:opacity-40"
                >
                  {saving ? '…' : 'Rename'}
                </button>
                <button onClick={() => setEditingKey(null)} className="text-[10px] text-gray-400 hover:text-white">
                  Cancel
                </button>
              </div>
            ) : (
              <p
                onClick={() => startRename(key)}
                className="text-[11px] uppercase tracking-wider text-gray-500 mb-0.5 cursor-pointer hover:text-cyan-400 transition-colors"
                title="Click to rename field"
              >
                {key} <Edit className="inline w-2.5 h-2.5 opacity-0 group-hover:opacity-50" />
              </p>
            )}

            {/* Field value — click to edit */}
            {editingKey === key && editMode === 'value' ? (
              <div className="flex items-center gap-2 mt-1">
                <input
                  autoFocus
                  value={editDraft}
                  onChange={(e) => setEditDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') handleEditValueSave(key)
                    if (e.key === 'Escape') setEditingKey(null)
                  }}
                  className="flex-1 px-2 py-1 rounded bg-navy-900/70 border border-cyan-500/40 text-white text-sm focus:outline-none focus:border-cyan-400"
                />
                <button
                  onClick={() => handleEditValueSave(key)}
                  disabled={saving}
                  className="px-2 py-1 rounded bg-cyan-500 text-white text-xs font-medium hover:bg-cyan-600 disabled:opacity-40"
                >
                  {saving ? '…' : 'Save'}
                </button>
                <button onClick={() => setEditingKey(null)} className="px-2 py-1 rounded text-xs text-gray-400 hover:text-white">
                  Cancel
                </button>
              </div>
            ) : (editingKey !== key || editMode !== 'name') && (
              <p
                onClick={() => startEditValue(key, val)}
                className="text-sm text-white truncate cursor-pointer hover:text-cyan-300 transition-colors"
                title="Click to edit value"
              >
                {val != null && val !== '' ? String(val) : <span className="text-gray-600 italic">Click to set value</span>}
              </p>
            )}
          </div>
          {editingKey !== key && (
            <button
              onClick={() => handleDelete(key)}
              disabled={saving}
              className="opacity-0 group-hover:opacity-100 transition-opacity text-gray-400 hover:text-rose-400 disabled:opacity-40 shrink-0 mt-4"
              title="Delete field"
            >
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
              <input
                autoFocus
                value={newKey}
                onChange={(e) => setNewKey(e.target.value)}
                placeholder="e.g. Insurance Rep"
                className="mt-0.5 w-full px-2 py-1 rounded bg-navy-900/70 border border-cyan-500/40 text-white text-sm focus:outline-none focus:border-cyan-400"
              />
            </div>
            <div>
              <label className="text-[10px] uppercase tracking-wider text-gray-500">Value</label>
              <input
                value={newVal}
                onChange={(e) => setNewVal(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') handleAdd()
                  if (e.key === 'Escape') { setAdding(false); setNewKey(''); setNewVal('') }
                }}
                placeholder="e.g. Jane Doe"
                className="mt-0.5 w-full px-2 py-1 rounded bg-navy-900/70 border border-cyan-500/40 text-white text-sm focus:outline-none focus:border-cyan-400"
              />
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button
              onClick={() => { setAdding(false); setNewKey(''); setNewVal('') }}
              className="px-3 py-1 rounded text-xs text-gray-400 hover:text-white"
            >
              Cancel
            </button>
            <button
              onClick={handleAdd}
              disabled={saving || !newKey.trim()}
              className="px-3 py-1 rounded bg-cyan-500 text-white text-xs font-medium hover:bg-cyan-600 disabled:opacity-40 flex items-center gap-1"
            >
              {saving ? '…' : <><Plus className="w-3 h-3" /> Add Field</>}
            </button>
          </div>
        </div>
      ) : entries.length > 0 && (
        <div className="px-4 py-2.5">
          <button
            onClick={() => setAdding(true)}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-dashed border-gray-600 text-xs text-gray-400 hover:text-cyan-300 hover:border-cyan-500/40 transition-colors"
          >
            <Plus className="w-3.5 h-3.5" /> Add Another Field
          </button>
        </div>
      )}
    </div>
  )
}

const Section = ({
  icon,
  title,
  defaultOpen = true,
  accent = 'cyan',
  children,
}: {
  icon: React.ComponentType<any>
  title: string
  defaultOpen?: boolean
  accent?: string
  children: React.ReactNode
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

const CustomFieldsSection = ({
  fields,
  onSave,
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

const StagePipeline = ({ currentStage, onStageClick, stages }: { currentStage: string; onStageClick?: (stage: string) => void; stages: string[] }) => {
  const currentIdx = stages.indexOf(currentStage)
  return (
    <div className="flex items-center gap-0 w-full overflow-x-auto">
      {stages.map((stage, i) => {
        const isDone = currentIdx >= 0 && i < currentIdx
        const isCurrent = i === currentIdx
        const isLast = i === stages.length - 1
        return (
          <div key={stage} className="relative flex-1 min-w-[100px]">
            <div
              onClick={() => onStageClick?.(stage)}
              className={`relative px-3 py-2.5 text-xs font-medium text-center whitespace-nowrap cursor-pointer transition-all hover:brightness-125 ${
                isCurrent
                  ? 'bg-gradient-to-r from-cyan-500 to-blue-600 text-white shadow-lg shadow-cyan-500/20'
                  : isDone
                  ? 'bg-emerald-600/30 text-emerald-200 border border-emerald-500/30'
                  : 'bg-navy-800/60 text-gray-400 border border-navy-700/50 hover:text-white hover:border-cyan-500/40'
              } ${i === 0 ? 'rounded-l-lg' : ''} ${isLast ? 'rounded-r-lg' : ''}`}
              style={
                !isLast
                  ? {
                      clipPath: i === 0
                        ? 'polygon(0 0, calc(100% - 12px) 0, 100% 50%, calc(100% - 12px) 100%, 0 100%)'
                        : 'polygon(0 0, calc(100% - 12px) 0, 100% 50%, calc(100% - 12px) 100%, 0 100%, 12px 50%)',
                      marginRight: '-8px',
                    }
                  : i !== 0
                  ? {
                      clipPath: 'polygon(0 0, 100% 0, 100% 100%, 0 100%, 12px 50%)',
                    }
                  : undefined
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

const RelatedListLink = ({
  icon: Icon,
  label,
  count,
  accent = 'cyan',
  onClick,
}: {
  icon: React.ComponentType<any>
  label: string
  count: number
  accent?: string
  onClick?: () => void
}) => {
  const colors: Record<string, string> = {
    cyan: 'text-cyan-400 border-cyan-500/30',
    emerald: 'text-emerald-400 border-emerald-500/30',
    amber: 'text-cyan-400 border-cyan-500/40',
    rose: 'text-rose-400 border-rose-500/30',
    purple: 'text-purple-400 border-purple-500/30',
  }
  return (
    <button onClick={onClick} className="flex items-center gap-2 px-3 py-2 rounded-lg bg-navy-800/50 border border-navy-700/50 hover:bg-navy-700 transition-colors text-left w-full group">
      <div className={`w-7 h-7 rounded-md bg-navy-700 border ${colors[accent]} flex items-center justify-center shrink-0`}>
        <Icon className="w-3.5 h-3.5" />
      </div>
      <span className="text-xs text-gray-300 flex-1 truncate">{label}</span>
      {onClick && <Plus className="w-3 h-3 text-gray-600 group-hover:text-cyan-400 shrink-0" />}
      <span className="text-[11px] text-gray-500 group-hover:text-white">({count})</span>
    </button>
  )
}

// ---------------------------------------------------------------------------

const PANEL_ACCENTS: Record<string, { border: string; icon: string; shadow: string }> = {
  emerald: { border: 'border-emerald-500/30', icon: 'text-emerald-400', shadow: 'shadow-emerald-500/10' },
  purple: { border: 'border-purple-500/30', icon: 'text-purple-400', shadow: 'shadow-purple-500/10' },
  cyan: { border: 'border-cyan-500/30', icon: 'text-cyan-400', shadow: 'shadow-cyan-500/5' },
  rose: { border: 'border-rose-500/30', icon: 'text-rose-400', shadow: 'shadow-rose-500/10' },
}

const TypedNotePanel = ({
  icon: Icon,
  title,
  accent = 'cyan',
  notes,
  onAdd,
}: {
  icon: React.ComponentType<any>
  title: string
  accent?: string
  notes: LeadNote[]
  onAdd: () => void
}) => {
  const a = PANEL_ACCENTS[accent] || PANEL_ACCENTS.cyan
  return (
    <div className={`rounded-2xl border-2 ${a.border} bg-navy-800/80 shadow-lg ${a.shadow} backdrop-blur-sm overflow-hidden`}>
      <div className="px-4 py-3 border-b border-navy-700/50 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Icon className={`w-4 h-4 ${a.icon}`} />
          <span className="text-sm font-semibold text-white">{title}</span>
          <span className="text-[11px] text-gray-400">({notes.length})</span>
        </div>
        <button onClick={onAdd} className={`${a.icon} hover:opacity-80`} title={`New ${title}`}>
          <Plus className="w-4 h-4" />
        </button>
      </div>
      <div className="p-3 max-h-[240px] overflow-y-auto">
        <ul className="space-y-2">
          {notes.slice(0, 10).map((n) => (
            <li key={n.id} className="px-2 py-1.5 rounded-md bg-navy-900/40 border border-navy-700/50 text-xs">
              <p className="text-white whitespace-pre-wrap line-clamp-4">{n.content}</p>
              <p className="text-[10px] text-gray-500 mt-1">
                {n.user_name || 'System'} • {new Date(n.created_at).toLocaleString()}
              </p>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------

export const OpportunityDetail = () => {
  const navigate = useNavigate()
  const { leadId } = useParams<{ leadId: string }>()
  const crmBase = getCrmBase()
  const { getOptions } = usePicklists()

  // Derive stage maps from org picklists (or fallback while loading)
  const { STAGES, STATUS_TO_STAGE, STAGE_TO_STATUS, STAGE_PROBABILITY } = useMemo(
    () => buildDetailStageMaps(getOptions('pipeline_stage')),
    [getOptions],
  )

  const [lead, setLead] = useState<LeadDetail | null>(null)
  const [notes, setNotes] = useState<LeadNote[]>([])
  const [tasks, setTasks] = useState<CRMTask[]>([])
  const [vobs, setVobs] = useState<VOBRecord[]>([])
  const [loading, setLoading] = useState(true)
  const [newNote, setNewNote] = useState('')
  const [posting, setPosting] = useState(false)
  const [following, setFollowing] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [showNewTask, setShowNewTask] = useState(false)
  const [showNewVOB, setShowNewVOB] = useState(false)
  const [teamMembers, setTeamMembers] = useState<TeamMember[]>([])
  const [editMode, setEditMode] = useState(false)
  const [showPrescreenModal, setShowPrescreenModal] = useState(false)
  const [showPitchNoteModal, setShowPitchNoteModal] = useState(false)
  const [showMhPrescreenModal, setShowMhPrescreenModal] = useState(false)
  const [showSmsModal, setShowSmsModal] = useState(false)
  const [showEmailModal, setShowEmailModal] = useState(false)
  const [leadFiles, setLeadFiles] = useState<LeadFile[]>([])
  const [uploadingFile, setUploadingFile] = useState(false)
  const [fieldHistory, setFieldHistory] = useState<FieldChangeEntry[]>([])
  const [fieldHistoryLoading, setFieldHistoryLoading] = useState(false)

  // Derived note counts by type
  const prescreens = useMemo(() => notes.filter((n) => n.note_type === 'prescreen' || n.metadata_json?.subtype === 'prescreen'), [notes])
  const pitchNotes = useMemo(() => notes.filter((n) => n.note_type === 'pitch_note' || n.metadata_json?.subtype === 'pitch_note'), [notes])
  const mhPrescreens = useMemo(() => notes.filter((n) => n.note_type === 'mh_prescreen' || n.metadata_json?.subtype === 'mh_prescreen'), [notes])

  useEffect(() => {
    if (!leadId) return
    let cancelled = false
    ;(async () => {
      setLoading(true)
      try {
        const [l, n, t, v, team] = await Promise.all([
          crmApi.getLeadById(Number(leadId)),
          crmApi.getLeadNotes(Number(leadId), { pageSize: 50 }).catch(() => ({ notes: [] })),
          crmApi.getLeadTasks(Number(leadId), { pageSize: 50, includeDone: true }).catch(() => ({ tasks: [] })),
          crmApi.getLeadVOBs(Number(leadId)).catch(() => ({ vobs: [] as VOBRecord[], total: 0 })),
          crmApi.getTeamMembers().catch(() => [] as TeamMember[]),
        ])
        if (!cancelled) {
          setLead(l)
          setNotes((n as any).notes || [])
          setTasks((t as any).tasks || [])
          setVobs((v as any).vobs || [])
          setTeamMembers(team)
        }
      } catch (e) {
        console.error(e)
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [leadId])

  // Load field history + files (non-blocking)
  useEffect(() => {
    if (!leadId) return
    setFieldHistoryLoading(true)
    crmApi.getLeadFieldHistory(Number(leadId), undefined, 1, 30)
      .then((r) => setFieldHistory(r.changes || []))
      .catch(() => setFieldHistory([]))
      .finally(() => setFieldHistoryLoading(false))
    crmApi.getLeadFiles(Number(leadId))
      .then(setLeadFiles)
      .catch(() => setLeadFiles([]))
  }, [leadId])

  const opportunityName = useMemo(() => {
    if (!lead) return ''
    const name = lead.contact_name || lead.patient_name || `Opp ${lead.lead_id}`
    return name
  }, [lead])

  const currentStage = useMemo(() => {
    if (!lead) return 'Pending VOB'
    return STATUS_TO_STAGE[(lead.status || '').toLowerCase()] || 'Pending VOB'
  }, [lead])

  const handleFieldSave = async (key: FieldKey, value: any) => {
    if (!leadId || !lead) return
    // Optimistic: apply locally, rollback on failure.
    const prev = lead
    setLead({ ...lead, [key]: value } as LeadDetail)
    try {
      const updated = await crmApi.updateLeadStatus(Number(leadId), { [key]: value } as any)
      setLead(updated)
    } catch (e) {
      console.error('Save failed', e)
      setLead(prev)
      alert('Failed to save. Change rolled back.')
      throw e
    }
  }

  const handleDelete = async () => {
    if (!leadId || !lead) return
    if (!confirm(`Delete "${opportunityName}"? This can be restored.`)) return
    setDeleting(true)
    try {
      await crmApi.deleteLead(Number(leadId))
      navigate(`${crmBase}/opportunities`)
    } catch (e) {
      console.error(e)
      alert('Failed to delete.')
      setDeleting(false)
    }
  }

  const handleCreateTask = async (data: {
    task_text: string
    priority?: 'low' | 'medium' | 'high'
    due_date?: string
  }) => {
    if (!leadId) return
    const task = await crmApi.createLeadTask(Number(leadId), {
      task_text: data.task_text,
      priority: data.priority,
      due_date: data.due_date,
      bucket: 'today',
    })
    setTasks([task, ...tasks])
    setShowNewTask(false)
  }

  const handleCreateVOB = async (data: Parameters<typeof crmApi.createLeadVOB>[1]) => {
    if (!leadId) return
    const vob = await crmApi.createLeadVOB(Number(leadId), data)
    setVobs([vob, ...vobs])
    setShowNewVOB(false)
    // Also sync the lead-level vob_status so the header/Insurance section stays coherent.
    if (vob.status === 'complete') {
      await handleFieldSave('vob_status', 'Complete')
      await handleFieldSave('vob_verified', true)
    }
  }

  const handleUpdateVOB = async (vobId: string, data: Parameters<typeof crmApi.updateLeadVOB>[2]) => {
    if (!leadId) return
    const updated = await crmApi.updateLeadVOB(Number(leadId), vobId, data)
    setVobs(vobs.map((v) => (v.id === vobId ? updated : v)))
  }

  const handleDeleteVOB = async (vobId: string) => {
    if (!leadId) return
    if (!confirm('Delete this VOB record?')) return
    await crmApi.deleteLeadVOB(Number(leadId), vobId)
    setVobs(vobs.filter((v) => v.id !== vobId))
  }

  const advanceStage = async () => {
    if (!lead) return
    const idx = STAGES.indexOf(currentStage)
    if (idx < 0 || idx >= STAGES.length - 1) return
    const nextStage = STAGES[idx + 1]
    const nextStatus = STAGE_TO_STATUS[nextStage]
    if (!nextStatus) return
    await handleFieldSave('status', nextStatus)
  }

  const handleStageClick = async (stage: string) => {
    if (!lead || stage === currentStage) return
    const nextStatus = STAGE_TO_STATUS[stage]
    if (!nextStatus) return
    await handleFieldSave('status', nextStatus)
  }

  const handleCustomFieldsSave = async (patch: Record<string, unknown>) => {
    if (!leadId || !lead) return
    const prev = lead
    // Optimistic: preview the merge locally
    const merged = { ...(lead.custom_fields || {}), ...patch }
    const cleaned = Object.fromEntries(Object.entries(merged).filter(([, v]) => v != null))
    setLead({ ...lead, custom_fields: cleaned } as LeadDetail)
    try {
      const updated = await crmApi.updateLeadStatus(Number(leadId), { custom_fields: patch } as any)
      setLead(updated)
    } catch (e) {
      console.error('Custom fields save failed', e)
      setLead(prev)
      alert('Failed to save custom field. Change rolled back.')
      throw e
    }
  }

  const postNote = async () => {
    if (!newNote.trim() || !leadId) return
    setPosting(true)
    try {
      const note = await crmApi.createLeadNote(Number(leadId), {
        content: newNote.trim(),
        note_type: 'comment',
      })
      setNotes([note, ...notes])
      setNewNote('')
    } catch (e) {
      console.error(e)
    } finally {
      setPosting(false)
    }
  }

  const resolveUserName = (userId: number | null | undefined): string => {
    if (!userId) return '—'
    const member = teamMembers.find((m) => m.user_id === userId)
    if (!member) return `User #${userId}`
    return [member.first_name, member.last_name].filter(Boolean).join(' ') || member.email
  }

  const ownerName = resolveUserName(lead?.lead_owner_user_id ?? lead?.assigned_to_user_id)
  const probability = STAGE_PROBABILITY[currentStage] ?? 20

  const teamMemberOptions = useMemo(() => teamMembers.map((m) => ({
    value: String(m.user_id),
    label: [m.first_name, m.last_name].filter(Boolean).join(' ') || m.email,
  })), [teamMembers])

  const stageOptions = STAGES.map((s) => ({ value: STAGE_TO_STATUS[s] || s, label: s }))

  const dispositionOptions = useMemo(() => {
    const vals = getOptions('disposition')
    if (vals.length) return vals.map(v => ({ value: v.value, label: v.label }))
    // Fallback while picklists load
    return [
      { value: 'admitted', label: 'Admitted' },
      { value: 'no_answer', label: 'No Answer' },
      { value: 'left_voicemail', label: 'Left Voicemail' },
      { value: 'callback_scheduled', label: 'Callback Scheduled' },
      { value: 'not_interested', label: 'Not Interested' },
      { value: 'insurance_issue', label: 'Insurance Issue' },
      { value: 'referred_out', label: 'Referred Out' },
    ]
  }, [getOptions])

  const statusFlagOptions = [
    { value: 'none', label: 'None' },
    { value: 'red', label: 'Red' },
    { value: 'yellow', label: 'Yellow' },
    { value: 'green', label: 'Green' },
  ]

  const genderOptions = [
    { value: 'male', label: 'Male' },
    { value: 'female', label: 'Female' },
    { value: 'other', label: 'Other' },
    { value: 'prefer_not_to_say', label: 'Prefer not to say' },
  ]

  const subscriberOptions = [
    { value: 'self', label: 'Self' },
    { value: 'spouse', label: 'Spouse' },
    { value: 'parent', label: 'Parent' },
    { value: 'other', label: 'Other' },
  ]

  const dischargePlanOptions = [
    { value: 'full_continuum', label: 'Full Continuum' },
    { value: 'detox_only', label: 'Detox Only' },
    { value: 'residential', label: 'Residential' },
    { value: 'php', label: 'PHP' },
    { value: 'iop', label: 'IOP' },
  ]

  const insuranceOptions = [
    { value: 'employer', label: 'Employer' },
    { value: 'cobra', label: 'COBRA' },
    { value: 'marketplace', label: 'Marketplace' },
    { value: 'medicaid', label: 'Medicaid' },
    { value: 'medicare', label: 'Medicare' },
    { value: 'self_pay', label: 'Self Pay' },
  ]

  const fmlaOptions = [
    { value: 'yes', label: 'Yes' },
    { value: 'no', label: 'No' },
    { value: 'na', label: 'N/A' },
  ]

  const travelTypeOptions = [
    { value: 'pick_up', label: 'Pick Up' },
    { value: 'drop_off', label: 'Drop Off' },
    { value: 'flight', label: 'Flight' },
    { value: 'self_transport', label: 'Self Transport' },
  ]

  const paymentTypeOptions = [
    { value: 'cash', label: 'Cash' },
    { value: 'credit_card', label: 'Credit Card' },
    { value: 'insurance', label: 'Insurance' },
    { value: 'check', label: 'Check' },
    { value: 'wire', label: 'Wire Transfer' },
    { value: 'other', label: 'Other' },
  ]

  const willingToTravelOptions = [
    { value: 'yes', label: 'Yes' },
    { value: 'no', label: 'No' },
    { value: 'unknown', label: 'Unknown' },
  ]

  const saMhOptions = [
    { value: 'sa', label: 'Substance Abuse' },
    { value: 'mh', label: 'Mental Health' },
    { value: 'both', label: 'Both' },
  ]

  const stepDownStatusOptions = [
    { value: 'pending', label: 'Pending' },
    { value: 'in_progress', label: 'In Progress' },
    { value: 'complete', label: 'Complete' },
    { value: 'declined', label: 'Declined' },
  ]

  const dischargeTypeOptions = [
    { value: 'planned', label: 'Planned' },
    { value: 'ama', label: 'AMA (Against Medical Advice)' },
    { value: 'administrative', label: 'Administrative' },
    { value: 'transfer', label: 'Transfer' },
    { value: 'other', label: 'Other' },
  ]

  const handleCreatePrescreen = async (content: string) => {
    if (!leadId || !content.trim()) return
    const note = await crmApi.createLeadNote(Number(leadId), {
      content: content.trim(),
      note_type: 'prescreen',
    })
    setNotes([note, ...notes])
    setShowPrescreenModal(false)
  }

  const handleCreatePitchNote = async (content: string) => {
    if (!leadId || !content.trim()) return
    const note = await crmApi.createLeadNote(Number(leadId), {
      content: content.trim(),
      note_type: 'pitch_note',
    })
    setNotes([note, ...notes])
    setShowPitchNoteModal(false)
  }

  const handleCreateMhPrescreen = async (content: string) => {
    if (!leadId || !content.trim()) return
    const note = await crmApi.createLeadNote(Number(leadId), {
      content: content.trim(),
      note_type: 'mh_prescreen',
    })
    setNotes([note, ...notes])
    setShowMhPrescreenModal(false)
  }

  const handleToggleTask = async (task: CRMTask) => {
    if (!leadId) return
    const newStatus = task.status === 'done' ? 'active' : 'done'
    const updated = await crmApi.updateLeadTask(Number(leadId), task.id, { status: newStatus })
    setTasks(tasks.map((t) => (t.id === task.id ? updated : t)))
  }

  const handleDeleteNote = async (noteId: string) => {
    if (!leadId) return
    try {
      await crmApi.deleteLeadNote(Number(leadId), noteId)
      setNotes(notes.filter((n) => n.id !== noteId))
    } catch { /* ignore */ }
  }

  const handleSendSms = async (message: string) => {
    if (!leadId || !message.trim()) return
    await crmApi.sendSMS(Number(leadId), { message: message.trim() })
    const refreshed = await crmApi.getLeadNotes(Number(leadId), { pageSize: 50 }).catch(() => ({ notes: [] }))
    setNotes((refreshed as any).notes || [])
    setShowSmsModal(false)
  }

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!leadId || !e.target.files?.length) return
    setUploadingFile(true)
    try {
      const f = await crmApi.uploadLeadFile(Number(leadId), e.target.files[0])
      setLeadFiles([f, ...leadFiles])
    } catch (err) {
      console.error(err)
    } finally {
      setUploadingFile(false)
      e.target.value = '' // Reset input
    }
  }

  const handleFileDelete = async (fileId: string) => {
    if (!leadId || !confirm('Delete this file?')) return
    await crmApi.deleteLeadFile(Number(leadId), fileId)
    setLeadFiles(leadFiles.filter((f) => f.id !== fileId))
  }

  const handleSendEmail = async (subject: string, body: string) => {
    if (!leadId || !subject.trim() || !body.trim()) return
    await crmApi.sendLeadEmail(Number(leadId), { subject: subject.trim(), body: body.trim() })
    const refreshed = await crmApi.getLeadNotes(Number(leadId), { pageSize: 50 }).catch(() => ({ notes: [] }))
    setNotes((refreshed as any).notes || [])
    setShowEmailModal(false)
  }

  if (loading) {
    return (
      <CRMLayout
        loading={true}
        loadingMessage="Loading opportunity..."
        breadcrumbs={[
          { label: 'Sales Hub', path: crmBase },
          { label: 'Opportunities', path: `${crmBase}/opportunities` },
          { label: `Opportunity #${leadId}` },
        ]}
      >
        <></>
      </CRMLayout>
    )
  }

  if (!lead) {
    return (
      <CRMLayout
        breadcrumbs={[
          { label: 'Sales Hub', path: crmBase },
          { label: 'Opportunities', path: `${crmBase}/opportunities` },
          { label: 'Not Found' },
        ]}
      >
        <div className="flex flex-col items-center justify-center gap-4 py-24">
          <p className="text-white">Opportunity not found.</p>
          <button
            onClick={() => navigate(`${crmBase}/opportunities`)}
            className="px-4 py-2 rounded-lg bg-cyan-500/10 border border-cyan-500/30 text-cyan-300 hover:bg-cyan-500/20"
          >
            Back to Opportunities
          </button>
        </div>
      </CRMLayout>
    )
  }

  const actionButtons = (
    <div className="flex items-center gap-1.5 flex-wrap">
      {/* Primary actions */}
      <div className="flex items-center gap-1.5 bg-navy-800/40 rounded-lg p-1 border border-navy-700/30">
        <button
          onClick={() => setShowNewVOB(true)}
          className="px-3 py-1.5 rounded-md bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 hover:bg-emerald-500/25 text-xs font-medium flex items-center gap-1.5 transition-colors"
        >
          <ShieldCheck className="w-3.5 h-3.5" /> VOB
        </button>
        <button
          onClick={() => setShowPrescreenModal(true)}
          className="px-3 py-1.5 rounded-md bg-cyan-500/10 border border-cyan-500/30 text-cyan-300 hover:bg-cyan-500/20 text-xs font-medium flex items-center gap-1.5 transition-colors"
        >
          <Clipboard className="w-3.5 h-3.5" /> Prescreen
        </button>
        <button
          onClick={() => setShowNewTask(true)}
          className="px-3 py-1.5 rounded-md bg-cyan-500/10 border border-cyan-500/30 text-cyan-300 hover:bg-cyan-500/20 text-xs font-medium flex items-center gap-1.5 transition-colors"
        >
          <ListChecks className="w-3.5 h-3.5" /> Task
        </button>
        <button
          onClick={() => {
            const el = document.querySelector<HTMLTextAreaElement>('textarea[placeholder*="update"]')
            el?.focus()
            el?.scrollIntoView({ behavior: 'smooth', block: 'center' })
          }}
          className="px-3 py-1.5 rounded-md bg-cyan-500/10 border border-cyan-500/30 text-cyan-300 hover:bg-cyan-500/20 text-xs font-medium flex items-center gap-1.5 transition-colors"
        >
          <FileText className="w-3.5 h-3.5" /> Note
        </button>
        <button
          onClick={() => setShowPitchNoteModal(true)}
          className="px-3 py-1.5 rounded-md bg-purple-500/10 border border-purple-500/30 text-purple-300 hover:bg-purple-500/20 text-xs font-medium flex items-center gap-1.5 transition-colors"
        >
          <FileCheck className="w-3.5 h-3.5" /> Pitch
        </button>
        <button
          onClick={() => setShowSmsModal(true)}
          className="px-3 py-1.5 rounded-md bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 hover:bg-emerald-500/20 text-xs font-medium flex items-center gap-1.5 transition-colors"
        >
          <MessageSquare className="w-3.5 h-3.5" /> SMS
        </button>
        <button
          onClick={() => setShowEmailModal(true)}
          className="px-3 py-1.5 rounded-md bg-cyan-500/10 border border-cyan-500/30 text-cyan-300 hover:bg-cyan-500/20 text-xs font-medium flex items-center gap-1.5 transition-colors"
        >
          <Send className="w-3.5 h-3.5" /> Email
        </button>
      </div>

      {/* Utility actions */}
      <button
        onClick={() => setFollowing(!following)}
        className={`px-2.5 py-1.5 rounded-lg border text-xs flex items-center gap-1.5 transition-colors ${
          following
            ? 'bg-amber-500/15 border-amber-500/40 text-amber-300 hover:bg-amber-500/25'
            : 'bg-navy-800/60 border-navy-700/50 text-gray-400 hover:text-white hover:bg-navy-700'
        }`}
      >
        <Star className={`w-3.5 h-3.5 ${following ? 'fill-amber-300' : ''}`} />
        {following ? 'Following' : 'Follow'}
      </button>
      <button
        onClick={() => setEditMode(!editMode)}
        className={`px-2.5 py-1.5 rounded-lg border text-xs flex items-center gap-1.5 transition-colors ${
          editMode
            ? 'bg-cyan-500/20 border-cyan-500/40 text-cyan-300'
            : 'bg-navy-800/60 border-navy-700/50 text-gray-400 hover:text-white hover:bg-navy-700'
        }`}
      >
        <Edit className="w-3.5 h-3.5" /> {editMode ? 'Done' : 'Edit'}
      </button>

      {/* Destructive — separated */}
      <div className="w-px h-6 bg-navy-700/50 mx-1" />
      <button
        onClick={handleDelete}
        disabled={deleting}
        className="px-2.5 py-1.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-400 hover:bg-rose-500/20 text-xs flex items-center gap-1.5 disabled:opacity-40 transition-colors"
      >
        <Trash2 className="w-3.5 h-3.5" /> {deleting ? '...' : 'Delete'}
      </button>
    </div>
  )

  return (
    <CRMLayout
      breadcrumbs={[
        { label: 'Sales Hub', path: crmBase },
        { label: 'Opportunities', path: `${crmBase}/opportunities` },
        { label: opportunityName || `Opportunity #${leadId}` },
      ]}
      headerActions={actionButtons}
    >

      {/* Account summary strip */}
      <div className="px-6 pt-4">
        <div className="rounded-2xl border-2 border-cyan-500/30 bg-navy-800/80 shadow-lg shadow-cyan-500/5 px-6 py-4 backdrop-blur-sm">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            <Field label="Account Name" value={lead.facility_name} fieldKey="facility_name" onSave={handleFieldSave} />
            <Field label="Opportunity Owner" value={ownerName} fieldKey="lead_owner_user_id" fieldType="select" options={teamMemberOptions} onSave={handleFieldSave} />
            <Field label="Lead Source" value={lead.lead_source} fieldKey="lead_source" onSave={handleFieldSave} />
          </div>
        </div>
      </div>

      {/* Stage pipeline */}
      <div className="px-6 pt-4">
        <div className="rounded-2xl border-2 border-navy-700/50 bg-navy-800/80 shadow-lg backdrop-blur-sm p-4">
          <StagePipeline currentStage={currentStage} onStageClick={handleStageClick} stages={STAGES} />
          <div className="flex items-center justify-between mt-3">
            {/* Probability indicator */}
            <div className="flex items-center gap-3">
              <div className="flex items-center gap-2">
                <span className="text-[11px] uppercase tracking-wider text-gray-500">Probability</span>
                <div className="w-24 h-2 rounded-full bg-navy-700/60 overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all duration-500 ${
                      probability >= 70 ? 'bg-emerald-500' : probability >= 40 ? 'bg-cyan-500' : probability >= 20 ? 'bg-amber-500' : 'bg-slate-500'
                    }`}
                    style={{ width: `${probability}%` }}
                  />
                </div>
                <span className={`text-sm font-bold ${
                  probability >= 70 ? 'text-emerald-400' : probability >= 40 ? 'text-cyan-400' : probability >= 20 ? 'text-amber-400' : 'text-slate-400'
                }`}>{probability}%</span>
              </div>
              <span className="text-[11px] text-gray-500 border-l border-navy-700/50 pl-3">
                Stage: <span className="text-white font-medium">{currentStage}</span>
              </span>
            </div>
            <button
              onClick={advanceStage}
              disabled={STAGES.indexOf(currentStage) >= STAGES.length - 1}
              className="px-4 py-1.5 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 hover:bg-emerald-500/20 text-sm font-medium flex items-center gap-1.5 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
            >
              <CheckCircle2 className="w-4 h-4" /> Mark Stage as Complete
            </button>
          </div>
        </div>
      </div>

      {/* Main grid: chatter | details | related */}
      <div className="p-6 grid grid-cols-1 lg:grid-cols-[300px_1fr_280px] gap-4">
        {/* Chatter / Activity feed */}
        <div className="rounded-2xl border-2 border-navy-700/50 bg-navy-800/80 shadow-lg backdrop-blur-sm overflow-hidden flex flex-col">
          <div className="px-4 py-3 border-b border-navy-700/50 flex items-center gap-2">
            <Megaphone className="w-4 h-4 text-cyan-400" />
            <span className="text-sm font-semibold text-white">Collaborate</span>
          </div>
          <div className="p-3">
            <MentionAutocomplete
              value={newNote}
              onChange={setNewNote}
              placeholder="Share an update… (type @ to mention)"
              rows={2}
            />
            <div className="flex justify-end mt-2">
              <button
                onClick={postNote}
                disabled={posting || !newNote.trim()}
                className="px-4 py-1.5 rounded-lg bg-cyan-500 text-white text-sm font-medium hover:bg-cyan-600 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
              >
                {posting ? 'Posting…' : 'Share'}
              </button>
            </div>
          </div>
          <div className="border-t border-navy-700/50 px-3 py-2 text-[11px] text-gray-400 uppercase tracking-wider">
            Most Recent Activity
          </div>
          <div className="flex-1 overflow-y-auto max-h-[500px]">
            {notes.length === 0 ? (
              <div className="p-4 text-center text-xs text-gray-500">
                No activity yet. Start talking with your colleagues about this record.
              </div>
            ) : (
              <ul className="divide-y divide-navy-700/50">
                {notes.map((note) => {
                  const typeBadge: Record<string, { label: string; cls: string }> = {
                    prescreen: { label: 'Pre-Screen', cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30' },
                    pitch_note: { label: 'Pitch', cls: 'bg-purple-500/15 text-purple-300 border-purple-500/30' },
                    mh_prescreen: { label: 'MH Pre-Screen', cls: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30' },
                    call_note: { label: 'Call Note', cls: 'bg-amber-500/15 text-amber-300 border-amber-500/30' },
                    follow_up: { label: 'Follow-Up', cls: 'bg-rose-500/15 text-rose-300 border-rose-500/30' },
                    status_change: { label: 'Status', cls: 'bg-slate-500/15 text-slate-300 border-slate-500/30' },
                    assignment: { label: 'Assignment', cls: 'bg-slate-500/15 text-slate-300 border-slate-500/30' },
                    system: { label: 'System', cls: 'bg-gray-500/15 text-gray-400 border-gray-500/30' },
                  }
                  const badge = typeBadge[note.note_type] || (note.metadata_json?.subtype ? typeBadge[note.metadata_json.subtype as string] : null)
                  return (
                    <li key={note.id} className="p-3 group/note">
                      <div className="flex items-center gap-2 mb-1">
                        <div className="w-6 h-6 rounded-full bg-cyan-500/20 border border-cyan-500/30 flex items-center justify-center text-[10px] text-cyan-300 font-semibold shrink-0">
                          {(note.user_name || 'U').charAt(0).toUpperCase()}
                        </div>
                        <span className="text-xs text-white truncate">{note.user_name || 'User'}</span>
                        {badge && (
                          <span className={`px-1.5 py-0.5 rounded-full border text-[9px] font-medium ${badge.cls}`}>
                            {badge.label}
                          </span>
                        )}
                        <button
                          onClick={() => handleDeleteNote(note.id)}
                          title="Delete note"
                          className="opacity-0 group-hover/note:opacity-100 text-gray-600 hover:text-rose-400 transition-all shrink-0"
                        >
                          <Trash2 className="w-3 h-3" />
                        </button>
                        <span className="text-[10px] text-gray-500 ml-auto shrink-0">
                          {new Date(note.created_at).toLocaleDateString()}
                        </span>
                      </div>
                      <p className="text-xs text-gray-300 whitespace-pre-wrap">{renderMentions(note.content)}</p>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>
        </div>

        {/* Middle — Details sections */}
        <div>
          {/* Details */}
          <Section icon={Info} title="Details">
            <Field label="Account Name" value={lead.facility_name} fieldKey="facility_name" onSave={handleFieldSave} />
            <Field label="Lead Source" value={lead.lead_source} fieldKey="lead_source" onSave={handleFieldSave} />
            <Field label="Opportunity Owner" value={ownerName} fieldKey="lead_owner_user_id" fieldType="select" options={teamMemberOptions} onSave={handleFieldSave} />
            <Field label="Inbound Referral Organization" value={lead.referred_by} fieldKey="referred_by" onSave={handleFieldSave} />
            <Field label="Referral Source" value={lead.referral_source} fieldKey="referral_source" onSave={handleFieldSave} />
            <Field label="How Did You Hear" value={lead.how_did_you_hear} fieldKey="how_did_you_hear" onSave={handleFieldSave} />
            <Field label="Lead Status Flag" value={lead.lead_status_flag} fieldKey="lead_status_flag" fieldType="select" options={statusFlagOptions} onSave={handleFieldSave} />
            <Field label="Stage" value={currentStage} fieldKey="status" fieldType="select" options={stageOptions} onSave={handleFieldSave} />
            <Field label="Disposition" value={lead.disposition} fieldKey="disposition" fieldType="select" options={dispositionOptions} onSave={handleFieldSave} />
            <Field label="Closer" value={resolveUserName(lead.closer_user_id)} fieldKey="closer_user_id" fieldType="select" options={teamMemberOptions} onSave={handleFieldSave} />
            <Field label="Assigned Agent" value={resolveUserName(lead.assigned_to_user_id)} fieldKey="assigned_to_user_id" fieldType="select" options={teamMemberOptions} onSave={handleFieldSave} />
            <Field label="Is Form" value={lead.is_form ? 'Yes' : 'No'} fieldKey="is_form" fieldType="boolean" onSave={handleFieldSave} />
            <Field label="Form Name" value={lead.form_name} fieldKey="form_name" onSave={handleFieldSave} />
            <Field label="Email Opt-in" value={lead.email_opt_in ? 'Yes' : 'No'} fieldKey="email_opt_in" fieldType="boolean" onSave={handleFieldSave} />
            <Field label="Is Hotlist" value={lead.is_hotlist ? 'Yes' : 'No'} fieldKey="is_hotlist" fieldType="boolean" onSave={handleFieldSave} />
            <Field label="Hotlist Note" value={lead.hotlist_note} fieldKey="hotlist_note" fieldType="textarea" onSave={handleFieldSave} />
            <Field label="Alumni F/U Stage" value={lead.alumni_followup_stage} fieldKey="alumni_followup_stage" onSave={handleFieldSave} />
            <Field label="Comments" value={lead.notes} fieldKey="notes" fieldType="textarea" onSave={handleFieldSave} />
            <Field label="Call Note" value={lead.call_note} fieldKey="call_note" fieldType="textarea" onSave={handleFieldSave} />
            <Field label="Next Follow Up" value={lead.next_follow_up_at ? new Date(lead.next_follow_up_at).toLocaleDateString() : null} fieldKey="next_follow_up_at" fieldType="date" onSave={handleFieldSave} />
            <Field label="Follow Up Notes" value={lead.follow_up_notes} fieldKey="follow_up_notes" fieldType="textarea" onSave={handleFieldSave} />
            <Field label="Last Activity" value={lead.last_activity_at ? new Date(lead.last_activity_at).toLocaleString() : null} editable={false} />
            <Field label="Lead Source" value={lead.lead_source} fieldKey="lead_source" onSave={handleFieldSave} />
          </Section>

          {/* Patient Details */}
          <Section icon={HeartPulse} title="Patient Details" accent="emerald">
            <Field label="Patient Name" value={lead.patient_name || lead.contact_name} fieldKey="patient_name" onSave={handleFieldSave} />
            <Field label="Contact Name" value={lead.contact_name} fieldKey="contact_name" onSave={handleFieldSave} />
            <Field label="Caller is Patient" value={lead.caller_is_patient ? 'Yes' : 'No'} fieldKey="caller_is_patient" fieldType="boolean" onSave={handleFieldSave} />
            <Field label="Guest Phone" value={lead.contact_phone} fieldKey="contact_phone" onSave={handleFieldSave} />
            <Field label="Guest Email" value={lead.contact_email} fieldKey="contact_email" onSave={handleFieldSave} />
            <Field label="Patient Email Opt-in" value={lead.patient_email_opt_in ? 'Yes' : 'No'} fieldKey="patient_email_opt_in" fieldType="boolean" onSave={handleFieldSave} />
            <Field label="Address" value={lead.contact_address} fieldKey="contact_address" onSave={handleFieldSave} />
            <Field label="City" value={lead.contact_city} fieldKey="contact_city" onSave={handleFieldSave} />
            <Field label="Home State" value={lead.contact_state} fieldKey="contact_state" onSave={handleFieldSave} />
            <Field label="Zip" value={lead.contact_zip} fieldKey="contact_zip" onSave={handleFieldSave} />
            <Field label="Date of Birth" value={lead.patient_dob} fieldKey="patient_dob" fieldType="date" onSave={handleFieldSave} />
            <Field label="Age" value={lead.patient_age} fieldKey="patient_age" fieldType="number" onSave={handleFieldSave} />
            <Field label="Birth Sex" value={lead.patient_gender} fieldKey="patient_gender" fieldType="select" options={genderOptions} onSave={handleFieldSave} />
            <Field label="Marketing Phone" value={lead.marketing_phone} fieldKey="marketing_phone" onSave={handleFieldSave} />
            <Field label="Company" value={lead.company} fieldKey="company" onSave={handleFieldSave} />
          </Section>

          {/* Emergency Contacts */}
          <Section icon={Phone} title="Emergency Contacts" defaultOpen={false} accent="emerald">
            <Field label="EC - Name" value={lead.ec1_name} fieldKey="ec1_name" onSave={handleFieldSave} />
            <Field label="EC2 - Name" value={lead.ec2_name} fieldKey="ec2_name" onSave={handleFieldSave} />
            <Field label="EC Relationship" value={lead.ec1_relationship} fieldKey="ec1_relationship" onSave={handleFieldSave} />
            <Field label="EC2 Relationship" value={lead.ec2_relationship} fieldKey="ec2_relationship" onSave={handleFieldSave} />
            <Field label="EC - Phone" value={lead.ec1_phone} fieldKey="ec1_phone" onSave={handleFieldSave} />
            <Field label="EC2 Phone" value={lead.ec2_phone} fieldKey="ec2_phone" onSave={handleFieldSave} />
            <Field label="EC - Email" value={lead.ec1_email} fieldKey="ec1_email" onSave={handleFieldSave} />
            <Field label="EC2 Email" value={lead.ec2_email} fieldKey="ec2_email" onSave={handleFieldSave} />
          </Section>

          {/* Insurance Detail */}
          <Section icon={ShieldCheck} title="Insurance Detail (Primary)" accent="purple">
            <Field label="Insurance Provider" value={lead.insurance_name || lead.insurance_picklist} fieldKey="insurance_name" onSave={handleFieldSave} />
            <Field label="Subscriber Name" value={lead.primary_subscriber} fieldKey="primary_subscriber" fieldType="select" options={subscriberOptions} onSave={handleFieldSave} />
            <Field label="Member ID" value={lead.policy_number} fieldKey="policy_number" onSave={handleFieldSave} />
            <Field label="Group Number" value={lead.group_id} fieldKey="group_id" onSave={handleFieldSave} />
            <Field label="Subscriber Employer" value={lead.subscriber_employer} fieldKey="subscriber_employer" onSave={handleFieldSave} />
            <Field label="Subscriber DOB" value={lead.subscriber_dob} fieldKey="subscriber_dob" fieldType="date" onSave={handleFieldSave} />
            <Field label="VerifyTX Info" value={lead.verify_tx_link} fieldKey="verify_tx_link" onSave={handleFieldSave} />
            <Field label="Rate" value={lead.rate != null ? `$${lead.rate}` : null} fieldKey="rate" fieldType="number" onSave={handleFieldSave} />
            <Field label="VOB Status" value={lead.vob_status} fieldKey="vob_status" onSave={handleFieldSave} />
            <Field label="VOB Complete" value={lead.vob_verified ? 'Yes' : 'No'} fieldKey="vob_verified" fieldType="boolean" onSave={handleFieldSave} />
            <Field label="Assessment" value={lead.assessment_status} fieldKey="assessment_status" onSave={handleFieldSave} />
          </Section>

          {/* Secondary Insurance */}
          <Section icon={ShieldCheck} title="Secondary Insurance" defaultOpen={false} accent="purple">
            <Field label="Insurance Provider" value={lead.sec_insurance_provider} fieldKey="sec_insurance_provider" onSave={handleFieldSave} />
            <Field label="Subscriber Name" value={lead.sec_subscriber_name} fieldKey="sec_subscriber_name" onSave={handleFieldSave} />
            <Field label="Member ID" value={lead.sec_member_id} fieldKey="sec_member_id" onSave={handleFieldSave} />
            <Field label="Group Number" value={lead.sec_group_number} fieldKey="sec_group_number" onSave={handleFieldSave} />
            <Field label="Subscriber Employer" value={lead.sec_subscriber_employer} fieldKey="sec_subscriber_employer" onSave={handleFieldSave} />
            <Field label="Subscriber DOB" value={lead.sec_subscriber_dob} fieldKey="sec_subscriber_dob" fieldType="date" onSave={handleFieldSave} />
            <Field label="Plan Type" value={lead.sec_plan_type} fieldKey="sec_plan_type" onSave={handleFieldSave} />
            <Field label="Provider Phone" value={lead.sec_provider_phone} fieldKey="sec_provider_phone" onSave={handleFieldSave} />
          </Section>

          {/* Manager / Approvals */}
          <Section icon={BadgeCheck} title="Manager / Approvals" defaultOpen={false} accent="slate">
            <p className="text-xs text-slate-400 mb-3 italic">VOB and PA approval fields are managed per-VOB record in the VOBs related list. Fields below are lead-level system metadata.</p>
            <Field label="Lead Record Type" value={lead.lead_record_type} fieldKey="lead_record_type" onSave={handleFieldSave} />
            <Field label="Ad Campaign" value={lead.ad_campaign_name} fieldKey="ad_campaign_name" onSave={handleFieldSave} />
            <Field label="Ad Group" value={lead.ad_group_assignment} fieldKey="ad_group_assignment" onSave={handleFieldSave} />
          </Section>

          {/* HFA / Finance */}
          <Section icon={DollarSign} title="HFA / Finance Details" defaultOpen={false} accent="amber">
            <Field label="Total Amount Collected" value={lead.total_amount_collected != null ? `$${lead.total_amount_collected}` : null} fieldKey="total_amount_collected" fieldType="number" prefix="$" onSave={handleFieldSave} />
            <Field label="Billing Account #" value={lead.billing_account_number} fieldKey="billing_account_number" onSave={handleFieldSave} />
            <Field label="Amount Collected" value={lead.amount_collected != null ? `$${lead.amount_collected}` : null} fieldKey="amount_collected" fieldType="number" prefix="$" onSave={handleFieldSave} />
            <Field label="Date Processed" value={lead.date_processed} fieldKey="date_processed" fieldType="date" onSave={handleFieldSave} />
            <Field label="Type of Payment" value={lead.type_of_payment} fieldKey="type_of_payment" fieldType="select" options={paymentTypeOptions} onSave={handleFieldSave} />
            <Field label="Processed By" value={resolveUserName(lead.processed_by_user_id)} fieldKey="processed_by_user_id" fieldType="select" options={teamMemberOptions} onSave={handleFieldSave} />
            <Field label="Funds Collected" value={lead.funds_collected != null ? `$${lead.funds_collected}` : null} fieldKey="funds_collected" fieldType="number" prefix="$" onSave={handleFieldSave} />
            <Field label="Additional Funds Collected" value={lead.additional_funds_collected != null ? `$${lead.additional_funds_collected}` : null} fieldKey="additional_funds_collected" fieldType="number" prefix="$" onSave={handleFieldSave} />
            <Field label="Additional Funds Date" value={lead.additional_funds_date} fieldKey="additional_funds_date" fieldType="date" onSave={handleFieldSave} />
            <Field label="Additional Funds By" value={resolveUserName(lead.additional_funds_by_user_id)} fieldKey="additional_funds_by_user_id" fieldType="select" options={teamMemberOptions} onSave={handleFieldSave} />
            <Field label="HFA Discussed for Flight/PR" value={lead.hfa_discussed_for_travel != null ? (lead.hfa_discussed_for_travel ? 'Yes' : 'No') : null} fieldKey="hfa_discussed_for_travel" fieldType="boolean" onSave={handleFieldSave} />
            <Field label="Ct HFA'd Travel" value={lead.cost_hfa_travel != null ? `$${lead.cost_hfa_travel}` : null} fieldKey="cost_hfa_travel" fieldType="number" prefix="$" onSave={handleFieldSave} />
            <Field label="Deductible" value={lead.deductible != null ? `$${lead.deductible}` : null} fieldKey="deductible" fieldType="number" prefix="$" onSave={handleFieldSave} />
            <Field label="Deductible Met" value={lead.deductible_met != null ? `$${lead.deductible_met}` : null} fieldKey="deductible_met" fieldType="number" prefix="$" onSave={handleFieldSave} />
            <Field label="Deductible Remaining" value={lead.deductible_remaining != null ? `$${lead.deductible_remaining}` : null} fieldKey="deductible_remaining" fieldType="number" prefix="$" onSave={handleFieldSave} />
            <Field label="Out of Pocket Max" value={lead.out_of_pocket_max != null ? `$${lead.out_of_pocket_max}` : null} fieldKey="out_of_pocket_max" fieldType="number" prefix="$" onSave={handleFieldSave} />
            <Field label="OOP Met" value={lead.oop_met != null ? `$${lead.oop_met}` : null} fieldKey="oop_met" fieldType="number" prefix="$" onSave={handleFieldSave} />
            <Field label="OOP Remaining" value={lead.oop_remaining != null ? `$${lead.oop_remaining}` : null} fieldKey="oop_remaining" fieldType="number" prefix="$" onSave={handleFieldSave} />
            <Field label="Coinsurance %" value={lead.coinsurance_percent != null ? `${lead.coinsurance_percent}%` : null} fieldKey="coinsurance_percent" fieldType="number" suffix="%" onSave={handleFieldSave} />
            <Field label="Copay" value={lead.copay != null ? `$${lead.copay}` : null} fieldKey="copay" fieldType="number" prefix="$" onSave={handleFieldSave} />
            <Field label="Financial Notes" value={lead.financial_notes} fieldKey="financial_notes" fieldType="textarea" onSave={handleFieldSave} />
          </Section>

          {/* Travel */}
          <Section icon={Plane} title="Travel" defaultOpen={false} accent="cyan">
            <Field label="Travel Type" value={lead.travel_type} fieldKey="travel_type" fieldType="select" options={travelTypeOptions} onSave={handleFieldSave} />
            <Field label="Airport Location" value={lead.airport_location} fieldKey="airport_location" onSave={handleFieldSave} />
            <Field label="Airline / Flight" value={lead.airline_flight} fieldKey="airline_flight" onSave={handleFieldSave} />
            <Field label="Flight Route" value={lead.flight_route} fieldKey="flight_route" onSave={handleFieldSave} />
            <Field label="Flight Cost" value={lead.flight_cost != null ? `$${lead.flight_cost}` : null} fieldKey="flight_cost" fieldType="number" onSave={handleFieldSave} />
            <Field label="Airline Name" value={lead.airline_name} fieldKey="airline_name" onSave={handleFieldSave} />
            <Field label="Flight Number" value={lead.flight_number} fieldKey="flight_number" onSave={handleFieldSave} />
            <Field label="Flight Confirmation" value={lead.flight_confirmation} fieldKey="flight_confirmation" onSave={handleFieldSave} />
            <Field label="Departure City/State" value={lead.departure_city_state} fieldKey="departure_city_state" onSave={handleFieldSave} />
            <Field label="Arrival City/State" value={lead.arrival_city_state} fieldKey="arrival_city_state" onSave={handleFieldSave} />
            <Field label="Departure Date/Time" value={lead.departure_datetime} fieldKey="departure_datetime" fieldType="date" onSave={handleFieldSave} />
            <Field label="Arrival Date/Time" value={lead.arrival_datetime} fieldKey="arrival_datetime" fieldType="date" onSave={handleFieldSave} />
            <Field label="Appearance Description" value={lead.appearance_description} fieldKey="appearance_description" fieldType="textarea" onSave={handleFieldSave} />
            <Field label="Travel Notes" value={lead.travel_notes} fieldKey="travel_notes" fieldType="textarea" onSave={handleFieldSave} />
          </Section>

          {/* Admit Alert */}
          <Section icon={MapPin} title="Admit Alert Details" defaultOpen={false} accent="emerald">
            <Field label="First Name Last Initial" value={lead.first_name_last_initial} fieldKey="first_name_last_initial" onSave={handleFieldSave} />
            <Field label="Admit Alert Facility" value={lead.admit_alert_facility} fieldKey="admit_alert_facility" onSave={handleFieldSave} />
            <Field label="Date of Commitment (DOC)" value={lead.date_of_commitment} fieldKey="date_of_commitment" fieldType="date" onSave={handleFieldSave} />
            <Field label="Projected Admit Date/Time" value={lead.projected_admit_datetime} fieldKey="projected_admit_datetime" fieldType="date" onSave={handleFieldSave} />
            <Field label="Projected LOC" value={lead.projected_loc} fieldKey="projected_loc" onSave={handleFieldSave} />
            <Field label="Committed Length of Stay" value={lead.committed_length_of_stay} fieldKey="committed_length_of_stay" onSave={handleFieldSave} />
            <Field label="Projected Discharge Plan" value={lead.projected_discharge_plan} fieldKey="projected_discharge_plan" fieldType="select" options={dischargePlanOptions} onSave={handleFieldSave} />
            <Field label="Discussed Treatment Plan" value={lead.discussed_treatment_plan} fieldKey="discussed_treatment_plan" onSave={handleFieldSave} />
            <Field label="How Pt Remaining Insured" value={lead.how_pt_remaining_insured} fieldKey="how_pt_remaining_insured" fieldType="select" options={insuranceOptions} onSave={handleFieldSave} />
            <Field label="Needs FMLA/COBRA" value={lead.needs_fmla_cobra} fieldKey="needs_fmla_cobra" fieldType="select" options={fmlaOptions} onSave={handleFieldSave} />
            <Field label="Special Notes" value={lead.special_notes} fieldKey="special_notes" fieldType="textarea" onSave={handleFieldSave} />
            <Field label="Medical Conditions" value={lead.medical_issues} fieldKey="medical_issues" fieldType="textarea" onSave={handleFieldSave} />
            <Field label="Psych Diagnosis" value={lead.psych_issues} fieldKey="psych_issues" fieldType="textarea" onSave={handleFieldSave} />
            <Field label="Current Medications" value={lead.current_medications} fieldKey="current_medications" fieldType="textarea" onSave={handleFieldSave} />
            <Field label="Substance Usage" value={lead.substance_usage} fieldKey="substance_usage" fieldType="textarea" onSave={handleFieldSave} />
            <Field label="Prior Treatment" value={lead.prior_treatment} fieldKey="prior_treatment" fieldType="textarea" onSave={handleFieldSave} />
            <Field label="Current Legal Issues" value={lead.current_legal_issues} fieldKey="current_legal_issues" fieldType="textarea" onSave={handleFieldSave} />
            <Field label="Admitted" value={lead.admitted ? 'Yes' : 'No'} fieldKey="admitted" fieldType="boolean" onSave={handleFieldSave} />
            <Field label="Did Pt Admit?" value={lead.did_pt_admit ? 'Yes' : 'No'} fieldKey="did_pt_admit" fieldType="boolean" onSave={handleFieldSave} />
          </Section>

          {/* Refer Out / INN Transfer */}
          <Section icon={ArrowRightLeft} title="Refer Out / INN Transfer" defaultOpen={false} accent="rose">
            <Field label="Is Refer Out" value={lead.is_refer_out != null ? (lead.is_refer_out ? 'Yes' : 'No') : null} fieldKey="is_refer_out" fieldType="boolean" onSave={handleFieldSave} />
            <Field label="Insurance Type" value={lead.refer_out_insurance_type} fieldKey="refer_out_insurance_type" onSave={handleFieldSave} />
            <Field label="Willing to Travel?" value={lead.willing_to_travel} fieldKey="willing_to_travel" fieldType="select" options={willingToTravelOptions} onSave={handleFieldSave} />
            <Field label="SA / MH" value={lead.sa_or_mh} fieldKey="sa_or_mh" fieldType="select" options={saMhOptions} onSave={handleFieldSave} />
            <Field label="Desired LOC" value={lead.desired_loc} fieldKey="desired_loc" onSave={handleFieldSave} />
            <Field label="Transferred To" value={lead.transferred_to} fieldKey="transferred_to" onSave={handleFieldSave} />
            <Field label="Refer Out Note" value={lead.refer_out_note} fieldKey="refer_out_note" fieldType="textarea" onSave={handleFieldSave} />
            <Field label="Reason for Refer Out" value={lead.reason_for_refer_out} fieldKey="reason_for_refer_out" fieldType="textarea" onSave={handleFieldSave} />
            <Field label="Referred To (Legacy)" value={lead.referred_to} fieldKey="referred_to" onSave={handleFieldSave} />
            <Field label="Facility Buckets" value={lead.facility_buckets} fieldKey="facility_buckets" onSave={handleFieldSave} />
          </Section>

          {/* Outbound Referral Detail */}
          <Section icon={ExternalLink} title="Outbound Referral Detail" defaultOpen={false} accent="rose">
            <Field label="Outbound Referral Organization" value={lead.outbound_referral_org} fieldKey="outbound_referral_org" onSave={handleFieldSave} />
            <Field label="Outbound Representative" value={lead.outbound_representative} fieldKey="outbound_representative" onSave={handleFieldSave} />
            <Field label="Outbound Referral Contact" value={lead.outbound_referral_contact} fieldKey="outbound_referral_contact" onSave={handleFieldSave} />
            <Field label="Step Down Referral Status" value={lead.step_down_referral_status} fieldKey="step_down_referral_status" fieldType="select" options={stepDownStatusOptions} onSave={handleFieldSave} />
            <Field label="Discharge Date" value={lead.discharge_date} fieldKey="discharge_date" fieldType="date" onSave={handleFieldSave} />
            <Field label="Discharge Location" value={lead.discharge_location} fieldKey="discharge_location" onSave={handleFieldSave} />
            <Field label="Discharge Type" value={lead.discharge_type} fieldKey="discharge_type" fieldType="select" options={dischargeTypeOptions} onSave={handleFieldSave} />
            <Field label="Alumni / Discharge Notes" value={lead.alumni_discharge_notes} fieldKey="alumni_discharge_notes" fieldType="textarea" onSave={handleFieldSave} />
          </Section>

          {/* Marketing Tracking */}
          <Section icon={Megaphone} title="Marketing Tracking" accent="slate">
            <Field label="Chat ID" value={lead.chat_id} fieldKey="chat_id" onSave={handleFieldSave} />
            <Field label="UTM Source" value={lead.utm_source} fieldKey="utm_source" onSave={handleFieldSave} />
            <Field label="UTM Medium" value={lead.utm_medium} fieldKey="utm_medium" onSave={handleFieldSave} />
            <Field label="UTM Campaign" value={lead.utm_campaign} fieldKey="utm_campaign" onSave={handleFieldSave} />
            <Field label="UTM Term" value={lead.utm_term} fieldKey="utm_term" onSave={handleFieldSave} />
            <Field label="UTM Content" value={lead.utm_content} fieldKey="utm_content" onSave={handleFieldSave} />
            <Field label="Campaign ID" value={lead.campid} fieldKey="campid" onSave={handleFieldSave} />
            <Field label="Ad Group ID" value={lead.adgid} fieldKey="adgid" onSave={handleFieldSave} />
            <Field label="Landing URL (CTM)" value={lead.landing_url_ctm} fieldKey="landing_url_ctm" onSave={handleFieldSave} />
            <Field label="Meta Chat URL" value={lead.meta_chat_url} fieldKey="meta_chat_url" onSave={handleFieldSave} />
            <Field label="Missed Call" value={lead.missed_call ? 'Yes' : 'No'} fieldKey="missed_call" fieldType="boolean" onSave={handleFieldSave} />
            <Field label="Last Missed Call" value={lead.last_missed_call_datetime} fieldKey="last_missed_call_datetime" fieldType="date" onSave={handleFieldSave} />
            <Field label="GCLID" value={lead.gclid} editable={false} />
            <Field label="Ad Campaign" value={lead.campaign_name} fieldKey="ad_campaign_name" onSave={handleFieldSave} />
            <Field label="Conversion Time" value={lead.conversion_time} fieldKey="conversion_time" fieldType="date" onSave={handleFieldSave} />
            <Field label="Upload Date/Time" value={lead.lead_created_at ? new Date(lead.lead_created_at).toLocaleString() : null} editable={false} />
          </Section>

          {/* Custom Fields */}
          <CustomFieldsSection fields={lead.custom_fields} onSave={handleCustomFieldsSave} />

          {/* System Info */}
          <Section icon={Info} title="System Information" defaultOpen={false} accent="slate">
            <Field label="Created By" value={resolveUserName(lead.created_by_user_id)} editable={false} />
            <Field label="Last Modified By" value={resolveUserName(lead.last_modified_by_user_id)} editable={false} />
            <Field label="Created At" value={lead.created_at ? new Date(lead.created_at).toLocaleString() : null} editable={false} />
            <Field label="Updated At" value={lead.updated_at ? new Date(lead.updated_at).toLocaleString() : null} editable={false} />
            <Field label="Probability (%)" value={`${probability}%`} editable={false} />
            <Field label="Lead ID" value={lead.lead_id} editable={false} />
            <Field label="CTM Call ID" value={lead.ctm_call_id} fieldKey="ctm_call_id" onSave={handleFieldSave} />
            <Field label="Company" value={lead.company} fieldKey="company" onSave={handleFieldSave} />
            <Field label="Lead Record Type" value={lead.lead_record_type} fieldKey="lead_record_type" onSave={handleFieldSave} />
          </Section>
        </div>

        {/* Right — Related List Quick Links */}
        <div className="space-y-4">
          <div className="rounded-2xl border-2 border-cyan-500/30 bg-navy-800/80 shadow-lg shadow-cyan-500/5 backdrop-blur-sm overflow-hidden">
            <div className="px-4 py-3 border-b border-navy-700/50 flex items-center gap-2">
              <ListChecks className="w-4 h-4 text-cyan-400" />
              <span className="text-sm font-semibold text-white">Related List Quick Links</span>
            </div>
            <div className="p-3 space-y-2">
              <RelatedListLink icon={Clipboard} label="Pre Screens" count={prescreens.length} accent="emerald" onClick={() => setShowPrescreenModal(true)} />
              <RelatedListLink icon={FileCheck} label="Pitch Notes" count={pitchNotes.length} accent="purple" onClick={() => setShowPitchNoteModal(true)} />
              <RelatedListLink icon={MapPin} label="MH Pre Screens" count={mhPrescreens.length} accent="cyan" onClick={() => setShowMhPrescreenModal(true)} />
              <RelatedListLink icon={CalendarCheck} label="Tasks" count={tasks.length} accent="cyan" />
              <RelatedListLink icon={ShieldCheck} label="VOBs" count={vobs.length} accent="emerald" />
              <RelatedListLink icon={Files} label="Files" count={leadFiles.length} accent="rose" />
              <RelatedListLink icon={FileText} label="Notes" count={notes.length} accent="cyan" />
            </div>
          </div>

          {/* Admit Readiness Checklist */}
          <AdmitReadinessPanel leadId={lead.id} />

          {/* Tasks panel */}
          <div className="rounded-2xl border-2 border-cyan-500/30 bg-navy-800/80 shadow-lg shadow-cyan-500/5 backdrop-blur-sm overflow-hidden">
            <div className="px-4 py-3 border-b border-navy-700/50 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <CalendarCheck className="w-4 h-4 text-cyan-400" />
                <span className="text-sm font-semibold text-white">Tasks</span>
                <span className="text-[11px] text-gray-400">({tasks.length})</span>
              </div>
              <button
                onClick={() => setShowNewTask(true)}
                className="text-cyan-400 hover:text-cyan-300"
                title="New Task"
              >
                <Plus className="w-4 h-4" />
              </button>
            </div>
            <div className="p-3 max-h-[280px] overflow-y-auto">
              {tasks.length === 0 ? (
                <p className="text-xs text-gray-500 text-center py-4">
                  No tasks yet. Click + to add one.
                </p>
              ) : (
                <ul className="space-y-2">
                  {tasks.slice(0, 8).map((t) => {
                    const overdue = t.due_date && new Date(t.due_date) < new Date() && t.status !== 'done'
                    return (
                      <li
                        key={t.id}
                        className="px-2 py-1.5 rounded-md bg-navy-900/40 border border-navy-700/50 text-xs flex items-start gap-2"
                      >
                        <button
                          onClick={() => handleToggleTask(t)}
                          title={t.status === 'done' ? 'Mark active' : 'Mark done'}
                          className="mt-0.5 shrink-0"
                        >
                          <CheckCircle2
                            className={`w-3.5 h-3.5 transition-colors ${
                              t.status === 'done' ? 'text-emerald-400' : 'text-gray-500 hover:text-emerald-400'
                            }`}
                          />
                        </button>
                        <div className="flex-1 min-w-0">
                          <p className={`text-white truncate ${t.status === 'done' ? 'line-through text-gray-500' : ''}`}>
                            {t.task_text}
                          </p>
                          {t.due_date && (
                            <p className={`text-[10px] mt-0.5 ${overdue ? 'text-rose-400' : 'text-gray-500'}`}>
                              Due {new Date(t.due_date).toLocaleDateString()}
                              {overdue && ' (overdue)'}
                            </p>
                          )}
                        </div>
                        {t.priority && (
                          <span
                            className={`text-[9px] px-1.5 py-0.5 rounded-full uppercase font-medium ${
                              t.priority === 'high'
                                ? 'bg-rose-500/20 text-rose-300'
                                : t.priority === 'medium'
                                ? 'bg-cyan-500/20 text-cyan-300'
                                : 'bg-gray-500/20 text-gray-400'
                            }`}
                          >
                            {t.priority}
                          </span>
                        )}
                      </li>
                    )
                  })}
                </ul>
              )}
            </div>
          </div>

          {/* VOBs panel */}
          <div className="rounded-2xl border-2 border-emerald-500/30 bg-navy-800/80 shadow-lg shadow-emerald-500/10 backdrop-blur-sm overflow-hidden">
            <div className="px-4 py-3 border-b border-navy-700/50 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-4 h-4 text-emerald-400" />
                <span className="text-sm font-semibold text-white">VOBs</span>
                <span className="text-[11px] text-gray-400">({vobs.length})</span>
              </div>
              <button
                onClick={() => setShowNewVOB(true)}
                className="text-emerald-400 hover:text-emerald-300"
                title="Create VOB"
              >
                <Plus className="w-4 h-4" />
              </button>
            </div>
            <div className="p-3 max-h-[340px] overflow-y-auto">
              {vobs.length === 0 ? (
                <p className="text-xs text-gray-500 text-center py-4">
                  No VOB records. Click + to create one.
                </p>
              ) : (
                <ul className="space-y-2">
                  {vobs.map((v) => (
                    <VOBCard
                      key={v.id}
                      vob={v}
                      resolveUserName={resolveUserName}
                      teamMemberOptions={teamMemberOptions}
                      onUpdate={handleUpdateVOB}
                      onDelete={handleDeleteVOB}
                    />
                  ))}
                </ul>
              )}
            </div>
          </div>

          {/* Files panel */}
          <div className="rounded-2xl border-2 border-rose-500/30 bg-navy-800/80 shadow-lg shadow-rose-500/10 backdrop-blur-sm overflow-hidden">
            <div className="px-4 py-3 border-b border-navy-700/50 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Files className="w-4 h-4 text-rose-400" />
                <span className="text-sm font-semibold text-white">Files</span>
                <span className="text-[11px] text-gray-400">({leadFiles.length})</span>
              </div>
              <label className="text-rose-400 hover:text-rose-300 cursor-pointer" title="Upload File">
                <Plus className="w-4 h-4" />
                <input type="file" className="hidden" onChange={handleFileUpload} disabled={uploadingFile} />
              </label>
            </div>
            <div className="p-3 max-h-[240px] overflow-y-auto">
              {uploadingFile && <p className="text-xs text-cyan-400 animate-pulse mb-2">Uploading…</p>}
              {leadFiles.length === 0 && !uploadingFile ? (
                <p className="text-xs text-gray-500 text-center py-4">No files. Click + to upload.</p>
              ) : (
                <ul className="space-y-2">
                  {leadFiles.map((f) => (
                    <li key={f.id} className="px-2 py-1.5 rounded-md bg-navy-900/40 border border-navy-700/50 text-xs flex items-center gap-2 group">
                      <div className="flex-1 min-w-0">
                        {f.download_url ? (
                          <a href={f.download_url} target="_blank" rel="noopener noreferrer" className="text-white hover:text-cyan-400 truncate block">{f.file_name}</a>
                        ) : (
                          <span className="text-white truncate block">{f.file_name}</span>
                        )}
                        <span className="text-[10px] text-gray-500">
                          {f.file_size ? `${(f.file_size / 1024).toFixed(0)} KB` : ''} {f.uploaded_by_name ? `• ${f.uploaded_by_name}` : ''}
                        </span>
                      </div>
                      <button onClick={() => handleFileDelete(f.id)} className="opacity-0 group-hover:opacity-100 text-gray-600 hover:text-rose-400 shrink-0">
                        <Trash2 className="w-3 h-3" />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          {/* Pre Screens panel */}
          {prescreens.length > 0 && (
            <TypedNotePanel
              icon={Clipboard}
              title="Pre Screens"
              accent="emerald"
              notes={prescreens}
              onAdd={() => setShowPrescreenModal(true)}
            />
          )}

          {/* Pitch Notes panel */}
          {pitchNotes.length > 0 && (
            <TypedNotePanel
              icon={FileCheck}
              title="Pitch Notes"
              accent="purple"
              notes={pitchNotes}
              onAdd={() => setShowPitchNoteModal(true)}
            />
          )}

          {/* MH Pre Screens panel */}
          {mhPrescreens.length > 0 && (
            <TypedNotePanel
              icon={MapPin}
              title="MH Pre Screens"
              accent="cyan"
              notes={mhPrescreens}
              onAdd={() => setShowMhPrescreenModal(true)}
            />
          )}

          {/* Notes preview */}
          <div className="rounded-2xl border-2 border-navy-700/50 bg-navy-800/80 shadow-lg backdrop-blur-sm overflow-hidden">
            <div className="px-4 py-3 border-b border-navy-700/50 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <FileText className="w-4 h-4 text-cyan-400" />
                <span className="text-sm font-semibold text-white">Notes</span>
              </div>
              <span className="text-[11px] text-gray-400">({notes.length})</span>
            </div>
            <div className="p-3">
              {notes.length === 0 ? (
                <p className="text-xs text-gray-500 text-center py-2">No notes yet.</p>
              ) : (
                <ul className="space-y-2">
                  {notes.slice(0, 3).map((n) => (
                    <li key={n.id} className="text-xs text-gray-300 line-clamp-2">
                      {n.content}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          {/* Field History */}
          <div className="rounded-2xl border-2 border-navy-700/50 bg-navy-800/80 shadow-lg backdrop-blur-sm overflow-hidden">
            <div className="px-4 py-3 border-b border-navy-700/50 flex items-center gap-2">
              <History className="w-4 h-4 text-slate-400" />
              <span className="text-sm font-semibold text-white">Field History</span>
              <span className="text-[11px] text-gray-400">({fieldHistory.length})</span>
            </div>
            <div className="p-3 max-h-[300px] overflow-y-auto">
              {fieldHistoryLoading ? (
                <p className="text-xs text-gray-500 text-center py-4">Loading…</p>
              ) : fieldHistory.length === 0 ? (
                <p className="text-xs text-gray-500 text-center py-4">No field changes recorded.</p>
              ) : (
                <ul className="space-y-2">
                  {fieldHistory.slice(0, 20).map((h, i) => (
                    <li key={i} className="px-2 py-1.5 rounded-md bg-navy-900/40 border border-navy-700/50 text-xs">
                      <div className="flex items-center justify-between mb-0.5">
                        <span className="text-white font-medium">{h.field.replace(/_/g, ' ')}</span>
                        <span className="text-[10px] text-gray-500">{new Date(h.timestamp).toLocaleDateString()}</span>
                      </div>
                      <div className="text-[10px] text-gray-400">
                        {h.old_value && <span className="line-through text-gray-600 mr-1">{h.old_value}</span>}
                        {h.new_value && <span className="text-emerald-300">{h.new_value}</span>}
                      </div>
                      {h.user_name && <p className="text-[10px] text-gray-500 mt-0.5">by {h.user_name}</p>}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </div>
      </div>

      {showPrescreenModal && (
        <NoteModal
          title="New Pre-Screen"
          icon={Clipboard}
          accent="emerald"
          placeholder="Enter pre-screen notes: substances, prior treatment, medical/psych history, legal issues..."
          onClose={() => setShowPrescreenModal(false)}
          onSave={handleCreatePrescreen}
        />
      )}
      {showPitchNoteModal && (
        <NoteModal
          title="New Pitch Note"
          icon={FileCheck}
          accent="purple"
          placeholder="Pitch details: facility recommendation, talking points, objections addressed..."
          onClose={() => setShowPitchNoteModal(false)}
          onSave={handleCreatePitchNote}
        />
      )}
      {showMhPrescreenModal && (
        <NoteModal
          title="New MH Pre-Screen"
          icon={MapPin}
          accent="cyan"
          placeholder="Mental health pre-screen: psych diagnosis, medications, suicidal ideation, self-harm history, psychiatric hospitalizations..."
          onClose={() => setShowMhPrescreenModal(false)}
          onSave={handleCreateMhPrescreen}
        />
      )}
      {showSmsModal && (
        <SmsModal
          phone={lead.contact_phone || ''}
          onClose={() => setShowSmsModal(false)}
          onSend={handleSendSms}
        />
      )}
      {showEmailModal && (
        <EmailComposeModal
          email={lead.contact_email || ''}
          leadName={lead.contact_name || lead.patient_name || ''}
          onClose={() => setShowEmailModal(false)}
          onSend={handleSendEmail}
        />
      )}
      {showNewTask && <NewTaskModal onClose={() => setShowNewTask(false)} onCreate={handleCreateTask} />}
      {showNewVOB && (
        <NewVOBModal
          defaults={{
            insurance_provider: lead.insurance_name || lead.insurance_picklist || undefined,
            member_id: lead.policy_number || undefined,
            facility_name: lead.facility_name || undefined,
            deductible: lead.deductible ?? undefined,
            out_of_pocket_max: lead.out_of_pocket_max ?? undefined,
            coinsurance_percent: lead.coinsurance_percent ?? undefined,
          }}
          onClose={() => setShowNewVOB(false)}
          onCreate={handleCreateVOB}
        />
      )}
    </CRMLayout>
  )
}

// ---------------------------------------------------------------------------

const VOBCard = ({
  vob: v,
  resolveUserName,
  teamMemberOptions,
  onUpdate,
  onDelete,
}: {
  vob: VOBRecord
  resolveUserName: (userId: number | null | undefined) => string
  teamMemberOptions: { value: string; label: string }[]
  onUpdate: (vobId: string, data: any) => Promise<void>
  onDelete: (vobId: string) => void
}) => {
  const [expanded, setExpanded] = useState(false)
  const [saving, setSaving] = useState(false)
  const [draft, setDraft] = useState({
    status: v.status,
    pa_approval_status: v.pa_approval_status || '',
    pa_reviewed_by_user_id: v.pa_reviewed_by_user_id != null ? String(v.pa_reviewed_by_user_id) : '',
    pa_approval_notes: v.pa_approval_notes || '',
    program: v.program || '',
    minimum_amount_needed: v.minimum_amount_needed != null ? String(v.minimum_amount_needed) : '',
    file_priority: v.file_priority || '',
    loss_qa: v.loss_qa ?? false,
    loss_review_by_user_id: v.loss_review_by_user_id != null ? String(v.loss_review_by_user_id) : '',
    notes: v.notes || '',
    submit_to_google: v.submit_to_google ?? false,
  })

  const saveEdits = async () => {
    setSaving(true)
    try {
      const num = (s: string) => (s === '' ? undefined : Number(s))
      await onUpdate(v.id, {
        status: draft.status,
        pa_approval_status: draft.pa_approval_status || undefined,
        pa_reviewed_by_user_id: num(draft.pa_reviewed_by_user_id),
        pa_approval_notes: draft.pa_approval_notes || undefined,
        program: draft.program || undefined,
        minimum_amount_needed: num(draft.minimum_amount_needed),
        file_priority: draft.file_priority || undefined,
        loss_qa: draft.loss_qa,
        loss_review_by_user_id: num(draft.loss_review_by_user_id),
        notes: draft.notes || undefined,
        submit_to_google: draft.submit_to_google,
      })
      setExpanded(false)
    } finally {
      setSaving(false)
    }
  }

  const statusColor =
    v.status === 'complete'
      ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
      : v.status === 'denied'
      ? 'bg-rose-500/20 text-rose-300 border-rose-500/40'
      : v.status === 'pending_approval'
      ? 'bg-cyan-500/20 text-cyan-300 border-cyan-500/50'
      : v.status === 'expired'
      ? 'bg-gray-500/20 text-gray-400 border-gray-500/40'
      : 'bg-cyan-500/20 text-cyan-300 border-cyan-500/40'

  const MiniSelect = ({ label, value, onChange, children }: { label: string; value: string; onChange: (v: string) => void; children: React.ReactNode }) => (
    <div>
      <label className="text-[10px] uppercase tracking-wider text-gray-500">{label}</label>
      <select value={value} onChange={(e) => onChange(e.target.value)} className="mt-0.5 w-full px-2 py-1 rounded bg-navy-900/70 border border-navy-700/50 text-white text-[11px] focus:outline-none focus:border-emerald-500/50">
        {children}
      </select>
    </div>
  )

  const MiniInput = ({ label, value, onChange, type = 'text' }: { label: string; value: string; onChange: (v: string) => void; type?: string }) => (
    <div>
      <label className="text-[10px] uppercase tracking-wider text-gray-500">{label}</label>
      <input type={type} value={value} onChange={(e) => onChange(e.target.value)} className="mt-0.5 w-full px-2 py-1 rounded bg-navy-900/70 border border-navy-700/50 text-white text-[11px] focus:outline-none focus:border-emerald-500/50" />
    </div>
  )

  return (
    <li className="px-3 py-2 rounded-md bg-navy-900/40 border border-navy-700/50 text-xs">
      <div className="flex items-center justify-between mb-1.5">
        <span className={`px-2 py-0.5 rounded-full border font-medium uppercase text-[9px] ${statusColor}`}>
          {v.status.replace('_', ' ')}
        </span>
        <div className="flex items-center gap-1">
          <button onClick={() => setExpanded(!expanded)} title="Edit VOB" className="text-gray-500 hover:text-cyan-400">
            <Edit className="w-3.5 h-3.5" />
          </button>
          {v.status !== 'complete' && v.status !== 'denied' && (
            <button onClick={() => onUpdate(v.id, { status: 'complete', approved: true })} title="Mark Complete" className="text-emerald-400 hover:text-emerald-300">
              <CheckCircle2 className="w-3.5 h-3.5" />
            </button>
          )}
          <button onClick={() => onDelete(v.id)} title="Delete" className="text-gray-500 hover:text-rose-400">
            <Trash2 className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
      <p className="text-white font-medium truncate">{v.insurance_provider || '(no provider)'}</p>
      <div className="text-[10px] text-gray-400 mt-0.5 flex flex-wrap gap-x-2">
        {v.member_id && <span>ID: {v.member_id}</span>}
        {v.deductible != null && <span>Ded: ${v.deductible}</span>}
        {v.out_of_pocket_max != null && <span>OOP: ${v.out_of_pocket_max}</span>}
        {v.coinsurance_percent != null && <span>{v.coinsurance_percent}% coins</span>}
      </div>
      {(v.pa_approval_status || v.program || v.file_priority || v.loss_qa) && (
        <div className="text-[10px] text-gray-400 mt-0.5 flex flex-wrap gap-x-2">
          {v.pa_approval_status && <span>PA: {v.pa_approval_status}</span>}
          {v.pa_reviewed_by_user_id && <span>Reviewed: {resolveUserName(v.pa_reviewed_by_user_id)}</span>}
          {v.program && <span>Program: {v.program}</span>}
          {v.file_priority && <span>Priority: {v.file_priority}</span>}
          {v.minimum_amount_needed != null && <span>Min: ${v.minimum_amount_needed}</span>}
          {v.loss_qa && <span className="text-amber-400">Loss QA</span>}
          {v.loss_review_by_user_id && <span>Loss Review: {resolveUserName(v.loss_review_by_user_id)}</span>}
        </div>
      )}
      <div className="text-[10px] text-gray-500 mt-0.5">
        {new Date(v.created_at).toLocaleDateString()}
        {v.submit_to_google && <span className="ml-2 text-emerald-400">• Submit to Google</span>}
      </div>

      {/* Inline edit panel */}
      {expanded && (
        <div className="mt-2 pt-2 border-t border-navy-700/40 space-y-2">
          <div className="grid grid-cols-2 gap-2">
            <MiniSelect label="Status" value={draft.status} onChange={(s: string) => setDraft({ ...draft, status: s as typeof draft.status })}>
              <option value="working">Working</option>
              <option value="pending_approval">Pending Approval</option>
              <option value="complete">Complete</option>
              <option value="denied">Denied</option>
              <option value="expired">Expired</option>
            </MiniSelect>
            <MiniSelect label="PA Approval" value={draft.pa_approval_status} onChange={(s) => setDraft({ ...draft, pa_approval_status: s })}>
              <option value="">—</option>
              <option value="pending">Pending</option>
              <option value="approved">Approved</option>
              <option value="denied">Denied</option>
            </MiniSelect>
            <MiniSelect label="PA Reviewed By" value={draft.pa_reviewed_by_user_id} onChange={(s) => setDraft({ ...draft, pa_reviewed_by_user_id: s })}>
              <option value="">—</option>
              {teamMemberOptions.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </MiniSelect>
            <MiniSelect label="File Priority" value={draft.file_priority} onChange={(s) => setDraft({ ...draft, file_priority: s })}>
              <option value="">—</option>
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
              <option value="urgent">Urgent</option>
            </MiniSelect>
            <MiniInput label="Program" value={draft.program} onChange={(s) => setDraft({ ...draft, program: s })} />
            <MiniInput label="Min Amount" value={draft.minimum_amount_needed} onChange={(s) => setDraft({ ...draft, minimum_amount_needed: s })} type="number" />
            <MiniSelect label="Loss Review By" value={draft.loss_review_by_user_id} onChange={(s) => setDraft({ ...draft, loss_review_by_user_id: s })}>
              <option value="">—</option>
              {teamMemberOptions.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </MiniSelect>
            <div className="flex items-end gap-3 pb-0.5">
              <label className="flex items-center gap-1.5 text-[10px] text-gray-400 cursor-pointer">
                <input type="checkbox" checked={draft.loss_qa} onChange={(e) => setDraft({ ...draft, loss_qa: e.target.checked })} className="rounded border-navy-600 bg-navy-900 text-emerald-500 focus:ring-emerald-500/30 w-3.5 h-3.5" />
                Loss QA
              </label>
              <label className="flex items-center gap-1.5 text-[10px] text-gray-400 cursor-pointer">
                <input type="checkbox" checked={draft.submit_to_google} onChange={(e) => setDraft({ ...draft, submit_to_google: e.target.checked })} className="rounded border-navy-600 bg-navy-900 text-emerald-500 focus:ring-emerald-500/30 w-3.5 h-3.5" />
                Submit to Google
              </label>
            </div>
          </div>
          <div>
            <label className="text-[10px] uppercase tracking-wider text-gray-500">PA Notes</label>
            <textarea value={draft.pa_approval_notes} onChange={(e) => setDraft({ ...draft, pa_approval_notes: e.target.value })} rows={2} className="mt-0.5 w-full px-2 py-1 rounded bg-navy-900/70 border border-navy-700/50 text-white text-[11px] focus:outline-none focus:border-emerald-500/50 resize-none" />
          </div>
          <div>
            <label className="text-[10px] uppercase tracking-wider text-gray-500">Notes</label>
            <textarea value={draft.notes} onChange={(e) => setDraft({ ...draft, notes: e.target.value })} rows={2} className="mt-0.5 w-full px-2 py-1 rounded bg-navy-900/70 border border-navy-700/50 text-white text-[11px] focus:outline-none focus:border-emerald-500/50 resize-none" />
          </div>
          <div className="flex justify-end gap-1.5">
            <button onClick={() => setExpanded(false)} className="px-2 py-1 rounded text-[11px] text-gray-400 hover:text-white hover:bg-navy-700/50">Cancel</button>
            <button onClick={saveEdits} disabled={saving} className="px-2.5 py-1 rounded bg-emerald-500 text-white text-[11px] font-medium hover:bg-emerald-600 disabled:opacity-40">
              {saving ? '…' : 'Save'}
            </button>
          </div>
        </div>
      )}
    </li>
  )
}

// ---------------------------------------------------------------------------

const NewTaskModal = ({
  onClose,
  onCreate,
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
    if (!text.trim()) {
      setError('Task description is required')
      return
    }
    setSaving(true)
    setError(null)
    try {
      await onCreate({
        task_text: text.trim(),
        priority: priority || undefined,
        due_date: dueDate || undefined,
      })
    } catch (e: any) {
      setError(e?.message || 'Failed to create task')
      setSaving(false)
    }
  }

  return (
    <div
      onClick={() => !saving && onClose()}
      className="fixed inset-0 z-[100] flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-md rounded-2xl border-2 border-cyan-500/30 bg-navy-800/50 shadow-2xl shadow-cyan-500/20"
      >
        <div className="px-5 py-4 border-b border-navy-700/50 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-cyan-500/20 border border-cyan-500/30 flex items-center justify-center">
              <ListChecks className="w-4 h-4 text-cyan-400" />
            </div>
            <h3 className="text-sm font-bold text-white">New Task</h3>
          </div>
          <button onClick={onClose} className="text-gray-400 hover:text-white">✕</button>
        </div>

        <div className="p-5 space-y-4">
          <div>
            <label className="text-[11px] uppercase tracking-wider text-gray-400">
              Task <span className="text-rose-400">*</span>
            </label>
            <input
              autoFocus
              value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && submit()}
              placeholder="e.g. Follow up on VOB"
              className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-cyan-500/40 focus:ring-2 focus:ring-cyan-500/50 transition-all"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-[11px] uppercase tracking-wider text-gray-400">Priority</label>
              <select
                value={priority}
                onChange={(e) => setPriority(e.target.value as any)}
                className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm focus:outline-none focus:border-cyan-500/40"
              >
                <option value="">—</option>
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
              </select>
            </div>
            <div>
              <label className="text-[11px] uppercase tracking-wider text-gray-400">Due Date</label>
              <input
                type="date"
                value={dueDate}
                onChange={(e) => setDueDate(e.target.value)}
                className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm focus:outline-none focus:border-cyan-500/40"
              />
            </div>
          </div>
          {error && (
            <div className="px-3 py-2 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs">
              {error}
            </div>
          )}
        </div>

        <div className="px-5 py-4 border-t border-navy-700/50 flex items-center justify-end gap-2">
          <button
            onClick={onClose}
            disabled={saving}
            className="px-4 py-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-navy-700/50 text-sm disabled:opacity-40"
          >
            Cancel
          </button>
          <button
            onClick={submit}
            disabled={saving}
            className="px-4 py-1.5 rounded-lg bg-cyan-500 text-white text-sm font-medium hover:bg-cyan-600 transition-colors disabled:opacity-40 disabled:cursor-not-allowed flex items-center gap-1.5"
          >
            {saving ? 'Creating…' : <><Plus className="w-4 h-4" /> Create Task</>}
          </button>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------

const NewVOBModal = ({
  onClose,
  onCreate,
  defaults,
}: {
  onClose: () => void
  onCreate: (data: any) => Promise<void>
  defaults: {
    insurance_provider?: string
    member_id?: string
    facility_name?: string
    deductible?: number
    out_of_pocket_max?: number
    coinsurance_percent?: number
  }
}) => {
  const [form, setForm] = useState({
    insurance_provider: defaults.insurance_provider || '',
    member_id: defaults.member_id || '',
    plan_type: '',
    status: 'working' as 'working' | 'complete' | 'denied' | 'pending_approval',
    facility_name: defaults.facility_name || '',
    deductible: defaults.deductible != null ? String(defaults.deductible) : '',
    deductible_met: '',
    out_of_pocket_max: defaults.out_of_pocket_max != null ? String(defaults.out_of_pocket_max) : '',
    oop_met: '',
    coinsurance_percent: defaults.coinsurance_percent != null ? String(defaults.coinsurance_percent) : '',
    copay: '',
    notes: '',
    pa_approval_status: '',
    pa_approval_notes: '',
    program: '',
    minimum_amount_needed: '',
    file_priority: '',
  })
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async () => {
    setSaving(true)
    setError(null)
    try {
      const num = (v: string) => (v === '' ? undefined : Number(v))
      await onCreate({
        insurance_provider: form.insurance_provider.trim() || undefined,
        member_id: form.member_id.trim() || undefined,
        plan_type: form.plan_type.trim() || undefined,
        status: form.status,
        facility_name: form.facility_name.trim() || undefined,
        deductible: num(form.deductible),
        deductible_met: num(form.deductible_met),
        out_of_pocket_max: num(form.out_of_pocket_max),
        oop_met: num(form.oop_met),
        coinsurance_percent: num(form.coinsurance_percent),
        copay: num(form.copay),
        notes: form.notes.trim() || undefined,
        pa_approval_status: form.pa_approval_status.trim() || undefined,
        pa_approval_notes: form.pa_approval_notes.trim() || undefined,
        program: form.program.trim() || undefined,
        minimum_amount_needed: num(form.minimum_amount_needed),
        file_priority: form.file_priority.trim() || undefined,
      })
    } catch (e: any) {
      setError(e?.message || 'Failed to create VOB')
      setSaving(false)
    }
  }

  const InputField = ({
    label,
    value,
    onChange,
    type = 'text',
    placeholder,
  }: {
    label: string
    value: string
    onChange: (v: string) => void
    type?: string
    placeholder?: string
  }) => (
    <div>
      <label className="text-[11px] uppercase tracking-wider text-gray-400">{label}</label>
      <input
        type={type}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-emerald-500/50 focus:ring-2 focus:ring-emerald-500/20 transition-all"
      />
    </div>
  )

  return (
    <div
      onClick={() => !saving && onClose()}
      className="fixed inset-0 z-[100] flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-2xl rounded-2xl border-2 border-emerald-500/30 bg-navy-800/50 shadow-2xl shadow-emerald-500/20 max-h-[90vh] overflow-y-auto"
      >
        <div className="px-5 py-4 border-b border-navy-700/50 flex items-center justify-between sticky top-0 bg-navy-900/95 backdrop-blur-sm z-10">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center">
              <ShieldCheck className="w-4 h-4 text-emerald-400" />
            </div>
            <div>
              <p className="text-[10px] uppercase tracking-wider text-emerald-300">New VOB</p>
              <h3 className="text-sm font-bold text-white">Verification of Benefits</h3>
            </div>
          </div>
          <button onClick={onClose} className="text-gray-400 hover:text-white">✕</button>
        </div>

        <div className="p-5 space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <InputField
              label="Insurance Provider"
              value={form.insurance_provider}
              onChange={(v) => setForm({ ...form, insurance_provider: v })}
              placeholder="e.g. BCBS"
            />
            <InputField
              label="Member ID"
              value={form.member_id}
              onChange={(v) => setForm({ ...form, member_id: v })}
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <InputField
              label="Plan Type"
              value={form.plan_type}
              onChange={(v) => setForm({ ...form, plan_type: v })}
              placeholder="PPO, HMO, etc."
            />
            <div>
              <label className="text-[11px] uppercase tracking-wider text-gray-400">Status</label>
              <select
                value={form.status}
                onChange={(e) => setForm({ ...form, status: e.target.value as any })}
                className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm focus:outline-none focus:border-emerald-500/50"
              >
                <option value="working">Working</option>
                <option value="pending_approval">Pending Approval</option>
                <option value="complete">Complete</option>
                <option value="denied">Denied</option>
              </select>
            </div>
          </div>

          <InputField
            label="Facility"
            value={form.facility_name}
            onChange={(v) => setForm({ ...form, facility_name: v })}
          />

          <div>
            <p className="text-[11px] uppercase tracking-wider text-gray-400 mb-2">Financials</p>
            <div className="grid grid-cols-3 gap-3">
              <InputField
                label="Deductible"
                value={form.deductible}
                onChange={(v) => setForm({ ...form, deductible: v })}
                type="number"
              />
              <InputField
                label="Deductible Met"
                value={form.deductible_met}
                onChange={(v) => setForm({ ...form, deductible_met: v })}
                type="number"
              />
              <InputField
                label="Copay"
                value={form.copay}
                onChange={(v) => setForm({ ...form, copay: v })}
                type="number"
              />
              <InputField
                label="OOP Max"
                value={form.out_of_pocket_max}
                onChange={(v) => setForm({ ...form, out_of_pocket_max: v })}
                type="number"
              />
              <InputField
                label="OOP Met"
                value={form.oop_met}
                onChange={(v) => setForm({ ...form, oop_met: v })}
                type="number"
              />
              <InputField
                label="Coinsurance %"
                value={form.coinsurance_percent}
                onChange={(v) => setForm({ ...form, coinsurance_percent: v })}
                type="number"
              />
            </div>
          </div>

          <div>
            <label className="text-[11px] uppercase tracking-wider text-gray-400">Notes</label>
            <textarea
              value={form.notes}
              onChange={(e) => setForm({ ...form, notes: e.target.value })}
              rows={3}
              placeholder="Benefits, exclusions, authorizations, etc."
              className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-emerald-500/50 focus:ring-2 focus:ring-emerald-500/20 transition-all resize-none"
            />
          </div>

          <div>
            <p className="text-[11px] uppercase tracking-wider text-gray-400 mb-2">Manager / Approval</p>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-[11px] uppercase tracking-wider text-gray-400">PA Approval Status</label>
                <select
                  value={form.pa_approval_status}
                  onChange={(e) => setForm({ ...form, pa_approval_status: e.target.value })}
                  className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm focus:outline-none focus:border-emerald-500/50"
                >
                  <option value="">-- None --</option>
                  <option value="pending">Pending</option>
                  <option value="approved">Approved</option>
                  <option value="denied">Denied</option>
                </select>
              </div>
              <div>
                <label className="text-[11px] uppercase tracking-wider text-gray-400">File Priority</label>
                <select
                  value={form.file_priority}
                  onChange={(e) => setForm({ ...form, file_priority: e.target.value })}
                  className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm focus:outline-none focus:border-emerald-500/50"
                >
                  <option value="">-- None --</option>
                  <option value="low">Low</option>
                  <option value="medium">Medium</option>
                  <option value="high">High</option>
                  <option value="urgent">Urgent</option>
                </select>
              </div>
              <InputField
                label="Program"
                value={form.program}
                onChange={(v) => setForm({ ...form, program: v })}
              />
              <InputField
                label="Min Amount Needed"
                value={form.minimum_amount_needed}
                onChange={(v) => setForm({ ...form, minimum_amount_needed: v })}
                type="number"
              />
            </div>
            <div className="mt-2">
              <label className="text-[11px] uppercase tracking-wider text-gray-400">PA Approval Notes</label>
              <textarea
                value={form.pa_approval_notes}
                onChange={(e) => setForm({ ...form, pa_approval_notes: e.target.value })}
                rows={2}
                placeholder="Prior authorization notes..."
                className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-emerald-500/50 focus:ring-2 focus:ring-emerald-500/20 transition-all resize-none"
              />
            </div>
          </div>

          {error && (
            <div className="px-3 py-2 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs">
              {error}
            </div>
          )}
        </div>

        <div className="px-5 py-4 border-t border-navy-700/50 flex items-center justify-end gap-2 sticky bottom-0 bg-navy-900/95 backdrop-blur-sm">
          <button
            onClick={onClose}
            disabled={saving}
            className="px-4 py-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-navy-700/50 text-sm disabled:opacity-40"
          >
            Cancel
          </button>
          <button
            onClick={submit}
            disabled={saving}
            className="px-4 py-1.5 rounded-lg bg-emerald-500 text-white text-sm font-medium hover:bg-emerald-600 transition-colors disabled:opacity-40 disabled:cursor-not-allowed flex items-center gap-1.5"
          >
            {saving ? 'Creating…' : <><ShieldCheck className="w-4 h-4" /> Create VOB</>}
          </button>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------

const SmsModal = ({
  phone,
  onClose,
  onSend,
}: {
  phone: string
  onClose: () => void
  onSend: (message: string) => Promise<void>
}) => {
  const [message, setMessage] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async () => {
    setSending(true)
    setError(null)
    try {
      await onSend(message)
    } catch (e: any) {
      setError(e?.message || 'Failed to send SMS')
      setSending(false)
    }
  }

  return (
    <div onClick={() => !sending && onClose()} className="fixed inset-0 z-[100] flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
      <div onClick={(e) => e.stopPropagation()} className="w-full max-w-md rounded-2xl border-2 border-emerald-500/30 bg-navy-800/50 shadow-2xl shadow-emerald-500/20">
        <div className="px-5 py-4 border-b border-navy-700/50 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center">
              <MessageSquare className="w-4 h-4 text-emerald-400" />
            </div>
            <div>
              <p className="text-[10px] uppercase tracking-wider text-emerald-300">Send SMS</p>
              <h3 className="text-sm font-bold text-white">{phone || 'No phone on file'}</h3>
            </div>
          </div>
          <button onClick={onClose} className="text-gray-400 hover:text-white">✕</button>
        </div>
        <div className="p-5 space-y-3">
          <textarea
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            rows={4}
            placeholder="Type your message..."
            className="w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-emerald-500/50 focus:ring-2 focus:ring-emerald-500/20 resize-none"
            autoFocus
          />
          {error && <div className="px-3 py-2 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs">{error}</div>}
        </div>
        <div className="px-5 py-4 border-t border-navy-700/50 flex items-center justify-between">
          <span className="text-[10px] text-gray-500">{message.length} chars</span>
          <div className="flex gap-2">
            <button onClick={onClose} disabled={sending} className="px-4 py-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-navy-700/50 text-sm disabled:opacity-40">Cancel</button>
            <button onClick={submit} disabled={sending || !message.trim() || !phone} className="px-4 py-1.5 rounded-lg bg-emerald-500 text-white text-sm font-medium hover:bg-emerald-600 disabled:opacity-40 flex items-center gap-1.5">
              {sending ? 'Sending…' : <><Send className="w-3.5 h-3.5" /> Send</>}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------

const EmailComposeModal = ({
  email,
  leadName,
  onClose,
  onSend,
}: {
  email: string
  leadName: string
  onClose: () => void
  onSend: (subject: string, body: string) => Promise<void>
}) => {
  const [subject, setSubject] = useState('')
  const [body, setBody] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async () => {
    setSending(true)
    setError(null)
    try {
      await onSend(subject, body)
    } catch (e: any) {
      setError(e?.message || 'Failed to send email')
      setSending(false)
    }
  }

  return (
    <div onClick={() => !sending && onClose()} className="fixed inset-0 z-[100] flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
      <div onClick={(e) => e.stopPropagation()} className="w-full max-w-lg rounded-2xl border-2 border-cyan-500/30 bg-navy-800/50 shadow-2xl shadow-cyan-500/20">
        <div className="px-5 py-4 border-b border-navy-700/50 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-cyan-500/15 border border-cyan-500/30 flex items-center justify-center">
              <Send className="w-4 h-4 text-cyan-400" />
            </div>
            <div>
              <p className="text-[10px] uppercase tracking-wider text-cyan-300">Send Email</p>
              <h3 className="text-sm font-bold text-white truncate max-w-[280px]">{email || 'No email on file'}</h3>
            </div>
          </div>
          <button onClick={onClose} className="text-gray-400 hover:text-white">✕</button>
        </div>
        <div className="p-5 space-y-3">
          <div>
            <label className="text-[11px] uppercase tracking-wider text-gray-400">To</label>
            <p className="text-sm text-white mt-0.5">{leadName} &lt;{email}&gt;</p>
          </div>
          <div>
            <label className="text-[11px] uppercase tracking-wider text-gray-400">Subject</label>
            <input
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              placeholder="Email subject..."
              className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-cyan-500/50 focus:ring-2 focus:ring-cyan-500/20"
              autoFocus
            />
          </div>
          <div>
            <label className="text-[11px] uppercase tracking-wider text-gray-400">Body</label>
            <textarea
              value={body}
              onChange={(e) => setBody(e.target.value)}
              rows={8}
              placeholder="Compose your email..."
              className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-cyan-500/50 focus:ring-2 focus:ring-cyan-500/20 resize-none"
            />
          </div>
          {error && <div className="px-3 py-2 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs">{error}</div>}
        </div>
        <div className="px-5 py-4 border-t border-navy-700/50 flex items-center justify-end gap-2">
          <button onClick={onClose} disabled={sending} className="px-4 py-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-navy-700/50 text-sm disabled:opacity-40">Cancel</button>
          <button onClick={submit} disabled={sending || !subject.trim() || !body.trim() || !email} className="px-4 py-1.5 rounded-lg bg-cyan-500 text-white text-sm font-medium hover:bg-cyan-600 disabled:opacity-40 flex items-center gap-1.5">
            {sending ? 'Sending…' : <><Send className="w-3.5 h-3.5" /> Send Email</>}
          </button>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------

const NoteModal = ({
  title,
  icon: Icon,
  accent = 'cyan',
  placeholder,
  onClose,
  onSave,
}: {
  title: string
  icon: React.ComponentType<any>
  accent?: string
  placeholder: string
  onClose: () => void
  onSave: (content: string) => Promise<void>
}) => {
  const [content, setContent] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const accentColors: Record<string, { border: string; bg: string; icon: string; btn: string }> = {
    cyan: { border: 'border-cyan-500/30', bg: 'shadow-cyan-500/20', icon: 'text-cyan-400', btn: 'bg-cyan-500 hover:bg-cyan-600' },
    emerald: { border: 'border-emerald-500/30', bg: 'shadow-emerald-500/20', icon: 'text-emerald-400', btn: 'bg-emerald-500 hover:bg-emerald-600' },
    purple: { border: 'border-purple-500/30', bg: 'shadow-purple-500/20', icon: 'text-purple-400', btn: 'bg-purple-500 hover:bg-purple-600' },
  }
  const c = accentColors[accent] || accentColors.cyan

  const submit = async () => {
    if (!content.trim()) { setError('Content is required'); return }
    setSaving(true)
    setError(null)
    try {
      await onSave(content)
    } catch (e: any) {
      setError(e?.message || 'Failed to save')
      setSaving(false)
    }
  }

  return (
    <div
      onClick={() => !saving && onClose()}
      className="fixed inset-0 z-[100] flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className={`w-full max-w-lg rounded-2xl border-2 ${c.border} bg-navy-800/50 shadow-2xl ${c.bg}`}
      >
        <div className="px-5 py-4 border-b border-navy-700/50 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className={`w-8 h-8 rounded-lg bg-navy-700/50 border border-navy-700/50 flex items-center justify-center`}>
              <Icon className={`w-4 h-4 ${c.icon}`} />
            </div>
            <h3 className="text-sm font-bold text-white">{title}</h3>
          </div>
          <button onClick={onClose} className="text-gray-400 hover:text-white">✕</button>
        </div>
        <div className="p-5 space-y-3">
          <textarea
            autoFocus
            value={content}
            onChange={(e) => setContent(e.target.value)}
            rows={6}
            placeholder={placeholder}
            className="w-full px-3 py-2 rounded-lg bg-navy-900/70 border border-navy-700/50 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-cyan-500/40 focus:ring-2 focus:ring-cyan-500/50 transition-all resize-none"
          />
          {error && (
            <div className="px-3 py-2 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs">{error}</div>
          )}
        </div>
        <div className="px-5 py-4 border-t border-navy-700/50 flex items-center justify-end gap-2">
          <button onClick={onClose} disabled={saving} className="px-4 py-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-navy-700/50 text-sm disabled:opacity-40">Cancel</button>
          <button
            onClick={submit}
            disabled={saving || !content.trim()}
            className={`px-4 py-1.5 rounded-lg text-white text-sm font-medium transition-colors disabled:opacity-40 disabled:cursor-not-allowed flex items-center gap-1.5 ${c.btn}`}
          >
            {saving ? 'Saving...' : 'Save'}
          </button>
        </div>
      </div>
    </div>
  )
}
