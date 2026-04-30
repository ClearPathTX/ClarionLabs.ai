import type { ModuleDecoration } from './data/demoData'
import { McIcon } from './McIcon'

/* ============================================================
 * McActionCard — action-variant module tile
 * ------------------------------------------------------------
 * Mirrors McModuleCard's outer shell (focusable role=button
 * div with Enter/Space keyboard support) but renders the
 * action-card body: title + description, no metric, no
 * sparkline. Footer CTA is visual-only — pointer events are
 * disabled so the outer div handles all clicks.
 * ============================================================ */

export interface McActionCardProps {
  /** Module name (live config title). */
  name: string
  /** Decoration providing icon, cat, description, action, categoryKey. */
  decoration: ModuleDecoration
  /** Click handler — typically navigates to the module's route. */
  onClick?: () => void
}

export function McActionCard({ name, decoration, onClick }: McActionCardProps) {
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
      data-variant="action"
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

      <div className="mc-mod-action-body">
        <div className="mc-mod-action-title">{name}</div>
        {decoration.description && (
          <div className="mc-mod-action-desc">{decoration.description}</div>
        )}
      </div>

      <div className="mc-mod-foot">
        <div className="mc-mod-foot-meta">
          <span className="dot" />
          Tool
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

export default McActionCard
