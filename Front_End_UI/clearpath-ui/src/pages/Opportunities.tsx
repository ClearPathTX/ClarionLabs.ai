import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Search,
  Plus,
  Tag,
  RefreshCw,
  Trophy,
  ChevronDown,
  Filter,
  X,
  LayoutGrid,
  List,
} from 'lucide-react'
import { DndContext, DragOverlay, closestCenter, PointerSensor, useSensor, useSensors, useDroppable, type DragStartEvent, type DragEndEvent } from '@dnd-kit/core'
import { useDraggable } from '@dnd-kit/core'
import { CRMLayout, getCrmBase } from '../components/crm'
import { crmApi } from '../services/crmApi'
import type { LeadListItem, TeamMember, PicklistValue } from '../services/crmApi'
import { usePicklists } from '../hooks/usePicklists'

// ---------------------------------------------------------------------------
// Pipeline stage helpers — derived from org picklists at render time.
// Falls back to hardcoded defaults while picklists are loading.
// ---------------------------------------------------------------------------

const FALLBACK_STAGES = ['Pending VOB', 'Needs Assessment', 'Approved to Admit', 'Rebook', 'Pending Transport', 'Closed Won', 'Closed']

function buildStageMaps(pipelineValues: PicklistValue[]) {
  if (!pipelineValues.length) {
    // Fallback while loading
    return {
      STAGES: FALLBACK_STAGES,
      STATUS_TO_STAGE: { new: 'Pending VOB', contacted: 'Needs Assessment', qualified: 'Approved to Admit', vob_pending: 'Pending VOB', vob_verified: 'Approved to Admit', admitted: 'Closed Won', disqualified: 'Closed', closed_lost: 'Closed', follow_up: 'Rebook' } as Record<string, string>,
      STAGE_TO_STATUS: { 'Pending VOB': 'new', 'Needs Assessment': 'contacted', 'Approved to Admit': 'qualified', Rebook: 'follow_up', 'Pending Transport': 'vob_verified', 'Closed Won': 'admitted', Closed: 'closed_lost' } as Record<string, string>,
      STAGE_COLORS: {} as Record<string, string>,
      STAGE_BG: {} as Record<string, string>,
    }
  }

  const STAGES = pipelineValues.map(v => v.label)
  const STATUS_TO_STAGE: Record<string, string> = {}
  const STAGE_TO_STATUS: Record<string, string> = {}
  const STAGE_COLORS: Record<string, string> = {}
  const STAGE_BG: Record<string, string> = {}

  for (const v of pipelineValues) {
    const mapsTo = v.metadata_json?.maps_to_status as string | undefined
    if (mapsTo) {
      STATUS_TO_STAGE[mapsTo] = v.label
      STAGE_TO_STATUS[v.label] = mapsTo
    }
    if (v.color) STAGE_COLORS[v.label] = v.color
    const border = v.metadata_json?.border_color as string | undefined
    if (border) STAGE_BG[v.label] = border
  }

  return { STAGES, STATUS_TO_STAGE, STAGE_TO_STATUS, STAGE_COLORS, STAGE_BG }
}

// --- Kanban Components ---

const KanbanColumn = ({ stage, color, border, children, count }: { stage: string; color: string; border: string; children: React.ReactNode; count: number }) => {
  const { setNodeRef, isOver } = useDroppable({ id: stage })
  return (
    <div
      ref={setNodeRef}
      className={`flex flex-col min-w-[220px] max-w-[280px] flex-1 rounded-lg border ${border} bg-navy-900/30 transition-colors ${isOver ? 'bg-cyan-500/5 border-cyan-500/40' : ''}`}
    >
      <div className="px-3 py-2 border-b border-navy-700/30 flex items-center justify-between">
        <span className={`text-[10px] font-medium px-2 py-0.5 rounded-md border ${color}`}>{stage}</span>
        <span className="text-[10px] text-gray-500">{count}</span>
      </div>
      <div className="flex-1 p-2 space-y-1.5 overflow-y-auto max-h-[calc(100vh-280px)]">
        {children}
      </div>
    </div>
  )
}

