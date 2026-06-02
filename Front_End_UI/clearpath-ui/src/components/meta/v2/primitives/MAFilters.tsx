import type { PropsWithChildren } from 'react'
import { FilterSelect, type FilterSelectOption } from '../../../ui/FilterSelect'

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
  // Normalize the string-or-object option forms into the shape FilterSelect
  // expects, then defer to the shared design-system dropdown so the open
  // popup matches the rest of the app (was a native <select> with an
  // OS-rendered popup on Windows).
  const normalized: FilterSelectOption[] = options.map(o =>
    typeof o === 'string' ? { value: o, label: o } : { value: o.value, label: o.label },
  )
  return (
    <FilterSelect
      value={value}
      onChange={onChange}
      options={normalized}
      ariaLabel={ariaLabel}
    />
  )
}
