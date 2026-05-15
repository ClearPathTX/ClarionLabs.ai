import {
  ResponsiveContainer,
  LineChart,
  Line,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  Legend,
} from 'recharts'
import { ArrowUp, ArrowDown, Minus } from 'lucide-react'
import type {
  TrendSummaryBlock,
  ChartSeries,
  TrendDirection,
  ValueFormat,
} from '../../../types/analystBlocks'
import { PinButton } from '../PinButton'
import { DrillableValue } from './DrillableValue'

const NUMERIC_PREFIX = /^[+\-−]?\$?\d/
const NUMERIC_ANY = /\d/

function detectFormat(s: string): ValueFormat {
  const t = s.trim()
  if (t.startsWith('$') || t.startsWith('-$') || t.startsWith('+$')) return 'currency'
  if (t.endsWith('%')) return 'percent'
  return 'number'
}

const SERIES_COLORS = ['#00c3b4', '#3b82f6', '#a855f7', '#f59e0b', '#10b981', '#d61f1f']

/** Same merge-on-x logic as ChartBlockView so multiple series share a row. */
function mergeSeriesByX(series: ChartSeries[]): Array<Record<string, unknown>> {
  const byX = new Map<string | number, Record<string, unknown>>()
  for (const s of series) {
    for (const point of s.data) {
      const key = point.x
      const existing = byX.get(key) ?? { x: key }
      existing[s.name] = point.y
      byX.set(key, existing)
    }
  }
  return Array.from(byX.values()).sort((a, b) => {
    const ax = a.x as string | number
    const bx = b.x as string | number
    return ax < bx ? -1 : ax > bx ? 1 : 0
  })
}

function pickSeriesColor(seriesName: string, fallback: string): string {
  const n = seriesName.toLowerCase()
  if (n.includes('google') || n === 'g') return '#3b82f6'
  if (n.includes('meta') || n.includes('facebook') || n === 'm') return '#a855f7'
  if (n.includes('salesforce') || n.includes('sf')) return '#a855f7'
  return fallback
}

function directionLabel(d: TrendDirection): string {
  switch (d) {
    case 'up':
      return 'TRENDING UP'
    case 'down':
      return 'TRENDING DOWN'
    case 'flat':
      return 'FLAT'
    case 'mixed':
      return 'MIXED'
  }
}

/**
 * Trend hero — used when the classifier flags the user query as a
 * `trend` intent. Renders the luminous-slab hero chrome with a compact
 * inline chart on the right and an inflection-point callout list. If
 * `series` is empty (the backend can default to `[]` when the model
 * doesn't supply chart data), the chart is skipped and we fall back to
 * the magnitude + direction + callout list alone.
 */
export function TrendSummaryBlockView({
  block,
  projectId,
  sourceMessageId,
  sourceConversationId,
}: {
  block: TrendSummaryBlock
  projectId: number | null
  sourceMessageId?: number
  sourceConversationId?: number
}) {
  const merged = mergeSeriesByX(block.series)
  const seriesNames = block.series.map((s) => s.name)
  const hasChart = block.series.length > 0 && merged.length > 0

  return (
    <div
      className="cla-headline cla-trend-summary"
      data-block-id={block.block_id}
      data-direction={block.direction}
    >
      <div className="cla-headline-head">
        <div style={{ flex: 1, minWidth: 0 }}>
          <span className="cla-headline-eyebrow">
            {directionLabel(block.direction)}
            {(block.metric || block.date_range || block.magnitude) ? (
              <span className="cla-headline-eyebrow-meta">
                {block.metric ? <span>{block.metric}</span> : null}
                {block.metric && block.magnitude ? <span> · </span> : null}
                {block.magnitude ? (
                  NUMERIC_PREFIX.test(block.magnitude.trim()) ? (
                    <DrillableValue
                      payload={{
                        block_id: block.block_id,
                        message_id: sourceMessageId,
                        value: block.magnitude,
                        label: `${block.metric ?? 'trend'} magnitude`,
                        format: detectFormat(block.magnitude),
                        source_block_kind: 'trend_summary',
                      }}
                    >
                      {block.magnitude}
                    </DrillableValue>
                  ) : (
                    <span>{block.magnitude}</span>
                  )
                ) : null}
                {(block.metric || block.magnitude) && block.date_range ? (
                  <span> · </span>
                ) : null}
                {block.date_range ? <span>{block.date_range}</span> : null}
              </span>
            ) : null}
          </span>
        </div>
        <PinButton
          block={block}
          projectId={projectId}
          sourceMessageId={sourceMessageId}
          sourceConversationId={sourceConversationId}
        />
      </div>
      <h2 className="cla-headline-title">
        <span className="hl">{block.title || directionLabel(block.direction)}</span>
        {block.subtitle ? <span> — {block.subtitle}</span> : null}
      </h2>
      {hasChart ? (
        <div className="cla-trend-summary-chart">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={merged} margin={{ top: 4, right: 8, left: 8, bottom: 4 }}>
              <CartesianGrid stroke="rgba(255,255,255,0.04)" vertical={false} />
              <XAxis
                dataKey="x"
                tick={{
                  fill: 'rgba(240,246,255,0.42)',
                  fontSize: 10,
                  fontFamily: "'JetBrains Mono', monospace",
                }}
                axisLine={{ stroke: 'rgba(255,255,255,0.08)' }}
                tickLine={false}
              />
              <YAxis
                tick={{
                  fill: 'rgba(240,246,255,0.42)',
                  fontSize: 10,
                  fontFamily: "'JetBrains Mono', monospace",
                }}
                axisLine={{ stroke: 'rgba(255,255,255,0.08)' }}
                tickLine={false}
                width={48}
              />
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
              {seriesNames.length > 1 ? (
                <Legend
                  wrapperStyle={{
                    fontSize: 11,
                    fontFamily: "'Inter', sans-serif",
                    color: 'rgba(240,246,255,0.72)',
                  }}
                />
              ) : null}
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
          </ResponsiveContainer>
        </div>
      ) : null}
      {block.inflection_points.length > 0 ? (
        <ul className="cla-trend-summary-callouts">
          {block.inflection_points.map((p, i) => {
            const labelText = p.label
            const labelHasNumeric = NUMERIC_ANY.test(labelText)
            const metricLabel = block.metric ?? 'trend'
            return (
              <li key={i}>
                <span className="cla-trend-callout-x">{String(p.x)}</span>
                <span
                  className={
                    'cla-trend-callout-arrow ' +
                    (p.direction === 'up'
                      ? 'cla-delta-up'
                      : p.direction === 'down'
                        ? 'cla-delta-down'
                        : 'cla-delta-flat')
                  }
                >
                  {p.direction === 'up' ? (
                    <ArrowUp size={11} />
                  ) : p.direction === 'down' ? (
                    <ArrowDown size={11} />
                  ) : (
                    <Minus size={11} />
                  )}
                </span>
                {labelHasNumeric ? (
                  <DrillableValue
                    className="cla-trend-callout-label"
                    payload={{
                      block_id: block.block_id,
                      message_id: sourceMessageId,
                      value: labelText,
                      label: `${metricLabel} inflection · ${labelText}`,
                      format: detectFormat(labelText),
                      source_block_kind: 'trend_summary',
                    }}
                  >
                    {labelText}
                  </DrillableValue>
                ) : (
                  <span className="cla-trend-callout-label">{labelText}</span>
                )}
              </li>
            )
          })}
        </ul>
      ) : null}
    </div>
  )
}