const KanbanCard = ({ lead, onClick }: { lead: LeadListItem; onClick: () => void }) => {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id: lead.id })
  const name = lead.contact_name || `Opp ${lead.lead_id}`
  return (
    <div
      ref={setNodeRef}
      {...listeners}
      {...attributes}
      onClick={onClick}
      className={`rounded-md border border-navy-700/30 bg-navy-800/40 p-2.5 cursor-grab active:cursor-grabbing hover:border-cyan-500/30 transition-all ${isDragging ? 'opacity-40' : ''}`}
    >
      <p className="text-xs font-medium text-cyan-400 truncate">{name}</p>
      {lead.facility_name && <p className="text-[10px] text-gray-400 truncate mt-0.5">{lead.facility_name}</p>}
      <div className="flex items-center gap-2 mt-1.5">
        {lead.contact_phone && <span className="text-[9px] text-gray-500 truncate">{lead.contact_phone}</span>}
        {lead.vob_verified && <span className="text-[9px] px-1.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300">VOB</span>}
      </div>
    </div>
  )
}

const opportunityName = (lead: LeadListItem) => {
  return lead.contact_name || `Opp ${lead.lead_id}`
}

const closeDate = (lead: LeadListItem) => {
  // Use next_follow_up_at if set, otherwise 90 days from creation.
  if (lead.next_follow_up_at) {
    return new Date(lead.next_follow_up_at).toLocaleDateString()
  }
  if (!lead.lead_created_at) return '—'
  const d = new Date(lead.lead_created_at)
  d.setDate(d.getDate() + 90)
  return d.toLocaleDateString()
}

