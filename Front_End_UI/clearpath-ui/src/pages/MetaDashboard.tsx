import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  LayoutDashboard,
  Megaphone,
  Target,
  Image as ImageIcon,
  Users,
  Inbox,
  RefreshCw,
  Download,
  type LucideIcon,
} from 'lucide-react'
import '../styles/meta-v2-tokens.css'
import { GlobalNav } from '../components/navigation/GlobalNav'
import { MetaLeadsAccessBanner } from '../components/saas/MetaLeadsAccessBanner'
import { ClarionMark } from '../components/brand/ClarionMark'
import { MAFilters, MASelect } from '../components/meta/v2/primitives'
import { OverviewTab } from '../components/meta/v2/tabs/OverviewTab'
import { CampaignsTab } from '../components/meta/v2/tabs/CampaignsTab'
import { AdSetsTab } from '../components/meta/v2/tabs/AdSetsTab'
import { AdsTab } from '../components/meta/v2/tabs/AdsTab'
import { AudiencesTab } from '../components/meta/v2/tabs/AudiencesTab'
import { LeadsTab } from '../components/meta/v2/tabs/LeadsTab'
import { AdSetDetailDrawer } from '../components/meta/v2/adsets/AdSetDetailDrawer'
import {
  metaAdsApi,
  type MetaAccount,
  clearMetaAdsCache,
} from '../services/metaAdsApi'
import { clearMetaDashboardV2Cache } from '../services/metaDashboardV2Api'
import { useCurrentFacility } from '../context/FacilityContext'
import { useFacilityFilter } from '../hooks/useFacilityFilter'
import { FacilityFilterPicker } from '../components/facility-filter/FacilityFilterPicker'
import { FacilityFilterBanner } from '../components/facility-filter/FacilityFilterBanner'

type TabId = 'overview' | 'campaigns' | 'ad-sets' | 'ads' | 'audiences' | 'leads'

interface TabDef {
  id: TabId
  label: string
  icon: LucideIcon
}

const TABS: TabDef[] = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'campaigns', label: 'Campaigns', icon: Megaphone },
  { id: 'ad-sets', label: 'Ad Sets', icon: Target },
  { id: 'ads', label: 'Ads', icon: ImageIcon },
  { id: 'audiences', label: 'Audiences', icon: Users },
  { id: 'leads', label: 'Leads', icon: Inbox },
]

const DATE_OPTIONS = [
  { value: '7', label: 'Last 7 days' },
  { value: '30', label: 'Last 30 days' },
  { value: '90', label: 'Last 90 days' },
]

const PLACEMENT_OPTIONS = [
  { value: 'all', label: 'All placements' },
  { value: 'feed', label: 'Feed' },
  { value: 'reels', label: 'Reels' },
  { value: 'stories', label: 'Stories' },
  { value: 'audience_network', label: 'Audience Network' },
]

const isTabId = (v: string | null): v is TabId =>
  v === 'overview' ||
  v === 'campaigns' ||
  v === 'ad-sets' ||
  v === 'ads' ||
  v === 'audiences' ||
  v === 'leads'

