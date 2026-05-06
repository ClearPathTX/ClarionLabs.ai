import { useEffect, useMemo, useState, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Search,
  Plus,
  Tag,
  RefreshCw,
  UserSearch,
  ChevronDown,
  Filter,
  List,
  Phone,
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
import { CRMLayout, getCrmBase } from '../components/crm'
import CreateLeadModal from '../components/crm/CreateLeadModal'
import { crmApi } from '../services/crmApi'
import type { OpportunityItem, TeamMember } from '../services/crmApi'
import { authApi } from '../services/authApi'

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

const prospectName = (opp: OpportunityItem) => {
  return opp.name || opp.contact_name || `Prospect ${opp.id.slice(0, 8)}`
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

/** Compute days since a timestamp (e.g. days since last activity). */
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
  const s = (source || '').toLowerCase()
  if (s.startsWith('google ads')) return <Globe className={`${cls} text-blue-400`} />
  if (s === 'meta ads') return <Megaphone className={`${cls} text-indigo-400`} />
  if (s === 'ctm inbound call') return <Phone className={`${cls} text-emerald-400`} />
  if (s === 'referral') return <Users className={`${cls} text-amber-400`} />
  if (s === 'inbound call') return <Phone className={`${cls} text-emerald-400`} />
  if (s === 'website' || s === 'web form') return <Zap className={`${cls} text-cyan-400`} />
  if (s === 'sms' || s === 'text') return <MessageSquare className={`${cls} text-violet-400`} />
  return <Plus className={`${cls} text-gray-500`} />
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

export const Prospects = () => {
  const navigate = useNavigate()
  const crmBase = getCrmBase()

  const [prospects, setProspects] = useState<OpportunityItem[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [viewName] = useState('Recently Viewed')
  const [showCreate, setShowCreate] = useState(false)
  const [teamMembers, setTeamMembers] = useState<TeamMember[]>([])
  const [quickFilter, setQuickFilter] = useState<QuickFilter>('all')
  const [hoveredRow, setHoveredRow] = useState<string | null>(null)
  const [assignDropdown, setAssignDropdown] = useState<{ oppId: string; x: number; y: number } | null>(null)

  const currentUser = useMemo(() => authApi.getUser(), [])
  const currentUserId = currentUser ? Number(currentUser.id) : null

  const fetchData = async () => {
    setLoading(true)
    try {
      const [res, team] = await Promise.all([
        crmApi.getProspects({ page: 1, page_size: 200, sort_by: 'created_at', sort_order: 'desc' }),
        crmApi.getTeamMembers().catch(() => [] as TeamMember[]),
      ])
      setProspects(res.prospects)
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
        if (!currentUserId) return prospects
        return prospects.filter(o => o.owner_user_id === currentUserId)
      case 'overdue': {
        const now = Date.now()
        return prospects.filter(o => o.close_date && new Date(o.close_date).getTime() < now && !o.is_closed)
      }
      case 'hotlist':
        return prospects.filter(o => o.is_won)
      case 'no_activity':
        return prospects.filter(o => {
          const days = daysSince(o.updated_at)
          return days === null || days >= 7
        })
      default:
        return prospects
    }
  }, [prospects, quickFilter, currentUserId])

  const filtered = useMemo(() => {
    if (!search.trim()) return quickFiltered
    const q = search.toLowerCase()
    return quickFiltered.filter(
      (o) =>
        prospectName(o).toLowerCase().includes(q) ||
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

  const handleAssignOwner = async (oppId: string, userId: number) => {
    setAssignDropdown(null)
    const opp = prospects.find(o => o.id === oppId)
    if (!opp) return

    setProspects((prev) => prev.map((o) => o.id === oppId ? { ...o, owner_user_id: userId } : o))
    try {
      await crmApi.updateProspect(oppId, { owner_user_id: userId })
    } catch (err) {
      console.error('Failed to assign owner', err)
      setProspects((prev) => prev.map((o) => o.id === oppId ? { ...o, owner_user_id: opp.owner_user_id } : o))
    }
  }

  // Quick filter counts
  const filterCounts = useMemo(() => {
    const now = Date.now()
    return {
      all: prospects.length,
      mine: currentUserId ? prospects.filter(o => o.owner_user_id === currentUserId).length : 0,
      overdue: prospects.filter(o => o.close_date && new Date(o.close_date).getTime() < now && !o.is_closed).length,
      hotlist: prospects.filter(o => o.is_won).length,
      no_activity: prospects.filter(o => { const d = daysSince(o.updated_at); return d === null || d >= 7 }).length,
    }
  }, [prospects, currentUserId])

  return (
    <CRMLayout>
      <div className="p-6">
        {/* List-view header card */}
        <div className="rounded-t-lg border border-b-0 border-navy-700/40 bg-navy-800/50">
          <div className="px-5 py-3.5 flex items-center justify-between border-b border-navy-700/30">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-lg bg-violet-500/10 flex items-center justify-center">
                <UserSearch className="w-4.5 h-4.5 text-violet-400" />
              </div>
              <div>
                <p className="text-xs text-violet-300 font-medium uppercase tracking-wider">Prospects</p>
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
              { key: 'all' as QuickFilter, label: 'All', icon: List, count: filterCounts.all },
              { key: 'mine' as QuickFilter, label: 'My Prospects', icon: Users, count: filterCounts.mine },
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

          {/* Toolbar: total count + search + controls */}
          <div className="px-5 py-2.5 flex items-center justify-between text-xs text-gray-400 border-b border-navy-700/30">
            <span>
              {total}+ items {'\u00b7'} Updated a few seconds ago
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
                  <th className="px-4 py-2.5 text-left font-medium">Prospect Name</th>
                  <th className="px-4 py-2.5 text-left font-medium">Account</th>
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
                    <td colSpan={9} className="px-4 py-12 text-center text-cyan-400 animate-pulse">
                      Loading prospects...
                    </td>
                  </tr>
                )}
                {!loading && filtered.length === 0 && (
                  <tr>
                    <td colSpan={9} className="px-4 py-12 text-center text-gray-500">
                      No prospects match your search.
                    </td>
                  </tr>
                )}
                {!loading &&
                  filtered.map((opp, i) => {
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
                              onClick={() => navigate(`${crmBase}/prospects/${opp.id}`)}
                              className="text-cyan-400 hover:text-cyan-300 hover:underline font-medium text-left truncate"
                            >
                              {prospectName(opp)}
                            </button>
                            {opp.is_won && <UserSearch className="w-3 h-3 text-emerald-400 shrink-0" />}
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
                            <span className="text-[10px] text-gray-400 truncate max-w-[100px]">{opp.lead_source || '\u2014'}</span>
                            {opp.is_won && <span className="text-[9px] px-1.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300">Won</span>}
                          </div>
                        </td>
                        <td className="px-3 py-2.5 text-center">
                          <button
                            onClick={() => navigate(`${crmBase}/prospects/${opp.id}`)}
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

      {/* New Prospect modal */}
      <CreateLeadModal
        isOpen={showCreate}
        onClose={() => setShowCreate(false)}
        onSuccess={(lead) => {
          setShowCreate(false)
          navigate(`${crmBase}/prospects/${lead.id}`)
        }}
        defaultStatus="prospect"
      />
    </CRMLayout>
  )
}
