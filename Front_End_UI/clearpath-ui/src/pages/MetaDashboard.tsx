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
import { AppTopBar } from '../components/AppTopBar'
import { MAFilters, MASelect } from '../components/meta/v2/primitives'
import { OverviewTab } from '../components/meta/v2/tabs/OverviewTab'
import { CampaignsTab } from '../components/meta/v2/tabs/CampaignsTab'
import { AdSetsTab } from '../components/meta/v2/tabs/AdSetsTab'
import { AdsTab } from '../components/meta/v2/tabs/AdsTab'
import { AudiencesTab } from '../components/meta/v2/tabs/AudiencesTab'
import { LeadsTab } from '../components/meta/v2/tabs/LeadsTab'
import { metaAdsApi, type MetaAccount } from '../services/metaAdsApi'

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

  const setParam = (key: string, value: string | null) => {
    const next = new URLSearchParams(searchParams)
    if (value === null || value === '') next.delete(key)
    else next.set(key, value)
    setSearchParams(next, { replace: true })
  }

  const [accounts, setAccounts] = useState<MetaAccount[]>([])
  const [accountsLoading, setAccountsLoading] = useState(true)
  const [refreshNonce, setRefreshNonce] = useState(0)

  useEffect(() => {
    let cancelled = false
    setAccountsLoading(true)
    metaAdsApi
      .getAccounts()
      .then(a => {
        if (cancelled) return
        setAccounts(a)
        // Auto-select first account if URL doesn't already have one and we have
        // candidates — better UX than making the user re-pick on every visit.
        if (!accountId && a.length > 0) {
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
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const accountOptions = useMemo(
    () => [
      { value: '', label: accountsLoading ? 'Loading accounts…' : 'All accounts' },
      ...accounts.map(a => ({ value: a.account_id, label: a.name })),
    ],
    [accounts, accountsLoading],
  )

  return (
    <div className="meta-v2">
      {/* Global nav: back button, CLARION brand, module switcher, notification bell,
          profile dropdown. Auto-picks SaaS vs rep variant by route. */}
      <AppTopBar />

      {/* Meta-specific secondary bar: title eyebrow + pill tab nav */}
      <div className="ma-subnav">
        <div className="ma-subnav-title">
          <h1 className="ma-subnav-title-text">Meta Ads</h1>
          <p className="ma-subnav-sub">
            FACEBOOK · INSTAGRAM · MESSENGER · AUDIENCE NETWORK
          </p>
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
            onClick={() => setRefreshNonce(n => n + 1)}
          >
            <RefreshCw size={14} />
            Refresh
          </button>
        </div>
      </MAFilters>

      <div className="ma-page">
        <div className="ma-tabbody" key={`${activeTab}-${refreshNonce}`}>
          {activeTab === 'overview' && (
            <OverviewTab
              accountId={accountId}
              days={days}
              placement={placement}
              refreshNonce={refreshNonce}
            />
          )}
          {activeTab === 'campaigns' && (
            <CampaignsTab
              accountId={accountId}
              days={days}
              refreshNonce={refreshNonce}
            />
          )}
          {activeTab === 'ad-sets' && (
            <AdSetsTab
              accountId={accountId}
              days={days}
              refreshNonce={refreshNonce}
            />
          )}
          {activeTab === 'ads' && (
            <AdsTab accountId={accountId} days={days} refreshNonce={refreshNonce} />
          )}
          {activeTab === 'audiences' && (
            <AudiencesTab
              accountId={accountId}
              days={days}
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
      </div>
    </div>
  )
}
