import React from 'react'
import { ChevronRight, ChevronLeft, ChevronsRight, ChevronsLeft } from 'lucide-react'
import type { EnumOption } from '../../constants/leadEnums'

interface DualListboxProps {
  options: EnumOption[]
  value: string[]
  onChange: (next: string[]) => void
  availableLabel?: string
  chosenLabel?: string
  height?: number
}

/**
 * Salesforce-parity dual-listbox (Available | Chosen) with chevron controls.
 * Used for Qualifying Factors in the New Lead modal.
 */
const DualListbox: React.FC<DualListboxProps> = ({
  options,
  value,
  onChange,
  availableLabel = 'Available',
  chosenLabel = 'Chosen',
  height,
}) => {
  const [selectedAvailable, setSelectedAvailable] = React.useState<string[]>([])
  const [selectedChosen, setSelectedChosen] = React.useState<string[]>([])

  const available = options.filter((o) => !value.includes(o.value))
  const chosen = options.filter((o) => value.includes(o.value))

  const moveRight = () => {
    if (!selectedAvailable.length) return
    onChange([...value, ...selectedAvailable])
    setSelectedAvailable([])
  }
  const moveLeft = () => {
    if (!selectedChosen.length) return
    onChange(value.filter((v) => !selectedChosen.includes(v)))
    setSelectedChosen([])
  }
  const moveAllRight = () => {
    onChange(options.map((o) => o.value))
    setSelectedAvailable([])
  }
  const moveAllLeft = () => {
    onChange([])
    setSelectedChosen([])
  }

  const resolvedHeight = height ?? (typeof window !== 'undefined' && window.innerHeight < 700 ? 120 : 180)

  const listClass =
    'w-full bg-(--surface-2) border border-(--hairline-2) rounded-lg overflow-y-auto text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50'

  return (
    <div className="flex items-stretch gap-3">
      {/* Available */}
      <div className="flex-1">
        <div className="text-xs text-(--ink-soft) mb-1">{availableLabel}</div>
        <select
          multiple
          value={selectedAvailable}
          onChange={(e) =>
            setSelectedAvailable(Array.from(e.target.selectedOptions).map((o) => o.value))
          }
          onDoubleClick={moveRight}
          className={listClass}
          style={{ height: resolvedHeight }}
        >
          {available.map((o) => (
            <option key={o.value} value={o.value} className="px-2 py-1">
              {o.label}
            </option>
          ))}
        </select>
      </div>

      {/* Controls */}
      <div className="flex flex-col justify-center gap-2">
        <button
          type="button"
          onClick={moveAllRight}
          disabled={!available.length}
          className="p-1.5 rounded bg-(--surface-3) hover:bg-(--surface-3) disabled:opacity-30 text-(--ink-soft)"
          title="Move all to Chosen"
        >
          <ChevronsRight className="h-4 w-4" />
        </button>
        <button
          type="button"
          onClick={moveRight}
          disabled={!selectedAvailable.length}
          className="p-1.5 rounded bg-(--surface-3) hover:bg-(--surface-3) disabled:opacity-30 text-(--ink-soft)"
          title="Move selected to Chosen"
        >
          <ChevronRight className="h-4 w-4" />
        </button>
        <button
          type="button"
          onClick={moveLeft}
          disabled={!selectedChosen.length}
          className="p-1.5 rounded bg-(--surface-3) hover:bg-(--surface-3) disabled:opacity-30 text-(--ink-soft)"
          title="Move selected to Available"
        >
          <ChevronLeft className="h-4 w-4" />
        </button>
        <button
          type="button"
          onClick={moveAllLeft}
          disabled={!chosen.length}
          className="p-1.5 rounded bg-(--surface-3) hover:bg-(--surface-3) disabled:opacity-30 text-(--ink-soft)"
          title="Move all to Available"
        >
          <ChevronsLeft className="h-4 w-4" />
        </button>
      </div>

      {/* Chosen */}
      <div className="flex-1">
        <div className="text-xs text-(--ink-soft) mb-1">{chosenLabel}</div>
        <select
          multiple
          value={selectedChosen}
          onChange={(e) =>
            setSelectedChosen(Array.from(e.target.selectedOptions).map((o) => o.value))
          }
          onDoubleClick={moveLeft}
          className={listClass}
          style={{ height: resolvedHeight }}
        >
          {chosen.map((o) => (
            <option key={o.value} value={o.value} className="px-2 py-1">
              {o.label}
            </option>
          ))}
        </select>
      </div>
    </div>
  )
}

export default DualListbox
