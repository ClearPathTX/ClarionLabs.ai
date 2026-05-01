import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { DrillHeader } from '../components/googleads/DrillHeader'
import {
  AdGroupsTable,
  AdsTable,
  KeywordsTable,
  SearchTermsTable,
  ConversionsTable,
} from '../components/googleads/ScopedTables'
import {
  googleAdsDashboardApi,
  type GoogleAdsKPIs,
  type AdGroupRow,
  type AdRow,
  type KeywordRow,
  type SearchTermRow,
  type ConversionActionRow,
  type GoogleAdsApiOptions,
} from '../services/googleAdsDashboardApi'

type Tab = 'ad-groups' | 'ads' | 'keywords' | 'search-terms' | 'conversions'

const TABS: { id: Tab; label: string }[] = [
  { id: 'ad-groups', label: 'Ad Groups' },
  { id: 'ads', label: 'Ads' },
  { id: 'keywords', label: 'Keywords' },
  { id: 'search-terms', label: 'Search Terms' },
  { id: 'conversions', label: 'Conversions' },
]

export const GoogleAdsCampaignDetail = () => {
  const { campaignId = '' } = useParams<{ campaignId: string }>()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()

  const customerId = searchParams.get('customer_id') || ''
  const days = Number(searchParams.get('days') || 30)
  const startDate = searchParams.get('start_date') || undefined
  const endDate = searchParams.get('end_date') || undefined
  const activeTab = (searchParams.get('tab') as Tab) || 'ad-groups'

  const apiOptions = useMemo<GoogleAdsApiOptions>(
    () => ({
      campaign_id: campaignId,
      customer_id: customerId || undefined,
      days: startDate && endDate ? undefined : days,
      start_date: startDate,
      end_date: endDate,
    }),
    [campaignId, customerId, days, startDate, endDate],
  )

  const [campaignName, setCampaignName] = useState<string>('')
  const [kpis, setKpis] = useState<GoogleAdsKPIs | null>(null)

  const [adGroups, setAdGroups] = useState<AdGroupRow[]>([])
  const [ads, setAds] = useState<AdRow[]>([])
  const [keywords, setKeywords] = useState<KeywordRow[]>([])
  const [searchTerms, setSearchTerms] = useState<SearchTermRow[]>([])
  const [conversions, setConversions] = useState<ConversionActionRow[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [retryNonce, setRetryNonce] = useState(0)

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

  useEffect(() => {
    googleAdsDashboardApi
      .getKPIs(apiOptions)
      .then(setKpis)
      .catch(err => console.error('Failed to load campaign KPIs', err))
  }, [apiOptions])

  useEffect(() => {
    setLoading(true)
    setError(null)
    const load = async () => {
      try {
        if (activeTab === 'ad-groups') setAdGroups(await googleAdsDashboardApi.getAdGroups(apiOptions))
        else if (activeTab === 'ads') setAds(await googleAdsDashboardApi.getAds(apiOptions))
        else if (activeTab === 'keywords') setKeywords(await googleAdsDashboardApi.getKeywords(apiOptions))
        else if (activeTab === 'search-terms') setSearchTerms(await googleAdsDashboardApi.getSearchTerms(apiOptions))
        else if (activeTab === 'conversions') setConversions(await googleAdsDashboardApi.getConversionActions(apiOptions))
      } catch (err) {
        console.error('Campaign detail tab load error', err)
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

  const goToAdGroup = (agId: string) =>
    navigate(`/google-ads-dashboard/campaign/${campaignId}/ad-group/${agId}?${navQuery}`)
  const goToAd = (agId: string, adId: string) =>
    navigate(`/google-ads-dashboard/campaign/${campaignId}/ad-group/${agId}/ad/${adId}?${navQuery}`)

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
            { label: campaignName || 'Campaign' },
          ]}
          title={campaignName || 'Campaign'}
          subtitle={`Campaign ID ${campaignId}`}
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

        {!loading && !error && activeTab === 'ad-groups' && <AdGroupsTable rows={adGroups} onDrill={goToAdGroup} />}
        {!loading && !error && activeTab === 'ads' && <AdsTable rows={ads} onDrill={goToAd} />}
        {!loading && !error && activeTab === 'keywords' && <KeywordsTable rows={keywords} />}
        {!loading && !error && activeTab === 'search-terms' && <SearchTermsTable rows={searchTerms} />}
        {!loading && !error && activeTab === 'conversions' && <ConversionsTable rows={conversions} />}
      </div>
    </div>
  )
}
