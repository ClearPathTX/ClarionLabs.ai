/**
 * MetaScope — the single date/account/placement scope object threaded from
 * MetaDashboard through every tab and panel (Epic 12 follow-up refactor).
 *
 * Before this, each panel received a primitive `days: number` and
 * re-assembled `{ account_id, days }` inline at its API call site. Adding any
 * new scope dimension (date range, placement, device, …) meant editing every
 * panel. Now the dashboard builds ONE scope object and panels spread it:
 *
 *     metaAdsApi.getKPIs({ ...scope })
 *     useEffect(() => { … }, [scope, refreshNonce])
 *
 * `scope` is memoized in the dashboard, so it's referentially stable across
 * renders and safe to use directly as a useEffect dependency.
 *
 * The shape is a subset of `MetaApiOptions`, so it spreads straight into any
 * metaAdsApi call. Exactly one of (days) or (start_date + end_date) is set:
 *   - numeric range or 'all'  → days
 *   - 'custom'                → start_date + end_date (days omitted)
 */
import type { MetaApiOptions } from '../../../services/metaAdsApi'

export interface MetaScope {
  /** Ad account id (bare, no act_ prefix), or undefined for "all accounts". */
  account_id?: string
  /** Lookback window in days. Omitted when a custom start/end is set. */
  days?: number
  /** Custom range start (YYYY-MM-DD). Set only in custom mode. */
  start_date?: string
  /** Custom range end (YYYY-MM-DD). Set only in custom mode. */
  end_date?: string
  /** Placement filter sentinel/value; 'all' is dropped by the API layer. */
  placement?: string
  /** Device filter sentinel/value; 'all' is dropped by the API layer. */
  device?: string
}

/** "All time" is sent as an explicit start_date→end_date window rather than a
 *  large `days` value: the Meta API endpoints validate days ≤ 365, but they all
 *  honor an explicit start_date/end_date over the rolling window (meta_api +
 *  dashboard-v2 `_date_range`, and the extensions endpoints). A fixed early
 *  floor safely predates any synced Meta data (earliest ~2024-04). */
export const ALL_TIME_START = '2015-01-01'

export interface BuildMetaScopeArgs {
  accountId?: string
  /** Dropdown selection: '7' | '30' | '90' | 'all' | 'custom'. */
  range: string
  customStart?: string
  customEnd?: string
  placement?: string
  device?: string
  /** Today as YYYY-MM-DD — the upper bound for the "all time" window.
   *  Injected by the caller so this stays pure/testable. */
  today: string
}

/**
 * Resolve the dashboard's raw filter state into a MetaScope.
 * Build this once (memoized) at the dashboard and pass it down.
 */
export function buildMetaScope({
  accountId,
  range,
  customStart,
  customEnd,
  placement,
  device,
  today,
}: BuildMetaScopeArgs): MetaScope {
  const scope: MetaScope = {
    account_id: accountId || undefined,
    placement,
    device,
  }
  if (range === 'custom') {
    if (customStart) scope.start_date = customStart
    if (customEnd) scope.end_date = customEnd
  } else if (range === 'all') {
    // Explicit full-history window — honored over `days` by every endpoint.
    scope.start_date = ALL_TIME_START
    scope.end_date = today
  } else {
    scope.days = Number(range) || 30
  }
  return scope
}

/** Human label for the current window — for panel subtitles ("30 days", etc). */
export function scopeWindowLabel(scope: MetaScope): string {
  if (scope.start_date && scope.end_date) {
    // The all-time floor renders as "all time" rather than a raw 2015 date.
    if (scope.start_date === ALL_TIME_START) return 'all time'
    return `${scope.start_date} → ${scope.end_date}`
  }
  return `${scope.days ?? 30} days`
}

// Compile-time guarantee that MetaScope spreads cleanly into a metaAdsApi call.
const _scopeIsApiOptions: (s: MetaScope) => MetaApiOptions = (s) => s
void _scopeIsApiOptions
