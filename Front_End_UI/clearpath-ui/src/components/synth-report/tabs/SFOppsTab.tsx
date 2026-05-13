// Salesforce Opportunities tab — synth-report harmonized rewrite.
// Sub-tabs: 'main' (By Created Date) and 'admits' (Actualized Admits, rendered by shared-sf component).
// Pure synth-report design system — no Tailwind, no DaisyUI.
//
// Preserves: all data fetching, sort logic, pagination, drill-down navigation,
// source view filtering, owner/stage filtering, expandable source rows, stage drawer.
import { useCallback, useEffect, useMemo, useState, Fragment } from 'react';
import type React from 'react';
import {
  synthReportApi,
  type SFOppsBatchResponse,
  type SFFunnelStage,
  type StageDefinition,
  type StatusBreakdownItem,
} from '../../../services/synthReportApi';
import { formatCurrency, formatNumber } from '../../../lib/utils';
import {
  Slab,
  KpiGrid,
  DataTable,
  DualLineChart,
  StageCards,
  StatusPill,
  SynthSubtabs,
  type StageCard as VizStageCard,
  type DataTableColumn,
  type KpiItem,
  type StatusPillTone,
} from '../shared';
import { ChartHoverActions } from '../shared/ChartHoverActions';
import { ActualizedAdmitsView } from './shared-sf/ActualizedAdmitsView';
import { SourceGroupDetailOpps } from './sf-opps/SourceGroupDetailOpps';

// ---------------------------------------------------------------------------
// Types & constants

export interface SFOppsTabProps {
  startDate: string;
  endDate: string;
}

const FUNNEL_STAGES = ['new', 'pending_vob', 'viable_vob', 'pitched', 'admitted'] as const;
type FunnelKey = (typeof FUNNEL_STAGES)[number];

const STAGE_LABEL: Record<FunnelKey, string> = {
  new: 'New',
  pending_vob: 'P. VOB',
  viable_vob: 'V. VOB',
  pitched: 'Pitched',
  admitted: 'Admitted',
};

const STAGE_COLOR: Record<FunnelKey, string> = {
  new: '#4FD1C5',        // teal
  pending_vob: '#F4B55A', // amber
  viable_vob: '#7CDCC0',  // mint
  pitched: '#A98BD9',     // purple
  admitted: '#79C779',    // green
};

const STALE_COLOR: Record<string, string> = {
  active: '#79C779',
  aging: '#F4B55A',
  stale: '#E08A4A',
  dead: '#D6605A',
  no_activity: '#7B8694',
};

const PAGE_SIZE = 25;

function formatDateShort(iso: string | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
}

function pillTone(stage: string | null, isWon?: boolean, isClosed?: boolean): StatusPillTone {
  if (isWon) return 'good';
  if (isClosed) return 'bad';
  if (!stage) return 'mute';
  if (stage === 'admitted') return 'good';
  if (stage === 'pitched') return 'info';
  if (stage === 'viable_vob') return 'info';
  if (stage === 'pending_vob') return 'warn';
  return 'mute';
}

// ---------------------------------------------------------------------------
// Component

