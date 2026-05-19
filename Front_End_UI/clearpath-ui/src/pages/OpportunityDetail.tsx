import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Plus,
  Edit,
  Trash2,
  ChevronRight,
  ChevronDown,
  CheckCircle2,
  Trophy,
  DollarSign,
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
  Heart,
  Bold,
  Italic,
  Underline,
  Strikethrough,
  List,
  ListOrdered,
  IndentIncrease,
  IndentDecrease,
  Image,
  Maximize2,
  Minimize2,
  Lock,
  ArchiveRestore,
} from 'lucide-react'
import { CRMLayout, getCrmBase, RunVobCheckModal } from '../components/crm'
import { useCRM } from '../contexts/CRMContext'
import { LeadDetailSalesforce } from './LeadDetailSalesforce'
import { crmApi, contactApi } from '../services/crmApi'
import type { OpportunityItem, LeadNote, CRMTask, TeamMember, PicklistValue, PreScreenRecord, FollowStatusResponse, ContactRoleItem } from '../services/crmApi'
import { usePicklists } from '../hooks/usePicklists'

// ---------------------------------------------------------------------------
// Stage pipeline helpers
// ---------------------------------------------------------------------------

const FALLBACK_STAGES = ['Pending VOB', 'Needs Assessment', 'Approved to Admit', 'Rebook', 'Pending Admit', 'Admitted', 'Long Term Follow Up']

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
      <span key={i} className="inline-flex items-center px-1 py-0.5 rounded bg-(--accent-soft) text-(--accent) text-[11px] font-medium border border-(--accent-line)">
        {part}
      </span>
    ) : (
      <span key={i}>{part}</span>
    ),
  )
}

// ---------------------------------------------------------------------------
// Salesforce-style New Note Modal
// ---------------------------------------------------------------------------

const NoteModal = ({
  open,
  onClose,
  onSave,
  relatedName,
  saving,
}: {
  open: boolean
  onClose: () => void
  onSave: (title: string, body: string) => void
  relatedName: string
  saving: boolean
}) => {
  const [title, setTitle] = useState('Untitled Note')
  const [expanded, setExpanded] = useState(false)
  const editorRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (open) {
      setTitle('Untitled Note')
      setExpanded(false)
      // Focus the editor after mount
      setTimeout(() => editorRef.current?.focus(), 100)
    }
  }, [open])

  if (!open) return null

  const exec = (cmd: string, value?: string) => {
    document.execCommand(cmd, false, value)
    editorRef.current?.focus()
  }

  const ToolbarBtn = ({ icon: Icon, command, title: btnTitle }: { icon: any; command: string; title: string }) => (
    <button
      type="button"
      onMouseDown={(e) => { e.preventDefault(); exec(command) }}
      className="p-1.5 rounded hover:bg-(--surface-3)/60 text-(--ink-soft) hover:text-(--ink) transition-colors"
      title={btnTitle}
    >
      <Icon className="w-4 h-4" />
    </button>
  )

  const handleSave = () => {
    const body = editorRef.current?.innerHTML || ''
    // Convert HTML to plain text for storage (strip tags but preserve line breaks)
    const temp = document.createElement('div')
    temp.innerHTML = body.replace(/<br\s*\/?>/gi, '\n').replace(/<\/p>/gi, '\n').replace(/<\/div>/gi, '\n')
    const plainText = temp.textContent?.trim() || ''
    if (!plainText) return
    onSave(title === 'Untitled Note' ? '' : title, plainText)
    if (editorRef.current) editorRef.current.innerHTML = ''
  }

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center">
      {/* Backdrop */}
      <div className="absolute inset-0 bg-black/60" onClick={onClose} />

      {/* Modal */}
      <div className={`relative bg-(--surface) border border-(--hairline-2) rounded-xl shadow-2xl flex flex-col transition-all duration-200 ${
        expanded ? 'w-[90vw] h-[85vh]' : 'w-[90vw] max-w-[600px] max-h-[80vh]'
      }`}>
        {/* Header bar */}
        <div className="flex items-center justify-between px-4 py-3 border-b-2 border-(--accent)">
          <div className="flex items-center gap-2">
            <FileText className="w-4 h-4 text-(--accent)" />
            <span className="text-xs font-semibold text-(--ink-soft) uppercase tracking-wide">New Note</span>
          </div>
          <div className="flex items-center gap-1">
            <button onClick={() => setExpanded(!expanded)} className="p-1.5 rounded hover:bg-(--surface-3) text-(--ink-soft) hover:text-(--ink) transition-colors" title={expanded ? 'Minimize' : 'Expand'}>
              {expanded ? <Minimize2 className="w-4 h-4" /> : <Maximize2 className="w-4 h-4" />}
            </button>
            <button onClick={onClose} className="p-1.5 rounded hover:bg-(--surface-3) text-(--ink-soft) hover:text-(--ink) transition-colors" title="Close">
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Title row */}
        <div className="px-5 pt-4 pb-3 flex items-center gap-4">
          <div className="flex-1">
            <label className="text-[10px] text-(--ink-mute) uppercase tracking-wider font-semibold mb-1 block">Title</label>
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              onFocus={(e) => { if (e.target.value === 'Untitled Note') e.target.select() }}
              className="w-full px-3 py-2 rounded-lg bg-(--surface-2) border border-(--accent-line) text-(--ink) text-sm focus:outline-none focus:border-(--accent) focus:ring-1 focus:ring-cyan-400/30 transition-all"
            />
          </div>
          <div className="flex items-center gap-1.5 text-(--ink-soft) text-xs pt-4">
            <Lock className="w-3.5 h-3.5" />
            <span>Visibility Set by Record</span>
          </div>
        </div>

        {/* Compose section */}
        <div className="px-5 flex-1 flex flex-col min-h-0">
          <label className="text-[10px] text-(--ink-mute) uppercase tracking-wider font-semibold mb-1.5 block">Compose text</label>
          <div className="flex-1 flex flex-col rounded-lg border border-(--hairline-2)/60 bg-(--surface-2) overflow-hidden">
            {/* Toolbar */}
            <div className="flex items-center gap-0.5 px-2 py-1.5 border-b border-(--hairline) bg-(--surface-2)">
              <ToolbarBtn icon={Bold} command="bold" title="Bold" />
              <ToolbarBtn icon={Italic} command="italic" title="Italic" />
              <ToolbarBtn icon={Underline} command="underline" title="Underline" />
              <ToolbarBtn icon={Strikethrough} command="strikeThrough" title="Strikethrough" />
              <div className="w-px h-5 bg-(--surface-3)/60 mx-1" />
              <ToolbarBtn icon={List} command="insertUnorderedList" title="Bullet List" />
              <ToolbarBtn icon={ListOrdered} command="insertOrderedList" title="Numbered List" />
              <ToolbarBtn icon={IndentIncrease} command="indent" title="Indent" />
              <ToolbarBtn icon={IndentDecrease} command="outdent" title="Outdent" />
              <div className="w-px h-5 bg-(--surface-3)/60 mx-1" />
              <button
                type="button"
                onMouseDown={(e) => {
                  e.preventDefault()
                  const url = prompt('Image URL:')
                  if (url) exec('insertImage', url)
                }}
                className="p-1.5 rounded hover:bg-(--surface-3)/60 text-(--ink-soft) hover:text-(--ink) transition-colors"
                title="Insert Image"
              >
                <Image className="w-4 h-4" />
              </button>
            </div>

            {/* Editable area */}
            <div
              ref={editorRef}
              contentEditable
              suppressContentEditableWarning
              className={`px-4 py-3 text-sm text-(--ink) outline-none overflow-y-auto ${expanded ? 'flex-1' : 'min-h-[200px] max-h-[300px]'}`}
              style={{ lineHeight: 1.7 }}
              data-placeholder="Enter a note..."
              onFocus={(e) => {
                if (e.currentTarget.textContent === '') e.currentTarget.classList.add('is-empty')
              }}
              onInput={(e) => {
                if (e.currentTarget.textContent === '') e.currentTarget.classList.add('is-empty')
                else e.currentTarget.classList.remove('is-empty')
              }}
            />
          </div>
        </div>

        {/* Related-to row */}
        <div className="px-5 py-3 flex items-center gap-2">
          <span className="text-xs text-(--ink-mute)">Related to</span>
          <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-(--accent-soft) border border-(--accent-line)">
            <Trophy className="w-3.5 h-3.5 text-(--accent)" />
            <span className="text-xs font-medium text-(--accent)">{relatedName}</span>
          </div>
        </div>

        {/* Footer */}
        <div className="px-5 py-3 border-t border-(--hairline) flex items-center justify-between">
          <button
            onClick={onClose}
            className="px-4 py-2 rounded-lg text-xs font-medium text-(--ink-soft) hover:text-(--accent-2) transition-colors"
          >
            Discard
          </button>
          <button
            onClick={handleSave}
            disabled={saving}
            className="px-5 py-2 rounded-lg bg-(--accent) text-(--ink) text-xs font-semibold hover:bg-(--accent) disabled:opacity-40 disabled:cursor-not-allowed transition-colors shadow-lg shadow-(--shadow-md)"
          >
            {saving ? 'Saving…' : 'Done'}
          </button>
        </div>
      </div>

      {/* CSS for empty placeholder */}
      <style>{`
        [contenteditable][data-placeholder].is-empty:before,
        [contenteditable][data-placeholder]:empty:before {
          content: attr(data-placeholder);
          color: var(--ink-mute);
          pointer-events: none;
          position: absolute;
        }
      `}</style>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Salesforce-style Pitch Note Modal
// ---------------------------------------------------------------------------

const OBJECTION_OPTIONS = [
  'Price / Cost',
  'Location / Distance',
  'Not Ready for Treatment',
  'Insurance / Coverage',
  'Family Resistance',
  'Already in Treatment',
  'Wants Outpatient Only',
  'Legal Issues',
  'Work / School Conflict',
  'Fear of Withdrawal',
  'Denial of Problem',
  'Other',
]

const EC_SUPPORTIVE_OPTIONS = ['Yes', 'No', 'N/A']

interface PitchNoteFormData {
  pitcher_name: string
  pitched_facility: string
  primary_objection: string
  secondary_objection: string
  objection_explanation: string
  ec_involved: boolean
  ec_supportive: string
  ec_not_contacted_reason: string
  oon_explained: boolean
}

const EMPTY_PITCH_FORM: PitchNoteFormData = {
  pitcher_name: '',
  pitched_facility: '',
  primary_objection: '',
  secondary_objection: '',
  objection_explanation: '',
  ec_involved: false,
  ec_supportive: '',
  ec_not_contacted_reason: '',
  oon_explained: false,
}

const PitchNoteModal = ({
  open,
  onClose,
  onSave,
  saving,
  facilityOptions,
}: {
  open: boolean
  onClose: () => void
  onSave: (data: PitchNoteFormData) => void
  saving: boolean
  facilityOptions?: string[]
}) => {
  const [form, setForm] = useState<PitchNoteFormData>({ ...EMPTY_PITCH_FORM })
  const [touched, setTouched] = useState(false)

  useEffect(() => {
    if (open) {
      setForm({ ...EMPTY_PITCH_FORM })
      setTouched(false)
    }
  }, [open])

  if (!open) return null

  const set = (field: keyof PitchNoteFormData, value: string | boolean) =>
    setForm((prev) => ({ ...prev, [field]: value }))

  const isValid = form.pitcher_name.trim().length > 0

  const handleSave = () => {
    setTouched(true)
    if (!isValid) return
    onSave(form)
  }

  const labelCls = 'block text-[11px] font-semibold text-(--ink-soft) uppercase tracking-wider mb-1.5'
  const inputCls = 'w-full px-3 py-2 rounded-lg bg-(--surface-2) border border-(--hairline-2) text-(--ink) text-sm focus:outline-none focus:border-(--accent-line) focus:ring-1 focus:ring-(--accent-soft) transition-all placeholder-gray-600'
  const selectCls = `${inputCls} appearance-none cursor-pointer`

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center">
      <div className="absolute inset-0 bg-black/60" onClick={onClose} />

      <div className="relative bg-(--surface) border border-(--hairline-2) rounded-xl shadow-2xl w-[90vw] max-w-[720px] max-h-[90vh] flex flex-col">
        {/* Header */}
        <div className="px-6 py-4 border-b border-(--hairline) text-center">
          <h2 className="text-lg font-bold text-(--ink)">New Pitch Note</h2>
        </div>

        {/* Required indicator */}
        <div className="px-6 pt-3 text-right">
          <span className="text-[11px] text-(--ink-mute)">
            <span className="text-(--accent-2)">*</span> = Required Information
          </span>
        </div>

        {/* Form body */}
        <div className="px-6 py-4 overflow-y-auto flex-1 space-y-5">
          {/* Row 1: 2-col */}
          <div className="grid grid-cols-2 gap-6">
            {/* Pitcher Name (required) */}
            <div>
              <label className={labelCls}>
                <span className="text-(--accent-2) mr-0.5">*</span>Pitcher Name
              </label>
              <input
                value={form.pitcher_name}
                onChange={(e) => set('pitcher_name', e.target.value)}
                className={`${inputCls} ${touched && !form.pitcher_name.trim() ? 'border-(--accent-2)/60 ring-1 ring-rose-500/30' : ''}`}
                placeholder=""
              />
              {touched && !form.pitcher_name.trim() && (
                <p className="text-[10px] text-(--accent-2) mt-1">Pitcher Name is required</p>
              )}
            </div>

            {/* EC involvement checkbox */}
            <div>
              <label className={labelCls}>EC involvement check box</label>
              <label className="flex items-center gap-2 mt-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={form.ec_involved}
                  onChange={(e) => set('ec_involved', e.target.checked)}
                  className="w-4 h-4 rounded border-(--hairline-2) bg-(--surface-2) text-(--accent) focus:ring-(--accent-soft) cursor-pointer"
                />
                <span className="text-sm text-(--ink-soft)">{form.ec_involved ? 'Yes' : ''}</span>
              </label>
            </div>
          </div>

          {/* Row 2: 2-col */}
          <div className="grid grid-cols-2 gap-6">
            {/* Pitched Facility */}
            <div>
              <label className={labelCls}>Pitched Facility</label>
              {facilityOptions && facilityOptions.length > 0 ? (
                <select
                  value={form.pitched_facility}
                  onChange={(e) => set('pitched_facility', e.target.value)}
                  className={selectCls}
                >
                  <option value="">--None--</option>
                  {facilityOptions.map((f) => (
                    <option key={f} value={f}>{f}</option>
                  ))}
                </select>
              ) : (
                <input
                  value={form.pitched_facility}
                  onChange={(e) => set('pitched_facility', e.target.value)}
                  className={inputCls}
                  placeholder="Enter facility name"
                />
              )}
            </div>

            {/* Ec is supportive */}
            <div>
              <label className={labelCls}>Ec is supportive</label>
              <select
                value={form.ec_supportive}
                onChange={(e) => set('ec_supportive', e.target.value)}
                className={selectCls}
              >
                <option value="">--None--</option>
                {EC_SUPPORTIVE_OPTIONS.map((o) => (
                  <option key={o} value={o}>{o}</option>
                ))}
              </select>
            </div>
          </div>

          {/* Row 3: 2-col */}
          <div className="grid grid-cols-2 gap-6">
            {/* Primary Objection */}
            <div>
              <label className={labelCls}>Primary Objection</label>
              <select
                value={form.primary_objection}
                onChange={(e) => set('primary_objection', e.target.value)}
                className={selectCls}
              >
                <option value="">--None--</option>
                {OBJECTION_OPTIONS.map((o) => (
                  <option key={o} value={o}>{o}</option>
                ))}
              </select>
            </div>

            {/* If EC was not contacted, why? */}
            <div>
              <label className={labelCls}>If EC was not contacted, why?</label>
              <textarea
                value={form.ec_not_contacted_reason}
                onChange={(e) => set('ec_not_contacted_reason', e.target.value)}
                rows={3}
                className={`${inputCls} resize-none`}
              />
            </div>
          </div>

          {/* Row 4: 2-col */}
          <div className="grid grid-cols-2 gap-6">
            {/* 2nd primary objection */}
            <div>
              <label className={labelCls}>2nd primary objection</label>
              <select
                value={form.secondary_objection}
                onChange={(e) => set('secondary_objection', e.target.value)}
                className={selectCls}
              >
                <option value="">--None--</option>
                {OBJECTION_OPTIONS.map((o) => (
                  <option key={o} value={o}>{o}</option>
                ))}
              </select>
            </div>

            {/* OON benefits fully explained */}
            <div>
              <label className={labelCls}>OON benefits fully explained</label>
              <label className="flex items-center gap-2 mt-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={form.oon_explained}
                  onChange={(e) => set('oon_explained', e.target.checked)}
                  className="w-4 h-4 rounded border-(--hairline-2) bg-(--surface-2) text-(--accent) focus:ring-(--accent-soft) cursor-pointer"
                />
                <span className="text-sm text-(--ink-soft)">{form.oon_explained ? 'Yes' : ''}</span>
              </label>
            </div>
          </div>

          {/* Row 5: Full-width */}
          <div>
            <label className={labelCls}>Explanation behind objection(s)</label>
            <textarea
              value={form.objection_explanation}
              onChange={(e) => set('objection_explanation', e.target.value)}
              rows={4}
              className={`${inputCls} resize-y`}
            />
          </div>
        </div>

        {/* Footer */}
        <div className="px-6 py-4 border-t border-(--hairline) bg-(--surface-2) flex items-center justify-end gap-3 rounded-b-xl">
          <button
            onClick={onClose}
            className="px-5 py-2.5 rounded-lg border border-(--hairline-2)/60 text-(--ink-soft) text-sm font-medium hover:bg-(--surface-3) hover:text-(--ink) transition-colors"
          >
            Cancel
          </button>
          <button
            onClick={handleSave}
            disabled={saving}
            className="px-6 py-2.5 rounded-lg bg-(--accent) text-(--ink) text-sm font-semibold hover:bg-(--accent) disabled:opacity-40 disabled:cursor-not-allowed transition-colors shadow-lg shadow-blue-600/20"
          >
            {saving ? 'Saving…' : 'Save'}
          </button>
        </div>
      </div>
    </div>
  )
}

