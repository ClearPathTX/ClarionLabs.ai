import { useEffect, useMemo, useState, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Search,
  Plus,
  Tag,
  RefreshCw,
  Trophy,
  ChevronDown,
  ChevronRight,
  Filter,
  X,
  LayoutGrid,
  List,
  Phone,
  UserPlus,
  Globe,
  MessageSquare,
  Megaphone,
  Users,
  Zap,
  Clock,
  Flame,
  Moon,
  Activity,
} from 'lucide-react'
import { DndContext, DragOverlay, closestCenter, PointerSensor, useSensor, useSensors, useDroppable, type DragStartEvent, type DragEndEvent } from '@dnd-kit/core'
import { useDraggable } from '@dnd-kit/core'
import { CRMLayout, getCrmBase } from '../components/crm'
import { crmApi } from '../services/crmApi'
import type { OpportunityItem, TeamMember, PicklistValue } from '../services/crmApi'
import { authApi } from '../services/authApi'
import { usePicklists } from '../hooks/usePicklists'

// ---------------------------------------------------------------------------
// Pipeline stage helpers — derived from org picklists at render time.
// Opportunities use stage_name directly (no status mapping needed).
// ---------------------------------------------------------------------------

const FALLBACK_STAGES = ['Pending VOB', 'Needs Assessment', 'Approved to Admit', 'Rebook', 'Pending Transport', 'Closed Won', 'Closed']

