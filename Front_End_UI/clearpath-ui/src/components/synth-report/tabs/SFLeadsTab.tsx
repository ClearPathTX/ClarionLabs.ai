// SF Leads tab — main entry.
// Two sub-tabs: 'main' (By Created Date) and 'admits' (Actualized Admits).
// Inside 'main': source-view filter + KPIs + funnel + conversion + staleness +
// velocity + status/state distributions + source/owner tables + paginated
// lead list with click-to-filter and click-to-drill-down to a single source.
import { Fragment, useCallback, useEffect, useState, type JSX } from 'react'
import {
  Slab,
  SynthSubtabs,
  KpiGrid,
  StageCards,
  Donut,
  DataTable,
  StatusPill,
  type DataTableColumn,
  type StageCard,
  type KpiItem,
} from '../shared'
import { ChartHoverActions } from '../shared/ChartHoverActions'
import {
  synthReportApi,
  type SFFunnelStage,
  type SFLeadsBatchResponse,
  type SFLeadRow,
  type SourceBreakdownRow,
  type OwnerPerfRow,
  type StageDefinition,
  type UTMBreakdownRow,
} from '../../../services/synthReportApi'
import { formatCurrency, formatNumber } from '../../../lib/utils'
import { ActualizedAdmitsView } from './shared-sf/ActualizedAdmitsView'
import { SourceGroupDetailLeads } from './sf-leads/SourceGroupDetailLeads'
import {
  SourceViewSwitcher,
  FilterChips,
  StalenessCards,
  VelocityCards,
  StageConversionGrid,
  StageDetailDrawer,
  Pagination,
  STAGE_COLORS,
  STAGE_LABELS,
  FUNNEL_STAGES,
} from './sf-leads/components'

export interface SFLeadsTabProps {
  startDate: string
  endDate: string
}

const PAGE_SIZE = 25

