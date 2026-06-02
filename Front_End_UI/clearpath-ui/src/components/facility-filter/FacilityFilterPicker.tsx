/**
 * FacilityFilterPicker — per-view facility filter dropdown.
 *
 * Sits in the header of any report/dashboard that supports per-view
 * facility scoping (SynthReport, Pulse, etc.). Reads its options +
 * current scope from `useFacilityFilter()`, so the picker automatically
 * respects the user's access (admin sees all + 'All facilities';
 * scoped users see only their assignments).
 *
 * Hidden entirely for single-facility users — they have nothing to pick.
 *
 * Selecting an option writes to the URL via `setOverride(id)`. This
 * means:
 *   - Bookmark/share a filtered view by copying the URL.
 *   - Navigate away → next page reads global, not the override.
 *   - "Clear filter" sets the param to null, restoring global behavior.
 */
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

import { useFacilityFilter } from '../../hooks/useFacilityFilter'

interface FacilityFilterPickerProps {
  /** Optional class on the root element for caller-side layout tweaks. */
  className?: string
}

export function FacilityFilterPicker({ className = '' }: FacilityFilterPickerProps) {
  const {
    effective,
    effectiveLabel,
    options,
    showPicker,
    setOverride,
    ALL,
    isOverride,
  } = useFacilityFilter()

  const [open, setOpen] = useState(false)
  const [hovered, setHovered] = useState<string | null>(null)
  const containerRef = useRef<HTMLDivElement | null>(null)
  const triggerRef = useRef<HTMLButtonElement | null>(null)
  const menuRef = useRef<HTMLDivElement | null>(null)
  // Menu is portaled to <body> with fixed positioning so it escapes any
  // overflow/transform ancestor (e.g. .ma-tabs `overflow-x:auto`) that would
  // otherwise clip or mis-anchor an absolutely-positioned child. Without this
  // the dropdown detached from its trigger on non-overview tabs (Epic 12).
  const [menuPos, setMenuPos] = useState<{ top: number; right: number } | null>(null)

  // Position the portaled menu under the trigger, right-aligned. Recomputed
  // on open and kept in sync while open via scroll/resize listeners.
  useLayoutEffect(() => {
    if (!open) return
    const reposition = () => {
      const r = triggerRef.current?.getBoundingClientRect()
      if (!r) return
      setMenuPos({ top: r.bottom + 4, right: window.innerWidth - r.right })
    }
    reposition()
    window.addEventListener('scroll', reposition, true)
    window.addEventListener('resize', reposition)
    return () => {
      window.removeEventListener('scroll', reposition, true)
      window.removeEventListener('resize', reposition)
    }
  }, [open])

  useEffect(() => {
    if (!open) {
      setHovered(null)
      return
    }
    const onDocClick = (e: MouseEvent) => {
      const t = e.target as Node
      if (containerRef.current?.contains(t)) return
      if (menuRef.current?.contains(t)) return
      setOpen(false)
    }
    document.addEventListener('mousedown', onDocClick)
    return () => document.removeEventListener('mousedown', onDocClick)
  }, [open])

  if (!showPicker) return null

  const triggerColor = isOverride ? 'var(--accent)' : 'var(--ink)'

  return (
    <div
      ref={containerRef}
      className={className}
      style={{ position: 'relative', display: 'inline-block' }}
    >
      <button
        ref={triggerRef}
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label="Filter by facility"
        style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: 6,
          padding: '6px 10px',
          fontSize: 12,
          fontWeight: 600,
          color: triggerColor,
          background: isOverride ? 'rgba(0, 195, 180, 0.08)' : 'var(--surface-2)',
          border: `1px solid ${isOverride ? 'var(--accent)' : 'var(--hairline)'}`,
          borderRadius: 'var(--r-md, 8px)',
          cursor: 'pointer',
          whiteSpace: 'nowrap',
        }}
      >
        <FacilityIcon />
        <span>{effectiveLabel}</span>
        <Caret open={open} />
      </button>

      {open && menuPos && createPortal(
        <div
          ref={menuRef}
          role="listbox"
          aria-label="Facility scope"
          style={{
            position: 'fixed',
            top: menuPos.top,
            right: menuPos.right,
            minWidth: 220,
            maxHeight: 320,
            overflowY: 'auto',
            background: 'var(--surface-1, white)',
            border: '1px solid var(--hairline)',
            borderRadius: 'var(--r-md)',
            boxShadow: '0 12px 32px rgba(0,0,0,0.18)',
            zIndex: 4000,
            padding: 4,
          }}
        >
          {options.map((opt) => {
            const isSelected = opt.value === effective
            const isAll = opt.value === ALL
            const isHovered = hovered === opt.value
            const background = isSelected
              ? 'rgba(0,195,180,0.10)'
              : isHovered
                ? 'var(--surface-2, rgba(0,0,0,0.05))'
                : 'transparent'
            return (
              <button
                key={opt.value}
                type="button"
                role="option"
                aria-selected={isSelected}
                onMouseEnter={() => setHovered(opt.value)}
                onMouseLeave={() => setHovered((v) => (v === opt.value ? null : v))}
                onClick={() => {
                  // Clearing the URL param when picking the global value
                  // is more honest than writing the same id explicitly —
                  // a "clean URL" tells the user the view is in global mode.
                  setOverride(isSelected ? opt.value : opt.value)
                  setOpen(false)
                }}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 8,
                  width: '100%',
                  padding: '7px 10px',
                  background,
                  border: 'none',
                  borderRadius: 'var(--r-md, 6px)',
                  fontSize: 13,
                  fontWeight: isSelected ? 600 : 500,
                  color: isSelected ? 'var(--accent)' : 'var(--ink)',
                  textAlign: 'left',
                  cursor: 'pointer',
                  transition: 'background 0.12s ease',
                }}
              >
                <span
                  style={{
                    flex: 1,
                    minWidth: 0,
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}
                >
                  {opt.label}
                </span>
                {isAll && (
                  <span
                    style={{
                      fontFamily: 'var(--f-mono)',
                      fontSize: 9,
                      letterSpacing: '0.10em',
                      color: 'var(--ink-mute)',
                      textTransform: 'uppercase',
                    }}
                  >
                    aggregate
                  </span>
                )}
                {isSelected && <CheckIcon />}
              </button>
            )
          })}
        </div>,
        document.body,
      )}
    </div>
  )
}

function Caret({ open }: { open: boolean }) {
  return (
    <svg
      width="10"
      height="10"
      viewBox="0 0 12 12"
      style={{
        color: 'var(--ink-mute)',
        transform: open ? 'rotate(180deg)' : 'none',
        transition: 'transform 120ms ease',
      }}
      aria-hidden
    >
      <path
        d="M2 4l4 4 4-4"
        stroke="currentColor"
        strokeWidth="1.5"
        fill="none"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

function CheckIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 12 12" style={{ color: 'var(--accent)' }} aria-hidden>
      <path
        d="M2 6l3 3 5-6"
        stroke="currentColor"
        strokeWidth="1.8"
        fill="none"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

function FacilityIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 16 16" style={{ color: 'currentColor' }} aria-hidden>
      <path
        d="M2 14V6l6-3 6 3v8"
        stroke="currentColor"
        strokeWidth="1.5"
        fill="none"
        strokeLinejoin="round"
      />
      <path d="M6 14V9h4v5" stroke="currentColor" strokeWidth="1.5" fill="none" strokeLinejoin="round" />
    </svg>
  )
}
