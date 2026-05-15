import { useCallback, useEffect, useMemo, useState } from 'react'
import { BillerLayout } from '../../../components/saas/biller/BillerLayout'
import { BillerStatsRow, type BillerStatsFilter } from '../../../components/saas/biller/BillerStatsRow'
import { BillerVOBList, type SortKey } from '../../../components/saas/biller/BillerVOBList'
import { BillerVOBDrawer } from '../../../components/saas/biller/BillerVOBDrawer'
import { billerApi, type BillerStats, type BillerVOBQueueItem } from '../../../services/billerApi'
import { saasApi } from '../../../services/saasApi'

// Translates a clicked stats tile into the status filter list the queue
// query needs. Date-bounded tiles (approved-this-week / denied-this-week)
// rely on the page list being recent enough; tightening them server-side
// is a Phase 2.5 refinement.
const TILE_TO_STATUS: Record<BillerStatsFilter, string[]> = {
  assigned_to_me:     ['sent', 'in_progress'],
  available_to_claim: ['sent'],
  awaiting_manager:   ['pending_approval'],
  approved_this_week: ['approved', 'approved_with_funds'],
  denied_this_week:   ['denied'],
}

/**
 * Biller portal landing page. Stats tiles drive status filters; pill bar
 * + search refine the list further. Clicking a row opens the VOB drawer
 * (Phase 3 implementation; current behavior is a console placeholder).
 */
export const SaaSBillerQueue = () => {
  const [stats, setStats] = useState<BillerStats | null>(null)
  const [tile, setTile] = useState<BillerStatsFilter | null>(null)
  const [statusFilter, setStatusFilter] = useState<string[]>([])
  const [search, setSearch] = useState('')
  const [sort, setSort] = useState<SortKey>('newest')
  const [items, setItems] = useState<BillerVOBQueueItem[]>([])
  const [loadingList, setLoadingList] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [openVobId, setOpenVobId] = useState<string | null>(null)
  const [reloadTick, setReloadTick] = useState(0)

  const currentUserId = useMemo(() => {
    const u = saasApi.getUser()
    return u ? Number(u.user_id) : null
  }, [])

  // ── Stats fetch ────────────────────────────────────────────────────
  const reloadStats = useCallback(() => {
    billerApi
      .getStats()
      .then(setStats)
      .catch((e) => setError(e instanceof Error ? e.message : 'Failed to load stats'))
  }, [])

  useEffect(() => {
    reloadStats()
  }, [reloadStats])

  // ── Queue fetch — re-run whenever filter or sort changes ───────────
  // Default scope is the biller's active work: sent + in_progress. Once a
  // VOB moves to pending_approval it belongs to the manager queue and
  // shouldn't keep cluttering the biller's main view — that's what the
  // "Awaiting Manager" tile is for if they want to follow up.
  const DEFAULT_BILLER_STATUSES = ['sent', 'in_progress']
  useEffect(() => {
    const effectiveStatus = tile
      ? TILE_TO_STATUS[tile]
      : (statusFilter.length > 0 ? statusFilter : DEFAULT_BILLER_STATUSES)
    const params = {
      status: effectiveStatus.length ? effectiveStatus.join(',') : undefined,
      sort_by: sort === 'priority' ? 'file_priority' : 'created_at',
      sort_order: (sort === 'oldest' ? 'asc' : 'desc') as 'asc' | 'desc',
      page_size: 100,
    }
    setLoadingList(true)
    setError(null)
    billerApi
      .getQueue(params)
      .then((res) => setItems(res.vobs))
      .catch((e) => setError(e instanceof Error ? e.message : 'Failed to load queue'))
      .finally(() => setLoadingList(false))
  }, [tile, statusFilter, sort, reloadTick])

  const onTileSelect = (next: BillerStatsFilter | null) => {
    setTile(next)
    // Picking a tile overrides the pill filter to keep the UI honest:
    // the user shouldn't see "Awaiting manager" tile active while the
    // status pill bar still shows different filters.
    if (next) setStatusFilter([])
  }

  const onStatusFilterChange = (next: string[]) => {
    setStatusFilter(next)
    // Engaging a pill clears the tile selection for the same reason.
    if (next.length > 0) setTile(null)
  }

  const handleOpen = (vobId: string) => setOpenVobId(vobId)
  const handleClose = () => setOpenVobId(null)
  const handleCommitted = () => {
    // After any state change inside the drawer, refresh stats + list so the
    // queue and tile counts stay accurate without forcing a page reload.
    reloadStats()
    setReloadTick((t) => t + 1)
  }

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

      <BillerStatsRow stats={stats} active={tile} onSelect={onTileSelect} />

      <div className="mt-6">
        <BillerVOBList
          items={items}
          loading={loadingList}
          search={search}
          onSearchChange={setSearch}
          statusFilter={statusFilter}
          onStatusFilterChange={onStatusFilterChange}
          sort={sort}
          onSortChange={setSort}
          onOpen={handleOpen}
          currentUserId={currentUserId}
        />
      </div>

      <BillerVOBDrawer
        vobId={openVobId}
        onClose={handleClose}
        onCommitted={handleCommitted}
      />
    </BillerLayout>
  )
}

export default SaaSBillerQueue
