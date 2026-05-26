import { useEffect, useState } from 'react'

/**
 * Returns `value` after `delayMs` of no further changes. Standard input
 * debouncer for search boxes and other rapidly-changing inputs that drive
 * network calls. The returned value lags the latest write by `delayMs`
 * during a typing burst and catches up once the user pauses.
 *
 * Usage:
 *   const [search, setSearch] = useState('')
 *   const debouncedSearch = useDebouncedValue(search, 300)
 *   useEffect(() => { fetchData(debouncedSearch) }, [debouncedSearch])
 */
export function useDebouncedValue<T>(value: T, delayMs: number): T {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delayMs)
    return () => clearTimeout(timer)
  }, [value, delayMs])
  return debounced
}
