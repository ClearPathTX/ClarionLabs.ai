/**
 * Single-row horizontal bar with label + value.
 * Teal by default; rose for denials/negatives.
 */

interface BarRowProps {
  name: string
  value: number
  max: number
  color?: 'teal' | 'rose' | 'blue' | 'violet' | 'warn'
  suffix?: string
}

const COLORS: Record<NonNullable<BarRowProps['color']>, string> = {
  teal:   'var(--accent)',
  rose:   'var(--accent-2)',
  blue:   '#5BB4FF',
  violet: '#B58AFF',
  warn:   'var(--warn)',
}

export const BarRow = ({ name, value, max, color = 'teal', suffix = '' }: BarRowProps) => {
  const pct = max > 0 ? (value / max) * 100 : 0
  const col = COLORS[color]
  return (
    <div>
      <div className="ben-bar-row">
        <div className="name">
          <span className="swatch" style={{ background: col }} />
          {name}
        </div>
        <div className="val">{value}{suffix}</div>
      </div>
      <div className="ben-bar-track" style={{ marginTop: 6 }}>
        <div className="ben-bar-fill" style={{ width: pct + '%', background: col }} />
      </div>
    </div>
  )
}
