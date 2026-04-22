import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  LayoutDashboard,
  Megaphone,
  Target,
  Image as ImageIcon,
  Users,
  Inbox,
  Sparkles,
  RefreshCw,
  Download,
} from 'lucide-react'
import '../styles/meta-v2-tokens.css'
import { MATopbar, MAFilters, MASelect, type MATabDef } from '../components/meta/v2/primitives'
import { OverviewTab } from '../components/meta/v2/tabs/OverviewTab'
import { PlaceholderTab } from '../components/meta/v2/tabs/PlaceholderTab'
import { metaAdsApi, type MetaAccount } from '../services/metaAdsApi'

type TabId = 'overview' | 'campaigns' | 'ad-sets' | 'ads' | 'audiences' | 'leads'

const TABS: MATabDef[] = [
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

export const MetaDashboardV2 = () => {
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

  const selectedAccount = useMemo(
    () => accounts.find(a => a.account_id === accountId),
    [accounts, accountId],
  )

  const accountOptions = useMemo(
    () => [
      { value: '', label: accountsLoading ? 'Loading accounts…' : 'All accounts' },
      ...accounts.map(a => ({ value: a.account_id, label: a.name })),
    ],
    [accounts, accountsLoading],
  )

  const accountInitials =
    selectedAccount?.name
      .split(/\s+/)
      .slice(0, 2)
      .map(s => s[0]?.toUpperCase() || '')
      .join('') || 'CL'
  const accountSubtitle = selectedAccount
    ? `Meta Business · ${accounts.length} ad account${accounts.length === 1 ? '' : 's'}`
    : `Meta Business · ${accounts.length} ad account${accounts.length === 1 ? '' : 's'}`

  const topbarRight = (
    <>
      <button className="ma-btn ma-btn-ghost" type="button" title="Ask Clarion AI">
        <Sparkles size={14} />
        Ask Clarion AI
      </button>
    </>
  )

  return (
    <div className="meta-v2">
      <MATopbar
        tabs={TABS}
        activeTab={activeTab}
        onTab={id => setParam('tab', id)}
        accountInitials={accountInitials}
        accountName={selectedAccount?.name || 'Select account'}
        accountSubtitle={accountSubtitle}
        right={topbarRight}
      />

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
            <PlaceholderTab
              icon={Megaphone}
              title="Campaigns"
              description="Campaign manager with selection, row actions, inline sparklines, and a deep-dive timeline. Ships in Phase 3."
            />
          )}
          {activeTab === 'ad-sets' && (
            <PlaceholderTab
              icon={Target}
              title="Ad Sets"
              description="Ad-set performance, fatigue watchlist, frequency heatmap, and learning-pipeline snapshot. Ships in Phase 4."
            />
          )}
          {activeTab === 'ads' && (
            <PlaceholderTab
              icon={ImageIcon}
              title="Ads"
              description="Creative library grid with real thumbnails, format mix, and creative rotation health. Ships in Phase 5."
            />
          )}
          {activeTab === 'audiences' && (
            <PlaceholderTab
              icon={Users}
              title="Audiences"
              description="Age × gender pyramid and top geographies. Ships in Phase 6."
            />
          )}
          {activeTab === 'leads' && (
            <PlaceholderTab
              icon={Inbox}
              title="Leads"
              description="Lead list, source attribution, and a kanban board wired to CRM stage updates. Ships in Phase 7."
            />
          )}
        </div>
      </div>
    </div>
  )
}
