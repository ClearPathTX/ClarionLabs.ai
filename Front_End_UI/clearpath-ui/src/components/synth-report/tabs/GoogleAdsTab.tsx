// Synth Report — Google Ads tab.
// Self-contained: preserves all data fetching/state from the legacy GoogleAdsTab
// in src/pages/SynthReport.tsx (lines 647–836). Visual layer rebuilt on the
// .syn-* design system (Slab / KpiGrid / DataTable / DualLineChart / StatusPill).
import { useEffect, useState } from 'react'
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
import { formatCurrency, formatNumber } from '../../../lib/utils'
import {
  synthReportApi,
  type GoogleSummary,
  type GoogleKeywordRow,
  type GoogleSearchTermRow,
  type GoogleCampaignRow,
  type ConversionGoal,
} from '../../../services/synthReportApi'

const GOOGLE_BLUE = '#3b82f6'
const COUNT_TEAL = '#22d3ee'

export interface GoogleAdsTabProps {
  startDate: string
  endDate: string
}

// --- helpers -----------------------------------------------------------------

function qsTone(qs: number | null): 'good' | 'warn' | 'bad' | 'mute' {
  if (qs == null) return 'mute'
  if (qs >= 8) return 'good'
  if (qs >= 5) return 'warn'
  return 'bad'
}

function statusTone(status: string): StatusPillTone {
  const s = status.toUpperCase()
  if (s === 'ENABLED' || s === 'ACTIVE') return 'good'
  if (s === 'PAUSED') return 'warn'
  if (s === 'REMOVED' || s === 'DISABLED') return 'mute'
  return 'info'
}

function shortDate(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return `${d.getMonth() + 1}/${d.getDate()}`
}

// --- main component ----------------------------------------------------------

