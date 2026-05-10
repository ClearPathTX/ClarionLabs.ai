/**
 * Teal area sparkline with hairline gridlines and highlight dots.
 * Pure SVG — no chart-library dependency.
 */

interface SparklineProps {
  data: number[]
}

export const Sparkline = ({ data }: SparklineProps) => {
  if (!data.length) return null
  const w = 720
  const h = 200
  const pad = 16
  const max = Math.max(...data) * 1.1
  const dx = (w - pad * 2) / (data.length - 1)
  const pts = data.map((v, i) => [pad + i * dx, h - pad - (v / max) * (h - pad * 2)] as const)
  const path = pts.map((p, i) => (i ? 'L' : 'M') + p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join(' ')
  const area = path + ` L ${pts[pts.length - 1][0]} ${h - pad} L ${pad} ${h - pad} Z`

  return (
    <svg className="ben-spark" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none">
      <defs>
        <linearGradient id="ben-spark-grad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="var(--accent)" stopOpacity="0.32" />
          <stop offset="100%" stopColor="var(--accent)" stopOpacity="0" />
        </linearGradient>
      </defs>
      {[0.25, 0.5, 0.75].map((f, i) => (
        <line
          key={i}
          x1={pad}
          x2={w - pad}
          y1={h - pad - f * (h - pad * 2)}
          y2={h - pad - f * (h - pad * 2)}
          stroke="var(--hairline)"
          strokeDasharray="3 4"
        />
      ))}
      <path d={area} fill="url(#ben-spark-grad)" />
      <path d={path} stroke="var(--accent)" strokeWidth="2" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      {pts.map(
        ([x, y], i) =>
          i % Math.ceil(data.length / 7) === 0 && (
            <circle key={i} cx={x} cy={y} r="3" fill="var(--canvas)" stroke="var(--accent)" strokeWidth="2" />
          ),
      )}
    </svg>
  )
}
