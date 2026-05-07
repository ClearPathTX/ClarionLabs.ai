import type { GoogleAdsApiOptions } from '../../../../services/googleAdsDashboardApi'

export interface PanelScope {
  customerId: string
  campaignId: string
  adGroupId?: string
  adId?: string
  days: string  // '7' | '30' | '90' | 'custom'
  startDate: string
  endDate: string
}

/* Build the API options object from the panel's scope. Keeps every panel
 * consistent on how custom date ranges vs. day-count windows are sent. */
export const buildOptions = (scope: PanelScope): GoogleAdsApiOptions => {
  const opts: GoogleAdsApiOptions = {}
  if (scope.days === 'custom' && scope.startDate && scope.endDate) {
    opts.start_date = scope.startDate
    opts.end_date = scope.endDate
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

/* For drill-down link query strings: preserves the customer + date scope. */
export const buildDrillQuery = (scope: PanelScope): string => {
  const p = new URLSearchParams()
  if (scope.customerId) p.set('customer_id', scope.customerId)
  if (scope.days === 'custom' && scope.startDate && scope.endDate) {
    p.set('start_date', scope.startDate)
    p.set('end_date', scope.endDate)
  } else {
    p.set('days', scope.days || '30')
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
