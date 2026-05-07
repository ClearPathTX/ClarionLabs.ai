import { useEffect, useMemo, useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import {
  DollarSign,
  Eye,
  MousePointerClick,
  Activity,
  CheckCircle2,
  Target,
  TrendingUp,
  Smartphone,
} from 'lucide-react'
import '../styles/clarion-tokens.css'
import '../styles/google-ads-v2.css'
import { GlobalNav } from '../components/navigation/GlobalNav'
import { GADrillHeader } from '../components/google-ads/v2/shared/GADrillHeader'
import { GAKPI } from '../components/google-ads/v2/shared/GAKPI'
import { PanelLoading, PanelError } from '../components/google-ads/v2/shared/PanelStates'
import {
  googleAdsDashboardApi,
  type AdDetail,
  type GoogleAdsApiOptions,
} from '../services/googleAdsDashboardApi'
import {
  fmtCurrency,
  fmtCompact,
  fmtPct,
  fmtX,
} from '../components/google-ads/v2/shared/format'
import { getDashboardBasePath } from '../components/google-ads/v2/shared/panelOptions'

export const GoogleAdsAdDetail = () => {
  const { campaignId, adGroupId, adId } = useParams<{
    campaignId: string
    adGroupId: string
    adId: string
  }>()
  const [searchParams] = useSearchParams()
  const customerId = searchParams.get('customer_id') ?? ''
  const days = searchParams.get('days') ?? '30'
  const startDate = searchParams.get('start_date') ?? ''
  const endDate = searchParams.get('end_date') ?? ''

  const [detail, setDetail] = useState<AdDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const apiOptions = useMemo<GoogleAdsApiOptions>(() => {
    const opts: GoogleAdsApiOptions = {}
    if (days === 'custom' && startDate && endDate) {
      opts.start_date = startDate
      opts.end_date = endDate
    } else {
      opts.days = Number(days) || 30
    }
    if (customerId) opts.customer_id = customerId
    return opts
  }, [days, startDate, endDate, customerId])

  useEffect(() => {
    if (!adId) return
    let cancelled = false
    setLoading(true)
    setError(null)
    googleAdsDashboardApi
      .getAdDetail(adId, apiOptions)
      .then(d => {
        if (!cancelled) setDetail(d)
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Ad detail load failed', err)
          setError('Could not load ad detail')
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [adId, apiOptions])

  const backQuery = searchParams.toString()
  const basePath = getDashboardBasePath()
  const adGroupBack = `${basePath}/campaign/${campaignId}/ad-group/${adGroupId}?${backQuery}`
  const campaignBack = `${basePath}/campaign/${campaignId}?${backQuery}`

  return (
    <div className="gads-v2">
      <GlobalNav
        module={{ title: 'Google Ads', path: basePath }}
        trailing={[
          { label: `Campaign ${campaignId}`, path: campaignBack },
          { label: `Ad group ${adGroupId}`, path: adGroupBack },
          { label: `Ad ${adId}` },
        ]}
      />

      <div className="gads-page">
        <GADrillHeader
          breadcrumb={[
            { label: 'Google Ads', to: `${basePath}?${backQuery}` },
            { label: `Campaign ${campaignId}`, to: campaignBack },
            { label: `Ad group ${adGroupId}`, to: adGroupBack },
            { label: `Ad ${adId}` },
          ]}
          title={detail?.headline ?? `Ad ${adId}`}
          subtitle={
            detail
              ? `${detail.ad_type ?? '—'} · ${detail.ad_strength ?? '—'} strength`
              : undefined
          }
          backTo={adGroupBack}
        />

        {loading && <PanelLoading height={120} rows={2} />}
        {error && <PanelError message={error} />}
        {!loading && !error && detail && (
          <>
            <div
              className="gads-kpi-row"
              style={{ gridTemplateColumns: 'repeat(4, 1fr)', marginBottom: 28 }}
            >
              <GAKPI label="Spend" value={fmtCurrency(detail.spend)} icon={DollarSign} />
              <GAKPI
                label="Clicks"
                value={fmtCompact(detail.clicks)}
                icon={MousePointerClick}
              />
              <GAKPI
                label="Impressions"
                value={fmtCompact(detail.impressions)}
                icon={Eye}
              />
              <GAKPI label="CTR" value={fmtPct(detail.ctr)} icon={Activity} />
              <GAKPI
                label="CPC"
                value={detail.cpc === 0 ? '—' : `$${detail.cpc.toFixed(2)}`}
                icon={DollarSign}
                accent="var(--accent-2)"
              />
              <GAKPI
                label="Conversions"
                value={fmtCompact(detail.conversions)}
                icon={CheckCircle2}
                accent="var(--ok)"
              />
              <GAKPI
                label="Cost / Conv"
                value={
                  detail.cost_per_conversion === 0
                    ? '—'
                    : fmtCurrency(detail.cost_per_conversion)
                }
                icon={Target}
                accent="var(--accent-2)"
              />
              <GAKPI
                label="ROAS"
                value={detail.roas === 0 ? '—' : fmtX(detail.roas)}
                icon={TrendingUp}
                accent="var(--ok)"
              />
            </div>

            <div className="gads-sec-head">
              <h2>Ad copy</h2>
              <div className="gads-sec-rule" />
            </div>
            <div className="gads-panel" style={{ marginBottom: 28 }}>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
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
                    Headline
                  </div>
                  <div style={{ fontSize: 17, color: 'var(--accent)', fontWeight: 600 }}>
                    {detail.headline ?? '—'}
                  </div>
                </div>
                {detail.description_1 && (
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
                      Description 1
                    </div>
                    <div style={{ fontSize: 14, color: 'var(--ink)' }}>
                      {detail.description_1}
                    </div>
                  </div>
                )}
                {detail.description_2 && (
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
                      Description 2
                    </div>
                    <div style={{ fontSize: 14, color: 'var(--ink)' }}>
                      {detail.description_2}
                    </div>
                  </div>
                )}
              </div>
            </div>

            <div className="gads-sec-head">
              <h2>Device performance</h2>
              <div className="gads-sec-rule" />
            </div>
            <div className="gads-panel" style={{ padding: 0, overflow: 'hidden' }}>
              {detail.devices.length === 0 ? (
                <div className="gads-empty">No device-level data for this window.</div>
              ) : (
                <table className="gads-table">
                  <thead>
                    <tr>
                      <th>Device</th>
                      <th className="r">Spend</th>
                      <th className="r">Impr.</th>
                      <th className="r">Clicks</th>
                      <th className="r">CTR</th>
                      <th className="r">Conv.</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.devices.map(d => (
                      <tr key={d.device ?? 'unknown'}>
                        <td className="gads-table-row-primary">
                          <span
                            style={{
                              display: 'inline-flex',
                              gap: 6,
                              alignItems: 'center',
                            }}
                          >
                            <Smartphone size={13} style={{ color: 'var(--accent)' }} />
                            {(d.device ?? 'OTHER')
                              .toLowerCase()
                              .replace(/^./, c => c.toUpperCase())}
                          </span>
                        </td>
                        <td className="r gads-mono">{fmtCurrency(d.spend)}</td>
                        <td className="r gads-mono">{fmtCompact(d.impressions)}</td>
                        <td className="r gads-mono">{fmtCompact(d.clicks)}</td>
                        <td className="r gads-mono">
                          {d.impressions > 0
                            ? fmtPct((d.clicks / d.impressions) * 100)
                            : '—'}
                        </td>
                        <td className="r gads-mono">{fmtCompact(d.conversions)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  )
}
