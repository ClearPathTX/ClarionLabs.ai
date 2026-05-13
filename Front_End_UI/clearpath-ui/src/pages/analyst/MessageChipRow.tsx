import type { ReactNode } from 'react'

/**
 * Phase 1 Track C — Reusable chip row container.
 *
 * Renders a horizontal strip of chips beneath user message bubbles
 * (TimeWindowChip) and beneath the assistant header (ToolsProgressChip,
 * optional ConfidenceChip on the hero highlight).
 *
 * Keeps spacing/alignment in one place so all three Phase 1 chips share
 * a single design language. `align="end"` flips alignment to right for
 * user messages, which sit on the right side of the chat column.
 */
export function MessageChipRow({
  children,
  align = 'start',
}: {
  children: ReactNode
  align?: 'start' | 'end'
}) {
  return (
    <div
      className={
        'cla-msg-chip-row ' +
        (align === 'end' ? 'cla-msg-chip-row-end' : 'cla-msg-chip-row-start')
      }
    >
      {children}
    </div>
  )
}
