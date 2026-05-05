import {
  ResponsiveContainer,
  LineChart,
  Line,
  BarChart,
  Bar,
  AreaChart,
  Area,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  Legend,
} from 'recharts'
import type { ChartBlock, DataPointer } from '../../../types/analystBlocks'
import { PinButton } from '../PinButton'
import { SectionHeader } from './SectionHeader'
import { useDrill } from '../DrillContext'

// Recharts wants rows of `{x, seriesA, seriesB, ...}`. Merge on `x`.
function mergeSeriesByX(block: ChartBlock): Array<Record<string, unknown>> {
  const byX = new Map<string | number, Record<string, unknown>>()
  for (const series of block.series) {
    for (const point of series.data) {
      const key = point.x
      const existing = byX.get(key) ?? { x: key }
      existing[series.name] = point.y
      byX.set(key, existing)
    }
  }
  return Array.from(byX.values()).sort((a, b) => {
    const ax = a.x as string | number
    const bx = b.x as string | number
    return ax < bx ? -1 : ax > bx ? 1 : 0
  })
}

/**
 * Canonical Clarion chart palette. Order encodes semantic priority:
 *   teal   = system / neutral aggregate
 *   blue   = Google Ads
 *   purple = Meta Ads
 *   amber  = warning / caution
 *   green  = healthy / positive
 *   red    = critical / negative
 * Pink/rose is forbidden in charts (reserved for brand mark + AI dot).
 */
const SERIES_COLORS = ['#00c3b4', '#3b82f6', '#a855f7', '#f59e0b', '#10b981', '#d61f1f']

/**
 * Map a series by name to a semantically-correct color when the name is
 * an obvious platform reference. Fall back to positional palette.
 */
function pickSeriesColor(seriesName: string, fallback: string): string {
  const n = seriesName.toLowerCase()
  if (n.includes('google') || n === 'g') return '#3b82f6'
  if (n.includes('meta') || n.includes('facebook') || n === 'm') return '#a855f7'
  if (n.includes('salesforce') || n.includes('sf')) return '#a855f7'
  return fallback
}

