/**
 * chartColors — theme-aware hex resolver for Recharts and SVG charts.
 *
 * Recharts can't read CSS variables, so charts that need to flip
 * between light and dark mode have to be handed concrete hex values.
 * These constants mirror the token values in clarion-tokens.css and
 * a `useChartColors()` hook returns the right palette for the active
 * theme, re-running on theme change.
 */
import { useTheme } from '../context/ThemeContext'

export type ChartRole =
  | 'accent'    // teal — primary brand
  | 'accent2'   // rose — alert / AI signal
  | 'ok'        // success / positive
  | 'warn'      // warning / pending
  | 'crit'      // critical / lost
  | 'ink'       // primary text
  | 'inkSoft'   // secondary text
  | 'inkMute'   // tertiary text
  | 'hairline'  // grid lines / axes
  | 'surface'   // chart bg

export const CHART_COLORS_DARK: Record<ChartRole, string> = {
  accent:   '#00c3b4',
  accent2:  '#ff4789',
  ok:       '#34d29a',
  warn:     '#ffb047',
  crit:     '#ff3b3b',
  ink:      '#ffffff',
  inkSoft:  'rgba(240, 246, 255, 0.68)',
  inkMute:  'rgba(240, 246, 255, 0.38)',
  hairline: 'rgba(255, 255, 255, 0.14)',
  surface:  '#1c2e4a',
}

export const CHART_COLORS_LIGHT: Record<ChartRole, string> = {
  accent:   '#00c3b4',
  accent2:  '#e01766',
  ok:       '#0e8c52',
  warn:     '#b86a00',
  crit:     '#d61f1f',
  ink:      '#0c1a2a',
  inkSoft:  'rgba(12, 26, 42, 0.68)',
  inkMute:  'rgba(12, 26, 42, 0.40)',
  hairline: 'rgba(12, 26, 42, 0.18)',
  surface:  '#ffffff',
}

/** Hook: returns the chart palette for the active theme. */
export function useChartColors(): Record<ChartRole, string> {
  const { theme } = useTheme()
  return theme === 'light' ? CHART_COLORS_LIGHT : CHART_COLORS_DARK
}

/** Categorical palette for multi-series charts (donuts, stacked bars, lines).
 *  Preserves the legacy ordering so chart legends keep their meaning, but
 *  resolves through theme-aware roles. */
export function useCategoricalChartPalette(): string[] {
  const c = useChartColors()
  return [
    c.accent,    // teal
    c.ok,        // green
    c.warn,      // amber
    c.crit,      // red
    c.accent2,   // rose
    c.inkSoft,   // neutral
    c.inkMute,   // neutral muted
    c.accent,    // teal (cycles back)
  ]
}