export function SFOppsTab(props: SFOppsTabProps): React.JSX.Element {
  const { startDate, endDate } = props;

  const [subTab, setSubTab] = useState<'main' | 'admits'>('main');
  const [data, setData] = useState<SFOppsBatchResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [sourceGroup, setSourceGroup] = useState('');
  const [filterOwner, setFilterOwner] = useState('');
  const [filterStage, setFilterStage] = useState('');
  const [sortBy, setSortBy] = useState('created_date');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [drawerStage, setDrawerStage] = useState<SFFunnelStage | null>(null);
  const [detailGroup, setDetailGroup] = useState<string | null>(null);
  const [expandedSources, setExpandedSources] = useState<Set<string>>(new Set());

  const toggleSourceExpand = (gn: string): void => {
    setExpandedSources((prev) => {
      const next = new Set(prev);
      if (next.has(gn)) next.delete(gn);
      else next.add(gn);
      return next;
    });
  };

  const loadData = useCallback(() => {
    setLoading(true);
    setError(null);
    synthReportApi
      .getSFOppsBatch({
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
        setData(d);
        setPage(1);
        setExpandedSources(new Set());
      })
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false));
  }, [startDate, endDate, sourceGroup, filterOwner, filterStage, sortBy, sortDir]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const loadPage = useCallback(
    (p: number) => {
      synthReportApi
        .getSFOppsList({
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
        .then((o) => {
          if (data) {
            setData({ ...data, leads: o });
            setPage(p);
          }
        });
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [startDate, endDate, sourceGroup, filterOwner, filterStage, sortBy, sortDir, data],
  );

  const handleSort = (field: string): void => {
    if (sortBy === field) setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    else {
      setSortBy(field);
      setSortDir('desc');
    }
  };

  const subtabItems = useMemo(
    () => [
      { key: 'main', label: 'By Created Date' },
      { key: 'admits', label: 'Actualized Admits' },
    ],
    [],
  );

  // -------------- Sub-tab routing --------------
  if (subTab === 'admits') {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        <SynthSubtabs items={subtabItems} active={subTab} onChange={(k) => setSubTab(k as 'main' | 'admits')} />
        <ActualizedAdmitsView type="opps" startDate={startDate} endDate={endDate} />
      </div>
    );
  }

  if (detailGroup) {
    return (
      <SourceGroupDetailOpps
        groupName={detailGroup}
        startDate={startDate}
        endDate={endDate}
        onBack={() => setDetailGroup(null)}
      />
    );
  }

  if (loading) return <div className="syn-loading">Loading SF opportunities…</div>;
  if (error) return <div className="syn-error">{error}</div>;
  if (!data) return <div className="syn-empty">No data</div>;

  const { summary, trend, source_breakdown, owner_performance, source_performance, staleness, velocity, leads: opps } = data;
  const cm = summary.conversion_metrics;
  const admitted = summary.funnel.find((f) => f.stage === 'admitted');

  // -------------- KPI Items --------------
  const kpiItems: KpiItem[] = [
    { label: 'Total Opps', value: formatNumber(summary.total_opportunities) },
    {
      label: 'Pipeline',
      value: cm.pipeline_value > 0 ? formatCurrency(cm.pipeline_value) : 'N/A',
    },
    {
      label: 'Win Rate',
      value: `${cm.win_rate.toFixed(1)}%`,
      tone: cm.win_rate >= 15 ? 'good' : cm.win_rate >= 5 ? 'warn' : 'bad',
    },
    {
      label: 'Avg Deal',
      value: cm.avg_deal_size > 0 ? formatCurrency(cm.avg_deal_size) : 'N/A',
    },
    {
      label: 'Admitted',
      value: formatNumber(admitted?.count || 0),
      sub: admitted?.amount && admitted.amount > 0 ? formatCurrency(admitted.amount) : undefined,
      tone: 'good',
    },
    {
      label: 'Total Amount',
      value: summary.total_amount > 0 ? formatCurrency(summary.total_amount) : 'N/A',
    },
  ];
  if (data.referred_out_count != null && data.referred_out_count > 0) {
    kpiItems.push({
      label: 'Referred Out',
      value: formatNumber(data.referred_out_count),
      tone: 'mute',
    });
  }
  const kpiCols = (kpiItems.length === 7 ? 7 : 6) as 6 | 7;

  // -------------- Funnel (with rates) --------------
  // The server returns predefined funnel stages plus any custom buckets the
  // user defined in the SF mapping wizard. Custom funnel-stage buckets
  // (e.g. "Referred Out") render inline with the funnel; standalone
  // buckets where `is_funnel_stage === false` (e.g. "Not Viable") render
  // as a separate row below the main funnel — they aren't part of the
  // cumulative cascade and shouldn't display as connected pipeline cards.
  const funnelStageItems = summary.funnel.filter((s) => s.is_funnel_stage !== false);
  const standaloneStageItems = summary.funnel.filter((s) => s.is_funnel_stage === false);

  // Server is authoritative for label/color of both predefined and custom
  // stages (sourced from stage_definitions on the response). We DO NOT
  // pre-compute rateFromPrev here — when parentStageKey is set, StageCards
  // computes the rate against the tree parent's count internally. Computing
  // it against the layout neighbor here would produce nonsense like
  // "Viable VOB: 121% of Pending VOB" for branching trees.
  const funnelStages: VizStageCard[] = funnelStageItems.map((s) => ({
    key: s.stage,
    label: s.label,
    count: s.count,
    value: s.amount && s.amount > 0 ? formatCurrency(s.amount) : undefined,
    color: s.color,
    parentStageKey: s.parent_stage_key ?? null,
  }));
  const standaloneStages: VizStageCard[] = standaloneStageItems.map((s) => ({
    key: s.stage,
    label: s.label,
    count: s.count,
    value: s.amount && s.amount > 0 ? formatCurrency(s.amount) : undefined,
    color: s.color,
  }));

  // -------------- Dynamic stage columns for tables --------------
  // Source breakdown + owner performance tables iterate this in column order.
  // Sorted by display_order so the user's pipeline layout from the SF mapping
  // wizard is honoured. Legacy responses without stage_definitions fall
  // back to the predefined 5-stage list.
  const stageColumns: StageDefinition[] =
    data.stage_definitions && data.stage_definitions.funnel.length > 0
      ? [...data.stage_definitions.funnel].sort((a, b) => a.display_order - b.display_order)
      : FUNNEL_STAGES.map((k, i) => ({
          key: k,
          label: STAGE_LABEL[k],
          color: STAGE_COLOR[k],
          display_order: i,
          parent_stage_key: i > 0 ? FUNNEL_STAGES[i - 1] : null,
          is_predefined: true,
          is_funnel_stage: true,
        }));

  // -------------- Trend (single-series via DualLineChart with second series transparent) --------------
  type Pt = { x: string; a: number; b: number };
  const trendPoints: Pt[] = trend.daily.map((p) => ({
    x: p.date.slice(5),
    a: p.count,
    b: 0,
  }));

  // -------------- Stage-to-stage conversion grid --------------
  // Backend emits one row per parent → child edge in the org's funnel
  // tree, already keyed/labeled and pre-computed as a 0..100 percent.
  // For legacy responses without the field we render nothing rather than
  // fall back to hardcoded 5-stage assumptions.
  const convSteps = (data.stage_to_stage_rates ?? []).map((r) => ({
    from: r.from_label,
    to: r.to_label,
    rate: r.rate,
  }));

  const convTone = (rate: number): 'good' | 'warn' | 'bad' => {
    if (rate >= 50) return 'good';
    if (rate >= 25) return 'warn';
    return 'bad';
  };

  // -------------- Owner Performance table --------------
  type OwnerRow = (typeof owner_performance)[number];
  const ownerColumns: DataTableColumn<OwnerRow>[] = [
    {
      key: 'owner_name',
      label: 'Owner',
      align: 'left',
      primary: true,
      render: (r) => r.owner_name,
    },
    { key: 'total_count', label: 'Count', align: 'right', render: (r) => formatNumber(r.total_count) },
    {
      key: 'admit_rate',
      label: 'Win %',
      align: 'right',
      render: (r) => `${r.admit_rate.toFixed(1)}%`,
      toneFor: (r) => (r.admit_rate >= 15 ? 'good' : r.admit_rate >= 5 ? 'warn' : 'bad'),
    },
    {
      key: 'stale_opps',
      label: 'Stale',
      align: 'right',
      render: (r) => formatNumber(r.stale_opps),
      toneFor: (r) => (r.stale_opps > 0 ? 'warn' : 'mute'),
    },
    ...stageColumns.map((stage) => ({
      key: `stage_${stage.key}`,
      label: stage.label,
      align: 'right' as const,
      defaultTone: 'mute' as const,
      render: (r: OwnerRow) => formatNumber(r.stages[stage.key]?.count || 0),
    })),
  ];

  // -------------- Won-by-Source attribution table --------------
  type SrcPerfRow = (typeof source_performance)[number];
  const wonSourceColumns: DataTableColumn<SrcPerfRow>[] = [
    { key: 'group_label', label: 'Source', align: 'left', primary: true, render: (r) => r.group_label },
    { key: 'total', label: 'Total', align: 'right', render: (r) => formatNumber(r.total) },
    { key: 'admitted', label: 'Admitted', align: 'right', render: (r) => formatNumber(r.admitted) },
    {
      key: 'admit_rate',
      label: 'Admit %',
      align: 'right',
      render: (r) => `${r.admit_rate.toFixed(1)}%`,
      toneFor: (r) => (r.admit_rate >= 15 ? 'good' : r.admit_rate >= 5 ? 'warn' : 'bad'),
    },
  ];

  // -------------- Opportunities list table --------------
  type OppRow = (typeof opps.opportunities)[number];
  const oppColumns: DataTableColumn<OppRow>[] = [
    {
      key: 'name',
      label: 'Name',
      align: 'left',
      primary: true,
      render: (r) => (
        <span style={{ display: 'inline-block', maxWidth: 180, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={r.name}>
          {r.name}
        </span>
      ),
    },
    {
      key: 'owner_name',
      label: 'Owner',
      align: 'left',
      sortable: true,
      defaultTone: 'mute',
      render: (r) => r.owner_name || '—',
    },
    {
      key: 'stage_name',
      label: 'Stage',
      align: 'left',
      sortable: true,
      render: (r) => r.stage_name || '—',
    },
    {
      key: 'funnel',
      label: 'Funnel',
      align: 'left',
      render: (r) => (
        <StatusPill tone={pillTone(r.funnel_stage, r.is_won, r.is_closed)}>
          {r.funnel_stage ? STAGE_LABEL[r.funnel_stage as FunnelKey] || r.funnel_stage : '—'}
        </StatusPill>
      ),
    },
    {
      key: 'amount',
      label: 'Amount',
      align: 'right',
      sortable: true,
      render: (r) => (r.amount != null ? formatCurrency(r.amount) : '—'),
    },
    {
      key: 'lead_source',
      label: 'Source',
      align: 'left',
      sortable: true,
      defaultTone: 'mute',
      render: (r) => r.lead_source || '—',
    },
    {
      key: 'close_date',
      label: 'Close',
      align: 'left',
      sortable: true,
      defaultTone: 'mute',
      render: (r) => formatDateShort(r.close_date),
    },
    {
      key: 'days_to_close',
      label: 'Days',
      align: 'right',
      defaultTone: 'mute',
      render: (r) => (r.days_to_close != null ? `${r.days_to_close}d` : '—'),
    },
    {
      key: 'status',
      label: 'Status',
      align: 'left',
      render: (r) =>
        r.is_won ? (
          <StatusPill tone="good">Won</StatusPill>
        ) : r.is_closed ? (
          <StatusPill tone="bad">Lost</StatusPill>
        ) : (
          <StatusPill tone="warn">Open</StatusPill>
        ),
    },
  ];

  const totalPages = Math.ceil((opps?.total || 0) / PAGE_SIZE);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      {/* Sub-tab switcher */}
      <SynthSubtabs items={subtabItems} active={subTab} onChange={(k) => setSubTab(k as 'main' | 'admits')} />

      {/* Source View Switcher (filter) */}
      <div className="syn-srcfilter">
        <span className="syn-srcfilter-label">Source View</span>
        <div className="syn-srcfilter-segs">
          <button
            type="button"
            className={`syn-srcfilter-seg${!sourceGroup ? ' on' : ''}`}
            onClick={() => {
              setSourceGroup('');
              setFilterOwner('');
              setFilterStage('');
            }}
          >
            All Sources
          </button>
          {data.filter_options.source_groups.map((g) => (
            <button
              key={g.value}
              type="button"
              className={`syn-srcfilter-seg${sourceGroup === g.value ? ' on' : ''}`}
              onClick={() => {
                setSourceGroup(g.value);
                setFilterOwner('');
                setFilterStage('');
              }}
            >
              {g.label}
            </button>
          ))}
        </div>
      </div>

      {/* KPI Cards */}
      <Slab eyebrow="SALESFORCE OPPS" title="Headline metrics" meta="open + closed in window">
        <KpiGrid items={kpiItems} cols={kpiCols} />
      </Slab>

      {/* Daily Trend */}
      {trend.daily.length > 0 && (
        <Slab eyebrow="DAILY TREND" title="New opportunities per day" meta="counts in window">
          <DualLineChart
            data={trendPoints}
            aLabel="New Opps"
            bLabel=""
            aColor={STAGE_COLOR.new}
            bColor="rgba(0,0,0,0)"
            aFormat={(v) => Math.round(v).toString()}
            bFormat={() => ''}
            height={220}
          />
        </Slab>
      )}

      {/* Pipeline Funnel — full-width row of stage cards */}
      <Slab
        eyebrow="PIPELINE"
        title="OPPS BY STAGE"
        meta="click any stage to see status breakdown"
      >
        <ChartHoverActions
          reportType="Salesforce opportunities weekly synth report"
          chartLabel="pipeline funnel by stage"
          window={`${startDate} → ${endDate}`}
        >
          <StageCards
            stages={funnelStages}
            nonFunnelStages={standaloneStages.length > 0 ? standaloneStages : undefined}
            onStageClick={(key) => {
              const found = summary.funnel.find((s) => s.stage === key);
              if (found) setDrawerStage(found);
            }}
          />
        </ChartHoverActions>
      </Slab>

      {/* Won-by-Source attribution */}
      <Slab eyebrow="ATTRIBUTION" title="Source admit performance" meta="closed-won by source">
        <DataTable
          columns={wonSourceColumns}
          rows={source_performance}
          rowKey={(r) => r.group_name}
          emptyMessage="No source performance data"
        />
      </Slab>

      {/* Stage-to-stage conversion grid */}
      <Slab eyebrow="CONVERSION" title="Stage-to-stage rates" meta="prior step → next step">
        <div className="syn-conv-grid">
          {convSteps.map((s) => (
            <div key={`${s.from}-${s.to}`} className="syn-conv-cell">
              <span className="syn-conv-label">
                {s.from} → {s.to}
              </span>
              <span className={`syn-conv-value syn-tone-${convTone(s.rate)}`}>
                {s.rate.toFixed(1)}%
              </span>
            </div>
          ))}
        </div>
      </Slab>

      {/* Activity Staleness */}
      <Slab eyebrow="ACTIVITY" title="Staleness distribution" meta="age since last activity">
        <StalenessRow data={staleness} />
      </Slab>

      {/* Conversion Velocity */}
      <Slab eyebrow="VELOCITY" title="Average days between stages" meta="median across opps">
        <VelocityRow data={velocity} />
      </Slab>

      {/* Source Breakdown — expandable rows */}
      {source_breakdown.length > 0 && (
        <Slab eyebrow="SOURCES" title="Source breakdown" meta="click any row to expand sub-sources · use View detail for the full breakdown page">
          <SourceBreakdownTable
            rows={source_breakdown}
            stageColumns={stageColumns}
            expanded={expandedSources}
            onToggle={toggleSourceExpand}
            onDrillDown={(g) => setDetailGroup(g)}
          />
        </Slab>
      )}

      {/* Owner Performance */}
      {owner_performance.length > 0 && (
        <Slab eyebrow="OWNERS" title="Owner performance" meta="click an owner to filter the list">
          <DataTable
            columns={ownerColumns}
            rows={owner_performance}
            rowKey={(r) => r.owner_name}
            onRowClick={(r) => setFilterOwner(filterOwner === r.owner_name ? '' : r.owner_name)}
            emptyMessage="No owner data"
          />
        </Slab>
      )}

      {/* Opportunities list */}
      <Slab eyebrow="DEALS" title="Opportunities" meta={opps ? `${opps.total} total · sorted by ${sortBy} ${sortDir}` : ''}>
        <FilterChips
          owner={filterOwner}
          stage={filterStage}
          onClearOwner={() => setFilterOwner('')}
          onClearStage={() => setFilterStage('')}
        />
        <DataTable
          columns={oppColumns}
          rows={opps?.opportunities ?? []}
          rowKey={(r) => r.id}
          sortBy={sortBy}
          sortDir={sortDir}
          onSort={handleSort}
          emptyMessage="No opportunities in this period"
        />
        {opps && opps.total > PAGE_SIZE && (
          <div className="syn-pagination">
            <span>{opps.total} total</span>
            <div className="syn-pagination-controls">
              <button
                type="button"
                className="syn-page-btn"
                disabled={page <= 1}
                onClick={() => loadPage(page - 1)}
              >
                ← Prev
              </button>
              <span>
                {page} / {totalPages}
              </span>
              <button
                type="button"
                className="syn-page-btn"
                disabled={page >= totalPages}
                onClick={() => loadPage(page + 1)}
              >
                Next →
              </button>
            </div>
          </div>
        )}
      </Slab>

      {/* Stage Detail Drawer */}
      {drawerStage && <StageDetailDrawer stage={drawerStage} onClose={() => setDrawerStage(null)} />}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Filter chips

function FilterChips(props: {
  owner: string;
  stage: string;
  onClearOwner: () => void;
  onClearStage: () => void;
}): React.JSX.Element | null {
  const { owner, stage, onClearOwner, onClearStage } = props;
  if (!owner && !stage) return null;
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 12 }}>
      <span style={{ fontSize: 10, color: 'var(--ink-mute)', textTransform: 'uppercase', letterSpacing: '0.16em', fontFamily: 'JetBrains Mono, monospace' }}>
        Filtered by
      </span>
      {owner && (
        <span className="syn-chip">
          Owner: {owner}
          <button type="button" className="syn-chip-clear" onClick={onClearOwner} aria-label="Clear owner filter">
            ✕
          </button>
        </span>
      )}
      {stage && (
        <span className="syn-chip">
          Stage: {STAGE_LABEL[stage as FunnelKey] || stage}
          <button type="button" className="syn-chip-clear" onClick={onClearStage} aria-label="Clear stage filter">
            ✕
          </button>
        </span>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Staleness card row

function StalenessRow(props: {
  data: { active: number; aging: number; stale: number; dead: number; no_activity: number };
}): React.JSX.Element {
  const { data } = props;
  const total = data.active + data.aging + data.stale + data.dead + data.no_activity;
  if (total === 0) return <div className="syn-empty">No staleness data</div>;
  const items: { label: string; sublabel: string; count: number; tone: 'good' | 'warn' | 'bad' | 'dead' | 'mute' }[] = [
    { label: 'Active', sublabel: '< 7 days', count: data.active, tone: 'good' },
    { label: 'Aging', sublabel: '7-14 days', count: data.aging, tone: 'warn' },
    { label: 'Stale', sublabel: '14-30 days', count: data.stale, tone: 'bad' },
    { label: 'Dead', sublabel: '30+ days', count: data.dead, tone: 'dead' },
    { label: 'No Activity', sublabel: 'Not tracked', count: data.no_activity, tone: 'mute' },
  ];
  return (
    <div className="syn-staleness">
      {items.map((it) => {
        const pct = total > 0 ? (it.count / total) * 100 : 0;
        return (
          <div key={it.label} className="syn-stale" data-tone={it.tone}>
            <span className="syn-stale-eyebrow">{it.label}</span>
            <span className="syn-stale-sub">{it.sublabel}</span>
            <span className="syn-stale-value">{formatNumber(it.count)}</span>
            <span className="syn-stale-pct">{pct.toFixed(0)}%</span>
          </div>
        );
      })}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Velocity card row (4 stage transitions)

function VelocityRow(props: {
  data: { pending_vob: number | null; viable_vob: number | null; pitched: number | null; admitted: number | null };
}): React.JSX.Element {
  const { data } = props;
  const stages: { key: keyof typeof data; label: string }[] = [
    { key: 'pending_vob', label: 'New → P. VOB' },
    { key: 'viable_vob', label: 'P. VOB → V. VOB' },
    { key: 'pitched', label: 'V. VOB → Pitched' },
    { key: 'admitted', label: 'Pitched → Admitted' },
  ];
  return (
    <div className="syn-conv-grid">
      {stages.map((s) => {
        const days = data[s.key];
        const tone = days == null ? 'mute' : days <= 3 ? 'good' : days <= 7 ? 'warn' : 'bad';
        return (
          <div key={s.key} className="syn-conv-cell">
            <span className="syn-conv-label">{s.label}</span>
            <span className={`syn-conv-value syn-tone-${tone}`}>
              {days != null ? `${days}d` : '—'}
            </span>
          </div>
        );
      })}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Source breakdown table — expandable rows + sub-source detail

function SourceBreakdownTable(props: {
  rows: SFOppsBatchResponse['source_breakdown'];
  stageColumns: StageDefinition[];
  expanded: Set<string>;
  onToggle: (g: string) => void;
  onDrillDown: (g: string) => void;
}): React.JSX.Element {
  const { rows, stageColumns, expanded, onToggle, onDrillDown } = props;
  const hasSpend = rows.some((r) => r.spend && r.spend > 0);

  const totalCols = 1 + 1 + 1 + stageColumns.length + (hasSpend ? 3 : 0) + 1;

  return (
    <div className="syn-table-wrap">
      <table className="syn-table">
        <thead>
          <tr>
            <th style={{ width: 28 }} />
            <th>Source</th>
            <th className="syn-th-num">Count</th>
            {stageColumns.map((stage) => (
              <th key={stage.key} className="syn-th-num">
                {stage.label}
              </th>
            ))}
            {hasSpend && (
              <>
                <th className="syn-th-num">Spend</th>
                <th className="syn-th-num">CPL</th>
                <th className="syn-th-num">CPA</th>
              </>
            )}
            <th style={{ width: 28 }} />
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 ? (
            <tr>
              <td colSpan={totalCols} className="syn-empty">
                No source breakdown
              </td>
            </tr>
          ) : (
            rows.map((row) => {
              const isExpanded = expanded.has(row.group_name);
              const hasChildren = (row.source_values?.length || 0) > 0;
              return (
                <Fragment key={row.group_name}>
                  <tr
                    data-clickable={hasChildren ? 'true' : undefined}
                    data-no-arrow={hasChildren ? 'true' : undefined}
                    onClick={hasChildren ? () => onToggle(row.group_name) : undefined}
                  >
                    <td style={{ textAlign: 'center' }}>
                      {hasChildren && (
                        <button
                          type="button"
                          className="syn-row-chevron"
                          data-expanded={isExpanded ? 'true' : 'false'}
                          aria-label={isExpanded ? 'Collapse sub-sources' : 'Expand sub-sources'}
                          onClick={(e) => {
                            e.stopPropagation();
                            onToggle(row.group_name);
                          }}
                        >
                          <span className="syn-row-chevron-icon">▸</span>
                        </button>
                      )}
                    </td>
                    <td className="syn-table-name">{row.group_label}</td>
                    <td className="syn-table-num">{formatNumber(row.total_count)}</td>
                    {stageColumns.map((stage) => (
                      <td key={stage.key} className="syn-table-num syn-table-num-mute">
                        {formatNumber(row.stages[stage.key]?.count || 0)}
                      </td>
                    ))}
                    {hasSpend && (
                      <>
                        <td className="syn-table-num">
                          {row.spend && row.spend > 0 ? formatCurrency(row.spend) : '—'}
                        </td>
                        <td className="syn-table-num syn-table-num-mute">
                          {row.cpl != null ? formatCurrency(row.cpl) : '—'}
                        </td>
                        <td className="syn-table-num syn-table-num-mute">
                          {row.cpa != null ? formatCurrency(row.cpa) : '—'}
                        </td>
                      </>
                    )}
                    <td style={{ textAlign: 'right', paddingRight: 8 }}>
                      <button
                        type="button"
                        className="syn-drill-btn"
                        onClick={(e) => {
                          e.stopPropagation();
                          onDrillDown(row.group_name);
                        }}
                      >
                        View detail <span className="syn-drill-btn-arrow" aria-hidden>→</span>
                      </button>
                    </td>
                  </tr>
                  {isExpanded &&
                    row.source_values?.map((sv) => (
                      <Fragment key={`${row.group_name}-${sv.source_value}`}>
                        <tr data-subrow="true">
                          <td />
                          <td
                            className="syn-table-name"
                            style={{ paddingLeft: 12, fontSize: 11, color: 'var(--ink-soft)' }}
                            title={sv.source_value}
                          >
                            {sv.source_value}
                          </td>
                          <td className="syn-table-num syn-table-num-mute">{formatNumber(sv.total_count)}</td>
                          {stageColumns.map((stage) => (
                            <td key={stage.key} className="syn-table-num syn-table-num-mute">
                              {formatNumber(sv.stages[stage.key]?.count || 0)}
                            </td>
                          ))}
                          {hasSpend && (
                            <>
                              <td className="syn-table-num syn-table-num-mute">
                                {sv.spend && sv.spend > 0 ? formatCurrency(sv.spend) : '—'}
                              </td>
                              <td className="syn-table-num syn-table-num-mute">
                                {sv.cpl != null ? formatCurrency(sv.cpl) : '—'}
                              </td>
                              <td className="syn-table-num syn-table-num-mute">
                                {sv.cpa != null ? formatCurrency(sv.cpa) : '—'}
                              </td>
                            </>
                          )}
                          <td />
                        </tr>
                        {sv.campaigns && sv.campaigns.length > 0 && (
                          <tr data-subrow="true">
                            <td />
                            <td colSpan={totalCols - 2} style={{ paddingLeft: 20, paddingTop: 0, paddingBottom: 8 }}>
                              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                                {sv.campaigns.map((c) => (
                                  <span
                                    key={c.campaign_id}
                                    className="syn-chip"
                                    style={
                                      c.platform === 'google_ads'
                                        ? undefined
                                        : { background: 'rgba(169,139,217,0.12)', color: '#A98BD9', borderColor: 'rgba(169,139,217,0.3)' }
                                    }
                                  >
                                    {c.platform === 'google_ads' ? 'Google' : 'Meta'}: {c.campaign_name}
                                  </span>
                                ))}
                              </div>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    ))}
                </Fragment>
              );
            })
          )}
        </tbody>
      </table>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Stage detail drawer (slides over from right)

function StageDetailDrawer(props: { stage: SFFunnelStage; onClose: () => void }): React.JSX.Element {
  const { stage, onClose } = props;
  const breakdown = stage.status_breakdown || [];
  const stageColor = STAGE_COLOR[stage.stage as FunnelKey] || stage.color || '#7B8694';

  // Group statuses by the BUCKET the user mapped them to (bucket_key/label).
  // When the API doesn't supply bucket info (older clients / unmapped values),
  // fall back to the legacy funnel_stage grouping. The fallback keeps the
  // drawer working even when a server endpoint hasn't been migrated yet.
  type GroupedItem = { items: StatusBreakdownItem[]; label: string; key: string }
  const grouped = new Map<string, GroupedItem>();
  for (const item of breakdown) {
    const key = item.bucket_key || item.funnel_stage || '_unmapped';
    const label =
      item.bucket_label ||
      STAGE_LABEL[(item.funnel_stage || '') as FunnelKey] ||
      (key === '_unmapped' ? 'Unmapped' : key);
    if (!grouped.has(key)) grouped.set(key, { items: [], label, key });
    grouped.get(key)!.items.push(item);
  }

  const maxCount = Math.max(...breakdown.map((b) => b.count), 1);

  return (
    <>
      <div
        style={{
          position: 'fixed',
          inset: 0,
          background: 'rgba(0,0,0,0.4)',
          zIndex: 40,
        }}
        onClick={onClose}
      />
      <div
        style={{
          position: 'fixed',
          top: 0,
          right: 0,
          height: '100%',
          width: 420,
          maxWidth: '90vw',
          background: 'var(--canvas)',
          borderLeft: '1px solid var(--border-card)',
          zIndex: 50,
          display: 'flex',
          flexDirection: 'column',
          boxShadow: '-12px 0 36px rgba(0,0,0,0.4)',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '16px 20px',
            borderBottom: '1px solid var(--border-card)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span style={{ width: 10, height: 10, borderRadius: 999, background: stageColor }} />
            <div>
              <div style={{ fontSize: 14, fontWeight: 600, color: 'var(--ink)' }}>{stage.label}</div>
              <div style={{ fontSize: 11, color: 'var(--ink-mute)' }}>
                {formatNumber(stage.count)} opps · {stage.rate.toFixed(1)}% of total
                {stage.amount && stage.amount > 0 ? ` · ${formatCurrency(stage.amount)}` : ''}
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            style={{
              background: 'transparent',
              border: 0,
              color: 'var(--ink-mute)',
              cursor: 'pointer',
              padding: 4,
              fontSize: 16,
            }}
            aria-label="Close drawer"
          >
            ✕
          </button>
        </div>
        <div style={{ flex: 1, overflowY: 'auto', padding: '16px 20px', display: 'flex', flexDirection: 'column', gap: 16 }}>
          {breakdown.length === 0 ? (
            <div className="syn-empty">No status data available</div>
          ) : (
            <>
              <span className="syn-eyebrow">Current Status Distribution</span>
              {Array.from(grouped.values()).map(({ items, label: sectionLabel, key: fs }) => {
                // Section color: prefer the predefined stage color when the
                // bucket is one of the 5 standard stages, otherwise use the
                // first item's funnel_stage to derive a color, fall back to
                // a neutral grey for non-funnel buckets.
                const sectionColor =
                  STAGE_COLOR[fs as FunnelKey] ||
                  STAGE_COLOR[(items[0]?.funnel_stage || '') as FunnelKey] ||
                  '#7B8694';
                const sectionTotal = items.reduce((s, i) => s + i.count, 0);
                return (
                  <div key={fs} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <span
                        style={{ width: 6, height: 6, borderRadius: 999, background: sectionColor }}
                      />
                      <span style={{ fontSize: 11, fontWeight: 600, color: sectionColor }}>{sectionLabel}</span>
                      <span style={{ fontSize: 10, color: 'var(--ink-faint)', marginLeft: 'auto' }}>
                        {formatNumber(sectionTotal)}
                      </span>
                    </div>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 6, paddingLeft: 12 }}>
                      {items.map((item) => {
                        const pct = stage.count > 0 ? (item.count / stage.count) * 100 : 0;
                        return (
                          <div key={`${item.status}-${item.funnel_stage ?? ''}`}>
                            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, marginBottom: 3 }}>
                              <span
                                style={{
                                  color: 'var(--ink-soft)',
                                  maxWidth: 200,
                                  overflow: 'hidden',
                                  textOverflow: 'ellipsis',
                                  whiteSpace: 'nowrap',
                                }}
                                title={item.status}
                              >
                                {item.status}
                              </span>
                              <span style={{ color: 'var(--ink-mute)', fontVariantNumeric: 'tabular-nums' }}>
                                {formatNumber(item.count)} ({pct.toFixed(1)}%)
                              </span>
                            </div>
                            <div
                              style={{
                                height: 5,
                                background: 'var(--canvas-2)',
                                borderRadius: 999,
                                overflow: 'hidden',
                              }}
                            >
                              <div
                                style={{
                                  width: `${Math.max((item.count / maxCount) * 100, 1)}%`,
                                  height: '100%',
                                  background: `${sectionColor}cc`,
                                }}
                              />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </>
          )}
        </div>
        {/* small legend / staleness color reference, harmless if unused */}
        <div style={{ display: 'none' }}>
          {Object.keys(STALE_COLOR).map((k) => (
            <span key={k} />
          ))}
        </div>
      </div>
    </>
  );
}
