interface MADonutProps {
  value: number
  max?: number
  size?: number
  /** Foreground arc color. Defaults to the Clarion teal via
   *  `var(--accent)` so the donut flips with the theme. */
  color?: string
  label: string
  sub?: string
}

export const MADonut = ({
  value,
  max = 100,
  size = 72,
  color = 'var(--accent)',
  label,
  sub,
}: MADonutProps) => {
  const r = size / 2 - 6
  const c = 2 * Math.PI * r
  const pct = Math.max(0, Math.min(value / max, 1))
  return (
    <div
      style={{
        position: 'relative',
        width: size,
        height: size,
        display: 'grid',
        placeItems: 'center',
      }}
    >
      <svg width={size} height={size} style={{ transform: 'rotate(-90deg)' }}>
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke="var(--hairline-2)"
          strokeWidth="5"
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke={color}
          strokeWidth="5"
          strokeLinecap="round"
          strokeDasharray={`${c * pct} ${c}`}
          style={{ transition: 'stroke-dasharray .6s ease' }}
        />
      </svg>
      <div style={{ position: 'absolute', textAlign: 'center', lineHeight: 1.1 }}>
        <div
          style={{
            fontSize: 15,
            fontWeight: 700,
            color: 'var(--ink)',
            fontFamily: 'var(--f-mono)',
          }}
        >
          {label}
        </div>
        {sub && (
          <div
            style={{
              fontSize: 9,
              color: 'var(--ink-mute)',
              letterSpacing: '0.08em',
              textTransform: 'uppercase',
            }}
          >
            {sub}
          </div>
        )}
      </div>
    </div>
  )
}
