/**
 * VOB-by-state heatmap. 6-column grid, teal intensity scaled by value.
 */

interface StateGridProps {
  data: Array<[code: string, count: number]>
}

export const StateGrid = ({ data }: StateGridProps) => {
  const max = Math.max(...data.map((d) => d[1]), 1)
  return (
    <div className="ben-state-grid">
      {data.map(([s, v]) => {
        const t = v / max
        const bg = `color-mix(in oklab, var(--accent) ${Math.round(t * 72 + 8)}%, var(--surface-2))`
        const ink = t > 0.55 ? 'var(--accent-ink)' : 'var(--ink)'
        return (
          <div key={s} className="ben-state-cell" style={{ background: bg, color: ink }}>
            {s}
            <span className="v">{v}</span>
          </div>
        )
      })}
    </div>
  )
}
