import { McIcon } from './McIcon'
import type { Chip, DisconnectedChip, ReadyChip } from '../../services/commandCenterApi'
import { FacilitySwitcher } from '../navigation/FacilitySwitcher'

/* ============================================================
 * McStateOfBusinessRibbon — top of the Command Center hero.
 * ------------------------------------------------------------
 * Five inline chips that answer "is the business OK right now?"
 * Spend · Leads · Viable VOBs · Admits · Pipeline.
 *
 * Each chip is either:
 *   - ReadyChip        → number + delta arrow + chip-click seeds Clarion
 *   - DisconnectedChip → Connect prompt (drives onboarding)
 *
 * Click a Ready chip → seed Clarion with chip.seed_question
 * Click a Disconnected chip → navigate to chip.connect_path
 * ============================================================ */

export interface McStateOfBusinessRibbonProps {
  chips: Chip[]
  loading?: boolean
  /** True when the active scope ("All my facilities") can't show aggregate
   *  metrics — render the pick-a-facility prompt instead of chips. */
  scopeUnsupported?: boolean
  /** Message to show in the scope-unsupported state. */
  scopeMessage?: string
  /** Send a question to Clarion (e.g. routes to /analyst?q=…). */
  onAsk: (query: string) => void
  /** Navigate to a path (Connect chips, etc.). */
  onNavigate: (path: string) => void
}

function formatValue(chip: ReadyChip): string {
  if (chip.kind === 'currency') {
    const v = chip.value
    if (v >= 1_000_000) return `$${(v / 1_000_000).toFixed(1)}M`
    if (v >= 10_000) return `$${Math.round(v / 1_000)}k`
    if (v >= 1_000) return `$${(v / 1_000).toFixed(1)}k`
    return `$${Math.round(v).toLocaleString()}`
  }
  // Count: thousands separator only.
  return chip.value.toLocaleString()
}

function deltaLabel(chip: ReadyChip): string | null {
  if (chip.delta_pct == null) return null
  const sign = chip.delta_pct > 0 ? '+' : ''
  return `${sign}${chip.delta_pct.toFixed(1)}%`
}

function deltaIcon(dir: ReadyChip['delta_dir']): string {
  if (dir === 'up') return 'arrow-up-right'
  if (dir === 'down') return 'arrow-down-right'
  return 'arrow-right'
}

function ReadyChipView({
  chip,
  onAsk,
}: {
  chip: ReadyChip
  onAsk: (q: string) => void
}) {
  const delta = deltaLabel(chip)
  return (
    <button
      type="button"
      className="mc-sob-chip mc-sob-chip-ready"
      data-delta-dir={chip.delta_dir}
      onClick={() => onAsk(chip.seed_question)}
      title={chip.seed_question}
    >
      <span className="mc-sob-chip-label">{chip.label}</span>
      <span className="mc-sob-chip-value">{formatValue(chip)}</span>
      {delta && (
        <span className="mc-sob-chip-delta">
          <McIcon name={deltaIcon(chip.delta_dir)} size={10} />
          {delta}
        </span>
      )}
    </button>
  )
}

function DisconnectedChipView({
  chip,
  onNavigate,
}: {
  chip: DisconnectedChip
  onNavigate: (p: string) => void
}) {
  return (
    <button
      type="button"
      className="mc-sob-chip mc-sob-chip-disconnected"
      onClick={() => onNavigate(chip.connect_path)}
      title={chip.connect_prompt}
    >
      <McIcon name="plus-circle" size={11} />
      <span className="mc-sob-chip-label">{chip.connect_prompt}</span>
    </button>
  )
}

function SkeletonChip() {
  return <div className="mc-sob-chip mc-sob-chip-skeleton" aria-hidden />
}

export function McStateOfBusinessRibbon({
  chips,
  loading,
  scopeUnsupported,
  scopeMessage,
  onAsk,
  onNavigate,
}: McStateOfBusinessRibbonProps) {
  // "All my facilities" can't aggregate the business-metric chips (CPL/CPM are
  // spend-weighted; deltas are per-facility). Prompt the user to pick a single
  // facility right here rather than showing wrong or blank numbers.
  if (!loading && scopeUnsupported) {
    return (
      <section className="mc-sob" aria-label="State of business" role="region">
        <div className="mc-sob-eyebrow">State of business · last 7 days</div>
        <div className="mc-sob-scope-prompt">
          <span className="mc-sob-scope-prompt-text">
            {scopeMessage ??
              'Select a single facility to see business metrics.'}
          </span>
          <FacilitySwitcher />
        </div>
      </section>
    )
  }

  return (
    <section
      className="mc-sob"
      aria-label="State of business"
      role="region"
    >
      <div className="mc-sob-eyebrow">State of business · last 7 days</div>
      <div className="mc-sob-chips">
        {loading ? (
          <>
            <SkeletonChip />
            <SkeletonChip />
            <SkeletonChip />
            <SkeletonChip />
            <SkeletonChip />
          </>
        ) : (
          chips.map((c) =>
            c.state === 'ready' ? (
              <ReadyChipView key={c.key} chip={c} onAsk={onAsk} />
            ) : (
              <DisconnectedChipView key={c.key} chip={c} onNavigate={onNavigate} />
            )
          )
        )}
      </div>
    </section>
  )
}

export default McStateOfBusinessRibbon