const MiniAvatar = ({ name }: { name: string }) => {
  const initials = name.split(' ').map(w => w[0]).filter(Boolean).slice(0, 2).join('').toUpperCase()
  let hash = 0
  for (let i = 0; i < name.length; i++) hash = name.charCodeAt(i) + ((hash << 5) - hash)
  const hue = Math.abs(hash) % 360
  return (
    <div
      className="w-6 h-6 rounded-full flex items-center justify-center text-[9px] font-bold text-(--ink) shrink-0"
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
  cyan:    { border: 'border-l-cyan-500',    icon: 'text-(--accent)',    bg: 'bg-(--accent-soft)' },
  emerald: { border: 'border-l-emerald-500', icon: 'text-(--ok)', bg: 'bg-(--ok-soft)' },
  amber:   { border: 'border-l-amber-500',   icon: 'text-(--warn)',   bg: 'bg-(--warn-soft)' },
  rose:    { border: 'border-l-rose-500',    icon: 'text-(--accent-2)',    bg: 'bg-(--accent-2-soft)' },
  purple:  { border: 'border-l-purple-500',  icon: 'text-(--accent-2)',  bg: 'bg-(--accent-2-soft)' },
  slate:   { border: 'border-l-slate-500',   icon: 'text-(--ink-soft)',   bg: 'bg-(--surface-2)0/5' },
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
      className={`w-full flex items-center gap-2 px-4 py-2.5 border-b border-(--hairline) hover:bg-(--surface-3) transition-colors ${collapsed ? 'bg-(--surface-2)' : a.bg}`}
    >
      {collapsed ? <ChevronRight className="w-3.5 h-3.5 text-(--ink-mute)" /> : <ChevronDown className={`w-3.5 h-3.5 ${a.icon}`} />}
      <Icon className={`w-3.5 h-3.5 ${a.icon}`} />
      <span className="text-xs font-semibold text-(--ink) uppercase tracking-wide">{title}</span>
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
    <div className={`rounded-xl border border-(--hairline-2) bg-(--surface) overflow-hidden mb-4 border-l-[3px] ${a.border}`}>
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
      if (str === 'true' || str === 'yes') return <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold bg-(--ok-soft) text-(--ok) border border-(--ok-line)">Yes</span>
      if (str === 'false' || str === 'no') return <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold bg-(--surface-2)0/15 text-(--ink-soft) border border-(--hairline-2)">No</span>
      return <span className="text-(--ink-mute)">—</span>
    }
    if (value == null || value === '') return <span className="text-(--ink-mute)">—</span>
    return <span className="text-sm text-(--ink)">{value}</span>
  }

  return (
    <div className={`group flex items-start justify-between gap-3 px-4 py-2.5 border-b border-(--hairline) hover:bg-(--surface-2) transition-colors ${span2 || fieldType === 'textarea' ? 'md:col-span-2' : ''}`}>
      <div className="min-w-0 flex-1">
        <p className="text-[11px] uppercase tracking-wider text-(--ink-mute) mb-0.5">{label}</p>
        {editing ? (
          <div className="flex items-center gap-2 mt-1">
            {fieldType === 'textarea' ? (
              <textarea autoFocus value={draft} onChange={(e) => setDraft(e.target.value)} rows={3}
                className="flex-1 px-2 py-1.5 rounded-md bg-(--surface) border border-(--accent-line) text-(--ink) text-sm focus:outline-none resize-none" />
            ) : fieldType === 'boolean' ? (
              <select autoFocus value={draft} onChange={(e) => setDraft(e.target.value)}
                className="flex-1 px-2 py-1 rounded-md bg-(--surface) border border-(--accent-line) text-(--ink) text-sm focus:outline-none">
                <option value="">—</option>
                <option value="true">Yes</option>
                <option value="false">No</option>
              </select>
            ) : fieldType === 'select' && options ? (
              <select autoFocus value={draft} onChange={(e) => setDraft(e.target.value)}
                className="flex-1 px-2 py-1 rounded-md bg-(--surface) border border-(--accent-line) text-(--ink) text-sm focus:outline-none">
                <option value="">—</option>
                {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
              </select>
            ) : (
              <div className="flex-1 relative">
                {prefix && <span className="absolute left-2 top-1/2 -translate-y-1/2 text-(--ink-mute) text-sm pointer-events-none">{prefix}</span>}
                <input autoFocus
                  type={fieldType === 'number' ? 'number' : fieldType === 'date' ? 'date' : 'text'}
                  value={draft} onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => { if (e.key === 'Enter') save(); if (e.key === 'Escape') cancel() }}
                  className={`w-full py-1 rounded-md bg-(--surface) border border-(--accent-line) text-(--ink) text-sm focus:outline-none ${prefix ? 'pl-5 pr-2' : 'px-2'}`} />
                {suffix && <span className="absolute right-2 top-1/2 -translate-y-1/2 text-(--ink-mute) text-sm pointer-events-none">{suffix}</span>}
              </div>
            )}
            <button onClick={save} disabled={saving} className="px-2.5 py-1 rounded-md bg-(--accent) text-(--ink) text-xs font-medium hover:bg-(--accent) disabled:opacity-40">
              {saving ? '…' : 'Save'}
            </button>
            <button onClick={cancel} className="px-2 py-1 rounded-md text-xs text-(--ink-soft) hover:text-(--ink) hover:bg-(--surface-3)">Cancel</button>
          </div>
        ) : (
          <div className="truncate">{renderDisplay()}</div>
        )}
      </div>
      {canEdit && !editing && (
        <button onClick={start} className="opacity-0 group-hover:opacity-100 transition-opacity text-(--ink-soft) hover:text-(--accent) shrink-0 mt-4">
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
          <p className="text-sm text-(--ink-soft) mb-3">No custom fields yet</p>
          <button onClick={() => setAdding(true)} className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-(--accent-soft) border border-(--accent-line) text-(--accent) hover:bg-(--accent-soft) text-sm font-medium transition-colors">
            <Plus className="w-4 h-4" /> Add Field
          </button>
        </div>
      )}
      {entries.map(([key, val]) => (
        <div key={key} className="group flex items-start justify-between gap-3 px-4 py-2.5 border-b border-(--hairline) hover:bg-(--surface-2) transition-colors">
          <div className="min-w-0 flex-1">
            {editingKey === key && editMode === 'name' ? (
              <div className="flex items-center gap-2 mb-1">
                <input autoFocus value={editDraft} onChange={(e) => setEditDraft(e.target.value)}
                  onKeyDown={(e) => { if (e.key === 'Enter') handleRenameSave(key); if (e.key === 'Escape') setEditingKey(null) }}
                  className="flex-1 px-2 py-0.5 rounded bg-(--surface) border border-(--accent)/50 text-(--accent) text-xs font-medium focus:outline-none" />
                <button onClick={() => handleRenameSave(key)} disabled={saving} className="px-2 py-0.5 rounded bg-(--accent) text-(--ink) text-[10px] font-medium hover:bg-(--accent) disabled:opacity-40">
                  {saving ? '…' : 'Rename'}
                </button>
                <button onClick={() => setEditingKey(null)} className="text-[10px] text-(--ink-soft) hover:text-(--ink)">Cancel</button>
              </div>
            ) : (
              <p onClick={() => { setEditingKey(key); setEditMode('name'); setEditDraft(key) }}
                className="text-[11px] uppercase tracking-wider text-(--ink-mute) mb-0.5 cursor-pointer hover:text-(--accent) transition-colors" title="Click to rename">
                {key}
              </p>
            )}
            {editingKey === key && editMode === 'value' ? (
              <div className="flex items-center gap-2 mt-1">
                <input autoFocus value={editDraft} onChange={(e) => setEditDraft(e.target.value)}
                  onKeyDown={(e) => { if (e.key === 'Enter') handleEditValueSave(key); if (e.key === 'Escape') setEditingKey(null) }}
                  className="flex-1 px-2 py-1 rounded bg-(--surface) border border-(--accent-line) text-(--ink) text-sm focus:outline-none" />
                <button onClick={() => handleEditValueSave(key)} disabled={saving} className="px-2 py-1 rounded bg-(--accent) text-(--ink) text-xs font-medium hover:bg-(--accent) disabled:opacity-40">
                  {saving ? '…' : 'Save'}
                </button>
                <button onClick={() => setEditingKey(null)} className="px-2 py-1 rounded text-xs text-(--ink-soft) hover:text-(--ink)">Cancel</button>
              </div>
            ) : (editingKey !== key || editMode !== 'name') && (
              <p onClick={() => { setEditingKey(key); setEditMode('value'); setEditDraft(val != null ? String(val) : '') }}
                className="text-sm text-(--ink) truncate cursor-pointer hover:text-(--accent) transition-colors" title="Click to edit">
                {val != null && val !== '' ? String(val) : <span className="text-(--ink-mute) italic">Click to set value</span>}
              </p>
            )}
          </div>
          {editingKey !== key && (
            <button onClick={() => handleDelete(key)} disabled={saving}
              className="opacity-0 group-hover:opacity-100 transition-opacity text-(--ink-soft) hover:text-(--accent-2) disabled:opacity-40 shrink-0 mt-4" title="Delete field">
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      ))}
      {adding ? (
        <div className="px-4 py-3 border-b border-(--hairline) bg-(--surface-2)">
          <div className="grid grid-cols-2 gap-2 mb-2">
            <div>
              <label className="text-[10px] uppercase tracking-wider text-(--ink-mute)">Field Name</label>
              <input autoFocus value={newKey} onChange={(e) => setNewKey(e.target.value)} placeholder="e.g. Contract Type"
                className="mt-0.5 w-full px-2 py-1 rounded bg-(--surface) border border-(--accent-line) text-(--ink) text-sm focus:outline-none" />
            </div>
            <div>
              <label className="text-[10px] uppercase tracking-wider text-(--ink-mute)">Value</label>
              <input value={newVal} onChange={(e) => setNewVal(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter') handleAdd(); if (e.key === 'Escape') { setAdding(false); setNewKey(''); setNewVal('') } }}
                placeholder="Value" className="mt-0.5 w-full px-2 py-1 rounded bg-(--surface) border border-(--accent-line) text-(--ink) text-sm focus:outline-none" />
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button onClick={() => { setAdding(false); setNewKey(''); setNewVal('') }} className="px-3 py-1 rounded text-xs text-(--ink-soft) hover:text-(--ink)">Cancel</button>
            <button onClick={handleAdd} disabled={saving || !newKey.trim()}
              className="px-3 py-1 rounded bg-(--accent) text-(--ink) text-xs font-medium hover:bg-(--accent) disabled:opacity-40 flex items-center gap-1">
              {saving ? '…' : <><Plus className="w-3 h-3" /> Add</>}
            </button>
          </div>
        </div>
      ) : entries.length > 0 && (
        <div className="px-4 py-2.5">
          <button onClick={() => setAdding(true)}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-dashed border-(--hairline-2) text-xs text-(--ink-soft) hover:text-(--accent) hover:border-(--accent-line) transition-colors">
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
    <div className="rounded-xl border border-(--hairline-2) bg-(--surface) overflow-hidden mb-4">
      <SectionHeader icon={Settings} title="Custom Fields" collapsed={!open} onToggle={() => setOpen(!open)} />
      {open && <CustomFieldsEditor fields={fields} onSave={onSave} />}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Stage pipeline chevron bar
// ---------------------------------------------------------------------------

const StagePipeline = ({ currentStage, stages, onStageClick, onChangeClosedStage }: {
  currentStage: string; stages: string[]; onStageClick?: (stage: string) => void; onChangeClosedStage?: () => void
}) => {
  const currentIdx = stages.indexOf(currentStage)
  const isClosed = currentStage.toLowerCase().startsWith('closed')
  return (
    <div className="flex items-center gap-0 w-full">
      <div className="flex items-center gap-0 flex-1 overflow-x-auto">
        {stages.map((stage, i) => {
          const isDone = currentIdx >= 0 && i < currentIdx
          const isCurrent = i === currentIdx
          const isLast = i === stages.length - 1
          return (
            <div key={stage} className="relative flex-1 min-w-[80px]">
              <div
                onClick={() => onStageClick?.(stage)}
                className={`relative px-3 py-2.5 text-[11px] font-semibold text-center whitespace-nowrap cursor-pointer transition-all ${
                  isCurrent
                    ? 'bg-(--surface) text-(--ink) border-2 border-(--ok) shadow-md'
                    : isDone
                    ? 'bg-(--ok) text-(--ink)'
                    : 'bg-(--surface-3) text-(--ink-soft) hover:bg-(--surface-3)/60 hover:text-(--ink)'
                } ${i === 0 ? 'rounded-l-lg' : ''} ${isLast ? 'rounded-r-lg' : ''}`}
                style={
                  !isLast
                    ? { clipPath: i === 0 ? 'polygon(0 0, calc(100% - 14px) 0, 100% 50%, calc(100% - 14px) 100%, 0 100%)' : 'polygon(0 0, calc(100% - 14px) 0, 100% 50%, calc(100% - 14px) 100%, 0 100%, 14px 50%)', marginRight: '-6px' }
                    : i !== 0 ? { clipPath: 'polygon(0 0, 100% 0, 100% 100%, 0 100%, 14px 50%)' } : undefined
                }
              >
                {isDone && <CheckCircle2 className="inline w-3.5 h-3.5 -mt-0.5" />}
                {isCurrent && stage}
                {!isCurrent && !isDone && stage}
              </div>
            </div>
          )
        })}
      </div>
      {isClosed && onChangeClosedStage && (
        <button
          onClick={onChangeClosedStage}
          className="ml-3 px-4 py-2 rounded-lg bg-(--accent) text-(--ink) text-xs font-semibold hover:bg-(--accent) transition-colors whitespace-nowrap shrink-0"
        >
          Change Closed Stage
        </button>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// New Task Modal
// ---------------------------------------------------------------------------

const NewTaskModal = ({
  onClose, onCreate, teamMembers = [], relatedName = '',
}: {
  onClose: () => void
  onCreate: (data: { task_text: string; priority?: 'low' | 'medium' | 'high'; due_date?: string; assignee_id?: number }) => Promise<void>
  teamMembers?: TeamMember[]
  relatedName?: string
}) => {
  const [subject, setSubject] = useState('')
  const [assigneeId, setAssigneeId] = useState<number | ''>('')
  const [dueDate, setDueDate] = useState('')
  const [dueTime, setDueTime] = useState('')
  const [reminderSet, setReminderSet] = useState(true)
  const [reminderDate, setReminderDate] = useState(() => new Date().toISOString().split('T')[0])
  const [reminderTime, setReminderTime] = useState('16:00')
  const [priority, setPriority] = useState<'low' | 'medium' | 'high'>('medium')
  const [status, setStatus] = useState<'active' | 'inbox'>('active')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async () => {
    if (!subject.trim()) { setError('Subject is required'); return }
    setSaving(true); setError(null)
    try {
      const fullDue = dueDate ? (dueTime ? `${dueDate}T${dueTime}` : dueDate) : undefined
      await onCreate({
        task_text: subject.trim(),
        priority: priority || undefined,
        due_date: fullDue,
        assignee_id: assigneeId ? Number(assigneeId) : undefined,
      })
    } catch (e: any) {
      setError(e?.message || 'Failed to create task')
      setSaving(false)
    }
  }

  const inputCls = 'w-full px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline-2) text-(--ink) text-sm placeholder-gray-500 focus:outline-none focus:border-(--accent-line) focus:ring-1 focus:ring-(--accent-soft) transition-all'
  const labelCls = 'text-[11px] uppercase tracking-wider text-(--ink-soft) mb-1 block'

  return (
    <div onClick={() => !saving && onClose()} className="fixed inset-0 z-[100] flex items-center justify-center bg-black/60 p-4">
      <div onClick={(e) => e.stopPropagation()} className="w-full max-w-2xl rounded-2xl border border-(--hairline-2) bg-(--surface-2) shadow-2xl overflow-hidden">
        {/* Header */}
        <div className="px-6 py-4 border-b border-(--hairline-2) flex items-center justify-between">
          <h3 className="text-base font-bold text-(--ink)">New Task</h3>
          <button onClick={onClose} className="text-(--ink-soft) hover:text-(--ink)"><X className="w-5 h-5" /></button>
        </div>

        {/* Required info hint */}
        <div className="px-6 pt-3 text-right">
          <span className="text-[10px] text-(--ink-mute)"><span className="text-(--accent-2)">*</span> = Required Information</span>
        </div>

        {/* Form body */}
        <div className="px-6 py-4 space-y-5">
          {/* Row 1: Subject + Assigned To */}
          <div className="grid grid-cols-2 gap-5">
            <div>
              <label className={labelCls}><span className="text-(--accent-2)">* </span>Subject</label>
              <input autoFocus value={subject} onChange={(e) => setSubject(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && submit()}
                placeholder="e.g. Follow up on VOB"
                className={inputCls} />
            </div>
            <div>
              <label className={labelCls}><span className="text-(--accent-2)">* </span>Assigned To</label>
              <select value={assigneeId} onChange={(e) => setAssigneeId(e.target.value ? Number(e.target.value) : '')}
                className={inputCls}>
                <option value="">— Select —</option>
                {teamMembers.map(m => {
                  const name = [m.first_name, m.last_name].filter(Boolean).join(' ') || m.email
                  return <option key={m.user_id} value={String(m.user_id)}>{name}</option>
                })}
              </select>
            </div>
          </div>

          {/* Row 2: Due Date/Time + Related To */}
          <div className="grid grid-cols-2 gap-5">
            <div>
              <label className={labelCls}>Due Date/Time</label>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="text-[10px] text-(--ink-mute) mb-0.5 block">Date</label>
                  <input type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} className={inputCls} />
                </div>
                <div>
                  <label className="text-[10px] text-(--ink-mute) mb-0.5 block">Time</label>
                  <input type="time" value={dueTime} onChange={(e) => setDueTime(e.target.value)} className={inputCls} />
                </div>
              </div>
            </div>
            <div>
              <label className={labelCls}>Related To</label>
              <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline-2)">
                <Trophy className="w-4 h-4 text-(--warn) shrink-0" />
                <span className="text-sm text-(--ink) truncate">{relatedName || '—'}</span>
              </div>
            </div>
          </div>

          {/* Row 3: Reminder Set + Priority */}
          <div className="grid grid-cols-2 gap-5">
            <div>
              <label className={labelCls}>Reminder Set</label>
              <label className="flex items-center gap-2 mt-1 cursor-pointer">
                <input type="checkbox" checked={reminderSet} onChange={(e) => setReminderSet(e.target.checked)}
                  className="w-4 h-4 rounded border-(--hairline-2) bg-(--surface) text-(--accent) focus:ring-(--accent-soft)" />
                <span className="text-xs text-(--ink-soft)">Send reminder</span>
              </label>
              {reminderSet && (
                <div className="grid grid-cols-2 gap-2 mt-2">
                  <div>
                    <label className="text-[10px] text-(--ink-mute) mb-0.5 block">Date</label>
                    <input type="date" value={reminderDate} onChange={(e) => setReminderDate(e.target.value)} className={inputCls} />
                  </div>
                  <div>
                    <label className="text-[10px] text-(--ink-mute) mb-0.5 block">Time</label>
                    <input type="time" value={reminderTime} onChange={(e) => setReminderTime(e.target.value)} className={inputCls} />
                  </div>
                </div>
              )}
            </div>
            <div>
              <label className={labelCls}><span className="text-(--accent-2)">* </span>Priority</label>
              <select value={priority} onChange={(e) => setPriority(e.target.value as any)} className={inputCls}>
                <option value="low">Low</option>
                <option value="medium">Normal</option>
                <option value="high">High</option>
              </select>
            </div>
          </div>

          {/* Row 4: Name (contacts) + Status */}
          <div className="grid grid-cols-2 gap-5">
            <div>
              <label className={labelCls}>Name</label>
              <input placeholder="Search Contacts..." className={inputCls} />
            </div>
            <div>
              <label className={labelCls}><span className="text-(--accent-2)">* </span>Status</label>
              <select value={status} onChange={(e) => setStatus(e.target.value as any)} className={inputCls}>
                <option value="active">Open</option>
                <option value="inbox">Deferred</option>
              </select>
            </div>
          </div>

          {error && <div className="px-3 py-2 rounded-lg bg-(--accent-2-soft) border border-(--accent-2-line) text-(--accent-2) text-xs">{error}</div>}
        </div>

        {/* Footer */}
        <div className="px-6 py-4 border-t border-(--hairline-2) bg-(--surface-2)/80 flex items-center justify-end gap-3">
          <button onClick={onClose} disabled={saving}
            className="px-5 py-2 rounded-lg border border-(--hairline-2)/60 text-(--ink-soft) text-sm font-medium hover:bg-(--surface-3) hover:text-(--ink) transition-colors disabled:opacity-40">
            Cancel
          </button>
          <button onClick={submit} disabled={saving}
            className="px-5 py-2 rounded-lg bg-(--accent) text-(--ink) text-sm font-semibold hover:bg-(--accent) transition-colors disabled:opacity-40">
            {saving ? 'Saving…' : 'Save'}
          </button>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Main Component
// ---------------------------------------------------------------------------

import { CRMProvider } from '../contexts/CRMContext'

const OpportunityDetailInner = () => {
  const navigate = useNavigate()
  const { id } = useParams<{ id: string }>()
  const crmBase = getCrmBase()
  const { getOptions } = usePicklists()
  const { orgCrmConfig } = useCRM()

  const { STAGES } = useMemo(() => buildStageMaps(getOptions('pipeline_stage')), [getOptions])

  const [opp, setOpp] = useState<OpportunityItem | null>(null)
  const [notes, setNotes] = useState<LeadNote[]>([])
  const [tasks, setTasks] = useState<CRMTask[]>([])
  // All files attached to the lead (manual uploads + VOB PDFs auto-saved
  // by the parse-pdf endpoint). Surfaced as a Documents card so admins can
  // download the original source PDFs without opening every VOB drawer.
  const [leadFiles, setLeadFiles] = useState<import('../services/crmApi').LeadFile[]>([])
  const [loading, setLoading] = useState(true)
  const [teamMembers, setTeamMembers] = useState<TeamMember[]>([])
  const [deleting, setDeleting] = useState(false)
  const [newNote, setNewNote] = useState('')
  const [posting, setPosting] = useState(false)
  const [showNoteModal, setShowNoteModal] = useState(false)
  const [showPitchNoteModal, setShowPitchNoteModal] = useState(false)
  const [pitchNoteSaving, setPitchNoteSaving] = useState(false)
  const [showReferOutModal, setShowReferOutModal] = useState(false)
  const [referOutSaving, setReferOutSaving] = useState(false)
  const [referOutForm, setReferOutForm] = useState({ referral_org: '', representative: '', note: '', reason: '' })
  const [showNewTask, setShowNewTask] = useState(false)
  const [preScreens, setPreScreens] = useState<PreScreenRecord[]>([])
  const [showNewPreScreen, setShowNewPreScreen] = useState(false)
  const [editingPreScreen, setEditingPreScreen] = useState<PreScreenRecord | null>(null)
  const [preScreenForm, setPreScreenForm] = useState<Record<string, any>>({})
  const [sendToClinicalId, setSendToClinicalId] = useState<string | null>(null)
  const [selectedClinicalUserId, setSelectedClinicalUserId] = useState<number | null>(null)
  const [followStatus, setFollowStatus] = useState<FollowStatusResponse>({ is_following: false, follower_count: 0 })
  const [followLoading, setFollowLoading] = useState(false)
  const [showVobModal, setShowVobModal] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  // Contact Roles
  const [contactRoles, setContactRoles] = useState<ContactRoleItem[]>([])
  const [showAddContactRole, setShowAddContactRole] = useState(false)
  const [contactRoleForm, setContactRoleForm] = useState({ contact_id: '', relationship_type: 'mother', is_primary: false, notes: '' })
  const [contactRoleSaving, setContactRoleSaving] = useState(false)
  const [contactSearchResults, setContactSearchResults] = useState<{ id: string; full_name: string; phone: string | null; email: string | null }[]>([])
  const [contactSearchQuery, setContactSearchQuery] = useState('')

  const oppId = id || ''

  useEffect(() => {
    if (!oppId) return
    let cancelled = false
    ;(async () => {
      setLoading(true)
      setLoadError(null)
      try {
        const [o, team, roles] = await Promise.all([
          crmApi.getOpportunity(oppId),
          crmApi.getTeamMembers().catch(() => [] as TeamMember[]),
          crmApi.getContactRoles(oppId).catch(() => [] as ContactRoleItem[]),
        ])
        if (cancelled) return
        setOpp(o)
        setTeamMembers(team)
        setContactRoles(roles)
        // Load notes + tasks + pre-screens + follow status if linked to a lead
        if (o.lead_id) {
          const [n, t, ps, fs, files] = await Promise.all([
            crmApi.getLeadNotes(o.lead_id, { pageSize: 50 }).catch(() => ({ notes: [] })),
            crmApi.getLeadTasks(o.lead_id, { pageSize: 50, includeDone: true }).catch(() => ({ tasks: [] })),
            crmApi.getLeadPreScreens(o.lead_id).catch(() => [] as PreScreenRecord[]),
            crmApi.getFollowStatus(o.lead_id).catch(() => ({ is_following: false, follower_count: 0 })),
            crmApi.getLeadFiles(o.lead_id).catch(() => [] as import('../services/crmApi').LeadFile[]),
          ])
          if (!cancelled) {
            setNotes((n as any).notes || [])
            setTasks((t as any).tasks || [])
            setPreScreens(ps)
            setFollowStatus(fs)
            setLeadFiles(files)
          }
        }
      } catch (e: any) {
        console.error('OpportunityDetail load error:', e)
        if (!cancelled) setLoadError(e?.message || 'Failed to load opportunity')
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => { cancelled = true }
  }, [oppId])

  const handleVobCheckSuccess = async () => {
    // Re-fetch the opportunity to get updated lead_data with VOB results
    if (!oppId) return
    try {
      const refreshed = await crmApi.getOpportunity(oppId)
      setOpp(refreshed)
    } catch { /* ignore */ }
    // Tell embedded LeadDetailSalesforce to refresh its B.E.N. + VOB lists.
    // Without this, the "B.E.N. Eligibility Verification" panel stays at
    // "No eligibility data available" until the page is reloaded.
    if (opp?.lead_id != null) {
      window.dispatchEvent(new CustomEvent('vob-check-completed', { detail: { leadId: opp.lead_id } }))
    }
  }

  const handleToggleFollow = async () => {
    if (!opp?.lead_id || followLoading) return
    setFollowLoading(true)
    try {
      const result = followStatus.is_following
        ? await crmApi.unfollowLead(opp.lead_id)
        : await crmApi.followLead(opp.lead_id)
      setFollowStatus(result)
    } catch (e) {
      console.error('Follow toggle failed', e)
    } finally {
      setFollowLoading(false)
    }
  }

  const opportunityName = useMemo(() => {
    if (!opp) return ''
    return opp.name || opp.contact_name || `Prospect ${opp.id.slice(0, 8)}`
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

  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false)
  const [restoring, setRestoring] = useState(false)

  const handleDelete = async () => {
    if (!oppId || !opp) return
    setDeleting(true)
    try {
      await crmApi.deleteOpportunity(oppId)
      navigate(`${crmBase}/prospects`)
    } catch (e) {
      console.error(e)
      setDeleting(false)
      setShowDeleteConfirm(false)
    }
  }

  const handleRestore = async () => {
    if (!oppId || !opp) return
    if (!confirm('Restore this prospect? It will reappear in the pipeline.')) return
    setRestoring(true)
    try {
      const restored = await crmApi.restoreOpportunity(oppId)
      setOpp(restored)
    } catch (e: any) {
      console.error(e)
      alert(e?.message || 'Failed to restore prospect')
    } finally {
      setRestoring(false)
    }
  }

  const postNote = async (titleOverride?: string, bodyOverride?: string) => {
    const content = bodyOverride ?? newNote.trim()
    if (!content || !opp?.lead_id) return
    setPosting(true)
    try {
      const fullContent = titleOverride ? `**${titleOverride}**\n\n${content}` : content
      const note = await crmApi.createLeadNote(opp.lead_id, { content: fullContent, note_type: 'comment' })
      setNotes([note, ...notes])
      setNewNote('')
      setShowNoteModal(false)
    } catch (e) {
      console.error(e)
    } finally {
      setPosting(false)
    }
  }

  const handleSavePitchNote = async (data: PitchNoteFormData) => {
    if (!opp?.lead_id) return
    setPitchNoteSaving(true)
    try {
      // Build readable content summary
      const lines: string[] = [`**Pitch Note** by ${data.pitcher_name}`]
      if (data.pitched_facility) lines.push(`Facility: ${data.pitched_facility}`)
      if (data.primary_objection) lines.push(`Primary Objection: ${data.primary_objection}`)
      if (data.secondary_objection) lines.push(`2nd Objection: ${data.secondary_objection}`)
      if (data.objection_explanation) lines.push(`Explanation: ${data.objection_explanation}`)
      if (data.ec_involved) lines.push(`EC Involved: Yes`)
      if (data.ec_supportive) lines.push(`EC Supportive: ${data.ec_supportive}`)
      if (data.ec_not_contacted_reason) lines.push(`EC Not Contacted: ${data.ec_not_contacted_reason}`)
      if (data.oon_explained) lines.push(`OON Benefits Explained: Yes`)

      const note = await crmApi.createLeadNote(opp.lead_id, {
        content: lines.join('\n'),
        note_type: 'pitch_note',
        metadata_json: { ...data },
      })
      setNotes([note, ...notes])
      setShowPitchNoteModal(false)
    } catch (e) {
      console.error(e)
    } finally {
      setPitchNoteSaving(false)
    }
  }

  const handleCreateTask = async (data: { task_text: string; priority?: 'low' | 'medium' | 'high'; due_date?: string; assignee_id?: number }) => {
    if (!opp?.lead_id) return
    const task = await crmApi.createLeadTask(opp.lead_id, { task_text: data.task_text, priority: data.priority, due_date: data.due_date, bucket: 'today', assignee_id: data.assignee_id })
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

  // Pre-screen handlers
  const resetPreScreenForm = () => setPreScreenForm({})

  const handleCreatePreScreen = async () => {
    if (!opp?.lead_id) return
    try {
      const ps = await crmApi.createLeadPreScreen(opp.lead_id, preScreenForm)
      setPreScreens([ps, ...preScreens])
      setShowNewPreScreen(false)
      resetPreScreenForm()
    } catch { /* ignore */ }
  }

  const handleUpdatePreScreen = async () => {
    if (!opp?.lead_id || !editingPreScreen) return
    try {
      const ps = await crmApi.updateLeadPreScreen(opp.lead_id, editingPreScreen.id, preScreenForm)
      setPreScreens(preScreens.map(p => p.id === ps.id ? ps : p))
      setEditingPreScreen(null)
      resetPreScreenForm()
    } catch { /* ignore */ }
  }

  const handleSendToClinical = async () => {
    if (!opp?.lead_id || !sendToClinicalId || !selectedClinicalUserId) return
    try {
      const ps = await crmApi.sendPreScreenToClinical(opp.lead_id, sendToClinicalId, selectedClinicalUserId)
      setPreScreens(preScreens.map(p => p.id === ps.id ? ps : p))
      setSendToClinicalId(null)
      setSelectedClinicalUserId(null)
    } catch { /* ignore */ }
  }

  const handleClearPreScreen = async (prescreenId: string) => {
    if (!opp?.lead_id) return
    try {
      const ps = await crmApi.clearPreScreen(opp.lead_id, prescreenId)
      setPreScreens(preScreens.map(p => p.id === ps.id ? ps : p))
    } catch { /* ignore */ }
  }

  const openEditPreScreen = (ps: PreScreenRecord) => {
    setEditingPreScreen(ps)
    const copy: Record<string, any> = {}
    const skipKeys = new Set(['id', 'organization_id', 'lead_id', 'submitted_by_user_id', 'submitted_by_name',
      'assigned_clinical_user_id', 'assigned_clinical_name', 'status', 'cleared_at', 'cleared_by_user_id',
      'cleared_by_name', 'created_at', 'updated_at'])
    for (const [k, v] of Object.entries(ps)) {
      if (!skipKeys.has(k) && v != null) copy[k] = v
    }
    setPreScreenForm(copy)
  }

  const RISK_COLORS: Record<string, string> = {
    none: 'bg-gray-500/20 text-(--ink-soft)',
    low: 'bg-(--ok-soft) text-(--ok)',
    moderate: 'bg-(--warn-soft) text-(--warn)',
    high: 'bg-(--accent-2-soft) text-(--accent-2)',
  }

  const STATUS_COLORS: Record<string, string> = {
    draft: 'bg-gray-500/20 text-(--ink-soft)',
    submitted: 'bg-(--accent-soft) text-(--accent)',
    in_review: 'bg-(--warn-soft) text-(--warn)',
    cleared: 'bg-(--ok-soft) text-(--ok)',
    rejected: 'bg-(--accent-2-soft) text-(--accent-2)',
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
      <CRMLayout loading loadingMessage="Loading prospect..."
        breadcrumbs={[
          { label: 'Sales Hub', path: crmBase },
          { label: 'Prospects', path: `${crmBase}/prospects` },
          { label: `Prospect` },
        ]}
      >
        <></>
      </CRMLayout>
    )
  }

  if (!opp) {
    const is403 = loadError?.includes('403')
    const is500 = loadError?.includes('500')
    return (
      <CRMLayout breadcrumbs={[
        { label: 'Sales Hub', path: crmBase },
        { label: 'Prospects', path: `${crmBase}/prospects` },
        { label: is403 ? 'Access Denied' : 'Not Found' },
      ]}>
        <div className="flex flex-col items-center justify-center gap-4 py-24">
          <p className="text-(--ink)">
            {is403
              ? 'You do not have access to this prospect.'
              : is500
                ? 'Something went wrong loading this prospect. Please try again.'
                : 'Prospect not found.'}
          </p>
          {loadError && (
            <p className="text-xs text-(--ink-mute) max-w-md text-center">{loadError}</p>
          )}
          <button onClick={() => navigate(`${crmBase}/prospects`)}
            className="px-4 py-2 rounded-lg bg-(--accent-soft) border border-(--accent-line) text-(--accent) hover:bg-(--accent-soft)">
            Back to Prospects
          </button>
        </div>
      </CRMLayout>
    )
  }

  const pendingTasks = tasks.filter((t) => t.status !== 'done')
  const doneTasks = tasks.filter((t) => t.status === 'done')
  const amount = formatAmount(opp.amount)

  // Lead-backed records: render the Salesforce-style opportunity header
  // followed by the full lead detail page (embedded, without its own nav).
  if (isLead && opp.lead_id) {
    return (
      <CRMLayout breadcrumbs={[
        { label: 'Sales Hub', path: crmBase },
        { label: 'Prospects', path: `${crmBase}/prospects` },
        { label: opportunityName },
      ]}>
        <div className="max-w-[1400px] mx-auto px-6 pt-8">
          {/* ── Header ── */}
          <div className="mb-8">
            {/* Name + Meta + Actions */}
            <div className="flex items-start justify-between gap-8 mb-6">
              <div className="min-w-0">
                <h1 className="text-2xl font-bold text-(--ink) tracking-tight mb-2.5">{opportunityName}</h1>
                <div className="flex items-center gap-3 flex-wrap">
                  <span className="inline-flex items-center px-2.5 py-1 rounded-md text-[11px] font-semibold bg-(--accent-soft) text-(--accent) border border-(--accent-line)">
                    {currentStage}
                  </span>
                  {opp.lead_source && (
                    <span className="text-sm text-(--ink-mute)">{opp.lead_source}</span>
                  )}
                  <span className="text-(--ink-mute)">·</span>
                  <div className="flex items-center gap-1.5">
                    {ownerName !== '—' && <MiniAvatar name={ownerName} />}
                    <span className="text-sm text-(--ink-soft)">{ownerName !== '—' ? ownerName : 'Unassigned'}</span>
                  </div>
                </div>
              </div>
              <div className="flex items-center gap-1.5 shrink-0 flex-wrap justify-end">
                <button
                  onClick={handleToggleFollow}
                  disabled={followLoading || !opp.lead_id}
                  className={`px-3 py-1.5 rounded-md text-xs font-semibold transition-all flex items-center gap-1.5 disabled:opacity-40 ${
                    followStatus.is_following
                      ? 'bg-(--accent-soft) text-(--accent) hover:bg-(--accent)/25'
                      : 'bg-(--surface-3) text-(--ink-soft) hover:bg-(--surface-3) hover:text-(--ink)'
                  }`}
                >
                  {followStatus.is_following ? <Heart className="w-3.5 h-3.5 fill-cyan-400" /> : <Plus className="w-3.5 h-3.5" />}
                  {followStatus.is_following ? 'Following' : 'Follow'}
                  {followStatus.follower_count > 0 && <span className="text-[10px] opacity-70">({followStatus.follower_count})</span>}
                </button>
                <button onClick={() => { if (opp.lead_id) setShowVobModal(true) }}
                  className="px-3 py-1.5 rounded-md bg-(--surface-3) text-(--ink-soft) text-xs font-medium hover:bg-(--surface-3) hover:text-(--ink) transition-all">
                  New VOB
                </button>
                <button onClick={() => { window.dispatchEvent(new CustomEvent('open-prescreen-form')) }}
                  className="px-3 py-1.5 rounded-md bg-(--surface-3) text-(--ink-soft) text-xs font-medium hover:bg-(--surface-3) hover:text-(--ink) transition-all">
                  Prescreen
                </button>
                <button onClick={() => setShowNewTask(true)}
                  className="px-3 py-1.5 rounded-md bg-(--surface-3) text-(--ink-soft) text-xs font-medium hover:bg-(--surface-3) hover:text-(--ink) transition-all">
                  Task
                </button>
                <button onClick={() => setShowNoteModal(true)}
                  className="px-3 py-1.5 rounded-md bg-(--surface-3) text-(--ink-soft) text-xs font-medium hover:bg-(--surface-3) hover:text-(--ink) transition-all">
                  Note
                </button>
                <button onClick={() => setShowPitchNoteModal(true)}
                  className="px-3 py-1.5 rounded-md bg-(--surface-3) text-(--ink-soft) text-xs font-medium hover:bg-(--surface-3) hover:text-(--ink) transition-all">
                  Pitch Note
                </button>
                <button onClick={() => setShowReferOutModal(true)}
                  className="px-3 py-1.5 rounded-md bg-(--surface-3) text-(--ink-soft) text-xs font-medium hover:bg-(--surface-3) hover:text-(--ink) transition-all">
                  Refer Out
                </button>
                <button onClick={() => { if (opp.lead_id) setShowVobModal(true) }}
                  className="px-3 py-1.5 rounded-md bg-(--surface-3) text-(--ink-soft) text-xs font-medium hover:bg-(--surface-3) hover:text-(--ink) transition-all">
                  Create VOB
                </button>
                {opp.is_deleted ? (
                  <button onClick={handleRestore} disabled={restoring}
                    className="px-3 py-1.5 rounded-md border border-(--ok-line) bg-(--ok-soft) text-(--ok) text-xs font-semibold hover:bg-(--ok-soft) transition-all disabled:opacity-40 flex items-center gap-1.5">
                    <ArchiveRestore className="w-3.5 h-3.5" />
                    {restoring ? 'Restoring…' : 'Restore'}
                  </button>
                ) : (
                  !orgCrmConfig.disable_lead_delete && (
                    <button onClick={() => setShowDeleteConfirm(true)}
                      className="px-3 py-1.5 rounded-md text-(--ink-mute) text-xs font-medium hover:bg-(--accent-2-soft) hover:text-(--accent-2) transition-all">
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  )
                )}
              </div>
            </div>

            {opp.is_deleted && (
              <div className="mb-4 flex items-center gap-2 rounded-lg border border-(--accent-2-line) bg-(--accent-2-soft) px-4 py-2.5 text-(--accent-2) text-sm">
                <Trash2 className="w-4 h-4" />
                <span>
                  This prospect is in the Recycle Bin
                  {opp.deleted_at && (
                    <> &middot; deleted {new Date(opp.deleted_at).toLocaleString()}</>
                  )}
                  . It is excluded from pipeline and reports.
                </span>
              </div>
            )}

            {/* Stage stepper — dot + line style */}
            <div className="relative pt-1 pb-6">
              {/* Track line */}
              <div className="absolute top-[9px] left-0 right-0 h-[2px] bg-(--surface-3) rounded-full" />
              {/* Progress fill */}
              <div
                className="absolute top-[9px] left-0 h-[2px] bg-(--ok)/70 rounded-full transition-all duration-500"
                style={{ width: `${STAGES.indexOf(currentStage) >= 0 ? (STAGES.indexOf(currentStage) / Math.max(STAGES.length - 1, 1)) * 100 : 0}%` }}
              />
              <div className="relative flex justify-between">
                {STAGES.map((stage, i) => {
                  const idx = STAGES.indexOf(currentStage)
                  const isDone = idx >= 0 && i < idx
                  const isCurrent = i === idx
                  return (
                    <button
                      key={stage}
                      onClick={() => handleStageClick(stage)}
                      className="flex flex-col items-center group"
                    >
                      <div className={`w-[18px] h-[18px] rounded-full border-2 transition-all ${
                        isCurrent
                          ? 'border-(--accent) bg-(--accent) shadow-lg shadow-(--shadow-md) scale-110'
                          : isDone
                          ? 'border-(--ok) bg-(--ok)'
                          : 'border-(--hairline-2) bg-(--surface) group-hover:border-(--hairline-2)'
                      }`}>
                        {isDone && <CheckCircle2 className="w-full h-full text-(--ink) p-[1px]" />}
                      </div>
                      <span className={`mt-2 text-[10px] whitespace-nowrap transition-colors ${
                        isCurrent ? 'text-(--accent) font-semibold' :
                        isDone ? 'text-(--ok)/60' :
                        'text-(--ink-mute) group-hover:text-(--ink-soft)'
                      }`}>
                        {stage}
                      </span>
                    </button>
                  )
                })}
              </div>
            </div>
          </div>

          {/* Lead detail body */}
          <LeadDetailSalesforce leadIdProp={String(opp.lead_id)} embedded />
        </div>

        {/* Pre-Screen is rendered inside LeadDetailSalesforce tabs */}
        {false /* dead code — pre-screen moved to embedded tabs */ && (
          <div className="hidden">
            <div className="rounded-xl border border-(--hairline-2) bg-(--surface) overflow-hidden border-l-[3px] border-l-violet-500">
              <div className="flex items-center justify-between px-4 py-2.5 border-b border-(--hairline) bg-violet-500/5">
                <div className="flex items-center gap-2">
                  <ClipboardList className="w-3.5 h-3.5 text-(--accent-2)" />
                  <span className="text-xs font-semibold text-(--ink) uppercase tracking-wide">Pre-Screens</span>
                  {preScreens.length > 0 && (
                    <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-(--accent-2-soft) text-violet-300 font-medium">{preScreens.length}</span>
                  )}
                </div>
                <button
                  onClick={() => { resetPreScreenForm(); setEditingPreScreen(null); setShowNewPreScreen(true); setTimeout(() => document.getElementById('prescreen-panel-lead')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 100) }}
                  className="text-(--accent-2) hover:text-violet-300 transition-colors" title="New Pre-Screen"
                >
                  <Plus className="w-4 h-4" />
                </button>
              </div>
              <div className="p-3 space-y-3">
                {(showNewPreScreen || editingPreScreen) && (() => {
                  const f = preScreenForm
                  const set = (key: string, val: any) => setPreScreenForm({ ...f, [key]: val })
                  const ic = 'mt-1 w-full px-2 py-1.5 rounded-lg bg-(--surface) border border-(--hairline) text-(--ink) text-xs focus:outline-none focus:border-violet-500/40'
                  const lc = 'text-[10px] uppercase tracking-wider text-(--ink-mute)'
                  const Inp = ({ label: l, k, type = 'text' }: { label: string; k: string; type?: string }) => (
                    <div><label className={lc}>{l}</label><input type={type} value={f[k] ?? ''} onChange={e => set(k, type === 'number' ? (e.target.value ? Number(e.target.value) : '') : e.target.value)} className={ic} /></div>
                  )
                  const Txt = ({ label: l, k }: { label: string; k: string }) => (
                    <div><label className={lc}>{l}</label><textarea rows={2} value={f[k] ?? ''} onChange={e => set(k, e.target.value)} className={ic + ' resize-none'} /></div>
                  )
                  const Chk = ({ label: l, k }: { label: string; k: string }) => (
                    <label className="flex items-center gap-2 text-xs text-(--ink-soft) cursor-pointer"><input type="checkbox" checked={!!f[k]} onChange={e => set(k, e.target.checked)} className="rounded border-(--hairline-2) bg-(--surface-2) text-(--accent-2)" />{l}</label>
                  )
                  const CGrid = ({ jk, items }: { jk: string; items: { key: string; label: string }[] }) => {
                    const obj = (f[jk] || {}) as Record<string, boolean>
                    return (<div className="grid grid-cols-2 md:grid-cols-3 gap-2">{items.map(it => (<label key={it.key} className="flex items-center gap-2 text-xs text-(--ink-soft) cursor-pointer"><input type="checkbox" checked={!!obj[it.key]} onChange={e => set(jk, { ...obj, [it.key]: e.target.checked })} className="rounded border-(--hairline-2) bg-(--surface-2) text-(--accent-2)" />{it.label}</label>))}</div>)
                  }
                  const PSec = ({ title: t, children: ch, open: o = false }: { title: string; children: React.ReactNode; open?: boolean }) => {
                    const [isO, setO] = useState(o)
                    return (<div className="border border-(--hairline) rounded-lg overflow-hidden"><button type="button" onClick={() => setO(!isO)} className="w-full flex items-center justify-between px-3 py-2 bg-(--surface-2) text-xs font-semibold text-(--ink-soft) hover:text-(--ink) transition-colors">{t}<ChevronDown className={`w-3.5 h-3.5 transition-transform ${isO ? 'rotate-180' : ''}`} /></button>{isO && <div className="p-3 space-y-3">{ch}</div>}</div>)
                  }
                  return (
                  <div className="rounded-lg bg-(--surface-2) border border-(--hairline) p-4 space-y-3">
                    <p className="text-xs font-semibold text-(--ink)">{editingPreScreen ? 'Edit Pre-Screen' : 'New Pre-Screen'}</p>
                    <PSec title="1. Identity / Header" open><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><Inp label="Pre Screen Name" k="pre_screen_name" /><Inp label="First Name Last Initial" k="first_name_last_initial" /><Inp label="Age" k="age" type="number" /><Inp label="BMI" k="bmi" type="number" /><Inp label="Insurance Provider" k="ps_insurance_provider" /><Inp label="Created Date" k="created_date_custom" type="date" /></div></PSec>
                    <PSec title="2. Consequences"><Txt label="Consequences / Contributing Factors" k="consequences_contributing_factors" /></PSec>
                    <PSec title="3. Alcohol Use"><Chk label="Alcohol Use" k="alcohol_use" /><div className="grid grid-cols-1 md:grid-cols-2 gap-3 mt-2"><Inp label="Last Use" k="alcohol_last_use" /><Inp label="Amount" k="alcohol_amount" /><Inp label="Frequency" k="alcohol_frequency" /><Inp label="Length of Use" k="alcohol_length_of_use" /></div></PSec>
                    <PSec title="4. Substances">{[1, 2, 3].map(n => (<div key={n} className="space-y-2"><p className="text-[10px] font-semibold text-(--ink-soft) uppercase">Substance {n}</p><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><Inp label="Substance" k={`substance_${n}_name`} /><Inp label="DOLU" k={`substance_${n}_dolu`} /><Inp label="Amount" k={`substance_${n}_amount`} /><Inp label="Frequency" k={`substance_${n}_frequency`} /><Inp label="Length of Use" k={`substance_${n}_length_of_use`} /></div></div>))}<Txt label="Other Substances" k="other_substances" /></PSec>
                    <PSec title="5. Overdose / Withdrawal"><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><Txt label="Ever Overdosed?" k="ever_overdosed" /><Txt label="Seizures/Blackouts/DTs?" k="seizures_blackouts_dts" /><Txt label="Current/Past Withdrawal?" k="current_past_withdrawal" /><Txt label="Other Addictions?" k="other_addictions" /></div><p className="text-[10px] font-semibold text-(--ink-soft) uppercase mt-2">Withdrawal Symptoms</p><CGrid jk="withdrawal_symptoms_checklist" items={[{key:'agitation',label:'Agitation'},{key:'hypersensitivity',label:'Hypersensitivity'},{key:'anxiety',label:'Anxiety'},{key:'insomnia',label:'Insomnia'},{key:'chills',label:'Chills'},{key:'nausea',label:'Nausea'},{key:'depression',label:'Depression'},{key:'shakes_tremors',label:'Shakes/Tremors'},{key:'diarrhea',label:'Diarrhea'},{key:'sweats',label:'Sweats'},{key:'high_blood_pressure',label:'High BP'},{key:'vomiting',label:'Vomiting'}]} /></PSec>
                    <PSec title="6. Treatment History"><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><Txt label="Been to Treatment?" k="been_to_treatment" /><Inp label="How Many Times?" k="treatment_times" type="number" /><Txt label="Last 3 Centers" k="last_3_treatment_centers" /><Txt label="LOC & Length of Stay" k="loc_length_of_stay" /><Txt label="12-Step?" k="twelve_step_involvement" /><Inp label="Longest Sobriety" k="longest_sobriety" /></div></PSec>
                    <PSec title="7. Mental Health"><Txt label="MH History (notes)" k="mental_health_history" /><CGrid jk="mh_conditions_checklist" items={[{key:'anxiety',label:'Anxiety'},{key:'schizophrenia',label:'Schizophrenia'},{key:'depression',label:'Depression'},{key:'schizoaffective',label:'Schizoaffective'},{key:'bipolar',label:'Bi-polar'},{key:'ocd',label:'OCD'},{key:'ptsd',label:'PTSD'},{key:'add',label:'ADD'},{key:'adhd',label:'ADHD'},{key:'learning_disability',label:'Learning Disability'}]} /></PSec>
                    <PSec title="8. Risk Assessment" open><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><Txt label="Suicide Risk Assessment" k="suicide_risk_assessment" /><div><label className={lc}>Suicide Risk Level</label><select value={f.suicide_risk_level ?? ''} onChange={e => set('suicide_risk_level', e.target.value)} className={ic}><option value="">— Select —</option><option value="none">None</option><option value="low">Low</option><option value="moderate">Moderate</option><option value="high">High</option></select></div><Txt label="Helplessness?" k="helplessness_hopelessness" /><Txt label="Abuse History?" k="abuse_history" /><Txt label="Paranoia/Hallucinations?" k="paranoia_hallucinations" /><Txt label="Traumatic Events?" k="traumatic_events" /><Txt label="Self-Harm?" k="self_harm_history" /><Txt label="Eating Disorder?" k="eating_disorder" /><Txt label="Sex Offender?" k="sex_offender_registry" /><Txt label="Fire History?" k="fire_history" /></div></PSec>
                    <PSec title="9. ADLs / Social"><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><Txt label="ADL Impact?" k="adl_impact" /><Txt label="Marital Problems?" k="marital_problems" /><Txt label="Employed?" k="currently_employed" /><Txt label="Occupation Jeopardy?" k="occupation_jeopardy" /><Txt label="FMLA?" k="short_term_disability_fmla" /><Txt label="Living Situation?" k="living_situation" /><Txt label="Children?" k="children" /><Txt label="Family Support?" k="family_support" /><Txt label="Family Addiction/MH?" k="family_addiction_mh_history" /></div></PSec>
                    <PSec title="10. Legal"><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><Txt label="Legal History" k="legal_history" /><Txt label="Pending Court Cases?" k="pending_court_cases" /></div></PSec>
                    <PSec title="11. Pregnancy / Hospitalization"><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><Txt label="Pregnant?" k="is_pregnant" /><Txt label="Recent Hospitalizations?" k="recent_hospitalizations" /><Txt label="Nicotine Use?" k="nicotine_use" /><Txt label="When/Why Hospitalized?" k="when_why_hospitalized" /></div></PSec>
                    <PSec title="12. Physical / Medical"><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><Inp label="Height" k="pt_height" /><Inp label="Weight" k="pt_weight" /></div><p className="text-[10px] font-semibold text-(--ink-soft) uppercase mt-2">Conditions</p><CGrid jk="physical_conditions_checklist" items={[{key:'high_blood_pressure',label:'High BP'},{key:'heart_chest_pain',label:'Heart/Chest Pain'},{key:'asthma_copd',label:'Asthma/COPD'},{key:'heart_disease',label:'Heart Disease'},{key:'seizures',label:'Seizures'},{key:'hiv_aids',label:'HIV/AIDS'},{key:'liver_disease',label:'Liver Disease'},{key:'tuberculosis',label:'Tuberculosis'},{key:'chronic_pain',label:'Chronic Pain'},{key:'ulcers_gi',label:'Ulcers/GI'},{key:'hepatitis_c',label:'Hepatitis C'},{key:'bloody_cough',label:'Bloody Cough'},{key:'obesity',label:'Obesity'}]} /><div className="grid grid-cols-1 md:grid-cols-2 gap-3 mt-2"><Txt label="Other Details" k="physical_other_details" /><Txt label="Rx Medications" k="prescription_medications_detail" /><Txt label="Allergies" k="known_allergies" /><Txt label="Prescribed Med History" k="prescribed_medication_history" /><Txt label="Dietary Restrictions?" k="dietary_restrictions" /><Txt label="Willing to Change Meds?" k="willing_to_change_medications" /></div></PSec>
                    <PSec title="13. Completion / Approval"><Chk label="Pre Screen Complete" k="pre_screen_complete" /><div className="grid grid-cols-1 md:grid-cols-2 gap-3 mt-2"><Inp label="Program" k="ps_program" /><Inp label="Approval Status" k="ps_approval_status" /><Txt label="Clinical Info Needed" k="clinical_info_needed" /><Inp label="PA Reviewed By" k="pa_reviewed_by_name" /><Txt label="Medical Info Needed" k="medical_info_needed" /></div></PSec>
                    <div className="flex gap-2 pt-1">
                      <button onClick={editingPreScreen ? handleUpdatePreScreen : handleCreatePreScreen} className="px-3 py-1.5 rounded-lg bg-(--accent-2-soft) border border-(--accent-2-line) text-violet-300 text-xs font-medium hover:bg-violet-500/30 transition-colors">{editingPreScreen ? 'Save Changes' : 'Create Pre-Screen'}</button>
                      <button onClick={() => { setShowNewPreScreen(false); setEditingPreScreen(null); resetPreScreenForm() }} className="px-3 py-1.5 rounded-lg bg-(--surface-2) border border-(--hairline) text-(--ink-soft) text-xs hover:text-(--ink) transition-colors">Cancel</button>
                    </div>
                  </div>)
                })()}

                {sendToClinicalId && (
                  <div className="rounded-lg bg-(--surface-2) border border-(--warn-line) p-4 space-y-3">
                    <p className="text-xs font-semibold text-(--warn)">Assign to Clinical Reviewer</p>
                    <select value={selectedClinicalUserId || ''} onChange={e => setSelectedClinicalUserId(e.target.value ? Number(e.target.value) : null)}
                      className="w-full px-2 py-1.5 rounded-lg bg-(--surface) border border-(--hairline) text-(--ink) text-xs focus:outline-none focus:border-(--warn-line)">
                      <option value="">— Select team member —</option>
                      {teamMembers.map(m => { const name = [m.first_name, m.last_name].filter(Boolean).join(' ') || m.email; return <option key={m.user_id} value={String(m.user_id)}>{name}</option> })}
                    </select>
                    <div className="flex gap-2">
                      <button onClick={handleSendToClinical} disabled={!selectedClinicalUserId} className="px-3 py-1.5 rounded-lg bg-(--warn-soft) border border-(--warn-line) text-(--warn) text-xs font-medium hover:bg-(--warn)/30 transition-colors disabled:opacity-40">Send to Clinical</button>
                      <button onClick={() => { setSendToClinicalId(null); setSelectedClinicalUserId(null) }} className="px-3 py-1.5 rounded-lg bg-(--surface-2) border border-(--hairline) text-(--ink-soft) text-xs hover:text-(--ink) transition-colors">Cancel</button>
                    </div>
                  </div>
                )}

                {preScreens.length === 0 && !showNewPreScreen && (
                  <p className="text-xs text-(--ink-mute) py-2 text-center">No pre-screens yet</p>
                )}
                {preScreens.map(ps => (
                  <div key={ps.id} className="rounded-lg bg-(--surface-2) border border-(--hairline) p-3 space-y-2">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <span className={`text-[10px] px-1.5 py-0.5 rounded-full font-medium ${STATUS_COLORS[ps.status] || STATUS_COLORS.draft}`}>{ps.status.replace('_', ' ')}</span>
                        {ps.suicide_risk_level && ps.suicide_risk_level !== 'none' && (<span className={`text-[10px] px-1.5 py-0.5 rounded-full font-medium ${RISK_COLORS[ps.suicide_risk_level] || RISK_COLORS.none}`}>Risk: {ps.suicide_risk_level}</span>)}
                        <span className="text-[10px] text-(--ink-mute)">{new Date(ps.created_at).toLocaleDateString()}</span>
                        {ps.pre_screen_name && <span className="text-xs text-(--ink) font-medium">{ps.pre_screen_name}</span>}
                      </div>
                      <div className="flex items-center gap-1">
                        {ps.status !== 'cleared' && ps.status !== 'rejected' && (<>
                          <button onClick={() => openEditPreScreen(ps)} className="p-1 text-(--ink-mute) hover:text-(--accent) transition-colors" title="Edit"><Edit className="w-3.5 h-3.5" /></button>
                          <button onClick={() => setSendToClinicalId(ps.id)} className="p-1 text-(--ink-mute) hover:text-(--warn) transition-colors" title="Send to Clinical"><UserPlus className="w-3.5 h-3.5" /></button>
                        </>)}
                        {(ps.status === 'in_review' || ps.status === 'submitted') && (
                          <button onClick={() => handleClearPreScreen(ps.id)} className="p-1 text-(--ink-mute) hover:text-(--ok) transition-colors" title="Mark Cleared"><CheckCircle2 className="w-3.5 h-3.5" /></button>
                        )}
                      </div>
                    </div>
                    <div className="flex flex-wrap gap-3 text-[10px] text-(--ink-mute)">
                      {ps.submitted_by_name && <span>By {ps.submitted_by_name}</span>}
                      {ps.assigned_clinical_name && <span>Assigned to {ps.assigned_clinical_name}</span>}
                      {ps.cleared_by_name && <span>Cleared by {ps.cleared_by_name}</span>}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {showNewTask && (
          <NewTaskModal onClose={() => setShowNewTask(false)} onCreate={handleCreateTask} teamMembers={teamMembers} relatedName={opportunityName} />
        )}
        {showVobModal && opp.lead_id && leadData && (
          <RunVobCheckModal
            isOpen={showVobModal}
            onClose={() => setShowVobModal(false)}
            lead={{ ...leadData, id: opp.lead_id } as any}
            onSuccess={handleVobCheckSuccess}
          />
        )}

        {/* Delete confirmation modal */}
        {showDeleteConfirm && (
          <div onClick={() => setShowDeleteConfirm(false)} className="fixed inset-0 z-[100] flex items-center justify-center bg-black/60 p-4">
            <div onClick={(e) => e.stopPropagation()} className="w-full max-w-sm rounded-2xl border border-(--hairline-2) bg-(--surface-2) shadow-2xl overflow-hidden">
              <div className="px-6 py-4 border-b border-(--hairline-2)">
                <h3 className="text-base font-bold text-(--ink)">Delete Prospect</h3>
              </div>
              <div className="px-6 py-5">
                <p className="text-sm text-(--ink-soft)">
                  Are you sure you want to delete <span className="font-semibold text-(--ink)">{opportunityName}</span>?
                </p>
                <p className="text-xs text-(--ink-mute) mt-2">This action can be restored later.</p>
              </div>
              <div className="px-6 py-4 border-t border-(--hairline-2) bg-(--surface-2)/80 flex items-center justify-end gap-3">
                <button onClick={() => setShowDeleteConfirm(false)} disabled={deleting}
                  className="px-5 py-2 rounded-lg border border-(--hairline-2)/60 text-(--ink-soft) text-sm font-medium hover:bg-(--surface-3) hover:text-(--ink) transition-colors disabled:opacity-40">
                  Cancel
                </button>
                <button onClick={handleDelete} disabled={deleting}
                  className="px-5 py-2 rounded-lg bg-(--accent-2) text-(--ink) text-sm font-semibold hover:bg-(--accent-2) transition-colors disabled:opacity-40">
                  {deleting ? 'Deleting\u2026' : 'Delete'}
                </button>
              </div>
            </div>
          </div>
        )}
        <NoteModal
          open={showNoteModal}
          onClose={() => setShowNoteModal(false)}
          onSave={(title, body) => postNote(title, body)}
          relatedName={opportunityName}
          saving={posting}
        />
        <PitchNoteModal
          open={showPitchNoteModal}
          onClose={() => setShowPitchNoteModal(false)}
          onSave={handleSavePitchNote}
          saving={pitchNoteSaving}
        />
      </CRMLayout>
    )
  }

  return (
    <CRMLayout breadcrumbs={[
      { label: 'Sales Hub', path: crmBase },
      { label: 'Prospects', path: `${crmBase}/prospects` },
      { label: opportunityName },
    ]}>
      <div className="p-6 max-w-[1400px] mx-auto">

        {/* ================================================================
            SALESFORCE-STYLE HEADER CARD
        ================================================================ */}
        <div className="rounded-xl border border-(--hairline) bg-(--surface-2) overflow-hidden mb-6 shadow-lg">
          {/* Row 1: Icon + Name + Action Buttons */}
          <div className="px-5 py-4 border-b border-(--hairline)">
            <div className="flex items-start justify-between gap-4">
              <div className="flex items-center gap-3.5 min-w-0">
                <div className="w-12 h-12 rounded-lg bg-(--warn-soft)0/15 border border-(--warn)/25 flex items-center justify-center shrink-0">
                  <Trophy className="w-6 h-6 text-(--warn)" />
                </div>
                <div className="min-w-0">
                  <p className="text-[11px] text-(--ink-soft) uppercase tracking-wider font-medium mb-0.5">Prospect</p>
                  <h1 className="text-(--ink) font-bold text-lg leading-tight truncate max-w-[500px]">{opportunityName}</h1>
                </div>
              </div>
              {/* Action buttons */}
              <div className="flex items-center gap-1.5 flex-wrap justify-end shrink-0">
                <button className="px-3 py-1.5 rounded-md border border-(--hairline-2)/60 text-(--ink-soft) text-[11px] font-medium hover:bg-(--surface-3) hover:text-(--ink) transition-colors flex items-center gap-1">
                  <Plus className="w-3 h-3" /> Follow
                </button>
                <button className="px-3 py-1.5 rounded-md border border-(--hairline-2)/60 text-(--ink-soft) text-[11px] font-medium hover:bg-(--surface-3) hover:text-(--ink) transition-colors">
                  New VOB
                </button>
                <button
                  onClick={() => { if (opp.lead_id) { resetPreScreenForm(); setEditingPreScreen(null); setShowNewPreScreen(true); setTimeout(() => document.getElementById('prescreen-panel')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 100) } }}
                  className="px-3 py-1.5 rounded-md border border-(--hairline-2)/60 text-(--ink-soft) text-[11px] font-medium hover:bg-(--surface-3) hover:text-(--ink) transition-colors"
                >
                  New Prescreen
                </button>
                <button
                  onClick={() => setShowNewTask(true)}
                  className="px-3 py-1.5 rounded-md border border-(--hairline-2)/60 text-(--ink-soft) text-[11px] font-medium hover:bg-(--surface-3) hover:text-(--ink) transition-colors"
                >
                  New Task
                </button>
                <button
                  onClick={() => setShowNoteModal(true)}
                  className="px-3 py-1.5 rounded-md border border-(--hairline-2)/60 text-(--ink-soft) text-[11px] font-medium hover:bg-(--surface-3) hover:text-(--ink) transition-colors"
                >
                  New Note
                </button>
                {opp.is_deleted ? (
                  <button
                    onClick={handleRestore}
                    disabled={restoring}
                    className="px-3 py-1.5 rounded-md border border-(--ok-line) bg-(--ok-soft) text-(--ok) text-[11px] font-semibold hover:bg-(--ok-soft) transition-colors disabled:opacity-40 flex items-center gap-1.5"
                  >
                    <ArchiveRestore className="w-3.5 h-3.5" />
                    {restoring ? 'Restoring…' : 'Restore'}
                  </button>
                ) : (
                  !orgCrmConfig.disable_lead_delete && (
                    <button
                      onClick={() => setShowDeleteConfirm(true)}
                      className="px-3 py-1.5 rounded-md border border-(--hairline-2)/60 text-(--ink-soft) text-[11px] font-medium hover:bg-(--accent-2-soft) hover:text-(--accent-2) hover:border-(--accent-2-line) transition-colors disabled:opacity-40"
                    >
                      Delete
                    </button>
                  )
                )}
                <button
                  onClick={() => setShowPitchNoteModal(true)}
                  className="px-3 py-1.5 rounded-md border border-(--hairline-2)/60 text-(--ink-soft) text-[11px] font-medium hover:bg-(--surface-3) hover:text-(--ink) transition-colors"
                >
                  New Pitch Note
                </button>
                <button
                  onClick={() => setShowReferOutModal(true)}
                  className="px-3 py-1.5 rounded-md border border-(--hairline-2)/60 text-(--ink-soft) text-[11px] font-medium hover:bg-(--surface-3) hover:text-(--ink) transition-colors"
                >
                  Refer Out
                </button>
              </div>
            </div>
          </div>

          {/* Row 2: Key fields */}
          <div className="px-5 py-3 border-b border-(--hairline) flex items-center gap-10 flex-wrap">
            <div>
              <p className="text-[10px] text-(--ink-mute) uppercase tracking-wider mb-0.5">Account Name</p>
              <p className="text-sm text-(--accent) font-medium cursor-pointer hover:underline">
                {opp.contact_name || opportunityName}
              </p>
            </div>
            <div>
              <p className="text-[10px] text-(--ink-mute) uppercase tracking-wider mb-0.5">Prospect Owner</p>
              <div className="flex items-center gap-1.5">
                {ownerName !== '—' && <MiniAvatar name={ownerName} />}
                <p className="text-sm text-(--ink) font-medium">{ownerName}</p>
              </div>
            </div>
            <div>
              <p className="text-[10px] text-(--ink-mute) uppercase tracking-wider mb-0.5">Prospect Source</p>
              <p className="text-sm text-(--ink)">{opp.lead_source || '—'}</p>
            </div>
          </div>

          {/* Row 3: Stage pipeline */}
          <div className="px-5 py-3">
            <StagePipeline
              currentStage={currentStage}
              stages={STAGES}
              onStageClick={handleStageClick}
              onChangeClosedStage={() => {
                const closedStages = STAGES.filter(s => s.toLowerCase().startsWith('closed'))
                if (closedStages.length > 1) {
                  const next = closedStages.find(s => s !== currentStage) || closedStages[0]
                  handleStageClick(next)
                }
              }}
            />
          </div>
        </div>

        {/* ================================================================
            TWO-COLUMN BODY
        ================================================================ */}
        <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">

          {/* LEFT: Main detail sections */}
          <div className="xl:col-span-2 space-y-0">

            {/* Prospect Details */}
            <Section icon={Trophy} title="Prospect Details" accent="emerald">
              <Field label="Name" value={opp.name} fieldKey="name" onSave={handleFieldSave} />
              <Field label="Stage" value={currentStage} fieldKey="stage_name" fieldType="select" options={stageOptions} onSave={handleFieldSave} />
              <Field label="Amount" value={opp.amount != null ? String(opp.amount) : null} fieldKey="amount" fieldType="number" prefix="$" onSave={handleFieldSave} />
              <Field label="Probability" value={opp.probability != null ? String(opp.probability) : null} fieldKey="probability" fieldType="number" suffix="%" onSave={handleFieldSave} />
              <Field label="Expected Revenue" value={opp.expected_revenue != null ? String(opp.expected_revenue) : null} fieldKey="expected_revenue" fieldType="number" prefix="$" onSave={handleFieldSave} />
              <Field label="Close Date" value={opp.close_date ? new Date(opp.close_date).toLocaleDateString() : null} fieldKey="close_date" fieldType="date" onSave={handleFieldSave} />
              <Field label="Is Won" value={opp.is_won ? 'Yes' : 'No'} fieldKey="is_won" fieldType="boolean" onSave={handleFieldSave} />
              <Field label="Is Closed" value={opp.is_closed ? 'Yes' : 'No'} fieldKey="is_closed" fieldType="boolean" onSave={handleFieldSave} />
              <Field label="Prospect Type" value={opp.opportunity_type} fieldKey="opportunity_type" onSave={handleFieldSave} />
              <Field label="Prospect Source" value={opp.lead_source} fieldKey="lead_source" fieldType="select" options={leadSourceOptions} onSave={handleFieldSave} />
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

            {/* Related Contacts (Contact Roles) */}
            <div className="rounded-xl border border-(--hairline-2) bg-(--surface) overflow-hidden mb-4 border-l-[3px] border-l-pink-500">
              <div className="flex items-center justify-between px-4 py-2.5 border-b border-(--hairline) bg-pink-500/5">
                <div className="flex items-center gap-2">
                  <Heart className="w-3.5 h-3.5 text-pink-400" />
                  <span className="text-xs font-semibold text-(--ink) uppercase tracking-wide">Related Contacts</span>
                  {contactRoles.length > 0 && (
                    <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-pink-500/10 text-pink-300 font-medium">{contactRoles.length}</span>
                  )}
                </div>
                <button
                  onClick={() => { setShowAddContactRole(true); setContactSearchQuery(''); setContactSearchResults([]); setContactRoleForm({ contact_id: '', relationship_type: 'mother', is_primary: false, notes: '' }) }}
                  className="text-pink-400 hover:text-pink-300 transition-colors" title="Add Related Contact"
                >
                  <UserPlus className="w-4 h-4" />
                </button>
              </div>

              <div className="p-3 space-y-2">
                {contactRoles.length === 0 && !showAddContactRole && (
                  <p className="text-xs text-(--ink-mute) text-center py-4">No related contacts yet</p>
                )}

                {contactRoles.map((role) => (
                  <div key={role.id} className="flex items-center justify-between px-3 py-2.5 rounded-lg bg-(--surface-2) border border-(--hairline) group">
                    <div className="flex items-center gap-3 min-w-0">
                      <div className="w-8 h-8 rounded-full bg-pink-500/10 flex items-center justify-center flex-shrink-0">
                        <span className="text-xs font-bold text-pink-400 uppercase">
                          {role.contact_name?.charAt(0) || '?'}
                        </span>
                      </div>
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="text-sm font-medium text-(--ink) truncate">{role.contact_name || 'Unknown'}</span>
                          <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-pink-500/10 text-pink-300 font-medium capitalize">{role.relationship_type}</span>
                          {role.is_primary && (
                            <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-(--accent-soft) text-(--accent) font-medium">Primary</span>
                          )}
                        </div>
                        <div className="flex items-center gap-3 text-[11px] text-(--ink-mute) mt-0.5">
                          {role.contact_phone && <span>{role.contact_phone}</span>}
                          {role.contact_email && <span>{role.contact_email}</span>}
                        </div>
                        {role.notes && <p className="text-[11px] text-(--ink-soft) mt-0.5">{role.notes}</p>}
                      </div>
                    </div>
                    <button
                      onClick={async () => {
                        if (!confirm('Remove this contact from this prospect?')) return
                        try {
                          await crmApi.removeContactRole(oppId, role.id)
                          setContactRoles(contactRoles.filter(r => r.id !== role.id))
                        } catch (e) { console.error(e) }
                      }}
                      className="opacity-0 group-hover:opacity-100 p-1.5 rounded hover:bg-(--surface-3) text-(--ink-mute) hover:text-(--crit) transition-all"
                      title="Remove"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}

                {/* Add Contact Role Form */}
                {showAddContactRole && (
                  <div className="rounded-lg border border-pink-500/30 bg-pink-500/5 p-3 space-y-3">
                    {/* Contact search */}
                    <div>
                      <label className="text-[10px] text-(--ink-mute) uppercase tracking-wider font-semibold mb-1 block">Search Contact</label>
                      <input
                        type="text"
                        value={contactSearchQuery}
                        onChange={async (e) => {
                          const q = e.target.value
                          setContactSearchQuery(q)
                          if (q.length < 2) { setContactSearchResults([]); return }
                          try {
                            const res = await contactApi.list({ search: q, page_size: 10 })
                            setContactSearchResults((res.contacts || []).map((c: any) => ({
                              id: c.id, full_name: c.full_name, phone: c.phone, email: c.email,
                            })))
                          } catch { setContactSearchResults([]) }
                        }}
                        placeholder="Type a name or phone..."
                        className="w-full px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline-2) text-sm text-(--ink) focus:outline-none focus:border-pink-400"
                      />
                      {contactSearchResults.length > 0 && !contactRoleForm.contact_id && (
                        <div className="mt-1 rounded-lg border border-(--hairline) bg-(--surface) max-h-40 overflow-y-auto">
                          {contactSearchResults.map((c) => (
                            <button
                              key={c.id}
                              onClick={() => {
                                setContactRoleForm({ ...contactRoleForm, contact_id: c.id })
                                setContactSearchQuery(c.full_name)
                                setContactSearchResults([])
                              }}
                              className="w-full text-left px-3 py-2 hover:bg-(--surface-2) text-sm text-(--ink) border-b border-(--hairline) last:border-0"
                            >
                              <span className="font-medium">{c.full_name}</span>
                              {c.phone && <span className="text-(--ink-mute) ml-2 text-xs">{c.phone}</span>}
                            </button>
                          ))}
                        </div>
                      )}
                      {contactRoleForm.contact_id && (
                        <div className="mt-1 flex items-center gap-2">
                          <span className="text-xs text-pink-300">Selected: {contactSearchQuery}</span>
                          <button onClick={() => { setContactRoleForm({ ...contactRoleForm, contact_id: '' }); setContactSearchQuery('') }} className="text-xs text-(--ink-mute) hover:text-(--crit)">Clear</button>
                        </div>
                      )}
                    </div>

                    {/* Relationship select */}
                    <div>
                      <label className="text-[10px] text-(--ink-mute) uppercase tracking-wider font-semibold mb-1 block">Relationship</label>
                      <select
                        value={contactRoleForm.relationship_type}
                        onChange={(e) => setContactRoleForm({ ...contactRoleForm, relationship_type: e.target.value })}
                        className="w-full px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline-2) text-sm text-(--ink) focus:outline-none focus:border-pink-400"
                      >
                        <option value="self">Self (Patient)</option>
                        <option value="mother">Mother</option>
                        <option value="father">Father</option>
                        <option value="spouse">Spouse</option>
                        <option value="sibling">Sibling</option>
                        <option value="child">Child</option>
                        <option value="friend">Friend</option>
                        <option value="guardian">Legal Guardian</option>
                        <option value="counselor">Counselor / Therapist</option>
                        <option value="other">Other</option>
                      </select>
                    </div>

                    {/* Primary + Notes */}
                    <div className="flex items-center gap-4">
                      <label className="flex items-center gap-2 text-xs text-(--ink-soft) cursor-pointer">
                        <input
                          type="checkbox"
                          checked={contactRoleForm.is_primary}
                          onChange={(e) => setContactRoleForm({ ...contactRoleForm, is_primary: e.target.checked })}
                          className="rounded border-(--hairline-2)"
                        />
                        Primary Contact
                      </label>
                    </div>

                    <input
                      type="text"
                      value={contactRoleForm.notes}
                      onChange={(e) => setContactRoleForm({ ...contactRoleForm, notes: e.target.value })}
                      placeholder="Notes (optional)"
                      className="w-full px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline-2) text-sm text-(--ink) focus:outline-none focus:border-pink-400"
                    />

                    {/* Actions */}
                    <div className="flex items-center justify-end gap-2">
                      <button
                        onClick={() => setShowAddContactRole(false)}
                        className="px-3 py-1.5 rounded-lg text-xs font-medium text-(--ink-soft) hover:text-(--ink)"
                      >
                        Cancel
                      </button>
                      <button
                        disabled={!contactRoleForm.contact_id || contactRoleSaving}
                        onClick={async () => {
                          setContactRoleSaving(true)
                          try {
                            const role = await crmApi.addContactRole(oppId, {
                              contact_id: contactRoleForm.contact_id,
                              relationship_type: contactRoleForm.relationship_type,
                              is_primary: contactRoleForm.is_primary,
                              notes: contactRoleForm.notes || undefined,
                            })
                            setContactRoles([...contactRoles, role])
                            setShowAddContactRole(false)
                          } catch (e: any) {
                            alert(e.message || 'Failed to add contact role')
                          } finally {
                            setContactRoleSaving(false)
                          }
                        }}
                        className="px-4 py-1.5 rounded-lg bg-pink-500 text-white text-xs font-semibold hover:bg-pink-600 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                      >
                        {contactRoleSaving ? 'Adding...' : 'Add'}
                      </button>
                    </div>
                  </div>
                )}
              </div>
            </div>

            {/* ---- Lead-specific sections (only for lead-backed records) ---- */}
            {isLead && leadData && (
              <>
                {/* Lead Info */}
                <Section icon={ClipboardList} title="Prospect Information" accent="emerald">
                  <Field label="Prospect Status" value={leadData.status}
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
                  <Field label="Prospect Score" value={leadData.lead_score != null ? String(leadData.lead_score) : '0'} editable={false} />
                  <Field label="Status Flag" value={
                    leadData.lead_status_flag && leadData.lead_status_flag !== 'none' ? (
                      <span className={`inline-block w-3 h-3 rounded-full ${
                        leadData.lead_status_flag === 'red' ? 'bg-(--crit)' :
                        leadData.lead_status_flag === 'yellow' ? 'bg-(--warn-soft)0' :
                        leadData.lead_status_flag === 'green' ? 'bg-(--ok)' : ''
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

            {/* Pre-Screen Records — renders for ANY opportunity with a lead_id */}
            {opp.lead_id && (
                <div id="prescreen-panel" className="rounded-xl border border-(--hairline-2) bg-(--surface) overflow-hidden mb-4 border-l-[3px] border-l-violet-500">
                  <div className="flex items-center justify-between px-4 py-2.5 border-b border-(--hairline) bg-violet-500/5">
                    <div className="flex items-center gap-2">
                      <ClipboardList className="w-3.5 h-3.5 text-(--accent-2)" />
                      <span className="text-xs font-semibold text-(--ink) uppercase tracking-wide">Pre-Screens</span>
                      {preScreens.length > 0 && (
                        <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-(--accent-2-soft) text-violet-300 font-medium">{preScreens.length}</span>
                      )}
                    </div>
                    <button
                      onClick={() => { resetPreScreenForm(); setEditingPreScreen(null); setShowNewPreScreen(true); setTimeout(() => document.getElementById('prescreen-panel')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 100) }}
                      className="text-(--accent-2) hover:text-violet-300 transition-colors" title="New Pre-Screen"
                    >
                      <Plus className="w-4 h-4" />
                    </button>
                  </div>

                  <div className="p-3 space-y-3">
                    {/* Create / Edit form */}
                    {(showNewPreScreen || editingPreScreen) && (() => {
                      const f = preScreenForm
                      const set = (key: string, val: any) => setPreScreenForm({ ...f, [key]: val })
                      const ic = 'mt-1 w-full px-2 py-1.5 rounded-lg bg-(--surface) border border-(--hairline) text-(--ink) text-xs focus:outline-none focus:border-violet-500/40'
                      const lc = 'text-[10px] uppercase tracking-wider text-(--ink-mute)'
                      const Inp = ({ label: l, k, type = 'text' }: { label: string; k: string; type?: string }) => (
                        <div><label className={lc}>{l}</label><input type={type} value={f[k] ?? ''} onChange={e => set(k, type === 'number' ? (e.target.value ? Number(e.target.value) : '') : e.target.value)} className={ic} /></div>
                      )
                      const Txt = ({ label: l, k }: { label: string; k: string }) => (
                        <div><label className={lc}>{l}</label><textarea rows={2} value={f[k] ?? ''} onChange={e => set(k, e.target.value)} className={ic + ' resize-none'} /></div>
                      )
                      const Chk = ({ label: l, k }: { label: string; k: string }) => (
                        <label className="flex items-center gap-2 text-xs text-(--ink-soft) cursor-pointer"><input type="checkbox" checked={!!f[k]} onChange={e => set(k, e.target.checked)} className="rounded border-(--hairline-2) bg-(--surface-2) text-(--accent-2)" />{l}</label>
                      )
                      const CGrid = ({ jk, items }: { jk: string; items: { key: string; label: string }[] }) => {
                        const obj = (f[jk] || {}) as Record<string, boolean>
                        return (<div className="grid grid-cols-2 md:grid-cols-3 gap-2">{items.map(it => (<label key={it.key} className="flex items-center gap-2 text-xs text-(--ink-soft) cursor-pointer"><input type="checkbox" checked={!!obj[it.key]} onChange={e => set(jk, { ...obj, [it.key]: e.target.checked })} className="rounded border-(--hairline-2) bg-(--surface-2) text-(--accent-2)" />{it.label}</label>))}</div>)
                      }
                      const PSec = ({ title: t, children: ch, open: o = false }: { title: string; children: React.ReactNode; open?: boolean }) => {
                        const [isO, setO] = useState(o)
                        return (<div className="border border-(--hairline) rounded-lg overflow-hidden"><button type="button" onClick={() => setO(!isO)} className="w-full flex items-center justify-between px-3 py-2 bg-(--surface-2) text-xs font-semibold text-(--ink-soft) hover:text-(--ink) transition-colors">{t}<ChevronDown className={`w-3.5 h-3.5 transition-transform ${isO ? 'rotate-180' : ''}`} /></button>{isO && <div className="p-3 space-y-3">{ch}</div>}</div>)
                      }
                      return (
                      <div className="rounded-lg bg-(--surface-2) border border-(--hairline) p-4 space-y-3">
                        <p className="text-xs font-semibold text-(--ink)">{editingPreScreen ? 'Edit Pre-Screen' : 'New Pre-Screen'}</p>
                        <PSec title="1. Identity / Header" open><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><Inp label="Pre Screen Name" k="pre_screen_name" /><Inp label="First Name Last Initial" k="first_name_last_initial" /><Inp label="Age" k="age" type="number" /><Inp label="BMI" k="bmi" type="number" /><Inp label="Insurance Provider" k="ps_insurance_provider" /><Inp label="Created Date" k="created_date_custom" type="date" /></div></PSec>
                        <PSec title="2. Consequences"><Txt label="Consequences / Contributing Factors" k="consequences_contributing_factors" /></PSec>
                        <PSec title="3. Alcohol Use"><Chk label="Alcohol Use" k="alcohol_use" /><div className="grid grid-cols-1 md:grid-cols-2 gap-3 mt-2"><Inp label="Last Use" k="alcohol_last_use" /><Inp label="Amount" k="alcohol_amount" /><Inp label="Frequency" k="alcohol_frequency" /><Inp label="Length of Use" k="alcohol_length_of_use" /></div></PSec>
                        <PSec title="4. Substances">{[1, 2, 3].map(n => (<div key={n} className="space-y-2"><p className="text-[10px] font-semibold text-(--ink-soft) uppercase">Substance {n}</p><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><Inp label="Substance" k={`substance_${n}_name`} /><Inp label="DOLU" k={`substance_${n}_dolu`} /><Inp label="Amount" k={`substance_${n}_amount`} /><Inp label="Frequency" k={`substance_${n}_frequency`} /><Inp label="Length of Use" k={`substance_${n}_length_of_use`} /></div></div>))}<Txt label="Other Substances" k="other_substances" /></PSec>
                        <PSec title="5. Overdose / Withdrawal"><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><Txt label="Ever Overdosed?" k="ever_overdosed" /><Txt label="Seizures/Blackouts/DTs?" k="seizures_blackouts_dts" /><Txt label="Current/Past Withdrawal?" k="current_past_withdrawal" /><Txt label="Other Addictions?" k="other_addictions" /></div><p className="text-[10px] font-semibold text-(--ink-soft) uppercase mt-2">Withdrawal Symptoms</p><CGrid jk="withdrawal_symptoms_checklist" items={[{key:'agitation',label:'Agitation'},{key:'hypersensitivity',label:'Hypersensitivity'},{key:'anxiety',label:'Anxiety'},{key:'insomnia',label:'Insomnia'},{key:'chills',label:'Chills'},{key:'nausea',label:'Nausea'},{key:'depression',label:'Depression'},{key:'shakes_tremors',label:'Shakes/Tremors'},{key:'diarrhea',label:'Diarrhea'},{key:'sweats',label:'Sweats'},{key:'high_blood_pressure',label:'High BP'},{key:'vomiting',label:'Vomiting'}]} /></PSec>
                        <PSec title="6. Treatment History"><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><Txt label="Been to Treatment?" k="been_to_treatment" /><Inp label="How Many Times?" k="treatment_times" type="number" /><Txt label="Last 3 Centers" k="last_3_treatment_centers" /><Txt label="LOC & Length of Stay" k="loc_length_of_stay" /><Txt label="12-Step?" k="twelve_step_involvement" /><Inp label="Longest Sobriety" k="longest_sobriety" /></div></PSec>
                        <PSec title="7. Mental Health"><Txt label="MH History (notes)" k="mental_health_history" /><CGrid jk="mh_conditions_checklist" items={[{key:'anxiety',label:'Anxiety'},{key:'schizophrenia',label:'Schizophrenia'},{key:'depression',label:'Depression'},{key:'schizoaffective',label:'Schizoaffective'},{key:'bipolar',label:'Bi-polar'},{key:'ocd',label:'OCD'},{key:'ptsd',label:'PTSD'},{key:'add',label:'ADD'},{key:'adhd',label:'ADHD'},{key:'learning_disability',label:'Learning Disability'}]} /></PSec>
                        <PSec title="8. Risk Assessment" open><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><Txt label="Suicide Risk Assessment" k="suicide_risk_assessment" /><div><label className={lc}>Suicide Risk Level</label><select value={f.suicide_risk_level ?? ''} onChange={e => set('suicide_risk_level', e.target.value)} className={ic}><option value="">— Select —</option><option value="none">None</option><option value="low">Low</option><option value="moderate">Moderate</option><option value="high">High</option></select></div><Txt label="Helplessness?" k="helplessness_hopelessness" /><Txt label="Abuse History?" k="abuse_history" /><Txt label="Paranoia/Hallucinations?" k="paranoia_hallucinations" /><Txt label="Traumatic Events?" k="traumatic_events" /><Txt label="Self-Harm?" k="self_harm_history" /><Txt label="Eating Disorder?" k="eating_disorder" /><Txt label="Sex Offender?" k="sex_offender_registry" /><Txt label="Fire History?" k="fire_history" /></div></PSec>
                        <PSec title="9. ADLs / Social"><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><Txt label="ADL Impact?" k="adl_impact" /><Txt label="Marital Problems?" k="marital_problems" /><Txt label="Employed?" k="currently_employed" /><Txt label="Occupation Jeopardy?" k="occupation_jeopardy" /><Txt label="FMLA?" k="short_term_disability_fmla" /><Txt label="Living Situation?" k="living_situation" /><Txt label="Children?" k="children" /><Txt label="Family Support?" k="family_support" /><Txt label="Family Addiction/MH?" k="family_addiction_mh_history" /></div></PSec>
                        <PSec title="10. Legal"><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><Txt label="Legal History" k="legal_history" /><Txt label="Pending Court Cases?" k="pending_court_cases" /></div></PSec>
                        <PSec title="11. Pregnancy / Hospitalization"><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><Txt label="Pregnant?" k="is_pregnant" /><Txt label="Recent Hospitalizations?" k="recent_hospitalizations" /><Txt label="Nicotine Use?" k="nicotine_use" /><Txt label="When/Why Hospitalized?" k="when_why_hospitalized" /></div></PSec>
                        <PSec title="12. Physical / Medical"><div className="grid grid-cols-1 md:grid-cols-2 gap-3"><Inp label="Height" k="pt_height" /><Inp label="Weight" k="pt_weight" /></div><p className="text-[10px] font-semibold text-(--ink-soft) uppercase mt-2">Conditions</p><CGrid jk="physical_conditions_checklist" items={[{key:'high_blood_pressure',label:'High BP'},{key:'heart_chest_pain',label:'Heart/Chest Pain'},{key:'asthma_copd',label:'Asthma/COPD'},{key:'heart_disease',label:'Heart Disease'},{key:'seizures',label:'Seizures'},{key:'hiv_aids',label:'HIV/AIDS'},{key:'liver_disease',label:'Liver Disease'},{key:'tuberculosis',label:'Tuberculosis'},{key:'chronic_pain',label:'Chronic Pain'},{key:'ulcers_gi',label:'Ulcers/GI'},{key:'hepatitis_c',label:'Hepatitis C'},{key:'bloody_cough',label:'Bloody Cough'},{key:'obesity',label:'Obesity'}]} /><div className="grid grid-cols-1 md:grid-cols-2 gap-3 mt-2"><Txt label="Other Details" k="physical_other_details" /><Txt label="Rx Medications" k="prescription_medications_detail" /><Txt label="Allergies" k="known_allergies" /><Txt label="Prescribed Med History" k="prescribed_medication_history" /><Txt label="Dietary Restrictions?" k="dietary_restrictions" /><Txt label="Willing to Change Meds?" k="willing_to_change_medications" /></div></PSec>
                        <PSec title="13. Completion / Approval"><Chk label="Pre Screen Complete" k="pre_screen_complete" /><div className="grid grid-cols-1 md:grid-cols-2 gap-3 mt-2"><Inp label="Program" k="ps_program" /><Inp label="Approval Status" k="ps_approval_status" /><Txt label="Clinical Info Needed" k="clinical_info_needed" /><Inp label="PA Reviewed By" k="pa_reviewed_by_name" /><Txt label="Medical Info Needed" k="medical_info_needed" /></div></PSec>
                        <div className="flex gap-2 pt-1">
                          <button onClick={editingPreScreen ? handleUpdatePreScreen : handleCreatePreScreen} className="px-3 py-1.5 rounded-lg bg-(--accent-2-soft) border border-(--accent-2-line) text-violet-300 text-xs font-medium hover:bg-violet-500/30 transition-colors">{editingPreScreen ? 'Save Changes' : 'Create Pre-Screen'}</button>
                          <button onClick={() => { setShowNewPreScreen(false); setEditingPreScreen(null); resetPreScreenForm() }} className="px-3 py-1.5 rounded-lg bg-(--surface-2) border border-(--hairline) text-(--ink-soft) text-xs hover:text-(--ink) transition-colors">Cancel</button>
                        </div>
                      </div>)
                    })()
                    }

                    {/* Send to Clinical modal */}
                    {sendToClinicalId && (
                      <div className="rounded-lg bg-(--surface-2) border border-(--warn-line) p-4 space-y-3">
                        <p className="text-xs font-semibold text-(--warn)">Assign to Clinical Reviewer</p>
                        <select value={selectedClinicalUserId || ''}
                          onChange={e => setSelectedClinicalUserId(e.target.value ? Number(e.target.value) : null)}
                          className="w-full px-2 py-1.5 rounded-lg bg-(--surface) border border-(--hairline) text-(--ink) text-xs focus:outline-none focus:border-(--warn-line)">
                          <option value="">— Select team member —</option>
                          {teamMembers.map(m => {
                            const name = [m.first_name, m.last_name].filter(Boolean).join(' ') || m.email
                            return <option key={m.user_id} value={String(m.user_id)}>{name}</option>
                          })}
                        </select>
                        <div className="flex gap-2">
                          <button onClick={handleSendToClinical} disabled={!selectedClinicalUserId}
                            className="px-3 py-1.5 rounded-lg bg-(--warn-soft) border border-(--warn-line) text-(--warn) text-xs font-medium hover:bg-(--warn)/30 transition-colors disabled:opacity-40"
                          >
                            Send to Clinical
                          </button>
                          <button onClick={() => { setSendToClinicalId(null); setSelectedClinicalUserId(null) }}
                            className="px-3 py-1.5 rounded-lg bg-(--surface-2) border border-(--hairline) text-(--ink-soft) text-xs hover:text-(--ink) transition-colors"
                          >
                            Cancel
                          </button>
                        </div>
                      </div>
                    )}

                    {/* Pre-screen record list */}
                    {preScreens.length === 0 && !showNewPreScreen && (
                      <p className="text-xs text-(--ink-mute) py-2 text-center">No pre-screens yet</p>
                    )}
                    {preScreens.map(ps => (
                      <div key={ps.id} className="rounded-lg bg-(--surface-2) border border-(--hairline) p-3 space-y-2">
                        {/* Header row */}
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-2">
                            <span className={`text-[10px] px-1.5 py-0.5 rounded-full font-medium ${STATUS_COLORS[ps.status] || STATUS_COLORS.draft}`}>
                              {ps.status.replace('_', ' ')}
                            </span>
                            {ps.suicide_risk_level && ps.suicide_risk_level !== 'none' && (
                              <span className={`text-[10px] px-1.5 py-0.5 rounded-full font-medium ${RISK_COLORS[ps.suicide_risk_level] || RISK_COLORS.none}`}>
                                Risk: {ps.suicide_risk_level}
                              </span>
                            )}
                            <span className="text-[10px] text-(--ink-mute)">
                              {new Date(ps.created_at).toLocaleDateString()}
                            </span>
                          </div>
                          <div className="flex items-center gap-1">
                            {ps.status !== 'cleared' && ps.status !== 'rejected' && (
                              <>
                                <button onClick={() => openEditPreScreen(ps)} className="p-1 text-(--ink-mute) hover:text-(--accent) transition-colors" title="Edit">
                                  <Edit className="w-3.5 h-3.5" />
                                </button>
                                <button onClick={() => setSendToClinicalId(ps.id)} className="p-1 text-(--ink-mute) hover:text-(--warn) transition-colors" title="Send to Clinical">
                                  <UserPlus className="w-3.5 h-3.5" />
                                </button>
                              </>
                            )}
                            {(ps.status === 'in_review' || ps.status === 'submitted') && (
                              <button onClick={() => handleClearPreScreen(ps.id)} className="p-1 text-(--ink-mute) hover:text-(--ok) transition-colors" title="Mark Cleared">
                                <CheckCircle2 className="w-3.5 h-3.5" />
                              </button>
                            )}
                          </div>
                        </div>

                        {/* Detail fields */}
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
                          {ps.substance_history && (
                            <div><span className="text-(--ink-mute)">Substance History:</span> <span className="text-(--ink-soft)">{ps.substance_history}</span></div>
                          )}
                          {ps.mental_health_history && (
                            <div><span className="text-(--ink-mute)">MH History:</span> <span className="text-(--ink-soft)">{ps.mental_health_history}</span></div>
                          )}
                          {ps.current_medications && (
                            <div><span className="text-(--ink-mute)">Medications:</span> <span className="text-(--ink-soft)">{ps.current_medications}</span></div>
                          )}
                          {ps.medical_conditions && (
                            <div><span className="text-(--ink-mute)">Conditions:</span> <span className="text-(--ink-soft)">{ps.medical_conditions}</span></div>
                          )}
                          {ps.prior_treatment && (
                            <div><span className="text-(--ink-mute)">Prior Treatment:</span> <span className="text-(--ink-soft)">{ps.prior_treatment}</span></div>
                          )}
                          {ps.clinical_notes && (
                            <div className="md:col-span-2"><span className="text-(--ink-mute)">Clinical Notes:</span> <span className="text-(--ink-soft)">{ps.clinical_notes}</span></div>
                          )}
                        </div>

                        {/* Footer: who submitted / assigned / cleared */}
                        <div className="flex flex-wrap gap-3 text-[10px] text-(--ink-mute) pt-1 border-t border-(--hairline)">
                          {ps.submitted_by_name && <span>Submitted by {ps.submitted_by_name}</span>}
                          {ps.assigned_clinical_name && <span>Assigned to {ps.assigned_clinical_name}</span>}
                          {ps.cleared_by_name && <span>Cleared by {ps.cleared_by_name} on {ps.cleared_at ? new Date(ps.cleared_at).toLocaleDateString() : ''}</span>}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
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
              <div className="rounded-xl border border-(--hairline-2) bg-(--surface) overflow-hidden mb-4 border-l-[3px] border-l-cyan-500">
                <div className="flex items-center justify-between px-4 py-2.5 border-b border-(--hairline) bg-(--accent-soft)">
                  <div className="flex items-center gap-2">
                    <ListChecks className="w-3.5 h-3.5 text-(--accent)" />
                    <span className="text-xs font-semibold text-(--ink) uppercase tracking-wide">Tasks</span>
                    {pendingTasks.length > 0 && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-(--accent-soft) text-(--accent) font-medium">{pendingTasks.length} pending</span>
                    )}
                  </div>
                  <button onClick={() => setShowNewTask(true)} className="text-(--accent) hover:text-(--accent) transition-colors" title="New Task">
                    <Plus className="w-4 h-4" />
                  </button>
                </div>
                <div className="p-3 space-y-1.5">
                  {tasks.length === 0 && (
                    <p className="text-xs text-(--ink-mute) py-2 text-center">No tasks yet</p>
                  )}
                  {pendingTasks.map((task) => (
                    <div key={task.id} className="flex items-center gap-2 px-3 py-2 rounded-md bg-(--surface-2) border border-(--hairline) group">
                      <button onClick={() => handleToggleTask(task)} className="text-(--ink-mute) hover:text-(--ok) shrink-0 transition-colors">
                        <CheckCircle2 className="w-4 h-4" />
                      </button>
                      <span className="text-xs text-(--ink) flex-1 truncate">{task.task_text}</span>
                      {task.priority === 'high' && <span className="text-[9px] px-1.5 py-0.5 rounded-full bg-(--accent-2-soft) text-(--accent-2)">High</span>}
                      {task.due_date && <span className="text-[10px] text-(--ink-mute)">{new Date(task.due_date).toLocaleDateString()}</span>}
                    </div>
                  ))}
                  {doneTasks.length > 0 && (
                    <p className="text-[10px] text-(--ink-mute) px-3 pt-1">{doneTasks.length} completed</p>
                  )}
                </div>
              </div>
            )}

            {/* Documents — all files attached to this lead, including VOB */}
            {/* PDFs the biller uploaded (auto-saved on parse) so admins can */}
            {/* re-pull the source document weeks later when a payer disputes */}
            {/* a benefit summary. */}
            {opp.lead_id && leadFiles.length > 0 && (
              <div className="rounded-xl border border-(--hairline-2) bg-(--surface) overflow-hidden mb-4 border-l-[3px] border-l-(--accent)">
                <div className="px-4 py-2.5 border-b border-(--hairline) bg-(--accent-soft) flex items-center gap-2">
                  <FileText className="w-3.5 h-3.5 text-(--accent)" />
                  <span className="text-xs font-semibold text-(--ink) uppercase tracking-wide">Documents</span>
                  <span className="text-[10px] text-(--ink-mute)">({leadFiles.length})</span>
                </div>
                <ul className="p-3 space-y-1.5">
                  {leadFiles.map((f) => (
                    <li
                      key={f.id}
                      className="flex items-center justify-between gap-2 rounded-lg border border-(--hairline) bg-(--surface-2) px-3 py-2"
                    >
                      <div className="flex min-w-0 items-center gap-2">
                        <FileText className="h-4 w-4 shrink-0 text-(--accent)" />
                        <div className="min-w-0">
                          <p className="truncate text-sm text-(--ink)">{f.file_name}</p>
                          <p className="text-[10px] text-(--ink-mute)">
                            {f.file_size != null
                              ? f.file_size < 1024
                                ? `${f.file_size} B`
                                : f.file_size < 1024 * 1024
                                  ? `${(f.file_size / 1024).toFixed(0)} KB`
                                  : `${(f.file_size / (1024 * 1024)).toFixed(1)} MB`
                              : ''}
                            {f.uploaded_by_name ? ` • ${f.uploaded_by_name}` : ''}
                            {' • '}
                            {new Date(f.created_at).toLocaleString()}
                            {f.description ? ` • ${f.description}` : ''}
                          </p>
                        </div>
                      </div>
                      {f.download_url ? (
                        <a
                          href={f.download_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 rounded-md border border-(--hairline) px-2 py-1 text-xs text-(--ink) hover:bg-(--surface-3)/30"
                          aria-label={`Download ${f.file_name}`}
                        >
                          Download
                        </a>
                      ) : (
                        <span className="text-[10px] text-(--ink-mute)">no link</span>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* Notes feed (only if linked to a lead) */}
            {opp.lead_id && (
              <div className="rounded-xl border border-(--hairline-2) bg-(--surface) overflow-hidden mb-4 border-l-[3px] border-l-amber-500">
                <div className="px-4 py-2.5 border-b border-(--hairline) bg-(--warn-soft) flex items-center gap-2">
                  <FileText className="w-3.5 h-3.5 text-(--warn)" />
                  <span className="text-xs font-semibold text-(--ink) uppercase tracking-wide">Activity &amp; Notes</span>
                  <span className="text-[10px] text-(--ink-mute)">({notes.length})</span>
                </div>

                {/* Compose trigger */}
                <div className="px-4 py-3 border-b border-(--hairline)">
                  <button
                    onClick={() => setShowNoteModal(true)}
                    className="w-full flex items-center gap-2 px-3 py-2.5 rounded-lg bg-(--surface-2) border border-(--hairline) text-(--ink-mute) text-sm hover:border-(--accent-line) hover:text-(--ink-soft) transition-all cursor-text"
                  >
                    <FileText className="w-4 h-4 shrink-0" />
                    <span>Add a note...</span>
                  </button>
                </div>

                {/* Note list */}
                <div className="p-3 space-y-2 max-h-[400px] overflow-y-auto">
                  {notes.length === 0 && (
                    <p className="text-xs text-(--ink-mute) py-4 text-center">No notes yet</p>
                  )}
                  {notes.map((note) => (
                    <div key={note.id} className="group px-3 py-2 rounded-md bg-(--surface-2) border border-(--hairline) text-xs">
                      <div className="flex items-center justify-between mb-1">
                        <span className="text-[10px] font-medium text-(--ink-soft)">{note.user_name || 'System'}</span>
                        <div className="flex items-center gap-2">
                          <span className="text-[10px] text-(--ink-mute)">{new Date(note.created_at).toLocaleString()}</span>
                          <button
                            onClick={() => handleDeleteNote(note.id)}
                            className="opacity-0 group-hover:opacity-100 transition-opacity text-(--ink-mute) hover:text-(--accent-2)"
                          >
                            <Trash2 className="w-3 h-3" />
                          </button>
                        </div>
                      </div>
                      <p className="text-(--ink) whitespace-pre-wrap break-words leading-relaxed">{renderMentions(note.content)}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* RIGHT: Sidebar */}
          <div className="space-y-4">

            {/* Owner card */}
            <div className="rounded-xl border border-(--hairline-2) bg-(--surface) overflow-hidden">
              <div className="px-4 py-2.5 border-b border-(--hairline) flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <UserPlus className="w-3.5 h-3.5 text-(--accent)" />
                  <span className="text-xs font-semibold text-(--ink) uppercase tracking-wide">Owner</span>
                </div>
              </div>
              <div className="p-4">
                {ownerName !== '—' ? (
                  <div className="flex items-center gap-2">
                    <MiniAvatar name={ownerName} />
                    <span className="text-sm text-(--ink)">{ownerName}</span>
                  </div>
                ) : (
                  <div>
                    <p className="text-xs text-(--ink-mute) mb-2">Unassigned</p>
                  </div>
                )}
                <div className="mt-3">
                  <label className="text-[10px] uppercase tracking-wider text-(--ink-mute)">Reassign</label>
                  <select
                    value={opp.owner_user_id ? String(opp.owner_user_id) : ''}
                    onChange={(e) => handleFieldSave('owner_user_id', e.target.value ? Number(e.target.value) : null)}
                    className="mt-1 w-full px-2 py-1.5 rounded-lg bg-(--surface-2) border border-(--hairline) text-(--ink) text-xs focus:outline-none focus:border-(--accent-line)"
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
            <div className="rounded-xl border border-(--hairline-2) bg-(--surface) overflow-hidden">
              <div className="px-4 py-2.5 border-b border-(--hairline) flex items-center gap-2">
                <Activity className="w-3.5 h-3.5 text-(--ink-soft)" />
                <span className="text-xs font-semibold text-(--ink) uppercase tracking-wide">Record Info</span>
              </div>
              <div className="divide-y divide-(--hairline)">
                <div className="px-4 py-2">
                  <p className="text-[10px] uppercase tracking-wider text-(--ink-mute)">Source</p>
                  <p className="text-xs text-(--ink) mt-0.5">{opp.source_crm || 'Manual'}</p>
                </div>
                {opp.salesforce_id && (
                  <div className="px-4 py-2">
                    <p className="text-[10px] uppercase tracking-wider text-(--ink-mute)">Salesforce ID</p>
                    <p className="text-xs text-(--accent) font-mono mt-0.5">{opp.salesforce_id}</p>
                  </div>
                )}
                <div className="px-4 py-2">
                  <p className="text-[10px] uppercase tracking-wider text-(--ink-mute)">Created</p>
                  <p className="text-xs text-(--ink-soft) mt-0.5">{opp.created_at ? new Date(opp.created_at).toLocaleDateString() : '—'}</p>
                </div>
                <div className="px-4 py-2">
                  <p className="text-[10px] uppercase tracking-wider text-(--ink-mute)">Last Updated</p>
                  <p className="text-xs text-(--ink-soft) mt-0.5">{opp.updated_at ? new Date(opp.updated_at).toLocaleDateString() : '—'}</p>
                </div>
                {opp.lead_id && (
                  <div className="px-4 py-2">
                    <p className="text-[10px] uppercase tracking-wider text-(--ink-mute)">Linked Prospect</p>
                    <button
                      onClick={() => navigate(`${crmBase}/prospects/${opp.lead_id}`)}
                      className="text-xs text-(--accent) hover:text-(--accent) mt-0.5 flex items-center gap-1"
                    >
                      Prospect #{opp.lead_id}
                    </button>
                  </div>
                )}
              </div>
            </div>

            {/* Quick stats */}
            {(opp.amount || opp.probability != null || opp.expected_revenue) && (
              <div className="rounded-xl border border-(--hairline-2) bg-(--surface) overflow-hidden">
                <div className="px-4 py-2.5 border-b border-(--hairline) flex items-center gap-2">
                  <DollarSign className="w-3.5 h-3.5 text-(--ok)" />
                  <span className="text-xs font-semibold text-(--ink) uppercase tracking-wide">Pipeline Value</span>
                </div>
                <div className="divide-y divide-(--hairline)">
                  {opp.amount && (
                    <div className="px-4 py-2">
                      <p className="text-[10px] uppercase tracking-wider text-(--ink-mute)">Amount</p>
                      <p className="text-sm text-(--ok) font-semibold mt-0.5">{amount}</p>
                    </div>
                  )}
                  {opp.probability != null && (
                    <div className="px-4 py-2">
                      <p className="text-[10px] uppercase tracking-wider text-(--ink-mute)">Probability</p>
                      <div className="flex items-center gap-2 mt-1">
                        <div className="flex-1 h-1.5 rounded-full bg-(--surface-3)">
                          <div className="h-1.5 rounded-full bg-(--accent)" style={{ width: `${opp.probability}%` }} />
                        </div>
                        <span className="text-xs text-(--accent) font-medium">{opp.probability}%</span>
                      </div>
                    </div>
                  )}
                  {opp.expected_revenue && (
                    <div className="px-4 py-2">
                      <p className="text-[10px] uppercase tracking-wider text-(--ink-mute)">Expected Revenue</p>
                      <p className="text-sm text-(--ink-soft) font-medium mt-0.5">{formatAmount(opp.expected_revenue)}</p>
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
      {showVobModal && opp.lead_id && (
        <RunVobCheckModal
          isOpen={showVobModal}
          onClose={() => setShowVobModal(false)}
          lead={{ ...(leadData || {}), id: opp.lead_id, contact_name: opp.contact_name, contact_phone: opp.contact_phone } as any}
          onSuccess={handleVobCheckSuccess}
        />
      )}

      {/* Delete confirmation modal */}
      {showDeleteConfirm && (
          <div onClick={() => setShowDeleteConfirm(false)} className="fixed inset-0 z-[100] flex items-center justify-center bg-black/60 p-4">
            <div onClick={(e) => e.stopPropagation()} className="w-full max-w-sm rounded-2xl border border-(--hairline-2) bg-(--surface-2) shadow-2xl overflow-hidden">
              <div className="px-6 py-4 border-b border-(--hairline-2)">
                <h3 className="text-base font-bold text-(--ink)">Delete Prospect</h3>
              </div>
              <div className="px-6 py-5">
                <p className="text-sm text-(--ink-soft)">
                  Are you sure you want to delete <span className="font-semibold text-(--ink)">{opportunityName}</span>?
                </p>
                <p className="text-xs text-(--ink-mute) mt-2">This action can be restored later.</p>
              </div>
              <div className="px-6 py-4 border-t border-(--hairline-2) bg-(--surface-2)/80 flex items-center justify-end gap-3">
                <button onClick={() => setShowDeleteConfirm(false)} disabled={deleting}
                  className="px-5 py-2 rounded-lg border border-(--hairline-2)/60 text-(--ink-soft) text-sm font-medium hover:bg-(--surface-3) hover:text-(--ink) transition-colors disabled:opacity-40">
                  Cancel
                </button>
                <button onClick={handleDelete} disabled={deleting}
                  className="px-5 py-2 rounded-lg bg-(--accent-2) text-(--ink) text-sm font-semibold hover:bg-(--accent-2) transition-colors disabled:opacity-40">
                {deleting ? 'Deleting\u2026' : 'Delete'}
                </button>
              </div>
            </div>
        </div>
      )}
      <NoteModal
        open={showNoteModal}
        onClose={() => setShowNoteModal(false)}
        onSave={(title, body) => postNote(title, body)}
        relatedName={opportunityName}
        saving={posting}
      />
      <PitchNoteModal
        open={showPitchNoteModal}
        onClose={() => setShowPitchNoteModal(false)}
        onSave={handleSavePitchNote}
        saving={pitchNoteSaving}
      />

      {/* ── Refer Out Modal ───────────────────────────────── */}
      {showReferOutModal && (
        <div className="fixed inset-0 z-[100] flex items-center justify-center bg-black/60 p-4" onClick={() => setShowReferOutModal(false)}>
          <div className="w-full max-w-md rounded-2xl border border-(--hairline-2) bg-(--surface-2) shadow-2xl overflow-hidden" onClick={e => e.stopPropagation()}>
            <div className="px-6 py-4 border-b border-(--hairline-2)">
              <h3 className="text-base font-bold text-(--ink)">Refer Out</h3>
              <p className="text-xs text-(--ink-soft) mt-0.5">Send this prospect to an external facility</p>
            </div>
            <div className="px-6 py-5 space-y-3">
              <div>
                <label className="text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium">Referral Organization *</label>
                <input
                  value={referOutForm.referral_org}
                  onChange={e => setReferOutForm(f => ({ ...f, referral_org: e.target.value }))}
                  className="mt-1 w-full px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline) text-(--ink) text-sm focus:outline-none focus:border-(--accent)"
                  placeholder="Facility name"
                />
              </div>
              <div>
                <label className="text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium">Representative</label>
                <input
                  value={referOutForm.representative}
                  onChange={e => setReferOutForm(f => ({ ...f, representative: e.target.value }))}
                  className="mt-1 w-full px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline) text-(--ink) text-sm focus:outline-none focus:border-(--accent)"
                  placeholder="Contact person"
                />
              </div>
              <div>
                <label className="text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium">Reason</label>
                <input
                  value={referOutForm.reason}
                  onChange={e => setReferOutForm(f => ({ ...f, reason: e.target.value }))}
                  className="mt-1 w-full px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline) text-(--ink) text-sm focus:outline-none focus:border-(--accent)"
                  placeholder="e.g., Insurance not accepted, wrong LOC"
                />
              </div>
              <div>
                <label className="text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium">Notes</label>
                <textarea
                  value={referOutForm.note}
                  onChange={e => setReferOutForm(f => ({ ...f, note: e.target.value }))}
                  rows={3}
                  className="mt-1 w-full px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline) text-(--ink) text-sm focus:outline-none focus:border-(--accent) resize-none"
                  placeholder="Additional details..."
                />
              </div>
            </div>
            <div className="px-6 py-3 border-t border-(--hairline-2) flex items-center justify-end gap-2">
              <button
                onClick={() => setShowReferOutModal(false)}
                className="px-4 py-2 text-sm text-(--ink-soft) hover:text-(--ink)"
              >
                Cancel
              </button>
              <button
                disabled={!referOutForm.referral_org.trim() || referOutSaving}
                onClick={async () => {
                  if (!opp || !opp.lead_id) return
                  setReferOutSaving(true)
                  try {
                    await crmApi.referOutLead(opp.lead_id, {
                      referral_org: referOutForm.referral_org.trim(),
                      representative: referOutForm.representative.trim() || undefined,
                      note: referOutForm.note.trim() || undefined,
                      reason: referOutForm.reason.trim() || undefined,
                    })
                    setShowReferOutModal(false)
                    setReferOutForm({ referral_org: '', representative: '', note: '', reason: '' })
                    // Refresh the prospect data
                    const refreshed = await crmApi.getOpportunity(opp.id)
                    setOpp(refreshed)
                  } catch (err: any) {
                    alert(err.message || 'Failed to refer out')
                  } finally {
                    setReferOutSaving(false)
                  }
                }}
                className="px-4 py-2 text-sm font-medium rounded-lg bg-(--accent) text-white hover:opacity-90 disabled:opacity-50"
              >
                {referOutSaving ? 'Saving...' : 'Refer Out'}
              </button>
            </div>
          </div>
        </div>
      )}
    </CRMLayout>
  )
}

export const OpportunityDetail = () => (
  <CRMProvider>
    <OpportunityDetailInner />
  </CRMProvider>
)
