import { useState, useEffect, useCallback, useMemo, useRef } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import {
  User, Phone, MapPin, Building2, Heart, Copy, Mail,
  DollarSign, Plane, AlertCircle, ArrowRightCircle, BarChart3, Settings,
  CheckCircle, Star, XCircle, Activity, FileText,
  Shield, ExternalLink, RefreshCw, Send, Pin, MessageSquare, Trash2, Edit3, Reply, PhoneCall, CalendarClock,
  ListTodo, Plus, Calendar, Flag, Circle, CheckCircle2, ClipboardList, UserPlus, Edit,
  Check, Pencil
} from 'lucide-react'
import { Button } from '../components/ui/Button'
import { GlobalNav } from '../components/navigation/GlobalNav'
import { CollapsibleSection, EditableField, EditableFieldPageEditModeContext, FacilityCheckboxGrid, RunVobCheckModal, InternalMessenger } from '../components/crm'
import { PreScreenForm } from '../components/crm/PreScreenForm'
import { crmApi } from '../services/crmApi'
import { authApi } from '../services/authApi'
import { usePicklists } from '../hooks/usePicklists'
import type { LeadDetail, LeadUpdateRequest, BenEligibilityData, LeadNote, TeamMember, CRMTask, TaskCreateRequest, PreScreenRecord, VobRecord } from '../services/crmApi'

// Facility list for VOB and Admit Alert checkboxes
const FACILITIES = [
  { key: 'maple_moon', label: 'Maple Moon' },
  { key: 'momentous', label: 'Momentous Recovery Group' },
  { key: 'quest2recovery', label: 'Quest2Recovery' },
  { key: 'spark_to_recovery', label: 'Spark To Recovery' },
  { key: 'simonds', label: 'Simonds Recovery Centers' },
  { key: 'quest_bh', label: 'Quest BH' },
  { key: 'forward_recovery', label: 'Forward Recovery' },
  { key: 'new_beginnings', label: 'New Beginnings' },
  { key: 'bright_mission', label: 'Bright Mission Recovery' },
  { key: 'golden_road', label: 'Golden Road Recovery' },
  { key: 'nectar', label: 'Nectar Recovery' },
  { key: 'pathways', label: 'Pathways Recovery Center' },
  { key: 'wellness_haven', label: 'Wellness Haven Recovery' },
  { key: 'flagler', label: 'Flagler Health & Wellness' },
  { key: 'prism', label: 'PRISM' },
]

// ADMIT_ALERT_FACILITIES removed 2026-05-28 with the FacilityCheckboxGrid
// (Issue 12). Facility selection now goes through the admit_alert_facility
// picklist API (org-scoped). FACILITIES is still used by the Live VOB
// FacilityCheckboxGrid below.

// Status options
const STATUS_OPTIONS = [
  { value: 'new', label: 'New' },
  { value: 'contacted', label: 'Contacted' },
  { value: 'vob', label: 'VOB' },
  { value: 'qualified', label: 'Qualified' },
  { value: 'admitted', label: 'Admitted' },
  { value: 'lost', label: 'Lost' },
]

const DISPOSITION_OPTIONS = [
  { value: 'admitted', label: 'Admitted' },
  { value: 'no_answer', label: 'No Answer' },
  { value: 'left_voicemail', label: 'Left Voicemail' },
  { value: 'callback_scheduled', label: 'Callback Scheduled' },
  { value: 'not_interested', label: 'Not Interested' },
  { value: 'insurance_issue', label: 'Insurance Issue' },
  { value: 'referred_out', label: 'Referred Out' },
]

const GENDER_OPTIONS = [
  { value: 'male', label: 'Male' },
  { value: 'female', label: 'Female' },
  { value: 'other', label: 'Other' },
  { value: 'prefer_not_to_say', label: 'Prefer not to say' },
]

const RELATIONSHIP_OPTIONS = [
  { value: 'family', label: 'Family' },
  { value: 'spouse', label: 'Spouse' },
  { value: 'friend', label: 'Friend' },
  { value: 'other', label: 'Other' },
]

// SUBSCRIBER_OPTIONS removed 2026-05-28 (Issue 10) — superseded by
// subscriberRelationshipOptions inside the component (picklist-backed with
// a fuller fallback set: self/spouse/parent/child/other). Legacy values
// in the primary_subscriber column have been data-moved into
// subscriber_relationship by migration 222.

// ─── UserPickerField ──────────────────────────────────────────────────────
// Issue 7 (Flagler 2026-05-28). Inline user-FK dropdown used by the Lead
// Information section's 7 user-FK fields (Opportunity Owner, Insurance
// Obtained By, PA Completed By, Closer, Closer Assist, Finances Disclosed
// by, Assigned Agent). Renders a styled <select> populated from teamMembers
// and saves the user_id (or null on Unassigned). Reuses the same styling
// pattern as the original Lead Owner / Closer custom selects so the field
// looks consistent with other EditableFields in the section.
type UserPickerFieldProps = {
  label: string
  value: number | null | undefined
  fieldKey: string
  teamMembers: TeamMember[]
  onSave: (key: string, value: number | null) => void
}

const UserPickerField = ({ label, value, fieldKey, teamMembers, onSave }: UserPickerFieldProps) => (
  <div>
    <label className="block text-xs font-medium text-(--ink-soft) mb-1">{label}</label>
    <select
      value={value || ''}
      onChange={(e) => onSave(fieldKey, e.target.value ? Number(e.target.value) : null)}
      className="w-full bg-(--surface-3) border border-(--hairline-2) rounded-lg px-3 py-2 text-sm text-(--ink) focus:border-(--accent) focus:outline-none"
    >
      <option value="">Unassigned</option>
      {teamMembers.map((m) => (
        <option key={m.user_id} value={m.user_id}>
          {m.first_name && m.last_name ? `${m.first_name} ${m.last_name}` : m.email}
          {m.role ? ` (${m.role})` : ''}
        </option>
      ))}
    </select>
  </div>
)

// ─── PatientQuickRef ──────────────────────────────────────────────────────
// Issue 9 right-rail (Flagler client feedback 2026-05-28). A sticky floating
// card with the patient's phone / email / address so reps don't have to
// scroll back to Patient Details when they're working in EC/Insurance/Admit
// Alert. Each row has a one-click copy-to-clipboard.
//
// Render strategy: position: fixed pinned to the right edge of the viewport
// on xl+ screens (below-xl falls back to inline at the top of the lead
// content so smaller screens don't lose the data). Sticky-top would be
// simpler but the embed inside OpportunityDetail doesn't scroll
// independently from the page; fixed+xl-only is the cleanest reach.
type PatientQuickRefProps = {
  phone: string | null
  email: string | null
  address: string | null
  city: string | null
  state: string | null
  zip: string | null
}

const PatientQuickRef = ({ phone, email, address, city, state, zip }: PatientQuickRefProps) => {
  const [copiedField, setCopiedField] = useState<string | null>(null)

  const fullAddress = [address, [city, state].filter(Boolean).join(', '), zip]
    .filter(Boolean)
    .join(' · ')

  const copyValue = async (label: string, value: string | null) => {
    if (!value) return
    try {
      await navigator.clipboard.writeText(value)
      setCopiedField(label)
      window.setTimeout(() => setCopiedField(null), 1200)
    } catch {
      // navigator.clipboard fails silently in non-secure contexts (older
      // Safari, http://). Don't surface — reps can long-press the visible
      // value instead.
    }
  }

  const Row = ({ icon: Icon, label, value }: { icon: typeof Phone; label: string; value: string | null }) => (
    <div className="flex items-start gap-2">
      <Icon className="w-3.5 h-3.5 mt-0.5 shrink-0 text-(--ink-soft)" />
      <div className="min-w-0 flex-1">
        <div className="text-[10px] uppercase tracking-wider text-(--ink-mute) font-semibold mb-0.5">{label}</div>
        <div className="text-xs text-(--ink) break-all">{value || '—'}</div>
      </div>
      {value && (
        <button
          type="button"
          onClick={() => copyValue(label, value)}
          className="shrink-0 p-1 rounded hover:bg-(--surface-3) text-(--ink-mute) hover:text-(--accent) transition-colors"
          title={copiedField === label ? 'Copied' : `Copy ${label.toLowerCase()}`}
        >
          {copiedField === label ? (
            <span className="text-[10px] text-(--ok) font-semibold px-0.5">✓</span>
          ) : (
            <Copy className="w-3 h-3" />
          )}
        </button>
      )}
    </div>
  )

  return (
    <aside
      className="hidden xl:block fixed right-4 top-[22rem] z-30 w-64 rounded-lg border border-(--hairline) bg-(--surface-2)/95 backdrop-blur-sm p-4 space-y-3 shadow-lg"
      aria-label="Patient Quick Reference"
    >
      <h3 className="text-[10px] uppercase tracking-wider text-(--ink-mute) font-semibold border-b border-(--hairline) pb-2">
        Patient Quick Reference
      </h3>
      <Row icon={Phone} label="Phone" value={phone} />
      <Row icon={Mail} label="Email" value={email} />
      <Row icon={MapPin} label="Address" value={fullAddress || null} />
    </aside>
  )
}

// DISCHARGE_PLAN_OPTIONS, INSURANCE_OPTIONS, FMLA_COBRA_OPTIONS removed
// 2026-05-28 with the projected_discharge_plan / how_pt_remaining_insured /
// needs_fmla_cobra fields trimmed from the Admit Alert section (Issue 12).
// how_pt_remaining_insured now uses REMAINING_INSURED_OPTIONS below — a
// distinct option set covering continuation strategy (FMLA / LOA / Premium
// Payments Made / Spouse on plan / Dependent on plan / Other) rather than
// coverage source. The 3 removed fields are still rendered via
// DetailSections.tsx and the OpportunityDetail.tsx prescreen, so their data
// remains reachable in the UI.

// Flagler client feedback 2026-05-28 (Issues 12 + 13). PROJECTED_LOC_OPTIONS
// is shared between Admit Alert → Projected LOC and Refer Out → Desired LOC
// since both fields enumerate the same level-of-care set in the Flagler
// Salesforce instance. SA_MH_OPTIONS reflects the column comment on
// crm_enhancement.sa_or_mh (`sa, mh, both`).
const PROJECTED_LOC_OPTIONS = [
  { value: 'detox', label: 'Detox' },
  { value: 'dtx_res', label: 'Dtx/Res' },
  { value: 'res', label: 'Res' },
]

const SA_MH_OPTIONS = [
  { value: 'sa', label: 'SA' },
  { value: 'mh', label: 'MH' },
  { value: 'both', label: 'Both' },
]

// Issue 12 — Admit Alert "How is Pt. remaining insured" dropdown. Distinct
// from INSURANCE_OPTIONS (which is coverage source: employer/COBRA/marketplace/
// medicaid/medicare/self_pay). This list describes continuation strategy.
const REMAINING_INSURED_OPTIONS = [
  { value: 'fmla', label: 'FMLA' },
  { value: 'loa', label: 'LOA' },
  { value: 'premium_payments_made', label: 'Premium Payments Made' },
  { value: 'spouse_on_plan', label: 'Spouse on plan' },
  { value: 'dependent_on_plan', label: 'Dependent on plan' },
  { value: 'other', label: 'Other' },
]

// LEAD_STATUS_FLAG_OPTIONS removed 2026-05-28 (Issue 7) — Stage Flag field
// trimmed from the Lead Information section. The flag is still surfaced
// in the lead header badge; reintroduce this const if a different section
// needs an editable flag dropdown.

// Detect encrypted/garbled PII values that failed to decrypt
const isEncrypted = (val: string | null | undefined): boolean => {
  if (!val) return false
  return val.startsWith('gAAAAA') || val.length > 100 && /^[A-Za-z0-9+/=_-]+$/.test(val)
}

// Return clean display value, falling back if encrypted
const cleanPII = (val: string | null | undefined): string | null => {
  if (!val || isEncrypted(val)) return null
  return val
}

