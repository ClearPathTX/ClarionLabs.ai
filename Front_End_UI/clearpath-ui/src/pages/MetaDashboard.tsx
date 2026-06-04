import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  LayoutDashboard,
  Megaphone,
  Target,
  Image as ImageIcon,
  Users,
  Inbox,
  History,
  RefreshCw,
  Download,
  type LucideIcon,
} from 'lucide-react'
import '../styles/meta-v2-tokens.css'
import { GlobalNav } from '../components/navigation/GlobalNav'
import { MetaLeadsAccessBanner } from '../components/saas/MetaLeadsAccessBanner'
import { ClarionMark } from '../components/brand/ClarionMark'
import { MAFilters, MASelect } from '../components/meta/v2/primitives'
import { buildMetaScope } from '../components/meta/v2/scope'
import { OverviewTab } from '../components/meta/v2/tabs/OverviewTab'
import { CampaignsTab } from '../components/meta/v2/tabs/CampaignsTab'
import { AdSetsTab } from '../components/meta/v2/tabs/AdSetsTab'
import { AdsTab } from '../components/meta/v2/tabs/AdsTab'
import { AudiencesTab } from '../components/meta/v2/tabs/AudiencesTab'
import { LeadsTab } from '../components/meta/v2/tabs/LeadsTab'
import { ChangesTab } from '../components/meta/v2/tabs/ChangesTab'
import { AdSetDetailDrawer } from '../components/meta/v2/adsets/AdSetDetailDrawer'
import {
  metaAdsApi,
  type MetaAccount,
  clearMetaAdsCache,
} from '../services/metaAdsApi'
import { clearMetaDashboardV2Cache } from '../services/metaDashboardV2Api'
import { clearMetaChangeEventsCache } from '../services/metaChangeEventsApi'
import { useFacilityFilter } from '../hooks/useFacilityFilter'
import { FacilityFilterPicker } from '../components/facility-filter/FacilityFilterPicker'
import { FacilityFilterBanner } from '../components/facility-filter/FacilityFilterBanner'

type TabId = 'overview' | 'campaigns' | 'ad-sets' | 'ads' | 'audiences' | 'leads' | 'changes'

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
  { id: 'changes', label: 'Changes', icon: History },
]

