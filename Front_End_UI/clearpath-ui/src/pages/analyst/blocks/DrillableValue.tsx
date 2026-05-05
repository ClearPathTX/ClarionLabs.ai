/**
 * Drillable numeric wrapper — Phase 5 Track A.
 *
 * Wraps any inline numeric span (KPI value, table cell, headline
 * highlight, recommendation impact, etc.) so the user can:
 *   - Click the value itself  → auto-submit a focused drill-down stream
 *                                with the structured DataPointer carried.
 *   - Hover → reveals a `?` affordance.
 *   - Click the `?`            → seeds the composer with a draft query
 *                                BUT does NOT submit. User edits + sends.
 *
 * Pure-presentational. The actual dispatch is delegated to whatever
 * `useDrill()` returns — AnalystV3 owns the implementation.
 *
 * Track B1 (numeric instrumentation) is responsible for replacing every
 * inline `<span className="cla-kpi-value">{value}</span>` etc. with a
 * `<DrillableValue payload={...} className="cla-kpi-value">{value}</DrillableValue>`.
 *
 * Track B2's CompareToButton renders alongside this in KpiBlockView and
 * dispatches via the same `useDrill()` hook with `compare_to_date_range`
 * set on the pointer.
 */
import { useState, type ReactNode } from 'react'
import { HelpCircle } from 'lucide-react'
import { useDrill } from '../DrillContext'
import type { DataPointer } from '../../../types/analystBlocks'

export interface DrillableValueProps {
  /** Structured grounding payload for the click. Track B1 builds this
   *  per call site from the surrounding block + item context. */
  payload: DataPointer
  /** Pass through to the wrapping span so existing styling (e.g.
   *  `.cla-kpi-value`) keeps working without changes. */
  className?: string
  /** Visible content — usually the same string as `payload.value`,
   *  but the caller may pass JSX (an arrow icon next to a delta, etc.). */
  children: ReactNode
  /** When true, suppress the hover `?` affordance. Used in compact
   *  table cells where there's no room. The value remains clickable
   *  for the auto-submit path. */
  hideHelp?: boolean
}

export function DrillableValue({
  payload,
  className,
  children,
  hideHelp = false,
}: DrillableValueProps) {
  const drill = useDrill()
  const [hovered, setHovered] = useState(false)

  const handleValueClick = (e: React.MouseEvent) => {
    e.stopPropagation()
    drill(payload, 'submit')
  }

  const handleHelpClick = (e: React.MouseEvent) => {
    e.stopPropagation()
    drill(payload, 'seed')
  }

  return (
    <span
      className={`cla-drillable${className ? ` ${className}` : ''}`}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      data-block-id={payload.block_id}
    >
      <button
        type="button"
        className="cla-drillable-value"
        onClick={handleValueClick}
        // Keep the button visually identical to the original span; the
        // click affordance comes from the cla-drillable hover style.
        aria-label={`Drill into ${payload.label}`}
      >
        {children}
      </button>
      {!hideHelp && hovered ? (
        <button
          type="button"
          className="cla-drillable-help"
          onClick={handleHelpClick}
          aria-label={`Edit a follow-up question about ${payload.label}`}
          title="Edit a follow-up question"
        >
          <HelpCircle size={11} />
        </button>
      ) : null}
    </span>
  )
}
