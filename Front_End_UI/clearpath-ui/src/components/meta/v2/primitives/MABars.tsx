interface MABarsProps {
  data: number[]
  /** Bar fill color. Defaults to the Clarion teal via `var(--accent)`
   *  so the chart flips with the theme. */
  color?: string
  width?: number
  height?: number
}

export const MABars = ({
  data,
  color = 'var(--accent)',
  width = 80,
  height = 22,
}: MABarsProps) => {
  if (!data || data.length === 0) return null
  const max = Math.max(...data, 0.0001)
  const bw = (width - (data.length - 1) * 2) / data.length
  // Drive paint through currentColor so consumers can override via CSS.
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} style={{ color }}>
      {data.map((v, i) => {
        const h = (v / max) * (height - 2)
        return (
          <rect
            key={i}
            x={i * (bw + 2)}
            y={height - h}
            width={bw}
            height={h}
            fill="currentColor"
            opacity={0.4 + 0.6 * (v / max)}
            rx="1"
          />
        )
      })}
    </svg>
  )
}
