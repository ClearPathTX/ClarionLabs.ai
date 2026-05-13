// SynthReport — Meta Ads tab
// Re-skin of the legacy MetaAdsTab using the .syn-* design system. Data
// fetching, state, and behaviour are preserved verbatim from the original
// implementation in src/pages/SynthReport.tsx (lines 841–1041). Clarion
// Takeaways sub-tab was deleted upstream — this view is single-pane.
import { useEffect, useState } from 'react'
import type React from 'react'
import {
  synthReportApi,
  type MetaSummary,
  type MetaDemographicsResponse,
  type MetaCreativeRow,
  type MetaQualityRankings,
} from '../../../services/synthReportApi'
import { formatCurrency, formatNumber } from '../../../lib/utils'
import {
  Slab,
  KpiGrid,
  DataTable,
  DualLineChart,
  StatusPill,
  type KpiItem,
  type DataTableColumn,
  type DualLinePoint,
  type StatusPillTone,
} from '../shared'
import { ChartHoverActions } from '../shared/ChartHoverActions'

// ---------------------------------------------------------------------------
// Public contract
// ---------------------------------------------------------------------------
export interface MetaAdsTabProps {
  startDate: string
  endDate: string
}

// Brand color used throughout the Meta surface.
const META_PURPLE = '#a855f7'
const META_AMBER = '#f59e0b'

// ---------------------------------------------------------------------------
// Local helpers
// ---------------------------------------------------------------------------
function rankingTone(key: string): 'good' | 'warn' | 'bad' {
  const k = key.toUpperCase()
  if (k.includes('ABOVE')) return 'good'
  if (k.includes('BELOW')) return 'bad'
  return 'warn'
}

function rankingLabel(key: string): string {
  const k = key.toUpperCase()
  if (k.includes('ABOVE')) return 'Above Avg'
  if (k.includes('BELOW')) return 'Below Avg'
  if (k === 'AVERAGE' || k.includes('AVERAGE')) return 'Average'
  // Fall back to humanizing the raw key — e.g. "UNKNOWN" → "Unknown".
  const lower = key.toLowerCase().replace(/_/g, ' ')
  return lower.charAt(0).toUpperCase() + lower.slice(1)
}

function statusTone(status: string): StatusPillTone {
  const s = status.toUpperCase()
  if (s === 'ACTIVE' || s === 'ENABLED') return 'good'
  if (s === 'PAUSED') return 'warn'
  if (s === 'DELETED' || s === 'ARCHIVED' || s === 'REMOVED') return 'bad'
  return 'mute'
}

