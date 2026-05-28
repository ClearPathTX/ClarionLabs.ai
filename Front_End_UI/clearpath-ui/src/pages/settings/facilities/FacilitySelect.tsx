import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

/**
 * Token-driven searchable select used everywhere on the Settings →
 * Facilities workbench. Replaces the native <select> so we get:
 *
 *   - design-token styling (light + dark mode driven by `--ink`,
 *     `--surface-1/2`, `--hairline`, `--accent`)
 *   - typeahead filter (matches label, value, description)
 *   - keyboard nav (Arrow, Enter, Esc)
 *   - portal-free dropdown that closes on outside click
 *
 * Keep the surface deliberately small: a flat option list with a value,
 * label, optional description, optional disabled flag. No grouping,
 * no badges, no async — we don't need any of that here.
 */

export interface FacilitySelectOption {
  value: string
  label: string
  description?: string
  disabled?: boolean
}

interface FacilitySelectProps {
  options: FacilitySelectOption[]
  value: string
  onChange: (value: string) => void
  placeholder?: string
  // Render an explicit "(Unmapped)" entry at the top whose value === '' —
  // saves callers wiring it themselves for the very common "clear assignment"
  // case. Pass null/false to suppress.
  unmappedLabel?: string | null
  ariaLabel?: string
  disabled?: boolean
  // For very tight rows (account tables) set this to compact the trigger
  // padding/font down a notch.
  size?: 'sm' | 'md'
  // Optional id passed through to the trigger for label-for wiring.
  id?: string
  className?: string
}

