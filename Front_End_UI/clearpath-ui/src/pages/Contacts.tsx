import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  AlertCircle,
  Search,
  Plus,
  Tag,
  Mail,
  Upload,
  RefreshCw,
  X,
  Phone,
  ArrowRightLeft,
  ChevronRight,
  User,
  Clock,
  Calendar,
  Building2,
  ExternalLink,
} from 'lucide-react'
import { CRMLayout, getCrmBase } from '../components/crm'
import { contactApi, crmApi } from '../services/crmApi'
import type {
  ContactListItem,
  ContactDetail,
  ContactStats,
  ContactActivityFilter,
  NurtureStage,
  CRMAccount,
  TeamMember,
  LeadNote,
} from '../services/crmApi'
import { apiFetch } from '../services/apiFetch'
import { authApi } from '../services/authApi'
import { API_URL } from '../config'
import { useDebouncedValue } from '../hooks/useDebouncedValue'
import { z } from 'zod'
import {
  phoneSchema,
  emailSchema,
  optionalZipSchema,
  firstError,
} from '../lib/validators'

// Mirrors the CreateLeadModal pattern from Bundle 3 — composes the
// shared primitive schemas. Every contact field is optional except
// last_name (which the existing submitCreate already enforced); the
// add-value here is rejecting "test@test" emails, "abc" phone numbers,
// "ASLDK" zips before they hit the server.
const contactFormSchema = z.object({
  last_name: z.string().trim().min(1, 'Last name is required'),
  email: z.union([z.literal(''), emailSchema]).optional().transform((v) => (v === '' ? undefined : v)),
  phone: z.union([z.literal(''), phoneSchema]).optional().transform((v) => (v === '' ? undefined : v)),
  mobile: z.union([z.literal(''), phoneSchema]).optional().transform((v) => (v === '' ? undefined : v)),
  mailing_zip: optionalZipSchema,
})

/* ── Stage colours ────────────────────────────────────────────── */

const STAGE_PILL: Record<NurtureStage, string> = {
  cold: 'bg-(--surface-2)0/15 text-(--ink-soft) border-(--hairline-2)',
  warm: 'bg-(--accent-soft) text-(--accent) border-(--accent-line)',
  engaged: 'bg-(--ok-soft) text-(--ok) border-(--ok-line)',
  re_engagement: 'bg-(--accent-soft) text-(--accent) border-(--accent-line)',
  do_not_contact: 'bg-(--accent-2-soft) text-(--accent-2) border-(--accent-2-line)',
}

const STAGE_LABEL: Record<NurtureStage, string> = {
  cold: 'Cold',
  warm: 'Warm',
  engaged: 'Engaged',
  re_engagement: 'Re-engagement',
  do_not_contact: 'Do Not Contact',
}

/* ── Activity filter widgets ──────────────────────────────────── */

type WidgetKey = 'total' | ContactActivityFilter

const WIDGETS: { key: WidgetKey; label: string; tooltip: string }[] = [
  { key: 'total', label: 'Total', tooltip: 'All nurture contacts in this organization' },
  { key: 'no_activity', label: 'No Activity', tooltip: 'Never had a logged activity' },
  { key: 'idle', label: 'Idle', tooltip: 'Last activity > 30 days ago' },
  { key: 'no_upcoming', label: 'No Upcoming', tooltip: 'No scheduled next activity' },
  { key: 'overdue', label: 'Overdue', tooltip: 'Next activity date is in the past' },
  { key: 'due_today', label: 'Due Today', tooltip: 'Next activity scheduled today' },
  { key: 'upcoming', label: 'Upcoming', tooltip: 'Next activity within 7 days' },
]

/* ── Date range presets ───────────────────────────────────────── */

type DateRangeKey = 'all' | 'today' | 'this_week' | 'this_month' | 'this_quarter' | 'this_year'
const DATE_RANGES: { key: DateRangeKey; label: string }[] = [
  { key: 'all', label: 'All Time' },
  { key: 'today', label: 'Today' },
  { key: 'this_week', label: 'This Week' },
  { key: 'this_month', label: 'This Month' },
  { key: 'this_quarter', label: 'This Quarter' },
  { key: 'this_year', label: 'This Year' },
]

const dateRangeBounds = (key: DateRangeKey): { from?: string; to?: string } => {
  if (key === 'all') return {}
  const now = new Date()
  const start = new Date(now)
  start.setHours(0, 0, 0, 0)
  if (key === 'today') {
    const end = new Date(start)
    end.setDate(end.getDate() + 1)
    return { from: start.toISOString(), to: end.toISOString() }
  }
  if (key === 'this_week') {
    const day = start.getDay()
    start.setDate(start.getDate() - day)
  } else if (key === 'this_month') {
    start.setDate(1)
  } else if (key === 'this_quarter') {
    const q = Math.floor(start.getMonth() / 3)
    start.setMonth(q * 3, 1)
  } else if (key === 'this_year') {
    start.setMonth(0, 1)
  }
  return { from: start.toISOString() }
}

/* ── List views ───────────────────────────────────────────────── */

type ListView = { key: string; label: string; ownerScope: 'me' | 'all' }
const DEFAULT_VIEWS: ListView[] = [
  { key: 'recently_viewed', label: 'Recently Viewed', ownerScope: 'all' },
  { key: 'my_contacts', label: 'My Contacts', ownerScope: 'me' },
  { key: 'all_contacts', label: 'All Contacts', ownerScope: 'all' },
]

/* ── Helpers ──────────────────────────────────────────────────── */

