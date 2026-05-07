// SF Opps drill-down: a single source group, source-value comparison + per-source detail.
// Pure synth-report design system — no Tailwind. Mirrors SFOppsTab in chrome but scoped
// to one group and exposes additional cost-efficiency columns + bottom charts.
import { useEffect, useMemo, useState, Fragment } from 'react';
import type React from 'react';
import {
  synthReportApi,
  type OppSourceGroupDetailResponse,
  type StageDefinition,
} from '../../../../services/synthReportApi';
import { formatCurrency, formatNumber } from '../../../../lib/utils';
import {
  Slab,
  KpiGrid,
  DualLineChart,
  type KpiItem,
  type DataTableColumn,
} from '../../shared';

const FUNNEL_STAGES = ['new', 'pending_vob', 'viable_vob', 'pitched', 'admitted'] as const;
type FunnelKey = (typeof FUNNEL_STAGES)[number];

const STAGE_LABEL: Record<FunnelKey, string> = {
  new: 'New',
  pending_vob: 'P. VOB',
  viable_vob: 'V. VOB',
  pitched: 'Pitched',
  admitted: 'Admitted',
};

const STALE_COLOR: Record<string, string> = {
  active: '#79C779',
  aging: '#F4B55A',
  stale: '#E08A4A',
  dead: '#D6605A',
  no_activity: '#7B8694',
};

const TREND_PALETTE = ['#4FD1C5', '#A98BD9', '#79C779', '#F4B55A', '#D6605A'];

// ---------------------------------------------------------------------------
// Types

export interface SourceGroupDetailOppsProps {
  groupName: string;
  startDate: string;
  endDate: string;
  onBack: () => void;
}

type SortDir = 'asc' | 'desc';

// ---------------------------------------------------------------------------
// Helpers

function safePct(num: number, den: number): string {
  if (den <= 0 || num <= 0) return '—';
  return `${((num / den) * 100).toFixed(1)}%`;
}

function rateTone(rate: number, mid: number, hi: number): 'good' | 'warn' | 'bad' {
  if (rate >= hi) return 'good';
  if (rate >= mid) return 'warn';
  return 'bad';
}

function velocityTone(days: number | null | undefined): 'good' | 'warn' | 'bad' | undefined {
  if (days == null) return undefined;
  if (days <= 5) return 'good';
  if (days <= 14) return 'warn';
  return 'bad';
}

