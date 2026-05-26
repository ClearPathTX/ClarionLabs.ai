import { useEffect, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import {
  googleAdsDashboardApi,
  type GoogleAdsAccount,
  type GoogleAdsCampaignOption,
} from '../../../../services/googleAdsDashboardApi'
import { useCurrentFacility } from '../../../../context/FacilityContext'

interface GAFiltersProps {
  customerId: string
  campaignId: string
  days: string  // '7' | '30' | '90' | 'custom'
  startDate: string
  endDate: string
  onCustomerChange: (v: string) => void
  onCampaignChange: (v: string) => void
  onDaysChange: (v: string) => void
  onStartDateChange: (v: string) => void
  onEndDateChange: (v: string) => void
  onRefresh: () => void
}

const DATE_OPTIONS = [
  { value: '7', label: 'Last 7 days' },
  { value: '30', label: 'Last 30 days' },
  { value: '90', label: 'Last 90 days' },
  { value: 'all', label: 'All time' },
  { value: 'custom', label: 'Custom range' },
]

const fmtCurrency = (n: number): string =>
  n >= 10_000
    ? `$${(n / 1000).toFixed(1)}K`
    : `$${n.toLocaleString(undefined, { maximumFractionDigits: 0 })}`

export const GAFilters = ({
  customerId,
  campaignId,
  days,
  startDate,
  endDate,
  onCustomerChange,
  onCampaignChange,
  onDaysChange,
  onStartDateChange,
  onEndDateChange,
  onRefresh,
}: GAFiltersProps) => {
  const [accounts, setAccounts] = useState<GoogleAdsAccount[]>([])
  const [campaigns, setCampaigns] = useState<GoogleAdsCampaignOption[]>([])
  const [accountsLoading, setAccountsLoading] = useState(true)
  // Epic 12 Phase 3.9 — the backend already restricts /accounts to the
  // current facility. "All accounts" only makes sense in all-facilities
  // mode (org admin with X-Facility-Id: all).
  const { currentFacility, isOrgAdmin } = useCurrentFacility()
  const inAllFacilitiesMode = currentFacility === null && isOrgAdmin

  useEffect(() => {
    let cancelled = false
    setAccountsLoading(true)
    googleAdsDashboardApi
      .getAccounts()
      .then(a => {
        if (cancelled) return
        setAccounts(a)
      })
      .catch(err => {
        if (!cancelled) console.error('Failed to load Google Ads accounts', err)
      })
      .finally(() => {
        if (!cancelled) setAccountsLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    googleAdsDashboardApi
      .getCampaigns({ customer_id: customerId || undefined })
      .then(c => {
        if (!cancelled) setCampaigns(c)
      })
      .catch(err => {
        if (!cancelled) console.error('Failed to load campaigns', err)
      })
    return () => {
      cancelled = true
    }
  }, [customerId])

  const isCustom = days === 'custom'

  return (
    <div className="gads-filters">
      <select
        className="gads-pill-select"
        value={customerId}
        onChange={e => onCustomerChange(e.target.value)}
        aria-label="Google Ads account"
      >
        {inAllFacilitiesMode && (
          <option value="">
            {accountsLoading ? 'Loading accounts…' : 'All accounts'}
          </option>
        )}
        {!inAllFacilitiesMode && accountsLoading && (
          <option value="">Loading accounts…</option>
        )}
        {accounts.map(a => (
          <option key={a.customer_id} value={a.customer_id}>
            {a.customer_id} · {a.campaign_count} campaigns · {fmtCurrency(a.total_spend)}
          </option>
        ))}
      </select>

      <select
        className="gads-pill-select"
        value={campaignId}
        onChange={e => onCampaignChange(e.target.value)}
        aria-label="Campaign filter"
      >
        <option value="">All campaigns</option>
        {campaigns.map(c => (
          <option key={c.campaign_id} value={c.campaign_id}>
            {c.campaign_name}
          </option>
        ))}
      </select>

      <select
        className="gads-pill-select"
        value={days}
        onChange={e => onDaysChange(e.target.value)}
        aria-label="Date range"
      >
        {DATE_OPTIONS.map(o => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>

      {isCustom && (
        <>
          <input
            type="date"
            className="gads-date-input"
            value={startDate}
            onChange={e => onStartDateChange(e.target.value)}
            aria-label="Start date"
          />
          <input
            type="date"
            className="gads-date-input"
            value={endDate}
            onChange={e => onEndDateChange(e.target.value)}
            aria-label="End date"
          />
        </>
      )}

      <div style={{ marginLeft: 'auto', display: 'flex', gap: 8 }}>
        <button
          className="gads-btn gads-btn-primary"
          type="button"
          onClick={onRefresh}
        >
          <RefreshCw size={14} />
          Refresh
        </button>
      </div>
    </div>
  )
}
