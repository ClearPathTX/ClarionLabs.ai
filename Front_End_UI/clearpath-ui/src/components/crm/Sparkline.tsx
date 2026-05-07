/**
 * Sparkline — tiny inline chart for KPI cards and dashboard widgets.
 * Pure SVG, no Recharts dependency. Lightweight and fast.
 *
 * Color defaults flip with the active theme via `useChartColors()`.
 * Pass an explicit `color` (hex string) to override.
 */
import React from 'react'
import { useChartColors } from '../../lib/chartColors'

interface SparklineProps {
  data: number[]
  width?: number
  height?: number
  color?: string
  fillOpacity?: number
  strokeWidth?: number
  className?: string
}

export const Sparkline: React.FC<SparklineProps> = ({
  data,
  width = 120,
  height = 32,
  color,
  fillOpacity = 0.15,
  strokeWidth = 1.5,
  className = '',
}) => {
  const palette = useChartColors()
  const c = color ?? palette.accent

  if (!data.length || data.length < 2) return null

  const min = Math.min(...data)
  const max = Math.max(...data)
  const range = max - min || 1

  const padding = 2
  const chartW = width - padding * 2
  const chartH = height - padding * 2

  const points = data.map((val, i) => ({
    x: padding + (i / (data.length - 1)) * chartW,
    y: padding + chartH - ((val - min) / range) * chartH,
  }))

  const linePath = points.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x} ${p.y}`).join(' ')

  // Fill area path (close to bottom)
  const fillPath = `${linePath} L ${points[points.length - 1].x} ${height - padding} L ${points[0].x} ${height - padding} Z`

  // Gradient ID must be unique-but-deterministic per color so multiple
  // sparklines on the same page don't collide. Strip non-hex chars.
  const gradId = `spark-fill-${c.replace(/[^a-zA-Z0-9]/g, '')}`

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      className={className}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={c} stopOpacity={fillOpacity} />
          <stop offset="100%" stopColor={c} stopOpacity={0} />
        </linearGradient>
      </defs>
      <path
        d={fillPath}
        fill={`url(#${gradId})`}
      />
      <path
        d={linePath}
        fill="none"
        stroke={c}
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      {/* End dot */}
      <circle
        cx={points[points.length - 1].x}
        cy={points[points.length - 1].y}
        r={2}
        fill={c}
      />
    </svg>
  )
}

/**
 * MiniBar — tiny bar chart for compact visualizations.
 */
export const MiniBar: React.FC<{
  data: number[]
  width?: number
  height?: number
  color?: string
  gap?: number
  className?: string
}> = ({ data, width = 80, height = 24, color, gap = 1, className = '' }) => {
  const palette = useChartColors()
  const c = color ?? palette.accent

  if (!data.length) return null
  const max = Math.max(...data) || 1
  const barW = (width - (data.length - 1) * gap) / data.length

  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} className={className} aria-hidden="true">
      {data.map((val, i) => {
        const barH = (val / max) * height
        return (
          <rect
            key={i}
            x={i * (barW + gap)}
            y={height - barH}
            width={barW}
            height={barH}
            rx={1}
            fill={c}
            opacity={0.3 + (0.7 * val) / max}
          />
        )
      })}
    </svg>
  )
}

/**
 * TrendBadge — shows a percentage change with up/down arrow.
 */
export const TrendBadge: React.FC<{
  value: number
  suffix?: string
  positiveIsGood?: boolean
}> = ({ value, suffix = '%', positiveIsGood = true }) => {
  const isPositive = value > 0
  const isGood = positiveIsGood ? isPositive : !isPositive
  const colorCls = value === 0 ? 'text-(--ink-soft)' : isGood ? 'text-(--ok)' : 'text-(--crit)'
  const arrow = value > 0 ? '↑' : value < 0 ? '↓' : ''

  return (
    <span className={`inline-flex items-center gap-0.5 text-[10px] font-semibold ${colorCls}`}>
      {arrow} {Math.abs(value).toFixed(1)}{suffix}
    </span>
  )
}
