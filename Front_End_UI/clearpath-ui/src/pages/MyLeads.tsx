import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Calendar,
  Clock,
  AlertCircle,
  CalendarDays,
  CalendarCheck,
  Sparkles,
  Inbox,
  RefreshCw,
  Filter,
  Tag,
  Mail,
  ChevronDown,
} from 'lucide-react'
import { Button } from '../components/ui/Button'
import { CRMLayout, getCrmBase } from '../components/crm'
import { crmApi, type LeadListItem, type CRMTask } from '../services/crmApi'
import { CREATED_RANGES } from '../constants/leadEnums'

type BucketKey =
  | 'total'
  | 'no_activity'
  | 'idle'
  | 'no_upcoming'
  | 'overdue'
  | 'due_today'
  | 'upcoming'

interface BucketCounts {
  total: number
  no_activity: number
  idle: number
  no_upcoming: number
  overdue: number
  due_today: number
  upcoming: number
}

const BUCKET_TILES: { key: BucketKey; label: string; icon: any; tone: string }[] = [
  { key: 'total', label: 'Total', icon: Inbox, tone: 'from-slate-500/20 to-slate-600/20 text-(--ink-soft)' },
  { key: 'no_activity', label: 'No Activity', icon: Sparkles, tone: 'from-gray-500/20 to-gray-600/20 text-(--ink-soft)' },
  { key: 'idle', label: 'Idle', icon: Clock, tone: 'from-cyan-500/20 to-cyan-600/20 text-(--accent)' },
  { key: 'no_upcoming', label: 'No Upcoming', icon: Calendar, tone: 'from-blue-500/20 to-blue-600/20 text-(--accent)' },
  { key: 'overdue', label: 'Overdue', icon: AlertCircle, tone: 'from-red-500/20 to-red-600/20 text-(--crit)' },
  { key: 'due_today', label: 'Due Today', icon: CalendarDays, tone: 'from-yellow-500/20 to-yellow-600/20 text-(--warn)' },
  { key: 'upcoming', label: 'Upcoming', icon: CalendarCheck, tone: 'from-emerald-500/20 to-emerald-600/20 text-(--ok)' },
]

const EMPTY_COUNTS: BucketCounts = {
  total: 0,
  no_activity: 0,
  idle: 0,
  no_upcoming: 0,
  overdue: 0,
  due_today: 0,
  upcoming: 0,
}

