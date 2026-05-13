/**
 * Compare-to popover — Phase 5 Track B2.
 *
 * Hover-revealed icon button rendered inside each KpiItem tile (in
 * KpiBlockView). Clicking the button opens a small popover with four
 * presets — Last week / Last month / Last quarter / Custom range — and
 * a date-input pair for the custom expansion. Committing any preset
 * fires Track A's `useDrill()` dispatcher with auto-submit, carrying a
 * DataPointer that has `compare_to_date_range` set.
 *
 * The backend's `_build_data_pointer_section` (in
 * app/llm/data_pointer_grounding.py) sees `compare_to_date_range`
 * populated and emits a "COMPARE-TO directive" instructing the analyst
 * to issue paired tool fetches and emit a `comparison_summary` block.
 *
 * Date math is intentionally simple (shift by 7 / 30 / 90 days) — the
 * analyst will sanity-check via the prompt directive and the user can
 * always refine via the custom range. When `blockDateRange` is undefined
 * (no parseable subtitle on the source KPI block), we shift relative to
 * today and let the analyst infer the current period from
 * conversation_history.
 *
 * Pure-presentational: no API calls, no global state. Local popover
 * state via useState; click-outside-to-close via a mousedown listener
 * on document.
 */
import { useEffect, useRef, useState } from 'react'
import { History } from 'lucide-react'
import { useDrill } from '../DrillContext'
import type { DataPointer, KpiItem } from '../../../types/analystBlocks'

export interface CompareToButtonProps {
  item: KpiItem
  /** Current window for the source block (parsed from KPI subtitle by
   *  the parent). When undefined, presets shift relative to today. */
  blockDateRange?: { start: string; end: string }
  blockId: string
  sourceMessageId?: number
}

type PresetKey = 'week' | 'month' | 'quarter' | 'custom'

interface PresetSpec {
  key: PresetKey
  label: string
  /** Number of days to shift back. Custom is handled separately. */
  shiftDays: number
}

const PRESETS: ReadonlyArray<PresetSpec> = [
  { key: 'week', label: 'Last week', shiftDays: 7 },
  { key: 'month', label: 'Last month', shiftDays: 30 },
  { key: 'quarter', label: 'Last quarter', shiftDays: 90 },
]

const MS_PER_DAY = 24 * 60 * 60 * 1000

/** Format a Date as YYYY-MM-DD using UTC fields to avoid local-tz drift. */
function fmtIsoDate(d: Date): string {
  const y = d.getUTCFullYear()
  const m = String(d.getUTCMonth() + 1).padStart(2, '0')
  const day = String(d.getUTCDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

/** Parse a YYYY-MM-DD string as a UTC Date. Returns null on invalid input. */
function parseIsoDate(s: string): Date | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(s)) return null
  const d = new Date(`${s}T00:00:00Z`)
  if (Number.isNaN(d.getTime())) return null
  return d
}

/** Compute the prior window for a given shift. If `blockDateRange` is
 *  set, preserve its length and shift the whole window back by N days.
 *  Otherwise, return a window of length N ending yesterday (so the
 *  user gets a meaningful default even without a known current window). */
function computePriorWindow(
  shiftDays: number,
  blockDateRange?: { start: string; end: string }
): { start: string; end: string } | null {
  if (blockDateRange) {
    const start = parseIsoDate(blockDateRange.start)
    const end = parseIsoDate(blockDateRange.end)
    if (!start || !end) return null
    const priorStart = new Date(start.getTime() - shiftDays * MS_PER_DAY)
    const priorEnd = new Date(end.getTime() - shiftDays * MS_PER_DAY)
    return { start: fmtIsoDate(priorStart), end: fmtIsoDate(priorEnd) }
  }
  // No known current window — anchor on yesterday and walk back N days.
  const today = new Date()
  const todayUtc = new Date(
    Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate())
  )
  const end = new Date(todayUtc.getTime() - MS_PER_DAY)
  const start = new Date(end.getTime() - (shiftDays - 1) * MS_PER_DAY)
  return { start: fmtIsoDate(start), end: fmtIsoDate(end) }
}

