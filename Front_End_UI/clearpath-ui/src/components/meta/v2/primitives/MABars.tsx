interface MABarsProps {
  data: number[]
  color?: string
  width?: number
  height?: number
}

export const MABars = ({
  data,
  color = '#0080ff',
  width = 80,
  height = 22,
}: MABarsProps) => {
  if (!data || data.length === 0) return null
  const max = Math.max(...data, 0.0001)
  const bw = (width - (data.length - 1) * 2) / data.length
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
      {data.map((v, i) => {
        const h = (v / max) * (height - 2)
        return (
          <rect
            key={i}
            x={i * (bw + 2)}
            y={height - h}
            width={bw}
            height={h}
            fill={color}
            opacity={0.4 + 0.6 * (v / max)}
            rx="1"
          />
        )
      })}
    </svg>
  )
}
