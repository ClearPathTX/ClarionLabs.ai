import { useEffect, useState } from 'react'
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  BarChart,
  Bar,
  Cell,
} from 'recharts'
import { Download, Video, MessageSquare, Link as LinkIcon, Gauge } from 'lucide-react'
import { Button } from '../ui/Button'
import { formatCurrency, formatNumber } from '../../lib/utils'
import {
  metaAdsExtensionsApi,
  type VideoRetentionResponse,
  type CopyPerformanceRow,
  type ObjectStoryRow,
  type ExtendedKPIs,
  type MetaExtOptions,
} from '../../services/metaAdsExtensionsApi'

/**
 * Panel rendered at the bottom of MetaDashboard's Creative tab.
 * Shows video retention curves, copy A/B performance, CTA×domain decomposition,
 * and extended KPIs (hook/hold/thruplay rates). All query-only, no schema changes.
 */
export const MetaCreativeExtensions = ({
  accountId,
  campaignId,
  days,
  startDate,
  endDate,
}: {
  accountId?: string
  campaignId?: string
  days?: number
  startDate?: string
  endDate?: string
}) => {
  const [kpis, setKpis] = useState<ExtendedKPIs | null>(null)
  const [videoFunnel, setVideoFunnel] = useState<VideoRetentionResponse | null>(null)
  const [copy, setCopy] = useState<CopyPerformanceRow[]>([])
  const [objectStory, setObjectStory] = useState<ObjectStoryRow[]>([])
  const [copyGroup, setCopyGroup] = useState<'headline' | 'body' | 'combined'>('headline')
  const [isLoading, setIsLoading] = useState(false)

  const opts: MetaExtOptions = {
    days,
    start_date: startDate,
    end_date: endDate,
    account_id: accountId,
    campaign_id: campaignId,
  }

  useEffect(() => {
    const load = async () => {
      setIsLoading(true)
      try {
        const [k, v, c, os] = await Promise.all([
          metaAdsExtensionsApi.getExtendedKPIs(opts),
          metaAdsExtensionsApi.getVideoRetention(opts),
          metaAdsExtensionsApi.getCopyPerformance({ ...opts, group_by: copyGroup }),
          metaAdsExtensionsApi.getObjectStory(opts),
        ])
        setKpis(k)
        setVideoFunnel(v)
        setCopy(c)
        setObjectStory(os)
      } catch (e) {
        console.error('Meta extensions load failed', e)
      } finally {
        setIsLoading(false)
      }
    }
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [accountId, campaignId, days, startDate, endDate, copyGroup])

  const qrColors: Record<string, string> = {
    ABOVE_AVERAGE: '#10b981',
    AVERAGE: '#06b6d4',
    BELOW_AVERAGE_10: '#f59e0b',
    BELOW_AVERAGE_20: '#f97316',
    BELOW_AVERAGE_35: '#ef4444',
    UNKNOWN: '#64748b',
  }

  const exportCopyCSV = () => {
    if (!copy.length) return
    const headers = ['Headline', 'Body', 'Ads', 'Impressions', 'Clicks', 'Spend', 'Leads', 'CTR %', 'CPL']
    const csv = [
      headers.join(','),
      ...copy.map(r =>
        [
          `"${(r.headline || '').replace(/"/g, '""')}"`,
          `"${(r.body || '').replace(/"/g, '""')}"`,
          r.ad_count,
          r.impressions,
          r.clicks,
          r.spend.toFixed(2),
          r.leads.toFixed(1),
          r.ctr.toFixed(2),
          r.cpl.toFixed(2),
        ].join(',')
      ),
    ].join('\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `meta_copy_performance_${copyGroup}.csv`
    link.click()
    window.URL.revokeObjectURL(url)
  }

  return (
    <div className="mt-8 space-y-6">
      {/* Extended KPIs */}
      <div className="bg-navy-800/50 border border-cyan-500/20 rounded-xl p-4">
        <h3 className="text-sm font-semibold text-white mb-3 flex items-center gap-2">
          <Gauge className="w-4 h-4 text-cyan-400" /> Extended Engagement KPIs
        </h3>
        {kpis ? (
          <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
            <ExtKPI label="Hook Rate" value={`${kpis.hook_rate.toFixed(1)}%`} hint="3-sec views / impressions" />
            <ExtKPI label="Hold Rate" value={`${kpis.hold_rate.toFixed(1)}%`} hint="Thruplay / 3-sec" />
            <ExtKPI label="Thruplay Rate" value={`${kpis.thruplay_rate.toFixed(1)}%`} hint="Thruplay / impressions" />
            <ExtKPI label="Cost / LPV" value={formatCurrency(kpis.cost_per_lpv)} hint="Spend ÷ landing page views" />
            <ExtKPI label="LPVs" value={formatNumber(kpis.landing_page_views)} hint="Landing page views" />
          </div>
        ) : (
          <div className="text-gray-500 text-xs">{isLoading ? 'Loading…' : 'No data'}</div>
        )}

        {kpis && Object.keys(kpis.quality_ranking_distribution).length > 0 && (
          <div className="mt-4">
            <div className="text-xs text-gray-400 mb-2">Quality Ranking (Ad-days)</div>
            <div className="flex gap-2 flex-wrap">
              {Object.entries(kpis.quality_ranking_distribution).map(([rank, count]) => (
                <span
                  key={rank}
                  className="px-2 py-1 text-xs rounded border"
                  style={{
                    backgroundColor: (qrColors[rank] || '#334155') + '20',
                    borderColor: (qrColors[rank] || '#334155') + '80',
                    color: qrColors[rank] || '#94a3b8',
                  }}
                >
                  {rank}: {count}
                </span>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Video retention */}
      <div className="bg-navy-800/50 border border-cyan-500/20 rounded-xl p-4">
        <h3 className="text-sm font-semibold text-white mb-3 flex items-center gap-2">
          <Video className="w-4 h-4 text-cyan-400" /> Video Retention Curve
        </h3>
        {videoFunnel && videoFunnel.impressions > 0 ? (
          <ResponsiveContainer width="100%" height={260}>
            <LineChart data={videoFunnel.curve}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="stage" stroke="#94a3b8" fontSize={11} />
              <YAxis stroke="#94a3b8" fontSize={11} tickFormatter={v => `${v.toFixed(0)}%`} />
              <Tooltip
                contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155' }}
                formatter={(value: number) => `${value.toFixed(1)}%`}
              />
              <Line type="monotone" dataKey="retention_pct" stroke="#06b6d4" strokeWidth={2} dot={{ fill: '#06b6d4' }} />
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <div className="text-gray-500 text-xs">{isLoading ? 'Loading…' : 'No video data in range'}</div>
        )}
      </div>

      {/* Copy performance */}
      <div className="bg-navy-800/50 border border-cyan-500/20 rounded-xl p-4">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-semibold text-white flex items-center gap-2">
            <MessageSquare className="w-4 h-4 text-cyan-400" /> Copy A/B Performance
          </h3>
          <div className="flex items-center gap-2">
            <div className="flex rounded-lg overflow-hidden border border-navy-600">
              {(['headline', 'body', 'combined'] as const).map(g => (
                <button
                  key={g}
                  onClick={() => setCopyGroup(g)}
                  className={`px-3 py-1 text-xs ${
                    copyGroup === g ? 'bg-cyan-500/30 text-cyan-200' : 'bg-navy-800 text-gray-400'
                  }`}
                >
                  {g}
                </button>
              ))}
            </div>
            <Button variant="outline" size="sm" onClick={exportCopyCSV}>
              <Download className="w-3 h-3 mr-1" /> CSV
            </Button>
          </div>
        </div>
        <div className="overflow-x-auto max-h-96">
          <table className="w-full text-sm">
            <thead className="text-xs text-gray-400 border-b border-navy-700 sticky top-0 bg-navy-800">
              <tr>
                {copyGroup !== 'body' && <th className="text-left py-2 px-2">Headline</th>}
                {copyGroup !== 'headline' && <th className="text-left py-2 px-2">Body</th>}
                <th className="text-right py-2 px-2">Ads</th>
                <th className="text-right py-2 px-2">Impressions</th>
                <th className="text-right py-2 px-2">CTR</th>
                <th className="text-right py-2 px-2">Spend</th>
                <th className="text-right py-2 px-2">Leads</th>
                <th className="text-right py-2 px-2">CPL</th>
              </tr>
            </thead>
            <tbody>
              {copy.map((r, i) => (
                <tr key={i} className="border-b border-navy-700/50">
                  {copyGroup !== 'body' && (
                    <td className="py-2 px-2 text-white max-w-md truncate" title={r.headline || ''}>
                      {r.headline || '—'}
                    </td>
                  )}
                  {copyGroup !== 'headline' && (
                    <td className="py-2 px-2 text-gray-300 max-w-md truncate" title={r.body || ''}>
                      {r.body || '—'}
                    </td>
                  )}
                  <td className="py-2 px-2 text-right">{r.ad_count}</td>
                  <td className="py-2 px-2 text-right">{formatNumber(r.impressions)}</td>
                  <td className="py-2 px-2 text-right">{r.ctr.toFixed(2)}%</td>
                  <td className="py-2 px-2 text-right">{formatCurrency(r.spend)}</td>
                  <td className="py-2 px-2 text-right">{r.leads.toFixed(1)}</td>
                  <td className="py-2 px-2 text-right">{r.leads ? formatCurrency(r.cpl) : '—'}</td>
                </tr>
              ))}
              {!copy.length && (
                <tr>
                  <td colSpan={7} className="py-4 text-center text-gray-500 text-xs">
                    No copy data in range
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Object story decomposition */}
      <div className="bg-navy-800/50 border border-cyan-500/20 rounded-xl p-4">
        <h3 className="text-sm font-semibold text-white mb-3 flex items-center gap-2">
          <LinkIcon className="w-4 h-4 text-cyan-400" /> CTA × Destination Performance
        </h3>
        <div className="overflow-x-auto max-h-72">
          <table className="w-full text-sm">
            <thead className="text-xs text-gray-400 border-b border-navy-700 sticky top-0 bg-navy-800">
              <tr>
                <th className="text-left py-2 px-2">CTA</th>
                <th className="text-left py-2 px-2">Domain</th>
                <th className="text-right py-2 px-2">Ads</th>
                <th className="text-right py-2 px-2">Impressions</th>
                <th className="text-right py-2 px-2">Leads</th>
                <th className="text-right py-2 px-2">CPL</th>
              </tr>
            </thead>
            <tbody>
              {objectStory.slice(0, 50).map((r, i) => (
                <tr key={i} className="border-b border-navy-700/50">
                  <td className="py-2 px-2 text-white">{r.cta_type || '—'}</td>
                  <td className="py-2 px-2 text-gray-300">{r.link_domain || '—'}</td>
                  <td className="py-2 px-2 text-right">{r.ad_count}</td>
                  <td className="py-2 px-2 text-right">{formatNumber(r.impressions)}</td>
                  <td className="py-2 px-2 text-right">{r.leads.toFixed(1)}</td>
                  <td className="py-2 px-2 text-right">{r.leads ? formatCurrency(r.cpl) : '—'}</td>
                </tr>
              ))}
              {!objectStory.length && (
                <tr>
                  <td colSpan={6} className="py-4 text-center text-gray-500 text-xs">
                    No object-story data in range
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}

const ExtKPI = ({ label, value, hint }: { label: string; value: string; hint?: string }) => (
  <div className="bg-navy-900/60 border border-cyan-500/10 rounded-lg p-3">
    <div className="text-xs text-gray-400 uppercase tracking-wider">{label}</div>
    <div className="text-xl font-bold text-white mt-1">{value}</div>
    {hint && <div className="text-[10px] text-gray-500 mt-0.5">{hint}</div>}
  </div>
)
