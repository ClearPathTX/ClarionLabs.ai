/**
 * Maps a resolved KPI benchmark band (from the backend's kpi_baselines
 * `classify()` — Epic 12) to a design-token color for dashboard tile accents.
 *
 * The backend attaches a `band` to each bandable KPI value, resolved against
 * the org/facility's custom benchmarks (or the global default when none set).
 * Tiles for metrics with no baseline get `band === null/undefined` and should
 * keep their existing accent.
 */
export type BenchmarkBand = 'excellent' | 'good' | 'review' | 'action'

/**
 * Token for a band, or `undefined` when there's no band (caller falls back to
 * its own default accent). excellent/good → ok, review → warn, action → crit.
 */
export function bandAccent(band?: string | null): string | undefined {
  switch (band) {
    case 'excellent':
    case 'good':
      return 'var(--ok)'
    case 'review':
      return 'var(--warn)'
    case 'action':
      return 'var(--crit)'
    default:
      return undefined
  }
}

/** Short human label for a band, for tooltips/aria. */
export function bandLabel(band?: string | null): string | undefined {
  switch (band) {
    case 'excellent': return 'Excellent vs your benchmark'
    case 'good': return 'Good vs your benchmark'
    case 'review': return 'Worth reviewing vs your benchmark'
    case 'action': return 'Action needed vs your benchmark'
    default: return undefined
  }
}