export const LeadDetailSalesforce = ({ leadIdProp, embedded }: { leadIdProp?: string; embedded?: boolean } = {}) => {
  const navigate = useNavigate()
  const crmBase = authApi.isSaaS() ? '/saas/crm' : '/crm'
  const params = useParams<{ leadId: string }>()
  const leadId = leadIdProp || params.leadId
  const [lead, setLead] = useState<LeadDetail | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [activeTab, setActiveTab] = useState<'details' | 'activity' | 'messenger' | 'tasks' | 'pre-screen'>('details')
  const [messengerUnread, setMessengerUnread] = useState(0)
  const [benEligibility, setBenEligibility] = useState<BenEligibilityData | null>(null)
  const [benLoading, setBenLoading] = useState(false)
  const [showVobModal, setShowVobModal] = useState(false)
  const [vobRecords, setVobRecords] = useState<VobRecord[]>([])
  const [vobRecordsLoading, setVobRecordsLoading] = useState(false)

  // Page-edit-mode: when on, every EditableField on this page renders
  // its input directly (no click-to-edit tile) and the floating
  // "Save All" button at the bottom commits everything in one shot.
  // Per Flagler client feedback 2026-06-03 ("all should be open with
  // a floating Save all button").
  const [pageEditMode, setPageEditMode] = useState(false)
  const [savingAll, setSavingAll] = useState(false)

  // Team members for assignment dropdowns
  const [teamMembers, setTeamMembers] = useState<TeamMember[]>([])

  // Resolve a user FK (e.g. created_by_user_id, assigned_to_user_id) to a
  // display name using the already-fetched team-members list. Falls back to
  // "User #82" if the user isn't in the list yet (initial render before
  // teamMembers loads) or genuinely doesn't exist anymore (deactivated
  // staff who created leads months ago). Bundle 6 fix for QA report 3.9
  // — "Created By: 82" showing a raw integer instead of a name.
  const resolveUserName = useCallback(
    (userId: number | null | undefined): string | null => {
      if (userId == null) return null
      const member = teamMembers.find((m) => m.user_id === userId)
      if (!member) return `User #${userId}`
      const name = [member.first_name, member.last_name].filter(Boolean).join(' ').trim()
      return name || member.email || `User #${userId}`
    },
    [teamMembers],
  )

  // Bundle 4 — org-configurable picklist options for the dropdown
  // EditableFields on this page. usePicklists() shares a module-level
  // cache so this call doesn't re-fetch on every render. The `mapped`
  // shape ({value, label}) matches EditableField's `options` prop.
  const { getOptions: getPicklistOptions } = usePicklists()
  const vobPriorityOptions = useMemo(
    () => getPicklistOptions('vob_priority').map((o) => ({ value: o.value, label: o.label })),
    [getPicklistOptions],
  )
  const vobStatusOptions = useMemo(
    () => getPicklistOptions('vob_status').map((o) => ({ value: o.value, label: o.label })),
    [getPicklistOptions],
  )
  const willingToTravelOptions = useMemo(
    () => getPicklistOptions('willing_to_travel').map((o) => ({ value: o.value, label: o.label })),
    [getPicklistOptions],
  )
  const insuranceTypeOptions = useMemo(
    () => getPicklistOptions('insurance_picklist').map((o) => ({ value: o.value, label: o.label })),
    [getPicklistOptions],
  )
  // Lead Status + Disposition pulled from picklist API so org admins can edit
  // these values without a code deploy. Falls back to the hardcoded constant
  // if the picklist hasn't loaded yet (initial paint) so the field still
  // renders something sensible.
  const leadStatusOptions = useMemo(() => {
    const fromPicklist = getPicklistOptions('lead_status').map((o) => ({ value: o.value, label: o.label }))
    return fromPicklist.length > 0 ? fromPicklist : STATUS_OPTIONS
  }, [getPicklistOptions])
  const dispositionOptions = useMemo(() => {
    const fromPicklist = getPicklistOptions('disposition').map((o) => ({ value: o.value, label: o.label }))
    return fromPicklist.length > 0 ? fromPicklist : DISPOSITION_OPTIONS
  }, [getPicklistOptions])

  // F6 + F10 picklists (added 2026-05-27). All fall back to a static list if
  // the picklist API hasn't resolved yet on first paint.
  const planTypeOptions = useMemo(() => {
    const fromPicklist = getPicklistOptions('insurance_picklist').map((o) => ({ value: o.value, label: o.label }))
    return fromPicklist.length > 0 ? fromPicklist : [
      { value: 'hmo', label: 'HMO' }, { value: 'ppo', label: 'PPO' },
      { value: 'epo', label: 'EPO' }, { value: 'pos', label: 'POS' },
      { value: 'hdhp', label: 'HDHP' }, { value: 'medicare', label: 'Medicare' },
      { value: 'medicaid', label: 'Medicaid' }, { value: 'self_pay', label: 'Self-Pay' },
    ]
  }, [getPicklistOptions])
  const vobApprovalOptions = useMemo(() => {
    const fromPicklist = getPicklistOptions('vob_approval').map((o) => ({ value: o.value, label: o.label }))
    return fromPicklist.length > 0 ? fromPicklist : [
      { value: 'pending', label: 'Pending' },
      { value: 'approved', label: 'Approved' },
      { value: 'denied', label: 'Denied' },
    ]
  }, [getPicklistOptions])
  const paApprovalOptions = useMemo(() => {
    const fromPicklist = getPicklistOptions('pa_approval_status').map((o) => ({ value: o.value, label: o.label }))
    return fromPicklist.length > 0 ? fromPicklist : [
      { value: 'pending', label: 'Pending Review' },
      { value: 'approved', label: 'Approved' },
      { value: 'denied', label: 'Denied' },
    ]
  }, [getPicklistOptions])
  const programOptions = useMemo(() => {
    const fromPicklist = getPicklistOptions('program').map((o) => ({ value: o.value, label: o.label }))
    return fromPicklist.length > 0 ? fromPicklist : [
      { value: 'detox', label: 'Detox' },
      { value: 'residential', label: 'Residential' },
      { value: 'php', label: 'PHP' },
      { value: 'iop', label: 'IOP' },
      { value: 'op', label: 'OP' },
    ]
  }, [getPicklistOptions])
  const filePriorityOptions = useMemo(() => {
    const fromPicklist = getPicklistOptions('file_priority').map((o) => ({ value: o.value, label: o.label }))
    return fromPicklist.length > 0 ? fromPicklist : [
      { value: 'high', label: 'High' },
      { value: 'medium', label: 'Medium' },
      { value: 'low', label: 'Low' },
    ]
  }, [getPicklistOptions])
  // Issue 12 — Admit Alert → Facility dropdown. Org-scoped picklist seeded
  // by scripts/seed_flagler_picklists.py (Flagler → "Flagler"). Empty array
  // when no picklist rows exist so the dropdown stays empty rather than
  // showing misleading defaults — admin must seed via the API or running the
  // script before the field is usable.
  const facilityOptions = useMemo(
    () => getPicklistOptions('admit_alert_facility').map((o) => ({ value: o.value, label: o.label })),
    [getPicklistOptions],
  )
  // Issue 10/11 — Funding Type (primary + secondary insurance). System default
  // values are common across behavioral-health insurance contexts. Org admins
  // can extend via the picklist API. Fallback values render when the picklist
  // hasn't been seeded yet so the dropdown isn't empty on day 1.
  const fundingTypeOptions = useMemo(() => {
    const fromPicklist = getPicklistOptions('funding_type').map((o) => ({ value: o.value, label: o.label }))
    return fromPicklist.length > 0 ? fromPicklist : [
      { value: 'self_funded', label: 'Self-Funded' },
      { value: 'fully_insured', label: 'Fully-Insured' },
      { value: 'government', label: 'Government' },
      { value: 'marketplace', label: 'Marketplace' },
    ]
  }, [getPicklistOptions])
  // Issue 10/11 — Subscriber Relationship (primary + secondary). Replaces
  // legacy SUBSCRIBER_OPTIONS const for the relationship-not-name semantics
  // fix. Shared between Primary subscriber_relationship and Secondary
  // sec_subscriber_relationship.
  const subscriberRelationshipOptions = useMemo(() => {
    const fromPicklist = getPicklistOptions('subscriber_relationship').map((o) => ({ value: o.value, label: o.label }))
    return fromPicklist.length > 0 ? fromPicklist : [
      { value: 'self', label: 'Self' },
      { value: 'spouse', label: 'Spouse' },
      { value: 'parent', label: 'Parent' },
      { value: 'child', label: 'Child' },
      { value: 'other', label: 'Other' },
    ]
  }, [getPicklistOptions])

  // Notes state
  const [notes, setNotes] = useState<LeadNote[]>([])
  const [notesLoading, setNotesLoading] = useState(false)
  const [newNote, setNewNote] = useState('')
  const [noteType, setNoteType] = useState<'comment' | 'call_note' | 'follow_up'>('comment')
  const [replyingTo, setReplyingTo] = useState<string | null>(null)
  const [replyContent, setReplyContent] = useState('')
  const [editingNote, setEditingNote] = useState<string | null>(null)
  const [editContent, setEditContent] = useState('')
  const [notesTotal, setNotesTotal] = useState(0)

  // Tasks state
  const [tasks, setTasks] = useState<CRMTask[]>([])
  const [tasksLoading, setTasksLoading] = useState(false)
  const [tasksTotal, setTasksTotal] = useState(0)
  const [showTaskForm, setShowTaskForm] = useState(false)
  const [newTaskText, setNewTaskText] = useState('')
  const [newTaskDueDate, setNewTaskDueDate] = useState('')
  const [newTaskPriority, setNewTaskPriority] = useState<'low' | 'medium' | 'high' | ''>('')
  const [newTaskAssignee, setNewTaskAssignee] = useState<number | ''>('')
  const [showCompletedTasks, setShowCompletedTasks] = useState(false)

  // Pre-screen state
  const [preScreens, setPreScreens] = useState<PreScreenRecord[]>([])
  const [showNewPreScreen, setShowNewPreScreen] = useState(false)
  const [editingPreScreen, setEditingPreScreen] = useState<PreScreenRecord | null>(null)
  const [preScreenForm, setPreScreenForm] = useState<Record<string, any>>({})
  const [sendToClinicalId, setSendToClinicalId] = useState<string | null>(null)


  useEffect(() => {
    if (leadId) {
      loadLeadDetails()
      loadBenEligibility()
      loadVobRecords()
    }
    // Load team members once for assignment dropdowns
    crmApi.getTeamMembers().then(setTeamMembers).catch(() => {})
  }, [leadId])

  // When embedded inside OpportunityDetail and the user runs a VOB check
  // through OpportunityDetail's own modal, our state stays stale because
  // that modal doesn't reach into our internal handleVobCheckSuccess.
  // The parent dispatches a window event we listen to so the B.E.N. and
  // VOB record sections refresh without a full page reload.
  useEffect(() => {
    if (!leadId) return
    const handler = (e: Event) => {
      const detail = (e as CustomEvent).detail as { leadId?: number | string } | undefined
      if (detail?.leadId == null) return
      if (String(detail.leadId) !== String(leadId)) return
      loadLeadDetails()
      loadBenEligibility()
      loadVobRecords()
    }
    window.addEventListener('vob-check-completed', handler)
    return () => window.removeEventListener('vob-check-completed', handler)
  }, [leadId])

  // Load notes when Activity or Chatter tab is active
  useEffect(() => {
    if (leadId && activeTab === 'activity') {
      loadNotes()
    }
  }, [leadId, activeTab])

  // Load tasks when Tasks tab is active
  useEffect(() => {
    if (leadId && activeTab === 'tasks') {
      loadTasks()
    }
  }, [leadId, activeTab, showCompletedTasks])

  // Load pre-screens when Pre-Screen tab is active
  useEffect(() => {
    if (leadId && activeTab === 'pre-screen') {
      crmApi.getLeadPreScreens(Number(leadId)).then(setPreScreens).catch(() => {})
    }
  }, [leadId, activeTab])

  // Listen for parent "New Prescreen" button click (from OpportunityDetail header)
  useEffect(() => {
    const handler = () => {
      setActiveTab('pre-screen')
      setPreScreenForm({})
      setEditingPreScreen(null)
      setShowNewPreScreen(true)
    }
    window.addEventListener('open-prescreen-form', handler)
    return () => window.removeEventListener('open-prescreen-form', handler)
  }, [])

  // Bundle 6 — deep-link to a specific tab via `?tab=`. The CRM Notes tab
  // list passes `?tab=notes` so clicking a prospect there opens directly on
  // the Activity tab instead of dumping the user on Details and making them
  // hunt. Accepts the tab id verbatim plus the `notes` alias (the Activity
  // tab is what users mean when they say "notes"). Runs once on mount —
  // subsequent in-page tab clicks don't re-read the URL.
  const [searchParams] = useSearchParams()
  useEffect(() => {
    const tab = searchParams.get('tab')
    if (!tab) return
    const aliased = tab === 'notes' ? 'activity' : tab
    if (['details', 'activity', 'messenger', 'tasks', 'pre-screen'].includes(aliased)) {
      setActiveTab(aliased as typeof activeTab)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const loadNotes = async () => {
    if (!leadId) return
    setNotesLoading(true)
    try {
      const response = await crmApi.getLeadNotes(Number(leadId))
      setNotes(response.notes)
      setNotesTotal(response.total)
    } catch (err) {
      logger('Failed to load notes:', err)
    } finally {
      setNotesLoading(false)
    }
  }

  const handleAddNote = async () => {
    if (!leadId || !newNote.trim()) return
    try {
      await crmApi.createLeadNote(Number(leadId), {
        content: newNote.trim(),
        note_type: noteType,
      })
      setNewNote('')
      setNoteType('comment')
      loadNotes()
    } catch (err) {
      logger('Failed to add note:', err)
    }
  }

  const handleReply = async (parentId: string) => {
    if (!leadId || !replyContent.trim()) return
    try {
      await crmApi.createLeadNote(Number(leadId), {
        content: replyContent.trim(),
        note_type: 'comment',
        parent_note_id: parentId,
      })
      setReplyingTo(null)
      setReplyContent('')
      loadNotes()
    } catch (err) {
      logger('Failed to reply:', err)
    }
  }

  const handleEditNote = async (noteId: string) => {
    if (!leadId || !editContent.trim()) return
    try {
      await crmApi.updateLeadNote(Number(leadId), noteId, { content: editContent.trim() })
      setEditingNote(null)
      setEditContent('')
      loadNotes()
    } catch (err) {
      logger('Failed to edit note:', err)
    }
  }

  const handleDeleteNote = async (noteId: string) => {
    if (!leadId || !confirm('Delete this note?')) return
    try {
      await crmApi.deleteLeadNote(Number(leadId), noteId)
      loadNotes()
    } catch (err) {
      logger('Failed to delete note:', err)
    }
  }

  const handlePinNote = async (noteId: string, isPinned: boolean) => {
    if (!leadId) return
    try {
      await crmApi.updateLeadNote(Number(leadId), noteId, { is_pinned: !isPinned })
      loadNotes()
    } catch (err) {
      logger('Failed to pin note:', err)
    }
  }

  // Task handlers
  const loadTasks = async () => {
    if (!leadId) return
    setTasksLoading(true)
    try {
      const response = await crmApi.getLeadTasks(Number(leadId), { includeDone: showCompletedTasks })
      setTasks(response.tasks)
      setTasksTotal(response.total)
    } catch (err) {
      console.error('Failed to load tasks:', err)
    } finally {
      setTasksLoading(false)
    }
  }

  const handleCreateTask = async () => {
    if (!leadId || !newTaskText.trim()) return
    try {
      const data: TaskCreateRequest = {
        task_text: newTaskText.trim(),
      }
      if (newTaskDueDate) data.due_date = newTaskDueDate
      if (newTaskPriority) data.priority = newTaskPriority as 'low' | 'medium' | 'high'
      if (newTaskAssignee) data.assignee_id = Number(newTaskAssignee)

      await crmApi.createLeadTask(Number(leadId), data)
      setNewTaskText('')
      setNewTaskDueDate('')
      setNewTaskPriority('')
      setNewTaskAssignee('')
      setShowTaskForm(false)
      loadTasks()
    } catch (err) {
      console.error('Failed to create task:', err)
    }
  }

  const handleCompleteTask = async (taskId: number) => {
    if (!leadId) return
    try {
      await crmApi.updateLeadTask(Number(leadId), taskId, { status: 'done' })
      loadTasks()
    } catch (err) {
      console.error('Failed to complete task:', err)
    }
  }

  const handleReopenTask = async (taskId: number) => {
    if (!leadId) return
    try {
      await crmApi.updateLeadTask(Number(leadId), taskId, { status: 'active' })
      loadTasks()
    } catch (err) {
      console.error('Failed to reopen task:', err)
    }
  }

  const handleDeleteTask = async (taskId: number) => {
    if (!leadId || !confirm('Delete this task?')) return
    try {
      await crmApi.deleteLeadTask(Number(leadId), taskId)
      loadTasks()
    } catch (err) {
      console.error('Failed to delete task:', err)
    }
  }


  const logger = (...args: unknown[]) => console.error(...args)

  const loadLeadDetails = async () => {
    if (!leadId) return

    setIsLoading(true)
    setError(null)

    try {
      const leadData = await crmApi.getLeadById(parseInt(leadId))
      setLead(leadData)
    } catch (err) {
      console.error('Error loading lead details:', err)
      setError('Failed to load prospect details')
    } finally {
      setIsLoading(false)
    }
  }

  const loadBenEligibility = async () => {
    if (!leadId) return

    setBenLoading(true)
    try {
      const eligibilityData = await crmApi.getLeadBenEligibility(parseInt(leadId))
      setBenEligibility(eligibilityData)
    } catch (err) {
      console.error('Error loading B.E.N. eligibility:', err)
      // Don't set error - this is optional data
    } finally {
      setBenLoading(false)
    }
  }

  const handleVobCheckSuccess = () => {
    // Reload lead, eligibility, and VOB record list after a check runs or
    // a VOB is added to the queue from the modal.
    loadLeadDetails()
    loadBenEligibility()
    loadVobRecords()
  }

  // "Submit to Verify" — always-available action that pushes the most
  // recent B.E.N. eligibility check into the biller VOB queue and
  // auto-advances the lead's pipeline stage to Pending VOB (backend
  // handles the stage flip in vob.py:create_vob_from_eligibility_check).
  // When no check exists yet, falls back to opening the VOB modal so
  // the user can run a check first. Per Flagler client feedback
  // 2026-06-03 ("the button should always exist to submit to verify").
  const [submitToVerifyState, setSubmitToVerifyState] = useState<'idle' | 'submitting' | 'sent' | 'error'>('idle')
  const [submitToVerifyError, setSubmitToVerifyError] = useState<string | null>(null)
  // Ref-based mutex — React state updates batch and a fast double-click
  // can fire two handlers before the `submitting` state propagates. The
  // ref flips synchronously so the second call short-circuits even when
  // the state-based disable hasn't rendered yet. Backend's partial
  // unique index (migration 196 on ben_eligibility_check_id) is the
  // final guard, but client-side dedup avoids the wasted round-trip
  // and the per-org rate-limit cost.
  const submitToVerifyInFlight = useRef(false)
  const handleSubmitToVerify = async () => {
    if (!leadId) return
    if (submitToVerifyInFlight.current || submitToVerifyState === 'submitting') return
    // No saved check → can't promote. Open the modal so the user runs
    // one first; the modal's "Add to VOB Queue" button completes the
    // flow once Stedi returns.
    if (!benEligibility?.latest_check_id) {
      setShowVobModal(true)
      return
    }
    submitToVerifyInFlight.current = true
    setSubmitToVerifyState('submitting')
    setSubmitToVerifyError(null)
    try {
      await crmApi.addCheckToVobQueue(parseInt(leadId), benEligibility.latest_check_id)
      setSubmitToVerifyState('sent')
      // Reload lead (new status=pending_vob), VOB records, and B.E.N.
      // snapshot. The success indicator resets after 4 seconds so the
      // button can be clicked again if needed (e.g. after a new check).
      handleVobCheckSuccess()
      setTimeout(() => setSubmitToVerifyState('idle'), 4000)
    } catch (err: any) {
      setSubmitToVerifyState('error')
      setSubmitToVerifyError(err?.message || 'Failed to submit to VOB queue')
      setTimeout(() => setSubmitToVerifyState('idle'), 6000)
    } finally {
      submitToVerifyInFlight.current = false
    }
  }

  const loadVobRecords = async () => {
    if (!leadId) return
    setVobRecordsLoading(true)
    try {
      const result = await crmApi.listLeadVobs(parseInt(leadId))
      setVobRecords(result.vobs || [])
    } catch (err) {
      console.error('Failed to load VOB records:', err)
    } finally {
      setVobRecordsLoading(false)
    }
  }

  const handleFieldSave = useCallback(async (key: string, value: string | number | boolean | null) => {
    if (!leadId || !lead) return

    const updateData: LeadUpdateRequest = { [key]: value }

    try {
      const updatedLead = await crmApi.updateLeadStatus(parseInt(leadId), updateData)
      setLead(updatedLead)
    } catch (err) {
      console.error('Failed to update field:', err)
      throw err
    }
  }, [leadId, lead])

  const handleVobToggle = useCallback(async (facilityKey: string, checked: boolean) => {
    if (!leadId || !lead) return
    try {
      const updatedLead = await crmApi.updateLeadStatus(parseInt(leadId), {
        facility_vob_flags: { [facilityKey]: checked }
      } as any)
      setLead(updatedLead)
    } catch (err) {
      console.error('Failed to update VOB toggle:', err)
    }
  }, [leadId, lead])

  // handleAdmitAlertToggle and admitAlertFacilities removed 2026-05-28 with
  // the FacilityCheckboxGrid from the Admit Alert section (Issue 12). The
  // facility_admit_alerts JSONB column is preserved on crm_enhancement so any
  // existing toggle state survives — re-introduce a Facility Routing section
  // if the broadcast-routing workflow needs surfacing again.

  if (isLoading) {
    return (
      <div className="min-h-screen bg-(--canvas) flex items-center justify-center">
        <div className="text-center">
          <div className="inline-block animate-spin rounded-full h-8 w-8 border-b-2 border-(--accent) mb-3"></div>
          <p className="text-(--ink-soft)">Loading prospect details...</p>
        </div>
      </div>
    )
  }

  if (error || !lead) {
    return (
      <div className="min-h-screen bg-(--canvas) flex items-center justify-center">
        <div className="text-center">
          <p className="text-(--crit) mb-4">{error || 'Prospect not found'}</p>
          <Button onClick={() => navigate(`${crmBase}/leads`)}>Back to Prospects</Button>
        </div>
      </div>
    )
  }

  // Build VOB facilities list from JSONB flags
  const vobFlags = (lead.facility_vob_flags ?? {}) as Record<string, boolean>
  const vobFacilities = Object.entries(vobFlags).map(([key, checked]) => ({
    key,
    label: FACILITIES.find(f => f.key === key)?.label || key.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase()),
    checked: Boolean(checked),
  }))

  // Current VOB workflow status — derived from the most-recent VOB record.
  // Falls back to lead.vob_verified flag when no records exist yet.
  const latestVobRecord = vobRecords.length === 0 ? null : vobRecords.reduce((latest, v) => {
    const lt = new Date(latest.updated_at || latest.created_at).getTime()
    const vt = new Date(v.updated_at || v.created_at).getTime()
    return vt > lt ? v : latest
  })
  const VOB_STATUS_DISPLAY: Record<string, { label: string; tone: string }> = {
    new: { label: 'New', tone: 'bg-(--accent-soft) text-(--accent) border-(--accent-line)' },
    claimed: { label: 'Claimed', tone: 'bg-(--accent-soft) text-(--accent) border-(--accent-line)' },
    in_progress: { label: 'In Progress', tone: 'bg-blue-500/20 text-blue-300 border-blue-500/40' },
    pending_approval: { label: 'Pending Approval', tone: 'bg-(--warn-soft) text-(--warn) border-(--warn-line)' },
    approved: { label: 'Approved', tone: 'bg-(--ok-soft) text-(--ok) border-(--ok-line)' },
    approved_with_funds: { label: 'Approved w/ Funds', tone: 'bg-(--ok-soft) text-(--ok) border-(--ok-line)' },
    denied: { label: 'Denied', tone: 'bg-(--crit-soft) text-(--crit) border-(--crit-line)' },
    sent: { label: 'Sent', tone: 'bg-purple-500/20 text-purple-300 border-purple-500/40' },
  }
  const vobStatusDisplay = latestVobRecord
    ? (VOB_STATUS_DISPLAY[latestVobRecord.status] ?? { label: latestVobRecord.status, tone: 'bg-(--surface-3) text-(--ink-soft) border-(--hairline-2)' })
    : lead.vob_verified
    ? { label: 'Verified', tone: 'bg-(--ok-soft) text-(--ok) border-(--ok-line)' }
    : { label: 'Not Started', tone: 'bg-(--surface-3) text-(--ink-soft) border-(--hairline-2)' }

  // Admit Alert facilities list removed with FacilityCheckboxGrid (Issue 12).
  // facility_admit_alerts JSONB column persists in DB for any historical
  // toggle state — surface in a Facility Routing section if needed.

  // Status flag color
  const getFlagColor = (flag: string | null) => {
    switch (flag) {
      case 'red': return 'bg-(--crit) shadow-red-500/50'
      case 'yellow': return 'bg-(--warn-soft)0 shadow-yellow-500/50'
      case 'green': return 'bg-(--ok) shadow-green-500/50'
      default: return 'bg-gray-500'
    }
  }

  return (
    <div className={embedded ? '' : 'min-h-screen bg-(--canvas)'}>
      {/* Issue 9 right-rail (Flagler 2026-05-28) — fixed-position floating
          card on xl+ screens so the patient's contact info stays visible
          while reps work in EC/Insurance/Admit Alert sections. */}
      <PatientQuickRef
        phone={lead.contact_phone}
        email={lead.contact_email}
        address={lead.contact_address}
        city={lead.contact_city}
        state={lead.contact_state}
        zip={lead.contact_zip}
      />
      {!embedded && (
        <>
          {/* Header */}
          <GlobalNav
            module={{ title: 'CRM', path: crmBase }}
            trailing={[
              { label: 'Leads', path: `${crmBase}/leads` },
              { label: cleanPII(lead.contact_name) || cleanPII(lead.patient_name) || lead.lead_id || 'Lead' },
            ]}
            actions={
              <>
                {lead.is_hotlist && (
                  <Star className="w-4 h-4 text-(--warn) fill-yellow-500" />
                )}
                {/* Status Badge */}
                <span className={`px-3 py-1 text-xs font-bold rounded-full border ${
                  lead.admitted
                    ? 'bg-(--ok-soft) text-(--ok) border-(--ok-line)'
                    : lead.vob_verified
                    ? 'bg-(--accent-soft) text-(--accent) border-(--accent-line)'
                    : lead.status === 'new'
                    ? 'bg-(--accent-soft) text-(--accent) border-(--accent-line)'
                    : 'bg-gray-500/20 text-(--ink-soft) border-(--hairline-2)/30'
                }`}>
                  {lead.admitted ? 'ADMITTED' : lead.vob_verified ? 'VOB VERIFIED' : (lead.status || 'NEW').toUpperCase()}
                </span>
                {/* Status Flag */}
                {lead.lead_status_flag && lead.lead_status_flag !== 'none' && (
                  <div className={`w-4 h-4 rounded-full ${getFlagColor(lead.lead_status_flag)} shadow-lg`} title={`Flag: ${lead.lead_status_flag}`} />
                )}
                {/* View in Salesforce Button */}
                {lead.salesforce_lead_id && lead.salesforce_instance_url && (
                  <a
                    href={`${lead.salesforce_instance_url}/lightning/r/Lead/${lead.salesforce_lead_id}/view`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex items-center gap-2 px-3 py-2 bg-(--accent)/20 hover:bg-(--accent)/30 text-(--accent) rounded-lg transition-colors border border-(--accent)/50"
                    title="View this prospect in Salesforce"
                  >
                    <ExternalLink className="w-4 h-4" />
                    <span className="text-sm font-medium">View in Salesforce</span>
                  </a>
                )}
                <button
                  onClick={() => navigate(`${crmBase}/leads`)}
                  className="flex items-center gap-2 px-3 py-2 bg-(--surface-3) hover:bg-(--surface-3)/50 text-(--ink-soft) rounded-lg transition-colors border border-(--hairline-2)/50"
                >
                  <span className="text-sm font-medium">Back to Prospects</span>
                </button>
              </>
            }
          />

        </>
      )}

      {/* Main Content */}
      <main className={embedded ? 'px-0 py-0' : 'max-w-7xl mx-auto px-6 py-6'}>
        {/* Quick Stats */}
        <div className="flex items-center gap-6 mb-8 py-4 px-1 border-b border-(--hairline)">
          <div className="flex items-center gap-2.5">
            <span className="text-xs text-(--ink-mute)">VOB</span>
            <span
              className={`px-2 py-0.5 text-xs font-semibold rounded-full border ${vobStatusDisplay.tone}`}
              title={latestVobRecord ? `Latest VOB record updated ${new Date(latestVobRecord.updated_at || latestVobRecord.created_at).toLocaleString()}` : 'No VOB records yet'}
            >
              {vobStatusDisplay.label}
            </span>
            {latestVobRecord && vobRecords.length > 1 && (
              <span className="text-[10px] text-(--ink-mute)">({vobRecords.length} records)</span>
            )}
          </div>
          <div className="h-4 w-px bg-(--surface-3)" />
          <div className="flex items-center gap-2.5">
            <div className={`w-2 h-2 rounded-full ${lead.admitted ? 'bg-(--accent-2)' : 'bg-gray-600'}`} />
            <span className="text-xs text-(--ink-mute)">Admission</span>
            <span className={`text-sm font-semibold ${lead.admitted ? 'text-(--accent-2)' : 'text-(--ink-soft)'}`}>
              {lead.admitted ? 'Admitted' : 'Not Admitted'}
            </span>
          </div>
          <div className="h-4 w-px bg-(--surface-3)" />
          <div className="flex items-center gap-2.5">
            <span className="text-xs text-(--ink-mute)">Rate</span>
            <span className={`text-sm font-semibold ${lead.rate ? 'text-(--ok)' : 'text-(--ink-mute)'}`}>
              {lead.rate ? `$${lead.rate.toLocaleString()}/day` : '—'}
            </span>
          </div>
          <div className="h-4 w-px bg-(--surface-3)" />
          <div className="flex items-center gap-2.5">
            <span className="text-xs text-(--ink-mute)">Score</span>
            <span className="text-sm font-semibold text-(--ink)">{lead.lead_score || 0}</span>
          </div>
        </div>

        {/* Tabs */}
        <div className="border-b border-(--hairline) mb-6">
          <div className="flex gap-0">
            {[
              { id: 'details' as const, label: 'Details', icon: FileText, badge: 0 },
              { id: 'pre-screen' as const, label: 'Pre-Screen', icon: ClipboardList, badge: 0 },
              { id: 'tasks' as const, label: 'Tasks', icon: ListTodo, badge: 0 },
              { id: 'activity' as const, label: 'Activity', icon: Activity, badge: 0 },
              { id: 'messenger' as const, label: 'Internal Messenger', icon: MessageSquare, badge: messengerUnread },
            ].map((tab) => {
              const Icon = tab.icon
              const isActive = activeTab === tab.id
              return (
                <button
                  key={tab.id}
                  onClick={() => { setActiveTab(tab.id); if (tab.id === 'messenger') setMessengerUnread(0) }}
                  className={`px-5 py-2.5 text-sm font-medium transition-all relative ${
                    isActive ? 'text-(--ink)' : 'text-(--ink-mute) hover:text-(--ink-soft)'
                  }`}
                >
                  <div className="flex items-center gap-2">
                    <Icon className="w-4 h-4" />
                    {tab.label}
                    {tab.badge > 0 && !isActive && (
                      <span className="px-1.5 py-0.5 rounded-full text-[10px] font-bold bg-(--accent) text-(--ink) min-w-[18px] text-center animate-pulse">
                        {tab.badge}
                      </span>
                    )}
                  </div>
                  {isActive && (
                    <div className="absolute bottom-0 left-0 right-0 h-[2px] bg-(--surface) rounded-full" />
                  )}
                </button>
              )
            })}
          </div>
        </div>

        {activeTab === 'details' && (
          <EditableFieldPageEditModeContext.Provider value={pageEditMode}>
          <div className="space-y-6">
            {/* Page-edit-mode toggle. When ON, every EditableField on the
                page renders open and the floating Save All button at the
                bottom commits all dirty fields in one shot. When OFF,
                the classic click-to-edit + tab-auto-save flow is used. */}
            <div className="flex items-center justify-between p-3 rounded-xl border border-(--hairline-2) bg-(--surface-2)">
              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => setPageEditMode(v => !v)}
                  className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border text-sm font-medium transition-all ${
                    pageEditMode
                      ? 'bg-(--accent) text-(--accent-ink) border-(--accent) shadow-md'
                      : 'bg-(--surface-3) text-(--ink-soft) border-(--hairline) hover:text-(--ink) hover:border-(--accent)/40'
                  }`}
                  title={pageEditMode ? 'Exit page edit mode' : 'Open every field for editing at once'}
                >
                  <Pencil className="w-3.5 h-3.5" />
                  {pageEditMode ? 'Editing whole page' : 'Edit whole page'}
                </button>
                <span className="text-xs text-(--ink-mute)">
                  {pageEditMode
                    ? 'Tab between fields — Save All commits everything. Auto-save still fires on blur.'
                    : 'Click a field to edit, or Tab through. Fields auto-save on blur.'}
                </span>
              </div>
            </div>
            {/* Section 1: Lead Information — rewritten per Flagler client
                feedback 2026-05-28 (Issue 7). Salesforce-parity 20-field
                column-major split. Field order is exact to Michelle's target
                screenshot:

                  LEFT (10):  Account Name · Opportunity ID · Opportunity Owner ·
                              Insurance Obtained By · PA Completed By · Pitch 1 ·
                              Pitch 2 · Closer · Finances Disclosed by · Assigned Agent
                  RIGHT (10): Lead Source · Inbound Referral Organization ·
                              How did you hear about us? · Qualifying Factors ·
                              Stage · Disposition · Closer Assist · Comments ·
                              Last Note Date/Time · Last Written Note

                Migration 225 adds 8 columns: 4 user-FK
                (insurance_obtained_by_user_id, pa_completed_by_user_id,
                closer_assist_user_id, finances_disclosed_by_user_id) and 4
                text/freeform (pitch_1, pitch_2, inbound_referral_org, comments).

                Derived display-only fields:
                  - Opportunity ID = "L-{lead.id}" (formatted client-side; will
                    move to API layer in a follow-up so the format stays
                    consistent across surfaces)
                  - Last Note Date/Time + Last Written Note are derived from
                    the latest CRMNote at the API layer (follow-up — for now
                    they render as "—" placeholders).

                Fields trimmed from this section (still editable via API,
                some surfaced in other sections — Stage Flag/Hotlist Note via
                lead header, Facility via Admit Alert, etc.):
                  is_form, lead_created_at, referred_by, lead_id, call_note,
                  chat_id, facility_name, last_activity_at, admitted_at,
                  lead_status_flag, hotlist_note, email_opt_in,
                  alumni_followup_stage, labels (rendered separately below). */}
            <CollapsibleSection title="Lead Information" icon={<User className="w-5 h-5" />} accentColor="cyan">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
                {/* LEFT — Identity + ownership/handoff */}
                <div className="space-y-4">
                  {/* Account Name = facility/account, NOT the patient. Fall
                      back to "—" (rendered empty by EditableField) when
                      facility_name is null instead of leaking contact_name
                      into the field — that fallback confused reps because
                      Account Name should describe the org/facility, not the
                      person (Flagler client feedback 2026-05-29 verification). */}
                  <EditableField label="Account Name" value={lead.facility_name} fieldKey="facility_name" onSave={handleFieldSave} />
                  <div>
                    <label className="block text-xs font-medium text-(--ink-soft) mb-1">Opportunity ID</label>
                    <p className="text-sm text-(--ink) font-mono px-3 py-2 bg-(--surface-3)/40 rounded-lg border border-(--hairline-2)/30">
                      L-{lead.id}
                    </p>
                  </div>
                  <UserPickerField label="Opportunity Owner" value={lead.lead_owner_user_id} fieldKey="lead_owner_user_id" teamMembers={teamMembers} onSave={handleFieldSave} />
                  <UserPickerField label="Insurance Obtained By" value={lead.insurance_obtained_by_user_id} fieldKey="insurance_obtained_by_user_id" teamMembers={teamMembers} onSave={handleFieldSave} />
                  <UserPickerField label="PA Completed By" value={lead.pa_completed_by_user_id} fieldKey="pa_completed_by_user_id" teamMembers={teamMembers} onSave={handleFieldSave} />
                  <EditableField label="Pitch 1" value={lead.pitch_1} fieldKey="pitch_1" onSave={handleFieldSave} type="textarea" />
                  <UserPickerField label="Pitch 1 By" value={lead.pitch_1_by_user_id} fieldKey="pitch_1_by_user_id" teamMembers={teamMembers} onSave={handleFieldSave} />
                  <EditableField label="Pitch 2" value={lead.pitch_2} fieldKey="pitch_2" onSave={handleFieldSave} type="textarea" />
                  <UserPickerField label="Pitch 2 By" value={lead.pitch_2_by_user_id} fieldKey="pitch_2_by_user_id" teamMembers={teamMembers} onSave={handleFieldSave} />
                  <UserPickerField label="Closer" value={lead.closer_user_id} fieldKey="closer_user_id" teamMembers={teamMembers} onSave={handleFieldSave} />
                  <UserPickerField label="Finances Disclosed by" value={lead.finances_disclosed_by_user_id} fieldKey="finances_disclosed_by_user_id" teamMembers={teamMembers} onSave={handleFieldSave} />
                  <UserPickerField label="Assigned Agent" value={lead.assigned_to_user_id} fieldKey="assigned_to_user_id" teamMembers={teamMembers} onSave={handleFieldSave} />
                </div>
                {/* RIGHT — Source/Stage/Notes */}
                <div className="space-y-4">
                  <EditableField label="Lead Source" value={lead.lead_source} fieldKey="lead_source" onSave={handleFieldSave} />
                  <EditableField label="Inbound Referral Organization" value={lead.inbound_referral_org} fieldKey="inbound_referral_org" onSave={handleFieldSave} />
                  <EditableField label="How did you hear about us?" value={lead.how_did_you_hear} fieldKey="how_did_you_hear" onSave={handleFieldSave} />
                  <div>
                    <label className="block text-xs font-medium text-(--ink-soft) mb-1">Qualifying Factors</label>
                    <div className="flex flex-wrap gap-1.5">
                      {(lead.qualifying_factors && lead.qualifying_factors.length > 0) ? lead.qualifying_factors.map((f: string) => (
                        <span key={f} className="px-2 py-0.5 rounded-full bg-(--accent-soft) text-(--accent) text-xs border border-(--accent-line)">
                          {f.replace(/_/g, ' ')}
                        </span>
                      )) : <span className="text-xs text-(--ink-mute)">None</span>}
                    </div>
                  </div>
                  <EditableField label="Stage" value={lead.status} fieldKey="status" onSave={handleFieldSave} type="select" options={leadStatusOptions} />
                  <EditableField label="Disposition" value={lead.disposition} fieldKey="disposition" onSave={handleFieldSave} type="select" options={dispositionOptions} />
                  <UserPickerField label="Closer Assist" value={lead.closer_assist_user_id} fieldKey="closer_assist_user_id" teamMembers={teamMembers} onSave={handleFieldSave} />
                  <EditableField label="Comments" value={lead.comments} fieldKey="comments" onSave={handleFieldSave} type="textarea" />
                  <div>
                    <label className="block text-xs font-medium text-(--ink-soft) mb-1">Last Note Date/Time</label>
                    <p className="text-sm text-(--ink-mute) px-3 py-2 italic">
                      {/* TODO Issue 7 follow-up: derive from latest CRMNote in API layer */}
                      &mdash;
                    </p>
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-(--ink-soft) mb-1">Last Written Note</label>
                    <p className="text-sm text-(--ink-mute) px-3 py-2 italic">
                      {/* TODO Issue 7 follow-up: derive from latest CRMNote body */}
                      &mdash;
                    </p>
                  </div>
                </div>
              </div>
            </CollapsibleSection>

            {/* Section 2: Patient Details — rewritten per Flagler client
                feedback 2026-05-28 (Issue 8). 16-field column-major split that
                merges the old Patient Information + Address Information
                sections into a single card matching Michelle's target
                screenshot. Field order is exactly her spec:

                  LEFT (8):  Opportunity Name · First Name Last Init ·
                             Preferred Name · DOB · Age · Birth Sex ·
                             Transgender · Caller Phone
                  RIGHT (8): Guest Phone · Guest Email · Address · City ·
                             Home State · Zip · Time Zone · SSN

                Migration 224 added preferred_name, is_transgender, guest_email,
                time_zone, patient_ssn_encrypted (PHI — EncryptedString at ORM).
                first_name_last_initial column existed but was rendered in
                Admit Alert; that field rendering also stayed there for
                back-compat with the Admit Alert workflow.

                Caller-is-Patient checkbox moved to the section header (when
                checked, Guest Phone/Email mirror Caller Phone/contact_email
                semantics — auto-mirror is a planned follow-up). */}
            <CollapsibleSection title="Patient Details" icon={<Heart className="w-5 h-5" />} accentColor="purple">
              <div className="mb-4 flex items-center gap-3">
                <EditableField label="Caller is Patient" value={lead.caller_is_patient} fieldKey="caller_is_patient" onSave={handleFieldSave} type="checkbox" />
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
                {/* LEFT — Identity */}
                <div className="space-y-4">
                  <EditableField label="Opportunity Name" value={lead.patient_name || lead.contact_name} fieldKey="patient_name" onSave={handleFieldSave} />
                  <EditableField label="First Name Last Init" value={lead.first_name_last_initial} fieldKey="first_name_last_initial" onSave={handleFieldSave} />
                  <EditableField label="Preferred Name" value={lead.preferred_name} fieldKey="preferred_name" onSave={handleFieldSave} />
                  <EditableField label="DOB" value={lead.patient_dob} fieldKey="patient_dob" onSave={handleFieldSave} type="date" />
                  <EditableField label="Age" value={lead.patient_age} fieldKey="patient_age" onSave={handleFieldSave} type="number" />
                  <EditableField label="Birth Sex" value={lead.patient_gender} fieldKey="patient_gender" onSave={handleFieldSave} type="select" options={GENDER_OPTIONS} />
                  <EditableField label="Transgender" value={lead.is_transgender} fieldKey="is_transgender" onSave={handleFieldSave} type="checkbox" />
                  <EditableField label="Caller Phone" value={lead.contact_phone} fieldKey="contact_phone" onSave={handleFieldSave} type="phone" />
                </div>
                {/* RIGHT — Contact + Address */}
                <div className="space-y-4">
                  <EditableField label="Guest Phone" value={lead.guest_phone} fieldKey="guest_phone" onSave={handleFieldSave} type="phone" />
                  <EditableField label="Guest Email" value={lead.guest_email} fieldKey="guest_email" onSave={handleFieldSave} type="email" />
                  <EditableField label="Address" value={lead.contact_address} fieldKey="contact_address" onSave={handleFieldSave} />
                  <EditableField label="City" value={lead.contact_city} fieldKey="contact_city" onSave={handleFieldSave} />
                  <EditableField label="Home State" value={lead.contact_state} fieldKey="contact_state" onSave={handleFieldSave} />
                  <EditableField label="Zip" value={lead.contact_zip} fieldKey="contact_zip" onSave={handleFieldSave} />
                  <EditableField label="Time Zone" value={lead.time_zone} fieldKey="time_zone" onSave={handleFieldSave} />
                  <EditableField label="SSN" value={lead.patient_ssn_encrypted} fieldKey="patient_ssn_encrypted" onSave={handleFieldSave} />
                </div>
              </div>
            </CollapsibleSection>

            {/* Section 3: Contact Extras — removed per Flagler client
                feedback 2026-06-01. contact_email + patient_email_opt_in
                columns remain in the DB but are no longer surfaced in the UI. */}

            {/* Section 4: Emergency Contacts */}
            <CollapsibleSection title="Emergency Contacts" icon={<Phone className="w-5 h-5" />} accentColor="orange">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
                {/* Field order: Name → Relationship → Phone → Email.
                    Relationship moved up per Flagler client feedback 2026-05-28
                    (Issue 9). Reps read the EC's relationship to the patient
                    before they read the number — disambiguation comes first. */}
                <div className="space-y-4">
                  <h4 className="font-semibold text-(--warn) border-b border-(--warn-line) pb-2">Emergency Contact 1</h4>
                  <EditableField label="Name" value={lead.ec1_name} fieldKey="ec1_name" onSave={handleFieldSave} />
                  <EditableField label="Relationship" value={lead.ec1_relationship} fieldKey="ec1_relationship" onSave={handleFieldSave} type="select" options={RELATIONSHIP_OPTIONS} />
                  <EditableField label="Phone" value={lead.ec1_phone} fieldKey="ec1_phone" onSave={handleFieldSave} type="phone" />
                  <EditableField label="Email" value={lead.ec1_email} fieldKey="ec1_email" onSave={handleFieldSave} type="email" />
                </div>
                <div className="space-y-4">
                  <h4 className="font-semibold text-(--warn) border-b border-(--warn-line) pb-2">Emergency Contact 2</h4>
                  <EditableField label="Name" value={lead.ec2_name} fieldKey="ec2_name" onSave={handleFieldSave} />
                  <EditableField label="Relationship" value={lead.ec2_relationship} fieldKey="ec2_relationship" onSave={handleFieldSave} type="select" options={RELATIONSHIP_OPTIONS} />
                  <EditableField label="Phone" value={lead.ec2_phone} fieldKey="ec2_phone" onSave={handleFieldSave} type="phone" />
                  <EditableField label="Email" value={lead.ec2_email} fieldKey="ec2_email" onSave={handleFieldSave} type="email" />
                </div>
              </div>
            </CollapsibleSection>

            {/* B.E.N. Eligibility Verification */}
            <CollapsibleSection title="B.E.N. Eligibility Verification" icon={<Shield className="w-5 h-5" />} accentColor="green">
              {benLoading ? (
                <div className="flex items-center justify-center py-8">
                  <RefreshCw className="w-5 h-5 text-(--accent) animate-spin mr-2" />
                  <span className="text-(--ink-soft)">Loading eligibility data...</span>
                </div>
              ) : benEligibility?.has_eligibility ? (
                <div className="space-y-6">
                  {/* Status Banner — 4 states. is_active=null with no payer
                      error means Mixed/Unknown ("NEEDS FOLLOW-UP", amber);
                      coverage_status='Payer Rejected' means AAA reject (red).
                      Old binary Active/Inactive rendering misled the user on
                      ambiguous Stedi responses. */}
                  {(() => {
                    const cs = (benEligibility.coverage_status || '').toLowerCase()
                    const isActive = benEligibility.is_active === true
                    const isInactive = benEligibility.is_active === false || cs === 'inactive'
                    const isRejected = cs === 'payer rejected'
                    const variant: 'ok' | 'crit' | 'warn' = isActive
                      ? 'ok'
                      : isInactive || isRejected
                      ? 'crit'
                      : 'warn'
                    const label = isActive
                      ? 'Active Coverage'
                      : isInactive
                      ? 'Inactive Coverage'
                      : isRejected
                      ? 'Payer Rejected'
                      : 'Needs Follow-Up'
                    const Icon = variant === 'ok' ? CheckCircle : variant === 'warn' ? AlertCircle : XCircle
                    const bgClass = variant === 'ok'
                      ? 'bg-gradient-to-r from-green-500/20 to-emerald-500/10 border-(--ok-line)'
                      : variant === 'warn'
                      ? 'bg-gradient-to-r from-amber-500/20 to-yellow-500/10 border-(--warn-line)'
                      : 'bg-gradient-to-r from-red-500/20 to-orange-500/10 border-(--crit-line)'
                    const tokenClass = variant === 'ok' ? 'text-(--ok)' : variant === 'warn' ? 'text-(--warn)' : 'text-(--crit)'
                    return (
                  <div className={`rounded-xl p-4 border-2 ${bgClass}`}>
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-3">
                        <Icon className={`w-6 h-6 ${tokenClass}`} />
                        <div>
                          <p className={`text-lg font-bold ${tokenClass}`}>{label}</p>
                          <p className="text-sm text-(--ink-soft)">
                            {benEligibility.payer_name} • {benEligibility.plan_name || benEligibility.plan_type || 'Plan'}
                          </p>
                        </div>
                      </div>
                      <div className="text-right">
                        <p className="text-xs text-(--ink-mute)">Last Verified</p>
                        <p className="text-sm text-(--ink-soft)">
                          {benEligibility.latest_check_date
                            ? new Date(benEligibility.latest_check_date).toLocaleDateString()
                            : 'N/A'}
                        </p>
                      </div>
                    </div>
                  </div>
                  )
                  })()}

                  {/* Key Benefits Grid */}
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                    {/* Deductible */}
                    <div className="bg-(--surface-2) rounded-xl p-4 border border-(--hairline-2)/30">
                      <p className="text-xs text-(--ink-mute) uppercase tracking-wider mb-1">Deductible Remaining</p>
                      <p className="text-xl font-bold text-(--accent)">
                        {benEligibility.ind_deductible_remaining != null
                          ? `$${benEligibility.ind_deductible_remaining.toLocaleString()}`
                          : '—'}
                      </p>
                      {benEligibility.ind_deductible_total != null && (
                        <p className="text-xs text-(--ink-mute)">of ${benEligibility.ind_deductible_total.toLocaleString()}</p>
                      )}
                    </div>

                    {/* OOP */}
                    <div className="bg-(--surface-2) rounded-xl p-4 border border-(--hairline-2)/30">
                      <p className="text-xs text-(--ink-mute) uppercase tracking-wider mb-1">OOP Remaining</p>
                      <p className="text-xl font-bold text-(--accent-2)">
                        {benEligibility.ind_oop_remaining != null
                          ? `$${benEligibility.ind_oop_remaining.toLocaleString()}`
                          : '—'}
                      </p>
                      {benEligibility.ind_oop_max != null && (
                        <p className="text-xs text-(--ink-mute)">of ${benEligibility.ind_oop_max.toLocaleString()}</p>
                      )}
                    </div>

                    {/* Copay */}
                    <div className="bg-(--surface-2) rounded-xl p-4 border border-(--hairline-2)/30">
                      <p className="text-xs text-(--ink-mute) uppercase tracking-wider mb-1">Copay</p>
                      <p className="text-xl font-bold text-(--ok)">
                        {benEligibility.copay_amount != null
                          ? `$${benEligibility.copay_amount.toLocaleString()}`
                          : benEligibility.mh_copay != null
                          ? `$${benEligibility.mh_copay.toLocaleString()}`
                          : '—'}
                      </p>
                    </div>

                    {/* Coinsurance */}
                    <div className="bg-(--surface-2) rounded-xl p-4 border border-(--hairline-2)/30">
                      <p className="text-xs text-(--ink-mute) uppercase tracking-wider mb-1">Coinsurance</p>
                      <p className="text-xl font-bold text-(--warn)">
                        {benEligibility.coinsurance_percent != null
                          ? `${benEligibility.coinsurance_percent}%`
                          : benEligibility.mh_coinsurance_percent != null
                          ? `${benEligibility.mh_coinsurance_percent}%`
                          : '—'}
                      </p>
                    </div>
                  </div>

                  {/* Treatment-Specific Benefits */}
                  {(benEligibility.mh_inpatient_days_remaining != null ||
                    benEligibility.sa_detox_days_remaining != null ||
                    benEligibility.residential_days_remaining != null) && (
                    <div className="space-y-3">
                      <h4 className="text-xs text-(--ink-soft) uppercase tracking-wider font-semibold">Treatment Benefits</h4>
                      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                        {benEligibility.mh_inpatient_days_remaining != null && (
                          <div className="bg-(--surface-2) rounded-lg p-3 flex items-center justify-between">
                            <span className="text-sm text-(--ink-soft)">MH Inpatient Days</span>
                            <span className="text-sm font-bold text-(--accent)">{benEligibility.mh_inpatient_days_remaining} remaining</span>
                          </div>
                        )}
                        {benEligibility.sa_detox_days_remaining != null && (
                          <div className="bg-(--surface-2) rounded-lg p-3 flex items-center justify-between">
                            <span className="text-sm text-(--ink-soft)">SA Detox Days</span>
                            <span className="text-sm font-bold text-(--accent-2)">{benEligibility.sa_detox_days_remaining} remaining</span>
                          </div>
                        )}
                        {benEligibility.residential_days_remaining != null && (
                          <div className="bg-(--surface-2) rounded-lg p-3 flex items-center justify-between">
                            <span className="text-sm text-(--ink-soft)">Residential Days</span>
                            <span className="text-sm font-bold text-(--ok)">{benEligibility.residential_days_remaining} remaining</span>
                          </div>
                        )}
                      </div>
                    </div>
                  )}

                  {/* Prior Auth & Contact */}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    {/* Prior Auth */}
                    <div className="bg-(--surface-2) rounded-xl p-4 border border-(--hairline-2)/30">
                      <div className="flex items-center gap-2 mb-2">
                        <AlertCircle className="w-4 h-4 text-(--warn)" />
                        <span className="text-sm font-semibold text-(--ink-soft)">Prior Authorization</span>
                      </div>
                      <p className={`text-lg font-bold ${benEligibility.prior_auth_required ? 'text-(--warn)' : 'text-(--ok)'}`}>
                        {benEligibility.prior_auth_required ? 'Required' : 'Not Required'}
                      </p>
                      {benEligibility.prior_auth_phone && (
                        <p className="text-xs text-(--ink-mute) mt-1">Phone: {benEligibility.prior_auth_phone}</p>
                      )}
                    </div>

                    {/* Policy Info */}
                    <div className="bg-(--surface-2) rounded-xl p-4 border border-(--hairline-2)/30">
                      <div className="flex items-center gap-2 mb-2">
                        <FileText className="w-4 h-4 text-(--accent)" />
                        <span className="text-sm font-semibold text-(--ink-soft)">Policy Details</span>
                      </div>
                      <div className="space-y-1">
                        {benEligibility.member_id && (
                          <p className="text-xs text-(--ink-soft)">Member ID: <span className="text-(--ink)">{benEligibility.member_id}</span></p>
                        )}
                        {benEligibility.group_number && (
                          <p className="text-xs text-(--ink-soft)">Group #: <span className="text-(--ink)">{benEligibility.group_number}</span></p>
                        )}
                        {benEligibility.total_checks > 0 && (
                          <p className="text-xs text-(--ink-mute) mt-2">{benEligibility.total_checks} verification{benEligibility.total_checks > 1 ? 's' : ''} on file</p>
                        )}
                      </div>
                    </div>
                  </div>

                  {/* Actions */}
                  <div className="flex items-center justify-between pt-2 border-t border-(--hairline-2) flex-wrap gap-3">
                    <p className="text-xs text-(--ink-mute)">
                      Data from B.E.N. (Benefits Eligibility Navigator) via Stedi
                    </p>
                    <div className="flex items-center gap-3 flex-wrap">
                      {/* "Submit to Verify" — pushes the current B.E.N. result to
                          the biller queue and auto-flips stage to Pending VOB on
                          the backend. Once the LATEST check is already queued, swap
                          to a persistent "In VOB Queue" badge (idempotency signal,
                          from the original B.E.N. panel UX) so reps don't re-submit
                          the same check; a freshly-run check (new latest_check_id)
                          surfaces the button again. */}
                      {benEligibility?.latest_check_id &&
                       vobRecords.some(v => v.ben_eligibility_check_id === benEligibility.latest_check_id) ? (
                        <span className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-(--ok)">
                          <CheckCircle className="w-3 h-3" /> In VOB Queue
                        </span>
                      ) : (
                        <button
                          onClick={handleSubmitToVerify}
                          disabled={submitToVerifyState === 'submitting'}
                          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition-all disabled:opacity-50 ${
                            submitToVerifyState === 'sent'
                              ? 'bg-(--ok-soft) border-(--ok-line) text-(--ok)'
                              : submitToVerifyState === 'error'
                              ? 'bg-(--crit-soft) border-(--crit-line) text-(--crit)'
                              : 'bg-gradient-to-r from-green-500 to-emerald-500 border-(--ok-line) text-(--ink) hover:from-green-400 hover:to-emerald-400 shadow-sm shadow-green-500/25'
                          }`}
                          title={submitToVerifyState === 'error' ? (submitToVerifyError || 'Failed') : 'Send this eligibility result to the biller VOB queue and advance stage to Pending VOB'}
                        >
                          {submitToVerifyState === 'submitting' ? <RefreshCw className="w-3 h-3 animate-spin" /> : <Send className="w-3 h-3" />}
                          {submitToVerifyState === 'sent' ? 'Sent to VOB Queue' : submitToVerifyState === 'submitting' ? 'Submitting…' : 'Submit to Verify'}
                        </button>
                      )}
                      <button
                        onClick={() => setShowVobModal(true)}
                        className="inline-flex items-center gap-1 px-3 py-1.5 bg-gradient-to-r from-green-500/20 to-emerald-500/20
                          border border-(--ok-line) rounded-lg text-(--ok) text-xs font-medium
                          hover:border-(--ok) hover:shadow-lg hover:shadow-(--shadow-sm) transition-all"
                      >
                        <RefreshCw className="w-3 h-3" />
                        Re-verify
                      </button>
                      <button
                        onClick={() => {
                          // Deep-link to the specific eligibility check rather than
                          // dumping the user on the B.E.N. dashboard root with no
                          // context. The B.E.N. page reads ?check=<id> on mount and
                          // opens that check's detail panel (BEN.tsx:910).
                          // SaaS users access B.E.N. at /saas/ben (the /ben route
                          // is internal-only and bounces SaaS users to the
                          // dashboard). Mirror the crmBase pattern above.
                          const benBase = authApi.isSaaS() ? '/saas/ben' : '/ben'
                          navigate(
                            benEligibility?.latest_check_id
                              ? `${benBase}?check=${benEligibility.latest_check_id}`
                              : benBase
                          )
                        }}
                        className="flex items-center gap-1 text-xs text-(--accent) hover:text-(--accent) transition-colors"
                      >
                        View in B.E.N. <ExternalLink className="w-3 h-3" />
                      </button>
                    </div>
                  </div>
                </div>
              ) : benEligibility?.latest_check_id ? (
                /* Latest check exists but returned no usable info (AAA-rejected
                   or error). Surface what came back so the agent can fix inputs
                   and re-run — previously this fell through to "No eligibility
                   data available", making it look like the check never ran. */
                <div className="space-y-4">
                  <div className="rounded-xl p-4 border-2 bg-gradient-to-r from-red-500/20 to-orange-500/10 border-(--crit-line)">
                    <div className="flex items-start gap-3">
                      <XCircle className="w-6 h-6 text-(--crit) shrink-0 mt-0.5" />
                      <div className="flex-1">
                        <p className="text-lg font-bold text-(--crit)">
                          {(benEligibility.coverage_status || '').toLowerCase() === 'payer rejected'
                            ? 'Payer Rejected'
                            : 'Eligibility Check Failed'}
                        </p>
                        <p className="text-sm text-(--ink-soft) mt-0.5">
                          {benEligibility.payer_error_user_message
                            || benEligibility.payer_error_description
                            || 'The payer returned no usable benefits. Verify the entered patient/policy details, then re-run.'}
                        </p>
                        {benEligibility.payer_error_code && (
                          <div className="mt-2 flex items-center gap-2 flex-wrap text-xs">
                            <span className="font-mono px-2 py-0.5 rounded bg-(--crit-soft) text-(--crit)">
                              AAA {benEligibility.payer_error_code}
                            </span>
                            {benEligibility.latest_check_date && (
                              <span className="text-(--ink-mute)">
                                {new Date(benEligibility.latest_check_date).toLocaleString()}
                              </span>
                            )}
                          </div>
                        )}
                        {benEligibility.payer_error_resolution && (
                          <details className="mt-2 text-xs text-(--ink-soft)">
                            <summary className="cursor-pointer hover:text-(--ink)">Resolution hint from Stedi</summary>
                            <p className="mt-2 whitespace-pre-line pl-2 border-l border-(--hairline-2)">
                              {benEligibility.payer_error_resolution}
                            </p>
                          </details>
                        )}
                      </div>
                    </div>
                  </div>
                  {/* Even on payer-rejected results, the rep can still
                      push to the biller queue — billers will manually
                      verify via portal. Backend still flips lead.status
                      to Pending VOB. */}
                  <div className="flex flex-col gap-2">
                    <button
                      onClick={handleSubmitToVerify}
                      disabled={submitToVerifyState === 'submitting'}
                      className={`w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded-xl text-sm font-semibold shadow-lg transition-all disabled:opacity-50 ${
                        submitToVerifyState === 'sent'
                          ? 'bg-(--ok-soft) border border-(--ok-line) text-(--ok) shadow-none'
                          : submitToVerifyState === 'error'
                          ? 'bg-(--crit-soft) border border-(--crit-line) text-(--crit) shadow-none'
                          : 'bg-gradient-to-r from-green-500 to-emerald-500 hover:from-green-400 hover:to-emerald-400 text-(--ink) shadow-green-500/25'
                      }`}
                    >
                      {submitToVerifyState === 'submitting' ? <RefreshCw className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
                      {submitToVerifyState === 'sent' ? 'Sent to VOB Queue — Stage: Pending VOB' : submitToVerifyState === 'submitting' ? 'Submitting…' : 'Submit to Verify (send to biller queue)'}
                    </button>
                    <button
                      onClick={() => setShowVobModal(true)}
                      className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 bg-(--surface-3) hover:bg-(--surface-3)/70 text-(--ink-soft) hover:text-(--ink) text-sm font-medium rounded-xl border border-(--hairline-2) transition-all"
                    >
                      <Shield className="w-4 h-4" />
                      Re-run VOB Check
                    </button>
                  </div>
                </div>
              ) : (
                <div className="text-center py-8">
                  <Shield className="w-12 h-12 text-(--ink-mute) mx-auto mb-3" />
                  <p className="text-(--ink-soft) mb-2">No eligibility data available</p>
                  <p className="text-xs text-(--ink-mute) mb-4">
                    {benEligibility?.patient_name
                      ? `Patient: ${benEligibility.patient_name} - No checks yet`
                      : 'Run a VOB check to verify insurance eligibility'}
                  </p>
                  <div className="flex items-center justify-center gap-3 flex-wrap">
                    {/* Even with no eligibility check yet, expose
                        "Submit to Verify" so the rep can send the
                        existing Insurance Information section straight
                        to the biller queue. Without a saved B.E.N.
                        check, the handler opens the modal first so a
                        check gets created — then "Add to VOB Queue"
                        inside the modal completes the submission. */}
                    <button
                      onClick={handleSubmitToVerify}
                      disabled={submitToVerifyState === 'submitting'}
                      className="inline-flex items-center gap-2 px-4 py-2 bg-gradient-to-r from-green-500 to-emerald-500 hover:from-green-400 hover:to-emerald-400 text-(--ink) text-sm font-semibold rounded-xl shadow-lg shadow-green-500/25 transition-all disabled:opacity-50"
                    >
                      {submitToVerifyState === 'submitting' ? <RefreshCw className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
                      Submit to Verify
                    </button>
                    <button
                      onClick={() => setShowVobModal(true)}
                      className="inline-flex items-center gap-2 px-4 py-2 bg-(--surface-3) hover:bg-(--surface-3)/70 text-(--ink-soft) hover:text-(--ink) text-sm font-medium rounded-xl border border-(--hairline-2) transition-all"
                    >
                      <Shield className="w-4 h-4" />
                      Run VOB Check
                    </button>
                  </div>
                </div>
              )}
            </CollapsibleSection>

            {/* Section 5: Insurance Information — rewritten per Flagler client
                feedback 2026-05-28 (Issue 10). 6-left/5-right column-major split:
                  LEFT (Policy):    Insurance Provider · Member ID · Group Number ·
                                    Insurance Provider Phone · Plan Type · Funding Type
                  RIGHT (Subscriber): Subscriber Name · Subscriber Relationship ·
                                      Subscriber Employer · Subscriber DOB · VerifyTX Info

                Semantic fix: the legacy `primary_subscriber` column stored
                relationship values (self/spouse/parent/other), not a person
                name. Split into subscriber_name (encrypted) +
                subscriber_relationship via migration 221. primary_subscriber
                stays in the DB as a read-through shim — drop once we've
                verified no other consumers (e.g. vob_records.py L1250) need it.

                Rate removed from this section (belongs in HFA/Finance per
                parity spec). Policy Number kept pending tester confirmation
                on whether it's distinct from Member ID. */}
            <CollapsibleSection title="Insurance Information" icon={<Building2 className="w-5 h-5" />} accentColor="cyan">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
                {/* LEFT — Policy */}
                <div className="space-y-4">
                  <EditableField label="Insurance Provider" value={lead.insurance_name} fieldKey="insurance_name" onSave={handleFieldSave} />
                  <EditableField label="Member ID" value={lead.member_id} fieldKey="member_id" onSave={handleFieldSave} />
                  <EditableField label="Group Number" value={lead.group_id} fieldKey="group_id" onSave={handleFieldSave} />
                  <EditableField label="Insurance Provider Phone" value={lead.insurance_phone} fieldKey="insurance_phone" onSave={handleFieldSave} type="phone" />
                  <EditableField label="Plan Type" value={lead.plan_type} fieldKey="plan_type" onSave={handleFieldSave} type="select" options={planTypeOptions} placeholder="Select plan type" />
                  <EditableField label="Funding Type" value={lead.funding_type} fieldKey="funding_type" onSave={handleFieldSave} type="select" options={fundingTypeOptions} placeholder="Select funding type" />
                </div>
                {/* RIGHT — Subscriber */}
                <div className="space-y-4">
                  <EditableField label="Subscriber Name" value={lead.subscriber_name} fieldKey="subscriber_name" onSave={handleFieldSave} />
                  <EditableField label="Subscriber Relationship" value={lead.subscriber_relationship} fieldKey="subscriber_relationship" onSave={handleFieldSave} type="select" options={subscriberRelationshipOptions} placeholder="Select relationship" />
                  <EditableField label="Subscriber Employer" value={lead.subscriber_employer} fieldKey="subscriber_employer" onSave={handleFieldSave} />
                  <EditableField label="Subscriber DOB" value={lead.subscriber_dob} fieldKey="subscriber_dob" onSave={handleFieldSave} type="date" />
                  <EditableField label="VerifyTX Info" value={lead.verify_tx_link} fieldKey="verify_tx_link" onSave={handleFieldSave} type="url" />
                </div>
              </div>
            </CollapsibleSection>

            {/* Section 5b: Secondary Insurance — rewritten per Flagler client
                feedback 2026-05-28 (Issue 11). Mirrors Primary's 6-left/5-right
                column-major split:
                  LEFT (Policy):    Secondary Insurance Provider · Secondary Member ID ·
                                    Secondary Group Number · Secondary Insurance Provider Phone ·
                                    Secondary Plan Type · Secondary Funding Type
                  RIGHT (Subscriber): Secondary Subscriber Name · Secondary Subscriber Relationship ·
                                      Secondary Subscriber Employer · Secondary Subscriber DOB ·
                                      Secondary VerifyTX Info

                Migration 223 converts sec_subscriber_dob String(20) → Date for
                parity with primary. type="date" inline-edit now works on this
                card. */}
            <CollapsibleSection title="Secondary Insurance" icon={<Building2 className="w-5 h-5" />} accentColor="cyan">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
                {/* LEFT — Policy */}
                <div className="space-y-4">
                  <EditableField label="Secondary Insurance Provider" value={lead.sec_insurance_provider} fieldKey="sec_insurance_provider" onSave={handleFieldSave} />
                  <EditableField label="Secondary Member ID" value={lead.sec_member_id} fieldKey="sec_member_id" onSave={handleFieldSave} />
                  <EditableField label="Secondary Group Number" value={lead.sec_group_number} fieldKey="sec_group_number" onSave={handleFieldSave} />
                  <EditableField label="Secondary Insurance Provider Phone" value={lead.sec_provider_phone} fieldKey="sec_provider_phone" onSave={handleFieldSave} type="phone" />
                  <EditableField label="Secondary Plan Type" value={lead.sec_plan_type} fieldKey="sec_plan_type" onSave={handleFieldSave} type="select" options={planTypeOptions} placeholder="Select plan type" />
                  <EditableField label="Secondary Funding Type" value={lead.sec_funding_type} fieldKey="sec_funding_type" onSave={handleFieldSave} type="select" options={fundingTypeOptions} placeholder="Select funding type" />
                </div>
                {/* RIGHT — Subscriber */}
                <div className="space-y-4">
                  <EditableField label="Secondary Subscriber Name" value={lead.sec_subscriber_name} fieldKey="sec_subscriber_name" onSave={handleFieldSave} />
                  <EditableField label="Secondary Subscriber Relationship" value={lead.sec_subscriber_relationship} fieldKey="sec_subscriber_relationship" onSave={handleFieldSave} type="select" options={subscriberRelationshipOptions} placeholder="Select relationship" />
                  <EditableField label="Secondary Subscriber Employer" value={lead.sec_subscriber_employer} fieldKey="sec_subscriber_employer" onSave={handleFieldSave} />
                  <EditableField label="Secondary Subscriber DOB" value={lead.sec_subscriber_dob} fieldKey="sec_subscriber_dob" onSave={handleFieldSave} type="date" />
                  <EditableField label="Secondary VerifyTX Info" value={lead.sec_verify_tx_link} fieldKey="sec_verify_tx_link" onSave={handleFieldSave} type="url" />
                </div>
              </div>
            </CollapsibleSection>

            {/* Section 5c: Manager — F10 (added 2026-05-27)
                Lead-level summary of the manager-approval workflow. Backing
                columns added in migration 220. Picklists vob_approval,
                pa_approval_status, program, file_priority are seeded via the
                picklist API; resolveUserName resolves the FK user-id columns
                to display names. */}
            <CollapsibleSection title="Manager" icon={<Shield className="w-5 h-5" />} accentColor="purple">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="VOB Approval" value={lead.vob_approval} fieldKey="vob_approval" onSave={handleFieldSave} type="select" options={vobApprovalOptions} placeholder="Select VOB approval status" />
                <EditableField label="PA Approval Status" value={lead.pa_approval_status} fieldKey="pa_approval_status" onSave={handleFieldSave} type="select" options={paApprovalOptions} placeholder="Select PA approval status" />
                <UserPickerField label="VOB Approved/Denied By" value={lead.vob_approved_denied_by_user_id} fieldKey="vob_approved_denied_by_user_id" teamMembers={teamMembers} onSave={handleFieldSave} />
                <UserPickerField label="PA Reviewed By" value={lead.pa_reviewed_by_user_id} fieldKey="pa_reviewed_by_user_id" teamMembers={teamMembers} onSave={handleFieldSave} />
                <EditableField label="VOB Denial Reason" value={lead.vob_denial_reason} fieldKey="vob_denial_reason" onSave={handleFieldSave} type="textarea" />
                <EditableField label="Program" value={lead.program} fieldKey="program" onSave={handleFieldSave} type="select" options={programOptions} placeholder="Select program" />
                <EditableField label="VOB Approved" value={lead.vob_approved} fieldKey="vob_approved" onSave={handleFieldSave} type="checkbox" />
                <EditableField label="PA Approval Notes" value={lead.pa_approval_notes} fieldKey="pa_approval_notes" onSave={handleFieldSave} type="textarea" />
                <EditableField label="Minimum Amount Needed" value={lead.minimum_amount_needed} fieldKey="minimum_amount_needed" onSave={handleFieldSave} type="currency" />
                <EditableField label="File Priority" value={lead.file_priority} fieldKey="file_priority" onSave={handleFieldSave} type="select" options={filePriorityOptions} placeholder="High / Med / Low" />
                <EditableField label="Good Payer / Submit to Google" value={lead.submit_to_google} fieldKey="submit_to_google" onSave={handleFieldSave} type="checkbox" />
                <EditableField label="Loss QA" value={lead.loss_qa} fieldKey="loss_qa" onSave={handleFieldSave} type="checkbox" />
                <div className="md:col-span-2">
                  <EditableField label="VOB Approval Notes" value={lead.vob_approval_notes} fieldKey="vob_approval_notes" onSave={handleFieldSave} type="textarea" />
                </div>
                <EditableField label="Loss Review By" value={resolveUserName(lead.loss_review_by_user_id)} fieldKey="loss_review_by_user_id" onSave={handleFieldSave} disabled />
              </div>
            </CollapsibleSection>

            {/* Section 6: VOB */}
            <CollapsibleSection title="VOB" icon={<CheckCircle className="w-5 h-5" />} accentColor="green">
              <div className="space-y-6">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                  <EditableField label="Rx Bin" value={lead.rx_bin} fieldKey="rx_bin" onSave={handleFieldSave} />
                  <EditableField label="VOB Priority" value={lead.vob_priority} fieldKey="vob_priority" onSave={handleFieldSave} type="select" options={vobPriorityOptions} placeholder="Select priority" />
                  <EditableField label="Rx PCN" value={lead.rx_pcn} fieldKey="rx_pcn" onSave={handleFieldSave} />
                  <EditableField label="VOB Status" value={lead.vob_status} fieldKey="vob_status" onSave={handleFieldSave} type="select" options={vobStatusOptions} placeholder="Select status" />
                  <EditableField label="Rx Group" value={lead.rx_group} fieldKey="rx_group" onSave={handleFieldSave} />
                  <EditableField label="VOB Working" value={lead.vob_working} fieldKey="vob_working" onSave={handleFieldSave} type="checkbox" />
                  <EditableField label="VOB Pulled By" value={resolveUserName(lead.vob_pulled_by_user_id)} fieldKey="vob_pulled_by_user_id" onSave={handleFieldSave} disabled />
                  <EditableField label="VOB Complete" value={lead.vob_verified} fieldKey="vob_verified" onSave={handleFieldSave} type="checkbox" />
                  <EditableField label="VOB Pulled Date" value={lead.vob_pulled_date} fieldKey="vob_pulled_date" onSave={handleFieldSave} type="date" />
                </div>
                <FacilityCheckboxGrid title="Live VOB by Facility" facilities={vobFacilities} onToggle={handleVobToggle} />

                {/* Inline VOB record list — shows queue items associated with
                    this lead. Run VOB no longer auto-creates records; the user
                    promotes a check to a queue item via the modal. */}
                <div className="space-y-2">
                  <h4 className="text-xs text-(--ink-soft) uppercase tracking-wider font-semibold">
                    VOB Records ({vobRecords.length})
                  </h4>
                  {vobRecordsLoading ? (
                    <p className="text-xs text-(--ink-mute)">Loading…</p>
                  ) : vobRecords.length === 0 ? (
                    <p className="text-xs text-(--ink-mute)">
                      No VOB records yet. Run a VOB check and click "Add to VOB Queue" to send it to billers.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {vobRecords.map(v => {
                        const status = (v.status || '').toLowerCase()
                        const tone = status === 'approved' || status === 'approved_with_funds'
                          ? 'text-(--ok) border-(--ok-line) bg-(--ok-soft)'
                          : status === 'denied' || status === 'expired'
                          ? 'text-(--crit) border-(--crit-line) bg-(--crit-soft)'
                          : status === 'pending_approval'
                          ? 'text-(--accent) border-(--accent-line) bg-(--accent-soft)'
                          : 'text-(--warn) border-(--warn-line) bg-(--warn-soft)'
                        return (
                          <div
                            key={v.id}
                            className="flex items-center justify-between p-3 rounded-lg bg-(--surface-2) border border-(--hairline-2)/30"
                          >
                            <div className="flex items-center gap-3 min-w-0">
                              <span className={`px-2 py-0.5 rounded text-xs font-semibold uppercase tracking-wide border ${tone}`}>
                                {v.status.replace(/_/g, ' ')}
                              </span>
                              <div className="min-w-0">
                                <p className="text-sm text-(--ink) truncate">
                                  {v.insurance_provider || 'Unknown payer'}
                                  {v.member_id && <span className="text-(--ink-mute)"> · {v.member_id}</span>}
                                </p>
                                <p className="text-xs text-(--ink-mute)">
                                  {new Date(v.created_at).toLocaleDateString()}
                                  {v.facility_name && ` · ${v.facility_name}`}
                                </p>
                              </div>
                            </div>
                            <button
                              onClick={() => navigate('/vob-dashboard')}
                              className="text-xs text-(--accent) hover:underline shrink-0"
                            >
                              Open
                            </button>
                          </div>
                        )
                      })}
                    </div>
                  )}
                </div>
              </div>
            </CollapsibleSection>

            {/* Section 7: Financials */}
            <CollapsibleSection title="Financials" icon={<DollarSign className="w-5 h-5" />} accentColor="green">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="Deductible" value={lead.deductible} fieldKey="deductible" onSave={handleFieldSave} type="currency" />
                <EditableField label="Out of Pocket" value={lead.out_of_pocket_max} fieldKey="out_of_pocket_max" onSave={handleFieldSave} type="currency" />
                <EditableField label="Ded Met" value={lead.deductible_met} fieldKey="deductible_met" onSave={handleFieldSave} type="currency" />
                <EditableField label="OOP Met" value={lead.oop_met} fieldKey="oop_met" onSave={handleFieldSave} type="currency" />
                <EditableField label="Ded Remaining" value={lead.deductible_remaining} fieldKey="deductible_remaining" onSave={handleFieldSave} type="currency" />
                <EditableField label="OOP Remaining" value={lead.oop_remaining} fieldKey="oop_remaining" onSave={handleFieldSave} type="currency" />
                <EditableField label="Co-Insurance %" value={lead.coinsurance_percent} fieldKey="coinsurance_percent" onSave={handleFieldSave} type="number" />
                <EditableField label="Funds Collected" value={lead.funds_collected} fieldKey="funds_collected" onSave={handleFieldSave} type="currency" />
                <EditableField label="Co-Pay" value={lead.copay} fieldKey="copay" onSave={handleFieldSave} type="currency" />
                <EditableField label="Financial Notes" value={lead.financial_notes} fieldKey="financial_notes" onSave={handleFieldSave} type="textarea" />
              </div>
            </CollapsibleSection>

            {/* Section 7b: HFA / Finance Details */}
            <CollapsibleSection title="HFA / Finance Details" icon={<DollarSign className="w-5 h-5" />} accentColor="green">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="Total Amount Collected" value={lead.total_amount_collected} fieldKey="total_amount_collected" onSave={handleFieldSave} type="currency" />
                <EditableField label="Billing Account #" value={lead.billing_account_number} fieldKey="billing_account_number" onSave={handleFieldSave} />
                <EditableField label="Amount Collected" value={lead.amount_collected} fieldKey="amount_collected" onSave={handleFieldSave} type="currency" />
                <EditableField label="Date Processed" value={lead.date_processed} fieldKey="date_processed" onSave={handleFieldSave} type="datetime" />
                <EditableField label="Type of Payment" value={lead.type_of_payment} fieldKey="type_of_payment" onSave={handleFieldSave} type="select" options={[{ value: 'cash', label: 'Cash' }, { value: 'credit_card', label: 'Credit Card' }, { value: 'insurance', label: 'Insurance' }, { value: 'check', label: 'Check' }, { value: 'wire', label: 'Wire' }, { value: 'other', label: 'Other' }]} />
                <EditableField label="Processed By" value={resolveUserName(lead.processed_by_user_id)} fieldKey="processed_by_user_id" onSave={handleFieldSave} disabled />
                <div className="md:col-span-2">
                  <EditableField label="Financial Notes" value={lead.financial_notes} fieldKey="financial_notes" onSave={handleFieldSave} type="textarea" />
                </div>
                <EditableField label="Add. Funds Collected" value={lead.additional_funds_collected} fieldKey="additional_funds_collected" onSave={handleFieldSave} type="currency" />
                <EditableField label="Add. Funds Date" value={lead.additional_funds_date} fieldKey="additional_funds_date" onSave={handleFieldSave} type="datetime" />
                <EditableField label="Was HFA Discussed For Flight/PR" value={lead.hfa_discussed_for_travel} fieldKey="hfa_discussed_for_travel" onSave={handleFieldSave} type="checkbox" />
                <EditableField label="Add. Funds By" value={resolveUserName(lead.additional_funds_by_user_id)} fieldKey="additional_funds_by_user_id" onSave={handleFieldSave} disabled />
                <EditableField label="Ct HFA'd Travel" value={lead.cost_hfa_travel} fieldKey="cost_hfa_travel" onSave={handleFieldSave} type="currency" />
              </div>
            </CollapsibleSection>

            {/* Section 8: Travel */}
            <CollapsibleSection title="Travel" icon={<Plane className="w-5 h-5" />} accentColor="blue">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="Travel Type" value={lead.travel_type} fieldKey="travel_type" onSave={handleFieldSave} type="select" options={[{ value: 'pick_up', label: 'Pick-Up' }, { value: 'drop_off', label: 'Drop-Off' }]} />
                <EditableField label="Guest Phone" value={lead.guest_phone} fieldKey="guest_phone" onSave={handleFieldSave} />
                <EditableField label="Flight Route" value={lead.flight_route} fieldKey="flight_route" onSave={handleFieldSave} />
                <EditableField label="Description" value={lead.travel_description} fieldKey="travel_description" onSave={handleFieldSave} type="textarea" />
                <EditableField label="Flight Number(s)" value={lead.flight_number} fieldKey="flight_number" onSave={handleFieldSave} />
                <EditableField label="Travel Notes" value={lead.travel_notes} fieldKey="travel_notes" onSave={handleFieldSave} type="textarea" />
                <EditableField label="Departure Date/Time" value={lead.departure_datetime} fieldKey="departure_datetime" onSave={handleFieldSave} type="datetime" />
                <EditableField label="Arrival Date/Time" value={lead.arrival_datetime} fieldKey="arrival_datetime" onSave={handleFieldSave} type="datetime" />
                <EditableField label="Website Booked On" value={lead.website_booked_on} fieldKey="website_booked_on" onSave={handleFieldSave} />
                <EditableField label="Close Date" value={lead.travel_close_date} fieldKey="travel_close_date" onSave={handleFieldSave} type="datetime" />
                <EditableField label="Confirmation Number" value={lead.confirmation_number} fieldKey="confirmation_number" onSave={handleFieldSave} />
                <EditableField label="Ct Paid For Travel" value={lead.ct_paid_for_travel} fieldKey="ct_paid_for_travel" onSave={handleFieldSave} type="checkbox" />
                <EditableField label="Booked Date" value={lead.booked_date} fieldKey="booked_date" onSave={handleFieldSave} type="datetime" />
                <EditableField label="Travel Cost" value={lead.travel_cost} fieldKey="travel_cost" onSave={handleFieldSave} type="currency" />
                <EditableField label="Promissory Note" value={lead.promissory_note} fieldKey="promissory_note" onSave={handleFieldSave} type="textarea" />
                <EditableField label="Admit Alert" value={lead.travel_admit_alert} fieldKey="travel_admit_alert" onSave={handleFieldSave} type="checkbox" />
              </div>
            </CollapsibleSection>

            {/* Section 9: Admit Alert — rewritten per Flagler client feedback
                2026-05-28 (Issue 12). 10 fields in a column-major 5x2 grid
                matching Michelle's target screenshot:
                  LEFT:  First Name Last Initial · DOC · Projected LOC ·
                         Committed length of stay · How is Pt. remaining insured
                  RIGHT: Facility · Medical Conditions · Psych Diagnosis ·
                         Medications · Special Notes

                Removed from this section (still rendered in DetailSections.tsx /
                OpportunityDetail.tsx prescreens, columns stay in DB):
                  projected_admit_datetime, prior_treatment,
                  projected_discharge_plan, discussed_treatment_plan,
                  needs_fmla_cobra, current_legal_issues

                FacilityCheckboxGrid removed — that wrote to facility_admit_alerts
                JSONB (a separate facility-broadcast routing workflow). If that
                workflow is still used, re-home the grid in a "Facility Routing"
                section. The new "Facility" single-select writes to
                admit_alert_facility (org-scoped picklist, seeded by
                scripts/seed_flagler_picklists.py). */}
            <CollapsibleSection title="Admit Alert" icon={<AlertCircle className="w-5 h-5" />} accentColor="orange">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
                <div className="space-y-4">
                  <EditableField label="First Name Last Initial" value={lead.first_name_last_initial} fieldKey="first_name_last_initial" onSave={handleFieldSave} />
                  <EditableField label="DOC" value={lead.substance_usage} fieldKey="substance_usage" onSave={handleFieldSave} />
                  <EditableField label="Projected LOC" value={lead.projected_loc} fieldKey="projected_loc" onSave={handleFieldSave} type="select" options={PROJECTED_LOC_OPTIONS} placeholder="Select level of care" />
                  <EditableField label="Committed length of stay" value={lead.committed_length_of_stay} fieldKey="committed_length_of_stay" onSave={handleFieldSave} />
                  <EditableField label="How is Pt. remaining insured" value={lead.how_pt_remaining_insured} fieldKey="how_pt_remaining_insured" onSave={handleFieldSave} type="select" options={REMAINING_INSURED_OPTIONS} placeholder="Select continuation strategy" />
                </div>
                <div className="space-y-4">
                  <EditableField label="Facility" value={lead.admit_alert_facility} fieldKey="admit_alert_facility" onSave={handleFieldSave} type="select" options={facilityOptions} placeholder="Select facility" />
                  <EditableField label="Medical Conditions" value={lead.medical_issues} fieldKey="medical_issues" onSave={handleFieldSave} type="textarea" />
                  <EditableField label="Psych Diagnosis" value={lead.psych_issues} fieldKey="psych_issues" onSave={handleFieldSave} type="textarea" />
                  <EditableField label="Medications" value={lead.current_medications} fieldKey="current_medications" onSave={handleFieldSave} type="textarea" />
                  <EditableField label="Special Notes" value={lead.special_notes} fieldKey="special_notes" onSave={handleFieldSave} type="textarea" />
                </div>
              </div>
            </CollapsibleSection>

            {/* Section 10: Refer Out — renamed from "Business Development" per
                Flagler client feedback 2026-05-28 (Issue 13). Trimmed to the
                7 fields shown in Michelle's target screenshot. Column-major
                layout so the visual order matches her spec:
                  LEFT (4):  Insurance Type · SA/MH? · Desired LOC · Refer Out Note
                  RIGHT (3): Willing to Travel? · Transferred To · Refer out
                Removed from this section (columns persist in DB, fields remain
                editable via API): referred_to, reason_for_refer_out, facility_buckets,
                did_pt_admit — see FLAGLER_TESTING_ISSUES.md Issue 13 open-question
                block for re-homing decisions. */}
            <CollapsibleSection title="Refer Out" icon={<ArrowRightCircle className="w-5 h-5" />} accentColor="purple">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
                <div className="space-y-4">
                  <EditableField label="Insurance Type" value={lead.refer_out_insurance_type} fieldKey="refer_out_insurance_type" onSave={handleFieldSave} type="select" options={insuranceTypeOptions} placeholder="Select insurance type" />
                  <EditableField label="SA/MH?" value={lead.sa_or_mh} fieldKey="sa_or_mh" onSave={handleFieldSave} type="select" options={SA_MH_OPTIONS} placeholder="SA / MH / Both" />
                  <EditableField label="Desired LOC" value={lead.desired_loc} fieldKey="desired_loc" onSave={handleFieldSave} type="select" options={PROJECTED_LOC_OPTIONS} placeholder="Select level of care" />
                  <EditableField label="Refer Out Note" value={lead.refer_out_note} fieldKey="refer_out_note" onSave={handleFieldSave} type="textarea" />
                </div>
                <div className="space-y-4">
                  <EditableField label="Willing to Travel?" value={lead.willing_to_travel} fieldKey="willing_to_travel" onSave={handleFieldSave} type="select" options={willingToTravelOptions} placeholder="Yes / No / Unknown" />
                  <EditableField label="Transferred To" value={lead.transferred_to} fieldKey="transferred_to" onSave={handleFieldSave} />
                  <EditableField label="Refer out" value={lead.is_refer_out} fieldKey="is_refer_out" onSave={handleFieldSave} type="checkbox" />
                </div>
              </div>
            </CollapsibleSection>

            {/* Section 11: Marketing Data */}
            <CollapsibleSection title="Marketing Data" icon={<BarChart3 className="w-5 h-5" />} accentColor="cyan">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="Phone" value={lead.marketing_phone} fieldKey="marketing_phone" onSave={handleFieldSave} type="phone" />
                <EditableField label="GCLID" value={lead.gclid} fieldKey="gclid" onSave={handleFieldSave} disabled />
                <EditableField label="Conversion Time" value={lead.conversion_time} fieldKey="conversion_time" onSave={handleFieldSave} type="datetime" disabled />
                <EditableField label="GBRAID" value={lead.gbraid} fieldKey="gbraid" onSave={handleFieldSave} disabled />
                <EditableField label="utm_source" value={lead.utm_source} fieldKey="utm_source" onSave={handleFieldSave} />
                <EditableField label="WBRAID" value={lead.wbraid} fieldKey="wbraid" onSave={handleFieldSave} disabled />
                <EditableField label="utm_medium" value={lead.utm_medium} fieldKey="utm_medium" onSave={handleFieldSave} />
                <EditableField label="Missed Call" value={lead.missed_call} fieldKey="missed_call" onSave={handleFieldSave} type="checkbox" />
                <EditableField label="utm_campaign" value={lead.utm_campaign} fieldKey="utm_campaign" onSave={handleFieldSave} />
                <EditableField label="Last Missed Call" value={lead.last_missed_call_datetime} fieldKey="last_missed_call_datetime" onSave={handleFieldSave} type="datetime" />
                <EditableField label="campid" value={lead.campid} fieldKey="campid" onSave={handleFieldSave} />
                <EditableField label="Facebook Lead ID" value={lead.facebook_lead_id} fieldKey="facebook_lead_id" onSave={handleFieldSave} disabled />
                <EditableField label="adgid" value={lead.adgid} fieldKey="adgid" onSave={handleFieldSave} />
                <EditableField label="Facebook Click ID" value={lead.facebook_click_id} fieldKey="facebook_click_id" onSave={handleFieldSave} disabled />
                <EditableField label="utm_term" value={lead.utm_term} fieldKey="utm_term" onSave={handleFieldSave} />
                <EditableField label="Landing URL CTM" value={lead.landing_url_ctm} fieldKey="landing_url_ctm" onSave={handleFieldSave} type="url" />
                <EditableField label="utm_content" value={lead.utm_content} fieldKey="utm_content" onSave={handleFieldSave} />
                <EditableField label="Meta Chat URL" value={lead.meta_chat_url} fieldKey="meta_chat_url" onSave={handleFieldSave} type="url" />
              </div>
            </CollapsibleSection>

            {/* Section 12: System Information */}
            <CollapsibleSection title="System Information" icon={<Settings className="w-5 h-5" />} accentColor="blue" defaultOpen={false}>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-4">
                <EditableField label="Created By" value={resolveUserName(lead.created_by_user_id)} fieldKey="created_by_user_id" onSave={handleFieldSave} disabled />
                <EditableField label="Last Modified By" value={resolveUserName(lead.last_modified_by_user_id)} fieldKey="last_modified_by_user_id" onSave={handleFieldSave} disabled />
                <EditableField label="Created At" value={lead.created_at} fieldKey="created_at" onSave={handleFieldSave} type="datetime" disabled />
                <EditableField label="Last Modified At" value={lead.last_modified_at} fieldKey="last_modified_at" onSave={handleFieldSave} type="datetime" disabled />
                <EditableField label="Company" value={lead.company} fieldKey="company" onSave={handleFieldSave} />
                <EditableField label="Ad Campaign" value={lead.ad_campaign_name} fieldKey="ad_campaign_name" onSave={handleFieldSave} />
                <EditableField label="Prospect Record Type" value={lead.lead_record_type} fieldKey="lead_record_type" onSave={handleFieldSave} />
                <EditableField label="Ad Group" value={lead.ad_group_assignment} fieldKey="ad_group_assignment" onSave={handleFieldSave} />
                <EditableField label="Probability" value={lead.probability} fieldKey="probability" onSave={handleFieldSave} type="number" />
              </div>
            </CollapsibleSection>
          </div>
          {/* Floating Save All bar — only visible when page-edit mode is
              on. Dispatches a window event that every EditableField on
              the page listens for; each field saves itself if its
              current input differs from the stored value. After the
              event fires, we reload the lead so any computed/server-
              side fields (last_modified_at, dedup_key, etc.) refresh. */}
          {pageEditMode && (
            <div className="fixed bottom-6 right-6 z-50 flex items-center gap-3 px-4 py-3 rounded-2xl border border-(--accent-line) bg-(--surface-2) shadow-2xl">
              <span className="text-xs text-(--ink-soft)">
                {savingAll ? 'Saving every field…' : 'Page edit mode — Save All commits all open fields.'}
              </span>
              <button
                type="button"
                disabled={savingAll}
                onClick={async () => {
                  setSavingAll(true)
                  try {
                    // Each EditableField listener pushes its save Promise
                    // onto this array. We then await all of them before
                    // reloading the lead — guarantees the GET sees the
                    // post-save state regardless of how long any
                    // individual PATCH took. Per-field failures are
                    // caught inside the field's handler so Promise.all
                    // resolves rather than aborting on first reject.
                    const promises: Promise<void>[] = []
                    window.dispatchEvent(
                      new CustomEvent('editable-field:save-all', { detail: { promises } })
                    )
                    if (promises.length > 0) {
                      await Promise.all(promises)
                    }
                    await loadLeadDetails()
                  } finally {
                    setSavingAll(false)
                  }
                }}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-gradient-to-r from-green-500 to-emerald-500 hover:from-green-400 hover:to-emerald-400 text-(--ink) text-sm font-semibold shadow-lg shadow-green-500/25 disabled:opacity-50"
              >
                <Check className="w-4 h-4" />
                {savingAll ? 'Saving…' : 'Save All'}
              </button>
              <button
                type="button"
                disabled={savingAll}
                onClick={() => setPageEditMode(false)}
                className="px-3 py-2 rounded-xl text-xs text-(--ink-soft) hover:text-(--ink)"
              >
                Done
              </button>
            </div>
          )}
          </EditableFieldPageEditModeContext.Provider>
        )}

        {activeTab === 'pre-screen' && (() => {
          const RISK_COLORS: Record<string, string> = { none: 'bg-gray-500/20 text-(--ink-soft)', low: 'bg-(--ok-soft) text-(--ok)', moderate: 'bg-(--warn-soft) text-(--warn)', high: 'bg-(--accent-2-soft) text-(--accent-2)' }
          const PS_STATUS_COLORS: Record<string, string> = { draft: 'bg-gray-500/20 text-(--ink-soft)', submitted: 'bg-(--accent-soft) text-(--accent)', in_review: 'bg-(--warn-soft) text-(--warn)', cleared: 'bg-(--ok-soft) text-(--ok)', rejected: 'bg-(--accent-2-soft) text-(--accent-2)' }
          // Use the canonical org-membership role for the clinical-approver gate.
          // authApi.isAdmin() uses the legacy User.role column which is unreliable
          // for SaaS tenants (defaults to 'client'); membership.role is the
          // capability axis. Backend enforces the same check via is_admin_user
          // in clear_pre_screen — frontend just hides the button to avoid a
          // silent 403 on click.
          const _u = authApi.getUser() as { membership?: { role?: string } } | null
          const isOrgAdmin = _u?.membership?.role === 'admin' || _u?.membership?.role === 'owner'
          const resetPSForm = () => setPreScreenForm({})
          const handleCreatePS = async () => {
            if (!leadId) return
            try { const ps = await crmApi.createLeadPreScreen(Number(leadId), preScreenForm); setPreScreens([ps, ...preScreens]); setShowNewPreScreen(false); resetPSForm() } catch (e) { console.error('Pre-screen create failed:', e) }
          }
          const handleUpdatePS = async () => {
            if (!leadId || !editingPreScreen) return
            try { const ps = await crmApi.updateLeadPreScreen(Number(leadId), editingPreScreen.id, preScreenForm); setPreScreens(preScreens.map(p => p.id === ps.id ? ps : p)); setEditingPreScreen(null); resetPSForm() } catch (e) { console.error('Pre-screen update failed:', e) }
          }
          const handleSendToClinical = async () => {
            // No reviewer picker — backend notifies all admins/owners. Any admin
            // can then approve via "Mark Cleared".
            if (!leadId || !sendToClinicalId) return
            try {
              const ps = await crmApi.sendPreScreenToClinical(Number(leadId), sendToClinicalId)
              setPreScreens(preScreens.map(p => p.id === ps.id ? ps : p))
              setSendToClinicalId(null)
            } catch (e) {
              console.error('Send-to-clinical failed:', e)
            }
          }
          const handleClearPS = async (id: string) => {
            if (!leadId) return
            try { const ps = await crmApi.clearPreScreen(Number(leadId), id); setPreScreens(preScreens.map(p => p.id === ps.id ? ps : p)) } catch (e) { console.error('Clear pre-screen failed:', e) }
          }
          const openEditPS = (ps: PreScreenRecord) => {
            setEditingPreScreen(ps)
            const copy: Record<string, any> = {}
            const skip = new Set(['id','organization_id','lead_id','submitted_by_user_id','submitted_by_name','assigned_clinical_user_id','assigned_clinical_name','status','cleared_at','cleared_by_user_id','cleared_by_name','created_at','updated_at'])
            for (const [k,v] of Object.entries(ps)) { if (!skip.has(k) && v != null) copy[k] = v }
            setPreScreenForm(copy)
          }
          return (
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-medium text-(--ink-soft)">{preScreens.length} pre-screen{preScreens.length !== 1 ? 's' : ''}</h3>
              <button onClick={() => { resetPSForm(); setEditingPreScreen(null); setShowNewPreScreen(true) }}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-(--accent-2-soft) border border-(--accent-2-line) text-violet-300 text-xs font-medium hover:bg-(--accent-2-soft) transition-colors">
                <Plus className="w-3.5 h-3.5" /> New Pre-Screen
              </button>
            </div>

            {/* Create / Edit / View form */}
            {(showNewPreScreen || editingPreScreen) && (() => {
              const isReadOnly = editingPreScreen
                ? (editingPreScreen.status === 'cleared' || editingPreScreen.status === 'rejected')
                : false
              const formTitle = !editingPreScreen
                ? 'New Pre-Screen'
                : isReadOnly
                  ? `Pre-Screen Details (${editingPreScreen.status.replace('_', ' ')})`
                  : 'Edit Pre-Screen'
              return (
                <div className="rounded-xl border border-(--accent-2-line) bg-(--surface) p-5 space-y-3">
                  <p className="text-sm font-semibold text-(--ink)">{formTitle}</p>
                  {isReadOnly && (
                    <p className="text-xs text-(--ink-soft) bg-(--surface-2) px-3 py-2 rounded-md border border-(--hairline)">
                      This pre-screen is finalized. Showing the captured answers in read-only view.
                    </p>
                  )}
                  <PreScreenForm form={preScreenForm} onChange={setPreScreenForm} />
                  <div className="flex gap-2 pt-2">
                    {!isReadOnly && (
                      <button onClick={editingPreScreen ? handleUpdatePS : handleCreatePS} className="px-4 py-2 rounded-lg bg-(--accent-2-soft) border border-(--accent-2-line) text-violet-300 text-sm font-medium hover:bg-violet-500/30 transition-colors">
                        {editingPreScreen ? 'Save Changes' : 'Create Pre-Screen'}
                      </button>
                    )}
                    <button onClick={() => { setShowNewPreScreen(false); setEditingPreScreen(null); resetPSForm() }} className="px-4 py-2 rounded-lg bg-(--surface-3)/60 border border-(--hairline-2)/40 text-(--ink-soft) text-sm hover:text-(--ink) transition-colors">
                      {isReadOnly ? 'Close' : 'Cancel'}
                    </button>
                  </div>
                </div>
              )
            })()}

            {/* Submit for Clinical Review — admins are the reviewers, no picker needed. */}
            {sendToClinicalId && (
              <div className="rounded-xl border border-(--accent-2-line) bg-(--surface) p-4 space-y-3">
                <p className="text-sm font-semibold text-(--ink)">Submit for Clinical Review</p>
                <p className="text-xs text-(--ink-soft)">
                  All admins will be notified by email and in-app. Any admin can review and approve this pre-screen.
                </p>
                <div className="flex gap-2">
                  <button onClick={handleSendToClinical} className="px-4 py-2 rounded-lg bg-(--accent-2-soft) border border-(--accent-2-line) text-violet-300 text-sm font-medium hover:bg-violet-500/30 transition-colors">Submit for Clinical Review</button>
                  <button onClick={() => setSendToClinicalId(null)} className="px-4 py-2 rounded-lg bg-(--surface-3)/60 border border-(--hairline-2)/40 text-(--ink-soft) text-sm hover:text-(--ink) transition-colors">Cancel</button>
                </div>
              </div>
            )}

            {/* Pre-screen record list */}
            {preScreens.length === 0 && !showNewPreScreen && (
              <div className="text-center py-12">
                <ClipboardList className="w-10 h-10 text-(--ink-mute) mx-auto mb-3" />
                <p className="text-sm text-(--ink-mute)">No pre-screens yet</p>
                <p className="text-xs text-(--ink-mute) mt-1">Click "New Pre-Screen" to create one</p>
              </div>
            )}
            {preScreens.map(ps => (
              <div key={ps.id} className="rounded-xl border border-(--hairline-2) bg-(--surface) p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className={`text-[10px] px-2 py-0.5 rounded-full font-medium ${PS_STATUS_COLORS[ps.status] || PS_STATUS_COLORS.draft}`}>{ps.status.replace('_', ' ')}</span>
                    {ps.suicide_risk_level && ps.suicide_risk_level !== 'none' && (<span className={`text-[10px] px-2 py-0.5 rounded-full font-medium ${RISK_COLORS[ps.suicide_risk_level] || RISK_COLORS.none}`}>Risk: {ps.suicide_risk_level}</span>)}
                    {ps.pre_screen_name && <span className="text-sm text-(--ink) font-medium">{ps.pre_screen_name}</span>}
                    <span className="text-[10px] text-(--ink-mute)">{new Date(ps.created_at).toLocaleDateString()}</span>
                  </div>
                  <div className="flex items-center gap-1">
                    {/* Edit / View — always shown so cleared & rejected pre-screens
                        remain inspectable. The form's Save button is hidden when
                        the pre-screen is finalized, so this is read-only there. */}
                    <button
                      onClick={() => openEditPS(ps)}
                      className="p-1.5 text-(--ink-mute) hover:text-(--accent) transition-colors rounded-md hover:bg-(--surface-3)"
                      title={ps.status === 'cleared' || ps.status === 'rejected' ? 'View Details' : 'Edit'}
                    ><Edit className="w-4 h-4" /></button>
                    {ps.status !== 'cleared' && ps.status !== 'rejected' && (
                      <button onClick={() => setSendToClinicalId(ps.id)} className="p-1.5 text-(--ink-mute) hover:text-(--warn) transition-colors rounded-md hover:bg-(--surface-3)" title="Send to Clinical"><UserPlus className="w-4 h-4" /></button>
                    )}
                    {(ps.status === 'in_review' || ps.status === 'submitted') && isOrgAdmin && (
                      <button onClick={() => handleClearPS(ps.id)} className="p-1.5 text-(--ink-mute) hover:text-(--ok) transition-colors rounded-md hover:bg-(--surface-3)" title="Mark Cleared"><CheckCircle2 className="w-4 h-4" /></button>
                    )}
                  </div>
                </div>
                {/* Summary fields */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
                  {ps.ps_insurance_provider && <div><span className="text-(--ink-mute)">Insurance:</span> <span className="text-(--ink-soft)">{ps.ps_insurance_provider}</span></div>}
                  {ps.age && <div><span className="text-(--ink-mute)">Age:</span> <span className="text-(--ink-soft)">{ps.age}</span></div>}
                  {ps.substance_history && <div><span className="text-(--ink-mute)">Substance History:</span> <span className="text-(--ink-soft) line-clamp-1">{ps.substance_history}</span></div>}
                  {ps.suicide_risk_assessment && <div><span className="text-(--ink-mute)">Risk Assessment:</span> <span className="text-(--ink-soft) line-clamp-1">{ps.suicide_risk_assessment}</span></div>}
                  {ps.ps_approval_status && <div><span className="text-(--ink-mute)">Approval:</span> <span className="text-(--ink-soft)">{ps.ps_approval_status}</span></div>}
                  {ps.pre_screen_complete != null && <div><span className="text-(--ink-mute)">Complete:</span> <span className={ps.pre_screen_complete ? 'text-(--ok)' : 'text-(--ink-soft)'}>{ps.pre_screen_complete ? 'Yes' : 'No'}</span></div>}
                </div>
                <div className="flex flex-wrap gap-3 text-[10px] text-(--ink-mute) pt-1 border-t border-(--hairline)">
                  {ps.submitted_by_name && <span>By {ps.submitted_by_name}</span>}
                  {ps.assigned_clinical_name && <span>Assigned to {ps.assigned_clinical_name}</span>}
                  {ps.cleared_by_name && <span>Cleared by {ps.cleared_by_name}</span>}
                </div>
              </div>
            ))}
          </div>)
        })()}

        {activeTab === 'tasks' && (
          <div className="space-y-4">
            {/* Header: Add Task + Show Completed toggle */}
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-3">
                <h3 className="text-sm font-medium text-(--ink-soft)">{tasksTotal} task{tasksTotal !== 1 ? 's' : ''}</h3>
                <label className="flex items-center gap-1.5 text-xs text-(--ink-mute) cursor-pointer">
                  <input
                    type="checkbox"
                    checked={showCompletedTasks}
                    onChange={(e) => setShowCompletedTasks(e.target.checked)}
                    className="rounded border-(--hairline-2) bg-(--surface-3) text-(--accent) focus:ring-(--accent)"
                  />
                  Show completed
                </label>
              </div>
              <Button
                variant="primary"
                size="sm"
                onClick={() => setShowTaskForm(!showTaskForm)}
              >
                <Plus className="w-4 h-4 mr-1" />
                Add Task
              </Button>
            </div>

            {/* Create Task Form */}
            {showTaskForm && (
              <div className="p-4 rounded-xl border border-(--warn-line) bg-(--warn-soft)">
                <div className="space-y-3">
                  <input
                    value={newTaskText}
                    onChange={(e) => setNewTaskText(e.target.value)}
                    placeholder="What needs to be done?"
                    className="w-full bg-(--surface-2)/50 border border-(--hairline-2) rounded-lg px-3 py-2 text-sm text-(--ink) placeholder-gray-500 focus:border-(--warn) focus:outline-none"
                    onKeyDown={(e) => { if (e.key === 'Enter') handleCreateTask() }}
                    autoFocus
                  />
                  <div className="flex flex-wrap gap-3">
                    <div className="flex items-center gap-1.5">
                      <Calendar className="w-3.5 h-3.5 text-(--ink-mute)" />
                      <input
                        type="date"
                        value={newTaskDueDate}
                        onChange={(e) => setNewTaskDueDate(e.target.value)}
                        className="bg-(--surface-2)/50 border border-(--hairline-2) rounded-lg px-2 py-1 text-xs text-(--ink) focus:border-(--warn) focus:outline-none"
                      />
                    </div>
                    <select
                      value={newTaskPriority}
                      onChange={(e) => setNewTaskPriority(e.target.value as 'low' | 'medium' | 'high' | '')}
                      className="bg-(--surface-2)/50 border border-(--hairline-2) rounded-lg px-2 py-1 text-xs text-(--ink) focus:border-(--warn) focus:outline-none"
                    >
                      <option value="">No Priority</option>
                      <option value="high">High</option>
                      <option value="medium">Medium</option>
                      <option value="low">Low</option>
                    </select>
                    <select
                      value={newTaskAssignee}
                      onChange={(e) => setNewTaskAssignee(e.target.value ? Number(e.target.value) : '')}
                      className="bg-(--surface-2)/50 border border-(--hairline-2) rounded-lg px-2 py-1 text-xs text-(--ink) focus:border-(--warn) focus:outline-none"
                    >
                      <option value="">Assign to me</option>
                      {teamMembers.map((m) => (
                        <option key={m.user_id} value={m.user_id}>
                          {m.first_name ? `${m.first_name} ${m.last_name || ''}`.trim() : m.email}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="flex gap-2 justify-end">
                    <Button variant="secondary" size="sm" onClick={() => { setShowTaskForm(false); setNewTaskText('') }}>Cancel</Button>
                    <Button variant="primary" size="sm" onClick={handleCreateTask} disabled={!newTaskText.trim()}>Create Task</Button>
                  </div>
                </div>
              </div>
            )}

            {/* Task List */}
            {tasksLoading ? (
              <div className="text-center py-8 text-(--ink-mute)">Loading tasks...</div>
            ) : tasks.length === 0 ? (
              <div className="text-center py-12 text-(--ink-mute)">
                <ListTodo className="w-10 h-10 mx-auto mb-3 opacity-40" />
                <p>No tasks yet. Create one to track follow-ups.</p>
              </div>
            ) : (
              <div className="space-y-2">
                {tasks.map((task) => {
                  const isDone = task.status === 'done'
                  const priorityColor = task.priority === 'high' ? 'text-(--crit)' : task.priority === 'medium' ? 'text-(--warn)' : task.priority === 'low' ? 'text-(--accent)' : 'text-(--ink-mute)'

                  return (
                    <div
                      key={task.id}
                      className={`group flex items-start gap-3 p-3 rounded-xl border transition-all ${
                        isDone
                          ? 'border-(--hairline) bg-(--surface-3)/20 opacity-60'
                          : task.is_overdue
                            ? 'border-(--crit-line) bg-(--crit-soft)'
                            : 'border-(--hairline-2) bg-(--surface-3)/30 hover:border-(--hairline-2)/50'
                      }`}
                    >
                      {/* Check circle */}
                      <button
                        onClick={() => isDone ? handleReopenTask(task.id) : handleCompleteTask(task.id)}
                        className={`mt-0.5 flex-shrink-0 transition-colors ${
                          isDone ? 'text-(--ok) hover:text-(--ink-soft)' : 'text-(--ink-mute) hover:text-(--ok)'
                        }`}
                        title={isDone ? 'Reopen' : 'Complete'}
                      >
                        {isDone ? (
                          <CheckCircle2 className="w-5 h-5" />
                        ) : (
                          <Circle className="w-5 h-5" />
                        )}
                      </button>

                      {/* Content */}
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center gap-2">
                          <span className={`text-sm ${isDone ? 'line-through text-(--ink-mute)' : 'text-(--ink)'}`}>
                            {task.task_text}
                          </span>
                          {task.priority && (
                            <Flag className={`w-3 h-3 flex-shrink-0 ${priorityColor}`} />
                          )}
                          {task.is_overdue && !isDone && (
                            <span className="text-[10px] px-1.5 py-0.5 rounded bg-(--crit-soft) text-(--crit) font-medium">OVERDUE</span>
                          )}
                        </div>
                        <div className="flex items-center gap-3 mt-1">
                          {task.due_date && (
                            <span className={`text-xs flex items-center gap-1 ${task.is_overdue && !isDone ? 'text-(--crit)' : 'text-(--ink-mute)'}`}>
                              <Calendar className="w-3 h-3" />
                              {new Date(task.due_date + 'T00:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}
                            </span>
                          )}
                          {task.assignee_name && (
                            <span className="text-xs text-(--ink-mute) flex items-center gap-1">
                              <User className="w-3 h-3" />
                              {task.assignee_name}
                            </span>
                          )}
                          {isDone && task.completed_at && (
                            <span className="text-xs text-(--ok)/70">
                              Done {new Date(task.completed_at).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}
                            </span>
                          )}
                        </div>
                      </div>

                      {/* Delete */}
                      <button
                        onClick={() => handleDeleteTask(task.id)}
                        className="opacity-0 group-hover:opacity-100 p-1 hover:bg-gray-700 rounded text-(--ink-mute) hover:text-(--crit) transition-all"
                        title="Delete"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        )}

        {activeTab === 'messenger' && lead && (
          <InternalMessenger leadId={lead.id} leadName={lead.contact_name || lead.patient_name || undefined} onUnreadChange={setMessengerUnread} />
        )}

        {activeTab === 'activity' && (
          <div className="space-y-4">
            {/* Add Note Form */}
            <div className="p-4 rounded-xl border border-(--hairline-2) bg-(--surface-3)/50">
              <div className="flex items-center gap-2 mb-3">
                <select
                  value={noteType}
                  onChange={(e) => setNoteType(e.target.value as 'comment' | 'call_note' | 'follow_up')}
                  className="bg-gray-700 border border-(--hairline-2) rounded-lg px-3 py-1.5 text-sm text-(--ink) focus:border-(--accent) focus:outline-none"
                >
                  <option value="comment">Comment</option>
                  <option value="call_note">Call Note</option>
                  <option value="follow_up">Follow-up</option>
                </select>
                <span className="text-xs text-(--ink-mute)">{notesTotal} note{notesTotal !== 1 ? 's' : ''}</span>
              </div>
              <div className="flex gap-2">
                <textarea
                  value={newNote}
                  onChange={(e) => setNewNote(e.target.value)}
                  placeholder="Add a note..."
                  rows={2}
                  className="flex-1 bg-(--surface-2)/50 border border-(--hairline-2) rounded-lg px-3 py-2 text-sm text-(--ink) placeholder-gray-500 focus:border-(--accent) focus:outline-none resize-none"
                  onKeyDown={(e) => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) handleAddNote() }}
                />
                <Button
                  variant="primary"
                  size="sm"
                  onClick={handleAddNote}
                  disabled={!newNote.trim()}
                  className="self-end"
                >
                  <Send className="w-4 h-4" />
                </Button>
              </div>
              <p className="text-xs text-(--ink-mute) mt-1">Cmd+Enter to submit</p>
            </div>

            {/* Notes List */}
            {notesLoading ? (
              <div className="text-center py-8 text-(--ink-mute)">Loading notes...</div>
            ) : notes.length === 0 ? (
              <div className="text-center py-12 text-(--ink-mute)">
                <MessageSquare className="w-10 h-10 mx-auto mb-3 opacity-40" />
                <p>No notes yet. Add the first one above.</p>
              </div>
            ) : (
              <div className="space-y-3">
                {notes.map((note) => {
                  const noteIcon = note.note_type === 'call_note' ? PhoneCall
                    : note.note_type === 'follow_up' ? CalendarClock
                    : note.note_type === 'status_change' ? Activity
                    : note.note_type === 'system' ? Settings
                    : MessageSquare
                  const NoteIcon = noteIcon
                  const isSystem = note.note_type === 'system' || note.note_type === 'status_change'
                  const typeColor = note.note_type === 'call_note' ? 'text-(--ok) border-(--ok-line)'
                    : note.note_type === 'follow_up' ? 'text-(--warn) border-(--warn-line)'
                    : note.note_type === 'status_change' ? 'text-(--accent) border-(--accent-line)'
                    : note.note_type === 'system' ? 'text-(--ink-soft) border-(--hairline-2)/30'
                    : 'text-(--accent) border-(--accent-line)'

                  return (
                    <div key={note.id} className={`rounded-xl border ${note.is_pinned ? 'border-(--warn-line) bg-(--warn-soft)' : 'border-(--hairline-2) bg-(--surface-3)/30'} ${isSystem ? 'opacity-70' : ''}`}>
                      <div className="p-4">
                        {/* Header */}
                        <div className="flex items-center justify-between mb-2">
                          <div className="flex items-center gap-2">
                            <div className={`p-1.5 rounded-lg border ${typeColor} bg-(--surface-3)/50`}>
                              <NoteIcon className="w-3.5 h-3.5" />
                            </div>
                            <span className="text-sm font-medium text-(--ink)">{note.user_name || note.user_email || 'System'}</span>
                            <span className="text-xs text-(--ink-mute) capitalize">{note.note_type.replace('_', ' ')}</span>
                            {note.is_pinned && <Pin className="w-3 h-3 text-(--warn)" />}
                          </div>
                          <div className="flex items-center gap-1">
                            <span className="text-xs text-(--ink-mute)">
                              {new Date(note.created_at).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}
                              {' '}
                              {new Date(note.created_at).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' })}
                            </span>
                            {/* Hide pin/edit/delete on tombstoned parent notes —
                                Bundle 7.11 soft-delete keeps replies intact but
                                the parent is now read-only. */}
                            {!isSystem && note.note_type !== 'deleted' && (
                              <div className="flex items-center gap-0.5 ml-2">
                                <button onClick={() => handlePinNote(note.id, note.is_pinned)} className="p-1 hover:bg-gray-700 rounded text-(--ink-mute) hover:text-(--warn)" title={note.is_pinned ? 'Unpin' : 'Pin'}>
                                  <Pin className="w-3 h-3" />
                                </button>
                                <button onClick={() => { setReplyingTo(replyingTo === note.id ? null : note.id); setReplyContent('') }} className="p-1 hover:bg-gray-700 rounded text-(--ink-mute) hover:text-(--accent)" title="Reply">
                                  <Reply className="w-3 h-3" />
                                </button>
                                <button onClick={() => { setEditingNote(note.id); setEditContent(note.content) }} className="p-1 hover:bg-gray-700 rounded text-(--ink-mute) hover:text-(--ink)" title="Edit">
                                  <Edit3 className="w-3 h-3" />
                                </button>
                                <button onClick={() => handleDeleteNote(note.id)} className="p-1 hover:bg-gray-700 rounded text-(--ink-mute) hover:text-(--crit)" title="Delete">
                                  <Trash2 className="w-3 h-3" />
                                </button>
                              </div>
                            )}
                          </div>
                        </div>

                        {/* Content */}
                        {editingNote === note.id ? (
                          <div className="flex gap-2 mt-1">
                            <textarea value={editContent} onChange={(e) => setEditContent(e.target.value)} rows={2} className="flex-1 bg-(--surface-2)/50 border border-(--hairline-2) rounded-lg px-3 py-2 text-sm text-(--ink) focus:border-(--accent) focus:outline-none resize-none" />
                            <div className="flex flex-col gap-1">
                              <Button variant="primary" size="sm" onClick={() => handleEditNote(note.id)}>Save</Button>
                              <Button variant="secondary" size="sm" onClick={() => setEditingNote(null)}>Cancel</Button>
                            </div>
                          </div>
                        ) : note.note_type === 'deleted' ? (
                          // Tombstone — the parent was deleted but its replies
                          // remain. Italic + muted matches the Slack convention
                          // and tells the reader the thread context is gone.
                          <p className="text-sm text-(--ink-mute) italic">[deleted comment]</p>
                        ) : (
                          <p className="text-sm text-(--ink-soft) whitespace-pre-wrap">{note.content}</p>
                        )}

                        {/* Replies — Bundle 7.11 added edit/delete on each
                            reply (was previously read-only). Shares the same
                            editingNote state as the parent, so only one note
                            at a time is in edit mode across the whole thread. */}
                        {note.replies.length > 0 && (
                          <div className="mt-3 ml-6 border-l-2 border-(--hairline-2) pl-3 space-y-2">
                            {note.replies.map((reply) => (
                              <div key={reply.id} className="text-sm group/reply">
                                <div className="flex items-center justify-between mb-0.5">
                                  <div className="flex items-center gap-2">
                                    <span className="font-medium text-(--ink) text-xs">{reply.user_name || reply.user_email || 'System'}</span>
                                    <span className="text-xs text-(--ink-mute)">
                                      {new Date(reply.created_at).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}
                                      {' '}
                                      {new Date(reply.created_at).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' })}
                                    </span>
                                  </div>
                                  {/* Inline actions — opacity-0 reveals on hover
                                      to keep the reply rail visually clean. */}
                                  <div className="flex items-center gap-0.5 opacity-0 group-hover/reply:opacity-100 transition-opacity">
                                    <button onClick={() => { setEditingNote(reply.id); setEditContent(reply.content) }} className="p-1 hover:bg-gray-700 rounded text-(--ink-mute) hover:text-(--ink)" title="Edit">
                                      <Edit3 className="w-3 h-3" />
                                    </button>
                                    <button onClick={() => handleDeleteNote(reply.id)} className="p-1 hover:bg-gray-700 rounded text-(--ink-mute) hover:text-(--crit)" title="Delete">
                                      <Trash2 className="w-3 h-3" />
                                    </button>
                                  </div>
                                </div>
                                {editingNote === reply.id ? (
                                  <div className="flex gap-2 mt-1">
                                    <textarea value={editContent} onChange={(e) => setEditContent(e.target.value)} rows={2} className="flex-1 bg-(--surface-2)/50 border border-(--hairline-2) rounded-lg px-2 py-1.5 text-xs text-(--ink) focus:border-(--accent) focus:outline-none resize-none" />
                                    <div className="flex flex-col gap-1">
                                      <Button variant="primary" size="sm" onClick={() => handleEditNote(reply.id)}>Save</Button>
                                      <Button variant="secondary" size="sm" onClick={() => setEditingNote(null)}>Cancel</Button>
                                    </div>
                                  </div>
                                ) : (
                                  <p className="text-(--ink-soft) text-xs">{reply.content}</p>
                                )}
                              </div>
                            ))}
                          </div>
                        )}

                        {/* Reply form */}
                        {replyingTo === note.id && (
                          <div className="mt-3 ml-6 flex gap-2">
                            <input
                              value={replyContent}
                              onChange={(e) => setReplyContent(e.target.value)}
                              placeholder="Write a reply..."
                              className="flex-1 bg-(--surface-2)/50 border border-(--hairline-2) rounded-lg px-3 py-1.5 text-sm text-(--ink) placeholder-gray-500 focus:border-(--accent) focus:outline-none"
                              onKeyDown={(e) => { if (e.key === 'Enter') handleReply(note.id) }}
                              autoFocus
                            />
                            <Button variant="primary" size="sm" onClick={() => handleReply(note.id)} disabled={!replyContent.trim()}>
                              <Send className="w-3 h-3" />
                            </Button>
                          </div>
                        )}
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        )}
      </main>

      {/* VOB Check Modal */}
      {lead && (
        <RunVobCheckModal
          isOpen={showVobModal}
          onClose={() => setShowVobModal(false)}
          lead={lead}
          onSuccess={handleVobCheckSuccess}
        />
      )}
    </div>
  )
}

export default LeadDetailSalesforce
