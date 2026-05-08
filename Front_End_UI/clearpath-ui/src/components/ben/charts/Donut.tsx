/**
 * Plan-mix donut with center total and side legend.
 * Pass `data` as array of [label, percentage, cssColor].
 */

interface DonutProps {
  data?: Array<[label: string, pct: number, color: string]>
}

const DEFAULT_DATA: Array<[string, number, string]> = [
  ['PPO',  42, 'var(--accent)'],
  ['HMO',  24, '#5BB4FF'],
  ['HDHP', 14, '#B58AFF'],
  ['EPO',  12, 'var(--warn)'],
  ['POS',  8,  'var(--accent-2)'],
]

export const Donut = ({ data = DEFAULT_DATA }: DonutProps) => {
  const total = data.reduce((a, b) => a + b[1], 0)
  const r = 50
  const c = 2 * Math.PI * r
  let off = 0

  return (
    <div className="ben-donut-wrap">
      <svg className="ben-donut" viewBox="0 0 130 130">
        <circle cx="65" cy="65" r={r} fill="none" stroke="var(--surface-2)" strokeWidth="18" />
        {data.map(([n, v, col]) => {
          const seg = (v / total) * c
          const el = (
            <circle
              key={n}
              cx="65"
              cy="65"
              r={r}
              fill="none"
              stroke={col}
              strokeWidth="18"
              strokeDasharray={`${seg} ${c}`}
              strokeDashoffset={-off}
              transform="rotate(-90 65 65)"
            />
          )
          off += seg
          return el
        })}
        <text x="65" y="62" textAnchor="middle" fill="var(--ink)" fontSize="22" fontFamily="var(--f-mono)" fontWeight="600">
          {total}%
        </text>
        <text x="65" y="79" textAnchor="middle" fill="var(--ink-mute)" fontSize="9" fontFamily="var(--f-mono)" letterSpacing="2">
          PLANS
        </text>
      </svg>
      <div className="ben-donut-legend">
        {data.map(([n, v, col]) => (
          <div key={n} className="row">
            <div className="name"><span className="ben-dot-sw" style={{ background: col }} />{n}</div>
            <div className="val">{v}%</div>
          </div>
        ))}
      </div>
    </div>
  )
}