function monogram(text: string | null | undefined): string {
  if (!text) return '#?'
  const trimmed = text.trim()
  if (!trimmed) return '#?'
  // Take up to the first two letters of the campaign/ad name.
  return trimmed.slice(0, 2).toUpperCase()
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------
export function MetaAdsTab({ startDate, endDate }: MetaAdsTabProps): React.JSX.Element {
  const [data, setData] = useState<MetaSummary | null>(null)
  const [demographics, setDemographics] = useState<MetaDemographicsResponse | null>(null)
  const [creatives, setCreatives] = useState<MetaCreativeRow[]>([])
  const [rankings, setRankings] = useState<MetaQualityRankings | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setLoading(true)
    setError(null)
    Promise.all([
      synthReportApi.getMetaSummary(startDate, endDate),
      synthReportApi.getMetaDemographics({ startDate, endDate }),
      synthReportApi.getMetaCreatives({ startDate, endDate }),
      synthReportApi.getMetaQualityRankings(startDate, endDate),
    ])
      .then(([d, dem, cr, rk]) => {
        setData(d)
        setDemographics(dem)
        setCreatives(cr.creatives)
        setRankings(rk)
      })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false))
  }, [startDate, endDate])

  if (loading) return <div className="syn-loading">Loading…</div>
  if (error) return <div className="syn-error">{error}</div>
  if (!data) return <div className="syn-empty">No Meta Ads data available.</div>

  const s = data.summary

  // -------------------------------------------------------------------------
  // KPI grid — 8 metrics
  // -------------------------------------------------------------------------
  const kpiItems: KpiItem[] = [
    { label: 'Spend', value: formatCurrency(s.spend) },
    { label: 'Leads', value: formatNumber(s.leads) },
    { label: 'Clicks', value: formatNumber(s.clicks) },
    { label: 'Reach', value: formatNumber(s.reach) },
    { label: 'CPL', value: formatCurrency(s.cpl) },
    { label: 'CPC', value: formatCurrency(s.cpc) },
    { label: 'CTR', value: `${s.ctr.toFixed(2)}%` },
    { label: 'CPM', value: formatCurrency(s.cpm) },
  ]

  // -------------------------------------------------------------------------
  // Daily trend
  // -------------------------------------------------------------------------
  const trendData: DualLinePoint[] = (data.daily_trend || []).map((p) => ({
    x: p.date.length >= 10 ? p.date.slice(5) : p.date,
    a: p.spend,
    b: p.clicks,
  }))
  const trendHasClicks = trendData.some((p) => p.b > 0)

  // -------------------------------------------------------------------------
  // Demographics
  // -------------------------------------------------------------------------
  const ageRows = demographics?.age_breakdown ?? []
  const genderRows = demographics?.gender_breakdown ?? []
  const hasDemographics = ageRows.length > 0 || genderRows.length > 0

  const ageMaxSpend = ageRows.length
    ? Math.max(...ageRows.map((r) => r.spend), 1)
    : 1
  const genderTotalSpend = genderRows.reduce((acc, g) => acc + g.spend, 0) || 1

  const genderColor = (g: string | undefined): string => {
    const key = (g || '').toLowerCase()
    if (key === 'male') return '#3b82f6'
    if (key === 'female') return '#ec4899'
    return '#6b7280'
  }

  // -------------------------------------------------------------------------
  // Quality rankings
  // -------------------------------------------------------------------------
  const rankingSections: { label: string; data: Record<string, number> }[] = rankings
    ? [
        { label: 'Quality', data: rankings.quality },
        { label: 'Engagement', data: rankings.engagement },
        { label: 'Conversion', data: rankings.conversion },
      ]
    : []
  const hasRankings = rankings
    ? rankingSections.some((sec) => Object.keys(sec.data).length > 0)
    : false

  // -------------------------------------------------------------------------
  // Campaigns table
  // -------------------------------------------------------------------------
  type CampaignRow = (typeof data.campaigns)[number]
  const campaignColumns: DataTableColumn<CampaignRow>[] = [
    {
      key: 'campaign',
      label: 'Campaign',
      align: 'left',
      primary: true,
      render: (r) => r.campaign_name,
    },
    {
      key: 'status',
      label: 'Status',
      align: 'left',
      render: (r) => (
        <StatusPill tone={statusTone(r.status)}>{r.status || '—'}</StatusPill>
      ),
    },
    {
      key: 'spend',
      label: 'Spend',
      align: 'right',
      render: (r) => formatCurrency(r.spend),
    },
    {
      key: 'impressions',
      label: 'Impr',
      align: 'right',
      defaultTone: 'mute',
      render: (r) => formatNumber(r.impressions),
    },
    {
      key: 'reach',
      label: 'Reach',
      align: 'right',
      defaultTone: 'mute',
      // MetaCampaignRow doesn't expose `reach` directly; show em-dash when absent
      // so column ordering stays stable.
      render: () => '—',
    },
    {
      key: 'cpm',
      label: 'CPM',
      align: 'right',
      defaultTone: 'mute',
      render: (r) => {
        const cpm = r.impressions > 0 ? (r.spend / r.impressions) * 1000 : 0
        return formatCurrency(cpm)
      },
    },
    {
      key: 'clicks',
      label: 'Clicks',
      align: 'right',
      render: (r) => formatNumber(r.clicks),
    },
    {
      key: 'ctr',
      label: 'CTR',
      align: 'right',
      defaultTone: 'mute',
      render: (r) => `${r.ctr.toFixed(2)}%`,
    },
    {
      key: 'leads',
      label: 'Conv',
      align: 'right',
      render: (r) => formatNumber(r.leads),
    },
    {
      key: 'cpl',
      label: 'Cost/Conv',
      align: 'right',
      render: (r) => formatCurrency(r.cpl),
    },
  ]

  return (
    <div className="syn-tab-body">
      {/* KPI Grid — 8 metrics ------------------------------------------- */}
      <Slab eyebrow="META ADS" title="Headline Metrics" meta={`${startDate} → ${endDate}`}>
        <KpiGrid items={kpiItems} cols={8} />
      </Slab>

      {/* Daily Spend Trend ---------------------------------------------- */}
      <Slab eyebrow="TREND" title="Daily Spend" meta={trendHasClicks ? 'spend vs clicks' : 'spend'}>
        {trendData.length === 0 ? (
          <div className="syn-empty">No trend data for this date range.</div>
        ) : (
          <ChartHoverActions
            reportType="Meta Ads weekly synth report"
            chartLabel={trendHasClicks ? 'daily spend vs. clicks trend' : 'daily spend trend'}
            window={`${startDate} → ${endDate}`}
          >
            <DualLineChart
              data={trendData}
              aLabel="Spend"
              bLabel="Clicks"
              aColor={META_PURPLE}
              bColor={trendHasClicks ? META_AMBER : 'transparent'}
              aFormat={(v) => '$' + (v >= 1000 ? (v / 1000).toFixed(1) + 'k' : v.toFixed(0))}
              bFormat={(v) => Math.round(v).toString()}
              height={220}
            />
          </ChartHoverActions>
        )}
      </Slab>

      {/* Demographics — Age + Gender ----------------------------------- */}
      {hasDemographics && (
        <div className="syn-grid-2col">
          {ageRows.length > 0 && (
            <Slab eyebrow="AUDIENCE" title="By Age" meta="spend share">
              <div className="syn-bar-list">
                {ageRows.map((r) => {
                  const widthPct = Math.max((r.spend / ageMaxSpend) * 100, 3)
                  return (
                    <div key={r.age || 'unknown'} className="syn-bar-row">
                      <span className="syn-bar-label">{r.age || 'Unknown'}</span>
                      <div className="syn-bar-track">
                        <div
                          className="syn-bar-fill"
                          style={{
                            width: `${widthPct}%`,
                            background: '#a855f733',
                            borderLeft: `3px solid ${META_PURPLE}`,
                          }}
                        >
                          {formatCurrency(r.spend)}
                        </div>
                      </div>
                      <span className="syn-bar-meta">
                        {formatNumber(r.clicks)} clicks
                      </span>
                    </div>
                  )
                })}
              </div>
            </Slab>
          )}

          {genderRows.length > 0 && (
            <Slab eyebrow="AUDIENCE" title="By Gender" meta="spend share">
              <div className="syn-bar-list">
                {genderRows.map((r) => {
                  const pct = (r.spend / genderTotalSpend) * 100
                  const widthPct = Math.max(pct, 3)
                  const color = genderColor(r.gender)
                  return (
                    <div key={r.gender || 'unknown'} className="syn-bar-row">
                      <span
                        className="syn-bar-label"
                        style={{ textTransform: 'capitalize' }}
                      >
                        {r.gender || 'Unknown'}
                      </span>
                      <div className="syn-bar-track">
                        <div
                          className="syn-bar-fill"
                          style={{
                            width: `${widthPct}%`,
                            background: color + '33',
                            borderLeft: `3px solid ${color}`,
                          }}
                        >
                          {pct.toFixed(1)}% · {formatCurrency(r.spend)}
                        </div>
                      </div>
                      <span className="syn-bar-meta">
                        {formatNumber(r.clicks)} clicks
                      </span>
                    </div>
                  )
                })}
              </div>
            </Slab>
          )}
        </div>
      )}

      {/* Top Creatives -------------------------------------------------- */}
      {creatives.length > 0 && (
        <Slab
          eyebrow="CREATIVES"
          title="Top Performers"
          meta={`${creatives.length} ${creatives.length === 1 ? 'ad' : 'ads'} · sorted by spend`}
        >
          <div className="syn-creative-grid">
            {creatives.map((c) => (
              <div key={c.ad_id} className="syn-creative">
                <div className="syn-creative-thumb">
                  {c.thumbnail_url ? (
                    <img src={c.thumbnail_url} alt="" />
                  ) : (
                    monogram(c.ad_name)
                  )}
                </div>
                <div className="syn-creative-body">
                  <span className="syn-creative-title">{c.ad_name}</span>
                  {c.headline && (
                    <span className="syn-creative-sub">{c.headline}</span>
                  )}
                  <span className="syn-creative-stats">
                    <span>
                      Spend <b>{formatCurrency(c.spend)}</b>
                    </span>
                    <span>
                      Clicks <b>{formatNumber(c.clicks)}</b>
                    </span>
                    <span>
                      CTR <b>{c.ctr.toFixed(2)}%</b>
                    </span>
                    {c.leads > 0 && (
                      <span>
                        Leads <b>{formatNumber(c.leads)}</b>
                      </span>
                    )}
                    {c.cpl > 0 && (
                      <span>
                        CPL <b>{formatCurrency(c.cpl)}</b>
                      </span>
                    )}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </Slab>
      )}

      {/* Ad Quality Rankings ------------------------------------------- */}
      {hasRankings && (
        <Slab
          eyebrow="AD QUALITY"
          title="Meta Ad Rankings"
          meta="vs comparable audience"
        >
          <div className="syn-rank-grid">
            {rankingSections.map(({ label, data: dist }) => {
              const entries = Object.entries(dist)
              if (entries.length === 0) {
                return (
                  <div key={label} className="syn-rank-cell">
                    <span className="syn-rank-label">{label}</span>
                    <span className="syn-rank-pill" data-tone="warn">
                      No data
                    </span>
                    <span className="syn-rank-meta">—</span>
                  </div>
                )
              }
              // Pick the bucket with the highest count as the headline tone.
              const [headlineKey, headlineCount] = entries.reduce(
                (best, cur) => (cur[1] > best[1] ? cur : best),
                entries[0],
              )
              const total = entries.reduce((acc, [, n]) => acc + n, 0)
              return (
                <div key={label} className="syn-rank-cell">
                  <span className="syn-rank-label">{label}</span>
                  <span
                    className="syn-rank-pill"
                    data-tone={rankingTone(headlineKey)}
                  >
                    {rankingLabel(headlineKey)}
                  </span>
                  <span className="syn-rank-meta">
                    {headlineCount} of {total} ads
                  </span>
                </div>
              )
            })}
          </div>
        </Slab>
      )}

      {/* Campaigns table ----------------------------------------------- */}
      <Slab
        eyebrow="CAMPAIGNS"
        title="Campaign Performance"
        meta={`${data.campaigns.length} ${
          data.campaigns.length === 1 ? 'campaign' : 'campaigns'
        } · sorted by spend`}
      >
        <DataTable
          columns={campaignColumns}
          rows={data.campaigns}
          rowKey={(r) => r.campaign_id}
          emptyMessage="No campaign data for this date range."
        />
      </Slab>
    </div>
  )
}

export default MetaAdsTab
