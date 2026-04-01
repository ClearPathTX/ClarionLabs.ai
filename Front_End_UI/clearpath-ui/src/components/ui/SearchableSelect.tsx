import { useState, useRef, useEffect, useCallback } from 'react'
import { ChevronDown, X, Search } from 'lucide-react'
import { cn } from '../../lib/utils'

export interface SearchableSelectOption {
  value: string
  label: string
  description?: string
  group?: string
  badge?: string
}

interface SearchableSelectProps {
  options: SearchableSelectOption[]
  value: string
  onChange: (value: string) => void
  placeholder?: string
  className?: string
  disabled?: boolean
  clearable?: boolean
}

export const SearchableSelect = ({
  options,
  value,
  onChange,
  placeholder = 'Search and select...',
  className,
  disabled = false,
  clearable = true,
}: SearchableSelectProps) => {
  const [isOpen, setIsOpen] = useState(false)
  const [search, setSearch] = useState('')
  const [highlightIndex, setHighlightIndex] = useState(0)
  const containerRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const listRef = useRef<HTMLDivElement>(null)

  const selectedOption = options.find((o) => o.value === value)

  const filtered = search
    ? options.filter(
        (o) =>
          o.label.toLowerCase().includes(search.toLowerCase()) ||
          o.value.toLowerCase().includes(search.toLowerCase()) ||
          (o.description && o.description.toLowerCase().includes(search.toLowerCase()))
      )
    : options

  // Group filtered options
  const groups = new Map<string, SearchableSelectOption[]>()
  for (const opt of filtered) {
    const g = opt.group || ''
    if (!groups.has(g)) groups.set(g, [])
    groups.get(g)!.push(opt)
  }

  const flatFiltered = filtered

  // Close on outside click
  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setIsOpen(false)
        setSearch('')
      }
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [])

  // Scroll highlighted into view
  useEffect(() => {
    if (!isOpen || !listRef.current) return
    const items = listRef.current.querySelectorAll('[data-option]')
    items[highlightIndex]?.scrollIntoView({ block: 'nearest' })
  }, [highlightIndex, isOpen])

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      if (!isOpen) {
        if (e.key === 'Enter' || e.key === 'ArrowDown' || e.key === ' ') {
          e.preventDefault()
          setIsOpen(true)
        }
        return
      }

      switch (e.key) {
        case 'ArrowDown':
          e.preventDefault()
          setHighlightIndex((i) => Math.min(i + 1, flatFiltered.length - 1))
          break
        case 'ArrowUp':
          e.preventDefault()
          setHighlightIndex((i) => Math.max(i - 1, 0))
          break
        case 'Enter':
          e.preventDefault()
          if (flatFiltered[highlightIndex]) {
            onChange(flatFiltered[highlightIndex].value)
            setIsOpen(false)
            setSearch('')
          }
          break
        case 'Escape':
          setIsOpen(false)
          setSearch('')
          break
      }
    },
    [isOpen, flatFiltered, highlightIndex, onChange]
  )

  const handleSelect = (val: string) => {
    onChange(val)
    setIsOpen(false)
    setSearch('')
  }

  const handleClear = (e: React.MouseEvent) => {
    e.stopPropagation()
    onChange('')
    setSearch('')
  }

  return (
    <div ref={containerRef} className={cn('relative', className)}>
      {/* Trigger */}
      <button
        type="button"
        disabled={disabled}
        onClick={() => {
          if (!disabled) {
            setIsOpen(!isOpen)
            setHighlightIndex(0)
            setTimeout(() => inputRef.current?.focus(), 0)
          }
        }}
        className={cn(
          'flex w-full items-center justify-between gap-2 rounded-xl border px-4 py-2.5 text-sm transition-all',
          'bg-navy-900/50 border-navy-500/40',
          'hover:border-navy-400 focus:border-cyan-500/50 focus:outline-none focus:ring-2 focus:ring-cyan-500/20',
          'disabled:cursor-not-allowed disabled:opacity-50',
          isOpen && 'border-cyan-500/50 ring-2 ring-cyan-500/20'
        )}
      >
        <span className={cn('truncate', !selectedOption && 'text-gray-500')}>
          {selectedOption ? (
            <span className="flex items-center gap-2">
              <span className="text-white">{selectedOption.label}</span>
              {selectedOption.badge && (
                <span className="text-[10px] px-1.5 py-0.5 rounded bg-cyan-500/20 text-cyan-300">
                  {selectedOption.badge}
                </span>
              )}
            </span>
          ) : (
            placeholder
          )}
        </span>
        <div className="flex items-center gap-1 shrink-0">
          {clearable && value && !disabled && (
            <span
              role="button"
              tabIndex={-1}
              onClick={handleClear}
              className="p-0.5 rounded hover:bg-navy-700 text-gray-400 hover:text-white transition-colors"
            >
              <X className="h-3.5 w-3.5" />
            </span>
          )}
          <ChevronDown className={cn('h-4 w-4 opacity-50 transition-transform', isOpen && 'rotate-180')} />
        </div>
      </button>

      {/* Dropdown */}
      {isOpen && (
        <div
          className={cn(
            'absolute z-[9999] mt-1 w-full min-w-[16rem] overflow-hidden rounded-xl border',
            'border-navy-600 shadow-xl shadow-black/50'
          )}
          style={{ backgroundColor: '#0c1726' }}
        >
          {/* Search input */}
          <div className="flex items-center gap-2 px-3 py-2 border-b border-navy-600/50">
            <Search className="h-4 w-4 text-gray-500 shrink-0" />
            <input
              ref={inputRef}
              type="text"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value)
                setHighlightIndex(0)
              }}
              onKeyDown={handleKeyDown}
              placeholder="Type to search..."
              className="w-full bg-transparent text-sm text-white placeholder-gray-500 outline-none"
              autoComplete="off"
            />
          </div>

          {/* Options list */}
          <div ref={listRef} className="max-h-64 overflow-y-auto p-1">
            {flatFiltered.length === 0 ? (
              <div className="px-3 py-4 text-sm text-gray-500 text-center">No matches found</div>
            ) : (
              Array.from(groups.entries()).map(([groupName, groupOptions]) => (
                <div key={groupName}>
                  {groupName && (
                    <div className="px-3 py-1.5 text-[11px] font-semibold text-gray-500 uppercase tracking-wider">
                      {groupName}
                    </div>
                  )}
                  {groupOptions.map((opt) => {
                    const idx = flatFiltered.indexOf(opt)
                    const isHighlighted = idx === highlightIndex
                    const isSelected = opt.value === value

                    return (
                      <button
                        key={opt.value}
                        type="button"
                        data-option
                        onClick={() => handleSelect(opt.value)}
                        onMouseEnter={() => setHighlightIndex(idx)}
                        className={cn(
                          'flex w-full items-start gap-2 rounded-lg px-3 py-2 text-left text-sm transition-colors',
                          'text-gray-200',
                          isHighlighted && 'bg-navy-700 text-white',
                          isSelected && 'text-cyan-300'
                        )}
                      >
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="truncate">{opt.label}</span>
                            {opt.badge && (
                              <span className="text-[10px] px-1.5 py-0.5 rounded bg-cyan-500/20 text-cyan-300 shrink-0">
                                {opt.badge}
                              </span>
                            )}
                          </div>
                          {opt.description && (
                            <div className="text-xs text-gray-500 truncate mt-0.5">{opt.description}</div>
                          )}
                        </div>
                        {isSelected && (
                          <span className="text-cyan-400 shrink-0 mt-0.5">✓</span>
                        )}
                      </button>
                    )
                  })}
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  )
}
