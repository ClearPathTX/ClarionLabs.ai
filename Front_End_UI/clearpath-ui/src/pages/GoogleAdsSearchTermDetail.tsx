import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import '../styles/clarion-tokens.css'
import '../styles/google-ads-v2.css'
import { GlobalNav } from '../components/navigation/GlobalNav'
import { GADrillHeader } from '../components/google-ads/v2/shared/GADrillHeader'
import { GAKPI } from '../components/google-ads/v2/shared/GAKPI'
import { MatchedKeywordsPanel } from '../components/google-ads/v2/search-terms/MatchedKeywordsPanel'
import {
  getDashboardBasePath,
  type PanelProps,
} from '../components/google-ads/v2/shared/panelOptions'
import {
  fmtCurrency,
  fmtCompact,
  fmtPct,
} from '../components/google-ads/v2/shared/format'
import {
  Eye,
  MousePointerClick,
  DollarSign,
  CheckCircle2,
} from 'lucide-react'

export const GoogleAdsSearchTermDetail = () => {
  const [searchParams] = useSearchParams()

  const term = searchParams.get('term') ?? ''
  const customerId = searchParams.get('customer_id') ?? ''
  const campaignId = searchParams.get('campaign_id') ?? ''
  const adGroupId = searchParams.get('ad_group_id') ?? ''
  const days = searchParams.get('days') ?? '30'
  const startDate = searchParams.get('start_date') ?? ''
  const endDate = searchParams.get('end_date') ?? ''

  const panelProps = useMemo<PanelProps>(
    () => ({
      customerId,
      campaignId,
      adGroupId,
      days,
      startDate,
      endDate,
    }),
    [customerId, campaignId, adGroupId, days, startDate, endDate],
  )

  const backQuery = useMemo(() => {
    const p = new URLSearchParams(searchParams)
    p.delete('term')
    p.set('tab', 'search-terms')
    return p.toString()
  }, [searchParams])

  const basePath = getDashboardBasePath()

  const [agg, setAgg] = useState<{
    impressions: number
    clicks: number
    cost: number
    conversions: number
  } | null>(null)

  const ctr = agg && agg.impressions ? (agg.clicks / agg.impressions) * 100 : 0

  return (
    <div className="gads-v2">
      <GlobalNav
        module={{ title: 'Google Ads', path: basePath }}
        trailing={[{ label: term || 'Search term' }]}
      />

      <div className="gads-page">
        <GADrillHeader
          breadcrumb={[
            { label: 'Google Ads', to: `${basePath}?${backQuery}` },
            { label: 'Search terms', to: `${basePath}?${backQuery}` },
            { label: term || 'Search term' },
          ]}
          title={term || 'Search term'}
          subtitle="Aggregate performance + the keywords that matched it"
          backTo={`${basePath}?${backQuery}`}
        />

        <div
          className="gads-kpi-row"
          style={{ gridTemplateColumns: 'repeat(4, 1fr)', marginBottom: 28 }}
        >
          <GAKPI
            label="Impressions"
            value={agg ? fmtCompact(agg.impressions) : '—'}
            icon={Eye}
          />
          <GAKPI
            label="Clicks"
            value={agg ? fmtCompact(agg.clicks) : '—'}
            icon={MousePointerClick}
          />
          <GAKPI
            label="CTR"
            value={agg ? fmtPct(ctr) : '—'}
            icon={MousePointerClick}
            accent="var(--accent-2)"
          />
          <GAKPI
            label="Cost"
            value={agg ? fmtCurrency(agg.cost) : '—'}
            icon={DollarSign}
          />
          <GAKPI
            label="Conversions"
            value={agg ? fmtCompact(agg.conversions) : '—'}
            icon={CheckCircle2}
            accent="var(--ok)"
          />
        </div>

        <MatchedKeywordsPanel
          {...panelProps}
          searchTerm={term}
          onAggregate={setAgg}
        />
      </div>
    </div>
  )
}