const DATE_OPTIONS = [
  { value: '7', label: 'Last 7 days' },
  { value: '30', label: 'Last 30 days' },
  { value: '90', label: 'Last 90 days' },
  { value: 'all', label: 'All time' },
  { value: 'custom', label: 'Custom range' },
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
  v === 'leads' ||
  v === 'changes'

export const MetaDashboard = () => {
  const [searchParams, setSearchParams] = useSearchParams()

  // URL-driven state
  const tabParam = searchParams.get('tab')
  const activeTab: TabId = isTabId(tabParam) ? tabParam : 'overview'
  const accountId = searchParams.get('account_id') || ''
  // `range` is the dropdown selection: '7' | '30' | '90' | 'all' | 'custom'.
  // It drives how the date window is sent downstream:
  //   - numeric  → days=<n>
  //   - 'all'    → days=ALL_TIME_DAYS (covers the full synced history)
  //   - 'custom' → start_date/end_date from the date inputs (days omitted)
  const range = searchParams.get('range') || '30'
  const isCustomRange = range === 'custom'
  const customStart = searchParams.get('start_date') || ''
  const customEnd = searchParams.get('end_date') || ''
  const placement = searchParams.get('placement') || 'all'
  const device = searchParams.get('device') || 'all'

  // Single scope object threaded to every tab/panel. Memoized so it's a stable
  // useEffect dependency. Adding a future scope dimension touches only this
  // build call + buildMetaScope — never the panels (see scope.ts).
  // Today as YYYY-MM-DD — upper bound for the "All time" window. Stable for the
  // session; recomputed only if these inputs change.
  const today = new Date().toISOString().slice(0, 10)
  const scope = useMemo(
    () => buildMetaScope({ accountId, range, customStart, customEnd, placement, device, today }),
    [accountId, range, customStart, customEnd, placement, device, today],
  )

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
  // restricts /meta/accounts to that facility.
  // Epic 12 Phase C — per-view facility override. `effective` is the scope
  // reads use; the picker writes ?facility= which apiFetch sends as
  // X-Facility-Id. `facilityKey` re-keys the tab body and the accounts
  // fetch so both refetch when the scope narrows/clears.
  const facilityFilter = useFacilityFilter()
  const facilityKey = facilityFilter.effective ?? 'aggregate'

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
        // No auto-select. The dashboard defaults to "All accounts"
        // (account_id=''), which the backend renders as the aggregate —
        // org-wide in all-facilities mode, or the facility's full account set
        // when a facility is selected (X-Facility-Id scopes it). Auto-picking
        // accounts[0] previously made the dashboard open pinned to a single
        // account (e.g. "Flagler Health") instead of the aggregate, which
        // read as a confusing default. There's no fetch-twice flicker to
        // avoid: panels fetch once with the empty id.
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
      // Always offer "All accounts" — including when a specific facility is
      // selected. A facility can own several accounts (e.g. Flagler owns 3),
      // and the user must be able to view them aggregated (account_id=''
      // + X-Facility-Id scopes the backend to exactly that facility's set).
      // Previously this was hidden outside all-facilities mode, which left no
      // way to see a multi-account facility's combined performance (Epic 12).
      { value: '', label: accountsLoading ? 'Loading accounts…' : 'All accounts' },
      ...accounts.map(a => ({ value: a.account_id, label: a.name })),
    ],
    [accounts, accountsLoading],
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
          value={range}
          onChange={v => {
            // Switching range mode clears the now-irrelevant params so the URL
            // reflects exactly one source of truth for the window.
            const next = new URLSearchParams(searchParams)
            next.set('range', v)
            if (v !== 'custom') {
              next.delete('start_date')
              next.delete('end_date')
            }
            setSearchParams(next, { replace: true })
          }}
          options={DATE_OPTIONS}
          ariaLabel="Date range"
        />
        {isCustomRange && (
          <>
            <input
              type="date"
              className="ma-date-input"
              value={customStart}
              max={customEnd || undefined}
              onChange={e => setParam('start_date', e.target.value || null)}
              aria-label="Start date"
            />
            <span className="ma-date-arrow" aria-hidden>→</span>
            <input
              type="date"
              className="ma-date-input"
              value={customEnd}
              min={customStart || undefined}
              onChange={e => setParam('end_date', e.target.value || null)}
              aria-label="End date"
            />
          </>
        )}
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
              clearMetaChangeEventsCache()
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
        <div className="ma-tabbody" key={`${activeTab}-${facilityKey}-${range}-${customStart}-${customEnd}`}>
          {activeTab === 'overview' && (
            <OverviewTab scope={scope} refreshNonce={refreshNonce} />
          )}
          {activeTab === 'campaigns' && (
            <CampaignsTab scope={scope} refreshNonce={refreshNonce} />
          )}
          {activeTab === 'ad-sets' && (
            <AdSetsTab scope={scope} refreshNonce={refreshNonce} />
          )}
          {activeTab === 'ads' && (
            <AdsTab scope={scope} refreshNonce={refreshNonce} />
          )}
          {activeTab === 'audiences' && (
            <AudiencesTab scope={scope} refreshNonce={refreshNonce} />
          )}
          {activeTab === 'leads' && (
            <LeadsTab scope={scope} refreshNonce={refreshNonce} />
          )}
          {activeTab === 'changes' && (
            <ChangesTab scope={scope} refreshNonce={refreshNonce} />
          )}
        </div>

        {/* Mounted at root so the ad-set drawer is reachable from any tab
            (e.g. opened from the Campaigns table cascade). Drawer reads
            ?drill=adset:<id> from useDrillState. */}
        <AdSetDetailDrawer scope={scope} refreshNonce={refreshNonce} />
      </div>
    </div>
  )
}
