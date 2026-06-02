/**
 * FilterSelect — design-system dropdown for dashboard filter bars.
 *
 * Thin adapter over the Radix-based `SimpleSelect` (components/ui/Select.tsx)
 * so the Google / Meta / CTM filter bars share one themed dropdown instead of
 * native <select> elements (whose open popup the OS renders unstyled on
 * Windows). Radix portals + renders the listbox itself, so the popup matches
 * the design system on every platform.
 *
 * Why an adapter instead of using SimpleSelect directly:
 *   - Radix `Select.Item` throws on an empty/falsy `value`, but every filter
 *     bar uses `value=""` for its "All accounts" / "All campaigns" /
 *     "All statuses" sentinel. This wrapper maps `""` ⇄ an internal
 *     `__all__` token at the boundary so call sites keep using `""`.
 *   - Defaults to the `compact` trigger variant + a min-width that suits a
 *     horizontal filter row.
 */
import { SimpleSelect } from './Select'

/** Internal stand-in for the empty-string "all" sentinel that Radix rejects. */
const ALL_TOKEN = '__all__'

export interface FilterSelectOption {
  value: string
  label: string
}

interface FilterSelectProps {
  /** Current value. Empty string is the conventional "all" sentinel. */
  value: string
  /** Fires with the raw value ('' for the all/sentinel option). */
  onChange: (value: string) => void
  options: readonly FilterSelectOption[]
  /** Shown on the trigger when value is '' and no matching option label. */
  placeholder?: string
  ariaLabel?: string
  className?: string
  disabled?: boolean
  variant?: 'default' | 'compact' | 'minimal'
}

export function FilterSelect({
  value,
  onChange,
  options,
  placeholder,
  ariaLabel,
  className,
  disabled,
  variant = 'compact',
}: FilterSelectProps) {
  // Map the caller's '' sentinel to the internal token so Radix accepts it.
  const mapped = options.map((o) => ({
    value: o.value === '' ? ALL_TOKEN : o.value,
    label: o.label,
  }))
  const selected = value === '' ? ALL_TOKEN : value

  return (
    <span aria-label={ariaLabel} style={{ display: 'inline-flex' }}>
      <SimpleSelect
        value={selected}
        onValueChange={(v) => onChange(v === ALL_TOKEN ? '' : v)}
        options={mapped}
        placeholder={placeholder}
        className={className}
        disabled={disabled}
        variant={variant}
      />
    </span>
  )
}
