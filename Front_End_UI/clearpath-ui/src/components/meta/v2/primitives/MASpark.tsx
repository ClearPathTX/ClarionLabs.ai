import { useId } from 'react'

interface MASparkProps {
  data: number[]
  /** SVG stroke/fill color. Defaults to the Clarion teal via
   *  `var(--accent)` so sparklines flip with the theme. Callers
   *  can pass a different token (e.g. `var(--ok)`) or hex. */
  color?: string
  height?: number
  width?: number
  fill?: boolean
  dashed?: boolean
}

export const MASpark = ({
  data,
  color = 'var(--accent)',
  height = 22,
  width = 80,
  fill = true,
  dashed = false,
}: MASparkProps) => {
  const id = useId()
  if (!data || data.length === 0) return null
  const max = Math.max(...data)
  const min = Math.min(...data)
  const W = width
  const H = height
  const pad = 2
  const denom = Math.max(max - min, 0.0001)
  const xs = (i: number) =>
    pad + (i * (W - pad * 2)) / Math.max(data.length - 1, 1)
  const ys = (v: number) => H - pad - ((v - min) * (H - pad * 2)) / denom
  const d = data
    .map((v, i) => `${i === 0 ? 'M' : 'L'}${xs(i).toFixed(1)},${ys(v).toFixed(1)}`)
    .join(' ')
  const area = `${d} L${xs(data.length - 1)},${H - pad} L${pad},${H - pad} Z`
  const gid = `mas-${id.replace(/[^a-z0-9]/gi, '')}`
  // Use currentColor for the actual paint so consumers can drive the
  // tone via CSS (e.g. setting color: var(--ok) on a wrapping element).
  // We pass the resolved `color` through as inline style on a <g> so
  // the gradient stops below can reference currentColor cleanly.
  return (
    <svg
      width={W}
      height={H}
      className="ma-spark"
      viewBox={`0 0 ${W} ${H}`}
      style={{ color }}
    >
      {fill && (
        <defs>
          <linearGradient id={gid} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor="currentColor" stopOpacity="0.35" />
            <stop offset="100%" stopColor="currentColor" stopOpacity="0" />
          </linearGradient>
        </defs>
      )}
      {fill && <path d={area} fill={`url(#${gid})`} />}
      <path
        d={d}
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeDasharray={dashed ? '3 2' : undefined}
        strokeLinejoin="round"
        strokeLinecap="round"
      />
    </svg>
  )
}