export const Opportunities = () => {
  const navigate = useNavigate()
  const crmBase = getCrmBase()
  const { getOptions } = usePicklists()

  // Derive pipeline stage maps from org picklists (or fallback while loading)
  const { STAGES, STATUS_TO_STAGE, STAGE_TO_STATUS, STAGE_COLORS, STAGE_BG } = useMemo(
    () => buildStageMaps(getOptions('pipeline_stage')),
    [getOptions],
  )

  const [leads, setLeads] = useState<LeadListItem[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [viewName] = useState('Recently Viewed')
  const [showCreate, setShowCreate] = useState(false)
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)
  const [teamMembers, setTeamMembers] = useState<TeamMember[]>([])
  const [showLabelModal, setShowLabelModal] = useState(false)
  const [labelTag, setLabelTag] = useState('')
  const [labelSaving, setLabelSaving] = useState(false)
  const [viewMode, setViewMode] = useState<'list' | 'kanban'>('list')
  const [draggedLead, setDraggedLead] = useState<LeadListItem | null>(null)
  const [form, setForm] = useState({
    contact_name: '',
    contact_phone: '',
    contact_email: '',
    facility_name: '',
    lead_source: 'Manual Entry',
    notes: '',
  })

  const submitCreate = async () => {
    if (!form.contact_name.trim()) {
      setCreateError('Name is required')
      return
    }
    setCreating(true)
    setCreateError(null)
    try {
      const created = await crmApi.createLead({
        lead_source: form.lead_source || 'Manual Entry',
        contact_name: form.contact_name.trim(),
        contact_phone: form.contact_phone.trim() || undefined,
        contact_email: form.contact_email.trim() || undefined,
        facility_name: form.facility_name.trim() || undefined,
        notes: form.notes.trim() || undefined,
        status: 'new',
      })
      // Jump straight to the new opportunity detail.
      navigate(`${crmBase}/opportunities/${created.id}`)
    } catch (e: any) {
      console.error(e)
      setCreateError(e?.message || 'Failed to create opportunity')
    } finally {
      setCreating(false)
    }
  }

  const fetchData = async () => {
    setLoading(true)
    try {
      const [res, team] = await Promise.all([
        crmApi.getLeads({
          page: 1,
          page_size: 100,
          sort_by: 'lead_created_at',
          sort_order: 'desc',
        }),
        crmApi.getTeamMembers().catch(() => [] as TeamMember[]),
      ])
      setLeads(res.leads)
      setTotal(res.total)
      setTeamMembers(team)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    fetchData()
  }, [])

  const filtered = useMemo(() => {
    if (!search.trim()) return leads
    const q = search.toLowerCase()
    return leads.filter(
      (l) =>
        opportunityName(l).toLowerCase().includes(q) ||
        (l.facility_name || '').toLowerCase().includes(q) ||
        (l.lead_id || '').toLowerCase().includes(q),
    )
  }, [leads, search])

  const ownerName = (lead: LeadListItem) => {
    const ownerId = lead.lead_owner_user_id ?? lead.assigned_to_user_id
    if (!ownerId) return '—'
    const member = teamMembers.find((m) => m.user_id === ownerId)
    if (!member) return `User #${ownerId}`
    return [member.first_name, member.last_name].filter(Boolean).join(' ') || member.email
  }

  const handleAssignLabel = async () => {
    if (!labelTag.trim() || selected.size === 0) return
    setLabelSaving(true)
    try {
      await crmApi.bulkAssignLeadLabel(Array.from(selected), labelTag.trim())
      setShowLabelModal(false)
      setLabelTag('')
      setSelected(new Set())
      await fetchData()
    } catch (e) {
      console.error('Label assignment failed', e)
    } finally {
      setLabelSaving(false)
    }
  }

  const toggleRow = (id: number) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }
  const toggleAll = () => {
    if (selected.size === filtered.length) setSelected(new Set())
    else setSelected(new Set(filtered.map((l) => l.id)))
  }

  // Kanban helpers
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 5 } }))

  const leadsByStage = useMemo(() => {
    const map: Record<string, LeadListItem[]> = {}
    for (const s of STAGES) map[s] = []
    for (const lead of filtered) {
      const stage = STATUS_TO_STAGE[(lead.status || '').toLowerCase()] || 'Pending VOB'
      if (map[stage]) map[stage].push(lead)
    }
    return map
  }, [filtered])

  const handleDragStart = (e: DragStartEvent) => {
    const lead = filtered.find((l) => l.id === e.active.id)
    setDraggedLead(lead || null)
  }

  const handleDragEnd = async (e: DragEndEvent) => {
    setDraggedLead(null)
    const { active, over } = e
    if (!over) return
    const stage = over.id as string
    const newStatus = STAGE_TO_STATUS[stage]
    if (!newStatus) return
    const leadId = active.id as number
    const lead = leads.find((l) => l.id === leadId)
    if (!lead) return
    const currentStage = STATUS_TO_STAGE[(lead.status || '').toLowerCase()] || 'Pending VOB'
    if (currentStage === stage) return

    // Optimistic update
    setLeads((prev) => prev.map((l) => l.id === leadId ? { ...l, status: newStatus } : l))
    try {
      await crmApi.updateLeadStatus(leadId, { status: newStatus })
    } catch (err) {
      console.error('Failed to update stage', err)
      setLeads((prev) => prev.map((l) => l.id === leadId ? { ...l, status: lead.status } : l))
    }
  }

  return (
    <CRMLayout>
      <div className="p-6">
        {/* List-view header card */}
        <div className="rounded-t-lg border border-b-0 border-navy-700/40 bg-navy-800/50">
          <div className="px-5 py-3.5 flex items-center justify-between border-b border-navy-700/30">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-lg bg-emerald-500/10 flex items-center justify-center">
                <Trophy className="w-4.5 h-4.5 text-emerald-400" />
              </div>
              <div>
                <p className="text-xs text-emerald-300 font-medium uppercase tracking-wider">Opportunities</p>
                <button className="flex items-center gap-1.5 text-white font-medium text-sm hover:text-cyan-400 transition-colors">
                  {viewName}
                  <ChevronDown className="w-4 h-4" />
                </button>
              </div>
              <button className="ml-2 text-gray-400 hover:text-cyan-400 transition-colors" title="Pin list">
                <Tag className="w-4 h-4" />
              </button>
            </div>

            <div className="flex items-center gap-2">
              <button
                onClick={() => setShowCreate(true)}
                className="px-3.5 py-1.5 rounded-full bg-cyan-500/15 border border-cyan-500/30 text-cyan-300 hover:bg-cyan-500/25 text-xs font-medium flex items-center gap-1.5 transition-colors"
              >
                <Plus className="w-3.5 h-3.5" /> New
              </button>
              <button
                disabled={selected.size === 0}
                onClick={() => setShowLabelModal(true)}
                className="px-3.5 py-1.5 rounded-full bg-navy-700/40 border border-navy-700/40 text-gray-300 hover:bg-navy-700/60 hover:text-white text-xs font-medium flex items-center gap-1.5 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
              >
                <Tag className="w-4 h-4" /> Assign Label
              </button>
            </div>
          </div>

          {/* Toolbar: total count + search + view controls */}
          <div className="px-5 py-2.5 flex items-center justify-between text-xs text-gray-400 border-b border-navy-700/30">
            <span>
              {total}+ items • Updated a few seconds ago
              {selected.size > 0 && (
                <span className="ml-3 text-cyan-400 font-medium">
                  {selected.size} selected
                </span>
              )}
            </span>
            <div className="flex items-center gap-2">
              <div className="relative">
                <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-gray-500" />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search this list..."
                  className="pl-8 pr-3 py-1.5 w-64 rounded-full bg-navy-900/40 border border-navy-700/40 text-white text-xs placeholder-gray-500 focus:outline-none focus:border-cyan-500/30 focus:ring-1 focus:ring-cyan-500/30 transition-all"
                />
              </div>
              <div className="flex items-center rounded-full border border-navy-700/40 overflow-hidden">
                <button
                  onClick={() => setViewMode('list')}
                  className={`p-1.5 transition-colors ${viewMode === 'list' ? 'bg-cyan-500/20 text-cyan-400' : 'text-gray-400 hover:text-white hover:bg-navy-700/50'}`}
                  title="List view"
                >
                  <List className="w-4 h-4" />
                </button>
                <button
                  onClick={() => setViewMode('kanban')}
                  className={`p-1.5 transition-colors ${viewMode === 'kanban' ? 'bg-cyan-500/20 text-cyan-400' : 'text-gray-400 hover:text-white hover:bg-navy-700/50'}`}
                  title="Kanban view"
                >
                  <LayoutGrid className="w-4 h-4" />
                </button>
              </div>
              <button className="p-1.5 rounded-lg hover:bg-navy-700/50 text-gray-400 hover:text-white transition-colors" title="Filter">
                <Filter className="w-4 h-4" />
              </button>
              <button onClick={() => fetchData()} className="p-1.5 rounded-lg hover:bg-navy-700/50 text-gray-400 hover:text-white transition-colors" title="Refresh">
                <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
              </button>
            </div>
          </div>
        </div>

        {/* List View */}
        {viewMode === 'list' && (
          <div className="rounded-b-lg border border-t-0 border-navy-700/40 bg-navy-900/30 overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="bg-navy-800/40 border-b border-navy-700/30 text-[10px] uppercase tracking-wider text-gray-500">
                    <th className="px-3 py-2.5 w-10 text-center">
                      <input
                        type="checkbox"
                        checked={filtered.length > 0 && selected.size === filtered.length}
                        onChange={toggleAll}
                        className="accent-cyan-500"
                      />
                    </th>
                    <th className="px-3 py-2.5 w-12 text-left font-medium">#</th>
                    <th className="px-4 py-2.5 text-left font-medium">Opportunity Name</th>
                    <th className="px-4 py-2.5 text-left font-medium">Account</th>
                    <th className="px-4 py-2.5 text-left font-medium">Stage</th>
                    <th className="px-4 py-2.5 text-left font-medium">Close Date</th>
                    <th className="px-4 py-2.5 text-left font-medium">Opportunity Owner</th>
                    <th className="px-3 py-2.5 w-10"></th>
                  </tr>
                </thead>
                <tbody>
                  {loading && (
                    <tr>
                      <td colSpan={8} className="px-4 py-12 text-center text-cyan-400 animate-pulse">
                        Loading opportunities…
                      </td>
                    </tr>
                  )}
                  {!loading && filtered.length === 0 && (
                    <tr>
                      <td colSpan={8} className="px-4 py-12 text-center text-gray-500">
                        No opportunities match your search.
                      </td>
                    </tr>
                  )}
                  {!loading &&
                    filtered.map((lead, i) => {
                      const stage =
                        STATUS_TO_STAGE[(lead.status || '').toLowerCase()] || 'Pending VOB'
                      const stageColor =
                        STAGE_COLORS[stage] || 'bg-gray-500/15 text-gray-300 border-gray-500/30'
                      const isSelected = selected.has(lead.id)
                      return (
                        <tr
                          key={lead.id}
                          className={`border-b border-navy-700/30 hover:bg-navy-700/30 transition-colors ${
                            isSelected ? 'bg-cyan-500/10' : ''
                          }`}
                        >
                          <td className="px-3 py-2.5 text-center">
                            <input
                              type="checkbox"
                              checked={isSelected}
                              onChange={() => toggleRow(lead.id)}
                              className="accent-cyan-500"
                            />
                          </td>
                          <td className="px-3 py-2.5 text-gray-500 text-xs">{i + 1}</td>
                          <td className="px-4 py-2.5">
                            <button
                              onClick={() => navigate(`${crmBase}/opportunities/${lead.id}`)}
                              className="text-cyan-400 hover:text-cyan-300 hover:underline font-medium text-left"
                            >
                              {opportunityName(lead)}
                            </button>
                          </td>
                          <td className="px-4 py-2.5 text-gray-300 truncate max-w-[160px]">
                            {lead.facility_name || '—'}
                          </td>
                          <td className="px-4 py-2.5">
                            <span
                              className={`inline-block px-2 py-0.5 rounded-full text-xs font-medium border ${stageColor}`}
                            >
                              {stage}
                            </span>
                          </td>
                          <td className="px-4 py-2.5 text-gray-300">{closeDate(lead)}</td>
                          <td className="px-4 py-2.5">
                            <span className="text-cyan-400">
                              {ownerName(lead)}
                            </span>
                          </td>
                          <td className="px-3 py-2.5 text-center">
                            <button className="text-gray-400 hover:text-white">
                              <ChevronDown className="w-4 h-4" />
                            </button>
                          </td>
                        </tr>
                      )
                    })}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* Kanban View */}
        {viewMode === 'kanban' && (
          <div className="mt-1">
            {loading ? (
              <div className="text-center py-12 text-cyan-400 animate-pulse">Loading pipeline…</div>
            ) : (
              <DndContext sensors={sensors} collisionDetection={closestCenter} onDragStart={handleDragStart} onDragEnd={handleDragEnd}>
                <div className="flex gap-3 overflow-x-auto pb-4">
                  {STAGES.map((stage) => (
                    <KanbanColumn
                      key={stage}
                      stage={stage}
                      count={leadsByStage[stage]?.length || 0}
                      color={STAGE_COLORS[stage] || 'bg-gray-500/15 text-gray-300 border-gray-500/30'}
                      border={STAGE_BG[stage] || 'border-navy-700/50'}
                    >
                      {(leadsByStage[stage] || []).slice(0, 50).map((lead) => (
                        <KanbanCard
                          key={lead.id}
                          lead={lead}
                          onClick={() => navigate(`${crmBase}/opportunities/${lead.id}`)}
                        />
                      ))}
                      {(leadsByStage[stage] || []).length === 0 && (
                        <p className="text-[10px] text-gray-600 text-center py-4">Drop here</p>
                      )}
                    </KanbanColumn>
                  ))}
                </div>
                <DragOverlay>
                  {draggedLead && (
                    <div className="rounded-md border border-cyan-500/40 bg-navy-800/50 p-2.5 shadow-xl shadow-cyan-500/15 w-[220px]">
                      <p className="text-xs font-medium text-cyan-400 truncate">{draggedLead.contact_name || `Opp ${draggedLead.lead_id}`}</p>
                      {draggedLead.facility_name && <p className="text-[10px] text-gray-400 truncate mt-0.5">{draggedLead.facility_name}</p>}
                    </div>
                  )}
                </DragOverlay>
              </DndContext>
            )}
          </div>
        )}
      </div>

      {/* Assign Label modal */}
      {showLabelModal && (
        <div
          className="fixed inset-0 z-[100] flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
          onClick={() => !labelSaving && setShowLabelModal(false)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-sm rounded-xl border border-navy-700/50 bg-navy-800/60 shadow-2xl shadow-black/40"
          >
            <div className="px-5 py-4 border-b border-navy-700/50 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Tag className="w-4 h-4 text-cyan-400" />
                <h3 className="text-sm font-bold text-white">Assign Label</h3>
              </div>
              <button onClick={() => setShowLabelModal(false)} className="text-gray-400 hover:text-white">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="p-5 space-y-3">
              <p className="text-xs text-gray-400">{selected.size} opportunit{selected.size === 1 ? 'y' : 'ies'} selected</p>
              <input
                autoFocus
                value={labelTag}
                onChange={(e) => setLabelTag(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && handleAssignLabel()}
                placeholder="e.g. High Priority, Q2 Target"
                maxLength={50}
                className="w-full px-3 py-2 rounded-lg bg-navy-900/50 border border-navy-700/30 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-cyan-500/40 focus:ring-2 focus:ring-cyan-500/50 transition-all"
              />
            </div>
            <div className="px-5 py-4 border-t border-navy-700/50 flex items-center justify-end gap-2">
              <button onClick={() => setShowLabelModal(false)} className="px-4 py-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-navy-700/50 text-sm">Cancel</button>
              <button
                onClick={handleAssignLabel}
                disabled={labelSaving || !labelTag.trim()}
                className="px-4 py-1.5 rounded-lg bg-cyan-500 text-white text-sm font-medium hover:bg-cyan-600 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
              >
                {labelSaving ? 'Saving...' : 'Apply'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* New Opportunity modal */}
      {showCreate && (
        <div
          className="fixed inset-0 z-[100] flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
          onClick={() => !creating && setShowCreate(false)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-lg rounded-xl border border-navy-700/50 bg-navy-800/60 shadow-2xl shadow-black/40"
          >
            <div className="px-5 py-4 border-b border-navy-700/50 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <div className="w-8 h-8 rounded-lg bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center">
                  <Trophy className="w-4 h-4 text-emerald-400" />
                </div>
                <div>
                  <p className="text-[10px] uppercase tracking-wider text-emerald-300">New Opportunity</p>
                  <h3 className="text-sm font-bold text-white">Create Opportunity</h3>
                </div>
              </div>
              <button
                onClick={() => !creating && setShowCreate(false)}
                className="text-gray-400 hover:text-white"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-5 space-y-4">
              <div>
                <label className="text-[11px] uppercase tracking-wider text-gray-400">
                  Contact Name <span className="text-rose-400">*</span>
                </label>
                <input
                  autoFocus
                  value={form.contact_name}
                  onChange={(e) => setForm({ ...form, contact_name: e.target.value })}
                  placeholder="e.g. Otis Terry"
                  className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/50 border border-navy-700/30 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-cyan-500/40 focus:ring-2 focus:ring-cyan-500/50 transition-all"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-[11px] uppercase tracking-wider text-gray-400">Phone</label>
                  <input
                    value={form.contact_phone}
                    onChange={(e) => setForm({ ...form, contact_phone: e.target.value })}
                    placeholder="(555) 123-4567"
                    className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/50 border border-navy-700/30 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-cyan-500/40 focus:ring-2 focus:ring-cyan-500/50 transition-all"
                  />
                </div>
                <div>
                  <label className="text-[11px] uppercase tracking-wider text-gray-400">Email</label>
                  <input
                    value={form.contact_email}
                    onChange={(e) => setForm({ ...form, contact_email: e.target.value })}
                    placeholder="name@example.com"
                    className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/50 border border-navy-700/30 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-cyan-500/40 focus:ring-2 focus:ring-cyan-500/50 transition-all"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-[11px] uppercase tracking-wider text-gray-400">Facility / Account</label>
                  <input
                    value={form.facility_name}
                    onChange={(e) => setForm({ ...form, facility_name: e.target.value })}
                    placeholder="e.g. Wellness Haven"
                    className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/50 border border-navy-700/30 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-cyan-500/40 focus:ring-2 focus:ring-cyan-500/50 transition-all"
                  />
                </div>
                <div>
                  <label className="text-[11px] uppercase tracking-wider text-gray-400">Lead Source</label>
                  <select
                    value={form.lead_source}
                    onChange={(e) => setForm({ ...form, lead_source: e.target.value })}
                    className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/50 border border-navy-700/30 text-white text-sm focus:outline-none focus:border-cyan-500/40 focus:ring-2 focus:ring-cyan-500/50 transition-all"
                  >
                    <option value="Manual Entry">Manual Entry</option>
                    <option value="Google Ads">Google Ads</option>
                    <option value="Meta Ads">Meta Ads</option>
                    <option value="Referral">Referral</option>
                    <option value="Inbound Call">Inbound Call</option>
                    <option value="Other">Other</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="text-[11px] uppercase tracking-wider text-gray-400">Notes</label>
                <textarea
                  value={form.notes}
                  onChange={(e) => setForm({ ...form, notes: e.target.value })}
                  rows={2}
                  placeholder="Initial context, disposition, etc."
                  className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/50 border border-navy-700/30 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-cyan-500/40 focus:ring-2 focus:ring-cyan-500/50 transition-all resize-none"
                />
              </div>

              {createError && (
                <div className="px-3 py-2 rounded-md bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs">
                  {createError}
                </div>
              )}
            </div>

            <div className="px-5 py-4 border-t border-navy-700/50 flex items-center justify-end gap-2">
              <button
                onClick={() => setShowCreate(false)}
                disabled={creating}
                className="px-4 py-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-navy-700/50 text-sm disabled:opacity-40"
              >
                Cancel
              </button>
              <button
                onClick={submitCreate}
                disabled={creating}
                className="px-4 py-1.5 rounded-lg bg-cyan-500 text-white text-sm font-medium hover:bg-cyan-600 transition-colors disabled:opacity-40 disabled:cursor-not-allowed flex items-center gap-1.5"
              >
                {creating ? 'Creating…' : (
                  <>
                    <Plus className="w-4 h-4" /> Create Opportunity
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}
    </CRMLayout>
  )
}
