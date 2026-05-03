import { ArrowUp, ArrowDown, Minus } from 'lucide-react'
import type { ComparisonSummaryBlock } from '../../../types/analystBlocks'
import { PinButton } from '../PinButton'

/**
 * Comparison hero — used when the classifier flags the user query as a
 * `comparison` intent (Google vs. Meta, this period vs. last, facility A
 * vs. facility B, etc.). Renders the same luminous slab chrome as the
 * legacy `.cla-headline` hero, but with a side-by-side card layout and
 * a winner highlight.
 *
 * Each side renders its primary `value` big, and a small set of
 * supporting metrics underneath in the `KpiItem`-shaped delta style.
 */
export function ComparisonSummaryBlockView({
  block,
  projectId,
  sourceMessageId,
  sourceConversationId,
}: {
  block: ComparisonSummaryBlock
  projectId: number | null
  sourceMessageId?: number
  sourceConversationId?: number
}) {
  return (
    <div
      className="cla-headline cla-comparison-summary"
      data-block-id={block.block_id}
    >
      <div className="cla-headline-head">
        <div style={{ flex: 1, minWidth: 0 }}>
          <span className="cla-headline-eyebrow">
            CLARION&rsquo;S READ
            {(block.metric || block.date_range) ? (
              <span className="cla-headline-eyebrow-meta">
                {block.metric ? <span>{block.metric}</span> : null}
                {block.metric && block.date_range ? <span> · </span> : null}
                {block.date_range ? <span>{block.date_range}</span> : null}
              </span>
            ) : null}
          </span>
        </div>
        <PinButton
          block={block}
          projectId={projectId}
          sourceMessageId={sourceMessageId}
          sourceConversationId={sourceConversationId}
        />
      </div>
      {block.verdict ? (
        <h2 className="cla-headline-title">
          <span>{block.verdict}</span>
        </h2>
      ) : null}
      {block.sides.length > 0 ? (
        <div className="cla-comparison-sides">
          {block.sides.map((side, idx) => {
            const isWinner =
              !!block.winner_label && block.winner_label === side.label
            return (
              <div
                key={`${side.label}-${idx}`}
                className={
                  'cla-comparison-side' +
                  (isWinner ? ' cla-comparison-side-winner' : '')
                }
              >
                <div className="cla-comparison-side-head">
                  <span className="cla-comparison-side-label">{side.label}</span>
                  {isWinner ? (
                    <span className="cla-comparison-side-badge">Winner</span>
                  ) : null}
                </div>
                <div className="cla-comparison-side-value">{side.value}</div>
                {side.metrics.length > 0 ? (
                  <ul className="cla-comparison-side-metrics">
                    {side.metrics.map((m, i) => (
                      <li key={`${m.label}-${i}`}>
                        <span className="cla-comparison-metric-label">
                          {m.label}
                        </span>
                        <span className="cla-comparison-metric-value">
                          {m.value}
                          {m.delta ? (
                            <span
                              className={
                                'cla-kpi-delta ' +
                                (m.delta_direction === 'up'
                                  ? 'cla-delta-up'
                                  : m.delta_direction === 'down'
                                    ? 'cla-delta-down'
                                    : 'cla-delta-flat')
                              }
                            >
                              {m.delta_direction === 'up' ? (
                                <ArrowUp size={10} />
                              ) : m.delta_direction === 'down' ? (
                                <ArrowDown size={10} />
                              ) : (
                                <Minus size={10} />
                              )}
                              {m.delta}
                            </span>
                          ) : null}
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
            )
          })}
        </div>
      ) : null}
    </div>
  )
}
