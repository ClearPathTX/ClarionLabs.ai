import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Search,
  Plus,
  Tag,
  Mail,
  Upload,
  RefreshCw,
  X,
} from 'lucide-react'
import { CRMLayout, getCrmBase } from '../components/crm'
import { contactApi, crmApi } from '../services/crmApi'
import type {
  ContactListItem,
  ContactStats,
  ContactActivityFilter,
  NurtureStage,
  CRMAccount,
  TeamMember,
} from '../services/crmApi'

const STAGE_PILL: Record<NurtureStage, string> = {
  cold: 'bg-slate-500/15 text-slate-300 border-slate-500/30',
  warm: 'bg-cyan-500/20 text-cyan-300 border-cyan-500/40',
  engaged: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  re_engagement: 'bg-cyan-500/20 text-cyan-300 border-cyan-500/30',
  do_not_contact: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
}

const STAGE_LABEL: Record<NurtureStage, string> = {
  cold: 'Cold',
  warm: 'Warm',
  engaged: 'Engaged',
  re_engagement: 'Re-engagement',
  do_not_contact: 'Do Not Contact',
}

type WidgetKey = 'total' | ContactActivityFilter

const WIDGETS: { key: WidgetKey; label: string; tooltip: string }[] = [
  { key: 'total', label: 'Total Contacts', tooltip: 'All nurture contacts in this organization' },
  { key: 'no_activity', label: 'No Activity', tooltip: 'Never had a logged activity' },
  { key: 'idle', label: 'Idle', tooltip: 'Last activity > 30 days ago' },
  { key: 'no_upcoming', label: 'No Upcoming', tooltip: 'No scheduled next activity' },
  { key: 'overdue', label: 'Overdue', tooltip: 'Next activity date is in the past' },
  { key: 'due_today', label: 'Due Today', tooltip: 'Next activity scheduled today' },
  { key: 'upcoming', label: 'Upcoming', tooltip: 'Next activity within 7 days' },
]

// Salesforce-style "Created" date range presets.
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
    start.setDate(start.getDate() - day) // Sunday start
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

// Saved list views — for now static; can be persisted later.
type ListView = { key: string; label: string; ownerScope: 'me' | 'all' }
const DEFAULT_VIEWS: ListView[] = [
  { key: 'recently_viewed', label: 'Recently Viewed', ownerScope: 'all' },
  { key: 'my_contacts', label: 'My Contacts', ownerScope: 'me' },
  { key: 'all_contacts', label: 'All Contacts', ownerScope: 'all' },
]

