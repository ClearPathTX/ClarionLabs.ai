import { useEffect, useMemo, useRef, useState } from 'react'
import { McIcon } from './McIcon'

/* ============================================================
 * McSearchPalette — Cmd/Ctrl-K command palette
 * ------------------------------------------------------------
 * Triggered by header search bar or ⌘K binding from parent.
 * Substring filter across title + description + category.
 * Keyboard: ArrowUp/Down (wrap), Enter (select), Escape (close).
 * ============================================================ */

export interface McSearchEntry {
  id: string
  title: string
  description?: string
  category?: string
  icon: string
  path: string
}

export interface McSearchPaletteProps {
  isOpen: boolean
  onClose: () => void
  /** Searchable entries (typically the visible modules + categories). */
  entries: McSearchEntry[]
  /** Called when the user picks a result (Enter or click). */
  onSelect: (entry: McSearchEntry) => void
}

export function McSearchPalette({
  isOpen,
  onClose,
  entries,
  onSelect,
}: McSearchPaletteProps) {
  const [query, setQuery] = useState('')
  const [highlighted, setHighlighted] = useState(0)
  const inputRef = useRef<HTMLInputElement | null>(null)

  // Reset state + focus input on open.
  useEffect(() => {
    if (isOpen) {
      setQuery('')
      setHighlighted(0)
      // Small delay so the element is in the DOM and focusable.
      requestAnimationFrame(() => {
        inputRef.current?.focus()
      })
    }
  }, [isOpen])

  // Global Escape handler so closing works even if input loses focus.
  useEffect(() => {
    if (!isOpen) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        onClose()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [isOpen, onClose])

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return entries
    return entries.filter((e) => {
      const haystack = [e.title, e.description ?? '', e.category ?? '']
        .join(' ')
        .toLowerCase()
      return haystack.includes(q)
    })
  }, [entries, query])

  // Clamp highlighted index when filtered list shrinks.
  useEffect(() => {
    if (highlighted >= filtered.length) {
      setHighlighted(filtered.length > 0 ? 0 : 0)
    }
  }, [filtered.length, highlighted])

  if (!isOpen) return null

  const handleInputKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      if (filtered.length === 0) return
      setHighlighted((h) => (h + 1) % filtered.length)
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      if (filtered.length === 0) return
      setHighlighted((h) => (h - 1 + filtered.length) % filtered.length)
    } else if (e.key === 'Enter') {
      e.preventDefault()
      const pick = filtered[highlighted]
      if (pick) {
        onSelect(pick)
        onClose()
      }
    } else if (e.key === 'Escape') {
      e.preventDefault()
      onClose()
    }
  }

  const handleBackdropClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if (e.target === e.currentTarget) {
      onClose()
    }
  }

  return (
    <div
      onClick={handleBackdropClick}
      style={{
        position: 'fixed',
        inset: 0,
        background: 'rgba(10,22,40,0.65)',
        backdropFilter: 'blur(8px)',
        WebkitBackdropFilter: 'blur(8px)',
        zIndex: 9998,
        display: 'flex',
        justifyContent: 'center',
        alignItems: 'flex-start',
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Search palette"
        style={{
          marginTop: '15vh',
          width: '100%',
          maxWidth: 640,
          background: 'var(--surface)',
          border: '1px solid var(--hairline)',
          borderRadius: 'var(--r-card)',
          padding: 0,
          boxShadow: 'var(--shadow-lg)',
          overflow: 'hidden',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 12,
            padding: '18px 22px',
            borderBottom: '1px solid var(--hairline)',
          }}
        >
          <McIcon name="search" size={18} style={{ color: 'var(--ink-mute)' }} />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value)
              setHighlighted(0)
            }}
            onKeyDown={handleInputKeyDown}
            placeholder="Search modules, clients, anomalies…"
            autoFocus
            style={{
              flex: 1,
              background: 'transparent',
              border: 'none',
              outline: 'none',
              color: 'var(--ink)',
              fontSize: 15,
              padding: 0,
            }}
          />
        </div>

        <div style={{ maxHeight: '50vh', overflowY: 'auto' }}>
          {filtered.length === 0 ? (
            <div
              style={{
                padding: '24px 22px',
                color: 'var(--ink-mute)',
                fontSize: 14,
              }}
            >
              No results.
            </div>
          ) : (
            filtered.map((entry, idx) => {
              const isActive = idx === highlighted
              return (
                <button
                  key={entry.id}
                  type="button"
                  className="mc-search-result"
                  onClick={() => {
                    onSelect(entry)
                    onClose()
                  }}
                  onMouseEnter={() => setHighlighted(idx)}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 12,
                    width: '100%',
                    padding: '12px 22px',
                    textAlign: 'left',
                    background: isActive ? 'var(--surface-2)' : 'transparent',
                    border: 'none',
                    borderLeft: isActive
                      ? '3px solid var(--accent)'
                      : '3px solid transparent',
                    color: 'var(--ink)',
                    cursor: 'pointer',
                    fontFamily: 'inherit',
                  }}
                >
                  <div
                    className="mc-search-result-ic"
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      width: 28,
                      height: 28,
                      flexShrink: 0,
                    }}
                  >
                    <McIcon name={entry.icon} size={18} style={{ color: 'var(--accent)' }} />
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', minWidth: 0 }}>
                    <span style={{ fontSize: 14, fontWeight: 500 }}>{entry.title}</span>
                    {entry.category && (
                      <span
                        style={{
                          fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
                          fontSize: 11,
                          textTransform: 'uppercase',
                          letterSpacing: '0.04em',
                          color: 'var(--ink-mute)',
                        }}
                      >
                        {entry.category}
                      </span>
                    )}
                  </div>
                </button>
              )
            })
          )}
        </div>
      </div>
    </div>
  )
}

export default McSearchPalette
