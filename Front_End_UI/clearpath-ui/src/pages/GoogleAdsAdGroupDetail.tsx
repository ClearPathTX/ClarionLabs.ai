import { useMemo } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import '../styles/clarion-tokens.css'
import '../styles/google-ads-v2.css'
import { GlobalNav } from '../components/navigation/GlobalNav'
import { GADrillHeader } from '../components/google-ads/v2/shared/GADrillHeader'
import { ExecutiveKPIGrid } from '../components/google-ads/v2/overview/ExecutiveKPIGrid'
import { PerformanceChart } from '../components/google-ads/v2/overview/PerformanceChart'
import { AdsTable } from '../components/google-ads/v2/ads/AdsTable'
import { DeviceSplitPanel } from '../components/google-ads/v2/ad-groups/DeviceSplitPanel'
import { DayDeviceHeatmap } from '../components/google-ads/v2/ad-groups/DayDeviceHeatmap'
import { KeywordsTable } from '../components/google-ads/v2/keywords/KeywordsTable'
import { QualityScoreTrend } from '../components/google-ads/v2/keywords/QualityScoreTrend'
import { SearchTermsTable } from '../components/google-ads/v2/search-terms/SearchTermsTable'
import {
  getDashboardBasePath,
  type PanelProps,
} from '../components/google-ads/v2/shared/panelOptions'

export const GoogleAdsAdGroupDetail = () => {
  const { campaignId, adGroupId } = useParams<{ campaignId: string; adGroupId: string }>()
  const [searchParams] = useSearchParams()

  const customerId = searchParams.get('customer_id') ?? ''
  const days = searchParams.get('days') ?? '30'
  const startDate = searchParams.get('start_date') ?? ''
  const endDate = searchParams.get('end_date') ?? ''

  const panelProps = useMemo<PanelProps>(
    () => ({
      customerId,
      campaignId: campaignId ?? '',
      adGroupId: adGroupId ?? '',
      days,
      startDate,
      endDate,
    }),
    [customerId, campaignId, adGroupId, days, startDate, endDate],
  )

  const backQuery = searchParams.toString()
  const basePath = getDashboardBasePath()
  const campaignBack = `${basePath}/campaign/${campaignId}?${backQuery}`

  return (
    <div className="gads-v2">
      <GlobalNav
        module={{ title: 'Google Ads', path: basePath }}
        trailing={[
          { label: `Campaign ${campaignId}`, path: campaignBack },
          { label: `Ad group ${adGroupId}` },
        ]}
      />

      <div className="gads-page">
        <GADrillHeader
          breadcrumb={[
            { label: 'Google Ads', to: `${basePath}?${backQuery}` },
            { label: `Campaign ${campaignId}`, to: campaignBack },
            { label: `Ad group ${adGroupId}` },
          ]}
          title={`Ad group ${adGroupId}`}
          subtitle="Ads, keywords & search terms scoped to this ad group"
          backTo={campaignBack}
        />

        <ExecutiveKPIGrid {...panelProps} />

        <div style={{ marginBottom: 28 }}>
          <PerformanceChart {...panelProps} />
        </div>

        <div className="gads-sec-head">
          <h2>Device &amp; day patterns</h2>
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
          <h2>Ads in this group</h2>
          <div className="gads-sec-rule" />
        </div>
        <div style={{ marginBottom: 28 }}>
          <AdsTable {...panelProps} />
        </div>

        <div className="gads-sec-head">
          <h2>Keyword quality &amp; trend</h2>
          <div className="gads-sec-rule" />
        </div>
        <div style={{ marginBottom: 28 }}>
          <QualityScoreTrend {...panelProps} />
        </div>
        <div style={{ marginBottom: 28 }}>
          <KeywordsTable {...panelProps} />
        </div>

        <div className="gads-sec-head">
          <h2>Search terms</h2>
          <div className="gads-sec-rule" />
        </div>
        <SearchTermsTable {...panelProps} />
      </div>
    </div>
  )
}