export function CompareToButton({
  item,
  blockDateRange,
  blockId,
  sourceMessageId,
}: CompareToButtonProps) {
  const drill = useDrill()
  const [open, setOpen] = useState(false)
  const [showCustom, setShowCustom] = useState(false)
  const [draftStart, setDraftStart] = useState('')
  const [draftEnd, setDraftEnd] = useState('')
  const wrapRef = useRef<HTMLDivElement | null>(null)

  // Click-outside close.
  useEffect(() => {
    if (!open) return
    function handler(e: MouseEvent) {
      if (!wrapRef.current) return
      if (!wrapRef.current.contains(e.target as Node)) {
        setOpen(false)
        setShowCustom(false)
      }
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [open])

  // Seed the custom inputs with a sensible default whenever the user
  // expands the custom row — pre-fill with "Last week" against the
  // current window so the user can adjust rather than starting blank.
  useEffect(() => {
    if (!showCustom) return
    if (draftStart && draftEnd) return
    const seed = computePriorWindow(7, blockDateRange)
    if (seed) {
      setDraftStart(seed.start)
      setDraftEnd(seed.end)
    }
  }, [showCustom, blockDateRange, draftStart, draftEnd])

  const dispatchCompare = (compareRange: { start: string; end: string }) => {
    const pointer: DataPointer = {
      block_id: blockId,
      message_id: sourceMessageId,
      value: item.value,
      label: item.label,
      format: item.format ?? 'number',
      date_range: blockDateRange,
      compare_to_date_range: compareRange,
      source_block_kind: 'kpi',
    }
    drill(pointer, 'submit')
    setOpen(false)
    setShowCustom(false)
  }

  const handlePreset = (shiftDays: number) => {
    const range = computePriorWindow(shiftDays, blockDateRange)
    if (!range) return
    dispatchCompare(range)
  }

  const handleCustomCommit = () => {
    if (!draftStart || !draftEnd) return
    if (draftStart > draftEnd) return
    dispatchCompare({ start: draftStart, end: draftEnd })
  }

  const customValid =
    !!draftStart && !!draftEnd && draftStart <= draftEnd

  return (
    <div className="cla-cmp" ref={wrapRef}>
      <button
        type="button"
        className="cla-cmp-btn"
        onClick={(e) => {
          e.stopPropagation()
          setOpen((v) => !v)
        }}
        aria-label={`Compare ${item.label} to a prior period`}
        aria-expanded={open}
        title={`Compare ${item.label} to a prior period (last week, month, quarter, or custom range)`}
      >
        <History size={11} aria-hidden />
      </button>
      {open ? (
        <div
          className="cla-cmp-popover"
          role="dialog"
          aria-label={`Compare ${item.label} to`}
        >
          <div className="cla-cmp-eyebrow">Compare to</div>
          <div className="cla-cmp-presets">
            {PRESETS.map((p) => (
              <button
                key={p.key}
                type="button"
                className="cla-cmp-preset"
                onClick={() => handlePreset(p.shiftDays)}
              >
                {p.label}
              </button>
            ))}
            <button
              type="button"
              className={
                'cla-cmp-preset cla-cmp-preset-toggle' +
                (showCustom ? ' is-active' : '')
              }
              onClick={() => setShowCustom((v) => !v)}
              aria-expanded={showCustom}
            >
              Custom range
            </button>
          </div>
          {showCustom ? (
            <div className="cla-cmp-custom">
              <label className="cla-cmp-row">
                <span>Start</span>
                <input
                  type="date"
                  value={draftStart}
                  onChange={(e) => setDraftStart(e.target.value)}
                  max={draftEnd || undefined}
                />
              </label>
              <label className="cla-cmp-row">
                <span>End</span>
                <input
                  type="date"
                  value={draftEnd}
                  onChange={(e) => setDraftEnd(e.target.value)}
                  min={draftStart || undefined}
                />
              </label>
              <div className="cla-cmp-actions">
                <button
                  type="button"
                  className="cla-cmp-action"
                  onClick={() => {
                    setOpen(false)
                    setShowCustom(false)
                  }}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="cla-cmp-action cla-cmp-action-primary"
                  onClick={handleCustomCommit}
                  disabled={!customValid}
                >
                  Compare
                </button>
              </div>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
