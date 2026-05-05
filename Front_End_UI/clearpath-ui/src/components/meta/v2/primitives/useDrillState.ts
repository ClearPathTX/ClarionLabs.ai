/**
 * Centralized drill-state hook.
 *
 * Every drill-down across the Meta Ads dashboard reads from and writes to
 * the URL's search params. This hook abstracts that surface so panels
 * never have to think about param names or `setSearchParams` semantics
 * directly. The result: refresh-safe drill state, shareable URLs, and a
 * single place to change drill-state names if we ever do.
 *
 * Naming convention:
 *   - `focus_<kind>=<id>`    selects a single row that the kind's home tab
 *                             should scroll-to + highlight
 *   - `expanded_<kind>=<comma-list>` expand-rows in a cascade table
 *   - `drill=<kind>:<id>`    open the detail drawer for a specific row
 *   - `drill=lead-status:<status>` open the leads-by-status drawer
 *
 * Tabs that own a kind ALSO consume `focus_<kind>` so cross-tab drill
 * navigation lands in a useful place. For example clicking a campaign
 * row on the Overview tab sets `?tab=campaigns&focus_campaign=X`; the
 * Campaigns tab then expands and scrolls to that campaign on mount.
 */
import { useCallback, useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'

/** Kinds we know how to drill into. */
export type DrillKind = 'campaign' | 'adset' | 'ad' | 'state' | 'dma' | 'interest' | 'radius'

/** Detail-drawer targets. `lead-status` is a special case keyed by status enum. */
export type DrillTarget =
  | { kind: 'state'; id: string }
  | { kind: 'dma'; id: string }
  | { kind: 'interest'; id: string }
  | { kind: 'adset'; id: string }
  | { kind: 'lead-status'; status: string }

interface DrillState {
  /** Scroll-to + highlight focus, per kind. */
  focus: {
    campaign: string | null
    adset: string | null
    ad: string | null
  }
  /** Sets of expanded ids, per kind, for in-place cascade tables. */
  expanded: {
    campaigns: Set<string>
    adsets: Set<string>
  }
  /** Currently-open detail drawer, if any. */
  drawer: DrillTarget | null
}

interface DrillActions {
  /** Set the focus for a kind. Pass null to clear. Optionally switch tabs. */
  focusOn: (
    kind: 'campaign' | 'adset' | 'ad',
    id: string | null,
    opts?: { switchTab?: 'overview' | 'campaigns' | 'ad-sets' | 'ads' | 'audiences' | 'leads' },
  ) => void
  /** Toggle a row in a cascade table's expanded set. */
  toggleExpand: (kind: 'campaigns' | 'adsets', id: string) => void
  /** Whether a row is currently expanded. */
  isExpanded: (kind: 'campaigns' | 'adsets', id: string) => boolean
  /** Open the detail drawer for a target. Closes any other drawer. */
  openDrawer: (target: DrillTarget) => void
  closeDrawer: () => void
  /** Imperative reset — clear ALL drill state but keep filters (account / days / etc). */
  resetDrillState: () => void
}

const DRILL_KEYS = [
  'focus_campaign',
  'focus_adset',
  'focus_ad',
  'expanded_campaigns',
  'expanded_adsets',
  'drill',
] as const

const parseSet = (raw: string | null): Set<string> => {
  if (!raw) return new Set()
  return new Set(raw.split(',').filter(Boolean))
}

const writeSet = (s: Set<string>): string | null =>
  s.size === 0 ? null : Array.from(s).join(',')

const parseDrawer = (raw: string | null): DrillTarget | null => {
  if (!raw) return null
  const colon = raw.indexOf(':')
  if (colon < 0) return null
  const kind = raw.slice(0, colon)
  const rest = raw.slice(colon + 1)
  if (kind === 'state' || kind === 'dma' || kind === 'interest' || kind === 'adset') {
    return { kind, id: rest }
  }
  if (kind === 'lead-status') {
    return { kind: 'lead-status', status: rest }
  }
  return null
}

const writeDrawer = (t: DrillTarget): string => {
  if (t.kind === 'lead-status') return `lead-status:${t.status}`
  return `${t.kind}:${t.id}`
}

export function useDrillState(): DrillState & DrillActions {
  const [searchParams, setSearchParams] = useSearchParams()

  const state: DrillState = useMemo(
    () => ({
      focus: {
        campaign: searchParams.get('focus_campaign'),
        adset: searchParams.get('focus_adset'),
        ad: searchParams.get('focus_ad'),
      },
      expanded: {
        campaigns: parseSet(searchParams.get('expanded_campaigns')),
        adsets: parseSet(searchParams.get('expanded_adsets')),
      },
      drawer: parseDrawer(searchParams.get('drill')),
    }),
    [searchParams],
  )

  const setParams = useCallback(
    (patch: Record<string, string | null>) => {
      const next = new URLSearchParams(searchParams)
      for (const [k, v] of Object.entries(patch)) {
        if (v === null || v === '') next.delete(k)
        else next.set(k, v)
      }
      setSearchParams(next, { replace: false })
    },
    [searchParams, setSearchParams],
  )

  const focusOn: DrillActions['focusOn'] = useCallback(
    (kind, id, opts) => {
      const key = kind === 'campaign' ? 'focus_campaign' : kind === 'adset' ? 'focus_adset' : 'focus_ad'
      const patch: Record<string, string | null> = { [key]: id }
      if (opts?.switchTab) patch.tab = opts.switchTab
      setParams(patch)
    },
    [setParams],
  )

  const toggleExpand: DrillActions['toggleExpand'] = useCallback(
    (kind, id) => {
      const key = kind === 'campaigns' ? 'expanded_campaigns' : 'expanded_adsets'
      const current = parseSet(searchParams.get(key))
      if (current.has(id)) current.delete(id)
      else current.add(id)
      setParams({ [key]: writeSet(current) })
    },
    [searchParams, setParams],
  )

  const isExpanded: DrillActions['isExpanded'] = useCallback(
    (kind, id) => state.expanded[kind].has(id),
    [state.expanded],
  )

  const openDrawer: DrillActions['openDrawer'] = useCallback(
    target => setParams({ drill: writeDrawer(target) }),
    [setParams],
  )

  const closeDrawer: DrillActions['closeDrawer'] = useCallback(
    () => setParams({ drill: null }),
    [setParams],
  )

  const resetDrillState: DrillActions['resetDrillState'] = useCallback(() => {
    const patch: Record<string, string | null> = {}
    for (const k of DRILL_KEYS) patch[k] = null
    setParams(patch)
  }, [setParams])

  return { ...state, focusOn, toggleExpand, isExpanded, openDrawer, closeDrawer, resetDrillState }
}