function buildStageMaps(pipelineValues: PicklistValue[]) {
  if (!pipelineValues.length) {
    return {
      STAGES: FALLBACK_STAGES,
      STAGE_COLORS: {} as Record<string, string>,
      STAGE_BG: {} as Record<string, string>,
    }
  }

  const STAGES = pipelineValues.map(v => v.label)
  const STAGE_COLORS: Record<string, string> = {}
  const STAGE_BG: Record<string, string> = {}

  for (const v of pipelineValues) {
    if (v.color) STAGE_COLORS[v.label] = v.color
    const border = v.metadata_json?.border_color as string | undefined
    if (border) STAGE_BG[v.label] = border
  }

  return { STAGES, STAGE_COLORS, STAGE_BG }
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

const opportunityName = (opp: OpportunityItem) => {
  return opp.name || opp.contact_name || `Opp ${opp.id.slice(0, 8)}`
}

const closeDate = (opp: OpportunityItem) => {
  if (opp.close_date) return new Date(opp.close_date).toLocaleDateString()
  if (!opp.created_at) return '\u2014'
  const d = new Date(opp.created_at)
  d.setDate(d.getDate() + 90)
  return d.toLocaleDateString()
}

const formatAmount = (amount: number | null) => {
  if (!amount) return null
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(amount)
}

/** Compute days since a timestamp (e.g. days in current stage or days since last activity). */
const daysSince = (dateStr: string | null | undefined): number | null => {
  if (!dateStr) return null
  const then = new Date(dateStr).getTime()
  if (isNaN(then)) return null
  const now = Date.now()
  return Math.max(0, Math.floor((now - then) / 86_400_000))
}


/** Lead source icon */
const LeadSourceIcon = ({ source }: { source: string | null }) => {
  const cls = 'w-3 h-3'
  switch ((source || '').toLowerCase()) {
    case 'google ads': return <Globe className={`${cls} text-blue-400`} />
    case 'meta ads': return <Megaphone className={`${cls} text-indigo-400`} />
    case 'referral': return <Users className={`${cls} text-amber-400`} />
    case 'inbound call': return <Phone className={`${cls} text-emerald-400`} />
    case 'website': case 'web form': return <Zap className={`${cls} text-cyan-400`} />
    case 'sms': case 'text': return <MessageSquare className={`${cls} text-violet-400`} />
    default: return <Plus className={`${cls} text-gray-500`} />
  }
}

/** Tiny owner avatar (initials circle) */
const MiniAvatar = ({ name }: { name: string }) => {
  const initials = name
    .split(' ')
    .map(w => w[0])
    .filter(Boolean)
    .slice(0, 2)
    .join('')
    .toUpperCase()

  // deterministic hue from name
  let hash = 0
  for (let i = 0; i < name.length; i++) hash = name.charCodeAt(i) + ((hash << 5) - hash)
  const hue = Math.abs(hash) % 360

  return (
    <div
      className="w-5 h-5 rounded-full flex items-center justify-center text-[8px] font-bold text-white shrink-0"
      style={{ backgroundColor: `hsl(${hue}, 55%, 45%)` }}
      title={name}
    >
      {initials || '?'}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Quick filter types
// ---------------------------------------------------------------------------
type QuickFilter = 'all' | 'mine' | 'overdue' | 'hotlist' | 'no_activity'

// ---------------------------------------------------------------------------
// Stage Summary Bar
// ---------------------------------------------------------------------------
const STAGE_BAR_COLORS = [
  'bg-cyan-500', 'bg-amber-500', 'bg-emerald-500', 'bg-violet-500',
  'bg-rose-500', 'bg-blue-500', 'bg-orange-500',
]

const StageSummaryBar = ({ stages, oppsByStage }: { stages: string[]; oppsByStage: Record<string, OpportunityItem[]> }) => {
  const totalOpps = stages.reduce((sum, s) => sum + (oppsByStage[s]?.length || 0), 0)
  if (totalOpps === 0) return null

  return (
    <div className="mb-3 rounded-lg border border-navy-700/30 bg-navy-800/30 px-4 py-3">
      <div className="flex items-center gap-3 mb-2">
        <span className="text-[10px] uppercase tracking-wider text-gray-500 font-medium">Pipeline Distribution</span>
        <span className="text-[10px] text-gray-500">{totalOpps} total</span>
      </div>
      {/* Stacked bar */}
      <div className="flex h-3 rounded-full overflow-hidden bg-navy-900/60">
        {stages.map((stage, idx) => {
          const count = oppsByStage[stage]?.length || 0
          if (count === 0) return null
          const pct = (count / totalOpps) * 100
          return (
            <div
              key={stage}
              className={`${STAGE_BAR_COLORS[idx % STAGE_BAR_COLORS.length]} transition-all relative group`}
              style={{ width: `${pct}%`, minWidth: count > 0 ? '4px' : 0 }}
              title={`${stage}: ${count}`}
            >
              {/* Tooltip on hover */}
              <div className="absolute bottom-full left-1/2 -translate-x-1/2 mb-1.5 hidden group-hover:block z-10">
                <div className="bg-navy-800 border border-navy-700/60 rounded-md px-2 py-1 text-[10px] text-white whitespace-nowrap shadow-lg">
                  {stage}: {count} ({pct.toFixed(0)}%)
                </div>
              </div>
            </div>
          )
        })}
      </div>
      {/* Legend */}
      <div className="flex flex-wrap gap-x-4 gap-y-1 mt-2">
        {stages.map((stage, idx) => {
          const count = oppsByStage[stage]?.length || 0
          if (count === 0) return null
          return (
            <div key={stage} className="flex items-center gap-1.5">
              <div className={`w-2 h-2 rounded-full ${STAGE_BAR_COLORS[idx % STAGE_BAR_COLORS.length]}`} />
              <span className="text-[10px] text-gray-400">{stage}</span>
              <span className="text-[10px] text-gray-500 font-medium">{count}</span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Kanban Components
// ---------------------------------------------------------------------------

const KanbanColumn = ({
  stage,
  color,
  border,
  children,
  count,
  totalValue,
}: {
  stage: string
  color: string
  border: string
  children: React.ReactNode
  count: number
  totalValue: string | null
}) => {
  const { setNodeRef, isOver } = useDroppable({ id: stage })
  return (
    <div
      ref={setNodeRef}
      className={`flex flex-col min-w-[240px] max-w-[290px] flex-1 rounded-lg border ${border} bg-navy-900/30 transition-colors ${isOver ? 'bg-cyan-500/5 border-cyan-500/40' : ''}`}
    >
      <div className="px-3 py-2.5 border-b border-navy-700/30">
        <div className="flex items-center justify-between">
          <span className={`text-[10px] font-medium px-2 py-0.5 rounded-md border ${color}`}>{stage}</span>
          <span className="text-[10px] text-gray-500 font-medium">{count}</span>
        </div>
        {totalValue && (
          <div className="mt-1 text-[10px] text-gray-500">
            {totalValue}
          </div>
        )}
      </div>
      <div className="flex-1 p-2 space-y-1.5 overflow-y-auto max-h-[calc(100vh-340px)]">
        {children}
      </div>
    </div>
  )
}

const KanbanCard = ({
  opp,
  onClick,
  ownerName,
  daysInStage,
  onCall,
  onAdvance,
  onAssign,
  nextStageName,
}: {
  opp: OpportunityItem
  onClick: () => void
  ownerName: string
  daysInStage: number | null
  onCall: () => void
  onAdvance: () => void
  onAssign: () => void
  nextStageName: string | null
}) => {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id: opp.id })
  const name = opportunityName(opp)
  const amount = formatAmount(opp.amount)

  return (
    <div
      ref={setNodeRef}
      {...listeners}
      {...attributes}
      className={`group rounded-md border border-navy-700/30 bg-navy-800/40 p-2.5 cursor-grab active:cursor-grabbing hover:border-cyan-500/30 transition-all relative ${isDragging ? 'opacity-40' : ''}`}
    >
      {/* Inline quick actions */}
      <div className="absolute top-1.5 right-1.5 hidden group-hover:flex items-center gap-0.5 bg-navy-900/90 rounded-md border border-navy-700/40 px-1 py-0.5 shadow-lg z-10">
        {opp.contact_phone && (
          <button
            onClick={(e) => { e.stopPropagation(); onCall() }}
            onPointerDown={(e) => e.stopPropagation()}
            className="p-1 rounded hover:bg-cyan-500/20 text-gray-400 hover:text-cyan-400 transition-colors"
            title="Call"
          >
            <Phone className="w-3 h-3" />
          </button>
        )}
        {nextStageName && (
          <button
            onClick={(e) => { e.stopPropagation(); onAdvance() }}
            onPointerDown={(e) => e.stopPropagation()}
            className="p-1 rounded hover:bg-amber-500/20 text-gray-400 hover:text-amber-400 transition-colors"
            title={`Advance to ${nextStageName}`}
          >
            <ChevronRight className="w-3 h-3" />
          </button>
        )}
        <button
          onClick={(e) => { e.stopPropagation(); onAssign() }}
          onPointerDown={(e) => e.stopPropagation()}
          className="p-1 rounded hover:bg-violet-500/20 text-gray-400 hover:text-violet-400 transition-colors"
          title="Assign Owner"
        >
          <UserPlus className="w-3 h-3" />
        </button>
      </div>

      {/* Card content */}
      <div className="flex items-start gap-2" onClick={onClick}>
        <div className={`w-2 h-2 rounded-full mt-1 shrink-0 ${opp.is_won ? 'bg-emerald-400' : opp.is_closed ? 'bg-gray-500' : 'bg-cyan-400'}`} />
        <div className="flex-1 min-w-0">
          <p className="text-xs font-medium text-cyan-400 truncate">{name}</p>
          {opp.facility_name && <p className="text-[10px] text-gray-400 truncate mt-0.5">{opp.facility_name}</p>}

          {amount && (
            <p className="text-[10px] text-emerald-400 font-medium mt-0.5">{amount}</p>
          )}

          <div className="flex items-center gap-1.5 mt-1.5 flex-wrap">
            <LeadSourceIcon source={opp.lead_source} />
            {opp.contact_phone && <span className="text-[9px] text-gray-500 truncate">{opp.contact_phone}</span>}
            {opp.is_won && <span className="text-[9px] px-1.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300">Won</span>}
            {opp.probability != null && !opp.is_closed && (
              <span className="text-[9px] text-gray-500">{opp.probability}%</span>
            )}
          </div>

          <div className="flex items-center justify-between mt-1.5">
            {daysInStage !== null && (
              <span className={`text-[9px] flex items-center gap-0.5 ${daysInStage > 14 ? 'text-rose-400' : daysInStage > 7 ? 'text-amber-400' : 'text-gray-500'}`}>
                <Clock className="w-2.5 h-2.5" />
                {daysInStage}d
              </span>
            )}
            {ownerName !== '\u2014' && <MiniAvatar name={ownerName} />}
          </div>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Assign Owner Dropdown (inline)
// ---------------------------------------------------------------------------
const AssignOwnerDropdown = ({
  teamMembers,
  onSelect,
  onClose,
  position,
}: {
  teamMembers: TeamMember[]
  onSelect: (userId: number) => void
  onClose: () => void
  position: { x: number; y: number }
}) => {
  return (
    <div
      className="fixed inset-0 z-[90]"
      onClick={onClose}
    >
      <div
        className="absolute z-[91] w-56 rounded-lg border border-navy-700/50 bg-navy-800 shadow-xl shadow-black/40 py-1 max-h-60 overflow-y-auto"
        style={{ top: position.y, left: position.x }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-3 py-1.5 text-[10px] uppercase tracking-wider text-gray-500 font-medium border-b border-navy-700/30">
          Assign Owner
        </div>
        {teamMembers.length === 0 && (
          <div className="px-3 py-2 text-xs text-gray-500">No team members found</div>
        )}
        {teamMembers.map((m) => {
          const name = [m.first_name, m.last_name].filter(Boolean).join(' ') || m.email
          return (
            <button
              key={m.user_id}
              onClick={() => onSelect(m.user_id)}
              className="w-full px-3 py-1.5 text-left text-xs text-gray-300 hover:bg-navy-700/50 hover:text-white flex items-center gap-2 transition-colors"
            >
              <MiniAvatar name={name} />
              <span className="truncate">{name}</span>
            </button>
          )
        })}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Main Component
// ---------------------------------------------------------------------------

export const Opportunities = () => {
  const navigate = useNavigate()
  const crmBase = getCrmBase()
  const { getOptions } = usePicklists()

  const { STAGES, STAGE_COLORS, STAGE_BG } = useMemo(
    () => buildStageMaps(getOptions('pipeline_stage')),
    [getOptions],
  )

  const [opps, setOpps] = useState<OpportunityItem[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [viewName] = useState('Recently Viewed')
  const [showCreate, setShowCreate] = useState(false)
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)
  const [teamMembers, setTeamMembers] = useState<TeamMember[]>([])
  const [viewMode, setViewMode] = useState<'list' | 'kanban'>('list')
  const [draggedOpp, setDraggedOpp] = useState<OpportunityItem | null>(null)
  const [quickFilter, setQuickFilter] = useState<QuickFilter>('all')
  const [hoveredRow, setHoveredRow] = useState<string | null>(null)
  const [assignDropdown, setAssignDropdown] = useState<{ oppId: string; x: number; y: number } | null>(null)
  const [form, setForm] = useState({
    name: '',
    contact_name: '',
    contact_phone: '',
    contact_email: '',
    facility_name: '',
    lead_source: 'Manual Entry',
    description: '',
  })

  const currentUser = useMemo(() => authApi.getUser(), [])
  const currentUserId = currentUser ? Number(currentUser.id) : null

  const submitCreate = async () => {
    if (!form.name.trim() && !form.contact_name.trim()) {
      setCreateError('Name is required')
      return
    }
    setCreating(true)
    setCreateError(null)
    try {
      const created = await crmApi.createOpportunity({
        name: form.name.trim() || form.contact_name.trim(),
        lead_source: form.lead_source || 'Manual Entry',
        contact_name: form.contact_name.trim() || undefined,
        contact_phone: form.contact_phone.trim() || undefined,
        contact_email: form.contact_email.trim() || undefined,
        facility_name: form.facility_name.trim() || undefined,
        description: form.description.trim() || undefined,
      })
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
        crmApi.getOpportunities({ page: 1, page_size: 200, sort_by: 'created_at', sort_order: 'desc' }),
        crmApi.getTeamMembers().catch(() => [] as TeamMember[]),
      ])
      setOpps(res.opportunities)
      setTotal(res.total)
      setTeamMembers(team)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    fetchData()
  }, [])

  // Quick-filter logic
  const quickFiltered = useMemo(() => {
    switch (quickFilter) {
      case 'mine':
        if (!currentUserId) return opps
        return opps.filter(o => o.owner_user_id === currentUserId)
      case 'overdue': {
        const now = Date.now()
        return opps.filter(o => o.close_date && new Date(o.close_date).getTime() < now && !o.is_closed)
      }
      case 'hotlist':
        return opps.filter(o => o.is_won)
      case 'no_activity':
        return opps.filter(o => {
          const days = daysSince(o.updated_at)
          return days === null || days >= 7
        })
      default:
        return opps
    }
  }, [opps, quickFilter, currentUserId])

  const filtered = useMemo(() => {
    if (!search.trim()) return quickFiltered
    const q = search.toLowerCase()
    return quickFiltered.filter(
      (o) =>
        opportunityName(o).toLowerCase().includes(q) ||
        (o.facility_name || '').toLowerCase().includes(q) ||
        (o.contact_email || '').toLowerCase().includes(q),
    )
  }, [quickFiltered, search])

  const ownerNameFn = useCallback((opp: OpportunityItem) => {
    if (!opp.owner_user_id) return '\u2014'
    const member = teamMembers.find((m) => m.user_id === opp.owner_user_id)
    if (!member) return `User #${opp.owner_user_id}`
    return [member.first_name, member.last_name].filter(Boolean).join(' ') || member.email
  }, [teamMembers])

  const toggleRow = (id: string) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }
  const toggleAll = () => {
    if (selected.size === filtered.length) setSelected(new Set())
    else setSelected(new Set(filtered.map((o) => o.id)))
  }

  // Kanban helpers
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 5 } }))

  const oppsByStage = useMemo(() => {
    const map: Record<string, OpportunityItem[]> = {}
    for (const s of STAGES) map[s] = []
    for (const opp of filtered) {
      const stage = opp.stage_name || STAGES[0] || 'Pending VOB'
      if (map[stage]) {
        map[stage].push(opp)
      } else {
        // stage not in picklist (imported with a different name) — put in first column
        if (STAGES[0]) {
          map[STAGES[0]].push(opp)
        }
      }
    }
    return map
  }, [filtered, STAGES])

  const stageMetric = useCallback((stage: string): string | null => {
    const stageOpps = oppsByStage[stage] || []
    if (stageOpps.length === 0) return null
    const totalAmt = stageOpps.reduce((sum, o) => sum + (o.amount || 0), 0)
    const wonCount = stageOpps.filter(o => o.is_won).length
    const parts: string[] = []
    if (totalAmt > 0) parts.push(formatAmount(totalAmt) || '')
    if (wonCount > 0) parts.push(`${wonCount} won`)
    return parts.length > 0 ? parts.join(' \u00b7 ') : null
  }, [oppsByStage])

  const getNextStage = useCallback((currentStage: string): string | null => {
    const idx = STAGES.indexOf(currentStage)
    if (idx < 0 || idx >= STAGES.length - 1) return null
    return STAGES[idx + 1]
  }, [STAGES])

  const handleDragStart = (e: DragStartEvent) => {
    const opp = filtered.find((o) => o.id === e.active.id)
    setDraggedOpp(opp || null)
  }

  const handleDragEnd = async (e: DragEndEvent) => {
    setDraggedOpp(null)
    const { active, over } = e
    if (!over) return
    const newStage = over.id as string
    const oppId = active.id as string
    const opp = opps.find((o) => o.id === oppId)
    if (!opp || opp.stage_name === newStage) return

    setOpps((prev) => prev.map((o) => o.id === oppId ? { ...o, stage_name: newStage } : o))
    try {
      await crmApi.updateOpportunity(oppId, { stage_name: newStage })
    } catch (err) {
      console.error('Failed to update stage', err)
      setOpps((prev) => prev.map((o) => o.id === oppId ? { ...o, stage_name: opp.stage_name } : o))
    }
  }

  const handleQuickCall = (opp: OpportunityItem) => {
    if (opp.contact_phone) window.open(`tel:${opp.contact_phone}`, '_self')
  }

  const handleAdvanceStage = async (opp: OpportunityItem) => {
    const currentStage = opp.stage_name || STAGES[0] || ''
    const nextStage = getNextStage(currentStage)
    if (!nextStage) return

    setOpps((prev) => prev.map((o) => o.id === opp.id ? { ...o, stage_name: nextStage } : o))
    try {
      await crmApi.updateOpportunity(opp.id, { stage_name: nextStage })
    } catch (err) {
      console.error('Failed to advance stage', err)
      setOpps((prev) => prev.map((o) => o.id === opp.id ? { ...o, stage_name: opp.stage_name } : o))
    }
  }

  const handleAssignOwner = async (oppId: string, userId: number) => {
    setAssignDropdown(null)
    const opp = opps.find(o => o.id === oppId)
    if (!opp) return

    setOpps((prev) => prev.map((o) => o.id === oppId ? { ...o, owner_user_id: userId } : o))
    try {
      await crmApi.updateOpportunity(oppId, { owner_user_id: userId })
    } catch (err) {
      console.error('Failed to assign owner', err)
      setOpps((prev) => prev.map((o) => o.id === oppId ? { ...o, owner_user_id: opp.owner_user_id } : o))
    }
  }

  // Quick filter counts
  const filterCounts = useMemo(() => {
    const now = Date.now()
    return {
      all: opps.length,
      mine: currentUserId ? opps.filter(o => o.owner_user_id === currentUserId).length : 0,
      overdue: opps.filter(o => o.close_date && new Date(o.close_date).getTime() < now && !o.is_closed).length,
      hotlist: opps.filter(o => o.is_won).length,
      no_activity: opps.filter(o => { const d = daysSince(o.updated_at); return d === null || d >= 7 }).length,
    }
  }, [opps, currentUserId])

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
                className="px-3.5 py-1.5 rounded-full bg-navy-700/40 border border-navy-700/40 text-gray-300 hover:bg-navy-700/60 hover:text-white text-xs font-medium flex items-center gap-1.5 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                title="Bulk actions coming soon"
              >
                <Tag className="w-4 h-4" /> Actions
              </button>
            </div>
          </div>

          {/* Quick filter pills */}
          <div className="px-5 py-2 flex items-center gap-2 border-b border-navy-700/30 overflow-x-auto">
            <span className="text-[10px] uppercase tracking-wider text-gray-500 font-medium mr-1">Quick Filters</span>
            {([
              { key: 'all' as QuickFilter, label: 'All', icon: LayoutGrid, count: filterCounts.all },
              { key: 'mine' as QuickFilter, label: 'My Opps', icon: Users, count: filterCounts.mine },
              { key: 'overdue' as QuickFilter, label: 'Overdue', icon: Clock, count: filterCounts.overdue },
              { key: 'hotlist' as QuickFilter, label: 'Hotlist', icon: Flame, count: filterCounts.hotlist },
              { key: 'no_activity' as QuickFilter, label: 'No Activity', icon: Moon, count: filterCounts.no_activity },
            ]).map(({ key, label, icon: Icon, count }) => (
              <button
                key={key}
                onClick={() => setQuickFilter(key)}
                className={`flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-medium border transition-colors whitespace-nowrap ${
                  quickFilter === key
                    ? 'bg-cyan-500/15 border-cyan-500/40 text-cyan-300'
                    : 'bg-navy-900/30 border-navy-700/30 text-gray-400 hover:text-white hover:border-navy-600/50'
                }`}
              >
                <Icon className="w-3 h-3" />
                {label}
                {count > 0 && (
                  <span className={`text-[10px] ${quickFilter === key ? 'text-cyan-400' : 'text-gray-500'}`}>
                    {count}
                  </span>
                )}
              </button>
            ))}
          </div>

          {/* Toolbar: total count + search + view controls */}
          <div className="px-5 py-2.5 flex items-center justify-between text-xs text-gray-400 border-b border-navy-700/30">
            <span>
              {total}+ items \u00b7 Updated a few seconds ago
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
                    <th className="px-4 py-2.5 text-left font-medium">Amount</th>
                    <th className="px-4 py-2.5 text-left font-medium">Close Date</th>
                    <th className="px-4 py-2.5 text-left font-medium">Owner</th>
                    <th className="px-4 py-2.5 text-left font-medium">Source</th>
                    <th className="px-3 py-2.5 w-10"></th>
                  </tr>
                </thead>
                <tbody>
                  {loading && (
                    <tr>
                      <td colSpan={10} className="px-4 py-12 text-center text-cyan-400 animate-pulse">
                        Loading opportunities...
                      </td>
                    </tr>
                  )}
                  {!loading && filtered.length === 0 && (
                    <tr>
                      <td colSpan={10} className="px-4 py-12 text-center text-gray-500">
                        No opportunities match your search.
                      </td>
                    </tr>
                  )}
                  {!loading &&
                    filtered.map((opp, i) => {
                      const stage = opp.stage_name || STAGES[0] || 'Pending VOB'
                      const stageColor = STAGE_COLORS[stage] || 'bg-gray-500/15 text-gray-300 border-gray-500/30'
                      const isSelected = selected.has(opp.id)
                      const isHovered = hoveredRow === opp.id
                      const lastActDays = daysSince(opp.updated_at)
                      const amount = formatAmount(opp.amount)
                      const ownerName = ownerNameFn(opp)

                      return (
                        <tr
                          key={opp.id}
                          className={`border-b border-navy-700/30 transition-colors ${
                            isSelected
                              ? 'bg-cyan-500/10'
                              : i % 2 === 0
                              ? 'bg-transparent'
                              : 'bg-navy-800/15'
                          } hover:bg-navy-700/30`}
                          onMouseEnter={() => setHoveredRow(opp.id)}
                          onMouseLeave={() => setHoveredRow(null)}
                        >
                          <td className="px-3 py-2.5 text-center">
                            <input
                              type="checkbox"
                              checked={isSelected}
                              onChange={() => toggleRow(opp.id)}
                              className="accent-cyan-500"
                            />
                          </td>
                          <td className="px-3 py-2.5 text-gray-500 text-xs">{i + 1}</td>
                          <td className="px-4 py-2.5">
                            <div className="flex items-center gap-2">
                              <div className={`w-2 h-2 rounded-full shrink-0 ${opp.is_won ? 'bg-emerald-400' : opp.is_closed ? 'bg-gray-500' : 'bg-cyan-400'}`} />
                              <button
                                onClick={() => navigate(`${crmBase}/opportunities/${opp.id}`)}
                                className="text-cyan-400 hover:text-cyan-300 hover:underline font-medium text-left truncate"
                              >
                                {opportunityName(opp)}
                              </button>
                              {opp.is_won && <Trophy className="w-3 h-3 text-emerald-400 shrink-0" />}
                            </div>
                            {/* Hover detail preview strip */}
                            {isHovered && (
                              <div className="flex items-center gap-3 mt-1 text-[10px] text-gray-500 animate-in fade-in">
                                {opp.contact_phone && (
                                  <span className="flex items-center gap-1">
                                    <Phone className="w-2.5 h-2.5" />
                                    {opp.contact_phone}
                                  </span>
                                )}
                                {opp.description && (
                                  <span className="italic truncate max-w-[120px]">{opp.description}</span>
                                )}
                                {lastActDays !== null && (
                                  <span className={`flex items-center gap-0.5 ${lastActDays > 7 ? 'text-amber-400' : ''}`}>
                                    <Activity className="w-2.5 h-2.5" />
                                    {lastActDays === 0 ? 'Today' : `${lastActDays}d ago`}
                                  </span>
                                )}
                              </div>
                            )}
                          </td>
                          <td className="px-4 py-2.5 text-gray-300 truncate max-w-[160px]">
                            {opp.facility_name || '\u2014'}
                          </td>
                          <td className="px-4 py-2.5">
                            <span className={`inline-block px-2 py-0.5 rounded-full text-xs font-medium border ${stageColor}`}>
                              {stage}
                            </span>
                          </td>
                          <td className="px-4 py-2.5 text-emerald-400 font-medium text-xs">
                            {amount || '\u2014'}
                          </td>
                          <td className="px-4 py-2.5 text-gray-300">{closeDate(opp)}</td>
                          <td className="px-4 py-2.5">
                            <div className="flex items-center gap-1.5">
                              {ownerName !== '\u2014' && <MiniAvatar name={ownerName} />}
                              <span className="text-cyan-400 text-xs">{ownerName}</span>
                            </div>
                          </td>
                          <td className="px-4 py-2.5">
                            <div className="flex items-center gap-1.5">
                              <LeadSourceIcon source={opp.lead_source} />
                              {opp.is_won && <span className="text-[9px] px-1.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300">Won</span>}
                            </div>
                          </td>
                          <td className="px-3 py-2.5 text-center">
                            <button
                              onClick={() => navigate(`${crmBase}/opportunities/${opp.id}`)}
                              className="text-gray-400 hover:text-white"
                            >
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
              <div className="text-center py-12 text-cyan-400 animate-pulse">Loading pipeline...</div>
            ) : (
              <>
                {/* Stage summary bar */}
                <StageSummaryBar stages={STAGES} oppsByStage={oppsByStage} />

                <DndContext sensors={sensors} collisionDetection={closestCenter} onDragStart={handleDragStart} onDragEnd={handleDragEnd}>
                  <div className="flex gap-3 overflow-x-auto pb-4">
                    {STAGES.map((stage) => {
                      const currentStageOpps = oppsByStage[stage] || []
                      return (
                        <KanbanColumn
                          key={stage}
                          stage={stage}
                          count={currentStageOpps.length}
                          totalValue={stageMetric(stage)}
                          color={STAGE_COLORS[stage] || 'bg-gray-500/15 text-gray-300 border-gray-500/30'}
                          border={STAGE_BG[stage] || 'border-navy-700/50'}
                        >
                          {currentStageOpps.slice(0, 50).map((opp) => {
                            const daysInStage = daysSince(opp.updated_at || opp.created_at)
                            const nextStage = getNextStage(stage)
                            return (
                              <KanbanCard
                                key={opp.id}
                                opp={opp}
                                ownerName={ownerNameFn(opp)}
                                daysInStage={daysInStage}
                                nextStageName={nextStage}
                                onClick={() => navigate(`${crmBase}/opportunities/${opp.id}`)}
                                onCall={() => handleQuickCall(opp)}
                                onAdvance={() => handleAdvanceStage(opp)}
                                onAssign={() => {
                                  setAssignDropdown({ oppId: opp.id, x: window.innerWidth / 2 - 112, y: window.innerHeight / 2 - 100 })
                                }}
                              />
                            )
                          })}
                          {currentStageOpps.length === 0 && (
                            <p className="text-[10px] text-gray-600 text-center py-4">Drop here</p>
                          )}
                        </KanbanColumn>
                      )
                    })}
                  </div>
                  <DragOverlay>
                    {draggedOpp && (
                      <div className="rounded-md border border-cyan-500/40 bg-navy-800/50 p-2.5 shadow-xl shadow-cyan-500/15 w-[240px]">
                        <div className="flex items-center gap-2">
                          <div className={`w-2 h-2 rounded-full shrink-0 ${draggedOpp.is_won ? 'bg-emerald-400' : draggedOpp.is_closed ? 'bg-gray-500' : 'bg-cyan-400'}`} />
                          <p className="text-xs font-medium text-cyan-400 truncate">{opportunityName(draggedOpp)}</p>
                        </div>
                        {draggedOpp.facility_name && <p className="text-[10px] text-gray-400 truncate mt-0.5 ml-4">{draggedOpp.facility_name}</p>}
                      </div>
                    )}
                  </DragOverlay>
                </DndContext>
              </>
            )}
          </div>
        )}
      </div>

      {/* Assign Owner Dropdown */}
      {assignDropdown && (
        <AssignOwnerDropdown
          teamMembers={teamMembers}
          position={{ x: assignDropdown.x, y: assignDropdown.y }}
          onSelect={(userId) => handleAssignOwner(assignDropdown.oppId, userId)}
          onClose={() => setAssignDropdown(null)}
        />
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
                  Opportunity Name <span className="text-rose-400">*</span>
                </label>
                <input
                  autoFocus
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  placeholder="e.g. Otis Terry — Detox Admit"
                  className="mt-1 w-full px-3 py-2 rounded-lg bg-navy-900/50 border border-navy-700/30 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-cyan-500/40 focus:ring-2 focus:ring-cyan-500/50 transition-all"
                />
              </div>
              <div>
                <label className="text-[11px] uppercase tracking-wider text-gray-400">Contact Name</label>
                <input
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
                <label className="text-[11px] uppercase tracking-wider text-gray-400">Description</label>
                <textarea
                  value={form.description}
                  onChange={(e) => setForm({ ...form, description: e.target.value })}
                  rows={2}
                  placeholder="Initial context, notes, etc."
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
                {creating ? 'Creating...' : (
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
