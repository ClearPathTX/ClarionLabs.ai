import type { GoogleAdsApiOptions } from '../../../../services/googleAdsDashboardApi'

export interface PanelScope {
  customerId: string
  campaignId: string
  adGroupId?: string
  adId?: string
  days: string  // '7' | '30' | '90' | 'all' | 'custom'
  startDate: string
  endDate: string
}

// 'All time' sentinel — anchored well before any plausible Google Ads data
// (Google Ads launched 2000-10-23). Backend resolve_date_range requires both
// start_date and end_date to bypass the days-default branch.
const ALL_TIME_START = '2000-01-01'
const todayYmd = (): string => new Date().toISOString().slice(0, 10)

/* Build the API options object from the panel's scope. Keeps every panel
 * consistent on how custom date ranges vs. day-count windows are sent. */
export const buildOptions = (scope: PanelScope): GoogleAdsApiOptions => {
  const opts: GoogleAdsApiOptions = {}
  if (scope.days === 'custom' && scope.startDate && scope.endDate) {
    opts.start_date = scope.startDate
    opts.end_date = scope.endDate
  } else if (scope.days === 'all') {
    opts.start_date = ALL_TIME_START
    opts.end_date = todayYmd()
  } else {
    const n = Number(scope.days) || 30
    opts.days = n
  }
  if (scope.customerId) opts.customer_id = scope.customerId
  if (scope.campaignId) opts.campaign_id = scope.campaignId
  if (scope.adGroupId) opts.ad_group_id = scope.adGroupId
  if (scope.adId) opts.ad_id = scope.adId
  return opts
}

/* For drill-down link query strings: preserves the customer + date scope.
 *
 * Epic 12 Phase C — also carries the per-view facility filter (`?facility=`)
 * into the detail page so a facility-scoped drill-in stays scoped. The
 * detail pages read the param via apiFetch's X-Facility-Id auto-attach, so
 * preserving the URL param is all that's needed. Sniffs the live URL (same
 * approach as getDashboardBasePath) rather than threading a prop through
 * every panel. */
export const buildDrillQuery = (scope: PanelScope): string => {
  const p = new URLSearchParams()
  if (scope.customerId) p.set('customer_id', scope.customerId)
  if (scope.days === 'custom' && scope.startDate && scope.endDate) {
    p.set('start_date', scope.startDate)
    p.set('end_date', scope.endDate)
  } else if (scope.days === 'all') {
    p.set('days', 'all')
  } else {
    p.set('days', scope.days || '30')
  }
  if (typeof window !== 'undefined') {
    const facility = new URLSearchParams(window.location.search).get('facility')
    if (facility) p.set('facility', facility)
  }
  return p.toString()
}

export interface PanelProps extends PanelScope {
  refreshNonce?: number
}

/* The dashboard is mounted at two paths: `/google-ads-dashboard` (internal
 * users) and `/saas/analytics` (SaaS users). Drill links must stay on the
 * same auth context — internal users navigating to a `/saas/analytics/...`
 * URL would hit SaaSProtectedRoute and bounce, and vice versa. We sniff the
 * current pathname rather than threading a prop through every panel. */
export const getDashboardBasePath = (): string => {
  if (typeof window === 'undefined') return '/google-ads-dashboard'
  return window.location.pathname.startsWith('/saas/analytics')
    ? '/saas/analytics'
    : '/google-ads-dashboard'
}
