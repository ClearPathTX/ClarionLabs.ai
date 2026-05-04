import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { DrillHeader } from '../components/googleads/DrillHeader'
import {
  AdsTable,
  KeywordsTable,
  SearchTermsTable,
} from '../components/googleads/ScopedTables'
import {
  googleAdsDashboardApi,
  type GoogleAdsKPIs,
  type AdRow,
  type KeywordRow,
  type SearchTermRow,
  type GoogleAdsApiOptions,
} from '../services/googleAdsDashboardApi'

type Tab = 'ads' | 'keywords' | 'search-terms'

const TABS: { id: Tab; label: string }[] = [
  { id: 'ads', label: 'Ads' },
  { id: 'keywords', label: 'Keywords' },
  { id: 'search-terms', label: 'Search Terms' },
]

export const GoogleAdsAdGroupDetail = () => {
  const { campaignId = '', adGroupId = '' } = useParams<{ campaignId: string; adGroupId: string }>()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()

  const customerId = searchParams.get('customer_id') || ''
  const days = Number(searchParams.get('days') || 30)
  const startDate = searchParams.get('start_date') || undefined
  const endDate = searchParams.get('end_date') || undefined
  const activeTab = (searchParams.get('tab') as Tab) || 'ads'

  const apiOptions = useMemo<GoogleAdsApiOptions>(
    () => ({
      campaign_id: campaignId,
      ad_group_id: adGroupId,
      customer_id: customerId || undefined,
      days: startDate && endDate ? undefined : days,
      start_date: startDate,
      end_date: endDate,
    }),
    [campaignId, adGroupId, customerId, days, startDate, endDate],
  )

  const [campaignName, setCampaignName] = useState<string>('')
  const [adGroupName, setAdGroupName] = useState<string>('')
  const [kpis, setKpis] = useState<GoogleAdsKPIs | null>(null)

  const [ads, setAds] = useState<AdRow[]>([])
  const [keywords, setKeywords] = useState<KeywordRow[]>([])
  const [searchTerms, setSearchTerms] = useState<SearchTermRow[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [retryNonce, setRetryNonce] = useState(0)

  // Resolve campaign name
  useEffect(() => {
    if (!customerId) return
    googleAdsDashboardApi
      .getCampaigns({ customer_id: customerId })
      .then(opts => {
        const match = opts.find(o => String(o.campaign_id) === String(campaignId))
        setCampaignName(match?.campaign_name || `Campaign ${campaignId}`)
      })
      .catch(() => setCampaignName(`Campaign ${campaignId}`))
  }, [campaignId, customerId])

  // Resolve ad group name (use /ad-groups filtered to this scope)
  useEffect(() => {
    googleAdsDashboardApi
      .getAdGroups(apiOptions)
      .then(rows => {
        const match = rows.find(r => String(r.ad_group_id) === String(adGroupId))
        setAdGroupName(match?.ad_group_name || `Ad Group ${adGroupId}`)
      })
      .catch(() => setAdGroupName(`Ad Group ${adGroupId}`))
  }, [apiOptions, adGroupId])

  // KPIs
  useEffect(() => {
    googleAdsDashboardApi
      .getKPIs(apiOptions)
      .then(setKpis)
      .catch(err => console.error('Failed to load ad group KPIs', err))
  }, [apiOptions])

  // Tab data
  useEffect(() => {
    setLoading(true)
    setError(null)
    const load = async () => {
      try {
        if (activeTab === 'ads') setAds(await googleAdsDashboardApi.getAds(apiOptions))
        else if (activeTab === 'keywords') setKeywords(await googleAdsDashboardApi.getKeywords(apiOptions))
        else if (activeTab === 'search-terms') setSearchTerms(await googleAdsDashboardApi.getSearchTerms(apiOptions))
      } catch (err) {
        console.error('Ad group detail tab load error', err)
        setError(err instanceof Error ? err.message : 'Failed to load data')
      } finally {
        setLoading(false)
      }
    }
    load()
  }, [activeTab, apiOptions, retryNonce])

  const navQuery = useMemo(() => {
    const p = new URLSearchParams()
    if (customerId) p.set('customer_id', customerId)
    if (startDate && endDate) {
      p.set('start_date', startDate)
      p.set('end_date', endDate)
    } else {
      p.set('days', String(days))
    }
    return p.toString()
  }, [customerId, days, startDate, endDate])

  const goToAd = (_agId: string, adId: string) =>
    navigate(
      `/google-ads-dashboard/campaign/${campaignId}/ad-group/${adGroupId}/ad/${adId}?${navQuery}`,
    )

  const setTab = (t: Tab) => {
    const next = new URLSearchParams(searchParams)
    next.set('tab', t)
    setSearchParams(next, { replace: true })
  }

  return (
    <div className="min-h-screen bg-background p-6">
      <div className="max-w-[1440px] mx-auto">
        <DrillHeader
          breadcrumb={[
            { label: 'Google Ads', to: `/google-ads-dashboard?${navQuery}` },
            { label: campaignName || 'Campaign', to: `/google-ads-dashboard/campaign/${campaignId}?${navQuery}` },
            { label: adGroupName || 'Ad Group' },
          ]}
          title={adGroupName || 'Ad Group'}
          subtitle={`Ad Group ID ${adGroupId}`}
          kpis={kpis}
        />

        <div className="flex gap-1 border-b border-slate-800 mb-4 overflow-x-auto">
          {TABS.map(t => (
            <button
              key={t.id}
              onClick={() => setTab(t.id)}
              className={`px-4 py-2 text-sm font-medium whitespace-nowrap transition-colors border-b-2 ${
                activeTab === t.id
                  ? 'text-cyan-300 border-cyan-500'
                  : 'text-slate-400 border-transparent hover:text-slate-200'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        {loading && <div className="text-sm text-slate-400 py-8 text-center">Loading…</div>}

        {!loading && error && (
          <div className="py-8 text-center text-sm text-red-400">
            {error} — <button className="underline" onClick={() => setRetryNonce(n => n + 1)}>retry</button>
          </div>
        )}

        {!loading && !error && activeTab === 'ads' && (
          <AdsTable rows={ads} onDrill={goToAd} showAdGroupCol={false} />
        )}
        {!loading && !error && activeTab === 'keywords' && (
          <KeywordsTable rows={keywords} showAdGroupCol={false} />
        )}
        {!loading && !error && activeTab === 'search-terms' && <SearchTermsTable rows={searchTerms} />}
      </div>
    </div>
  )
}
