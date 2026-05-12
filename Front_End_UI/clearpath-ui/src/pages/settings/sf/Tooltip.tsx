import type { ReactNode } from 'react'

interface TooltipProps {
  /** The text or rich content to show inside the tooltip bubble. */
  content: ReactNode
  /** The trigger — anything you'd hover. */
  children: ReactNode
  /** Where the bubble lays relative to the trigger. */
  side?: 'top' | 'bottom'
  /** Horizontal alignment of the bubble relative to the trigger. */
  align?: 'start' | 'center' | 'end'
}

/**
 * Lightweight CSS-only hover tooltip — no portal, no popper, no
 * Radix dependency. Hover state lives in the `:hover` selector on
 * `.tip-root`. Use this for control help across the settings studio.
 *
 * For multi-line content pass a string with newlines or JSX directly.
 */
export function Tooltip({ content, children, side = 'top', align = 'center' }: TooltipProps) {
  return (
    <span className={`tip-root tip-${side} tip-align-${align}`}>
      {children}
      <span className="tip-bubble" role="tooltip">
        {content}
      </span>
    </span>
  )
}
