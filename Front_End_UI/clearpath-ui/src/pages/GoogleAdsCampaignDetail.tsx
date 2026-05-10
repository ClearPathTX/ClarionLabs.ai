import { useMemo } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import '../styles/clarion-tokens.css'
import '../styles/google-ads-v2.css'
import { GlobalNav } from '../components/navigation/GlobalNav'
import { GADrillHeader } from '../components/google-ads/v2/shared/GADrillHeader'
import { ExecutiveKPIGrid } from '../components/google-ads/v2/overview/ExecutiveKPIGrid'
import { PerformanceChart } from '../components/google-ads/v2/overview/PerformanceChart'
import { AdGroupsTable } from '../components/google-ads/v2/ad-groups/AdGroupsTable'
import { DeviceSplitPanel } from '../components/google-ads/v2/ad-groups/DeviceSplitPanel'
import { DayDeviceHeatmap } from '../components/google-ads/v2/ad-groups/DayDeviceHeatmap'
import { KeywordsTable } from '../components/google-ads/v2/keywords/KeywordsTable'
import { SearchTermsTable } from '../components/google-ads/v2/search-terms/SearchTermsTable'
import { KeywordRecommendationsPanel } from '../components/google-ads/v2/search-terms/KeywordRecommendationsPanel'
import {
  getDashboardBasePath,
  type PanelProps,
} from '../components/google-ads/v2/shared/panelOptions'

export const GoogleAdsCampaignDetail = () => {
  const { campaignId } = useParams<{ campaignId: string }>()
  const [searchParams] = useSearchParams()

  const customerId = searchParams.get('customer_id') ?? ''
  const days = searchParams.get('days') ?? '30'
  const startDate = searchParams.get('start_date') ?? ''
  const endDate = searchParams.get('end_date') ?? ''

  const panelProps = useMemo<PanelProps>(
    () => ({
      customerId,
      campaignId: campaignId ?? '',
      days,
      startDate,
      endDate,
    }),
    [customerId, campaignId, days, startDate, endDate],
  )

  const backQuery = searchParams.toString()
  const basePath = getDashboardBasePath()

  return (
    <div className="gads-v2">
      <GlobalNav
        module={{ title: 'Google Ads', path: basePath }}
        trailing={[{ label: `Campaign ${campaignId}` }]}
      />

      <div className="gads-page">
        <GADrillHeader
          breadcrumb={[
            { label: 'Google Ads', to: `${basePath}?${backQuery}` },
            { label: 'Campaigns', to: `${basePath}?tab=campaigns&${backQuery}` },
            { label: `Campaign ${campaignId}` },
          ]}
          title={`Campaign ${campaignId}`}
          subtitle="Performance, ad groups, keywords & search terms scoped to this campaign"
          backTo={`${basePath}?tab=campaigns&${backQuery}`}
        />

        <ExecutiveKPIGrid {...panelProps} />

        <div style={{ marginBottom: 28 }}>
          <PerformanceChart {...panelProps} />
        </div>

        <div className="gads-sec-head">
          <h2>When &amp; where it delivers</h2>
          <div className="gads-sec-rule" />
        </div>
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: '1fr 1fr',
            gap: 20,
            marginBottom: 28,
          }}
        >
          <DeviceSplitPanel {...panelProps} />
          <DayDeviceHeatmap {...panelProps} />
        </div>

        <div className="gads-sec-head">
          <h2>Ad groups</h2>
          <div className="gads-sec-rule" />
        </div>
        <div style={{ marginBottom: 28 }}>
          <AdGroupsTable {...panelProps} />
        </div>

        <div className="gads-sec-head">
          <h2>Keywords</h2>
          <div className="gads-sec-rule" />
        </div>
        <div style={{ marginBottom: 28 }}>
          <KeywordsTable {...panelProps} />
        </div>

        <div className="gads-sec-head">
          <h2>Search terms</h2>
          <div className="gads-sec-rule" />
        </div>
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: '1fr 1fr',
            gap: 20,
            marginBottom: 28,
          }}
        >
          <KeywordRecommendationsPanel variant="positive" {...panelProps} />
          <KeywordRecommendationsPanel variant="negative" {...panelProps} />
        </div>
        <SearchTermsTable {...panelProps} />
      </div>
    </div>
  )
}
