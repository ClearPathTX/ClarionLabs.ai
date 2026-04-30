// Shared "Actualized Admits" sub-view used by both SF Leads and SF Opps.
// `type` prop selects between the lead / opp data fetchers and tunes the
// columns rendered on the individual-admits table (state vs amount).
import { useEffect, useState, type JSX } from 'react'
import { Slab, KpiGrid, DataTable, type DataTableColumn, type KpiItem } from '../../shared'
import {
  synthReportApi,
  type LeadAdmitsResponse,
  type OppAdmitsResponse,
  type AdmitEntry,
} from '../../../../services/synthReportApi'
import { formatCurrency, formatNumber } from '../../../../lib/utils'

export interface ActualizedAdmitsViewProps {
  type: 'leads' | 'opps'
  startDate: string
  endDate: string
}

type AdmitsResponse = LeadAdmitsResponse | OppAdmitsResponse

function isOppData(d: AdmitsResponse): d is OppAdmitsResponse {
  return (d as OppAdmitsResponse).total_amount !== undefined
}

export function ActualizedAdmitsView({
  type,
  startDate,
  endDate,
}: ActualizedAdmitsViewProps): JSX.Element {
  const [data, setData] = useState<AdmitsResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setLoading(true)
    setError(null)
    const fetcher =
      type === 'leads'
        ? synthReportApi.getSFLeadsAdmits({ startDate, endDate })
        : synthReportApi.getSFOppsAdmits({ startDate, endDate })
    fetcher
      .then((d) => setData(d))
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false))
  }, [type, startDate, endDate])

  if (loading) {
    return <div className="syn-loading">Loading admits data…</div>
  }
  if (error) {
    return <div className="syn-error">{error}</div>
  }
  if (!data) return <div className="syn-loading">…</div>

  const oppData = isOppData(data) ? data : null

  const kpis: KpiItem[] = [
    {
      label: 'Total Admits',
      value: formatNumber(data.total_admits),
      tone: 'good',
    },
    {
      label: 'Avg Days to Admit',
      value: data.avg_days_to_admit != null ? `${data.avg_days_to_admit}d` : '—',
    },
    ...(oppData
      ? [{ label: 'Total Amount', value: formatCurrency(oppData.total_amount) } as KpiItem]
      : []),
    {
      label: 'Sources',
      value: String(data.by_source.length),
    },
  ]

  // Individual admits columns (depends on type)
  const admitsColumns: DataTableColumn<AdmitEntry>[] = [
    {
      key: 'name',
      label: 'Name',
      align: 'left',
      primary: true,
      render: (a) => a.name || '—',
    },
    {
      key: 'source',
      label: 'Source',
      align: 'left',
      render: (a) => a.source_group_label,
    },
    {
      key: 'owner',
      label: 'Owner',
      align: 'left',
      render: (a) => a.owner_name,
    },
    {
      key: 'admit_date',
      label: 'Admit Date',
      align: 'right',
      render: (a) => a.admit_date || '—',
    },
    {
      key: 'created_date',
      label: 'Created',
      align: 'right',
      defaultTone: 'mute',
      render: (a) => a.created_date || '—',
    },
    {
      key: 'days',
      label: 'Days',
      align: 'right',
      render: (a) => (a.days_to_admit != null ? `${a.days_to_admit}d` : '—'),
      toneFor: (a) => {
        if (a.days_to_admit == null) return 'mute'
        if (a.days_to_admit <= 7) return 'good'
        if (a.days_to_admit <= 30) return 'warn'
        return 'bad'
      },
    },
    ...(type === 'leads'
      ? ([
          {
            key: 'state',
            label: 'State',
            align: 'left',
            defaultTone: 'mute',
            render: (a: AdmitEntry) => a.state || '—',
          },
        ] as DataTableColumn<AdmitEntry>[])
      : ([
          {
            key: 'amount',
            label: 'Amount',
            align: 'right',
            render: (a: AdmitEntry) => (a.amount ? formatCurrency(a.amount) : '—'),
          },
        ] as DataTableColumn<AdmitEntry>[])),
  ]

  // Lightweight inline trend SVG for "Admits by Date" — single-series count chart.
  const trend = data.daily_trend
  const trendSvg = renderCountTrend(trend)

  const totalAdmits = data.total_admits

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <Slab eyebrow={type === 'leads' ? 'SF LEADS' : 'SF OPPS'} title="ACTUALIZED ADMITS" meta="headline metrics">
        <KpiGrid items={kpis} cols={6} />
      </Slab>

      {trend.length > 0 && (
        <Slab eyebrow="DAILY TREND" title="ADMITS BY DATE" meta={`${trend.length} days`}>
          {trendSvg}
        </Slab>
      )}

      <div style={gridTwoCol}>
        {data.by_source.length > 0 && (
          <Slab eyebrow="ADMITS" title="BY SOURCE" meta={`${data.by_source.length} sources`}>
            <BarList
              rows={data.by_source.map((r) => ({
                key: r.group_name,
                label: r.group_label,
                value: r.count,
              }))}
              total={totalAdmits}
              barColor="#10b981"
            />
          </Slab>
        )}

        {data.by_owner.length > 0 && (
          <Slab eyebrow="ADMITS" title="BY OWNER" meta={`top ${Math.min(data.by_owner.length, 10)}`}>
            <BarList
              rows={data.by_owner.slice(0, 10).map((r) => ({
                key: r.owner_name,
                label: r.owner_name,
                value: r.count,
              }))}
              total={totalAdmits}
              barColor="#00c3b4"
            />
          </Slab>
        )}
      </div>

      {data.admits.length > 0 && (
        <Slab
          eyebrow="ADMITS LIST"
          title="INDIVIDUAL ADMITS"
          meta={`${formatNumber(data.admits.length)} records`}
        >
          <DataTable
            columns={admitsColumns}
            rows={data.admits}
            rowKey={(a) => `${a.id}-${a.admit_date}`}
            emptyMessage="No admits in this period"
          />
        </Slab>
      )}

      {totalAdmits === 0 && (
        <Slab>
          <div className="syn-empty">
            <div className="syn-empty-title">No admits</div>
            <div className="syn-empty-body">
              No admits found in this date range. Try widening the range or pick a different period.
            </div>
          </div>
        </Slab>
      )}
    </div>
  )
}

