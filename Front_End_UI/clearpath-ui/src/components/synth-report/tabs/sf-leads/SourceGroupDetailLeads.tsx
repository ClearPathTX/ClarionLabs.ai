// SF Leads source-group drill-down view.
// Mirrors the main SF Leads layout, scoped to one source_group, with an
// expandable per-source-value comparison table and a top-N daily-trend chart.
import { Fragment, useEffect, useState, type JSX } from 'react'
import { ChevronDown, ChevronRight } from 'lucide-react'
import { Slab, KpiGrid, type KpiItem } from '../../shared'
import {
  synthReportApi,
  type SourceGroupDetailResponse,
  type SourceGroupLeadValue,
  type StageDefinition,
} from '../../../../services/synthReportApi'
import { formatCurrency, formatNumber } from '../../../../lib/utils'
import {
  BackRow,
  FUNNEL_STAGES,
  STAGE_COLORS,
  STAGE_LABELS,
  STALENESS_COLORS,
  StalenessBar,
} from './components'

export interface SourceGroupDetailLeadsProps {
  groupName: string
  startDate: string
  endDate: string
  onBack: () => void
}

// Built-in sort columns plus any dynamic funnel-stage key (string keyed off
// stageColumns at runtime).
type SortField =
  | 'source_value'
  | 'total'
  | 'admit_rate'
  | 'stale_pct'
  | 'velocity'
  | 'conv_rate'
  | 'spend'
  | 'cpl'
  | (string & {})