// Tiny stacked horizontal bar showing staleness composition.
function StalenessBar(props: {
  data: { active: number; aging: number; stale: number; dead: number; no_activity: number };
  total: number;
}): React.JSX.Element {
  const { data, total } = props;
  if (!total) return <span style={{ color: 'var(--ink-mute)', fontSize: 11 }}>—</span>;
  return (
    <div
      title={`Active: ${data.active}, Aging: ${data.aging}, Stale: ${data.stale}, Dead: ${data.dead}, No Activity: ${data.no_activity}`}
      style={{
        display: 'flex',
        height: 8,
        width: '100%',
        minWidth: 80,
        borderRadius: 999,
        overflow: 'hidden',
        background: 'var(--canvas-2)',
      }}
    >
      {(['active', 'aging', 'stale', 'dead', 'no_activity'] as const).map((k) => {
        const pct = ((data[k] || 0) / total) * 100;
        if (pct <= 0) return null;
        return (
          <div
            key={k}
            style={{
              width: `${pct}%`,
              background: STALE_COLOR[k],
            }}
          />
        );
      })}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Component

export function SourceGroupDetailOpps(props: SourceGroupDetailOppsProps): React.JSX.Element {
  const { groupName, startDate, endDate, onBack } = props;

  const [data, setData] = useState<OppSourceGroupDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [sortField, setSortField] = useState<string>('total_count');
  const [sortDir, setSortDir] = useState<SortDir>('desc');
  const [expandedRow, setExpandedRow] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);

  useEffect(() => {
    setLoading(true);
    setError(null);
    synthReportApi
      .getSFOppsSourceGroupDetail({ startDate, endDate, groupName, includeAll: showAll })
      .then((d) => {
        setData(d);
        setExpandedRow(null);
      })
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false));
  }, [startDate, endDate, groupName, showAll]);

  // Derived line points for the trend chart. Hooks must run on every render
  // (Rules of Hooks), so this lives ABOVE the conditional returns. The empty
  // array fallback covers the loading/error/no-data branches without crashing.
  type LinePoint = { x: string; a: number; b: number };
  const linePoints: LinePoint[] = useMemo(() => {
    const top5 = data ? data.source_values.slice(0, 5) : [];
    if (top5.length === 0) return [];
    const dates = new Set<string>();
    top5.forEach((sv) => sv.trend.forEach((t) => dates.add(t.date)));
    const sortedDates = Array.from(dates).sort();
    const sv0 = top5[0];
    const sv1 = top5[1];
    return sortedDates.map((d) => {
      const a = sv0?.trend.find((t) => t.date === d)?.count ?? 0;
      const b = sv1?.trend.find((t) => t.date === d)?.count ?? 0;
      const mm = d.slice(5);
      return { x: mm, a, b };
    });
  }, [data]);

  if (loading) {
    return (
      <div>
        <div className="syn-back-row">
          <button type="button" className="syn-back-btn" onClick={onBack}>
            ← Back to SF Opps
          </button>
        </div>
        <div className="syn-loading">Loading source detail…</div>
      </div>
    );
  }
  if (error) {
    return (
      <div>
        <div className="syn-back-row">
          <button type="button" className="syn-back-btn" onClick={onBack}>
            ← Back to SF Opps
          </button>
        </div>
        <div className="syn-error">{error}</div>
      </div>
    );
  }
  if (!data) return <span />;

  const { summary, source_values } = data;
  const hasSpend = (data.has_campaign_mappings || source_values.some((sv) => sv.spend && sv.spend > 0)) ?? false;

  // ----- Dynamic stage columns -----
  // Honours per-org pipeline layout from /sf-opps/source-group-detail.
  // Legacy responses without stage_definitions fall back to the predefined
  // 5-stage list so older tenants keep rendering.
  const stageColumns: StageDefinition[] =
    data.stage_definitions && data.stage_definitions.funnel.length > 0
      ? [...data.stage_definitions.funnel].sort((a, b) => a.display_order - b.display_order)
      : FUNNEL_STAGES.map((k, i) => ({
          key: k,
          label: STAGE_LABEL[k],
          color: '#6b7280',
          display_order: i,
          parent_stage_key: i > 0 ? FUNNEL_STAGES[i - 1] : null,
          is_predefined: true,
          is_funnel_stage: true,
        }));

  // ---------- KPIs ----------
  const kpis: KpiItem[] = [
    { label: 'Total Opps', value: formatNumber(summary.total_count) },
    {
      label: 'Total Amount',
      value: summary.total_amount > 0 ? formatCurrency(summary.total_amount) : '—',
    },
    {
      label: 'Win Rate',
      value: `${summary.win_rate.toFixed(1)}%`,
      tone: summary.win_rate >= 15 ? 'good' : summary.win_rate >= 5 ? 'warn' : 'bad',
    },
    {
      label: 'Avg Velocity',
      value: summary.avg_velocity_days != null ? `${summary.avg_velocity_days}d` : '—',
      sub: summary.avg_velocity_days != null ? 'days to admitted' : undefined,
      tone: velocityTone(summary.avg_velocity_days),
    },
    {
      label: 'Stale %',
      value: `${summary.stale_pct.toFixed(1)}%`,
      sub: 'stale + dead',
      tone: summary.stale_pct >= 30 ? 'bad' : summary.stale_pct >= 15 ? 'warn' : 'good',
    },
  ];
  if (summary.total_spend != null && summary.total_spend > 0) {
    kpis.push({
      label: 'Total Spend',
      value: formatCurrency(summary.total_spend),
      sub: summary.cpl != null ? `CPL ${formatCurrency(summary.cpl)}` : undefined,
    });
  }

  // ---------- Sort + filter ----------
  const sorted = [...source_values].sort((a, b) => {
    let av: number;
    let bv: number;
    switch (sortField) {
      case 'total_count':
        av = a.total_count;
        bv = b.total_count;
        break;
      case 'total_amount':
        av = a.total_amount;
        bv = b.total_amount;
        break;
      case 'admit_rate':
        av = a.admit_rate;
        bv = b.admit_rate;
        break;
      case 'velocity':
        av = a.velocity.admitted ?? 999;
        bv = b.velocity.admitted ?? 999;
        break;
      case 'spend':
        av = a.spend ?? 0;
        bv = b.spend ?? 0;
        break;
      case 'cpl':
        av = a.cpl ?? 999;
        bv = b.cpl ?? 999;
        break;
      default:
        if (stageColumns.some((s) => s.key === sortField)) {
          av = a.funnel[sortField]?.count || 0;
          bv = b.funnel[sortField]?.count || 0;
        } else {
          av = a.total_count;
          bv = b.total_count;
        }
    }
    return sortDir === 'desc' ? bv - av : av - bv;
  });

  const handleSort = (key: string): void => {
    if (key === sortField) setSortDir((d) => (d === 'desc' ? 'asc' : 'desc'));
    else {
      setSortField(key);
      setSortDir('desc');
    }
  };

  // Top-5 used by the daily-trend chart (already memoized as linePoints above).
  const top5 = source_values.slice(0, 5);

  // ---------- DataTable: source-value comparison ----------
  type Row = (typeof source_values)[number];

  const compColumns: DataTableColumn<Row>[] = [
    {
      key: 'expander',
      label: '',
      width: 28,
      render: (row) => (
        <span style={{ color: 'var(--ink-mute)', fontSize: 11 }}>
          {expandedRow === row.source_value ? '▾' : '▸'}
        </span>
      ),
    },
    {
      key: 'source_value',
      label: 'Source',
      align: 'left',
      primary: true,
      sortable: true,
      render: (row) => (
        <span title={row.source_value} style={{ display: 'inline-block', maxWidth: 220, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          {row.source_value}
        </span>
      ),
    },
    {
      key: 'total_count',
      label: 'Count',
      align: 'right',
      sortable: true,
      render: (row) => formatNumber(row.total_count),
    },
    ...stageColumns.map((stage) => ({
      key: stage.key,
      label: stage.label,
      align: 'right' as const,
      sortable: true,
      defaultTone: 'mute' as const,
      render: (row: Row) => formatNumber(row.funnel[stage.key]?.count || 0),
    })),
    {
      key: 'lvob',
      label: 'L>VOB',
      align: 'right',
      defaultTone: 'mute',
      group: 'Stage Conversion',
      render: (row) => safePct(row.funnel.pending_vob?.count || 0, row.total_count),
    },
    {
      key: 'vobv',
      label: 'VOB>V',
      align: 'right',
      defaultTone: 'mute',
      group: 'Stage Conversion',
      render: (row) => safePct(row.funnel.viable_vob?.count || 0, row.funnel.pending_vob?.count || 0),
    },
    {
      key: 'vp',
      label: 'V>P',
      align: 'right',
      defaultTone: 'mute',
      group: 'Stage Conversion',
      render: (row) => safePct(row.funnel.pitched?.count || 0, row.funnel.viable_vob?.count || 0),
    },
    {
      key: 'pa',
      label: 'P>A',
      align: 'right',
      defaultTone: 'mute',
      group: 'Stage Conversion',
      render: (row) => safePct(row.funnel.admitted?.count || 0, row.funnel.pitched?.count || 0),
    },
    {
      key: 'admit_rate',
      label: 'Win %',
      align: 'right',
      sortable: true,
      render: (row) => `${row.admit_rate.toFixed(1)}%`,
      toneFor: (row) => rateTone(row.admit_rate, 5, 10),
    },
  ];

  if (hasSpend) {
    compColumns.push(
      {
        key: 'spend',
        label: 'Spend',
        align: 'right',
        sortable: true,
        group: 'Cost',
        render: (row) => (row.spend && row.spend > 0 ? formatCurrency(row.spend) : '—'),
      },
      {
        key: 'clicks',
        label: 'Clicks',
        align: 'right',
        defaultTone: 'mute',
        group: 'Cost',
        render: (row) => (row.clicks && row.clicks > 0 ? formatNumber(row.clicks) : '—'),
      },
      {
        key: 'cpc',
        label: 'CPC',
        align: 'right',
        defaultTone: 'mute',
        group: 'Cost',
        render: (row) =>
          row.clicks && row.clicks > 0 && row.spend && row.spend > 0
            ? formatCurrency(row.spend / row.clicks)
            : '—',
      },
      {
        key: 'cpl',
        label: 'CPL',
        align: 'right',
        sortable: true,
        defaultTone: 'mute',
        group: 'Cost',
        render: (row) => (row.cpl != null ? formatCurrency(row.cpl) : '—'),
      },
      {
        key: 'cpvob',
        label: 'CPVOB',
        align: 'right',
        defaultTone: 'mute',
        group: 'Cost',
        render: (row) => {
          const vobs = row.funnel.pending_vob?.count || 0;
          return vobs > 0 && row.spend && row.spend > 0 ? formatCurrency(row.spend / vobs) : '—';
        },
      },
      {
        key: 'cpviable',
        label: 'CPViable',
        align: 'right',
        defaultTone: 'mute',
        group: 'Cost',
        render: (row) => {
          const v = row.funnel.viable_vob?.count || 0;
          return v > 0 && row.spend && row.spend > 0 ? formatCurrency(row.spend / v) : '—';
        },
      },
      {
        key: 'cpadmit',
        label: 'CPAdmit',
        align: 'right',
        defaultTone: 'mute',
        group: 'Cost',
        render: (row) => {
          const a = row.funnel.admitted?.count || 0;
          return a > 0 && row.spend && row.spend > 0 ? formatCurrency(row.spend / a) : '—';
        },
      },
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      {/* Back row + group header */}
      <div className="syn-back-row" style={{ justifyContent: 'space-between' }}>
        <button type="button" className="syn-back-btn" onClick={onBack}>
          ← Back to SF Opps
        </button>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <span
            style={{
              fontFamily: 'Inter, sans-serif',
              fontSize: 16,
              fontWeight: 600,
              color: 'var(--ink)',
            }}
          >
            {data.group_label}
          </span>
          <span className="syn-chip" style={{ background: 'var(--canvas-2)', color: 'var(--ink-mute)', borderColor: 'var(--border-card)' }}>
            {source_values.length} sources
          </span>
          <button
            type="button"
            className="syn-back-btn"
            style={
              showAll
                ? { background: 'var(--accent-soft)', color: 'var(--accent)', borderColor: 'var(--accent-line)' }
                : undefined
            }
            onClick={() => setShowAll((v) => !v)}
          >
            {showAll ? 'Showing all' : 'Show all sources'}
          </button>
        </div>
      </div>

      {/* Headline KPIs */}
      <Slab eyebrow="GROUP DETAIL" title="Headline metrics" meta={`${data.group_label} · in window`}>
        <KpiGrid items={kpis} cols={6} />
      </Slab>

      {/* Comparison table — DataTable with expander column + per-row drawer below */}
      <Slab eyebrow="COMPARISON" title="Source values" meta="Click a row for staleness, velocity, owners">
        <CompTable
          columns={compColumns}
          rows={sorted}
          expandedRow={expandedRow}
          setExpandedRow={setExpandedRow}
          sortField={sortField}
          sortDir={sortDir}
          onSort={handleSort}
          hasSpend={hasSpend}
          stageColumns={stageColumns}
        />
      </Slab>

      {/* Bottom charts grid */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))', gap: 16 }}>
        {linePoints.length > 0 && top5.length > 0 && (
          <Slab eyebrow="DAILY TREND" title={`Top ${Math.min(2, top5.length)} sources`} meta="counts per day">
            <DualLineChart
              data={linePoints}
              aLabel={top5[0]?.source_value || ''}
              bLabel={top5[1]?.source_value || ''}
              aColor={TREND_PALETTE[0]}
              bColor={TREND_PALETTE[1]}
              aFormat={(v) => Math.round(v).toString()}
              bFormat={(v) => Math.round(v).toString()}
              height={240}
            />
          </Slab>
        )}

        <Slab eyebrow="VELOCITY" title="Top 10 sources — admitted" meta="avg days to admitted">
          <VelocityBars rows={source_values.slice(0, 10).filter((sv) => sv.velocity.admitted != null)} />
        </Slab>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Helper: comparison table with expand-row drawer (DataTable can't render
// arbitrary detail rows, so we inline a thin wrapper that reuses its column
// renderers for chrome consistency).

function CompTable<Row extends OppSourceGroupDetailResponse['source_values'][number]>(props: {
  columns: DataTableColumn<Row>[];
  rows: Row[];
  expandedRow: string | null;
  setExpandedRow: (v: string | null) => void;
  sortField: string;
  sortDir: SortDir;
  onSort: (key: string) => void;
  hasSpend: boolean;
  stageColumns: StageDefinition[];
}): React.JSX.Element {
  const { columns, rows, expandedRow, setExpandedRow, sortField, sortDir, onSort, hasSpend, stageColumns } = props;

  const colCount = columns.length;
  const hasGroups = columns.some((c) => Boolean(c.group));
  const groupSpans: { label: string | null; colSpan: number }[] = [];
  for (const col of columns) {
    const label = col.group ?? null;
    const last = groupSpans[groupSpans.length - 1];
    if (last && last.label !== null && last.label === label) last.colSpan += 1;
    else groupSpans.push({ label, colSpan: 1 });
  }

  return (
    <div className="syn-table-wrap">
      <table className={hasGroups ? 'syn-table syn-table-grouped' : 'syn-table'}>
        <thead>
          {hasGroups && (
            <tr>
              {groupSpans.map((g, i) => {
                if (g.label === null) {
                  const stubs: React.JSX.Element[] = [];
                  for (let p = 0; p < g.colSpan; p += 1) {
                    stubs.push(<th key={`g-empty-${i}-${p}`} className="syn-thgroup" />);
                  }
                  return stubs;
                }
                return (
                  <th key={`g-${i}-${g.label}`} className="syn-thgroup" colSpan={g.colSpan}>
                    {g.label}
                  </th>
                );
              })}
            </tr>
          )}
          <tr>
            {columns.map((col) => {
              const isNum = col.align === 'right';
              const isSorted = Boolean(col.sortable && sortField === col.key);
              const headerClasses: string[] = [];
              if (isNum) headerClasses.push('syn-th-num');
              if (col.sortable) headerClasses.push('syn-table-sortable');
              if (isSorted) headerClasses.push('on');
              const indicator = isSorted ? (sortDir === 'asc' ? ' ↑' : ' ↓') : '';
              return (
                <th
                  key={col.key}
                  className={headerClasses.join(' ') || undefined}
                  style={col.width ? { width: col.width } : undefined}
                  onClick={col.sortable ? () => onSort(col.key) : undefined}
                  scope="col"
                >
                  {col.label}
                  {indicator}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 ? (
            <tr>
              <td colSpan={colCount} className="syn-empty">
                No source values
              </td>
            </tr>
          ) : (
            rows.map((row) => {
              const isExpanded = expandedRow === row.source_value;
              return (
                <Fragment key={row.source_value}>
                  <tr
                    onClick={() => setExpandedRow(isExpanded ? null : row.source_value)}
                    style={{ cursor: 'pointer' }}
                  >
                    {columns.map((col) => {
                      const tone = col.toneFor ? col.toneFor(row) : col.defaultTone;
                      const cls: string[] = [];
                      if (col.primary) cls.push('syn-table-name');
                      if (col.align === 'right') cls.push(tone === 'mute' ? 'syn-table-num-mute' : 'syn-table-num');
                      const value = col.render(row);
                      const wrap =
                        tone === 'good' || tone === 'warn' || tone === 'bad' ? (
                          <span className={`syn-tone-${tone}`}>{value}</span>
                        ) : (
                          value
                        );
                      return (
                        <td key={col.key} className={cls.join(' ') || undefined}>
                          {wrap}
                        </td>
                      );
                    })}
                  </tr>
                  {isExpanded && (
                    <tr>
                      <td colSpan={colCount} style={{ background: 'var(--canvas-2)', padding: 16 }}>
                        <SourceValueDrawer row={row} hasSpend={hasSpend} stageColumns={stageColumns} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })
          )}
        </tbody>
      </table>
    </div>
  );
}

function SourceValueDrawer(props: {
  row: OppSourceGroupDetailResponse['source_values'][number];
  hasSpend: boolean;
  stageColumns: StageDefinition[];
}): React.JSX.Element {
  const { row, stageColumns } = props;
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 18 }}>
      {/* Campaigns */}
      {row.campaigns && row.campaigns.length > 0 && (
        <div style={{ gridColumn: '1 / -1' }}>
          <div className="syn-eyebrow" style={{ marginBottom: 6 }}>
            Assigned Campaigns
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {row.campaigns.map((c) => (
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
        </div>
      )}

      {/* Staleness */}
      <div>
        <div className="syn-eyebrow" style={{ marginBottom: 8 }}>
          Activity Staleness
        </div>
        <StalenessBar data={row.staleness} total={row.total_count} />
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 8, fontSize: 10.5 }}>
          {Object.entries(row.staleness).map(([k, v]) => (
            <span key={k} style={{ display: 'inline-flex', alignItems: 'center', gap: 4, color: 'var(--ink-soft)' }}>
              <span
                style={{
                  width: 7,
                  height: 7,
                  borderRadius: 999,
                  background: STALE_COLOR[k] || '#7B8694',
                }}
              />
              {k === 'no_activity' ? 'None' : k}: {v}
            </span>
          ))}
        </div>
      </div>

      {/* Velocity */}
      <div>
        <div className="syn-eyebrow" style={{ marginBottom: 8 }}>
          Velocity (avg days)
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 8 }}>
          {(['pending_vob', 'viable_vob', 'pitched', 'admitted'] as const).map((fs) => {
            const v = row.velocity[fs];
            const tone = velocityTone(v);
            const colorByTone = tone === 'good' ? 'var(--syn-green)' : tone === 'warn' ? 'var(--syn-amber)' : tone === 'bad' ? 'var(--syn-red)' : 'var(--ink-mute)';
            return (
              <div
                key={fs}
                className="syn-conv-cell"
                style={{ borderRadius: 8, padding: 10, textAlign: 'center', background: 'var(--surface-2)' }}
              >
                <div className="syn-conv-label" style={{ fontSize: 8.5 }}>
                  {stageColumns.find((s) => s.key === fs)?.label ?? STAGE_LABEL[fs]}
                </div>
                <div className="syn-conv-value" style={{ fontSize: 16, color: colorByTone }}>
                  {v != null ? `${v}d` : '—'}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Top owners */}
      <div>
        <div className="syn-eyebrow" style={{ marginBottom: 8 }}>
          Top Owners
        </div>
        {row.top_owners.length === 0 ? (
          <span style={{ color: 'var(--ink-mute)', fontSize: 11 }}>No data</span>
        ) : (
          row.top_owners.map((o) => (
            <div
              key={o.name}
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                fontSize: 12,
                color: 'var(--ink-soft)',
                padding: '3px 0',
                borderBottom: '1px solid var(--hairline)',
              }}
            >
              <span>{o.name}</span>
              <span style={{ color: 'var(--ink)', fontVariantNumeric: 'tabular-nums' }}>{o.count}</span>
            </div>
          ))
        )}
      </div>
    </div>
  );
}

// Inline horizontal velocity bars chart (top 10 sources).
function VelocityBars(props: {
  rows: OppSourceGroupDetailResponse['source_values'];
}): React.JSX.Element {
  const { rows } = props;
  if (rows.length === 0) {
    return <div className="syn-empty">No velocity data</div>;
  }
  const max = Math.max(...rows.map((r) => r.velocity.admitted ?? 0), 1);
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      {rows.map((sv) => {
        const v = sv.velocity.admitted ?? 0;
        const pct = (v / max) * 100;
        const tone = velocityTone(v);
        const color = tone === 'good' ? '#79C779' : tone === 'warn' ? '#F4B55A' : '#D6605A';
        const label = sv.source_value.length > 28 ? sv.source_value.slice(0, 28) + '…' : sv.source_value;
        return (
          <div key={sv.source_value} style={{ display: 'grid', gridTemplateColumns: '160px 1fr 50px', alignItems: 'center', gap: 8 }}>
            <span style={{ fontSize: 11, color: 'var(--ink-soft)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }} title={sv.source_value}>
              {label}
            </span>
            <div style={{ height: 14, background: 'var(--canvas-2)', borderRadius: 4, overflow: 'hidden', border: '1px solid var(--hairline)' }}>
              <div
                style={{
                  width: `${Math.max(pct, 2)}%`,
                  height: '100%',
                  background: `${color}33`,
                  borderLeft: `3px solid ${color}`,
                }}
              />
            </div>
            <span style={{ textAlign: 'right', fontVariantNumeric: 'tabular-nums', fontSize: 11, color: 'var(--ink)' }}>
              {v}d
            </span>
          </div>
        );
      })}
    </div>
  );
}
