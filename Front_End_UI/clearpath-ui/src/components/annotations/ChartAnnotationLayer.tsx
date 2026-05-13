/**
 * Phase 8 Track B1 — chart annotation overlay layer.
 *
 * Pure render component. Composes Recharts <ReferenceLine> /
 * <ReferenceArea> primitives from a list of ChartAnnotation rows so
 * ChartBlockView (Recharts LineChart/BarChart/AreaChart) can render
 * operator-marked events ("budget paused 5/15", "Phoenix campaign
 * launched 4/01") inline with the trend.
 *
 * Recharts collects ReferenceLine/Area children of the parent chart
 * during its layout pass — so this component MUST be rendered as a
 * direct child of <LineChart>/<BarChart>/<AreaChart>, not wrapped in
 * any extra DOM node, or Recharts will silently ignore it.
 *
 * Single-point annotations (`ends_at == null`) → vertical dotted
 * <ReferenceLine> tinted by the category palette.
 * Range annotations (`ends_at != null`) → translucent shaded band
 * via <ReferenceArea> at 8% category-color opacity.
 *
 * The category color palette is the closed semantic palette agreed
 * for Phase 8. The 6 hex values do NOT come from the design tokens
 * because there's no token for "operational event severity" — they
 * are intentionally local. Anywhere else in the codebase that wants
 * to draw a category badge MUST import CATEGORY_COLOR / CATEGORY_ICON
 * from this file rather than re-typing the literals.
 */
import type { ComponentType, ReactElement } from 'react'
import { Fragment } from 'react'
import { ReferenceLine, ReferenceArea } from 'recharts'
import {
  Rocket,
  DollarSign,
  Pause,
  AlertTriangle,
  UserCog,
  Bookmark,
} from 'lucide-react'
import type {
  ChartAnnotation,
  AnnotationCategory,
} from '../../services/chartAnnotationsApi'


/** Closed semantic palette for the 6 annotation categories. Keep in
 *  lockstep with the backend enum and the AnnotationEditorModal radio
 *  chips — these hex values are the single source of truth. */
export const CATEGORY_COLOR: Record<AnnotationCategory, string> = {
  campaign_launch: '#3b82f6',
  budget_change: '#f59e0b',
  pause: '#ef4444',
  site_event: '#a855f7',
  client_change: '#14b8a6',
  other: '#9ca3af',
}


/** Lucide icon component per category. Rendered at 12px in the
 *  top-axis marker dot for single-point annotations and at 14px in
 *  the AnnotationPopover header. */
export const CATEGORY_ICON: Record<
  AnnotationCategory,
  ComponentType<{ size?: number; color?: string }>
> = {
  campaign_launch: Rocket,
  budget_change: DollarSign,
  pause: Pause,
  site_event: AlertTriangle,
  client_change: UserCog,
  other: Bookmark,
}


/** Human-readable label for each category. Used by the popover and the
 *  editor radio chips. */
export const CATEGORY_LABEL: Record<AnnotationCategory, string> = {
  campaign_launch: 'Campaign launch',
  budget_change: 'Budget change',
  pause: 'Pause',
  site_event: 'Site event',
  client_change: 'Client change',
  other: 'Other',
}


export interface ChartAnnotationLayerProps {
  annotations: ChartAnnotation[]
  /** The chart's XAxis dataKey — usually `'x'` since ChartBlockView
   *  merges series under that key. The annotation's `starts_at` /
   *  `ends_at` ISO strings get passed straight through to the
   *  ReferenceLine/Area `x` / `x1` / `x2` props; Recharts then matches
   *  by string equality against rows in the chart data. */
  xKey?: string
  onAnnotationClick: (a: ChartAnnotation) => void
  /** Fired when the user clicks a cluster marker (>=2 annotations
   *  collapsed into one badge). Parent should open a list popover. */
  onClusterClick?: (cluster: ChartAnnotation[]) => void
}


