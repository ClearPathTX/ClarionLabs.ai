import { useId } from 'react'

interface MASparkProps {
  data: number[]
  color?: string
  height?: number
  width?: number
  fill?: boolean
  dashed?: boolean
}

export const MASpark = ({
  data,
  color = '#00e6e6',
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
  return (
    <svg width={W} height={H} className="ma-spark" viewBox={`0 0 ${W} ${H}`}>
      {fill && (
        <defs>
          <linearGradient id={gid} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity="0.35" />
            <stop offset="100%" stopColor={color} stopOpacity="0" />
          </linearGradient>
        </defs>
      )}
      {fill && <path d={area} fill={`url(#${gid})`} />}
      <path
        d={d}
        fill="none"
        stroke={color}
        strokeWidth="1.5"
        strokeDasharray={dashed ? '3 2' : undefined}
        strokeLinejoin="round"
        strokeLinecap="round"
      />
    </svg>
  )
}
