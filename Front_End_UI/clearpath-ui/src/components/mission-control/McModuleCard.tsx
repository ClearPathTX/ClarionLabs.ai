import type { ModuleDecoration } from './data/demoData'
import { McIcon } from './McIcon'
import { McActionCard } from './McActionCard'
import { McStatusCard } from './McStatusCard'

/* ============================================================
 * McModuleCard — variant dispatcher
 * ------------------------------------------------------------
 * Three module-card flavors share the same .mc-mod outer shell:
 *   - data   (this file's McDataCard) — metric + sparkline + delta
 *   - action (McActionCard)            — icon + title + description + CTA
 *   - status (McStatusCard)            — uptime / state pill + headline figure
 *
 * Featured promotion (alert state spans 2 columns) stays in the
 * data variant where it was always wired.
 * ============================================================ */

interface ModuleSparkProps {
  data: number[]
  alert?: boolean
}

function ModuleSpark({ data, alert }: ModuleSparkProps) {
  const W = 200
  const H = 50
  const min = Math.min(...data)
  const max = Math.max(...data)
  const range = max - min || 1
  const xAt = (i: number) => (i / (data.length - 1)) * W
  const yAt = (v: number) => H - ((v - min) / range) * (H - 6) - 3
  const linePath = data
    .map((v, i) => `${i === 0 ? 'M' : 'L'} ${xAt(i).toFixed(1)} ${yAt(v).toFixed(1)}`)
    .join(' ')
  const areaPath = `${linePath} L ${xAt(data.length - 1)} ${H} L 0 ${H} Z`
  const lastX = xAt(data.length - 1)
  const lastY = yAt(data[data.length - 1])
  const baseY = yAt(data[0])
  const stroke = alert ? 'var(--accent-2)' : 'var(--accent)'
  return (
    <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none">
      <line className="mc-mod-spark-baseline" x1="0" x2={W} y1={baseY} y2={baseY} />
      <path d={areaPath} className="mc-mod-spark-area" fill={stroke} />
      <path d={linePath} className="mc-mod-spark-line" />
      <circle cx={lastX - 1} cy={lastY} r="2.5" fill={stroke} />
    </svg>
  )
}

export interface McModuleCardProps {
  /** Module name (live config title). */
  name: string
  /** Decoration providing variant + state + metric + spark + categoryKey. */
  decoration: ModuleDecoration
  /** Click handler — typically navigates to the module's route. */
  onClick?: () => void
}

/* ------------------------------------------------------------
 * Data variant — current sparkline + metric card. Default.
 * ------------------------------------------------------------ */
function McDataCard({ name, decoration, onClick }: McModuleCardProps) {
  const stateLabel =
    decoration.state === 'alert'
      ? 'Alert'
      : decoration.state === 'warning'
      ? 'Watch'
      : 'Healthy'
  const isAlert = decoration.state === 'alert'
  const featured = decoration.featured

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (!onClick) return
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      onClick()
    }
  }

  return (
    <div
      className="mc-mod"
      role="button"
      tabIndex={0}
      data-variant="data"
      data-state={decoration.state}
      data-deltadir={decoration.deltaDir}
      data-featured={featured ? '1' : '0'}
      data-cat={decoration.categoryKey}
      onClick={onClick}
      onKeyDown={handleKeyDown}
    >
      <div className="mc-mod-head">
        <div className="mc-mod-head-l">
          <div className="mc-mod-ic">
            <McIcon name={decoration.icon} />
          </div>
          <div className="mc-mod-name">
            {name}
            <span>{decoration.cat}</span>
          </div>
        </div>
        <div className="mc-mod-state">
          <span className="mc-mod-state-dot" />
          {stateLabel}
        </div>
      </div>

      <div className="mc-mod-metric">
        <span className="mc-mod-metric-value">
          {decoration.metricPrefix}
          {decoration.metric}
        </span>
        <span className="mc-mod-metric-unit">{decoration.unit}</span>
        <span className="mc-mod-delta" style={{ marginLeft: 'auto' }}>
          <McIcon name={decoration.deltaIcon} />
          {decoration.delta}
        </span>
      </div>

      {!featured && decoration.spark && (
        <div className="mc-mod-spark">
          <ModuleSpark data={decoration.spark} alert={isAlert} />
        </div>
      )}

      {featured && (
        <div className="mc-mod-featured-note">
          <McIcon name="arrow-up" />
          <span>
            Owned by <b>{decoration.windowLabel}</b> — see the briefing above
          </span>
        </div>
      )}

      <div className="mc-mod-foot">
        <div className="mc-mod-foot-meta">
          <span className="dot" />
          {decoration.windowLabel} · {decoration.foot}
        </div>
        {isAlert ? (
          <button
            type="button"
            className="mc-mod-alert-cta"
            style={{ pointerEvents: 'none' }}
            tabIndex={-1}
          >
            <McIcon name="search" />
            {decoration.action}
          </button>
        ) : (
          <button
            type="button"
            className="mc-mod-foot-act"
            style={{ pointerEvents: 'none' }}
            tabIndex={-1}
          >
            {decoration.action} <McIcon name="arrow-right" />
          </button>
        )}
      </div>
    </div>
  )
}

/* ------------------------------------------------------------
 * Dispatcher
 * ------------------------------------------------------------ */
export function McModuleCard(props: McModuleCardProps) {
  // Alerts always stay in the data variant — alerts need the metric/sparkline
  // story even if the module would otherwise render as action/status.
  if (props.decoration.state === 'alert') {
    return <McDataCard {...props} />
  }

  switch (props.decoration.variant) {
    case 'action':
      return <McActionCard {...props} />
    case 'status':
      return <McStatusCard {...props} />
    case 'data':
    default:
      return <McDataCard {...props} />
  }
}

export default McModuleCard
