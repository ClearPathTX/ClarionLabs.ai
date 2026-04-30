import { useEffect, useMemo, useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import { DrillHeader } from '../components/googleads/DrillHeader'
import { KeywordsTable, SearchTermsTable, TableCard } from '../components/googleads/ScopedTables'
import { formatCurrency, formatNumber } from '../lib/utils'
import {
  googleAdsDashboardApi,
  type AdDetail,
  type KeywordRow,
  type SearchTermRow,
  type GoogleAdsApiOptions,
} from '../services/googleAdsDashboardApi'

export const GoogleAdsAdDetail = () => {
  const { campaignId = '', adGroupId = '', adId = '' } = useParams<{
    campaignId: string
    adGroupId: string
    adId: string
  }>()
  const [searchParams] = useSearchParams()

  const customerId = searchParams.get('customer_id') || ''
  const days = Number(searchParams.get('days') || 30)
  const startDate = searchParams.get('start_date') || undefined
  const endDate = searchParams.get('end_date') || undefined

  const scopedOptions = useMemo<GoogleAdsApiOptions>(
    () => ({
      campaign_id: campaignId,
      ad_group_id: adGroupId,
      ad_id: adId,
      customer_id: customerId || undefined,
      days: startDate && endDate ? undefined : days,
      start_date: startDate,
      end_date: endDate,
    }),
    [campaignId, adGroupId, adId, customerId, days, startDate, endDate],
  )

  const [detail, setDetail] = useState<AdDetail | null>(null)
  const [keywords, setKeywords] = useState<KeywordRow[]>([])
  const [searchTerms, setSearchTerms] = useState<SearchTermRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    const detailOpts: GoogleAdsApiOptions = {
      customer_id: customerId || undefined,
      days: startDate && endDate ? undefined : days,
      start_date: startDate,
      end_date: endDate,
    }
    Promise.all([
      googleAdsDashboardApi.getAdDetail(adId, detailOpts),
      // Keywords scoped to this ad's ad group — Google Ads doesn't attribute
      // keywords to specific ads, so ad_group is the right grain.
      googleAdsDashboardApi.getKeywords(scopedOptions),
      googleAdsDashboardApi.getSearchTerms(scopedOptions),
    ])
      .then(([d, kw, st]) => {
        if (cancelled) return
        setDetail(d)
        setKeywords(kw)
        setSearchTerms(st)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Ad detail load error', err)
        setError('Could not load this ad — it may have been deleted or moved.')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [adId, customerId, days, startDate, endDate, scopedOptions])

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

  // Transform the ad's KPI fields into the shape DrillHeader expects. The
  // /ads/:id/detail endpoint returns current-window aggregates without
  // WoW deltas, so we pass delta=0. If a future iteration adds comparison
  // windows this is the place to thread the delta in.
  const headerKpis = detail
    ? {
        spend: { value: detail.spend, delta: 0, prev_value: 0 },
        clicks: { value: detail.clicks, delta: 0, prev_value: 0 },
        impressions: { value: detail.impressions, delta: 0, prev_value: 0 },
        ctr: { value: detail.ctr, delta: 0, prev_value: 0 },
        cpc: { value: detail.cpc, delta: 0, prev_value: 0 },
        conversions: { value: detail.conversions, delta: 0, prev_value: 0 },
        cost_per_conversion: { value: detail.cost_per_conversion, delta: 0, prev_value: 0 },
        roas: { value: detail.roas, delta: 0, prev_value: 0 },
      }
    : null

  const title = detail?.headline?.trim() || `Ad ${adId}`

  return (
    <div className="min-h-screen bg-background p-6">
      <div className="max-w-[1440px] mx-auto">
        <DrillHeader
          breadcrumb={[
            { label: 'Google Ads', to: `/google-ads-dashboard?${navQuery}` },
            {
              label: detail?.campaign_name || 'Campaign',
              to: `/google-ads-dashboard/campaign/${campaignId}?${navQuery}`,
            },
            {
              label: detail?.ad_group_name || 'Ad Group',
              to: `/google-ads-dashboard/campaign/${campaignId}/ad-group/${adGroupId}?${navQuery}`,
            },
            { label: title },
          ]}
          title={title}
          subtitle={`Ad ID ${adId}`}
          kpis={headerKpis}
        />

        {loading && <div className="text-sm text-slate-400 py-8 text-center">Loading…</div>}
        {error && <div className="text-sm text-rose-400 py-8 text-center">{error}</div>}

        {!loading && !error && detail && (
          <div className="space-y-6">
            {/* Creative */}
            <div className="bg-slate-900/60 border border-cyan-500/20 rounded-lg p-5">
              <h3 className="text-sm font-semibold text-slate-200 mb-4">Creative</h3>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <Field label="Headline" value={detail.headline} />
                <Field label="Ad type" value={detail.ad_type} />
                <Field label="Description 1" value={detail.description_1} />
                <Field label="Description 2" value={detail.description_2} />
                <Field label="Ad strength" value={detail.ad_strength} />
                <Field label="Status" value={detail.ad_status} />
              </div>
            </div>

            {/* Device breakdown */}
            <TableCard title="Performance by device">
              <table className="w-full text-sm">
                <thead className="text-xs text-slate-400 border-b border-slate-800">
                  <tr>
                    <th className="text-left py-2 px-2">Device</th>
                    <th className="text-right py-2 px-2">Spend</th>
                    <th className="text-right py-2 px-2">Clicks</th>
                    <th className="text-right py-2 px-2">Impressions</th>
                    <th className="text-right py-2 px-2">Conversions</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.devices.length === 0 && (
                    <tr>
                      <td colSpan={5} className="text-center text-slate-500 py-6">
                        No device-level data in this window.
                      </td>
                    </tr>
                  )}
                  {detail.devices.map((d, i) => (
                    <tr key={i} className="border-b border-slate-800/60">
                      <td className="py-2 px-2 text-slate-200">{d.device || '—'}</td>
                      <td className="py-2 px-2 text-right font-mono text-slate-200">{formatCurrency(d.spend)}</td>
                      <td className="py-2 px-2 text-right font-mono text-slate-300">{formatNumber(d.clicks)}</td>
                      <td className="py-2 px-2 text-right font-mono text-slate-300">{formatNumber(d.impressions)}</td>
                      <td className="py-2 px-2 text-right font-mono text-slate-200">{d.conversions.toFixed(1)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableCard>

            {/* Keywords that could have triggered this ad (ad-group scoped) */}
            <KeywordsTable rows={keywords} showAdGroupCol={false} />

            {/* Search terms that appeared in the same ad group */}
            <SearchTermsTable rows={searchTerms} />
          </div>
        )}
      </div>
    </div>
  )
}

const Field = ({ label, value }: { label: string; value: string | null | undefined }) => (
  <div>
    <div className="text-xs text-slate-400 uppercase tracking-wider mb-1">{label}</div>
    <div className="text-sm text-slate-200">{value?.trim() || '—'}</div>
  </div>
)
