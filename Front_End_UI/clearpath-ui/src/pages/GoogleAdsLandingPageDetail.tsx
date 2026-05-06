import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import '../styles/clarion-tokens.css'
import '../styles/google-ads-v2.css'
import { GlobalNav } from '../components/navigation/GlobalNav'
import { GADrillHeader } from '../components/google-ads/v2/shared/GADrillHeader'
import { LandingPageTrendPanel } from '../components/google-ads/v2/ga4/LandingPageTrendPanel'
import { LandingPageScrollPanel } from '../components/google-ads/v2/ga4/LandingPageScrollPanel'
import { LandingPageHourlyPanel } from '../components/google-ads/v2/ga4/LandingPageHourlyPanel'
import { LandingPageAttributionPanel } from '../components/google-ads/v2/ga4/LandingPageAttributionPanel'
import { useGA4Status } from '../components/google-ads/v2/shared/useGA4Status'
import { GA4ConnectPrompt } from '../components/google-ads/v2/shared/GA4ConnectPrompt'
import {
  buildOptions,
  getDashboardBasePath,
  type PanelProps,
} from '../components/google-ads/v2/shared/panelOptions'
import {
  googleAdsDashboardApi,
  type LandingPageDetailResponse,
} from '../services/googleAdsDashboardApi'

export const GoogleAdsLandingPageDetail = () => {
  const [searchParams] = useSearchParams()
  const ga4 = useGA4Status()

  const url = searchParams.get('url') ?? ''
  const customerId = searchParams.get('customer_id') ?? ''
  const days = searchParams.get('days') ?? '30'
  const startDate = searchParams.get('start_date') ?? ''
  const endDate = searchParams.get('end_date') ?? ''

  const panelProps = useMemo<PanelProps>(
    () => ({
      customerId,
      campaignId: '',
      days,
      startDate,
      endDate,
    }),
    [customerId, days, startDate, endDate],
  )

  const [detail, setDetail] = useState<LandingPageDetailResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!url || !ga4.connected || ga4.loading) {
      setLoading(false)
      return
    }
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getLandingPageDetail(buildOptions(panelProps), url)
      .then(r => {
        if (!cancelled) setDetail(r)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Landing-page detail load failed', err)
          setError('Could not load landing page detail')
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url, customerId, days, startDate, endDate, ga4.connected, ga4.loading])

  const backQuery = useMemo(() => {
    const p = new URLSearchParams(searchParams)
    p.delete('url')
    p.set('tab', 'ga4')
    return p.toString()
  }, [searchParams])

  const basePath = getDashboardBasePath()

  return (
    <div className="gads-v2">
      <GlobalNav
        module={{ title: 'Google Ads', path: basePath }}
        trailing={[{ label: url || 'Landing page' }]}
      />

      <div className="gads-page">
        <GADrillHeader
          breadcrumb={[
            { label: 'Google Ads', to: `${basePath}?${backQuery}` },
            { label: 'GA4 insights', to: `${basePath}?${backQuery}` },
            { label: url || 'Landing page' },
          ]}
          title={url || 'Landing page'}
          subtitle="Daily trend, scroll depth, hourly pattern, and CRM attribution"
          backTo={`${basePath}?${backQuery}`}
        />

        {!ga4.connected && !ga4.loading ? (
          <GA4ConnectPrompt />
        ) : (
          <>
            <div style={{ marginBottom: 28 }}>
              <LandingPageTrendPanel
                data={detail?.trend ?? []}
                loading={loading}
                error={error}
              />
            </div>

            <div
              style={{
                display: 'grid',
                gridTemplateColumns: '1fr 1fr',
                gap: 20,
                marginBottom: 28,
              }}
            >
              <LandingPageScrollPanel
                buckets={detail?.scroll_buckets ?? []}
                loading={loading}
                error={error}
              />
              <LandingPageHourlyPanel
                data={detail?.hourly?.data ?? []}
                landingPageSpecific={detail?.hourly?.landing_page_specific ?? false}
                loading={loading}
                error={error}
              />
            </div>

            <LandingPageAttributionPanel {...panelProps} landingPage={url} />
          </>
        )}
      </div>
    </div>
  )
}
