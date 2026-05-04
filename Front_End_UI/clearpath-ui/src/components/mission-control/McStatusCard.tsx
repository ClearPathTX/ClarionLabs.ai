import type { ModuleDecoration } from './data/demoData'
import { McIcon } from './McIcon'

/* ============================================================
 * McStatusCard — status-variant module tile
 * ------------------------------------------------------------
 * Sibling to McModuleCard. Where the data card leads with a
 * metric + sparkline, the status card leads with an uptime
 * figure and an "Operational" pill — used for connector /
 * infra modules (e.g. sync-monitor) where the headline answer
 * is "is it up?", not "what's the trend?".
 *
 * Outer wrapper is a focusable div (role=button) so the inner
 * footer button doesn't get nested inside another <button> and
 * doesn't swallow the outer click.
 * ============================================================ */

export interface McStatusCardProps {
  /** Module name (live config title). */
  name: string
  /** Decoration providing icon, cat, metric (uptime number), unit, foot, action, categoryKey. */
  decoration: ModuleDecoration
  /** Click handler — typically navigates to the module's route. */
  onClick?: () => void
}

export function McStatusCard({ name, decoration, onClick }: McStatusCardProps) {
  const stateLabel =
    decoration.state === 'alert'
      ? 'Alert'
      : decoration.state === 'warning'
      ? 'Watch'
      : 'Healthy'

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
      data-variant="status"
      data-state={decoration.state}
      data-cat={decoration.categoryKey}
      role="button"
      tabIndex={0}
      onClick={onClick}
      onKeyDown={handleKeyDown}
    >
      <div className="mc-mod-head">
        <div className="mc-mod-head-l">
          <div className="mc-mod-ic">
            <McIcon name={decoration.icon} size={16} />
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

      <div className="mc-mod-status-body">
        <div className="mc-mod-status-pill">
          <span className="mc-mod-status-pill-dot" />
          {decoration.delta || 'Operational'}
        </div>
        {decoration.metric && (
          <div>
            <span className="mc-mod-status-figure">
              {decoration.metricPrefix}
              {decoration.metric}
            </span>
            <span className="mc-mod-status-figure-unit">{decoration.unit}</span>
          </div>
        )}
        {decoration.foot && (
          <div className="mc-mod-status-meta">{decoration.foot}</div>
        )}
      </div>

      <div className="mc-mod-foot">
        <div className="mc-mod-foot-meta">
          <span className="dot" />
          {decoration.windowLabel || 'Live'}
        </div>
        <button
          className="mc-mod-foot-act"
          type="button"
          tabIndex={-1}
          style={{ pointerEvents: 'none' }}
        >
          {decoration.action} <McIcon name="arrow-right" size={12} />
        </button>
      </div>
    </div>
  )
}

export default McStatusCard
