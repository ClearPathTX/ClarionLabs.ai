/**
 * Drillable numeric wrapper — Phase 5 Track A.
 *
 * Wraps any inline numeric span (KPI value, table cell, headline
 * highlight, recommendation impact, etc.) so the user can:
 *   - Click the value itself  → auto-submit a focused drill-down stream
 *                                with the structured DataPointer carried.
 *                                Tooltip explains what Clarion will pull.
 *   - Hover                   → reveals a labeled "Ask ↗" pill alongside.
 *   - Click the "Ask ↗" pill  → seeds the composer with a draft question
 *                                about this value BUT does NOT submit.
 *                                User edits + sends.
 *
 * The pill is labeled (not just an icon) so the affordance is
 * self-documenting — the previous `?` icon was too ambiguous; users
 * couldn't tell what would happen on click. Tooltips on both surfaces
 * describe the specific value + window so users know what will be
 * searched before they commit.
 *
 * Pure-presentational. The actual dispatch is delegated to whatever
 * `useDrill()` returns — AnalystV3 owns the implementation.
 */
import { useState, type ReactNode } from 'react'
import { ArrowUpRight } from 'lucide-react'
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
  /** When true, suppress the hover "Ask ↗" pill. Used in compact table
   *  cells where there's no room. The value remains clickable for the
   *  auto-submit path. */
  hideHelp?: boolean
}

/** Format a YYYY-MM-DD pair as a short human range, e.g. "May 1–11, 2026".
 *  Falls back to the raw range if parsing fails. */
function formatRange(range?: { start: string; end: string }): string | null {
  if (!range) return null
  const s = new Date(`${range.start}T00:00:00Z`)
  const e = new Date(`${range.end}T00:00:00Z`)
  if (Number.isNaN(s.getTime()) || Number.isNaN(e.getTime())) {
    return `${range.start} → ${range.end}`
  }
  const month = (d: Date) =>
    d.toLocaleString('en-US', { month: 'short', timeZone: 'UTC' })
  const sMonth = month(s)
  const eMonth = month(e)
  const sDay = s.getUTCDate()
  const eDay = e.getUTCDate()
  const year = e.getUTCFullYear()
  if (sMonth === eMonth) return `${sMonth} ${sDay}–${eDay}, ${year}`
  return `${sMonth} ${sDay} – ${eMonth} ${eDay}, ${year}`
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

  // Build a specific tooltip per surface so users know exactly what
  // Clarion will do before they click. The label + value + window
  // (when present) is the minimum context to make this self-evident.
  const rangeLabel = formatRange(payload.date_range)
  const valueTooltip = rangeLabel
    ? `Drill into ${payload.label} (${payload.value}) — Clarion will pull the breakdown for ${rangeLabel}.`
    : `Drill into ${payload.label} (${payload.value}) — Clarion will pull a focused breakdown.`
  const askTooltip = `Ask a custom question about ${payload.label} — opens the composer pre-filled (won't auto-send).`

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
        aria-label={valueTooltip}
        title={valueTooltip}
      >
        {children}
      </button>
      {!hideHelp && hovered ? (
        <button
          type="button"
          className="cla-drillable-help"
          onClick={handleHelpClick}
          aria-label={askTooltip}
          title={askTooltip}
        >
          <span className="cla-drillable-help-label">Ask</span>
          <ArrowUpRight size={11} aria-hidden />
        </button>
      ) : null}
    </span>
  )
}
