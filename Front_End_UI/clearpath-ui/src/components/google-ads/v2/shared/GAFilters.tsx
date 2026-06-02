import { useEffect, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import {
  googleAdsDashboardApi,
  type GoogleAdsAccount,
  type GoogleAdsCampaignOption,
} from '../../../../services/googleAdsDashboardApi'
import { useCurrentFacility } from '../../../../context/FacilityContext'
import { useFacilityFilter } from '../../../../hooks/useFacilityFilter'
import { FilterSelect, type FilterSelectOption } from '../../../ui/FilterSelect'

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
  // The per-view facility scope (URL ?facility= override → global selection)
  // is what apiFetch actually sends as X-Facility-Id. GAFilters renders OUTSIDE
  // the dashboard's key={facilityKey} remount boundary, so its fetch effects
  // must depend on this value explicitly or the account/campaign dropdowns
  // stay pinned to whatever facility was active at first mount (Epic 12).
  const { effective: facilityScope } = useFacilityFilter()
  const inAllFacilitiesMode = currentFacility === null && isOrgAdmin

  useEffect(() => {
    let cancelled = false
    setAccountsLoading(true)
    googleAdsDashboardApi
      .getAccounts()
      .then(a => {
        if (cancelled) return
        setAccounts(a)
        // Drop a stale account selection that belongs to a different facility
        // (the picker scope just changed under it). Clearing customer_id also
        // clears campaign_id downstream via the parent's setParam wiring.
        if (customerId && !a.some(acc => String(acc.customer_id) === String(customerId))) {
          onCustomerChange('')
        }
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
    // facilityScope: re-fetch when the per-view facility changes (this
    // component is outside the page's remount boundary). customerId/onCustomerChange
    // intentionally omitted — they'd re-run the fetch on every selection.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [facilityScope])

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
    // facilityScope: re-scope the campaign list when the facility changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [customerId, facilityScope])

  const isCustom = days === 'custom'

  // Account options. "All accounts" is only meaningful in all-facilities mode
  // (a specific facility implies a single scoped account set). Loading state is
  // surfaced via the trigger placeholder rather than a phantom option.
  const accountOptions: FilterSelectOption[] = [
    ...(inAllFacilitiesMode ? [{ value: '', label: 'All accounts' }] : []),
    ...accounts.map(a => ({
      value: String(a.customer_id),
      label: `${a.customer_id} · ${a.campaign_count} campaigns · ${fmtCurrency(a.total_spend)}`,
    })),
  ]
  const campaignOptions: FilterSelectOption[] = [
    { value: '', label: 'All campaigns' },
    ...campaigns.map(c => ({ value: c.campaign_id, label: c.campaign_name })),
  ]

  return (
    <div className="gads-filters">
      <FilterSelect
        value={customerId}
        onChange={onCustomerChange}
        options={accountOptions}
        placeholder={accountsLoading ? 'Loading accounts…' : 'All accounts'}
        ariaLabel="Google Ads account"
      />

      <FilterSelect
        value={campaignId}
        onChange={onCampaignChange}
        options={campaignOptions}
        placeholder="All campaigns"
        ariaLabel="Campaign filter"
      />

      <FilterSelect
        value={days}
        onChange={onDaysChange}
        options={DATE_OPTIONS}
        ariaLabel="Date range"
      />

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
