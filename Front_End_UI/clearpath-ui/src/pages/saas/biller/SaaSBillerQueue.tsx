import { useEffect, useState } from 'react'
import { ClipboardList, FilePlus2, Clock, CheckCircle2, XCircle } from 'lucide-react'
import { BillerLayout } from '../../../components/saas/biller/BillerLayout'
import { billerApi, type BillerStats } from '../../../services/billerApi'

const TILE_DEFS = [
  { key: 'assigned_to_me',     label: 'Assigned to me',      icon: ClipboardList, accent: 'text-teal-300' },
  { key: 'available_to_claim', label: 'Available to claim',  icon: FilePlus2,     accent: 'text-sky-300'  },
  { key: 'awaiting_manager',   label: 'Awaiting manager',    icon: Clock,         accent: 'text-amber-300'},
  { key: 'approved_this_week', label: 'Approved this week',  icon: CheckCircle2,  accent: 'text-emerald-300'},
  { key: 'denied_this_week',   label: 'Denied this week',    icon: XCircle,       accent: 'text-rose-300' },
] as const

/**
 * Biller portal landing page — VOB queue with stats tiles + list.
 *
 * Phase 1: stats tiles render against /vob-records/biller-stats. List is
 * a placeholder until Phase 2 brings the filter bar + virtualized rows.
 */
export const SaaSBillerQueue = () => {
  const [stats, setStats] = useState<BillerStats | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    billerApi.getStats()
      .then(setStats)
      .catch((e) => setError(e instanceof Error ? e.message : 'Failed to load stats'))
  }, [])

  return (
    <BillerLayout>
      <div className="mb-6">
        <h1 className="text-2xl font-semibold text-white">VOB Queue</h1>
        <p className="mt-1 text-sm text-slate-400">
          Claim unassigned VOBs, verify benefits, submit for manager approval.
        </p>
      </div>

      {error && (
        <div className="mb-4 rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm text-rose-300">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {TILE_DEFS.map(({ key, label, icon: Icon, accent }) => {
          const value = stats?.[key]
          return (
            <div
              key={key}
              className="rounded-lg border border-slate-800 bg-slate-900/60 p-4"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs uppercase tracking-wider text-slate-500">{label}</span>
                <Icon className={`h-4 w-4 ${accent}`} />
              </div>
              <div className="mt-2 text-3xl font-semibold text-white">
                {value ?? (stats ? 0 : '—')}
              </div>
            </div>
          )
        })}
      </div>

      <div className="mt-6 rounded-lg border border-slate-800 bg-slate-900/60 p-8 text-center text-sm text-slate-500">
        Queue list lands in Phase 2. Tiles are wired and live.
      </div>
    </BillerLayout>
  )
}

export default SaaSBillerQueue