const gridTwoCol: React.CSSProperties = {
  display: 'grid',
  gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))',
  gap: 16,
}

// ---------------------------------------------------------------------------
// Tiny inline single-series count area chart — avoids needing DualLineChart's
// dual-axis scaffolding for a one-series count over time visualization.
// ---------------------------------------------------------------------------

function renderCountTrend(trend: { date: string; count: number }[]): JSX.Element {
  if (trend.length === 0) {
    return <div className="syn-empty">No trend data</div>
  }
  const W = 1080
  const H = 220
  const padL = 48
  const padR = 16
  const padT = 12
  const padB = 28
  const innerW = W - padL - padR
  const innerH = H - padT - padB
  const n = trend.length
  const max = Math.max(...trend.map((t) => t.count), 1)
  const yMax = max * 1.15

  const xAt = (i: number): number => {
    if (n <= 1) return padL + innerW / 2
    return padL + (i / (n - 1)) * innerW
  }
  const yAt = (v: number): number => padT + (1 - v / yMax) * innerH

  const linePath = trend
    .map((d, i) => `${i === 0 ? 'M' : 'L'} ${xAt(i).toFixed(1)} ${yAt(d.count).toFixed(1)}`)
    .join(' ')
  const areaPath =
    n > 0
      ? `${linePath} L ${xAt(n - 1).toFixed(1)} ${(padT + innerH).toFixed(1)} L ${padL.toFixed(1)} ${(padT + innerH).toFixed(1)} Z`
      : ''

  const yTicks = [0, 0.25, 0.5, 0.75, 1] as const
  const xTickIdxs: number[] =
    n > 0
      ? Array.from(
          new Set(
            [0, Math.floor(n / 4), Math.floor(n / 2), Math.floor((3 * n) / 4), n - 1].filter(
              (i) => i >= 0 && i < n,
            ),
          ),
        )
      : []
  const color = '#10b981'

  return (
    <div className="syn-chart" style={{ height: H }}>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" style={{ width: '100%', height: '100%' }}>
        <defs>
          <linearGradient id="syn-admits-grad" x1="0" y1="0" x2="0" y2="1">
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
              {trend[i].date.slice(5)}
            </text>
          ))}
        </g>

        {areaPath && <path d={areaPath} fill="url(#syn-admits-grad)" />}
        {linePath && <path d={linePath} className="syn-chart-line" stroke={color} />}
      </svg>
    </div>
  )
}

// ---------------------------------------------------------------------------
// BarList — small horizontal bar list used in side-by-side "by source/owner"
// ---------------------------------------------------------------------------

interface BarListRow {
  key: string
  label: string
  value: number
}

interface BarListProps {
  rows: BarListRow[]
  total: number
  barColor: string
}

function BarList({ rows, total, barColor }: BarListProps): JSX.Element {
  return (
    <div className="syn-bar-list">
      {rows.map((r) => {
        const pct = total > 0 ? (r.value / total) * 100 : 0
        return (
          <div key={r.key} className="syn-bar-row">
            <span
              className="syn-bar-label"
              style={{
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
              }}
              title={r.label}
            >
              {r.label}
            </span>
            <div className="syn-bar-track">
              <div
                className="syn-bar-fill"
                style={{
                  width: `${Math.max(pct, 1)}%`,
                  backgroundColor: `${barColor}33`,
                  borderLeft: `3px solid ${barColor}`,
                }}
              >
                {formatNumber(r.value)}
              </div>
            </div>
            <span className="syn-bar-meta">{pct.toFixed(1)}%</span>
          </div>
        )
      })}
    </div>
  )
}