const formatDate = (v: string | null) => {
  if (!v) return '—'
  const d = new Date(v)
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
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

export const Contacts = () => {
  const navigate = useNavigate()
  const crmBase = getCrmBase()
  const currentUserId = Number(localStorage.getItem('user_id') || 0) || null

  const [contacts, setContacts] = useState<ContactListItem[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [stats, setStats] = useState<ContactStats | null>(null)
  const [activeWidget, setActiveWidget] = useState<WidgetKey>('total')
  const [search, setSearch] = useState('')
  const [stageFilter, setStageFilter] = useState<NurtureStage | ''>('')
  const [dateRange, setDateRange] = useState<DateRangeKey>('all')
  const [view, setView] = useState<ListView>(DEFAULT_VIEWS[1]) // My Contacts by default
  const [selected, setSelected] = useState<Set<string>>(new Set())

  const [team, setTeam] = useState<TeamMember[]>([])
  const [accounts, setAccounts] = useState<CRMAccount[]>([])

  const [showCreate, setShowCreate] = useState(false)
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)
  const [form, setForm] = useState(blankForm())

  const [showLabel, setShowLabel] = useState(false)
  const [labelText, setLabelText] = useState('')

  const loadStats = async () => {
    try {
      setStats(await contactApi.getStats())
    } catch (e) {
      // ignore
    }
  }

  const loadContacts = async () => {
    setLoading(true)
    try {
      const activity_filter =
        activeWidget === 'total' ? undefined : (activeWidget as ContactActivityFilter)
      const range = dateRangeBounds(dateRange)
      const owner_user_id =
        view.ownerScope === 'me' && currentUserId ? currentUserId : undefined
      const res = await contactApi.list({
        search: search || undefined,
        nurture_stage: stageFilter || undefined,
        activity_filter,
        owner_user_id,
        date_from: range.from,
        date_to: range.to,
        page: 1,
        page_size: 100,
        sort_by: 'last_activity_at',
        sort_order: 'desc',
      })
      setContacts(res.contacts)
      setTotal(res.total)
      setSelected(new Set())
    } catch (e) {
      console.error(e)
      setContacts([])
      setTotal(0)
    } finally {
      setLoading(false)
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

  useEffect(() => {
    loadStats()
    loadAuxData()
  }, [])

  useEffect(() => {
    loadContacts()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeWidget, stageFilter, dateRange, view])

  const widgetCount = (key: WidgetKey): number => {
    if (!stats) return 0
    return stats[key] ?? 0
  }

  const submitCreate = async (saveAndNew: boolean) => {
    setCreateError(null)
    if (!form.last_name.trim()) {
      setCreateError('Last name is required')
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

  const headerActions = (
    <>
      <button
        onClick={() => setShowCreate(true)}
        className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md border border-cyan-500/40 bg-cyan-500/10 text-cyan-200 hover:bg-cyan-500/20"
      >
        <Plus className="w-4 h-4" /> New
      </button>
      <button
        onClick={() => navigate(`${crmBase}/contacts/import`)}
        className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md border border-navy-700/50 text-gray-200 hover:bg-navy-700/50"
      >
        <Upload className="w-4 h-4" /> Import
      </button>
      <button
        disabled={selected.size === 0}
        onClick={() => setShowLabel(true)}
        className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md border border-navy-700/50 text-gray-200 hover:bg-navy-700/50 disabled:opacity-40"
      >
        <Tag className="w-4 h-4" /> Assign Label
      </button>
      <button
        disabled={selected.size === 0}
        className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md border border-navy-700/50 text-gray-200 hover:bg-navy-700/50 disabled:opacity-40"
        onClick={async () => {
          const subject = prompt('Email subject?')
          if (!subject) return
          const body = prompt('Email body?') || ''
          const res = await contactApi.bulkSendEmail(Array.from(selected), subject, body)
          alert(`Queued ${res.queued_count} (skipped ${res.skipped_no_email} with no email)`)
          loadContacts()
        }}
      >
        <Mail className="w-4 h-4" /> Send Email
      </button>
    </>
  )

  return (
    <CRMLayout title="Nurture Prospects" subtitle={view.label} headerActions={headerActions}>
      <div className="max-w-7xl mx-auto px-6 py-6 space-y-5">
        {/* Top filter bar — Created + Owner */}
        <div className="flex flex-wrap items-center gap-3 text-xs text-gray-400">
          <span>Created</span>
          <select
            value={dateRange}
            onChange={(e) => setDateRange(e.target.value as DateRangeKey)}
            className="px-2 py-1 rounded-md bg-navy-800/60 border border-navy-700/50 text-xs text-gray-200"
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
            className="px-2 py-1 rounded-md bg-navy-800/60 border border-navy-700/50 text-xs text-gray-200"
          >
            <option value="my_contacts">Me</option>
            <option value="all_contacts">Anyone</option>
          </select>
        </div>

        {/* Activity widgets row */}
        <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-7 gap-2">
          {WIDGETS.map((w) => {
            const count = w.key === 'total' ? (stats?.total ?? total) : widgetCount(w.key)
            const active = activeWidget === w.key
            return (
              <button
                key={w.key}
                title={w.tooltip}
                onClick={() => setActiveWidget(w.key)}
                className={`px-3 py-3 rounded-xl border text-left transition ${
                  active
                    ? 'border-cyan-400/50 bg-cyan-500/10 shadow-cyan-500/5 shadow-lg'
                    : 'border-navy-700/50 bg-navy-800/50 hover:bg-navy-700/50'
                }`}
              >
                <div className="text-2xl font-semibold text-white">{count}</div>
                <div className="text-[11px] uppercase tracking-wide text-gray-400 mt-0.5">{w.label}</div>
              </button>
            )
          })}
        </div>

        {/* Search + stage */}
        <div className="flex items-center gap-2">
          <div className="relative flex-1 max-w-md">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-500" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') loadContacts()
              }}
              placeholder="Search this list..."
              className="w-full pl-9 pr-3 py-2 rounded-md bg-navy-800/60 border border-navy-700/50 text-sm focus:outline-none focus:border-cyan-500/50"
            />
          </div>
          <select
            value={stageFilter}
            onChange={(e) => setStageFilter(e.target.value as NurtureStage | '')}
            className="px-3 py-2 rounded-md bg-navy-800/60 border border-navy-700/50 text-sm"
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
            className="p-2 rounded-md border border-navy-700/50 text-gray-300 hover:bg-navy-700/50"
            aria-label="Refresh"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>

        {/* List */}
        <div className="rounded-xl border border-navy-700/50 bg-navy-800/30 overflow-hidden">
          {loading ? (
            <div className="p-12 text-center text-gray-400">Loading…</div>
          ) : contacts.length === 0 ? (
            <div className="p-16 text-center">
              <div className="text-lg text-gray-300">Nothing to see here</div>
              <p className="text-sm text-gray-500 mt-1">
                There's nothing in your list yet. Try adding a new record or adjusting the filter.
              </p>
            </div>
          ) : (
            <table className="w-full text-sm">
              <thead className="bg-navy-900/60 text-xs uppercase tracking-wide text-gray-400">
                <tr>
                  <th className="p-3 w-8">
                    <input
                      type="checkbox"
                      checked={selected.size === contacts.length && contacts.length > 0}
                      onChange={toggleAll}
                    />
                  </th>
                  <th className="p-3 text-left">Name</th>
                  <th className="p-3 text-left">Title</th>
                  <th className="p-3 text-left">Account</th>
                  <th className="p-3 text-left">Phone</th>
                  <th className="p-3 text-left">Email</th>
                  <th className="p-3 text-left">Stage</th>
                  <th className="p-3 text-left">Last Activity</th>
                  <th className="p-3 text-left">Next Activity</th>
                  <th className="p-3 text-left">Created</th>
                </tr>
              </thead>
              <tbody>
                {contacts.map((c) => (
                  <tr
                    key={c.id}
                    className="border-t border-navy-700/30 hover:bg-navy-700/30 cursor-pointer"
                    onClick={() => navigate(`${crmBase}/contacts/${c.id}`)}
                  >
                    <td className="p-3" onClick={(e) => e.stopPropagation()}>
                      <input
                        type="checkbox"
                        checked={selected.has(c.id)}
                        onChange={() => toggleOne(c.id)}
                      />
                    </td>
                    <td className="p-3 font-medium text-white">{c.full_name}</td>
                    <td className="p-3 text-gray-300">{c.title || '—'}</td>
                    <td className="p-3 text-gray-300">{c.account_name || '—'}</td>
                    <td className="p-3 text-gray-300">{c.phone || c.mobile || '—'}</td>
                    <td className="p-3 text-gray-300">{c.email || '—'}</td>
                    <td className="p-3">
                      <span
                        className={`text-xs px-2 py-0.5 rounded-full border ${STAGE_PILL[c.nurture_stage]}`}
                      >
                        {STAGE_LABEL[c.nurture_stage]}
                      </span>
                    </td>
                    <td className="p-3 text-gray-400">{formatDate(c.last_activity_at)}</td>
                    <td className="p-3 text-gray-400">{formatDate(c.next_activity_at)}</td>
                    <td className="p-3 text-gray-400">{formatDate(c.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
        <div className="text-xs text-gray-500">
          {total} item{total === 1 ? '' : 's'} • Filtered by{' '}
          {WIDGETS.find((w) => w.key === activeWidget)?.label}
          {stageFilter ? ` • ${STAGE_LABEL[stageFilter]}` : ''}
          {dateRange !== 'all' ? ` • ${DATE_RANGES.find((d) => d.key === dateRange)?.label}` : ''}
          {view.ownerScope === 'me' ? ' • Owner: Me' : ''}
        </div>
      </div>

      {/* Create modal */}
      {showCreate && (
        <div className="fixed inset-0 z-30 bg-black/60 flex items-center justify-center p-4">
          <div className="w-full max-w-3xl max-h-[92vh] flex flex-col rounded-xl bg-navy-800/50 border border-navy-700/50 shadow-2xl">
            <div className="px-5 py-3 border-b border-navy-700/50 flex items-center justify-between shrink-0">
              <div>
                <h2 className="text-lg font-semibold">New Contact</h2>
                <p className="text-xs text-gray-400">* = Required</p>
              </div>
              <button
                onClick={() => setShowCreate(false)}
                className="text-gray-400 hover:text-white"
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
                <Field label="Last Name" required>
                  <input
                    className={inputCls}
                    value={form.last_name}
                    onChange={(e) => setForm({ ...form, last_name: e.target.value })}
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
                <Field label="Email">
                  <input
                    className={inputCls}
                    value={form.email}
                    onChange={(e) => setForm({ ...form, email: e.target.value })}
                  />
                </Field>
                <Field label="Fax">
                  <input
                    className={inputCls}
                    value={form.fax}
                    onChange={(e) => setForm({ ...form, fax: e.target.value })}
                  />
                </Field>
                <Field label="Phone">
                  <input
                    className={inputCls}
                    value={form.phone}
                    onChange={(e) => setForm({ ...form, phone: e.target.value })}
                  />
                </Field>
                <Field label="Mobile">
                  <input
                    className={inputCls}
                    value={form.mobile}
                    onChange={(e) => setForm({ ...form, mobile: e.target.value })}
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
                <Field label="Zip">
                  <input
                    className={inputCls}
                    value={form.mailing_zip}
                    onChange={(e) => setForm({ ...form, mailing_zip: e.target.value })}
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
            {createError && <div className="px-5 pb-2 text-sm text-rose-300">{createError}</div>}
            <div className="px-5 py-3 border-t border-navy-700/50 flex justify-end gap-2 shrink-0">
              <button
                onClick={() => setShowCreate(false)}
                className="px-4 py-1.5 text-sm rounded-md border border-navy-700/50 text-gray-200 hover:bg-navy-700/50"
              >
                Cancel
              </button>
              <button
                disabled={creating}
                onClick={() => submitCreate(true)}
                className="px-4 py-1.5 text-sm rounded-md border border-cyan-500/40 text-cyan-100 hover:bg-cyan-500/20 disabled:opacity-50"
              >
                {creating ? '…' : 'Save & New'}
              </button>
              <button
                disabled={creating}
                onClick={() => submitCreate(false)}
                className="px-4 py-1.5 text-sm rounded-md bg-cyan-500/20 border border-cyan-400/50 text-cyan-100 hover:bg-cyan-500/20 disabled:opacity-50"
              >
                {creating ? 'Saving…' : 'Save'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Bulk-label modal */}
      {showLabel && (
        <div className="fixed inset-0 z-30 bg-black/60 flex items-center justify-center p-4">
          <div className="w-full max-w-sm rounded-xl bg-navy-800/50 border border-navy-700/50 shadow-2xl p-5">
            <h2 className="text-base font-semibold mb-2">Assign Label</h2>
            <p className="text-xs text-gray-400 mb-3">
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
                className="px-3 py-1.5 text-sm rounded-md border border-navy-700/50 text-gray-200 hover:bg-navy-700/50"
              >
                Cancel
              </button>
              <button
                onClick={submitLabel}
                disabled={!labelText.trim()}
                className="px-3 py-1.5 text-sm rounded-md bg-cyan-500/20 border border-cyan-400/50 text-cyan-100 hover:bg-cyan-500/20 disabled:opacity-50"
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

const inputCls =
  'w-full px-3 py-1.5 rounded-md bg-navy-900/60 border border-navy-700/50 text-sm text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500/50'

const Field = ({
  label,
  required,
  colSpan,
  children,
}: {
  label: string
  required?: boolean
  colSpan?: 1 | 2
  children: React.ReactNode
}) => (
  <label className={`block text-xs ${colSpan === 2 ? 'md:col-span-2' : ''}`}>
    <span className={required ? 'text-cyan-300' : 'text-gray-400'}>
      {required ? '* ' : ''}
      {label}
    </span>
    <div className="mt-1">{children}</div>
  </label>
)

const FieldGroup = ({ title, children }: { title: string; children: React.ReactNode }) => (
  <div>
    <div className="text-xs uppercase tracking-wide text-gray-400 border-b border-navy-700/50 pb-2 mb-3">
      {title}
    </div>
    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">{children}</div>
  </div>
)

// Searchable account picker. Falls back to "+ create new" when no match.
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
          className="absolute right-2 top-1/2 -translate-y-1/2 text-gray-500 hover:text-white"
          aria-label="Clear"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      )}
      {open && (
        <div className="absolute z-20 mt-1 w-full max-h-56 overflow-auto rounded-md bg-navy-900 border border-navy-700/50 shadow-xl">
          {matches.length === 0 ? (
            <div className="px-3 py-2 text-xs text-gray-500">No matches.</div>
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
                className="w-full text-left px-3 py-1.5 text-xs text-gray-200 hover:bg-navy-700"
              >
                {a.name}
                {a.contact_count > 0 && (
                  <span className="text-gray-500 ml-2">· {a.contact_count}</span>
                )}
              </button>
            ))
          )}
          {query.trim() && !exactMatch && (
            <button
              type="button"
              disabled={creating}
              onClick={createNew}
              className="w-full text-left px-3 py-2 text-xs text-cyan-300 border-t border-navy-700/50 hover:bg-navy-700"
            >
              + Create "{query.trim()}"
            </button>
          )}
        </div>
      )}
    </div>
  )
}

// Searchable contact picker (for "Reports To"). Searches the existing list endpoint.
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

  // Lazy load the selected contact's name on first render if a value is preset.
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
          className="absolute right-2 top-1/2 -translate-y-1/2 text-gray-500 hover:text-white"
          aria-label="Clear"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      )}
      {open && query && (
        <div className="absolute z-20 mt-1 w-full max-h-56 overflow-auto rounded-md bg-navy-900 border border-navy-700/50 shadow-xl">
          {results.length === 0 ? (
            <div className="px-3 py-2 text-xs text-gray-500">No matches.</div>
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
                className="w-full text-left px-3 py-1.5 text-xs text-gray-200 hover:bg-navy-700"
              >
                <div className="text-gray-100">{c.full_name}</div>
                <div className="text-gray-500">{c.title || c.email || c.account_name || ''}</div>
              </button>
            ))
          )}
        </div>
      )}
    </div>
  )
}

export default Contacts