export const MetaDashboard = () => {
  const [searchParams, setSearchParams] = useSearchParams()

  // URL-driven state
  const tabParam = searchParams.get('tab')
  const activeTab: TabId = isTabId(tabParam) ? tabParam : 'overview'
  const accountId = searchParams.get('account_id') || ''
  const days = Number(searchParams.get('days') || '30')
  const placement = searchParams.get('placement') || 'all'
  const device = searchParams.get('device') || 'all'

  const setParam = (key: string, value: string | null) => {
    const next = new URLSearchParams(searchParams)
    if (value === null || value === '') next.delete(key)
    else next.set(key, value)
    setSearchParams(next, { replace: true })
  }

  const [accounts, setAccounts] = useState<MetaAccount[]>([])
  const [accountsLoading, setAccountsLoading] = useState(true)
  const [refreshNonce, setRefreshNonce] = useState(0)
  // Epic 12 Phase 3.9 — when a facility is selected, the backend already
  // restricts /meta/accounts to that facility. The "All accounts" sentinel
  // is only meaningful in all-facilities mode (org admins).
  const { isOrgAdmin } = useCurrentFacility()
  // Epic 12 Phase C — per-view facility override. `effective` is the scope
  // reads use; the picker writes ?facility= which apiFetch sends as
  // X-Facility-Id. `facilityKey` re-keys the tab body and the accounts
  // fetch so both refetch when the scope narrows/clears.
  const facilityFilter = useFacilityFilter()
  const facilityKey = facilityFilter.effective ?? 'aggregate'
  const inAllFacilitiesMode = facilityFilter.effective === facilityFilter.ALL && isOrgAdmin

  useEffect(() => {
    let cancelled = false
    setAccountsLoading(true)
    metaAdsApi
      .getAccounts()
      .then(a => {
        if (cancelled) return
        setAccounts(a)
        // If the selected account isn't in the (possibly facility-narrowed)
        // list, clear it — otherwise we'd query an account the current
        // facility doesn't own (now 404/empty under the Phase A guard).
        if (accountId && !a.some(x => x.account_id === accountId)) {
          setParam('account_id', null)
          return
        }
        // Only auto-select when the user has >1 account. Single-account
        // orgs see the same data with `account_id=''` (no filter, scoped to
        // the org via tenant context). Auto-selecting in the single-account
        // case caused a visible flicker (panels fetched once with empty id,
        // then refetched when the URL updated) — leaving "All accounts" as
        // the default avoids it.
        if (!accountId && a.length > 1) {
          setParam('account_id', a[0].account_id)
        }
      })
      .catch(err => {
        if (cancelled) return
        console.error('Failed to load Meta accounts', err)
      })
      .finally(() => {
        if (!cancelled) setAccountsLoading(false)
      })
    return () => {
      cancelled = true
    }
    // Re-fetch the account list when the facility scope changes — the
    // backend returns a different account set per facility. account_id from
    // a prior facility is cleared below if it's no longer valid.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [facilityKey])

  const accountOptions = useMemo(
    () => [
      // "All accounts" is only available when the user is in
      // all-facilities mode (org admin viewing X-Facility-Id: all).
      // In single-facility mode the backend already restricts the
      // returned account set, so the sentinel would simply repeat the
      // top of the list — hide it to make the scoping obvious.
      ...(inAllFacilitiesMode
        ? [{ value: '', label: accountsLoading ? 'Loading accounts…' : 'All accounts' }]
        : []),
      ...accounts.map(a => ({ value: a.account_id, label: a.name })),
    ],
    [accounts, accountsLoading, inAllFacilitiesMode],
  )

  // `cla cla-cp` carries `height: 100vh; overflow: hidden` from analyst-v3.css
  // — correct for AnalystV3's locked 3-pane shell, fatal for a long top-down
  // dashboard like Meta Ads. Use only `mc-shell` (which uses `min-height:
  // 100vh`, scrollable) — same pattern as google-ads-v2.
  return (
    <div className="mc-shell meta-v2">
      {/* Global nav: ClarionMark, breadcrumb (Home > Meta Ads), module
          switcher, profile dropdown. Same header used by Analyst V3 and
          Google Ads V2 so the dashboard reads as a sibling surface. */}
      <GlobalNav module={{ title: 'Meta Ads' }} />

      <MetaLeadsAccessBanner />

      {/* Meta-specific secondary bar: ClarionMark + eyebrow + pill tabs.
          Eyebrow uses the .cla-eyebrow dot pattern accented with --mod-meta
          via the .meta-eyebrow rule in meta-v2-tokens.css. */}
      <div className="ma-subnav">
        <div className="ma-subnav-title">
          <ClarionMark size={28} />
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <span className="meta-eyebrow">Performance Console</span>
            <h1 className="ma-subnav-title-text">Meta Ads</h1>
            <p className="ma-subnav-sub">
              FACEBOOK · INSTAGRAM · MESSENGER · AUDIENCE NETWORK
            </p>
          </div>
        </div>
        <div className="ma-tabs" role="tablist">
          {TABS.map(t => {
            const Icon = t.icon
            const isActive = activeTab === t.id
            return (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={isActive}
                className={`ma-tab ${isActive ? 'ma-tab-active' : ''}`}
                onClick={() => setParam('tab', t.id)}
              >
                <Icon size={14} />
                {t.label}
              </button>
            )
          })}
        </div>
        {(facilityFilter.showPicker || facilityFilter.isOverride) && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginLeft: 'auto' }}>
            {facilityFilter.isOverride && (
              <FacilityFilterBanner style={{ minWidth: 240 }} />
            )}
            <FacilityFilterPicker />
          </div>
        )}
      </div>

      {/* Filter bar: account, date range, placement + Refresh */}
      <MAFilters>
        <MASelect
          value={accountId}
          onChange={v => setParam('account_id', v || null)}
          options={accountOptions}
          ariaLabel="Ad account"
        />
        <MASelect
          value={String(days)}
          onChange={v => setParam('days', v)}
          options={DATE_OPTIONS}
          ariaLabel="Date range"
        />
        <MASelect
          value={placement}
          onChange={v => setParam('placement', v === 'all' ? null : v)}
          options={PLACEMENT_OPTIONS}
          ariaLabel="Placement"
        />
        <div style={{ marginLeft: 'auto', display: 'flex', gap: 8 }}>
          <button className="ma-btn ma-btn-ghost" type="button">
            <Download size={14} />
            Export
          </button>
          <button
            className="ma-btn ma-btn-primary"
            type="button"
            onClick={() => {
              // Drop the in-memory caches so the next fetch wave hits the
              // network — without this, refresh would return cached data
              // and look like a no-op.
              clearMetaAdsCache()
              clearMetaDashboardV2Cache()
              setRefreshNonce(n => n + 1)
            }}
          >
            <RefreshCw size={14} />
            Refresh
          </button>
        </div>
      </MAFilters>

      <div className="ma-page">
        {/* Tab key intentionally excludes refreshNonce — bumping the nonce
            already triggers each panel's useEffect to refetch via deps; if
            we also rekeyed the entire subtree we'd remount and throw away
            in-progress drawer / drill-down state. The cache wipe in the
            Refresh button's onClick above is what makes the refetch real.
            facilityKey IS in the key (Epic 12 Phase C): a scope change is a
            real data-set change, so remounting the body to refetch is
            correct — and it changes only on facility switch, not tab. */}
        <div className="ma-tabbody" key={`${activeTab}-${facilityKey}`}>
          {activeTab === 'overview' && (
            <OverviewTab
              accountId={accountId}
              days={days}
              placement={placement}
              device={device}
              refreshNonce={refreshNonce}
            />
          )}
          {activeTab === 'campaigns' && (
            <CampaignsTab
              accountId={accountId}
              days={days}
              placement={placement}
              device={device}
              refreshNonce={refreshNonce}
            />
          )}
          {activeTab === 'ad-sets' && (
            <AdSetsTab
              accountId={accountId}
              days={days}
              placement={placement}
              device={device}
              refreshNonce={refreshNonce}
            />
          )}
          {activeTab === 'ads' && (
            <AdsTab
              accountId={accountId}
              days={days}
              placement={placement}
              device={device}
              refreshNonce={refreshNonce}
            />
          )}
          {activeTab === 'audiences' && (
            <AudiencesTab
              accountId={accountId}
              days={days}
              placement={placement}
              device={device}
              refreshNonce={refreshNonce}
            />
          )}
          {activeTab === 'leads' && (
            <LeadsTab
              accountId={accountId}
              days={days}
              refreshNonce={refreshNonce}
            />
          )}
        </div>

        {/* Mounted at root so the ad-set drawer is reachable from any tab
            (e.g. opened from the Campaigns table cascade). Drawer reads
            ?drill=adset:<id> from useDrillState. */}
        <AdSetDetailDrawer
          accountId={accountId}
          days={days}
          refreshNonce={refreshNonce}
        />
      </div>
    </div>
  )
}
