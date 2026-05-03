import { Info } from 'lucide-react'
import { useState } from 'react'

/**
 * Phase 1 Track C — Confidence chip
 *
 * Hoverable info-icon rendered next to numeric values in KPI and Headline
 * blocks. The hover tooltip shows reasoning ("based on 4,658 leads;
 * data is current; action band for behavioral health").
 *
 * Reasoning string is computed by the backend in `block_adapters.py`
 * from sample size + freshness + classify() band. When the backend
 * returns no reasoning, the chip should not be rendered at all (parent
 * checks `confidence_reasoning != null` before mounting this).
 */
export function ConfidenceChip({
  reasoning,
  size = 'sm',
}: {
  reasoning: string
  size?: 'sm' | 'md'
}) {
  const [hover, setHover] = useState(false)
  const iconSize = size === 'md' ? 14 : 12

  return (
    <span
      className="cla-confidence-chip"
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      onFocus={() => setHover(true)}
      onBlur={() => setHover(false)}
      tabIndex={0}
      role="button"
      aria-label={`Confidence: ${reasoning}`}
    >
      <Info size={iconSize} aria-hidden />
      {hover ? (
        <span className="cla-confidence-tooltip" role="tooltip">
          {reasoning}
        </span>
      ) : null}
    </span>
  )
}
