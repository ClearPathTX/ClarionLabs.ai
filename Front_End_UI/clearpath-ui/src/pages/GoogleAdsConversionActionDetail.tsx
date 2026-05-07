import { useMemo, useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import '../styles/clarion-tokens.css'
import '../styles/google-ads-v2.css'
import { GlobalNav } from '../components/navigation/GlobalNav'
import { GADrillHeader } from '../components/google-ads/v2/shared/GADrillHeader'
import { ConversionActionTrend } from '../components/google-ads/v2/conversions/ConversionActionTrend'
import { ConversionActionByCampaignPanel } from '../components/google-ads/v2/conversions/ConversionActionByCampaignPanel'
import {
  getDashboardBasePath,
  type PanelProps,
} from '../components/google-ads/v2/shared/panelOptions'
import type { ConversionActionMeta } from '../services/googleAdsDashboardApi'

export const GoogleAdsConversionActionDetail = () => {
  const { actionId } = useParams<{ actionId: string }>()
  const [searchParams] = useSearchParams()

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

  const backQuery = useMemo(() => {
    const p = new URLSearchParams(searchParams)
    p.set('tab', 'conversions')
    return p.toString()
  }, [searchParams])

  const basePath = getDashboardBasePath()
  const [meta, setMeta] = useState<ConversionActionMeta | null>(null)

  return (
    <div className="gads-v2">
      <GlobalNav
        module={{ title: 'Google Ads', path: basePath }}
        trailing={[{ label: meta?.conversion_action_name || `Action ${actionId}` }]}
      />

      <div className="gads-page">
        <GADrillHeader
          breadcrumb={[
            { label: 'Google Ads', to: `${basePath}?${backQuery}` },
            { label: 'Conversions', to: `${basePath}?${backQuery}` },
            { label: meta?.conversion_action_name || `Action ${actionId}` },
          ]}
          title={meta?.conversion_action_name || `Conversion action ${actionId}`}
          subtitle={
            meta
              ? `${meta.category ?? '—'} · ${meta.action_type ?? '—'}${meta.primary_for_goal ? ' · primary for goal' : ''}`
              : undefined
          }
          backTo={`${basePath}?${backQuery}`}
        />

        {meta && (
          <div className="gads-panel" style={{ marginBottom: 28 }}>
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(4, 1fr)',
                gap: 16,
              }}
            >
              <MetaTile label="Category" value={meta.category ?? '—'} />
              <MetaTile label="Origin" value={meta.origin ?? '—'} />
              <MetaTile label="Counting" value={meta.counting_type ?? '—'} />
              <MetaTile label="Attribution" value={meta.attribution_model ?? '—'} />
            </div>
          </div>
        )}

        <div style={{ marginBottom: 28 }}>
          <ConversionActionTrend
            {...panelProps}
            actionId={actionId ?? ''}
            onMeta={setMeta}
          />
        </div>

        <ConversionActionByCampaignPanel {...panelProps} actionId={actionId ?? ''} />
      </div>
    </div>
  )
}

const MetaTile = ({ label, value }: { label: string; value: string }) => (
  <div>
    <div
      style={{
        fontSize: 10.5,
        color: 'var(--ink-mute)',
        letterSpacing: '0.14em',
        textTransform: 'uppercase',
        fontWeight: 600,
        marginBottom: 4,
      }}
    >
      {label}
    </div>
    <div style={{ fontSize: 14, color: 'var(--ink)', fontWeight: 500 }}>{value}</div>
  </div>
)
