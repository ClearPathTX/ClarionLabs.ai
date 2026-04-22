import type { PropsWithChildren } from 'react'

export const MAFilters = ({ children }: PropsWithChildren) => {
  return <div className="ma-filters">{children}</div>
}

interface MASelectOption {
  value: string
  label: string
}

interface MASelectProps {
  value: string
  onChange: (v: string) => void
  options: readonly MASelectOption[] | readonly string[]
  ariaLabel?: string
}

export const MASelect = ({ value, onChange, options, ariaLabel }: MASelectProps) => {
  return (
    <select
      className="ma-pill-select"
      value={value}
      onChange={e => onChange(e.target.value)}
      aria-label={ariaLabel}
    >
      {options.map(o => {
        const v = typeof o === 'string' ? o : o.value
        const label = typeof o === 'string' ? o : o.label
        return (
          <option key={v} value={v}>
            {label}
          </option>
        )
      })}
    </select>
  )
}
