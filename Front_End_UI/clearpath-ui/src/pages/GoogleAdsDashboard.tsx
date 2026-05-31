import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  LayoutDashboard,
  Megaphone,
  FolderTree,
  Image as ImageIcon,
  Tag,
  Search,
  Target,
  Activity,
  type LucideIcon,
} from 'lucide-react'
import '../styles/clarion-tokens.css'
import '../styles/google-ads-v2.css'
import { GlobalNav } from '../components/navigation/GlobalNav'
import { useFacilityFilter } from '../hooks/useFacilityFilter'
import { FacilityFilterPicker } from '../components/facility-filter/FacilityFilterPicker'
import { FacilityFilterBanner } from '../components/facility-filter/FacilityFilterBanner'
import { GAFilters } from '../components/google-ads/v2/shared/GAFilters'
import { OverviewTab } from '../components/google-ads/v2/tabs/OverviewTab'
import { CampaignsTab } from '../components/google-ads/v2/tabs/CampaignsTab'
import { AdGroupsTab } from '../components/google-ads/v2/tabs/AdGroupsTab'
import { AdsTab } from '../components/google-ads/v2/tabs/AdsTab'
import { KeywordsTab } from '../components/google-ads/v2/tabs/KeywordsTab'
import { SearchTermsTab } from '../components/google-ads/v2/tabs/SearchTermsTab'
import { ConversionsTab } from '../components/google-ads/v2/tabs/ConversionsTab'
import { GA4InsightsTab } from '../components/google-ads/v2/tabs/GA4InsightsTab'
import type { PanelProps } from '../components/google-ads/v2/shared/panelOptions'

type TabId =
  | 'overview'
  | 'campaigns'
  | 'ad-groups'
  | 'ads'
  | 'keywords'
  | 'search-terms'
  | 'conversions'
  | 'ga4'

interface TabDef {
  id: TabId
  label: string
  icon: LucideIcon
}

const TABS: TabDef[] = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'campaigns', label: 'Campaigns', icon: Megaphone },
  { id: 'ad-groups', label: 'Ad groups', icon: FolderTree },
  { id: 'ads', label: 'Ads', icon: ImageIcon },
  { id: 'keywords', label: 'Keywords', icon: Tag },
  { id: 'search-terms', label: 'Search terms', icon: Search },
  { id: 'conversions', label: 'Conversions', icon: Target },
  { id: 'ga4', label: 'GA4 insights', icon: Activity },
]

const isTabId = (v: string | null): v is TabId =>
  TABS.some(t => t.id === v)

export const GoogleAdsDashboard = () => {
  const [searchParams, setSearchParams] = useSearchParams()
  const [refreshNonce, setRefreshNonce] = useState(0)

  // Epic 12 Phase C — per-view facility scope. The picker writes ?facility=
  // to the URL, which apiFetch turns into the X-Facility-Id header that the
  // backend (Phase 3.9 + Phase A) honors. `facilityKey` keys the panel
  // container so panels refetch when the scope changes — without keying on
  // the tab (which would re-flash skeletons on every tab switch).
  const facilityFilter = useFacilityFilter()
  const facilityKey = facilityFilter.effective ?? 'aggregate'

  const tabParam = searchParams.get('tab')
  const activeTab: TabId = isTabId(tabParam) ? tabParam : 'overview'
  const customerId = searchParams.get('customer_id') ?? ''
  const campaignId = searchParams.get('campaign_id') ?? ''
  const days = searchParams.get('days') ?? '30'
  const startDate = searchParams.get('start_date') ?? ''
  const endDate = searchParams.get('end_date') ?? ''

  const setParam = (key: string, value: string | null) => {
    const next = new URLSearchParams(searchParams)
    if (value === null || value === '') next.delete(key)
    else next.set(key, value)
    setSearchParams(next, { replace: true })
  }

  const handleDaysChange = (v: string) => {
    const next = new URLSearchParams(searchParams)
    next.set('days', v)
    if (v !== 'custom') {
      next.delete('start_date')
      next.delete('end_date')
    }
    setSearchParams(next, { replace: true })
  }

  const panelProps: PanelProps = {
    customerId,
    campaignId,
    days,
    startDate,
    endDate,
    refreshNonce,
  }

  return (
    <div className="gads-v2">
      <GlobalNav module={{ title: 'Google Ads', path: '/google-ads-dashboard' }} />

      <div className="gads-subnav">
        <div className="gads-subnav-title">
          <h1 className="gads-subnav-title-text">Google Ads</h1>
          <p className="gads-subnav-sub">
            Search · Performance Max · Display · Shopping
          </p>
        </div>
        {(facilityFilter.showPicker || facilityFilter.isOverride) && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginLeft: 'auto' }}>
            {facilityFilter.isOverride && (
              <FacilityFilterBanner style={{ minWidth: 240 }} />
            )}
            <FacilityFilterPicker />
          </div>
        )}
        <div className="gads-tabs" role="tablist">
          {TABS.map(t => {
            const Icon = t.icon
            const isActive = activeTab === t.id
            return (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={isActive}
                className={`gads-tab ${isActive ? 'gads-tab-active' : ''}`}
                onClick={() => setParam('tab', t.id)}
              >
                <Icon size={14} />
                {t.label}
              </button>
            )
          })}
        </div>
      </div>

      <GAFilters
        customerId={customerId}
        campaignId={campaignId}
        days={days}
        startDate={startDate}
        endDate={endDate}
        onCustomerChange={v => setParam('customer_id', v || null)}
        onCampaignChange={v => setParam('campaign_id', v || null)}
        onDaysChange={handleDaysChange}
        onStartDateChange={v => setParam('start_date', v || null)}
        onEndDateChange={v => setParam('end_date', v || null)}
        onRefresh={() => setRefreshNonce(n => n + 1)}
      />

      <div className="gads-page" key={facilityKey}>
        {/* No `key={activeTab}-${refreshNonce}` here — that forced React to
         * unmount and remount every panel on every tab/refresh switch,
         * flashing the loading skeletons even when the cache had warm data.
         * `refreshNonce` is already threaded through `panelProps` so panels
         * refetch when the user explicitly hits Refresh; the tab change
         * itself is just a cheap conditional render.
         *
         * `key={facilityKey}` IS applied at the container level: a facility
         * scope change is a genuine data-set change, so remounting (one
         * skeleton flash) is correct. It changes only on facility switch,
         * not on tab switch, so it doesn't reintroduce the flashing above. */}
        {activeTab === 'overview' && <OverviewTab {...panelProps} />}
        {activeTab === 'campaigns' && <CampaignsTab {...panelProps} />}
        {activeTab === 'ad-groups' && <AdGroupsTab {...panelProps} />}
        {activeTab === 'ads' && <AdsTab {...panelProps} />}
        {activeTab === 'keywords' && <KeywordsTab {...panelProps} />}
        {activeTab === 'search-terms' && <SearchTermsTab {...panelProps} />}
        {activeTab === 'conversions' && <ConversionsTab {...panelProps} />}
        {activeTab === 'ga4' && <GA4InsightsTab {...panelProps} />}
      </div>
    </div>
  )
}