export default function MyLeads() {
  const navigate = useNavigate()

  // Filters
  const [created, setCreated] = useState<'week' | 'month' | 'quarter' | 'year' | 'all'>('quarter')
  const [owner, setOwner] = useState<'me' | 'all'>('me')
  const [activeBucket, setActiveBucket] = useState<BucketKey>('total')

  // Data
  const [leads, setLeads] = useState<LeadListItem[]>([])
  const [counts, setCounts] = useState<BucketCounts>(EMPTY_COUNTS)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set())

  // Side panel tab + data
  const [sideTab, setSideTab] = useState<'notes' | 'history' | 'todo'>('todo')
  const [myTasks, setMyTasks] = useState<CRMTask[]>([])

  const loadLeads = async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await crmApi.getMyLeads({
        bucket: activeBucket === 'total' ? undefined : activeBucket,
        created,
        owner,
        page: 1,
        page_size: 100,
      })
      setLeads(res.leads)
      setCounts(res.buckets)
    } catch (e: any) {
      setError(e?.message || 'Failed to load My Opportunities')
      setLeads([])
      setCounts(EMPTY_COUNTS)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadLeads()
    setSelectedIds(new Set())
    crmApi.getMyTasks({ pageSize: 20 }).then((r: any) => setMyTasks(r.tasks || [])).catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeBucket, created, owner])

  const toggleSelect = (id: number) =>
    setSelectedIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })

  const toggleSelectAll = () => {
    if (selectedIds.size === leads.length) setSelectedIds(new Set())
    else setSelectedIds(new Set(leads.map((l) => l.id)))
  }

  const onAssignLabel = async () => {
    if (!selectedIds.size) return
    const tag = window.prompt('Label to assign:')
    if (!tag) return
    try {
      const res = await crmApi.bulkAssignLeadLabel(Array.from(selectedIds), tag.trim())
      alert(`Added label "${tag}" to ${res.updated_count} leads.`)
      setSelectedIds(new Set())
      loadLeads()
    } catch (e: any) {
      alert(e?.message || 'Failed to assign label')
    }
  }

  const onSendEmail = async () => {
    if (!selectedIds.size) return
    const subject = window.prompt('Email subject:')
    if (!subject) return
    const body = window.prompt('Email body (plain text):') || ''
    try {
      const res = await crmApi.bulkSendLeadEmail(Array.from(selectedIds), subject, body)
      alert(`Sent ${res.sent_count} emails${res.failed_count ? ` (${res.failed_count} failed)` : ''} — ${res.skipped_no_email} skipped (no email).`)
      setSelectedIds(new Set())
      loadLeads()
    } catch (e: any) {
      alert(e?.message || 'Failed to queue email')
    }
  }

  const onChangeStatus = async () => {
    if (!selectedIds.size) return
    const status = window.prompt('New status (e.g., contacted, qualified, vob, admitted, lost):')
    if (!status) return
    try {
      await crmApi.bulkUpdate({
        lead_ids: Array.from(selectedIds),
        updates: { status: status.trim() },
      })
      setSelectedIds(new Set())
      loadLeads()
    } catch (e: any) {
      alert(e?.message || 'Failed to change status')
    }
  }

  const activeBucketLabel = useMemo(
    () => BUCKET_TILES.find((t) => t.key === activeBucket)?.label ?? 'Total Prospects',
    [activeBucket],
  )

  return (
    <CRMLayout
      title="My Opportunities"
      subtitle="Activity-bucketed pipeline for your opportunities"
      headerActions={
        <div className="flex items-center gap-2">
          <Button variant="secondary" size="sm" onClick={() => navigate(`${getCrmBase()}/opportunities`)}>
            All Opportunities
          </Button>
          <Button variant="secondary" size="sm" onClick={loadLeads}>
            <RefreshCw className={`w-4 h-4 mr-2 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </Button>
        </div>
      }
    >
      <main className="max-w-[1800px] mx-auto px-6 py-6 grid grid-cols-12 gap-6">
        {/* Main column */}
        <section className="col-span-12 lg:col-span-9 space-y-6">
          {/* Bucket tiles */}
          <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-7 gap-3">
            {BUCKET_TILES.map((tile) => {
              const Icon = tile.icon
              const selected = activeBucket === tile.key
              const value = counts[tile.key] ?? 0
              return (
                <button
                  key={tile.key}
                  onClick={() => setActiveBucket(tile.key)}
                  className={`relative text-left rounded-lg p-3.5 border transition-all bg-gradient-to-br ${tile.tone} ${
                    selected
                      ? 'border-(--accent)/50 shadow-md shadow-(--shadow-sm) ring-1 ring-cyan-400/30'
                      : 'border-(--hairline) hover:border-(--hairline-2)/50'
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <Icon className="h-4 w-4 opacity-80" />
                    <span className="text-xs opacity-70">{selected ? 'Selected' : ''}</span>
                  </div>
                  <div className="mt-2 text-2xl font-semibold">{value}</div>
                  <div className="text-xs opacity-80">{tile.label}</div>
                </button>
              )
            })}
          </div>

          {/* Filters + bulk toolbar */}
          <div className="rounded-lg border border-(--hairline) bg-(--surface) p-3.5 flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-2 text-sm">
              <Filter className="h-4 w-4 text-(--accent)" />
              <span className="text-(--ink-soft)">Created</span>
              <select
                value={created}
                onChange={(e) => setCreated(e.target.value as any)}
                className="bg-(--surface-2) border border-(--hairline-2) rounded-md text-sm px-2 py-1.5"
              >
                {CREATED_RANGES.map((r) => (
                  <option key={r.value} value={r.value}>
                    {r.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex items-center gap-2 text-sm">
              <span className="text-(--ink-soft)">Owner</span>
              <select
                value={owner}
                onChange={(e) => setOwner(e.target.value as any)}
                className="bg-(--surface-2) border border-(--hairline-2) rounded-md text-sm px-2 py-1.5"
              >
                <option value="me">Me</option>
                <option value="all">All users</option>
              </select>
            </div>

            <div className="flex-1" />

            <div className="flex items-center gap-2 text-xs text-(--ink-soft)">
              {selectedIds.size > 0 ? <span>{selectedIds.size} selected</span> : null}
            </div>
            <Button variant="secondary" size="sm" disabled={!selectedIds.size} onClick={onChangeStatus}>
              <ChevronDown className="w-3.5 h-3.5 mr-1" /> Change Status
            </Button>
            <Button variant="secondary" size="sm" disabled={!selectedIds.size} onClick={onSendEmail}>
              <Mail className="w-3.5 h-3.5 mr-1" /> Send Email
            </Button>
            <Button variant="secondary" size="sm" disabled={!selectedIds.size} onClick={onAssignLabel}>
              <Tag className="w-3.5 h-3.5 mr-1" /> Assign Label
            </Button>
          </div>

          {/* Leads table */}
          <div className="rounded-lg border border-(--hairline) bg-(--surface) overflow-hidden">
            <div className="px-4 py-2.5 border-b border-(--hairline) flex items-center justify-between">
              <div className="text-sm text-(--ink-soft)">
                <span className="text-(--ink) font-semibold">{leads.length}</span>{' '}
                {activeBucket === 'total' ? 'opportunities' : `in ${activeBucketLabel.toLowerCase()}`} • Filtered
                by Created{' '}
                <span className="text-(--accent)">
                  {CREATED_RANGES.find((r) => r.value === created)?.label}
                </span>
                , Owner <span className="text-(--accent)">{owner === 'me' ? 'Me' : 'All'}</span>
              </div>
            </div>

            {error && (
              <div className="px-4 py-3 text-sm text-(--crit) bg-(--crit-soft) border-b border-(--crit-line)">
                {error}
              </div>
            )}

            {loading ? (
              <div className="p-12 text-center text-(--ink-soft) text-sm">Loading…</div>
            ) : leads.length === 0 ? (
              <div className="p-12 text-center">
                <div className="mx-auto mb-3 h-12 w-12 rounded-full bg-(--surface-2) flex items-center justify-center">
                  <Sparkles className="h-5 w-5 text-(--accent)" />
                </div>
                <p className="text-(--ink-soft) font-medium">Get your pipeline flowing</p>
                <p className="text-xs text-(--ink-mute) mt-1">
                  When there are opportunities that match your selections, you'll see them here.
                </p>
              </div>
            ) : (
              <table className="w-full text-sm">
                <thead className="bg-(--surface-2)/80 text-(--ink-soft) text-xs uppercase tracking-wide">
                  <tr>
                    <th className="px-3 py-2 w-8">
                      <input
                        type="checkbox"
                        checked={selectedIds.size === leads.length && leads.length > 0}
                        onChange={toggleSelectAll}
                      />
                    </th>
                    <th className="px-3 py-2 text-left">Name</th>
                    <th className="px-3 py-2 text-left">Phone</th>
                    <th className="px-3 py-2 text-left">Email</th>
                    <th className="px-3 py-2 text-left">Status</th>
                    <th className="px-3 py-2 text-left">Bucket</th>
                    <th className="px-3 py-2 text-left">Last Activity</th>
                    <th className="px-3 py-2 text-left">Next Follow-Up</th>
                  </tr>
                </thead>
                <tbody>
                  {leads.map((lead) => (
                    <tr
                      key={lead.id}
                      className="border-t border-(--hairline) hover:bg-(--surface-2)/60 cursor-pointer"
                      onClick={() => navigate(`${getCrmBase()}/opportunities/${lead.id}`)}
                    >
                      <td className="px-3 py-2" onClick={(e) => e.stopPropagation()}>
                        <input
                          type="checkbox"
                          checked={selectedIds.has(lead.id)}
                          onChange={() => toggleSelect(lead.id)}
                        />
                      </td>
                      <td className="px-3 py-2 text-(--accent) font-medium">
                        {lead.contact_name || lead.lead_id}
                      </td>
                      <td className="px-3 py-2 text-(--ink-soft)">{lead.contact_phone || '—'}</td>
                      <td className="px-3 py-2 text-(--ink-soft)">{(lead as any).contact_email || '—'}</td>
                      <td className="px-3 py-2">
                        <span className="px-2 py-0.5 rounded-full bg-(--surface-2) text-xs text-(--ink)">
                          {lead.status || 'new'}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-(--ink-soft) text-xs">
                        {lead.activity_bucket || '—'}
                      </td>
                      <td className="px-3 py-2 text-(--ink-soft) text-xs">
                        {lead.last_activity_at
                          ? new Date(lead.last_activity_at).toLocaleDateString()
                          : '—'}
                      </td>
                      <td className="px-3 py-2 text-(--ink-soft) text-xs">
                        {lead.next_follow_up_at
                          ? new Date(lead.next_follow_up_at).toLocaleDateString()
                          : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </section>

        {/* Side panel */}
        <aside className="col-span-12 lg:col-span-3 space-y-4">
          <div className="rounded-lg border border-(--hairline) bg-(--surface) overflow-hidden">
            <div className="flex border-b border-(--hairline)">
              {(['notes', 'history', 'todo'] as const).map((tab) => (
                <button
                  key={tab}
                  onClick={() => setSideTab(tab)}
                  className={`flex-1 text-[10px] uppercase tracking-wider py-2 ${
                    sideTab === tab
                      ? 'text-(--accent) border-b-2 border-(--accent) bg-(--surface-2)'
                      : 'text-(--ink-mute) hover:text-(--ink-soft)'
                  }`}
                >
                  {tab === 'todo' ? 'To Do List' : tab.charAt(0).toUpperCase() + tab.slice(1)}
                </button>
              ))}
            </div>
            <div className="p-4 text-sm text-(--ink-soft) min-h-[200px] max-h-[400px] overflow-y-auto">
              {sideTab === 'notes' && (
                <div className="space-y-3">
                  {leads.filter(l => l.last_activity_at).slice(0, 8).map((l) => (
                    <div
                      key={l.id}
                      className="p-2 rounded-lg bg-(--surface-2)/60 border border-(--hairline-2) cursor-pointer hover:border-(--accent-line)"
                      onClick={() => navigate(`${getCrmBase()}/opportunities/${l.id}`)}
                    >
                      <div className="text-xs text-(--accent) font-medium truncate">{l.contact_name || l.lead_id}</div>
                      <div className="text-xs text-(--ink-mute) mt-0.5">
                        Last activity: {l.last_activity_at ? new Date(l.last_activity_at).toLocaleDateString() : '—'}
                      </div>
                    </div>
                  ))}
                  {leads.filter(l => l.last_activity_at).length === 0 && (
                    <p className="text-xs text-(--ink-mute)">No recent activity on your opportunities.</p>
                  )}
                </div>
              )}
              {sideTab === 'history' && (
                <div className="space-y-3">
                  {leads.filter(l => l.status).slice(0, 10).map((l) => (
                    <div key={l.id} className="flex items-center gap-2 text-xs">
                      <span className="px-1.5 py-0.5 rounded bg-(--surface-3) text-(--ink-soft)">{l.status}</span>
                      <span className="text-(--ink-mute) truncate">{l.contact_name || l.lead_id}</span>
                    </div>
                  ))}
                  {leads.length === 0 && <p className="text-xs text-(--ink-mute)">No history yet.</p>}
                </div>
              )}
              {sideTab === 'todo' && (
                <div className="space-y-2">
                  {myTasks.length === 0 && (
                    <p className="text-xs text-(--ink-mute)">No tasks assigned to you.</p>
                  )}
                  {myTasks.slice(0, 10).map((t) => (
                    <div
                      key={t.id}
                      className={`p-2 rounded-lg border text-xs ${
                        t.status === 'done'
                          ? 'border-(--ok-line) bg-(--ok-soft) text-(--ok) line-through'
                          : t.priority === 'high'
                          ? 'border-(--crit-line) bg-(--crit-soft) text-(--ink)'
                          : 'border-(--hairline-2) bg-(--surface-2)/60 text-(--ink-soft)'
                      }`}
                    >
                      <div className="font-medium truncate">{t.task_text}</div>
                      <div className="flex items-center gap-2 mt-1 text-(--ink-mute)">
                        {t.due_date && <span>Due {new Date(t.due_date).toLocaleDateString()}</span>}
                        {t.priority && <span className="capitalize">{t.priority}</span>}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </aside>
      </main>
    </CRMLayout>
  )
}