export function GoogleAdsTab({ startDate, endDate }: GoogleAdsTabProps): React.JSX.Element {
  const [data, setData] = useState<GoogleSummary | null>(null)
  const [keywords, setKeywords] = useState<GoogleKeywordRow[]>([])
  const [searchTerms, setSearchTerms] = useState<GoogleSearchTermRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setLoading(true)
    setError(null)
    Promise.all([
      synthReportApi.getGoogleSummary(startDate, endDate),
      synthReportApi.getGoogleKeywords({ startDate, endDate }),
      synthReportApi.getGoogleSearchTerms({ startDate, endDate }),
    ])
      .then(([d, kw, st]) => {
        setData(d)
        setKeywords(kw.keywords)
        setSearchTerms(st.search_terms)
      })
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false))
  }, [startDate, endDate])

  if (loading) return <div className="syn-loading">Loading…</div>
  if (error) return <div className="syn-error">{error}</div>
  if (!data) return <div className="syn-empty"><div className="syn-empty-title">No data</div></div>

  const s = data.summary

  // ---- KPI grid (6 metrics, cols=6) ----
  const kpis: KpiItem[] = [
    { label: 'Spend', value: formatCurrency(s.spend) },
    { label: 'Clicks', value: formatNumber(s.clicks) },
    { label: 'Impressions', value: formatNumber(s.impressions) },
    { label: 'CPC', value: formatCurrency(s.cpc) },
    { label: 'CTR', value: `${s.ctr.toFixed(2)}%` },
    { label: 'ROAS', value: `${s.roas.toFixed(2)}x` },
  ]

  // ---- Daily trend → DualLineChart points ----
  // GoogleSummary.daily_trend exposes spend / clicks / impressions but no
  // conversion field, so we render Spend (left axis) × Clicks (right axis)
  // as the "dual axis" view.
  const trendPoints: DualLinePoint[] = data.daily_trend.map(p => ({
    x: shortDate(p.date),
    a: p.spend,
    b: p.clicks,
  }))

  // ---- Conversion goals grouped by category, with shared max for bar scale ----
  const goalsByCategory: Record<string, ConversionGoal[]> = {}
  for (const g of data.conversion_goals) {
    const cat = g.category || 'OTHER'
    if (!goalsByCategory[cat]) goalsByCategory[cat] = []
    goalsByCategory[cat].push(g)
  }
  const maxConv = Math.max(...data.conversion_goals.map(x => x.conversions), 1)

  // ---- Keyword columns ----
  const keywordCols: DataTableColumn<GoogleKeywordRow>[] = [
    { key: 'keyword', label: 'Keyword', primary: true, render: (r) => r.keyword },
    {
      key: 'match',
      label: 'Match',
      render: (r) => <span className="syn-tag-mute">{(r.match_type || '—').toUpperCase()}</span>,
    },
    {
      key: 'qs',
      label: 'QS',
      align: 'right',
      render: (r) => (
        <span className="syn-qs" data-tone={qsTone(r.quality_score)}>
          {r.quality_score ?? '—'}
        </span>
      ),
    },
    { key: 'clicks', label: 'Clicks', align: 'right', render: (r) => formatNumber(r.clicks) },
    {
      key: 'impressions',
      label: 'Impr.',
      align: 'right',
      defaultTone: 'mute',
      render: (r) => formatNumber(r.impressions),
    },
    { key: 'ctr', label: 'CTR', align: 'right', render: (r) => `${r.ctr.toFixed(2)}%` },
    { key: 'cost', label: 'Cost', align: 'right', render: (r) => formatCurrency(r.cost) },
    {
      key: 'conv',
      label: 'Conv.',
      align: 'right',
      render: (r) => (r.conversions > 0 ? r.conversions.toFixed(1) : '—'),
    },
    {
      key: 'cpa',
      label: 'CPA',
      align: 'right',
      render: (r) => (r.cpa > 0 ? formatCurrency(r.cpa) : '—'),
    },
  ]

  // ---- Search-term columns ----
  const searchTermCols: DataTableColumn<GoogleSearchTermRow>[] = [
    { key: 'search_term', label: 'Search Term', primary: true, render: (r) => r.search_term },
    { key: 'clicks', label: 'Clicks', align: 'right', render: (r) => formatNumber(r.clicks) },
    {
      key: 'impressions',
      label: 'Impr.',
      align: 'right',
      defaultTone: 'mute',
      render: (r) => formatNumber(r.impressions),
    },
    { key: 'ctr', label: 'CTR', align: 'right', render: (r) => `${r.ctr.toFixed(2)}%` },
    { key: 'cost', label: 'Cost', align: 'right', render: (r) => formatCurrency(r.cost) },
    {
      key: 'conv',
      label: 'Conv.',
      align: 'right',
      render: (r) => (r.conversions > 0 ? r.conversions.toFixed(1) : '—'),
    },
    {
      key: 'cpa',
      label: 'CPA',
      align: 'right',
      render: (r) => (r.cpa > 0 ? formatCurrency(r.cpa) : '—'),
    },
  ]

  // ---- Campaign columns ----
  const campaignCols: DataTableColumn<GoogleCampaignRow>[] = [
    { key: 'name', label: 'Campaign', primary: true, render: (r) => r.campaign_name },
    {
      key: 'status',
      label: 'Status',
      render: (r) => <StatusPill tone={statusTone(r.status)}>{r.status}</StatusPill>,
    },
    { key: 'spend', label: 'Spend', align: 'right', render: (r) => formatCurrency(r.spend) },
    { key: 'clicks', label: 'Clicks', align: 'right', render: (r) => formatNumber(r.clicks) },
    {
      key: 'impressions',
      label: 'Impr.',
      align: 'right',
      defaultTone: 'mute',
      render: (r) => formatNumber(r.impressions),
    },
    { key: 'cpc', label: 'CPC', align: 'right', render: (r) => formatCurrency(r.cpc) },
    { key: 'ctr', label: 'CTR', align: 'right', render: (r) => `${r.ctr.toFixed(2)}%` },
    { key: 'conv', label: 'Conv.', align: 'right', render: (r) => formatNumber(r.conversions) },
    {
      key: 'value',
      label: 'Value',
      align: 'right',
      render: (r) => formatCurrency(r.conversion_value),
    },
  ]

  return (
    <div className="syn-stack">
      {/* KPI strip */}
      <Slab eyebrow="GOOGLE ADS" title="Headline Metrics" meta="all campaigns · selected window">
        <KpiGrid items={kpis} cols={6} />
      </Slab>

      {/* Daily Spend Trend */}
      <Slab
        eyebrow="GOOGLE ADS"
        title="Daily Spend Trend"
        meta="spend (left axis) × clicks (right axis)"
      >
        {trendPoints.length === 0 ? (
          <div className="syn-empty">
            <div className="syn-empty-title">No trend data for this period</div>
          </div>
        ) : (
          <ChartHoverActions
            reportType="Google Ads weekly synth report"
            chartLabel="daily spend vs. clicks trend"
            window={`${startDate} → ${endDate}`}
          >
            <DualLineChart
              data={trendPoints}
              aLabel="Spend"
              bLabel="Clicks"
              aColor={GOOGLE_BLUE}
              bColor={COUNT_TEAL}
              aFormat={(v) => `$${(v / 1000).toFixed(0)}k`}
              bFormat={(v) => formatNumber(Math.round(v))}
              height={240}
            />
          </ChartHoverActions>
        )}
      </Slab>

      {/* Conversion Goals — bar list grouped by category */}
      <Slab eyebrow="GOOGLE ADS" title="Conversion Goals" meta="primary actions tracked">
        {data.conversion_goals.length === 0 ? (
          <div className="syn-empty">
            <div className="syn-empty-title">No conversion data</div>
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
            {Object.entries(goalsByCategory).map(([cat, goals]) => (
              <div key={cat}>
                <div
                  className="syn-eyebrow"
                  style={{ marginBottom: 8 }}
                >
                  {cat.replace(/_/g, ' ')}
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                  {goals.map((g) => {
                    const pct = Math.max((g.conversions / maxConv) * 100, 2)
                    return (
                      <div
                        key={g.name}
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: 12,
                          padding: '6px 0',
                        }}
                      >
                        <div
                          style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: 8,
                            width: '32%',
                            minWidth: 0,
                          }}
                        >
                          {g.primary_for_goal && (
                            <span
                              style={{
                                width: 6,
                                height: 6,
                                borderRadius: 999,
                                background: GOOGLE_BLUE,
                                flexShrink: 0,
                              }}
                            />
                          )}
                          <span
                            style={{
                              fontSize: 13,
                              color: 'var(--ink-soft)',
                              whiteSpace: 'nowrap',
                              overflow: 'hidden',
                              textOverflow: 'ellipsis',
                            }}
                          >
                            {g.name}
                          </span>
                        </div>
                        <div
                          style={{
                            flex: 1,
                            height: 22,
                            borderRadius: 4,
                            background: 'var(--canvas-2)',
                            overflow: 'hidden',
                          }}
                        >
                          <div
                            style={{
                              height: '100%',
                              width: `${pct}%`,
                              display: 'flex',
                              alignItems: 'center',
                              padding: '0 8px',
                              background: `${GOOGLE_BLUE}33`,
                              borderLeft: `3px solid ${GOOGLE_BLUE}`,
                              borderRadius: 4,
                            }}
                          >
                            <span
                              style={{
                                fontSize: 11,
                                fontWeight: 600,
                                color: 'var(--ink)',
                                fontVariantNumeric: 'tabular-nums',
                              }}
                            >
                              {formatNumber(g.conversions)}
                            </span>
                          </div>
                        </div>
                        {g.value > 0 && (
                          <span
                            className="syn-table-num-mute"
                            style={{ width: 88, textAlign: 'right', fontSize: 12 }}
                          >
                            {formatCurrency(g.value)}
                          </span>
                        )}
                      </div>
                    )
                  })}
                </div>
              </div>
            ))}
          </div>
        )}
      </Slab>

      {/* Top Keywords */}
      <Slab
        eyebrow="GOOGLE ADS"
        title="Top Keywords"
        meta={`${keywords.length} keywords · sorted by cost`}
      >
        <DataTable<GoogleKeywordRow>
          columns={keywordCols}
          rows={keywords}
          rowKey={(r, i) => `${r.keyword}-${r.match_type}-${i}`}
          emptyMessage="No keyword data"
        />
      </Slab>

      {/* Top Search Terms */}
      <Slab
        eyebrow="GOOGLE ADS"
        title="Top Search Terms"
        meta={`${searchTerms.length} terms · sorted by cost`}
      >
        <DataTable<GoogleSearchTermRow>
          columns={searchTermCols}
          rows={searchTerms}
          rowKey={(r, i) => `${r.search_term}-${i}`}
          emptyMessage="No search-term data"
        />
      </Slab>

      {/* Campaigns */}
      <Slab
        eyebrow="GOOGLE ADS"
        title="Campaigns"
        meta={`${data.campaigns.length} campaigns · sorted by spend`}
      >
        <DataTable<GoogleCampaignRow>
          columns={campaignCols}
          rows={data.campaigns}
          rowKey={(r) => r.campaign_id}
          emptyMessage="No campaign data"
        />
      </Slab>
    </div>
  )
}