export function FacilitySelect({
  options,
  value,
  onChange,
  placeholder = 'Select…',
  unmappedLabel = 'Unmapped',
  ariaLabel,
  disabled = false,
  size = 'md',
  id,
  className,
}: FacilitySelectProps) {
  const [isOpen, setIsOpen] = useState(false)
  const [search, setSearch] = useState('')
  const [highlight, setHighlight] = useState(0)

  const wrapperRef = useRef<HTMLDivElement>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const popoverRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const listRef = useRef<HTMLDivElement>(null)

  // Position of the popover, recomputed on open + on scroll/resize while open.
  const [pos, setPos] = useState<{ top: number; left: number; width: number; openUp: boolean }>({
    top: 0,
    left: 0,
    width: 0,
    openUp: false,
  })

  const updatePosition = useCallback(() => {
    const trigger = triggerRef.current
    if (!trigger) return
    const rect = trigger.getBoundingClientRect()
    const popoverHeight = 280  // approx — list maxes at 240 + search row + padding
    const spaceBelow = window.innerHeight - rect.bottom
    const openUp = spaceBelow < popoverHeight && rect.top > popoverHeight
    setPos({
      top: openUp ? rect.top - 4 : rect.bottom + 4,
      left: rect.left,
      width: rect.width,
      openUp,
    })
  }, [])

  // Prepend the "(Unmapped)" entry only when caller asked for it.
  const fullOptions: FacilitySelectOption[] = useMemo(() => {
    if (unmappedLabel == null) return options
    return [{ value: '', label: unmappedLabel }, ...options]
  }, [options, unmappedLabel])

  const selected = fullOptions.find((o) => o.value === value)

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return fullOptions
    return fullOptions.filter((o) => {
      const hay = `${o.label} ${o.value} ${o.description ?? ''}`.toLowerCase()
      return hay.includes(q)
    })
  }, [fullOptions, search])

  // Close on outside click — must check BOTH the trigger wrapper and the
  // portaled popover since they're DOM-disjoint when portaled.
  useEffect(() => {
    if (!isOpen) return
    const onDown = (e: MouseEvent) => {
      const target = e.target as Node
      if (wrapperRef.current?.contains(target)) return
      if (popoverRef.current?.contains(target)) return
      setIsOpen(false)
      setSearch('')
    }
    document.addEventListener('mousedown', onDown)
    return () => document.removeEventListener('mousedown', onDown)
  }, [isOpen])

  // Position recompute: once on open via layout effect (before paint), then
  // on scroll/resize while open. Capture phase on scroll so we catch
  // scrolling inside ancestor containers, not just window scroll.
  useLayoutEffect(() => {
    if (isOpen) updatePosition()
  }, [isOpen, updatePosition])

  useEffect(() => {
    if (!isOpen) return
    const onScrollOrResize = () => updatePosition()
    window.addEventListener('scroll', onScrollOrResize, true)
    window.addEventListener('resize', onScrollOrResize)
    return () => {
      window.removeEventListener('scroll', onScrollOrResize, true)
      window.removeEventListener('resize', onScrollOrResize)
    }
  }, [isOpen, updatePosition])

  // Scroll highlight into view
  useEffect(() => {
    if (!isOpen || !listRef.current) return
    const items = listRef.current.querySelectorAll<HTMLElement>('[data-fs-option]')
    items[highlight]?.scrollIntoView({ block: 'nearest' })
  }, [highlight, isOpen])

  // Reset highlight whenever the filtered list changes shape.
  useEffect(() => {
    setHighlight(0)
  }, [search, isOpen])

  const select = useCallback(
    (opt: FacilitySelectOption) => {
      if (opt.disabled) return
      onChange(opt.value)
      setIsOpen(false)
      setSearch('')
    },
    [onChange],
  )

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (!isOpen) {
      if (e.key === 'Enter' || e.key === 'ArrowDown' || e.key === ' ') {
        e.preventDefault()
        setIsOpen(true)
        setTimeout(() => inputRef.current?.focus(), 0)
      }
      return
    }
    switch (e.key) {
      case 'ArrowDown':
        e.preventDefault()
        setHighlight((i) => Math.min(i + 1, filtered.length - 1))
        break
      case 'ArrowUp':
        e.preventDefault()
        setHighlight((i) => Math.max(i - 1, 0))
        break
      case 'Enter':
        e.preventDefault()
        if (filtered[highlight]) select(filtered[highlight])
        break
      case 'Escape':
        e.preventDefault()
        setIsOpen(false)
        setSearch('')
        break
      case 'Tab':
        setIsOpen(false)
        setSearch('')
        break
    }
  }

  const triggerLabel = selected
    ? selected.label
    : placeholder

  return (
    <div
      ref={wrapperRef}
      className={className}
      style={{ position: 'relative', width: '100%' }}
    >
      <button
        ref={triggerRef}
        type="button"
        id={id}
        aria-haspopup="listbox"
        aria-expanded={isOpen}
        aria-label={ariaLabel}
        disabled={disabled}
        onClick={() => {
          if (disabled) return
          setIsOpen((v) => !v)
          setTimeout(() => inputRef.current?.focus(), 0)
        }}
        onKeyDown={onKeyDown}
        style={triggerStyle(size, isOpen, disabled, !!selected)}
      >
        <span
          style={{
            flex: 1,
            minWidth: 0,
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
            textAlign: 'left',
            color: selected ? 'var(--ink)' : 'var(--ink-mute)',
          }}
        >
          {triggerLabel}
        </span>
        <Caret open={isOpen} />
      </button>

      {isOpen && typeof document !== 'undefined' && createPortal(
        <div ref={popoverRef} role="listbox" style={popoverStyle(pos)}>
          <div style={searchRowStyle()}>
            <SearchIcon />
            <input
              ref={inputRef}
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={onKeyDown}
              placeholder="Type to filter…"
              autoComplete="off"
              style={{
                flex: 1,
                border: 'none',
                outline: 'none',
                background: 'transparent',
                color: 'var(--ink)',
                fontSize: 13,
                padding: 0,
              }}
            />
          </div>
          <div ref={listRef} style={listStyle()}>
            {filtered.length === 0 ? (
              <div style={emptyStyle()}>No matches</div>
            ) : (
              filtered.map((opt, idx) => {
                const isHi = idx === highlight
                const isSel = opt.value === value
                return (
                  <button
                    key={`${opt.value}-${idx}`}
                    type="button"
                    data-fs-option
                    onClick={() => select(opt)}
                    onMouseEnter={() => setHighlight(idx)}
                    disabled={opt.disabled}
                    style={optionStyle(isHi, isSel, opt.disabled)}
                  >
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div
                        style={{
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                          color: isSel ? 'var(--accent)' : 'var(--ink)',
                          fontWeight: isSel ? 600 : 500,
                        }}
                      >
                        {opt.label}
                      </div>
                      {opt.description && (
                        <div
                          style={{
                            fontSize: 11,
                            color: 'var(--ink-mute)',
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                            marginTop: 2,
                          }}
                        >
                          {opt.description}
                        </div>
                      )}
                    </div>
                    {isSel && <CheckIcon />}
                  </button>
                )
              })
            )}
          </div>
        </div>,
        document.body,
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Styles (inline, token-driven so they react to theme toggles without extra CSS)
// ---------------------------------------------------------------------------

function triggerStyle(
  size: 'sm' | 'md',
  open: boolean,
  disabled: boolean,
  hasValue: boolean,
): React.CSSProperties {
  return {
    display: 'flex',
    alignItems: 'center',
    gap: 6,
    width: '100%',
    background: 'var(--surface-2)',
    color: hasValue ? 'var(--ink)' : 'var(--ink-mute)',
    border: `1px solid ${open ? 'var(--accent)' : 'var(--hairline)'}`,
    borderRadius: 'var(--r-md, 8px)',
    padding: size === 'sm' ? '4px 8px' : '6px 10px',
    fontSize: 13,
    lineHeight: 1.3,
    cursor: disabled ? 'not-allowed' : 'pointer',
    opacity: disabled ? 0.6 : 1,
    outline: 'none',
    boxShadow: open ? '0 0 0 3px var(--accent-soft, rgba(0, 195, 180, 0.15))' : 'none',
    transition: 'border-color 120ms ease, box-shadow 120ms ease',
  }
}

function popoverStyle(pos: {
  top: number
  left: number
  width: number
  openUp: boolean
}): React.CSSProperties {
  return {
    position: 'fixed',
    top: pos.openUp ? undefined : pos.top,
    bottom: pos.openUp ? window.innerHeight - pos.top : undefined,
    left: pos.left,
    width: Math.max(pos.width, 220),
    background: 'var(--surface-1, #ffffff)',
    color: 'var(--ink)',
    border: '1px solid var(--hairline)',
    borderRadius: 'var(--r-md, 8px)',
    boxShadow: '0 12px 32px rgba(0,0,0,0.18)',
    zIndex: 10000,
    overflow: 'hidden',
  }
}

function searchRowStyle(): React.CSSProperties {
  return {
    display: 'flex',
    alignItems: 'center',
    gap: 8,
    padding: '8px 10px',
    borderBottom: '1px solid var(--hairline)',
    background: 'var(--surface-2)',
  }
}

function listStyle(): React.CSSProperties {
  return {
    maxHeight: 240,
    overflowY: 'auto',
    padding: 4,
    background: 'var(--surface-1, #ffffff)',
  }
}

function emptyStyle(): React.CSSProperties {
  return {
    padding: '12px 10px',
    fontSize: 12,
    color: 'var(--ink-mute)',
    textAlign: 'center',
  }
}

function optionStyle(
  isHighlighted: boolean,
  isSelected: boolean,
  isDisabled?: boolean,
): React.CSSProperties {
  return {
    display: 'flex',
    alignItems: 'center',
    gap: 8,
    width: '100%',
    textAlign: 'left',
    background: isHighlighted ? 'var(--surface-2)' : 'transparent',
    border: 'none',
    borderRadius: 'var(--r-md, 6px)',
    padding: '6px 8px',
    fontSize: 13,
    color: isSelected ? 'var(--accent)' : 'var(--ink)',
    cursor: isDisabled ? 'not-allowed' : 'pointer',
    opacity: isDisabled ? 0.5 : 1,
    transition: 'background-color 80ms ease',
  }
}

// ---------------------------------------------------------------------------
// Tiny inline SVGs so we don't depend on Icon's specific name registry
// ---------------------------------------------------------------------------

function Caret({ open }: { open: boolean }) {
  return (
    <svg
      width="12"
      height="12"
      viewBox="0 0 12 12"
      style={{
        flexShrink: 0,
        color: 'var(--ink-mute)',
        transform: open ? 'rotate(180deg)' : 'none',
        transition: 'transform 120ms ease',
      }}
      aria-hidden
    >
      <path d="M2 4l4 4 4-4" stroke="currentColor" strokeWidth="1.5" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function SearchIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 14 14" style={{ color: 'var(--ink-mute)', flexShrink: 0 }} aria-hidden>
      <circle cx="6" cy="6" r="4" stroke="currentColor" strokeWidth="1.5" fill="none" />
      <path d="M9 9l3 3" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  )
}

function CheckIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 12 12" style={{ color: 'var(--accent)', flexShrink: 0 }} aria-hidden>
      <path d="M2 6l3 3 5-6" stroke="currentColor" strokeWidth="1.8" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}
