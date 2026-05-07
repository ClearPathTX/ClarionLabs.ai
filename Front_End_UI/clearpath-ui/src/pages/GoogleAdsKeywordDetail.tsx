import { useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'
import '../styles/clarion-tokens.css'
import '../styles/google-ads-v2.css'
import { GlobalNav } from '../components/navigation/GlobalNav'
import { GADrillHeader } from '../components/google-ads/v2/shared/GADrillHeader'
import { PerformanceChart } from '../components/google-ads/v2/overview/PerformanceChart'
import { QualityScoreTrend } from '../components/google-ads/v2/keywords/QualityScoreTrend'
import { KeywordTriggeringSearchTermsPanel } from '../components/google-ads/v2/keywords/KeywordTriggeringSearchTermsPanel'
import {
  getDashboardBasePath,
  type PanelProps,
} from '../components/google-ads/v2/shared/panelOptions'

export const GoogleAdsKeywordDetail = () => {
  const [searchParams] = useSearchParams()

  const keywordText = searchParams.get('text') ?? ''
  const matchType = searchParams.get('match_type') ?? ''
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

  // Strip the keyword-specific params from backQuery so going "back" returns
  // to the Keywords tab with the original filter scope intact.
  const backQuery = useMemo(() => {
    const p = new URLSearchParams(searchParams)
    p.delete('text')
    p.delete('match_type')
    p.set('tab', 'keywords')
    return p.toString()
  }, [searchParams])

  const basePath = getDashboardBasePath()

  return (
    <div className="gads-v2">
      <GlobalNav
        module={{ title: 'Google Ads', path: basePath }}
        trailing={[{ label: keywordText || 'Keyword' }]}
      />

      <div className="gads-page">
        <GADrillHeader
          breadcrumb={[
            { label: 'Google Ads', to: `${basePath}?${backQuery}` },
            { label: 'Keywords', to: `${basePath}?${backQuery}` },
            { label: keywordText || 'Keyword' },
          ]}
          title={keywordText || 'Keyword'}
          subtitle={
            matchType
              ? `${matchType} match · ad-group performance shown for context`
              : 'Ad-group performance shown for context'
          }
          backTo={`${basePath}?${backQuery}`}
        />

        <div style={{ marginBottom: 28 }}>
          <PerformanceChart {...panelProps} />
        </div>

        <div style={{ marginBottom: 28 }}>
          <QualityScoreTrend {...panelProps} />
        </div>

        <KeywordTriggeringSearchTermsPanel
          {...panelProps}
          keywordText={keywordText}
          matchType={matchType || undefined}
        />
      </div>
    </div>
  )
}
