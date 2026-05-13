// SynthReport: Overview tab — channel-agnostic rollup.
//
// Design intent: Lead and Opportunity sides can have *different* per-org
// pipeline trees (different custom branches, different enabled stages), so a
// single merged funnel would be misleading. Instead the Overview shows:
//
//   • Headline KPIs that don't depend on stage topology (spend, totals,
//     admit rate, win rate, CPL, CPA).
//   • Daily ad spend trend.
//   • Lead funnel via the org's Lead-side stage_definitions (tree-aware).
//   • Opp funnel via the org's Opportunity-side stage_definitions (tree-aware).
//   • Combined Source/Owner tables (channel-agnostic — admit rate columns).
//   • Activity staleness.
//   • Opportunity scalar summary tile-grid (totals + win rate).
//
// What's intentionally NOT here:
//   • Stage-to-stage conversion grid — moved to the per-scope tabs where it
//     can render against the correct tree without ambiguity.
//   • Hardcoded predefined-stage references (`pending_vob`, `viable_vob`,
//     etc.) — all funnel rendering is driven by the API's stage_definitions.
import { useEffect, useState } from 'react';
import type React from 'react';
import {
  synthReportApi,
  type OverviewResponse,
  type CombinedSourceRow,
  type TopOwnerRow,
} from '../../../services/synthReportApi';
import { formatCurrency, formatNumber } from '../../../lib/utils';
import {
  Slab,
  KpiGrid,
  DataTable,
  DualLineChart,
  StageCards,
  type KpiItem,
  type DataTableColumn,
  type StageCard,
  type DualLinePoint,
} from '../shared';
import { ChartHoverActions } from '../shared/ChartHoverActions';

// ---------------------------------------------------------------------------
// Local helpers
// ---------------------------------------------------------------------------

function _safe_div(num: number, den: number): number {
  return den > 0 ? Math.round((num / den) * 100) / 100 : 0;
}

/** Tone for an admit rate (used by source + owner tables). */
function admitRateTone(pct: number): 'good' | 'warn' | 'bad' {
  if (pct >= 15) return 'good';
  if (pct >= 5) return 'warn';
  return 'bad';
}

/** Tone for a stage-to-stage conversion percentage. */
function stageRateTone(pct: number): 'good' | 'warn' | 'bad' {
  if (pct >= 50) return 'good';
  if (pct >= 25) return 'warn';
  return 'bad';
}

function fmtPct(v: number): string {
  return `${v.toFixed(1)}%`;
}

// ---------------------------------------------------------------------------
// OverviewTab
// ---------------------------------------------------------------------------

export interface OverviewTabProps {
  startDate: string;
  endDate: string;
}

