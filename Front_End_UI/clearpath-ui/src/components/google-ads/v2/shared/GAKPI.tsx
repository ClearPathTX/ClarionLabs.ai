import { TrendingUp, TrendingDown, Minus, type LucideIcon } from 'lucide-react'
import type { DeltaDir } from './format'

interface GAKPIProps {
  label: string
  value: string
  delta?: string
  dir?: DeltaDir
  icon?: LucideIcon
  accent?: string
}

export const GAKPI = ({
  label,
  value,
  delta,
  dir = 'none',
  icon: Icon,
  accent = 'var(--accent)',
}: GAKPIProps) => {
  const deltaClass =
    dir === 'up'
      ? 'gads-up'
      : dir === 'down'
        ? 'gads-down'
        : dir === 'warn'
          ? 'gads-warn'
          : 'gads-muted'
  const DeltaIcon =
    dir === 'up' ? TrendingUp : dir === 'down' ? TrendingDown : Minus
  return (
    <div
      className="gads-kpi"
      style={{ ['--kpi-accent' as never]: accent } as React.CSSProperties}
    >
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'flex-start',
        }}
      >
        <div className="gads-kpi-label">{label}</div>
        {Icon && (
          <div
            className="gads-kpi-icon"
            style={{
              color: accent,
              background: 'var(--accent-soft)',
              border: '1px solid var(--accent-line)',
            }}
          >
            <Icon size={14} />
          </div>
        )}
      </div>
      <div className="gads-kpi-value">{value}</div>
      {delta !== undefined && (
        <div className={`gads-kpi-delta ${deltaClass}`}>
          <DeltaIcon size={12} />
          {delta || '—'}
        </div>
      )}
    </div>
  )
}
