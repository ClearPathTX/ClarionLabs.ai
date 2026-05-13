import { Calendar } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

/**
 * Phase 1 Track C — Time-window chip
 *
 * Renders under each user message: "Showing 2026-03-01 -> 2026-03-31"
 * matching the resolved range used by the analyst this turn. Click to
 * open a date-picker popover; on commit, calls `onChangeRange(start, end)`
 * which triggers `runStream` with the adjusted dates.
 *
 * The chip uses native `<input type="date">` so we don't pull in a date
 * library; the popover is a tiny portal-less anchored panel.
 */
export function TimeWindowChip({
  start,
  end,
  onChangeRange,
  disabled = false,
}: {
  start: string
  end: string
  onChangeRange: (start: string, end: string) => void
  disabled?: boolean
}) {
  const [open, setOpen] = useState(false)
  const [draftStart, setDraftStart] = useState(start)
  const [draftEnd, setDraftEnd] = useState(end)
  const wrapRef = useRef<HTMLDivElement | null>(null)

  // Sync drafts whenever the committed range changes (e.g. after a re-run).
  useEffect(() => {
    setDraftStart(start)
    setDraftEnd(end)
  }, [start, end])

  // Click-outside close for the popover.
  useEffect(() => {
    if (!open) return
    function handler(e: MouseEvent) {
      if (!wrapRef.current) return
      if (!wrapRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [open])

  const apply = () => {
    if (!draftStart || !draftEnd) return
    if (draftStart > draftEnd) return
    setOpen(false)
    if (draftStart === start && draftEnd === end) return
    onChangeRange(draftStart, draftEnd)
  }

  const reset = () => {
    setDraftStart(start)
    setDraftEnd(end)
  }

  return (
    <div className="cla-time-window" ref={wrapRef}>
      <button
        type="button"
        className="cla-time-window-chip"
        onClick={() => setOpen((v) => !v)}
        disabled={disabled}
        aria-label={`Time window ${start} to ${end}. Click to change.`}
        aria-expanded={open}
      >
        <Calendar size={12} aria-hidden />
        <span className="cla-time-window-label">
          Showing <b>{start}</b> &rarr; <b>{end}</b>
        </span>
      </button>
      {open ? (
        <div className="cla-time-window-pop" role="dialog" aria-label="Adjust time window">
          <label className="cla-time-window-row">
            <span>Start</span>
            <input
              type="date"
              value={draftStart}
              onChange={(e) => setDraftStart(e.target.value)}
              max={draftEnd || undefined}
            />
          </label>
          <label className="cla-time-window-row">
            <span>End</span>
            <input
              type="date"
              value={draftEnd}
              onChange={(e) => setDraftEnd(e.target.value)}
              min={draftStart || undefined}
            />
          </label>
          <div className="cla-time-window-actions">
            <button
              type="button"
              className="cla-time-window-btn"
              onClick={() => {
                reset()
                setOpen(false)
              }}
            >
              Cancel
            </button>
            <button
              type="button"
              className="cla-time-window-btn cla-time-window-btn-primary"
              onClick={apply}
              disabled={
                !draftStart ||
                !draftEnd ||
                draftStart > draftEnd ||
                (draftStart === start && draftEnd === end)
              }
            >
              Re-run
            </button>
          </div>
        </div>
      ) : null}
    </div>
  )
}