// Day 5 redesign: clustering, chip labels, and category-prioritized
// cluster colors moved to ChartAnnotationMarginStrip (HTML-side).
// This file now only emits the in-chart connector primitives — thin
// dotted lines and translucent range bands. The previous
// makeLineLabel / makeAreaLabel / makeClusterLabel helpers and the
// in-SVG clusterAnnotations() bucketing live in git history (see
// commit ea1676d1's predecessor edits) if we ever need to revive an
// SVG-side label path.


/** Coerce an annotation's ISO timestamp (e.g. `"2026-04-29T04:00:00.000Z"`)
 *  to the bare naive-ISO format the chart data uses (e.g.
 *  `"2026-04-29T00:00:00"`). Without this normalization Recharts can't
 *  match the annotation against any data row by string equality, falls
 *  back to numeric coercion, and emits NaN for the rect/text x/width
 *  attributes (visible as "Received NaN for the `x` attribute" warnings
 *  in the console).
 *
 *  Logic: parse the timestamp, take the UTC date portion, anchor to
 *  midnight, and format as `YYYY-MM-DDT00:00:00`. We use UTC components
 *  to avoid timezone shifts pushing the annotation off the intended
 *  calendar day. */
function toChartXKey(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso // fall through; Recharts will warn
  const y = d.getUTCFullYear()
  const m = String(d.getUTCMonth() + 1).padStart(2, '0')
  const day = String(d.getUTCDate()).padStart(2, '0')
  return `${y}-${m}-${day}T00:00:00`
}


export function ChartAnnotationLayer({
  annotations,
  xKey: _xKey = 'x',
  onAnnotationClick: _onAnnotationClick,
  onClusterClick: _onClusterClick,
}: ChartAnnotationLayerProps): ReactElement | null {
  // _xKey is currently unused but kept in the public API: Recharts
  // matches ReferenceLine `x` against the parent chart's XAxis dataKey
  // automatically, so we don't need to thread it. Keeping the prop
  // documents the assumption and future-proofs against axis renames.
  void _xKey
  // Day 5 redesign: chip labels and cluster badges moved OUT of the
  // SVG and into ChartAnnotationMarginStrip (HTML siblings of the
  // chart). This layer now only emits the in-chart "connector" — thin
  // vertical lines (or translucent bands for ranges) showing WHERE on
  // the timeline each annotation lives. The chip in the margin is the
  // clickable affordance; we no-op the click props here.
  void _onAnnotationClick
  void _onClusterClick
  if (!annotations || annotations.length === 0) return null

  return (
    <Fragment>
      {annotations.map((annotation) => {
        const color = CATEGORY_COLOR[annotation.category] ?? CATEGORY_COLOR.other
        if (annotation.ends_at == null) {
          // Single point — thin DOTTED vertical line. Just a visual
          // tick connecting the in-chart timeline to the chip above.
          // No label; the chip in the margin strip carries that.
          return (
            <ReferenceLine
              key={`ann-line-${annotation.id}`}
              x={toChartXKey(annotation.starts_at)}
              stroke={color}
              strokeWidth={1.5}
              strokeDasharray="2 3"
              strokeOpacity={0.55}
              ifOverflow="extendDomain"
            />
          )
        }
        // Range — translucent shaded band. Still visible in-chart so
        // the user sees the time RANGE, but no label (it's in the
        // margin chip). Opacities slightly toned down vs. Day 4 since
        // the chip now does the framing work.
        return (
          <ReferenceArea
            key={`ann-area-${annotation.id}`}
            x1={toChartXKey(annotation.starts_at)}
            x2={toChartXKey(annotation.ends_at)}
            fill={color}
            fillOpacity={0.10}
            stroke={color}
            strokeOpacity={0.45}
            strokeWidth={1}
            strokeDasharray="3 3"
            ifOverflow="extendDomain"
          />
        )
      })}
    </Fragment>
  )
}

export default ChartAnnotationLayer