const formatDate = (v: string | null) => {
  if (!v) return '—'
  const d = new Date(v)
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

const formatDateShort = (v: string | null) => {
  if (!v) return '—'
  const d = new Date(v)
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

const relativeDate = (v: string | null) => {
  if (!v) return 'Never'
  const d = new Date(v)
  const now = new Date()
  const diffMs = now.getTime() - d.getTime()
  const diffDays = Math.floor(diffMs / (1000 * 60 * 60 * 24))
  if (diffDays === 0) return 'Today'
  if (diffDays === 1) return 'Yesterday'
  if (diffDays < 7) return `${diffDays}d ago`
  if (diffDays < 30) return `${Math.floor(diffDays / 7)}w ago`
  return formatDateShort(v)
}

const getInitials = (name: string) => {
  const parts = name.trim().split(/\s+/)
  if (parts.length === 0) return '?'
  if (parts.length === 1) return parts[0][0]?.toUpperCase() || '?'
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
}

const blankForm = () => ({
  salutation: '',
  first_name: '',
  middle_name: '',
  last_name: '',
  suffix: '',
  title: '',
  department: '',
  email: '',
  phone: '',
  mobile: '',
  fax: '',
  gclid: '',
  account_id: '',
  reports_to_contact_id: '',
  owner_user_id: '' as number | '',
  mailing_street: '',
  mailing_city: '',
  mailing_state: '',
  mailing_zip: '',
  mailing_country: '',
  nurture_stage: 'cold' as NurtureStage,
})

/* ── Contact notes helper (backend endpoint exists at /crm/contacts/{id}/notes) ── */

const fetchContactNotes = async (contactId: string): Promise<LeadNote[]> => {
  const token = authApi.getToken()
  const headers: HeadersInit = {
    'Content-Type': 'application/json',
    Authorization: token ? `Bearer ${token}` : '',
    'X-Requested-With': 'XMLHttpRequest',
  }
  try {
    const r = await apiFetch(`${API_URL}/crm/contacts/${contactId}/notes?page_size=5`, { headers })
    if (!r.ok) return []
    const data = await r.json()
    return data.notes || []
  } catch {
    return []
  }
}

/* ══════════════════════════════════════════════════════════════════
   CONTACTS PAGE — Split-pane layout
   ══════════════════════════════════════════════════════════════════ */

export const Contacts = () => {
  const navigate = useNavigate()
  const crmBase = getCrmBase()
  const currentUserId = Number(localStorage.getItem('user_id') || 0) || null

  /* ── Contact list state ─────────────────────────────────────── */
  const [contacts, setContacts] = useState<ContactListItem[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [stats, setStats] = useState<ContactStats | null>(null)
  const [activeWidget, setActiveWidget] = useState<WidgetKey>('total')
  const [search, setSearch] = useState('')
  const [stageFilter, setStageFilter] = useState<NurtureStage | ''>('')
  const [dateRange, setDateRange] = useState<DateRangeKey>('all')
  const [view, setView] = useState<ListView>(DEFAULT_VIEWS[1])
  const [selected, setSelected] = useState<Set<string>>(new Set())
  // Pagination — previously hardcoded to page 1 with no UI, which meant
  // orgs with >100 contacts could only see the first 100. The Search box
  // returned counts ("655 results") that were almost all unreachable.
  const [page, setPage] = useState(1)
  const [pageSize] = useState(100)
  const debouncedSearch = useDebouncedValue(search, 300)
  const totalPages = Math.max(1, Math.ceil(total / pageSize))

  /* ── Aux data ───────────────────────────────────────────────── */
  const [team, setTeam] = useState<TeamMember[]>([])
  const [accounts, setAccounts] = useState<CRMAccount[]>([])

  /* ── Create modal ───────────────────────────────────────────── */
  const [showCreate, setShowCreate] = useState(false)
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)
  const [form, setForm] = useState(blankForm())
  // Per-field validation errors, keyed by schema field name. Cleared on
  // submit-attempt and on keystroke of the affected field. Same pattern
  // as CreateLeadModal — see Bundle 3 for the rationale.
  const [contactFieldErrors, setContactFieldErrors] = useState<Record<string, string>>({})
  // Class helper for the create-form inputs — swaps to red border when
  // the field has a Zod error. Co-located with `inputCls` (module-level
  // const) but parameterized by field name.
  const contactInputCls = (name: string): string => (
    contactFieldErrors[name]
      ? 'w-full px-3 py-1.5 rounded-md bg-(--surface) border border-(--crit) text-sm text-(--ink) placeholder-gray-500 focus:outline-none focus:border-(--crit)'
      : 'w-full px-3 py-1.5 rounded-md bg-(--surface) border border-(--hairline-2) text-sm text-(--ink) placeholder-gray-500 focus:outline-none focus:border-(--accent)/50'
  )
  const clearContactFieldError = (name: string) => {
    if (!contactFieldErrors[name]) return
    setContactFieldErrors((prev) => {
      const next = { ...prev }
      delete next[name]
      return next
    })
  }

  /* ── Bulk-label modal ───────────────────────────────────────── */
  const [showLabel, setShowLabel] = useState(false)
  const [labelText, setLabelText] = useState('')

  /* ── Preview pane state ─────────────────────────────────────── */
  const [selectedIdx, setSelectedIdx] = useState<number>(-1)
  const [preview, setPreview] = useState<ContactDetail | null>(null)
  const [previewNotes, setPreviewNotes] = useState<LeadNote[]>([])
  const [loadingPreview, setLoadingPreview] = useState(false)
  const [editingStage, setEditingStage] = useState(false)

  /* ── Keyboard nav ───────────────────────────────────────────── */
  const listRef = useRef<HTMLDivElement>(null)
  const searchRef = useRef<HTMLInputElement>(null)

  /* ── Data loading ───────────────────────────────────────────── */

  const loadStats = async () => {
    try {
      setStats(await contactApi.getStats())
    } catch (e) {
      console.error('Failed to load contact stats:', e)
      setStats({ total: 0, no_activity: 0, idle: 0, no_upcoming: 0, overdue: 0, due_today: 0, upcoming: 0 } as ContactStats)
    }
  }

  // Monotonic request sequence. Each loadContacts() call captures the
  // current value at the top; only the response whose seq matches the
  // latest captured seq is allowed to write state. Prevents two issues
  // with the dual-effect setup:
  //   1. Filter change while on page > 1 — the load effect and the
  //      page-reset effect both fire in the same render, so a stale
  //      page-3 fetch races the corrected page-1 fetch.
  //   2. Rapid filter clicks where responses come back out of order.
  const loadSeqRef = useRef(0)

  const loadContacts = async () => {
    const seq = ++loadSeqRef.current
    setLoading(true)
    try {
      const activity_filter =
        activeWidget === 'total' ? undefined : (activeWidget as ContactActivityFilter)
      const range = dateRangeBounds(dateRange)
      const owner_user_id =
        view.ownerScope === 'me' && currentUserId ? currentUserId : undefined
      const res = await contactApi.list({
        search: debouncedSearch.trim() || undefined,
        nurture_stage: stageFilter || undefined,
        activity_filter,
        owner_user_id,
        date_from: range.from,
        date_to: range.to,
        page,
        page_size: pageSize,
        sort_by: 'last_activity_at',
        sort_order: 'desc',
      })
      // Stale-fetch guard — discard if a newer request started after us.
      if (seq !== loadSeqRef.current) return
      setContacts(res.contacts)
      setTotal(res.total)
      setSelected(new Set())
      // Reset preview if selected contact is no longer in the list
      if (preview && !res.contacts.find((c) => c.id === preview.id)) {
        setSelectedIdx(-1)
        setPreview(null)
        setPreviewNotes([])
      }
    } catch (e) {
      if (seq !== loadSeqRef.current) return
      console.error(e)
      setContacts([])
      setTotal(0)
    } finally {
      if (seq === loadSeqRef.current) setLoading(false)
    }
  }

  const loadAuxData = async () => {
    try {
      const [t, a] = await Promise.all([
        crmApi.getTeamMembers().catch(() => [] as TeamMember[]),
        contactApi.listAccounts().catch(() => [] as CRMAccount[]),
      ])
      setTeam(t)
      setAccounts(a)
    } catch {
      // ignore
    }
  }

  const loadPreview = useCallback(async (contactId: string) => {
    setLoadingPreview(true)
    setEditingStage(false)
    try {
      const [detail, notes] = await Promise.all([
        contactApi.get(contactId),
        fetchContactNotes(contactId),
      ])
      setPreview(detail)
      setPreviewNotes(notes)
    } catch (e) {
      console.error('Failed to load contact preview:', e)
      setPreview(null)
      setPreviewNotes([])
    } finally {
      setLoadingPreview(false)
    }
  }, [])

  /* ── Effects ────────────────────────────────────────────────── */

  useEffect(() => {
    loadStats()
    loadAuxData()
  }, [])

  // Reset to page 1 whenever the filter/search criteria change. Stays
  // separate from the loadContacts effect so a paginated browse (page 2,
  // 3, ...) doesn't trigger an off-by-one reset on its own first render.
  useEffect(() => {
    setPage(1)
  }, [activeWidget, stageFilter, dateRange, view, debouncedSearch])

  useEffect(() => {
    loadContacts()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeWidget, stageFilter, dateRange, view, debouncedSearch, page])

  /* ── Select a contact from the list ─────────────────────────── */

  const selectContact = useCallback(
    (idx: number) => {
      if (idx < 0 || idx >= contacts.length) return
      setSelectedIdx(idx)
      loadPreview(contacts[idx].id)
    },
    [contacts, loadPreview],
  )

  const clearSelection = useCallback(() => {
    setSelectedIdx(-1)
    setPreview(null)
    setPreviewNotes([])
    setEditingStage(false)
  }, [])

  /* ── Keyboard navigation ────────────────────────────────────── */

  const handleListKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      if (contacts.length === 0) return
      if (e.key === 'ArrowDown') {
        e.preventDefault()
        const next = selectedIdx < contacts.length - 1 ? selectedIdx + 1 : 0
        selectContact(next)
      } else if (e.key === 'ArrowUp') {
        e.preventDefault()
        const prev = selectedIdx > 0 ? selectedIdx - 1 : contacts.length - 1
        selectContact(prev)
      } else if (e.key === 'Enter' && selectedIdx >= 0) {
        e.preventDefault()
        navigate(`${crmBase}/contacts/${contacts[selectedIdx].id}`)
      } else if (e.key === 'Escape') {
        e.preventDefault()
        clearSelection()
        searchRef.current?.focus()
      }
    },
    [contacts, selectedIdx, selectContact, clearSelection, navigate, crmBase],
  )

  /* ── Scroll selected item into view ─────────────────────────── */

  useEffect(() => {
    if (selectedIdx < 0 || !listRef.current) return
    const items = listRef.current.querySelectorAll('[data-contact-row]')
    if (items[selectedIdx]) {
      items[selectedIdx].scrollIntoView({ block: 'nearest', behavior: 'smooth' })
    }
  }, [selectedIdx])

  /* ── Helpers ────────────────────────────────────────────────── */

  const widgetCount = (key: WidgetKey): number => {
    if (!stats) return 0
    return stats[key] ?? 0
  }

  const submitCreate = async (saveAndNew: boolean) => {
    setCreateError(null)
    setContactFieldErrors({})

    const parseResult = contactFormSchema.safeParse({
      last_name: form.last_name,
      email: form.email,
      phone: form.phone,
      mobile: form.mobile,
      mailing_zip: form.mailing_zip,
    })
    if (!parseResult.success) {
      const errors = firstError(parseResult)
      setContactFieldErrors(errors)
      // last_name errors map to the existing top-banner UX so users on
      // small viewports still see the validation outcome above the fold.
      if (errors.last_name) setCreateError(errors.last_name)
      return
    }

    setCreating(true)
    try {
      const created = await contactApi.create({
        salutation: form.salutation || undefined,
        first_name: form.first_name || undefined,
        middle_name: form.middle_name || undefined,
        last_name: form.last_name.trim(),
        suffix: form.suffix || undefined,
        title: form.title || undefined,
        department: form.department || undefined,
        email: form.email || undefined,
        phone: form.phone || undefined,
        mobile: form.mobile || undefined,
        fax: form.fax || undefined,
        gclid: form.gclid || undefined,
        account_id: form.account_id || undefined,
        reports_to_contact_id: form.reports_to_contact_id || undefined,
        owner_user_id: typeof form.owner_user_id === 'number' ? form.owner_user_id : undefined,
        mailing_street: form.mailing_street || undefined,
        mailing_city: form.mailing_city || undefined,
        mailing_state: form.mailing_state || undefined,
        mailing_zip: form.mailing_zip || undefined,
        mailing_country: form.mailing_country || undefined,
        nurture_stage: form.nurture_stage,
        source: 'manual',
      })
      loadStats()
      if (saveAndNew) {
        setForm(blankForm())
        return
      }
      setShowCreate(false)
      setForm(blankForm())
      navigate(`${crmBase}/contacts/${created.id}`)
    } catch (e: any) {
      setCreateError(e?.message || 'Failed to create contact')
    } finally {
      setCreating(false)
    }
  }

  const submitLabel = async () => {
    if (!labelText.trim() || selected.size === 0) return
    try {
      await contactApi.bulkAssignLabel(Array.from(selected), labelText.trim())
      setShowLabel(false)
      setLabelText('')
      loadContacts()
    } catch (e) {
      console.error(e)
    }
  }

  const toggleAll = () => {
    if (selected.size === contacts.length) setSelected(new Set())
    else setSelected(new Set(contacts.map((c) => c.id)))
  }

  const toggleOne = (id: string) => {
    const next = new Set(selected)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    setSelected(next)
  }

  const handleConvertToLead = async () => {
    if (!preview) return
    const source = prompt('Prospect source? (e.g., referral, web)')
    if (source === null) return
    try {
      const res = await contactApi.convertToLead(preview.id, source || undefined)
      alert(`Converted! Prospect ID: ${res.lead_id}`)
      loadContacts()
      loadStats()
      loadPreview(preview.id)
    } catch (e: any) {
      alert(e?.message || 'Failed to convert')
    }
  }

  const handleStageChange = async (newStage: NurtureStage) => {
    if (!preview) return
    try {
      await contactApi.update(preview.id, { nurture_stage: newStage })
      setPreview({ ...preview, nurture_stage: newStage })
      setEditingStage(false)
      // Update the contact in the list
      setContacts((prev) =>
        prev.map((c) => (c.id === preview.id ? { ...c, nurture_stage: newStage } : c)),
      )
    } catch (e: any) {
      alert(e?.message || 'Failed to update stage')
    }
  }

  /* ── Header actions ─────────────────────────────────────────── */

  const headerActions = (
    <>
      <button
        onClick={() => setShowCreate(true)}
        className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md border border-(--accent-line) bg-(--accent-soft) text-(--accent) hover:bg-(--accent-soft)"
      >
        <Plus className="w-4 h-4" /> New
      </button>
      <button
        onClick={() => navigate(`${crmBase}/contacts/import`)}
        className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md border border-(--hairline-2) text-(--ink) hover:bg-(--surface-3)"
      >
        <Upload className="w-4 h-4" /> Import
      </button>
      <button
        disabled={selected.size === 0}
        onClick={() => setShowLabel(true)}
        className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md border border-(--hairline-2) text-(--ink) hover:bg-(--surface-3) disabled:opacity-40"
      >
        <Tag className="w-4 h-4" /> Assign Label
      </button>
      <button
        disabled={selected.size === 0}
        className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md border border-(--hairline-2) text-(--ink) hover:bg-(--surface-3) disabled:opacity-40"
        onClick={async () => {
          const subject = prompt('Email subject?')
          if (!subject) return
          const body = prompt('Email body?') || ''
          const res = await contactApi.bulkSendEmail(Array.from(selected), subject, body)
          alert(`Sent ${res.sent_count} emails${res.failed_count ? ` (${res.failed_count} failed)` : ''} — ${res.skipped_no_email} skipped (no email)`)
          loadContacts()
        }}
      >
        <Mail className="w-4 h-4" /> Send Email
      </button>
    </>
  )

  /* ══════════════════════════════════════════════════════════════
     RENDER
     ══════════════════════════════════════════════════════════════ */

  return (
    <CRMLayout title="Nurture Prospects" subtitle={view.label} headerActions={headerActions}>
      <div className="max-w-[1600px] mx-auto px-4 py-4 space-y-3">
        {/* Top filter bar */}
        <div className="flex flex-wrap items-center gap-3 text-xs text-(--ink-soft)">
          <span>Created</span>
          <select
            value={dateRange}
            onChange={(e) => setDateRange(e.target.value as DateRangeKey)}
            className="px-2 py-1 rounded-md bg-(--surface-2) border border-(--hairline-2) text-xs text-(--ink)"
          >
            {DATE_RANGES.map((d) => (
              <option key={d.key} value={d.key}>
                {d.label}
              </option>
            ))}
          </select>
          <span className="ml-3">Owner</span>
          <select
            value={view.key}
            onChange={(e) => {
              const next = DEFAULT_VIEWS.find((v) => v.key === e.target.value)
              if (next) setView(next)
            }}
            className="px-2 py-1 rounded-md bg-(--surface-2) border border-(--hairline-2) text-xs text-(--ink)"
          >
            <option value="my_contacts">Me</option>
            <option value="all_contacts">Anyone</option>
          </select>
        </div>

        {/* Activity widgets row — compact single row */}
        <div className="flex gap-1.5 overflow-x-auto pb-1">
          {WIDGETS.map((w) => {
            const count = w.key === 'total' ? (stats?.total ?? total) : widgetCount(w.key)
            const active = activeWidget === w.key
            return (
              <button
                key={w.key}
                title={w.tooltip}
                onClick={() => setActiveWidget(w.key)}
                className={`flex-shrink-0 px-3 py-2 rounded-lg border text-left transition ${
                  active
                    ? 'border-(--accent)/50 bg-(--accent-soft) shadow-cyan-500/5 shadow-lg'
                    : 'border-(--hairline-2) bg-(--surface-2) hover:bg-(--surface-3)'
                }`}
              >
                <div className="text-lg font-semibold text-(--ink) leading-tight">{count}</div>
                <div className="text-[10px] uppercase tracking-wide text-(--ink-soft) whitespace-nowrap">{w.label}</div>
              </button>
            )
          })}
        </div>

        {/* Search + stage filter row */}
        <div className="flex items-center gap-2">
          <div className="relative flex-1 max-w-md">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-(--ink-mute)" />
            <input
              ref={searchRef}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') loadContacts()
                if (e.key === 'ArrowDown' && contacts.length > 0) {
                  e.preventDefault()
                  selectContact(0)
                  listRef.current?.focus()
                }
              }}
              placeholder="Search this list..."
              className="w-full pl-9 pr-3 py-2 rounded-md bg-(--surface-2) border border-(--hairline-2) text-sm focus:outline-none focus:border-(--accent)/50"
            />
          </div>
          <select
            value={stageFilter}
            onChange={(e) => setStageFilter(e.target.value as NurtureStage | '')}
            className="px-3 py-2 rounded-md bg-(--surface-2) border border-(--hairline-2) text-sm"
          >
            <option value="">All Stages</option>
            {(Object.keys(STAGE_LABEL) as NurtureStage[]).map((s) => (
              <option key={s} value={s}>
                {STAGE_LABEL[s]}
              </option>
            ))}
          </select>
          <button
            onClick={loadContacts}
            className="p-2 rounded-md border border-(--hairline-2) text-(--ink-soft) hover:bg-(--surface-3)"
            aria-label="Refresh"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>

        {/* ═══════════ Split Pane ═══════════ */}
        <div className="flex gap-3" style={{ minHeight: 'calc(100vh - 340px)' }}>
          {/* ── LEFT: Contact List (~40%) ──────────────────────── */}
          <div
            ref={listRef}
            tabIndex={0}
            onKeyDown={handleListKeyDown}
            className="w-[40%] min-w-[320px] flex-shrink-0 rounded-xl border border-(--hairline-2) bg-(--surface-2) overflow-hidden flex flex-col focus:outline-none"
          >
            {/* Select-all header + pagination. Without these controls, orgs
                with >100 contacts were stuck on page 1 — the API returned
                a total of e.g. 53,773 but only the first 100 ever rendered. */}
            <div className="flex items-center gap-2 px-3 py-2 bg-(--surface) border-b border-(--hairline) text-xs text-(--ink-soft)">
              <input
                type="checkbox"
                checked={selected.size === contacts.length && contacts.length > 0}
                onChange={toggleAll}
                className="accent-cyan-500"
              />
              <span>
                {total.toLocaleString()} contact{total === 1 ? '' : 's'}
                {totalPages > 1 && <> {'·'} Page {page} of {totalPages.toLocaleString()}</>}
              </span>
              {totalPages > 1 && (
                <div className="ml-auto flex items-center gap-1">
                  <button
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    disabled={page <= 1 || loading}
                    className="px-2 py-0.5 rounded border border-(--hairline) text-(--ink-soft) hover:bg-(--surface-3) hover:text-(--ink) disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                    title="Previous page"
                    aria-label="Previous page"
                  >
                    ‹
                  </button>
                  <button
                    onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                    disabled={page >= totalPages || loading}
                    className="px-2 py-0.5 rounded border border-(--hairline) text-(--ink-soft) hover:bg-(--surface-3) hover:text-(--ink) disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                    title="Next page"
                    aria-label="Next page"
                  >
                    ›
                  </button>
                </div>
              )}
            </div>

            {/* List body */}
            <div className="flex-1 overflow-y-auto">
              {loading ? (
                <div className="p-12 text-center text-(--ink-soft)">Loading...</div>
              ) : contacts.length === 0 ? (
                <div className="p-12 text-center">
                  <div className="text-sm text-(--ink-soft)">No contacts found</div>
                  <p className="text-xs text-(--ink-mute) mt-1">
                    Try adjusting filters or adding a new record.
                  </p>
                </div>
              ) : (
                contacts.map((c, idx) => {
                  const isActive = idx === selectedIdx
                  return (
                    <div
                      key={c.id}
                      data-contact-row
                      onClick={() => selectContact(idx)}
                      className={`relative flex items-center gap-3 px-3 py-2.5 cursor-pointer border-b border-(--hairline-2)/20 transition-colors ${
                        isActive
                          ? 'bg-(--accent-soft) border-l-[3px] border-l-cyan-400'
                          : 'hover:bg-(--surface-3) border-l-[3px] border-l-transparent'
                      }`}
                    >
                      {/* Checkbox */}
                      <input
                        type="checkbox"
                        checked={selected.has(c.id)}
                        onChange={(e) => {
                          e.stopPropagation()
                          toggleOne(c.id)
                        }}
                        onClick={(e) => e.stopPropagation()}
                        className="accent-cyan-500 flex-shrink-0"
                      />

                      {/* Avatar */}
                      <div className="w-9 h-9 rounded-full bg-(--surface-3)/80 flex items-center justify-center text-xs font-semibold text-(--accent) flex-shrink-0">
                        {getInitials(c.full_name)}
                      </div>

                      {/* Name + meta */}
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="text-sm font-medium text-(--ink) truncate">{c.full_name}</span>
                          <span
                            className={`text-[10px] px-1.5 py-0.5 rounded-full border flex-shrink-0 ${STAGE_PILL[c.nurture_stage]}`}
                          >
                            {STAGE_LABEL[c.nurture_stage]}
                          </span>
                        </div>
                        <div className="flex items-center gap-2 text-[11px] text-(--ink-mute) mt-0.5">
                          {c.account_name && (
                            <span className="truncate">{c.account_name}</span>
                          )}
                          {c.last_activity_at && (
                            <>
                              {c.account_name && <span>·</span>}
                              <span className="whitespace-nowrap">{relativeDate(c.last_activity_at)}</span>
                            </>
                          )}
                        </div>
                      </div>

                      {/* Chevron for active */}
                      {isActive && (
                        <ChevronRight className="w-4 h-4 text-(--accent) flex-shrink-0" />
                      )}
                    </div>
                  )
                })
              )}
            </div>
          </div>

          {/* ── RIGHT: Preview Panel (~60%) ────────────────────── */}
          <div className="flex-1 min-w-0 rounded-xl border border-(--hairline-2) bg-(--surface-2) overflow-hidden">
            {loadingPreview ? (
              <div className="h-full flex items-center justify-center text-(--ink-soft)">
                <RefreshCw className="w-5 h-5 animate-spin mr-2" />
                Loading...
              </div>
            ) : preview ? (
              <div className="h-full overflow-y-auto">
                {/* Header */}
                <div className="px-5 py-4 border-b border-(--hairline) bg-(--surface)">
                  <div className="flex items-start gap-4">
                    {/* Large avatar */}
                    <div className="w-14 h-14 rounded-full bg-(--surface-3)/80 flex items-center justify-center text-lg font-semibold text-(--accent) flex-shrink-0">
                      {getInitials(preview.full_name)}
                    </div>

                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-3">
                        <h2 className="text-xl font-semibold text-(--ink) truncate">{preview.full_name}</h2>
                        {/* Stage badge / editor */}
                        {editingStage ? (
                          <select
                            autoFocus
                            value={preview.nurture_stage}
                            onChange={(e) => handleStageChange(e.target.value as NurtureStage)}
                            onBlur={() => setEditingStage(false)}
                            className="text-xs px-2 py-1 rounded-full bg-(--surface) border border-(--hairline-2) text-(--ink) focus:outline-none focus:border-(--accent)/50"
                          >
                            {(Object.keys(STAGE_LABEL) as NurtureStage[]).map((s) => (
                              <option key={s} value={s}>
                                {STAGE_LABEL[s]}
                              </option>
                            ))}
                          </select>
                        ) : (
                          <button
                            onClick={() => setEditingStage(true)}
                            className={`text-xs px-2.5 py-0.5 rounded-full border cursor-pointer hover:opacity-80 ${STAGE_PILL[preview.nurture_stage]}`}
                            title="Click to edit stage"
                          >
                            {STAGE_LABEL[preview.nurture_stage]}
                          </button>
                        )}
                      </div>

                      {preview.title && (
                        <p className="text-sm text-(--ink-soft) mt-0.5">{preview.title}</p>
                      )}
                      {preview.account_name && (
                        <p className="text-xs text-(--ink-mute) mt-0.5 flex items-center gap-1">
                          <Building2 className="w-3 h-3" />
                          {preview.account_name}
                        </p>
                      )}
                    </div>

                    {/* Open full detail */}
                    <button
                      onClick={() => navigate(`${crmBase}/contacts/${preview.id}`)}
                      className="p-2 rounded-md border border-(--hairline-2) text-(--ink-soft) hover:text-(--ink) hover:bg-(--surface-3) flex-shrink-0"
                      title="Open full detail"
                    >
                      <ExternalLink className="w-4 h-4" />
                    </button>
                  </div>

                  {/* Quick action buttons */}
                  <div className="flex items-center gap-2 mt-4">
                    <button
                      onClick={() => {
                        if (preview.phone || preview.mobile) {
                          window.open(`tel:${preview.phone || preview.mobile}`)
                        } else {
                          alert('No phone number on file')
                        }
                      }}
                      className="flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-md border border-(--hairline-2) text-(--ink) hover:bg-(--surface-3) hover:text-(--ink) transition"
                    >
                      <Phone className="w-3.5 h-3.5" /> Call
                    </button>
                    <button
                      onClick={() => {
                        if (preview.email) {
                          window.open(`mailto:${preview.email}`)
                        } else {
                          alert('No email on file')
                        }
                      }}
                      className="flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-md border border-(--hairline-2) text-(--ink) hover:bg-(--surface-3) hover:text-(--ink) transition"
                    >
                      <Mail className="w-3.5 h-3.5" /> Email
                    </button>
                    <button
                      onClick={handleConvertToLead}
                      disabled={!!preview.converted_to_lead_id}
                      className="flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-md border border-(--ok-line) text-(--ok) hover:bg-(--ok-soft) disabled:opacity-40 disabled:cursor-not-allowed transition"
                    >
                      <ArrowRightLeft className="w-3.5 h-3.5" />
                      {preview.converted_to_lead_id ? 'Already Converted' : 'Convert to Prospect'}
                    </button>
                  </div>
                </div>

                {/* Details grid */}
                <div className="px-5 py-4 space-y-5">
                  {/* Contact Info */}
                  <div>
                    <h3 className="text-xs uppercase tracking-wide text-(--ink-soft) mb-2.5">Contact Information</h3>
                    <div className="grid grid-cols-2 gap-x-6 gap-y-2">
                      <DetailRow icon={<Mail className="w-3.5 h-3.5" />} label="Email" value={preview.email} />
                      <DetailRow icon={<Phone className="w-3.5 h-3.5" />} label="Phone" value={preview.phone} />
                      <DetailRow icon={<Phone className="w-3.5 h-3.5" />} label="Mobile" value={preview.mobile} />
                      <DetailRow icon={<Building2 className="w-3.5 h-3.5" />} label="Account" value={preview.account_name} />
                      <DetailRow icon={<User className="w-3.5 h-3.5" />} label="Title" value={preview.title} />
                      <DetailRow icon={<User className="w-3.5 h-3.5" />} label="Department" value={preview.department} />
                    </div>
                  </div>

                  {/* Tags */}
                  {preview.tags && preview.tags.length > 0 && (
                    <div>
                      <h3 className="text-xs uppercase tracking-wide text-(--ink-soft) mb-2">Tags</h3>
                      <div className="flex flex-wrap gap-1.5">
                        {preview.tags.map((tag) => (
                          <span
                            key={tag}
                            className="text-[11px] px-2 py-0.5 rounded-full bg-(--surface-3) border border-(--hairline-2)/40 text-(--ink-soft)"
                          >
                            {tag}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Activity summary */}
                  <div>
                    <h3 className="text-xs uppercase tracking-wide text-(--ink-soft) mb-2.5">Activity</h3>
                    <div className="grid grid-cols-3 gap-3">
                      <div className="px-3 py-2.5 rounded-lg bg-(--surface) border border-(--hairline)">
                        <div className="text-lg font-semibold text-(--ink)">{preview.activity_count}</div>
                        <div className="text-[10px] uppercase tracking-wide text-(--ink-mute)">Total Activities</div>
                      </div>
                      <div className="px-3 py-2.5 rounded-lg bg-(--surface) border border-(--hairline)">
                        <div className="flex items-center gap-1.5">
                          <Clock className="w-3.5 h-3.5 text-(--ink-mute)" />
                          <span className="text-sm text-(--ink)">{relativeDate(preview.last_activity_at)}</span>
                        </div>
                        <div className="text-[10px] uppercase tracking-wide text-(--ink-mute) mt-1">Last Activity</div>
                      </div>
                      <div className="px-3 py-2.5 rounded-lg bg-(--surface) border border-(--hairline)">
                        <div className="flex items-center gap-1.5">
                          <Calendar className="w-3.5 h-3.5 text-(--ink-mute)" />
                          <span className="text-sm text-(--ink)">{formatDateShort(preview.next_activity_at)}</span>
                        </div>
                        <div className="text-[10px] uppercase tracking-wide text-(--ink-mute) mt-1">Next Activity</div>
                      </div>
                    </div>
                  </div>

                  {/* Address */}
                  {(preview.mailing_street || preview.mailing_city || preview.mailing_state) && (
                    <div>
                      <h3 className="text-xs uppercase tracking-wide text-(--ink-soft) mb-2">Address</h3>
                      <p className="text-sm text-(--ink-soft)">
                        {[
                          preview.mailing_street,
                          [preview.mailing_city, preview.mailing_state].filter(Boolean).join(', '),
                          preview.mailing_zip,
                          preview.mailing_country,
                        ]
                          .filter(Boolean)
                          .join(', ')}
                      </p>
                    </div>
                  )}

                  {/* Mini Activity Timeline (last 5 notes) */}
                  <div>
                    <h3 className="text-xs uppercase tracking-wide text-(--ink-soft) mb-2.5">Recent Notes</h3>
                    {previewNotes.length === 0 ? (
                      <p className="text-xs text-(--ink-mute) italic">No notes yet.</p>
                    ) : (
                      <div className="space-y-0">
                        {previewNotes.map((note, i) => (
                          <div key={note.id} className="flex gap-3 relative">
                            {/* Timeline connector */}
                            <div className="flex flex-col items-center">
                              <div className="w-2 h-2 rounded-full bg-(--accent)/60 mt-1.5 flex-shrink-0" />
                              {i < previewNotes.length - 1 && (
                                <div className="w-px flex-1 bg-(--surface-3)" />
                              )}
                            </div>
                            {/* Note content */}
                            <div className="pb-3 flex-1 min-w-0">
                              <div className="flex items-center gap-2 text-[11px] text-(--ink-mute)">
                                <span className="font-medium text-(--ink-soft)">
                                  {note.user_name || note.user_email || 'System'}
                                </span>
                                <span>·</span>
                                <span>{relativeDate(note.created_at)}</span>
                                {note.note_type && note.note_type !== 'general' && (
                                  <>
                                    <span>·</span>
                                    <span className="text-(--accent)/70">{note.note_type}</span>
                                  </>
                                )}
                              </div>
                              <p className="text-xs text-(--ink-soft) mt-0.5 line-clamp-2">
                                {note.content}
                              </p>
                            </div>
                          </div>
                        ))}
                        {preview.activity_count > 5 && (
                          <button
                            onClick={() => navigate(`${crmBase}/contacts/${preview.id}`)}
                            className="text-xs text-(--accent) hover:text-(--accent) flex items-center gap-1 ml-5"
                          >
                            View all activity <ChevronRight className="w-3 h-3" />
                          </button>
                        )}
                      </div>
                    )}
                  </div>

                  {/* Description */}
                  {preview.description && (
                    <div>
                      <h3 className="text-xs uppercase tracking-wide text-(--ink-soft) mb-2">Description</h3>
                      <p className="text-sm text-(--ink-soft) whitespace-pre-wrap">{preview.description}</p>
                    </div>
                  )}

                  {/* Metadata row */}
                  <div className="flex items-center gap-4 text-[11px] text-(--ink-mute) pt-2 border-t border-(--hairline)">
                    <span>Created {formatDate(preview.created_at)}</span>
                    {preview.updated_at && <span>Updated {formatDate(preview.updated_at)}</span>}
                    {preview.source && <span>Source: {preview.source}</span>}
                    {preview.converted_to_lead_id && (
                      <span className="text-(--ok)">
                        Converted to Prospect #{preview.converted_to_lead_id}
                      </span>
                    )}
                  </div>
                </div>
              </div>
            ) : (
              /* Empty selection state */
              <div className="h-full flex flex-col items-center justify-center text-(--ink-mute)">
                <div className="w-16 h-16 rounded-full bg-(--surface-3) flex items-center justify-center mb-4">
                  <User className="w-8 h-8 text-(--ink-mute)" />
                </div>
                <p className="text-sm text-(--ink-soft)">Select a contact to view details</p>
                <p className="text-xs text-(--ink-mute) mt-1">
                  Use arrow keys to navigate, Enter to open full detail
                </p>
              </div>
            )}
          </div>
        </div>

        {/* Footer stats */}
        <div className="text-xs text-(--ink-mute)">
          {total} item{total === 1 ? '' : 's'} · Filtered by{' '}
          {WIDGETS.find((w) => w.key === activeWidget)?.label}
          {stageFilter ? ` · ${STAGE_LABEL[stageFilter]}` : ''}
          {dateRange !== 'all' ? ` · ${DATE_RANGES.find((d) => d.key === dateRange)?.label}` : ''}
          {view.ownerScope === 'me' ? ' · Owner: Me' : ''}
        </div>
      </div>

      {/* ═══════════ Create Modal ═══════════ */}
      {showCreate && (
        <div className="fixed inset-0 z-30 bg-black/60 flex items-center justify-center p-4">
          <div className="w-full max-w-3xl max-h-[92vh] flex flex-col rounded-xl bg-(--surface-2) border border-(--hairline-2) shadow-2xl">
            <div className="px-5 py-3 border-b border-(--hairline-2) flex items-center justify-between shrink-0">
              <div>
                <h2 className="text-lg font-semibold">New Contact</h2>
                <p className="text-xs text-(--ink-soft)">* = Required</p>
              </div>
              <button
                onClick={() => setShowCreate(false)}
                className="text-(--ink-soft) hover:text-(--ink)"
                aria-label="Close"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="px-5 py-4 overflow-y-auto space-y-5">
              {/* Contact Information */}
              <FieldGroup title="Contact Information">
                <Field label="Salutation">
                  <select
                    className={inputCls}
                    value={form.salutation}
                    onChange={(e) => setForm({ ...form, salutation: e.target.value })}
                  >
                    <option value="">--None--</option>
                    <option>Mr.</option>
                    <option>Mrs.</option>
                    <option>Ms.</option>
                    <option>Dr.</option>
                  </select>
                </Field>
                <Field label="Contact Owner">
                  <select
                    className={inputCls}
                    value={form.owner_user_id === '' ? '' : String(form.owner_user_id)}
                    onChange={(e) =>
                      setForm({ ...form, owner_user_id: e.target.value ? Number(e.target.value) : '' })
                    }
                  >
                    <option value="">--Me (default)--</option>
                    {team.map((u) => (
                      <option key={u.user_id} value={u.user_id}>
                        {[u.first_name, u.last_name].filter(Boolean).join(' ') || u.email}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="First Name">
                  <input
                    className={inputCls}
                    value={form.first_name}
                    onChange={(e) => setForm({ ...form, first_name: e.target.value })}
                  />
                </Field>
                <Field label="Middle Name">
                  <input
                    className={inputCls}
                    value={form.middle_name}
                    onChange={(e) => setForm({ ...form, middle_name: e.target.value })}
                  />
                </Field>
                <Field label="Last Name" required error={contactFieldErrors.last_name}>
                  <input
                    className={contactInputCls('last_name')}
                    value={form.last_name}
                    onChange={(e) => { setForm({ ...form, last_name: e.target.value }); clearContactFieldError('last_name') }}
                  />
                </Field>
                <Field label="Suffix">
                  <input
                    className={inputCls}
                    value={form.suffix}
                    onChange={(e) => setForm({ ...form, suffix: e.target.value })}
                  />
                </Field>
                <Field label="Account Name">
                  <AccountPicker
                    accounts={accounts}
                    value={form.account_id}
                    onChange={(id) => setForm({ ...form, account_id: id })}
                    onCreated={(acc) => {
                      setAccounts((a) => [...a, acc])
                      setForm({ ...form, account_id: acc.id })
                    }}
                  />
                </Field>
                <Field label="Reports To">
                  <ContactPicker
                    value={form.reports_to_contact_id}
                    onChange={(id) => setForm({ ...form, reports_to_contact_id: id })}
                  />
                </Field>
                <Field label="Title">
                  <input
                    className={inputCls}
                    value={form.title}
                    onChange={(e) => setForm({ ...form, title: e.target.value })}
                  />
                </Field>
                <Field label="Department">
                  <input
                    className={inputCls}
                    value={form.department}
                    onChange={(e) => setForm({ ...form, department: e.target.value })}
                  />
                </Field>
                <Field label="Email" error={contactFieldErrors.email}>
                  <input
                    className={contactInputCls('email')}
                    value={form.email}
                    onChange={(e) => { setForm({ ...form, email: e.target.value }); clearContactFieldError('email') }}
                  />
                </Field>
                <Field label="Fax">
                  <input
                    className={inputCls}
                    value={form.fax}
                    onChange={(e) => setForm({ ...form, fax: e.target.value })}
                  />
                </Field>
                <Field label="Phone" error={contactFieldErrors.phone}>
                  <input
                    className={contactInputCls('phone')}
                    value={form.phone}
                    onChange={(e) => { setForm({ ...form, phone: e.target.value }); clearContactFieldError('phone') }}
                  />
                </Field>
                <Field label="Mobile" error={contactFieldErrors.mobile}>
                  <input
                    className={contactInputCls('mobile')}
                    value={form.mobile}
                    onChange={(e) => { setForm({ ...form, mobile: e.target.value }); clearContactFieldError('mobile') }}
                  />
                </Field>
                <Field label="GCLID">
                  <input
                    className={inputCls}
                    value={form.gclid}
                    onChange={(e) => setForm({ ...form, gclid: e.target.value })}
                  />
                </Field>
                <Field label="Nurture Stage">
                  <select
                    className={inputCls}
                    value={form.nurture_stage}
                    onChange={(e) =>
                      setForm({ ...form, nurture_stage: e.target.value as NurtureStage })
                    }
                  >
                    {(Object.keys(STAGE_LABEL) as NurtureStage[]).map((s) => (
                      <option key={s} value={s}>
                        {STAGE_LABEL[s]}
                      </option>
                    ))}
                  </select>
                </Field>
              </FieldGroup>

              {/* Address Information */}
              <FieldGroup title="Address Information">
                <Field label="Street" colSpan={2}>
                  <input
                    className={inputCls}
                    value={form.mailing_street}
                    onChange={(e) => setForm({ ...form, mailing_street: e.target.value })}
                  />
                </Field>
                <Field label="City">
                  <input
                    className={inputCls}
                    value={form.mailing_city}
                    onChange={(e) => setForm({ ...form, mailing_city: e.target.value })}
                  />
                </Field>
                <Field label="State">
                  <input
                    className={inputCls}
                    value={form.mailing_state}
                    onChange={(e) => setForm({ ...form, mailing_state: e.target.value })}
                  />
                </Field>
                <Field label="Zip" error={contactFieldErrors.mailing_zip}>
                  <input
                    className={contactInputCls('mailing_zip')}
                    value={form.mailing_zip}
                    onChange={(e) => { setForm({ ...form, mailing_zip: e.target.value }); clearContactFieldError('mailing_zip') }}
                  />
                </Field>
                <Field label="Country">
                  <input
                    className={inputCls}
                    value={form.mailing_country}
                    onChange={(e) => setForm({ ...form, mailing_country: e.target.value })}
                  />
                </Field>
              </FieldGroup>
            </div>
            {createError && <div className="px-5 pb-2 text-sm text-(--accent-2)">{createError}</div>}
            <div className="px-5 py-3 border-t border-(--hairline-2) flex justify-end gap-2 shrink-0">
              <button
                onClick={() => setShowCreate(false)}
                className="px-4 py-1.5 text-sm rounded-md border border-(--hairline-2) text-(--ink) hover:bg-(--surface-3)"
              >
                Cancel
              </button>
              <button
                disabled={creating}
                onClick={() => submitCreate(true)}
                className="px-4 py-1.5 text-sm rounded-md border border-(--accent-line) text-(--accent) hover:bg-(--accent-soft) disabled:opacity-50"
              >
                {creating ? '...' : 'Save & New'}
              </button>
              <button
                disabled={creating}
                onClick={() => submitCreate(false)}
                className="px-4 py-1.5 text-sm rounded-md bg-(--accent-soft) border border-(--accent)/50 text-(--accent) hover:bg-(--accent-soft) disabled:opacity-50"
              >
                {creating ? 'Saving...' : 'Save'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ═══════════ Bulk-label Modal ═══════════ */}
      {showLabel && (
        <div className="fixed inset-0 z-30 bg-black/60 flex items-center justify-center p-4">
          <div className="w-full max-w-sm rounded-xl bg-(--surface-2) border border-(--hairline-2) shadow-2xl p-5">
            <h2 className="text-base font-semibold mb-2">Assign Label</h2>
            <p className="text-xs text-(--ink-soft) mb-3">
              Tag {selected.size} contact{selected.size === 1 ? '' : 's'} with a label.
            </p>
            <input
              autoFocus
              className={inputCls}
              placeholder="e.g., Q2 Outreach"
              value={labelText}
              onChange={(e) => setLabelText(e.target.value)}
            />
            <div className="flex justify-end gap-2 mt-4">
              <button
                onClick={() => setShowLabel(false)}
                className="px-3 py-1.5 text-sm rounded-md border border-(--hairline-2) text-(--ink) hover:bg-(--surface-3)"
              >
                Cancel
              </button>
              <button
                onClick={submitLabel}
                disabled={!labelText.trim()}
                className="px-3 py-1.5 text-sm rounded-md bg-(--accent-soft) border border-(--accent)/50 text-(--accent) hover:bg-(--accent-soft) disabled:opacity-50"
              >
                Apply
              </button>
            </div>
          </div>
        </div>
      )}
    </CRMLayout>
  )
}

/* ══════════════════════════════════════════════════════════════════
   SHARED SUB-COMPONENTS
   ══════════════════════════════════════════════════════════════════ */

const inputCls =
  'w-full px-3 py-1.5 rounded-md bg-(--surface) border border-(--hairline-2) text-sm text-(--ink) placeholder-gray-500 focus:outline-none focus:border-(--accent)/50'

/* ── Detail row for preview panel ─────────────────────────────── */

const DetailRow = ({
  icon,
  label,
  value,
}: {
  icon: React.ReactNode
  label: string
  value: string | null | undefined
}) => (
  <div className="flex items-start gap-2 py-1">
    <span className="text-(--ink-mute) mt-0.5 flex-shrink-0">{icon}</span>
    <div className="min-w-0">
      <div className="text-[10px] uppercase tracking-wide text-(--ink-mute)">{label}</div>
      <div className="text-sm text-(--ink-soft) truncate">{value || '—'}</div>
    </div>
  </div>
)

/* ── Form field + group ───────────────────────────────────────── */

const Field = ({
  label,
  required,
  colSpan,
  children,
  error,
}: {
  label: string
  required?: boolean
  colSpan?: 1 | 2
  children: React.ReactNode
  /** Inline error message rendered below the input. Used by Contacts
   *  create form (Bundle 5 Zod validation rollout). */
  error?: string
}) => (
  <label className={`block text-xs ${colSpan === 2 ? 'md:col-span-2' : ''}`}>
    <span className={required ? 'text-(--accent)' : 'text-(--ink-soft)'}>
      {required ? '* ' : ''}
      {label}
    </span>
    <div className="mt-1">{children}</div>
    {error && (
      <div role="alert" className="mt-1 flex items-center gap-1 text-[11px] text-(--crit)">
        <AlertCircle className="w-3 h-3 flex-shrink-0" />
        <span>{error}</span>
      </div>
    )}
  </label>
)

const FieldGroup = ({ title, children }: { title: string; children: React.ReactNode }) => (
  <div>
    <div className="text-xs uppercase tracking-wide text-(--ink-soft) border-b border-(--hairline-2) pb-2 mb-3">
      {title}
    </div>
    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">{children}</div>
  </div>
)

/* ── Account picker ───────────────────────────────────────────── */

const AccountPicker = ({
  accounts,
  value,
  onChange,
  onCreated,
}: {
  accounts: CRMAccount[]
  value: string
  onChange: (id: string) => void
  onCreated: (a: CRMAccount) => void
}) => {
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [creating, setCreating] = useState(false)
  const ref = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    const onClick = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', onClick)
    return () => document.removeEventListener('mousedown', onClick)
  }, [])

  const selected = accounts.find((a) => a.id === value)
  const matches = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return accounts.slice(0, 25)
    return accounts.filter((a) => a.name.toLowerCase().includes(q)).slice(0, 25)
  }, [accounts, query])

  const exactMatch = accounts.some((a) => a.name.toLowerCase() === query.trim().toLowerCase())

  const createNew = async () => {
    if (!query.trim()) return
    setCreating(true)
    try {
      const acc = await contactApi.createAccount({ name: query.trim() })
      onCreated(acc)
      setQuery('')
      setOpen(false)
    } finally {
      setCreating(false)
    }
  }

  return (
    <div className="relative" ref={ref}>
      <input
        className={inputCls}
        placeholder={selected ? selected.name : 'Search Accounts...'}
        value={query}
        onFocus={() => setOpen(true)}
        onChange={(e) => {
          setQuery(e.target.value)
          setOpen(true)
        }}
      />
      {selected && !query && (
        <button
          type="button"
          onClick={() => onChange('')}
          className="absolute right-2 top-1/2 -translate-y-1/2 text-(--ink-mute) hover:text-(--ink)"
          aria-label="Clear"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      )}
      {open && (
        <div className="absolute z-[100] mt-1 w-full max-h-56 overflow-auto rounded-md bg-(--surface) border border-(--hairline-2) shadow-xl">
          {matches.length === 0 ? (
            <div className="px-3 py-2 text-xs text-(--ink-mute)">No matches.</div>
          ) : (
            matches.map((a) => (
              <button
                key={a.id}
                type="button"
                onClick={() => {
                  onChange(a.id)
                  setQuery('')
                  setOpen(false)
                }}
                className="w-full text-left px-3 py-1.5 text-xs text-(--ink) hover:bg-(--surface-3)"
              >
                {a.name}
                {a.contact_count > 0 && (
                  <span className="text-(--ink-mute) ml-2">· {a.contact_count}</span>
                )}
              </button>
            ))
          )}
          {query.trim() && !exactMatch && (
            <button
              type="button"
              disabled={creating}
              onClick={createNew}
              className="w-full text-left px-3 py-2 text-xs text-(--accent) border-t border-(--hairline-2) hover:bg-(--surface-3)"
            >
              + Create "{query.trim()}"
            </button>
          )}
        </div>
      )}
    </div>
  )
}

/* ── Contact picker (Reports To) ──────────────────────────────── */

const ContactPicker = ({
  value,
  onChange,
}: {
  value: string
  onChange: (id: string) => void
}) => {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<ContactListItem[]>([])
  const [open, setOpen] = useState(false)
  const [selected, setSelected] = useState<ContactListItem | null>(null)
  const ref = useRef<HTMLDivElement | null>(null)
  const debounceRef = useRef<number | null>(null)

  useEffect(() => {
    const onClick = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', onClick)
    return () => document.removeEventListener('mousedown', onClick)
  }, [])

  useEffect(() => {
    if (value && !selected) {
      contactApi.get(value).then((c) =>
        setSelected({
          id: c.id,
          full_name: c.full_name,
          email: c.email,
          phone: c.phone,
          mobile: c.mobile,
          title: c.title,
          account_id: c.account_id,
          account_name: c.account_name,
          nurture_stage: c.nurture_stage,
          source: c.source,
          tags: c.tags,
          last_activity_at: c.last_activity_at,
          next_activity_at: c.next_activity_at,
          activity_count: c.activity_count,
          owner_user_id: c.owner_user_id,
          converted_to_lead_id: c.converted_to_lead_id,
          created_at: c.created_at,
        }),
      )
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value])

  useEffect(() => {
    if (debounceRef.current) window.clearTimeout(debounceRef.current)
    debounceRef.current = window.setTimeout(async () => {
      if (!query.trim()) {
        setResults([])
        return
      }
      const r = await contactApi.list({ search: query, page_size: 15 })
      setResults(r.contacts)
    }, 200)
  }, [query])

  return (
    <div className="relative" ref={ref}>
      <input
        className={inputCls}
        placeholder={selected ? selected.full_name : 'Search Contacts...'}
        value={query}
        onFocus={() => setOpen(true)}
        onChange={(e) => {
          setQuery(e.target.value)
          setOpen(true)
        }}
      />
      {selected && !query && (
        <button
          type="button"
          onClick={() => {
            setSelected(null)
            onChange('')
          }}
          className="absolute right-2 top-1/2 -translate-y-1/2 text-(--ink-mute) hover:text-(--ink)"
          aria-label="Clear"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      )}
      {open && query && (
        <div className="absolute z-[100] mt-1 w-full max-h-56 overflow-auto rounded-md bg-(--surface) border border-(--hairline-2) shadow-xl">
          {results.length === 0 ? (
            <div className="px-3 py-2 text-xs text-(--ink-mute)">No matches.</div>
          ) : (
            results.map((c) => (
              <button
                key={c.id}
                type="button"
                onClick={() => {
                  setSelected(c)
                  onChange(c.id)
                  setQuery('')
                  setOpen(false)
                }}
                className="w-full text-left px-3 py-1.5 text-xs text-(--ink) hover:bg-(--surface-3)"
              >
                <div className="text-(--ink)">{c.full_name}</div>
                <div className="text-(--ink-mute)">{c.title || c.email || c.account_name || ''}</div>
              </button>
            ))
          )}
        </div>
      )}
    </div>
  )
}

export default Contacts