export function SFLeadsTab({ startDate, endDate }: SFLeadsTabProps): JSX.Element {
  const [subTab, setSubTab] = useState<'main' | 'admits'>('main')
  const [data, setData] = useState<SFLeadsBatchResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [page, setPage] = useState(1)

  // Source view switcher
  const [sourceGroup, setSourceGroup] = useState('')
  // Inline section filters
  const [filterOwner, setFilterOwner] = useState('')
  const [filterStage, setFilterStage] = useState('')
  // Sort
  const [sortBy, setSortBy] = useState<string>('created_date')
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc')
  // Stage detail drawer
  const [drawerStage, setDrawerStage] = useState<SFFunnelStage | null>(null)
  // Source-group drill-down view
  const [detailGroup, setDetailGroup] = useState<string | null>(null)
  // Source-row expanded set
  const [expandedSources, setExpandedSources] = useState<Set<string>>(new Set())

  const toggleSourceExpand = (gn: string): void => {
    setExpandedSources((prev) => {
      const next = new Set(prev)
      if (next.has(gn)) next.delete(gn)
      else next.add(gn)
      return next
    })
  }

  const loadData = useCallback(() => {
    setLoading(true)
    setError(null)
    synthReportApi
      .getSFLeadsBatch({
        startDate,
        endDate,
        sourceGroup: sourceGroup || undefined,
        owner: filterOwner || undefined,
        stage: filterStage || undefined,
        sortBy,
        sortDir,
        page: 1,
        pageSize: PAGE_SIZE,
      })
      .then((d) => {
        setData(d)
        setPage(1)
        setExpandedSources(new Set())
      })
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false))
  }, [startDate, endDate, sourceGroup, filterOwner, filterStage, sortBy, sortDir])

  useEffect(() => {
    loadData()
  }, [loadData])

  const loadPage = useCallback(
    (p: number) => {
      synthReportApi
        .getSFLeadsList({
          startDate,
          endDate,
          sourceGroup: sourceGroup || undefined,
          owner: filterOwner || undefined,
          stage: filterStage || undefined,
          sortBy,
          sortDir,
          page: p,
          pageSize: PAGE_SIZE,
        })
        .then((l) => {
          if (data) {
            setData({ ...data, leads: l })
            setPage(p)
          }
        })
        .catch((e: Error) => setError(e.message))
    },
    [startDate, endDate, sourceGroup, filterOwner, filterStage, sortBy, sortDir, data],
  )

  const handleSort = (field: string): void => {
    if (sortBy === field) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortBy(field)
      setSortDir('desc')
    }
  }

  // -------------------- routing within the tab --------------------

  // Sub-tab strip is shown for both 'main' and 'admits'.
  const subtabStrip = (
    <SynthSubtabs
      items={[
        { key: 'main', label: 'By Created Date' },
        { key: 'admits', label: 'Actualized Admits' },
      ]}
      active={subTab}
      onChange={(k) => setSubTab(k as 'main' | 'admits')}
    />
  )

  if (subTab === 'admits') {
    return (
      <div style={pageWrapStyle}>
        {subtabStrip}
        <ActualizedAdmitsView type="leads" startDate={startDate} endDate={endDate} />
      </div>
    )
  }

  // Source-group drill-down replaces normal main content.
  if (detailGroup) {
    return (
      <div style={pageWrapStyle}>
        {subtabStrip}
        <SourceGroupDetailLeads
          groupName={detailGroup}
          startDate={startDate}
          endDate={endDate}
          onBack={() => setDetailGroup(null)}
        />
      </div>
    )
  }

  if (loading) return <div className="syn-loading">Loading SF leads…</div>
  if (error) return <div className="syn-error">{error}</div>
  if (!data) return <div className="syn-loading">…</div>

  const {
    summary,
    trend,
    source_breakdown,
    owner_performance,
    source_performance,
    staleness,
    conversion,
    utm_breakdown,
    velocity,
    leads,
  } = data
  const cm = summary.conversion_metrics

  // ----- KPIs -----
  const admittedCount = summary.funnel.find((f) => f.stage === 'admitted')?.count || 0
  const pendingVobCount = summary.funnel.find((f) => f.stage === 'pending_vob')?.count || 0

  // Conversion-metric tiles are skipped when their predefined funnel stage
  // isn't enabled for the org (backend returns null for that rate).
  const kpis: KpiItem[] = [
    { label: 'Total Leads', value: formatNumber(summary.total_leads) },
    ...(cm.vob_rate != null
      ? [{ label: 'VOB Rate', value: `${cm.vob_rate.toFixed(1)}%` } as KpiItem]
      : []),
    ...(cm.viable_rate != null
      ? [{ label: 'Viable Rate', value: `${cm.viable_rate.toFixed(1)}%` } as KpiItem]
      : []),
    ...(cm.admit_rate != null
      ? [
          {
            label: 'Admit Rate',
            value: `${cm.admit_rate.toFixed(1)}%`,
            tone: cm.admit_rate >= 15 ? 'good' : cm.admit_rate >= 5 ? 'warn' : 'bad',
          } as KpiItem,
        ]
      : []),
    { label: 'Admitted', value: formatNumber(admittedCount), tone: 'good' },
    {
      label: 'Converted',
      value: formatNumber(conversion.converted_count),
      sub: `${conversion.conversion_rate.toFixed(1)}% rate`,
    },
    { label: 'Pending VOB', value: formatNumber(pendingVobCount) },
    ...(data.referred_out_count != null && data.referred_out_count > 0
      ? [{ label: 'Referred Out', value: formatNumber(data.referred_out_count) } as KpiItem]
      : []),
  ]

  // ----- Funnel viz -----
  // Custom funnel-stage buckets (e.g. "Referred Out") render inline with
  // the predefined cascade. Standalone buckets where is_funnel_stage===false
  // (e.g. "Not Viable") render as a separate row below — they aren't part
  // of the cumulative cascade and shouldn't draw connecting arrows.
  const funnelStageItems = summary.funnel.filter((s) => s.is_funnel_stage !== false)
  const standaloneStageItems = summary.funnel.filter((s) => s.is_funnel_stage === false)

  // Server is authoritative for label/color. We DO NOT pre-compute
  // rateFromPrev — when parentStageKey is set, StageCards computes the
  // rate against the tree parent's count internally. Computing it against
  // the layout neighbor here breaks branching trees (e.g. would render
  // "Viable VOB: 121% of Pending VOB" when both share the same parent).
  const funnelStages: StageCard[] = funnelStageItems.map((s) => ({
    key: s.stage,
    label: s.label,
    count: s.count,
    color: s.color,
    parentStageKey: s.parent_stage_key ?? null,
  }))
  const standaloneStages: StageCard[] = standaloneStageItems.map((s) => ({
    key: s.stage,
    label: s.label,
    count: s.count,
    color: s.color,
  }))

  // ----- Stage→Stage conversion grid -----
  // Backend emits one row per parent → child edge in the org's funnel
  // tree, already keyed/labeled and pre-computed as a 0..100 percent.
  // Legacy responses without the field render an empty grid.
  const conversionSteps = (data.stage_to_stage_rates ?? []).map((r) => ({
    from: r.from_label,
    to: r.to_label,
    rate: r.rate,
  }))

  // ----- Dynamic stage columns for source/owner tables -----
  // Honours per-org pipeline layout from the SF mapping wizard via
  // display_order. Legacy responses without stage_definitions fall back
  // to the predefined 5-stage list so older tenants keep rendering.
  const stageColumns: StageDefinition[] =
    data.stage_definitions && data.stage_definitions.funnel.length > 0
      ? [...data.stage_definitions.funnel].sort((a, b) => a.display_order - b.display_order)
      : FUNNEL_STAGES.map((k, i) => ({
          key: k,
          label: STAGE_LABELS[k],
          color: STAGE_COLORS[k],
          display_order: i,
          parent_stage_key: i > 0 ? FUNNEL_STAGES[i - 1] : null,
          is_predefined: true,
          is_funnel_stage: true,
        }))

  // ----- Source breakdown table columns -----
  const hasSpend = source_breakdown.some((r) => r.spend != null && r.spend > 0)

  const sourceColumns: DataTableColumn<SourceBreakdownRow>[] = [
    {
      key: 'group_label',
      label: 'Source',
      align: 'left',
      primary: true,
      render: (r) => {
        const isExpanded = expandedSources.has(r.group_name)
        const hasChildren = (r.source_values?.length || 0) > 0
        return (
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
            {hasChildren ? (
              <button
                type="button"
                className="syn-row-chevron"
                data-expanded={isExpanded ? 'true' : 'false'}
                aria-label={isExpanded ? 'Collapse sub-sources' : 'Expand sub-sources'}
                onClick={(e) => {
                  e.stopPropagation()
                  toggleSourceExpand(r.group_name)
                }}
              >
                <span className="syn-row-chevron-icon">▸</span>
              </button>
            ) : (
              <span style={{ width: 22 }} />
            )}
            {r.group_label}
          </span>
        )
      },
    },
    {
      key: 'total',
      label: 'Total',
      align: 'right',
      sortable: false,
      render: (r) => formatNumber(r.total),
    },
    ...stageColumns.map((stage) => ({
      key: stage.key,
      label: stage.label,
      align: 'right' as const,
      defaultTone: 'mute' as const,
      render: (r: SourceBreakdownRow) =>
        formatNumber((r as unknown as Record<string, number>)[stage.key] || 0),
    })),
    ...(hasSpend
      ? ([
          {
            key: 'spend',
            label: 'Spend',
            align: 'right',
            render: (r: SourceBreakdownRow) => (r.spend ? formatCurrency(r.spend) : '—'),
          },
          {
            key: 'cpl',
            label: 'CPL',
            align: 'right',
            defaultTone: 'mute',
            render: (r: SourceBreakdownRow) => (r.cpl != null ? formatCurrency(r.cpl) : '—'),
          },
          {
            key: 'cpa',
            label: 'CPA',
            align: 'right',
            defaultTone: 'mute',
            render: (r: SourceBreakdownRow) => (r.cpa != null ? formatCurrency(r.cpa) : '—'),
          },
        ] as DataTableColumn<SourceBreakdownRow>[])
      : []),
    {
      key: 'detail',
      label: '',
      align: 'right',
      render: (r) => (
        <button
          type="button"
          className="syn-drill-btn"
          onClick={(e) => {
            e.stopPropagation()
            setDetailGroup(r.group_name)
          }}
        >
          View detail <span className="syn-drill-btn-arrow" aria-hidden>→</span>
        </button>
      ),
    },
  ]

  // ----- Owner performance table columns -----
  const ownerColumns: DataTableColumn<OwnerPerfRow>[] = [
    {
      key: 'owner_name',
      label: 'Owner',
      align: 'left',
      primary: true,
      render: (r) => r.owner_name,
    },
    { key: 'total', label: 'Total', align: 'right', render: (r) => formatNumber(r.total) },
    {
      key: 'admit_rate',
      label: 'Admit Rate',
      align: 'right',
      render: (r) => `${r.admit_rate.toFixed(1)}%`,
      toneFor: (r) => (r.admit_rate >= 15 ? 'good' : r.admit_rate >= 5 ? 'warn' : 'bad'),
    },
    {
      key: 'stale_leads',
      label: 'Stale',
      align: 'right',
      render: (r) => formatNumber(r.stale_leads),
      toneFor: (r) => (r.stale_leads > 0 ? 'warn' : 'mute'),
    },
    ...stageColumns.map((stage) => ({
      key: stage.key,
      label: stage.label,
      align: 'right' as const,
      defaultTone: 'mute' as const,
      render: (r: OwnerPerfRow) =>
        formatNumber((r as unknown as Record<string, number>)[stage.key] || 0),
    })),
  ]

  // ----- UTM table columns -----
  const utmColumns: DataTableColumn<UTMBreakdownRow>[] = [
    {
      key: 'utm_source',
      label: 'UTM Source',
      align: 'left',
      primary: true,
      render: (r) => r.utm_source,
    },
    { key: 'count', label: 'Leads', align: 'right', render: (r) => formatNumber(r.count) },
    {
      key: 'admitted',
      label: 'Admitted',
      align: 'right',
      render: (r) => formatNumber(r.admitted),
    },
    {
      key: 'admit_rate',
      label: 'Admit Rate',
      align: 'right',
      render: (r) => `${r.admit_rate.toFixed(1)}%`,
      toneFor: (r) => (r.admit_rate >= 15 ? 'good' : r.admit_rate >= 5 ? 'warn' : 'bad'),
    },
  ]

  // ----- Lead list table columns -----
  const leadColumns: DataTableColumn<SFLeadRow>[] = [
    {
      key: 'name',
      label: 'Name',
      align: 'left',
      primary: true,
      render: (l) => l.name || '—',
    },
    {
      key: 'owner_name',
      label: 'Owner',
      align: 'left',
      sortable: true,
      defaultTone: 'mute',
      render: (l) => l.owner_name || '—',
    },
    {
      key: 'stage_status',
      label: 'Stage',
      align: 'left',
      sortable: true,
      render: (l) => l.stage_status || '—',
    },
    {
      key: 'funnel_stage',
      label: 'Funnel',
      align: 'left',
      render: (l) => stageBadge(l.funnel_stage),
    },
    {
      key: 'lead_source',
      label: 'Source',
      align: 'left',
      sortable: true,
      defaultTone: 'mute',
      render: (l) => l.lead_source || '—',
    },
    {
      key: 'company',
      label: 'Company',
      align: 'left',
      defaultTone: 'mute',
      render: (l) => l.company || '—',
    },
    {
      key: 'created_date',
      label: 'Created',
      align: 'right',
      sortable: true,
      defaultTone: 'mute',
      render: (l) => formatDate(l.created_date),
    },
    {
      key: 'days',
      label: 'Days',
      align: 'right',
      defaultTone: 'mute',
      render: (l) => (l.days_since_created != null ? `${l.days_since_created}d` : '—'),
    },
  ]

  // ----- Status distribution donut -----
  const statusDistributionData =
    data.status_distribution && data.status_distribution.length > 0
      ? data.status_distribution.slice(0, 10).map((s) => ({
          label: s.status,
          value: s.count,
        }))
      : []

  // ----- State breakdown horizontal bars -----
  const stateRows = data.state_breakdown ? data.state_breakdown.slice(0, 10) : []
  const maxState = Math.max(1, ...stateRows.map((r) => r.count))

  return (
    <div style={pageWrapStyle}>
      {subtabStrip}

      <SourceViewSwitcher
        sourceGroups={data.filter_options.source_groups}
        activeGroup={sourceGroup}
        onSelect={(g) => {
          setSourceGroup(g)
          setFilterOwner('')
          setFilterStage('')
        }}
      />

      <Slab
        eyebrow={`SALESFORCE LEADS${sourceGroup ? ` · ${sourceGroup.toUpperCase()}` : ''}`}
        title="HEADLINE METRICS"
        meta={`${formatNumber(summary.total_leads)} leads · ${trend.daily.length} days`}
      >
        <KpiGrid items={kpis} cols={8} />
      </Slab>

      {/* Daily Trend */}
      {trend.daily.length > 0 && (
        <Slab eyebrow="NEW LEADS" title="PER DAY" meta={`${trend.daily.length} days`}>
          <SingleSeriesChart
            data={trend.daily.map((p) => ({ x: p.date, y: p.count }))}
            color="#00c3b4"
          />
        </Slab>
      )}

      {/* Funnel */}
      <Slab
        eyebrow="LEAD FUNNEL"
        title="STAGE → STAGE FLOW"
        meta="click any stage to see status breakdown"
      >
        <ChartHoverActions
          reportType="Salesforce leads weekly synth report"
          chartLabel="lead funnel stage-to-stage flow"
          window={`${startDate} → ${endDate}`}
        >
          <StageCards
            stages={funnelStages}
            nonFunnelStages={standaloneStages.length > 0 ? standaloneStages : undefined}
            onStageClick={(key) => {
              const s = summary.funnel.find((x) => x.stage === key)
              if (s) setDrawerStage(s)
            }}
          />
        </ChartHoverActions>
      </Slab>

      {/* Stage→Stage rates */}
      <Slab eyebrow="STAGE → STAGE" title="CONVERSION RATES" meta="leads only">
        <StageConversionGrid steps={conversionSteps} />
      </Slab>

      <StageDetailDrawer stage={drawerStage} onClose={() => setDrawerStage(null)} />

      {/* Status Distribution + State Breakdown */}
      <div style={twoColLayout}>
        {statusDistributionData.length > 0 && (
          <Slab eyebrow="LEAD STATUS" title="DISTRIBUTION" meta="top 10 statuses">
            <Donut data={statusDistributionData} size={200} />
          </Slab>
        )}
        {stateRows.length > 0 && (
          <Slab eyebrow="GEOGRAPHY" title="TOP STATES" meta={`top ${stateRows.length}`}>
            <div className="syn-bar-list">
              {stateRows.map((r) => {
                const pct = (r.count / maxState) * 100
                return (
                  <div key={r.state} className="syn-bar-row">
                    <span className="syn-bar-label">{r.state}</span>
                    <div className="syn-bar-track">
                      <div
                        className="syn-bar-fill"
                        style={{
                          width: `${Math.max(pct, 1)}%`,
                          backgroundColor: '#00c3b433',
                          borderLeft: '3px solid #00c3b4',
                        }}
                      >
                        {formatNumber(r.count)}
                      </div>
                    </div>
                    <span className="syn-bar-meta">
                      {((r.count / summary.total_leads) * 100).toFixed(1)}%
                    </span>
                  </div>
                )
              })}
            </div>
          </Slab>
        )}
      </div>

      {/* Activity Staleness */}
      <Slab eyebrow="STALENESS" title="LEAD ACTIVITY · WHEN WAS LAST TOUCH?" meta="5 buckets">
        <StalenessCards data={staleness} />
      </Slab>

      {/* Conversion Velocity */}
      <Slab eyebrow="VELOCITY" title="STAGE TRANSITION SPEED" meta="avg days between stages">
        <VelocityCards data={velocity} />
      </Slab>

      {/* Source Breakdown */}
      {source_breakdown.length > 0 && (
        <Slab
          eyebrow="LEAD SOURCES"
          title="SOURCE BREAKDOWN"
          meta="click any row to expand sub-sources · use View detail for the full breakdown page"
        >
          <DataTable
            columns={sourceColumns}
            rows={source_breakdown}
            rowKey={(r) => r.group_name}
            onRowClick={(r) => {
              if ((r.source_values?.length || 0) > 0) toggleSourceExpand(r.group_name)
            }}
            emptyMessage="No source data"
          />
          {/* Expanded source-value rows rendered as a sub-table beneath each parent */}
          {source_breakdown.map((row) => {
            if (!expandedSources.has(row.group_name)) return null
            const svs = row.source_values || []
            if (svs.length === 0) return null
            return (
              <div
                key={`exp-${row.group_name}`}
                style={{
                  marginTop: 8,
                  paddingLeft: 12,
                  borderLeft: '2px solid var(--accent-line)',
                }}
              >
                <div
                  style={{
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: 9,
                    fontWeight: 700,
                    letterSpacing: '0.18em',
                    textTransform: 'uppercase',
                    color: 'var(--ink-mute)',
                    marginBottom: 6,
                  }}
                >
                  {row.group_label} · per source value
                </div>
                <div className="syn-table-wrap">
                  <table className="syn-table">
                    <thead>
                      <tr>
                        <th>Source Value</th>
                        <th className="syn-th-num">Total</th>
                        {stageColumns.map((stage) => (
                          <th key={stage.key} className="syn-th-num">
                            {stage.label}
                          </th>
                        ))}
                        {hasSpend && (
                          <Fragment>
                            <th className="syn-th-num">Spend</th>
                            <th className="syn-th-num">CPL</th>
                            <th className="syn-th-num">CPA</th>
                          </Fragment>
                        )}
                      </tr>
                    </thead>
                    <tbody>
                      {svs.map((sv) => (
                        <Fragment key={sv.source_value}>
                          <tr>
                            <td className="syn-table-name">{sv.source_value}</td>
                            <td className="syn-table-num">{formatNumber(sv.total)}</td>
                            {stageColumns.map((stage) => (
                              <td key={stage.key} className="syn-table-num-mute">
                                {(sv as unknown as Record<string, number>)[stage.key] || 0}
                              </td>
                            ))}
                            {hasSpend && (
                              <Fragment>
                                <td className="syn-table-num">
                                  {sv.spend ? formatCurrency(sv.spend) : '—'}
                                </td>
                                <td className="syn-table-num-mute">
                                  {sv.cpl != null ? formatCurrency(sv.cpl) : '—'}
                                </td>
                                <td className="syn-table-num-mute">
                                  {sv.cpa != null ? formatCurrency(sv.cpa) : '—'}
                                </td>
                              </Fragment>
                            )}
                          </tr>
                          {sv.campaigns && sv.campaigns.length > 0 && (
                            <tr>
                              <td
                                colSpan={2 + stageColumns.length + (hasSpend ? 3 : 0)}
                                style={{ paddingTop: 4, paddingBottom: 8 }}
                              >
                                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                                  {sv.campaigns.map((c) => (
                                    <StatusPill
                                      key={c.campaign_id}
                                      tone={c.platform === 'google_ads' ? 'info' : 'mute'}
                                    >
                                      {c.platform === 'google_ads' ? 'Google' : 'Meta'}:{' '}
                                      {c.campaign_name}
                                    </StatusPill>
                                  ))}
                                </div>
                              </td>
                            </tr>
                          )}
                        </Fragment>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )
          })}
        </Slab>
      )}

      {/* Owner Performance */}
      {owner_performance.length > 0 && (
        <Slab
          eyebrow="OWNER PERFORMANCE"
          title="LEAD QUALIFICATION BY REP"
          meta="click a row to filter list"
        >
          <DataTable
            columns={ownerColumns}
            rows={owner_performance}
            rowKey={(r) => r.owner_name}
            onRowClick={(r) =>
              setFilterOwner(filterOwner === r.owner_name ? '' : r.owner_name)
            }
            emptyMessage="No owner data"
          />
        </Slab>
      )}

      {/* Source Admit Performance — horizontal bars */}
      {source_performance.length > 0 && (
        <Slab eyebrow="ADMIT RATE" title="BY SOURCE" meta={`${source_performance.length} sources`}>
          <div className="syn-bar-list">
            {source_performance.map((s) => {
              const tone =
                s.admit_rate >= 15 ? 'good' : s.admit_rate >= 5 ? 'warn' : 'bad'
              const color =
                tone === 'good' ? '#10b981' : tone === 'warn' ? '#f59e0b' : '#ef4444'
              return (
                <div key={s.group_name} className="syn-bar-row">
                  <span
                    className="syn-bar-label"
                    style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
                    title={s.group_label}
                  >
                    {s.group_label}
                  </span>
                  <div className="syn-bar-track">
                    <div
                      className="syn-bar-fill"
                      style={{
                        width: `${Math.max(s.admit_rate, 1)}%`,
                        backgroundColor: `${color}33`,
                        borderLeft: `3px solid ${color}`,
                      }}
                    >
                      {s.admitted} / {s.total}
                    </div>
                  </div>
                  <span className="syn-bar-meta">{s.admit_rate.toFixed(1)}%</span>
                </div>
              )
            })}
          </div>
        </Slab>
      )}

      {/* Lead-to-Opportunity Conversion Analytics */}
      {conversion.converted_count > 0 && (
        <Slab
          eyebrow="LEAD → OPPORTUNITY"
          title="CONVERSION ANALYTICS"
          meta={`${formatNumber(conversion.converted_count)} converted · ${conversion.conversion_rate.toFixed(1)}% rate`}
        >
          <KpiGrid
            items={[
              { label: 'Converted', value: formatNumber(conversion.converted_count) },
              {
                label: 'Conversion Rate',
                value: `${conversion.conversion_rate.toFixed(1)}%`,
                tone: 'good',
              },
              {
                label: 'Avg Days to Convert',
                value:
                  conversion.avg_days_to_convert != null
                    ? `${conversion.avg_days_to_convert}d`
                    : '—',
              },
              {
                label: 'Not Converted',
                value: formatNumber(conversion.total - conversion.converted_count),
                tone: 'mute',
              },
            ]}
            cols={6}
          />

          {conversion.by_source.length > 0 && (
            <div style={{ marginTop: 12 }}>
              <div
                style={{
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: 9,
                  fontWeight: 700,
                  letterSpacing: '0.18em',
                  textTransform: 'uppercase',
                  color: 'var(--ink-mute)',
                  marginBottom: 6,
                }}
              >
                Conversion by Source
              </div>
              <DataTable
                columns={[
                  {
                    key: 'group_label',
                    label: 'Source',
                    align: 'left',
                    primary: true,
                    render: (r) => r.group_label,
                  },
                  {
                    key: 'total',
                    label: 'Total',
                    align: 'right',
                    render: (r) => formatNumber(r.total),
                  },
                  {
                    key: 'converted',
                    label: 'Converted',
                    align: 'right',
                    render: (r) => formatNumber(r.converted),
                  },
                  {
                    key: 'rate',
                    label: 'Rate',
                    align: 'right',
                    render: (r) => `${r.conversion_rate.toFixed(1)}%`,
                    toneFor: (r) =>
                      r.conversion_rate >= 15 ? 'good' : r.conversion_rate >= 5 ? 'warn' : 'bad',
                  },
                ]}
                rows={conversion.by_source}
                rowKey={(r) => r.group_name}
              />
            </div>
          )}

          {conversion.by_owner.length > 0 && (
            <div style={{ marginTop: 12 }}>
              <div
                style={{
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: 9,
                  fontWeight: 700,
                  letterSpacing: '0.18em',
                  textTransform: 'uppercase',
                  color: 'var(--ink-mute)',
                  marginBottom: 6,
                }}
              >
                Conversion by Owner
              </div>
              <DataTable
                columns={[
                  {
                    key: 'owner_name',
                    label: 'Owner',
                    align: 'left',
                    primary: true,
                    render: (r) => r.owner_name,
                  },
                  {
                    key: 'total',
                    label: 'Total',
                    align: 'right',
                    render: (r) => formatNumber(r.total),
                  },
                  {
                    key: 'converted',
                    label: 'Converted',
                    align: 'right',
                    render: (r) => formatNumber(r.converted),
                  },
                  {
                    key: 'rate',
                    label: 'Rate',
                    align: 'right',
                    render: (r) => `${r.conversion_rate.toFixed(1)}%`,
                    toneFor: (r) =>
                      r.conversion_rate >= 15 ? 'good' : r.conversion_rate >= 5 ? 'warn' : 'bad',
                  },
                ]}
                rows={conversion.by_owner}
                rowKey={(r) => r.owner_name}
              />
            </div>
          )}
        </Slab>
      )}

      {/* UTM Attribution */}
      {utm_breakdown.length > 0 && (
        <Slab
          eyebrow="UTM SOURCE"
          title="ATTRIBUTION"
          meta={`${utm_breakdown.length} sources`}
        >
          <DataTable
            columns={utmColumns}
            rows={utm_breakdown}
            rowKey={(r) => r.utm_source}
          />
        </Slab>
      )}

      {/* Lead List with filter chips + pagination */}
      <Slab
        eyebrow="LEADS"
        title={`PAGINATED LIST · PAGE ${page}`}
        meta={`${formatNumber(leads?.total || 0)} total`}
      >
        <FilterChips
          owner={filterOwner}
          stage={filterStage}
          onClearOwner={() => setFilterOwner('')}
          onClearStage={() => setFilterStage('')}
        />
        {!leads || leads.leads.length === 0 ? (
          <div className="syn-empty">No leads in this period</div>
        ) : (
          <Fragment>
            <DataTable
              columns={leadColumns}
              rows={leads.leads}
              rowKey={(l) => l.id}
              sortBy={sortBy}
              sortDir={sortDir}
              onSort={handleSort}
            />
            <Pagination
              page={page}
              pageSize={PAGE_SIZE}
              total={leads.total}
              onPage={loadPage}
            />
          </Fragment>
        )}
      </Slab>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

const pageWrapStyle: React.CSSProperties = {
  display: 'flex',
  flexDirection: 'column',
  gap: 16,
}

const twoColLayout: React.CSSProperties = {
  display: 'grid',
  gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))',
  gap: 16,
}

function formatDate(iso: string | null): string {
  if (!iso) return '—'
  return new Date(iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
}

function stageBadge(stage: string | null): JSX.Element {
  if (!stage)
    return (
      <span className="syn-tag-mute" style={{ fontSize: 10 }}>
        —
      </span>
    )
  const tone: 'good' | 'warn' | 'bad' | 'info' | 'mute' =
    stage === 'admitted'
      ? 'good'
      : stage === 'pitched'
        ? 'info'
        : stage === 'viable_vob'
          ? 'good'
          : stage === 'pending_vob'
            ? 'warn'
            : 'mute'
  return <StatusPill tone={tone}>{STAGE_LABELS[stage] || stage}</StatusPill>
}

// ---------------------------------------------------------------------------
// SingleSeriesChart — small inline-SVG line+area for a single count series.
// (Keeps the SF-Leads "New Leads Per Day" trend self-contained without
// needing to fake a second series through DualLineChart.)
// ---------------------------------------------------------------------------

interface SinglePoint {
  x: string
  y: number
}

function SingleSeriesChart({
  data,
  color,
}: {
  data: SinglePoint[]
  color: string
}): JSX.Element {
  if (data.length === 0) return <div className="syn-empty">No trend data</div>

  const W = 1080
  const H = 220
  const padL = 48
  const padR = 16
  const padT = 12
  const padB = 28
  const innerW = W - padL - padR
  const innerH = H - padT - padB
  const n = data.length
  const max = Math.max(1, ...data.map((d) => d.y))
  const yMax = max * 1.15

  const xAt = (i: number): number => {
    if (n <= 1) return padL + innerW / 2
    return padL + (i / (n - 1)) * innerW
  }
  const yAt = (v: number): number => padT + (1 - v / yMax) * innerH

  const linePath = data
    .map((d, i) => `${i === 0 ? 'M' : 'L'} ${xAt(i).toFixed(1)} ${yAt(d.y).toFixed(1)}`)
    .join(' ')
  const areaPath = `${linePath} L ${xAt(n - 1).toFixed(1)} ${(padT + innerH).toFixed(1)} L ${padL.toFixed(1)} ${(padT + innerH).toFixed(1)} Z`

  const yTicks = [0, 0.25, 0.5, 0.75, 1] as const
  const xTickIdxs: number[] = Array.from(
    new Set(
      [0, Math.floor(n / 4), Math.floor(n / 2), Math.floor((3 * n) / 4), n - 1].filter(
        (i) => i >= 0 && i < n,
      ),
    ),
  )

  return (
    <div className="syn-chart" style={{ height: H }}>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" style={{ width: '100%', height: '100%' }}>
        <defs>
          <linearGradient id="syn-leads-area" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity="0.2" />
            <stop offset="100%" stopColor={color} stopOpacity="0" />
          </linearGradient>
        </defs>
        <g className="syn-chart-grid">
          {yTicks.map((t) => {
            const y = padT + t * innerH
            return <line key={`g${t}`} x1={padL} x2={W - padR} y1={y} y2={y} />
          })}
        </g>
        <g className="syn-chart-axis">
          {yTicks.map((t) => {
            const y = padT + (1 - t) * innerH
            return (
              <text key={`y${t}`} x={padL - 8} y={y + 3} textAnchor="end">
                {Math.round(t * yMax).toString()}
              </text>
            )
          })}
          {xTickIdxs.map((i) => (
            <text key={`x${i}`} x={xAt(i)} y={H - 8} textAnchor="middle">
              {data[i].x.slice(5)}
            </text>
          ))}
        </g>
        <path d={areaPath} fill="url(#syn-leads-area)" />
        <path d={linePath} className="syn-chart-line" stroke={color} />
      </svg>
    </div>
  )
}

export default SFLeadsTab
