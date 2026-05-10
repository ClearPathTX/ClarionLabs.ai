import { TrendingUp, TrendingDown, Minus, type LucideIcon } from 'lucide-react'
import { MASpark } from './MASpark'

export type DeltaDir = 'up' | 'down' | 'warn' | 'none'

interface MAKPIProps {
  label: string
  value: string
  delta?: string
  dir?: DeltaDir
  icon?: LucideIcon
  /** Override the per-tile accent color. Defaults to the Clarion teal
   *  via `var(--accent)` so KPI tiles flip with the theme. Pass an
   *  explicit color (token or hex) when a tile needs a unique hue
   *  (e.g. a status-red CPL tile inside an otherwise-teal row). */
  accent?: string
  spark?: number[]
  sparkColor?: string
}

export const MAKPI = ({
  label,
  value,
  delta,
  dir = 'none',
  icon: Icon,
  accent = 'var(--accent)',
  spark,
  sparkColor,
}: MAKPIProps) => {
  const deltaClass =
    dir === 'up' ? 'ma-up' : dir === 'down' ? 'ma-down' : dir === 'warn' ? 'ma-warn' : 'ma-muted'
  const DeltaIcon =
    dir === 'up' ? TrendingUp : dir === 'down' ? TrendingDown : Minus
  return (
    <div
      className="ma-kpi"
      style={{ ['--accent' as never]: accent } as React.CSSProperties}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
        <div className="ma-kpi-label">{label}</div>
        {Icon && (
          <div
            className="ma-kpi-icon"
            style={{
              color: accent,
              borderColor: 'var(--accent-line)',
              background: 'var(--accent-soft)',
            }}
          >
            <Icon size={14} />
          </div>
        )}
      </div>
      <div className="ma-kpi-value ma-mono">{value}</div>
      {delta && (
        <div className={`ma-kpi-delta ${deltaClass}`}>
          <DeltaIcon size={12} />
          {delta}
        </div>
      )}
      {spark && spark.length > 1 && (
        <div className="ma-kpi-spark">
          <MASpark data={spark} color={sparkColor || accent} width={92} height={26} />
        </div>
      )}
    </div>
  )
}
