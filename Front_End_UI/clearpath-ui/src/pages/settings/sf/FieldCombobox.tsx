import { useEffect, useMemo, useRef, useState } from 'react'
import { Icon } from '../Icon'
import type { SalesforceFieldOut } from '../../../services/saasApi'

interface Props {
  /** Currently-selected field id (string form for the option value). Empty = unmapped. */
  value: string
  /** Full pool of options for this concept. Will be grouped Standard / Custom / Required. */
  options: SalesforceFieldOut[]
  /** Whether the concept this combobox belongs to is required. Used to surface "Required" group. */
  conceptRequired?: boolean
  onChange: (fieldId: string) => void
  /** aria-label */
  ariaLabel?: string
  /** Whether the auto-detected mapping label should appear on the selected row. */
  autoDetected?: boolean
}

interface OptionRow {
  field: SalesforceFieldOut
  bucket: 'Required' | 'Standard' | 'Custom'
}

const labelFor = (f: SalesforceFieldOut) => f.field_label || f.field_api_name

/**
 * Searchable, grouped Salesforce-field picker.
 *
 * Replaces the native `<select>` whose 200+ option list takes over the
 * page on long orgs. Groups options into "Required / Standard / Custom"
 * with a live search filter. Closes on outside-click and Esc.
 */
export function FieldCombobox({
  value,
  options,
  conceptRequired,
  onChange,
  ariaLabel,
  autoDetected,
}: Props) {
  const [open, setOpen] = useState(false)
  const [filter, setFilter] = useState('')
  const [activeIndex, setActiveIndex] = useState(0)
  const rootRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  const selected = useMemo(
    () => options.find((f) => String(f.id) === value) || null,
    [options, value],
  )

  // Build grouped list once per (options, filter). Required group only
  // appears when the concept itself is required (we hoist required fields
  // up so users see the recommended match first).
  const flatGroups = useMemo<{ bucket: OptionRow['bucket']; rows: OptionRow[] }[]>(() => {
    const q = filter.trim().toLowerCase()
    const filtered = !q
      ? options
      : options.filter((f) => {
          const lab = (f.field_label || '').toLowerCase()
          const api = f.field_api_name.toLowerCase()
          return lab.includes(q) || api.includes(q)
        })

    const required: OptionRow[] = []
    const standard: OptionRow[] = []
    const custom: OptionRow[] = []
    for (const f of filtered) {
      if (conceptRequired && f.is_required) required.push({ field: f, bucket: 'Required' })
      else if (f.is_custom) custom.push({ field: f, bucket: 'Custom' })
      else standard.push({ field: f, bucket: 'Standard' })
    }

    const buckets: { bucket: OptionRow['bucket']; rows: OptionRow[] }[] = []
    if (required.length) buckets.push({ bucket: 'Required', rows: required })
    if (standard.length) buckets.push({ bucket: 'Standard', rows: standard })
    if (custom.length) buckets.push({ bucket: 'Custom', rows: custom })
    return buckets
  }, [options, filter, conceptRequired])

  // Flat list of just the rows in render order — used for keyboard nav.
  const flatRows = useMemo(
    () => flatGroups.flatMap((g) => g.rows),
    [flatGroups],
  )

  // Reset active index on open + on filter change.
  useEffect(() => { setActiveIndex(0) }, [filter, open])

  // Focus the input on open.
  useEffect(() => {
    if (open && inputRef.current) inputRef.current.focus()
  }, [open])

  // Outside-click + Esc to close.
  useEffect(() => {
    if (!open) return
    const onDocClick = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onDocClick)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDocClick)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  const handlePick = (f: SalesforceFieldOut) => {
    onChange(String(f.id))
    setOpen(false)
    setFilter('')
  }

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setActiveIndex((i) => Math.min(i + 1, Math.max(0, flatRows.length - 1)))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActiveIndex((i) => Math.max(0, i - 1))
    } else if (e.key === 'Enter') {
      e.preventDefault()
      const row = flatRows[activeIndex]
      if (row) handlePick(row.field)
    }
  }

  const isUnmapped = !selected

  return (
    <div ref={rootRef} className="cb-root">
      <button
        type="button"
        className={`cb-trigger${isUnmapped ? ' unmapped' : ''}${selected?.is_custom ? ' custom' : ''}`}
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={ariaLabel}
      >
        <span className="cb-trigger-label">
          {selected
            ? <>
                {labelFor(selected)}
                {selected.is_custom && <span className="cb-trigger-pill custom">Custom</span>}
                {autoDetected && <span className="cb-trigger-pill auto">Auto</span>}
              </>
            : <span style={{ color: 'var(--ink-mute)' }}>— Select a field —</span>}
        </span>
        <Icon name={open ? 'chevron' : 'chevron_d'} size={13} />
      </button>

      {open && (
        <div className="cb-pop" role="listbox" onKeyDown={handleKeyDown} tabIndex={-1}>
          <div className="cb-search">
            <Icon name="search" size={14} />
            <input
              ref={inputRef}
              type="text"
              placeholder="Search fields…"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              onKeyDown={handleKeyDown}
              aria-label="Search Salesforce fields"
            />
            {filter && (
              <button type="button" className="cb-search-clear" onClick={() => setFilter('')} aria-label="Clear search">
                <Icon name="x" size={11} />
              </button>
            )}
          </div>

          <div className="cb-list">
            {flatRows.length === 0 ? (
              <div className="cb-empty">No matching fields.</div>
            ) : (
              flatGroups.map((g) => (
                <div key={g.bucket} className="cb-group">
                  <div className="cb-group-head">{g.bucket}</div>
                  {g.rows.map((r) => {
                    const flatIdx = flatRows.findIndex((x) => x.field.id === r.field.id)
                    const isSelected = String(r.field.id) === value
                    const isActive = flatIdx === activeIndex
                    return (
                      <button
                        key={r.field.id}
                        type="button"
                        className={`cb-opt${isSelected ? ' selected' : ''}${isActive ? ' active' : ''}`}
                        onClick={() => handlePick(r.field)}
                        onMouseEnter={() => setActiveIndex(flatIdx)}
                        role="option"
                        aria-selected={isSelected}
                      >
                        <span className="cb-opt-label">{labelFor(r.field)}</span>
                        <span className="cb-opt-api">{r.field.field_api_name}</span>
                        {r.field.is_custom && <span className="cb-opt-tag custom">Custom</span>}
                        {isSelected && <Icon name="check" size={12} />}
                      </button>
                    )
                  })}
                </div>
              ))
            )}
          </div>

          {selected && (
            <div className="cb-foot">
              <button
                type="button"
                className="cb-foot-clear"
                onClick={() => { onChange(''); setOpen(false); setFilter('') }}
              >
                Clear mapping
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