export function OverviewTab({ startDate, endDate }: OverviewTabProps): React.JSX.Element {
  const [data, setData] = useState<OverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    setError(null);
    synthReportApi
      .getOverview(startDate, endDate)
      .then((d) => setData(d))
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false));
  }, [startDate, endDate]);

  if (loading) return <div className="syn-loading">Loading…</div>;
  if (error) return <div className="syn-error">{error}</div>;
  if (!data) return <></>;

  const {
    spend_summary,
    lead_summary,
    opp_summary,
    efficiency,
    combined_source_breakdown,
    staleness,
    top_owners,
    available_data,
  } = data;
  const hasAds = Boolean(available_data.google_ads || available_data.meta_ads);
  const hasSF = Boolean(available_data.salesforce);
  const hasOpps = Boolean(available_data.sf_opportunities);

  // ---- KPI tiles --------------------------------------------------------
  const kpiItems: KpiItem[] = [];
  if (hasAds) {
    kpiItems.push({ label: 'Total Spend', value: formatCurrency(spend_summary.total_spend) });
  }
  if (hasSF) {
    kpiItems.push({ label: 'Total Leads', value: formatNumber(lead_summary.total_leads) });
    kpiItems.push({
      label: 'Admit Rate',
      value: fmtPct(lead_summary.admit_rate),
      tone: admitRateTone(lead_summary.admit_rate),
    });
    kpiItems.push({ label: 'Admitted', value: formatNumber(lead_summary.admitted_count) });
  }
  if (hasAds && hasSF) {
    kpiItems.push({ label: 'Cost / Lead', value: formatCurrency(efficiency.overall_cpl) });
    kpiItems.push({
      label: 'Cost / Admit',
      value: efficiency.cost_per_admit > 0 ? formatCurrency(efficiency.cost_per_admit) : 'N/A',
    });
  }
  if (hasOpps) {
    kpiItems.push({
      label: 'Pipeline',
      value: opp_summary.pipeline_value > 0 ? formatCurrency(opp_summary.pipeline_value) : 'N/A',
    });
    kpiItems.push({
      label: 'Win Rate',
      value: fmtPct(opp_summary.win_rate),
      tone: stageRateTone(opp_summary.win_rate),
    });
  }
  const kpiCols: 6 | 7 | 8 | 9 = kpiItems.length >= 8 ? 8 : kpiItems.length >= 7 ? 7 : 6;

  // ---- Daily-spend chart ------------------------------------------------
  const dailyPoints: DualLinePoint[] = spend_summary.daily_spend.map((p) => {
    const d = new Date(p.date);
    return {
      x: `${d.getMonth() + 1}/${d.getDate()}`,
      a: p.google,
      b: p.meta,
    };
  });

  // Pick chart palette + labels based on which platforms have data.
  const showGoogle = Boolean(available_data.google_ads);
  const showMeta = Boolean(available_data.meta_ads);
  const aColor = '#3b82f6'; // syn-blue
  const bColor = showMeta ? '#a855f7' /* syn-purple */ : 'transparent';
  const aLabel = showGoogle
    ? `Google Ads — ${formatCurrency(spend_summary.google_spend)}`
    : 'Google Ads — $0';
  const bLabel = showMeta
    ? `Meta Ads — ${formatCurrency(spend_summary.meta_spend)}`
    : '';
  // When only Meta has data, swap so the visible series sits on series A.
  const swap = showMeta && !showGoogle;
  const chartA: DualLinePoint[] = swap
    ? dailyPoints.map((p) => ({ x: p.x, a: p.b, b: 0 }))
    : dailyPoints;
  const chartAColor = swap ? '#a855f7' : aColor;
  const chartBColor = swap ? 'transparent' : bColor;
  const chartALabel = swap ? `Meta Ads — ${formatCurrency(spend_summary.meta_spend)}` : aLabel;
  const chartBLabel = swap ? '' : bLabel;

  const fmtCurrencyAxis = (v: number): string =>
    v >= 1000 ? `$${(v / 1000).toFixed(0)}k` : `$${v.toFixed(0)}`;

  // ---- Lead funnel ------------------------------------------------------
  // Tree-aware: pass parent_stage_key from the API and let StageCards compute
  // rates against the tree parent. Standalone (non-funnel) buckets render in
  // a separate row below.
  const leadFunnelItems = lead_summary.funnel.filter((s) => s.is_funnel_stage !== false);
  const leadStandaloneItems = lead_summary.funnel.filter((s) => s.is_funnel_stage === false);
  const leadFunnelStages: StageCard[] = leadFunnelItems.map((s) => ({
    key: s.stage,
    label: s.label,
    count: s.count,
    color: s.color,
    parentStageKey: s.parent_stage_key ?? null,
    value: s.amount && s.amount > 0 ? formatCurrency(s.amount) : undefined,
  }));
  const leadStandaloneStages: StageCard[] = leadStandaloneItems.map((s) => ({
    key: s.stage,
    label: s.label,
    count: s.count,
    color: s.color,
  }));

  // ---- Opp funnel -------------------------------------------------------
  // Mirrors the Lead block. opp_summary.funnel is optional (legacy response
  // before the Overview backend started emitting it); when missing we just
  // skip the slab.
  const oppFunnelArray = opp_summary.funnel ?? [];
  const oppFunnelItems = oppFunnelArray.filter((s) => s.is_funnel_stage !== false);
  const oppStandaloneItems = oppFunnelArray.filter((s) => s.is_funnel_stage === false);
  const oppFunnelStages: StageCard[] = oppFunnelItems.map((s) => ({
    key: s.stage,
    label: s.label,
    count: s.count,
    color: s.color,
    parentStageKey: s.parent_stage_key ?? null,
    value: s.amount && s.amount > 0 ? formatCurrency(s.amount) : undefined,
  }));
  const oppStandaloneStages: StageCard[] = oppStandaloneItems.map((s) => ({
    key: s.stage,
    label: s.label,
    count: s.count,
    color: s.color,
  }));

  // ---- Combined Source table -------------------------------------------
  const sourceCols: DataTableColumn<CombinedSourceRow>[] = [
    {
      key: 'source',
      label: 'Source',
      align: 'left',
      primary: true,
      render: (r) => r.group_label,
    },
  ];
  if (hasAds) {
    sourceCols.push(
      {
        key: 'spend',
        label: 'Spend',
        align: 'right',
        group: 'Ad Spend',
        render: (r) => (r.spend > 0 ? formatCurrency(r.spend) : '—'),
      },
      {
        key: 'cpl',
        label: 'CPL',
        align: 'right',
        group: 'Ad Spend',
        defaultTone: 'mute',
        render: (r) => (r.cpl > 0 ? formatCurrency(r.cpl) : '—'),
      },
      {
        key: 'cpa',
        label: 'CPA',
        align: 'right',
        group: 'Ad Spend',
        defaultTone: 'mute',
        render: (r) => (r.cpa > 0 ? formatCurrency(r.cpa) : '—'),
      },
    );
  }
  sourceCols.push(
    {
      key: 'leads_total',
      label: 'Total',
      align: 'right',
      group: 'Leads',
      render: (r) => formatNumber(r.leads_total),
    },
    {
      key: 'leads_admitted',
      label: 'Admitted',
      align: 'right',
      group: 'Leads',
      defaultTone: 'good',
      render: (r) => formatNumber(r.leads_admitted),
    },
    {
      key: 'leads_admit_rate',
      label: 'Admit %',
      align: 'right',
      group: 'Leads',
      render: (r) => fmtPct(r.leads_admit_rate),
      toneFor: (r) => admitRateTone(r.leads_admit_rate),
    },
  );
  if (hasOpps) {
    sourceCols.push(
      {
        key: 'opps_total',
        label: 'Total',
        align: 'right',
        group: 'Opportunities',
        render: (r) => formatNumber(r.opps_total),
      },
      {
        key: 'opps_admitted',
        label: 'Admitted',
        align: 'right',
        group: 'Opportunities',
        defaultTone: 'good',
        render: (r) => formatNumber(r.opps_admitted),
      },
    );
  }

  // ---- Owner table ------------------------------------------------------
  const ownerCols: DataTableColumn<TopOwnerRow>[] = [
    {
      key: 'owner',
      label: 'Owner',
      align: 'left',
      primary: true,
      render: (r) => r.owner_name,
    },
    {
      key: 'leads_total',
      label: 'Total',
      align: 'right',
      group: 'Leads',
      render: (r) => formatNumber(r.leads_total),
    },
    {
      key: 'leads_admitted',
      label: 'Admitted',
      align: 'right',
      group: 'Leads',
      defaultTone: 'good',
      render: (r) => formatNumber(r.leads_admitted),
    },
    {
      key: 'admit_rate',
      label: 'Admit %',
      align: 'right',
      group: 'Leads',
      render: (r) => fmtPct(r.admit_rate),
      toneFor: (r) => admitRateTone(r.admit_rate),
    },
  ];
  if (hasOpps) {
    ownerCols.push({
      key: 'opps_total',
      label: 'Total',
      align: 'right',
      group: 'Opportunities',
      render: (r) => formatNumber(r.opps_total),
    });
  }

  // ---- Staleness cards -------------------------------------------------
  const stalenessTotal =
    staleness.active + staleness.aging + staleness.stale + staleness.dead + staleness.no_activity;
  const stalenessItems: { label: string; sublabel: string; count: number; tone: 'good' | 'warn' | 'bad' | 'mute' }[] = [
    { label: 'Active', sublabel: '< 7 days', count: staleness.active, tone: 'good' },
    { label: 'Aging', sublabel: '7-14 days', count: staleness.aging, tone: 'warn' },
    { label: 'Stale', sublabel: '14-30 days', count: staleness.stale, tone: 'warn' },
    { label: 'Dead', sublabel: '30+ days', count: staleness.dead, tone: 'bad' },
    { label: 'No Activity', sublabel: 'Not tracked', count: staleness.no_activity, tone: 'mute' },
  ];

  // -----------------------------------------------------------------------
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      {/* Executive KPI row */}
      {kpiItems.length > 0 && (
        <Slab
          eyebrow="OVERVIEW"
          title="HEADLINE METRICS"
          meta={`${startDate} → ${endDate} · blended channel rollup`}
        >
          <KpiGrid items={kpiItems} cols={kpiCols} />
        </Slab>
      )}

      {/* Daily ad spend */}
      {hasAds && spend_summary.daily_spend.length > 0 && (
        <Slab eyebrow="DAILY TREND" title="AD SPEND" meta="paid channels by day">
          <ChartHoverActions
            reportType="cross-platform Pulse"
            chartLabel="daily ad spend trend"
            window={`${startDate} → ${endDate}`}
          >
            <DualLineChart
              data={chartA}
              aLabel={chartALabel}
              bLabel={chartBLabel}
              aColor={chartAColor}
              bColor={chartBColor}
              aFormat={fmtCurrencyAxis}
              bFormat={fmtCurrencyAxis}
              height={220}
            />
          </ChartHoverActions>
        </Slab>
      )}
      {hasAds && spend_summary.daily_spend.length === 0 && (
        <Slab eyebrow="DAILY TREND" title="AD SPEND">
          <div className="syn-empty">
            <div className="syn-empty-title">No spend data</div>
            <div className="syn-empty-body">
              No ad spend recorded for the selected window.
            </div>
          </div>
        </Slab>
      )}

      {/* Lead funnel — driven by Lead-side stage_definitions. Tree-aware,
          so custom branches (e.g. Referred Out) render correctly without
          inflating their parent's rate. */}
      {hasSF && leadFunnelStages.length > 0 && (
        <Slab eyebrow="FUNNEL" title="LEAD FUNNEL" meta="stage-by-stage volume — your Lead pipeline shape">
          <StageCards
            stages={leadFunnelStages}
            nonFunnelStages={leadStandaloneStages.length > 0 ? leadStandaloneStages : undefined}
          />
        </Slab>
      )}

      {/* Opp funnel — driven by Opportunity-side stage_definitions. Renders
          even when Lead and Opp pipelines have different topologies. */}
      {hasOpps && oppFunnelStages.length > 0 && (
        <Slab eyebrow="FUNNEL" title="OPPORTUNITY FUNNEL" meta="stage-by-stage volume — your Opp pipeline shape">
          <StageCards
            stages={oppFunnelStages}
            nonFunnelStages={oppStandaloneStages.length > 0 ? oppStandaloneStages : undefined}
          />
        </Slab>
      )}

      {/* Combined source performance */}
      {combined_source_breakdown.length > 0 && (
        <Slab
          eyebrow="BY SOURCE"
          title="SOURCE PERFORMANCE"
          meta="spend, lead quality, pipeline contribution"
        >
          <DataTable<CombinedSourceRow>
            columns={sourceCols}
            rows={combined_source_breakdown}
            rowKey={(r) => r.group_name}
            emptyMessage="No source data in this window"
          />
        </Slab>
      )}

      {/* Top owners */}
      {top_owners.length > 0 && (
        <Slab
          eyebrow="BY OWNER"
          title="OWNER PERFORMANCE"
          meta="leads vs. opportunities by owner"
        >
          <DataTable<TopOwnerRow>
            columns={ownerCols}
            rows={top_owners}
            rowKey={(r) => r.owner_name}
            emptyMessage="No owner data in this window"
          />
        </Slab>
      )}

      {/* Activity staleness */}
      {hasSF && stalenessTotal > 0 && (
        <Slab
          eyebrow="ACTIVITY"
          title="LEAD STALENESS"
          meta="time since last activity"
        >
          <KpiGrid
            items={stalenessItems.map((i) => ({
              label: i.label,
              value: formatNumber(i.count),
              sub: `${i.sublabel} · ${_safe_div(i.count * 100, stalenessTotal).toFixed(0)}%`,
              tone: i.tone,
            }))}
            cols={6}
          />
        </Slab>
      )}

      {/* Opportunity summary */}
      {hasOpps && (
        <Slab
          eyebrow="OPPORTUNITIES"
          title="OPPORTUNITY SUMMARY"
          meta="pipeline + outcomes"
        >
          <KpiGrid
            items={[
              {
                label: 'Total Opps',
                value: formatNumber(opp_summary.total_opportunities),
              },
              {
                label: 'Total Amount',
                value: opp_summary.total_amount > 0 ? formatCurrency(opp_summary.total_amount) : 'N/A',
                tone: 'good',
              },
              {
                label: 'Pipeline',
                value: opp_summary.pipeline_value > 0 ? formatCurrency(opp_summary.pipeline_value) : 'N/A',
                tone: 'warn',
              },
              {
                label: 'Admitted',
                value: formatNumber(opp_summary.admitted_count),
                sub: `${fmtPct(opp_summary.win_rate)} rate`,
                tone: 'good',
              },
            ]}
            cols={6}
          />
        </Slab>
      )}
    </div>
  );
}

export default OverviewTab;