export function SourceGroupDetailLeads({
  groupName,
  startDate,
  endDate,
  onBack,
}: SourceGroupDetailLeadsProps): JSX.Element {
  const [data, setData] = useState<SourceGroupDetailResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [sortField, setSortField] = useState<SortField>('total')
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc')
  const [expandedRow, setExpandedRow] = useState<string | null>(null)
  const [showAll, setShowAll] = useState(false)

  useEffect(() => {
    setLoading(true)
    setError(null)
    synthReportApi
      .getSFLeadsSourceGroupDetail({
        startDate,
        endDate,
        groupName,
        includeAll: showAll,
      })
      .then((d) => {
        setData(d)
        setExpandedRow(null)
      })
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false))
  }, [startDate, endDate, groupName, showAll])

  if (loading) return <div className="syn-loading">Loading source detail…</div>
  if (error) return <div className="syn-error">{error}</div>
  if (!data) return <div className="syn-loading">…</div>

  const { summary, source_values } = data
  const hasSpend =
    Boolean(data.has_campaign_mappings) ||
    source_values.some((sv) => sv.spend != null && sv.spend > 0)

  // ----- Dynamic stage columns -----
  // Honours per-org pipeline layout from /sf-leads/source-group-detail.
  // Legacy responses without stage_definitions fall back to the predefined
  // 5-stage list so older tenants keep rendering.
  const stageColumns: StageDefinition[] =
    data.stage_definitions && data.stage_definitions.funnel.length > 0
      ? [...data.stage_definitions.funnel].sort((a, b) => a.display_order - b.display_order)
      : FUNNEL_STAGES.map((k, i) => ({
          key: k,
          label: STAGE_LABELS[k],
          color: STAGE_COLORS[k] ?? '#6b7280',
          display_order: i,
          parent_stage_key: i > 0 ? FUNNEL_STAGES[i - 1] : null,
          is_predefined: true,
          is_funnel_stage: true,
        }))

  const sorted = [...source_values].sort((a, b) => {
    let av = 0
    let bv = 0
    switch (sortField) {
      case 'source_value':
        return sortDir === 'desc'
          ? b.source_value.localeCompare(a.source_value)
          : a.source_value.localeCompare(b.source_value)
      case 'total':
        av = a.total
        bv = b.total
        break
      case 'admit_rate':
        av = a.admit_rate
        bv = b.admit_rate
        break
      case 'stale_pct':
        av = (a.staleness.stale + a.staleness.dead) / (a.total || 1)
        bv = (b.staleness.stale + b.staleness.dead) / (b.total || 1)
        break
      case 'velocity':
        av = a.velocity.admitted ?? 999
        bv = b.velocity.admitted ?? 999
        break
      case 'conv_rate':
        av = a.conversion.rate
        bv = b.conversion.rate
        break
      case 'spend':
        av = a.spend ?? 0
        bv = b.spend ?? 0
        break
      case 'cpl':
        av = a.cpl ?? 999
        bv = b.cpl ?? 999
        break
      default:
        // Funnel-stage column
        av = (a.funnel as Record<string, number>)[sortField] || 0
        bv = (b.funnel as Record<string, number>)[sortField] || 0
    }
    return sortDir === 'desc' ? bv - av : av - bv
  })

  const toggleSort = (field: SortField): void => {
    if (sortField === field) {
      setSortDir((d) => (d === 'desc' ? 'asc' : 'desc'))
    } else {
      setSortField(field)
      setSortDir('desc')
    }
  }

  // Trend chart data — top 5 sources, stacked daily lines
  const top5 = source_values.slice(0, 5)
  const dateSet = new Set<string>()
  top5.forEach((sv) => sv.trend.forEach((t) => dateSet.add(t.date)))
  const trendDates = [...dateSet].sort()
  const top5Series = top5.map((sv) => ({
    label: sv.source_value,
    points: trendDates.map((d) => sv.trend.find((t) => t.date === d)?.count || 0),
  }))

  const kpis: KpiItem[] = [
    { label: 'Total Leads', value: formatNumber(summary.total) },
    {
      label: 'Admit Rate',
      value: `${summary.admit_rate.toFixed(1)}%`,
      tone: summary.admit_rate >= 15 ? 'good' : summary.admit_rate >= 5 ? 'warn' : 'bad',
    },
    {
      label: 'Avg Velocity',
      value: summary.avg_velocity_days != null ? `${summary.avg_velocity_days}d` : '—',
      sub: 'days to admitted',
    },
    {
      label: 'Stale %',
      value: `${summary.stale_pct.toFixed(1)}%`,
      sub: 'stale + dead',
      tone: summary.stale_pct < 20 ? 'good' : summary.stale_pct < 40 ? 'warn' : 'bad',
    },
    { label: 'Converted', value: formatNumber(summary.converted_count) },
    { label: 'Conv. Rate', value: `${summary.conversion_rate.toFixed(1)}%` },
    ...(summary.total_spend != null && summary.total_spend > 0
      ? [
          {
            label: 'Total Spend',
            value: formatCurrency(summary.total_spend),
            sub: summary.cpl != null ? `CPL ${formatCurrency(summary.cpl)}` : undefined,
          } as KpiItem,
        ]
      : []),
  ]

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <BackRow
        label="Back to SF Leads"
        onBack={onBack}
        right={
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span
              style={{
                color: 'var(--ink)',
                fontSize: 16,
                fontWeight: 600,
              }}
            >
              {data.group_label}
            </span>
            <span className="syn-tag-mute">{source_values.length} sources</span>
            <button
              type="button"
              className="syn-page-btn"
              onClick={() => setShowAll((s) => !s)}
            >
              {showAll ? 'Showing all' : 'Show all sources'}
            </button>
          </div>
        }
      />

      <Slab eyebrow={`SF LEADS · ${data.group_label.toUpperCase()}`} title="HEADLINE METRICS">
        <KpiGrid items={kpis} cols={7} />
      </Slab>

      <Slab
        eyebrow="SOURCE COMPARISON"
        title="PER SOURCE VALUE"
        meta={`${sorted.length} rows · click a row to expand`}
      >
        <div className="syn-table-wrap">
          <table className="syn-table">
            <thead>
              <tr>
                <th style={{ width: 24 }} />
                <SortTh
                  field="source_value"
                  label="Source"
                  align="left"
                  sortField={sortField}
                  sortDir={sortDir}
                  onSort={toggleSort}
                />
                <SortTh
                  field="total"
                  label="Total"
                  sortField={sortField}
                  sortDir={sortDir}
                  onSort={toggleSort}
                />
                {stageColumns.map((stage) => (
                  <SortTh
                    key={stage.key}
                    field={stage.key}
                    label={stage.label}
                    sortField={sortField}
                    sortDir={sortDir}
                    onSort={toggleSort}
                  />
                ))}
                <th className="syn-th-num">L→VOB</th>
                <th className="syn-th-num">VOB→V</th>
                <th className="syn-th-num">V→P</th>
                <th className="syn-th-num">P→A</th>
                <SortTh
                  field="admit_rate"
                  label="Admit %"
                  sortField={sortField}
                  sortDir={sortDir}
                  onSort={toggleSort}
                />
                {hasSpend && (
                  <Fragment>
                    <SortTh
                      field="spend"
                      label="Spend"
                      sortField={sortField}
                      sortDir={sortDir}
                      onSort={toggleSort}
                    />
                    <th className="syn-th-num">Clicks</th>
                    <th className="syn-th-num">CPC</th>
                    <SortTh
                      field="cpl"
                      label="CPL"
                      sortField={sortField}
                      sortDir={sortDir}
                      onSort={toggleSort}
                    />
                    <th className="syn-th-num">CPVOB</th>
                    <th className="syn-th-num">CPViable</th>
                    <th className="syn-th-num">CPAdmit</th>
                  </Fragment>
                )}
                <SortTh
                  field="conv_rate"
                  label="Conv %"
                  sortField={sortField}
                  sortDir={sortDir}
                  onSort={toggleSort}
                />
              </tr>
            </thead>
            <tbody>
              {sorted.length === 0 ? (
                <tr>
                  <td colSpan={hasSpend ? 22 : 15} className="syn-empty">
                    No source values for this group
                  </td>
                </tr>
              ) : (
                sorted.map((sv) => {
                  const isExpanded = expandedRow === sv.source_value
                  return (
                    <SourceValueRow
                      key={sv.source_value}
                      sv={sv}
                      hasSpend={hasSpend}
                      stageColumns={stageColumns}
                      expanded={isExpanded}
                      onToggle={() =>
                        setExpandedRow((cur) => (cur === sv.source_value ? null : sv.source_value))
                      }
                    />
                  )
                })
              )}
            </tbody>
          </table>
        </div>
      </Slab>

      {top5Series.length > 0 && trendDates.length > 0 && (
        <Slab
          eyebrow="DAILY TREND"
          title={`TOP ${top5.length} SOURCES`}
          meta={`${trendDates.length} days`}
        >
          <MultiLineChart series={top5Series} xLabels={trendDates} />
        </Slab>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Single source-value row + its expanded detail row
// ---------------------------------------------------------------------------

interface SourceValueRowProps {
  sv: SourceGroupLeadValue
  hasSpend: boolean
  stageColumns: StageDefinition[]
  expanded: boolean
  onToggle: () => void
}

function SourceValueRow({ sv, hasSpend, stageColumns, expanded, onToggle }: SourceValueRowProps): JSX.Element {
  const f = sv.funnel as Record<string, number>
  const vobs = f.pending_vob || 0
  const viable = f.viable_vob || 0
  const pitched = f.pitched || 0
  const admitted = f.admitted || 0
  const spend = sv.spend || 0
  const clicks = sv.clicks || 0

  const admitTone =
    sv.admit_rate >= 10 ? 'good' : sv.admit_rate >= 5 ? 'warn' : 'bad'
  const convTone =
    sv.conversion.rate >= 15 ? 'good' : sv.conversion.rate >= 5 ? 'warn' : 'bad'

  return (
    <Fragment>
      <tr style={{ cursor: 'pointer' }} onClick={onToggle}>
        <td className="syn-table-num-mute" style={{ width: 24, textAlign: 'center' }}>
          {expanded ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
        </td>
        <td
          className="syn-table-name"
          style={{
            maxWidth: 220,
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
          }}
          title={sv.source_value}
        >
          {sv.source_value}
        </td>
        <td className="syn-table-num">{formatNumber(sv.total)}</td>
        {stageColumns.map((stage) => (
          <td key={stage.key} className="syn-table-num">
            {f[stage.key] || 0}
          </td>
        ))}
        <td className="syn-table-num-mute">
          {sv.total > 0 && vobs > 0 ? `${((vobs / sv.total) * 100).toFixed(1)}%` : '—'}
        </td>
        <td className="syn-table-num-mute">
          {vobs > 0 && viable > 0 ? `${((viable / vobs) * 100).toFixed(1)}%` : '—'}
        </td>
        <td className="syn-table-num-mute">
          {viable > 0 && pitched > 0 ? `${((pitched / viable) * 100).toFixed(1)}%` : '—'}
        </td>
        <td className="syn-table-num-mute">
          {pitched > 0 && admitted > 0 ? `${((admitted / pitched) * 100).toFixed(1)}%` : '—'}
        </td>
        <td className="syn-table-num">
          <span className={`syn-tone-${admitTone}`}>{sv.admit_rate.toFixed(1)}%</span>
        </td>
        {hasSpend && (
          <Fragment>
            <td className="syn-table-num">{spend > 0 ? formatCurrency(spend) : '—'}</td>
            <td className="syn-table-num-mute">{clicks > 0 ? formatNumber(clicks) : '—'}</td>
            <td className="syn-table-num-mute">
              {clicks > 0 && spend > 0 ? formatCurrency(spend / clicks) : '—'}
            </td>
            <td className="syn-table-num-mute">
              {sv.cpl != null ? formatCurrency(sv.cpl) : '—'}
            </td>
            <td className="syn-table-num-mute">
              {vobs > 0 && spend > 0 ? formatCurrency(spend / vobs) : '—'}
            </td>
            <td className="syn-table-num-mute">
              {viable > 0 && spend > 0 ? formatCurrency(spend / viable) : '—'}
            </td>
            <td className="syn-table-num-mute">
              {admitted > 0 && spend > 0 ? formatCurrency(spend / admitted) : '—'}
            </td>
          </Fragment>
        )}
        <td className="syn-table-num">
          <span className={`syn-tone-${convTone}`}>{sv.conversion.rate.toFixed(1)}%</span>
        </td>
      </tr>
      {expanded && (
        <tr>
          <td colSpan={hasSpend ? 22 : 15} style={{ background: 'var(--canvas-2)', padding: 14 }}>
            <SourceValueDetail sv={sv} stageColumns={stageColumns} />
          </td>
        </tr>
      )}
    </Fragment>
  )
}

// ---------------------------------------------------------------------------
// Expanded source-value detail body
// ---------------------------------------------------------------------------

function SourceValueDetail({
  sv,
  stageColumns,
}: {
  sv: SourceGroupLeadValue
  stageColumns: StageDefinition[]
}): JSX.Element {
  const eyebrow: React.CSSProperties = {
    fontFamily: "'JetBrains Mono', monospace",
    fontSize: 9,
    fontWeight: 700,
    letterSpacing: '0.18em',
    textTransform: 'uppercase',
    color: 'var(--ink-mute)',
    marginBottom: 6,
  }

  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 16 }}>
      {sv.campaigns && sv.campaigns.length > 0 && (
        <div style={{ gridColumn: '1 / -1' }}>
          <div style={eyebrow}>Assigned Campaigns</div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {sv.campaigns.map((c) => (
              <span
                key={c.campaign_id}
                className="syn-pill-status"
                data-tone={c.platform === 'google_ads' ? 'info' : 'mute'}
              >
                {c.platform === 'google_ads' ? 'Google' : 'Meta'}: {c.campaign_name}
              </span>
            ))}
          </div>
        </div>
      )}

      <div>
        <div style={eyebrow}>Activity Staleness</div>
        <StalenessBar data={sv.staleness} total={sv.total} />
        <div style={{ display: 'flex', gap: 10, marginTop: 8, flexWrap: 'wrap' }}>
          {Object.entries(sv.staleness).map(([k, v]) => (
            <span
              key={k}
              style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 10, color: 'var(--ink-mute)' }}
            >
              <span
                style={{
                  width: 7,
                  height: 7,
                  borderRadius: 999,
                  backgroundColor: STALENESS_COLORS[k],
                }}
              />
              {k === 'no_activity' ? 'None' : k}: {v}
            </span>
          ))}
        </div>
      </div>

      <div>
        <div style={eyebrow}>Velocity (avg days)</div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 6 }}>
          {(['pending_vob', 'viable_vob', 'pitched', 'admitted'] as const).map((fs) => {
            const days = sv.velocity[fs]
            const tone =
              days == null
                ? 'mute'
                : days <= 5
                  ? 'good'
                  : days <= 14
                    ? 'warn'
                    : 'bad'
            return (
              <div
                key={fs}
                style={{
                  background: 'var(--surface-2)',
                  border: '1px solid var(--border-card)',
                  borderRadius: 6,
                  padding: 6,
                  textAlign: 'center',
                }}
              >
                <div
                  style={{
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: 8.5,
                    letterSpacing: '0.16em',
                    textTransform: 'uppercase',
                    color: 'var(--ink-mute)',
                  }}
                >
                  {stageColumns.find((s) => s.key === fs)?.label ?? STAGE_LABELS[fs]}
                </div>
                <div className={`syn-tone-${tone}`} style={{ fontSize: 13, fontWeight: 700 }}>
                  {days != null ? `${days}d` : '—'}
                </div>
              </div>
            )
          })}
        </div>
      </div>

      <div>
        <div style={eyebrow}>Top Owners</div>
        {sv.top_owners.length === 0 ? (
          <span style={{ color: 'var(--ink-mute)', fontSize: 11 }}>No data</span>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
            {sv.top_owners.map((o) => (
              <div
                key={o.name}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  fontSize: 11.5,
                  color: 'var(--ink-soft)',
                }}
              >
                <span>{o.name}</span>
                <span style={{ color: 'var(--ink)', fontVariantNumeric: 'tabular-nums' }}>{o.count}</span>
              </div>
            ))}
          </div>
        )}
        <div style={{ ...eyebrow, marginTop: 10 }}>Conversion</div>
        <div style={{ fontSize: 11.5, color: 'var(--ink-soft)' }}>
          {sv.conversion.converted}/{sv.conversion.total} converted ({sv.conversion.rate.toFixed(1)}%)
          {sv.conversion.avg_days != null && (
            <span style={{ marginLeft: 6, color: 'var(--ink-mute)' }}>
              · avg {sv.conversion.avg_days}d
            </span>
          )}
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Sortable table-header cell
// ---------------------------------------------------------------------------

