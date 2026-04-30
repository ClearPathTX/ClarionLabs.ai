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
import type { ChartBlock } from '../../../types/analystBlocks'
import { PinButton } from '../PinButton'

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

const SERIES_COLORS = ['#00e6e6', '#0080ff', '#6B9D3E', '#f59e0b', '#a855f7']

export function ChartBlockView({
  block,
  projectId,
  sourceMessageId,
  sourceConversationId,
}: {
  block: ChartBlock
  projectId: number | null
  sourceMessageId?: number
  sourceConversationId?: number
}) {
  const merged = mergeSeriesByX(block)
  const seriesNames = block.series.map((s) => s.name)

  const renderChart = () => {
    const common = {
      data: merged,
      margin: { top: 4, right: 8, left: 8, bottom: 4 },
    }
    const xAxis = (
      <XAxis
        dataKey="x"
        tick={{ fill: '#7a8493', fontSize: 10 }}
        axisLine={{ stroke: 'rgba(255,255,255,0.08)' }}
        tickLine={false}
      />
    )
    const yAxis = (
      <YAxis
        tick={{ fill: '#7a8493', fontSize: 10 }}
        axisLine={{ stroke: 'rgba(255,255,255,0.08)' }}
        tickLine={false}
        width={48}
      />
    )
    const grid = <CartesianGrid stroke="rgba(255,255,255,0.04)" vertical={false} />
    const tooltip = (
      <Tooltip
        contentStyle={{
          background: '#0f141b',
          border: '1px solid rgba(0,230,230,0.25)',
          borderRadius: 8,
          fontSize: 12,
        }}
        labelStyle={{ color: '#a7b0bd' }}
      />
    )
    const legend = seriesNames.length > 1 ? <Legend wrapperStyle={{ fontSize: 11 }} /> : null

    if (block.chart_type === 'bar') {
      return (
        <BarChart {...common}>
          {grid}
          {xAxis}
          {yAxis}
          {tooltip}
          {legend}
          {seriesNames.map((name, i) => (
            <Bar
              key={name}
              dataKey={name}
              fill={block.series[i]?.color ?? SERIES_COLORS[i % SERIES_COLORS.length]}
              radius={[3, 3, 0, 0]}
            />
          ))}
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
            const color = block.series[i]?.color ?? SERIES_COLORS[i % SERIES_COLORS.length]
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
        {seriesNames.map((name, i) => (
          <Line
            key={name}
            type="monotone"
            dataKey={name}
            stroke={block.series[i]?.color ?? SERIES_COLORS[i % SERIES_COLORS.length]}
            strokeWidth={1.8}
            dot={false}
          />
        ))}
      </LineChart>
    )
  }

  return (
    <div className="cla-block" data-block-id={block.block_id}>
      <div className="cla-block-head">
        <div>
          <div className="cla-block-title">{block.title}</div>
          {block.subtitle ? <div className="cla-block-sub">{block.subtitle}</div> : null}
        </div>
        <PinButton
          block={block}
          projectId={projectId}
          sourceMessageId={sourceMessageId}
          sourceConversationId={sourceConversationId}
        />
      </div>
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