export function ChartBlockView({
  block,
  projectId,
  projectName,
  sourceMessageId,
  sourceConversationId,
  onViewPinned,
}: {
  block: ChartBlock
  projectId: number | null
  projectName?: string | null
  sourceMessageId?: number
  sourceConversationId?: number
  onViewPinned?: () => void
}) {
  const merged = mergeSeriesByX(block)
  const seriesNames = block.series.map((s) => s.name)
  const eyebrow =
    block.chart_type === 'bar' ? 'BREAKDOWN' : 'TREND'
  const drill = useDrill()

  // Recharts dispatches per-point clicks via the parent chart's onClick.
  // The event carries `activeLabel` (x value) and `activePayload` (an
  // array of { name, value } entries — one per series at that x). We
  // build a DataPointer for the first series with a defined value at
  // that x and fire 'submit' mode so the analyst auto-drills.
  type RechartsClickEvent = {
    activeLabel?: string | number
    activePayload?: Array<{ name?: string; value?: number | string }>
  }
  const handleChartClick = (e: RechartsClickEvent | null | undefined) => {
    if (!e || !e.activePayload || e.activePayload.length === 0) return
    const point = e.activePayload.find(
      (p) => p && p.value !== undefined && p.value !== null
    )
    if (!point) return
    const xLabel = e.activeLabel !== undefined ? String(e.activeLabel) : ''
    const seriesName = point.name ?? 'value'
    const display =
      typeof point.value === 'number'
        ? Number.isInteger(point.value)
          ? point.value.toLocaleString()
          : point.value.toFixed(2)
        : String(point.value)
    const pointer: DataPointer = {
      block_id: block.block_id,
      message_id: sourceMessageId,
      value: display,
      label: xLabel
        ? `${seriesName} · ${xLabel}`
        : seriesName,
      format: 'number',
      entity_name: seriesName,
      source_block_kind: 'chart',
    }
    drill(pointer, 'submit')
  }

  const renderChart = () => {
    const common = {
      data: merged,
      margin: { top: 4, right: 8, left: 8, bottom: 4 },
      onClick: handleChartClick,
    }
    const xAxis = (
      <XAxis
        dataKey="x"
        tick={{ fill: 'rgba(240,246,255,0.42)', fontSize: 10, fontFamily: "'JetBrains Mono', monospace" }}
        axisLine={{ stroke: 'rgba(255,255,255,0.08)' }}
        tickLine={false}
      />
    )
    const yAxis = (
      <YAxis
        tick={{ fill: 'rgba(240,246,255,0.42)', fontSize: 10, fontFamily: "'JetBrains Mono', monospace" }}
        axisLine={{ stroke: 'rgba(255,255,255,0.08)' }}
        tickLine={false}
        width={48}
      />
    )
    const grid = <CartesianGrid stroke="rgba(255,255,255,0.04)" vertical={false} />
    const tooltip = (
      <Tooltip
        contentStyle={{
          background: '#16263d',
          border: '1px solid rgba(255,255,255,0.08)',
          borderRadius: 8,
          fontSize: 12,
          fontFamily: "'Inter', sans-serif",
          color: '#ffffff',
        }}
        labelStyle={{
          color: 'rgba(240,246,255,0.42)',
          fontFamily: "'JetBrains Mono', monospace",
          fontSize: 10,
          letterSpacing: '0.08em',
          textTransform: 'uppercase',
        }}
      />
    )
    const legend =
      seriesNames.length > 1 ? (
        <Legend
          wrapperStyle={{
            fontSize: 11,
            fontFamily: "'Inter', sans-serif",
            color: 'rgba(240,246,255,0.72)',
          }}
        />
      ) : null

    if (block.chart_type === 'bar') {
      return (
        <BarChart {...common}>
          {grid}
          {xAxis}
          {yAxis}
          {tooltip}
          {legend}
          {seriesNames.map((name, i) => {
            const color = pickSeriesColor(
              name,
              block.series[i]?.color ?? SERIES_COLORS[i % SERIES_COLORS.length]
            )
            return <Bar key={name} dataKey={name} fill={color} radius={[3, 3, 0, 0]} />
          })}
        </BarChart>
      )
    }
    if (block.chart_type === 'area') {
      return (
        <AreaChart {...common}>
          {grid}
          {xAxis}
          {yAxis}
          {tooltip}
          {legend}
          {seriesNames.map((name, i) => {
            const color = pickSeriesColor(
              name,
              block.series[i]?.color ?? SERIES_COLORS[i % SERIES_COLORS.length]
            )
            return (
              <Area
                key={name}
                type="monotone"
                dataKey={name}
                stroke={color}
                fill={color}
                fillOpacity={0.18}
                strokeWidth={1.6}
              />
            )
          })}
        </AreaChart>
      )
    }
    return (
      <LineChart {...common}>
        {grid}
        {xAxis}
        {yAxis}
        {tooltip}
        {legend}
        {seriesNames.map((name, i) => {
          const color = pickSeriesColor(
            name,
            block.series[i]?.color ?? SERIES_COLORS[i % SERIES_COLORS.length]
          )
          return (
            <Line
              key={name}
              type="monotone"
              dataKey={name}
              stroke={color}
              strokeWidth={1.8}
              dot={false}
            />
          )
        })}
      </LineChart>
    )
  }

  return (
    <div className="cla-block" data-block-id={block.block_id}>
      <SectionHeader
        eyebrow={eyebrow}
        title={block.title}
        subtitle={block.subtitle}
        rightSlot={
          <PinButton
            block={block}
            projectId={projectId}
            projectName={projectName}
            sourceMessageId={sourceMessageId}
            sourceConversationId={sourceConversationId}
            onViewPinned={onViewPinned}
          />
        }
      />
      <div className="cla-block-body">
        <div className="cla-chart-wrap">
          <ResponsiveContainer width="100%" height="100%">
            {renderChart()}
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  )
}