interface SortThProps {
  field: SortField
  label: string
  align?: 'left' | 'right'
  sortField: SortField
  sortDir: 'asc' | 'desc'
  onSort: (f: SortField) => void
}

function SortTh({ field, label, align = 'right', sortField, sortDir, onSort }: SortThProps): JSX.Element {
  const isActive = sortField === field
  const cls = ['syn-table-sortable']
  if (align === 'right') cls.push('syn-th-num')
  if (isActive) cls.push('on')
  return (
    <th className={cls.join(' ')} onClick={() => onSort(field)}>
      {label}
      {isActive ? (sortDir === 'asc' ? ' ↑' : ' ↓') : ''}
    </th>
  )
}

// ---------------------------------------------------------------------------
// MultiLineChart — top-N daily line comparison (inline SVG)
// ---------------------------------------------------------------------------

interface MultiLineSeries {
  label: string
  points: number[]
}

const MULTILINE_PALETTE = ['#00c3b4', '#a855f7', '#10b981', '#f59e0b', '#ef4444']

interface MultiLineChartProps {
  series: MultiLineSeries[]
  xLabels: string[]
}

function MultiLineChart({ series, xLabels }: MultiLineChartProps): JSX.Element {
  const W = 1080
  const H = 240
  const padL = 48
  const padR = 16
  const padT = 12
  const padB = 28
  const innerW = W - padL - padR
  const innerH = H - padT - padB

  const n = xLabels.length
  if (n === 0 || series.length === 0) {
    return <div className="syn-empty">No trend data</div>
  }
  const allValues = series.flatMap((s) => s.points)
  const max = Math.max(1, ...allValues)
  const yMax = max * 1.15

  const xAt = (i: number): number => {
    if (n <= 1) return padL + innerW / 2
    return padL + (i / (n - 1)) * innerW
  }
  const yAt = (v: number): number => padT + (1 - v / yMax) * innerH

  const yTicks = [0, 0.25, 0.5, 0.75, 1] as const
  const xTickIdxs: number[] = Array.from(
    new Set(
      [0, Math.floor(n / 4), Math.floor(n / 2), Math.floor((3 * n) / 4), n - 1].filter(
        (i) => i >= 0 && i < n,
      ),
    ),
  )

  return (
    <div className="syn-chart syn-chart-tall" style={{ height: H }}>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" style={{ width: '100%', height: '100%' }}>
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
              {xLabels[i].slice(5)}
            </text>
          ))}
        </g>
        {series.map((s, idx) => {
          const color = MULTILINE_PALETTE[idx % MULTILINE_PALETTE.length]
          const linePath = s.points
            .map((v, i) => `${i === 0 ? 'M' : 'L'} ${xAt(i).toFixed(1)} ${yAt(v).toFixed(1)}`)
            .join(' ')
          return <path key={s.label} d={linePath} className="syn-chart-line" stroke={color} />
        })}
      </svg>
      <div className="syn-chart-legend">
        {series.map((s, idx) => {
          const color = MULTILINE_PALETTE[idx % MULTILINE_PALETTE.length]
          const trimmed = s.label.length > 30 ? `${s.label.slice(0, 30)}…` : s.label
          return (
            <span key={s.label} className="syn-legend-item" title={s.label}>
              <span className="syn-legend-swatch" style={{ background: color }} />
              {trimmed}
            </span>
          )
        })}
      </div>
    </div>
  )
}
