/* Formatting helpers shared across all Google Ads V2 panels. */

export const fmtCurrency = (n: number): string => {
  if (!Number.isFinite(n) || n === 0) return '$0'
  if (n >= 1_000_000) return `$${(n / 1_000_000).toFixed(2)}M`
  if (n >= 10_000) return `$${(n / 1000).toFixed(1)}K`
  return `$${n.toLocaleString(undefined, { maximumFractionDigits: 0 })}`
}

export const fmtCurrencyPrecise = (n: number): string =>
  `$${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`

export const fmtCompact = (n: number): string => {
  if (!Number.isFinite(n)) return '—'
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`
  if (n >= 10_000) return `${(n / 1000).toFixed(1)}K`
  return n.toLocaleString(undefined, { maximumFractionDigits: 0 })
}

export const fmtPct = (n: number, digits = 2): string =>
  Number.isFinite(n) ? `${n.toFixed(digits)}%` : '—'

export const fmtX = (n: number, digits = 2): string =>
  Number.isFinite(n) ? `${n.toFixed(digits)}x` : '—'

export type DeltaDir = 'up' | 'down' | 'warn' | 'none'

export const dirFromDelta = (delta: number, lowerIsBetter = false): DeltaDir => {
  if (delta === 0 || !Number.isFinite(delta)) return 'none'
  const improving = lowerIsBetter ? delta < 0 : delta > 0
  return improving ? 'up' : 'down'
}

export const fmtDelta = (delta: number, unit: 'pct' | 'pp' = 'pct'): string =>
  `${Math.abs(delta).toFixed(1)}${unit === 'pp' ? 'pp' : '%'}`
