import { ClipboardList, FilePlus2, Clock, CheckCircle2, XCircle, type LucideIcon } from 'lucide-react'
import type { BillerStats } from '../../../services/billerApi'

/**
 * The five filter intents available from the stats tiles. The queue page
 * owns the active filter and translates this key into list-query params.
 */
export type BillerStatsFilter =
  | 'assigned_to_me'
  | 'available_to_claim'
  | 'awaiting_manager'
  | 'approved_this_week'
  | 'denied_this_week'

interface TileDef {
  key: BillerStatsFilter
  label: string
  icon: LucideIcon
  accent: string
  activeBg: string
}

const TILES: readonly TileDef[] = [
  { key: 'assigned_to_me',     label: 'Assigned to me',     icon: ClipboardList, accent: 'text-teal-300',    activeBg: 'border-teal-500/60 bg-teal-500/10' },
  { key: 'available_to_claim', label: 'Available to claim', icon: FilePlus2,     accent: 'text-sky-300',     activeBg: 'border-sky-500/60 bg-sky-500/10' },
  { key: 'awaiting_manager',   label: 'Awaiting manager',   icon: Clock,         accent: 'text-amber-300',   activeBg: 'border-amber-500/60 bg-amber-500/10' },
  { key: 'approved_this_week', label: 'Approved this week', icon: CheckCircle2,  accent: 'text-emerald-300', activeBg: 'border-emerald-500/60 bg-emerald-500/10' },
  { key: 'denied_this_week',   label: 'Denied this week',   icon: XCircle,       accent: 'text-rose-300',    activeBg: 'border-rose-500/60 bg-rose-500/10' },
]

interface BillerStatsRowProps {
  stats: BillerStats | null
  active: BillerStatsFilter | null
  onSelect: (filter: BillerStatsFilter | null) => void
}

export const BillerStatsRow = ({ stats, active, onSelect }: BillerStatsRowProps) => (
  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
    {TILES.map(({ key, label, icon: Icon, accent, activeBg }) => {
      const isActive = active === key
      const value = stats?.[key]
      return (
        <button
          key={key}
          type="button"
          onClick={() => onSelect(isActive ? null : key)}
          className={`rounded-lg border p-4 text-left transition focus:outline-none focus:ring-2 focus:ring-teal-500/40 ${
            isActive
              ? activeBg
              : 'border-slate-800 bg-slate-900/60 hover:border-slate-700 hover:bg-slate-900'
          }`}
          aria-pressed={isActive}
        >
          <div className="flex items-center justify-between">
            <span className="text-xs uppercase tracking-wider text-slate-500">{label}</span>
            <Icon className={`h-4 w-4 ${accent}`} />
          </div>
          <div className="mt-2 text-3xl font-semibold text-white">
            {value ?? (stats ? 0 : '—')}
          </div>
        </button>
      )
    })}
  </div>
)
