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
}


/** Build a tiny inline SVG-friendly label component for the
 *  ReferenceLine that draws a small filled circle at the top axis
 *  with the category icon inside. Recharts' `label` accepts a
 *  function that receives a `viewBox` { x, y, width, height } and
 *  must return an SVG element. The render function is typed to
 *  satisfy Recharts' `ImplicitLabelType` overload — its expected
 *  return is `ReactElement<SVGElement>`, so we cast the JSX. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function makeLineLabel(
  annotation: ChartAnnotation,
  onClick: (a: ChartAnnotation) => void,
// eslint-disable-next-line @typescript-eslint/no-explicit-any
): (props: any) => ReactElement<SVGElement> {
  const color = CATEGORY_COLOR[annotation.category] ?? CATEGORY_COLOR.other
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  return ({ viewBox }: any) => {
    const cx = viewBox?.x ?? 0
    const cy = (viewBox?.y ?? 0) + 8
    const node = (
      <g
        style={{ cursor: 'pointer' }}
        onClick={(e) => {
          e.stopPropagation()
          onClick(annotation)
        }}
      >
        <title>{annotation.label}</title>
        <circle cx={cx} cy={cy} r={7} fill={color} stroke="#0b1525" strokeWidth={1.5} />
      </g>
    )
    return node as unknown as ReactElement<SVGElement>
  }
}


/** Build a label component for ReferenceArea that draws a small
 *  category-colored chip at the top of the band with a truncated
 *  label. Clicking opens the popover. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function makeAreaLabel(
  annotation: ChartAnnotation,
  onClick: (a: ChartAnnotation) => void,
// eslint-disable-next-line @typescript-eslint/no-explicit-any
): (props: any) => ReactElement<SVGElement> {
  const color = CATEGORY_COLOR[annotation.category] ?? CATEGORY_COLOR.other
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  return ({ viewBox }: any) => {
    const x = viewBox?.x ?? 0
    const y = viewBox?.y ?? 0
    const w = viewBox?.width ?? 0
    // Center the chip horizontally over the band; clamp width.
    const chipW = Math.min(Math.max(w - 8, 32), 140)
    const chipX = x + (w - chipW) / 2
    const chipY = y + 4
    // Truncate label to roughly fit chip width (rough 6.5px/char).
    const maxChars = Math.max(4, Math.floor(chipW / 6.5))
    const text =
      annotation.label.length > maxChars
        ? `${annotation.label.slice(0, Math.max(1, maxChars - 1))}…`
        : annotation.label
    const node = (
      <g
        style={{ cursor: 'pointer' }}
        onClick={(e) => {
          e.stopPropagation()
          onClick(annotation)
        }}
      >
        <title>{annotation.label}</title>
        <rect
          x={chipX}
          y={chipY}
          width={chipW}
          height={16}
          rx={3}
          ry={3}
          fill={color}
          fillOpacity={0.9}
        />
        <text
          x={chipX + chipW / 2}
          y={chipY + 11}
          textAnchor="middle"
          fontSize={10}
          fontFamily="'Inter', sans-serif"
          fontWeight={600}
          fill="#ffffff"
        >
          {text}
        </text>
      </g>
    )
    return node as unknown as ReactElement<SVGElement>
  }
}


export function ChartAnnotationLayer({
  annotations,
  xKey: _xKey = 'x',
  onAnnotationClick,
}: ChartAnnotationLayerProps): ReactElement | null {
  // _xKey is currently unused but kept in the public API: Recharts
  // matches ReferenceLine `x` against the parent chart's XAxis dataKey
  // automatically, so we don't need to thread it. Keeping the prop
  // documents the assumption and future-proofs against axis renames.
  void _xKey
  if (!annotations || annotations.length === 0) return null

  return (
    <Fragment>
      {annotations.map((annotation) => {
        const color = CATEGORY_COLOR[annotation.category] ?? CATEGORY_COLOR.other
        if (annotation.ends_at == null) {
          // Single point — vertical dotted line.
          return (
            <ReferenceLine
              key={`ann-line-${annotation.id}`}
              x={annotation.starts_at}
              stroke={color}
              strokeWidth={1}
              strokeDasharray="3 3"
              ifOverflow="extendDomain"
              label={makeLineLabel(annotation, onAnnotationClick)}
            />
          )
        }
        // Range — translucent shaded band.
        return (
          <ReferenceArea
            key={`ann-area-${annotation.id}`}
            x1={annotation.starts_at}
            x2={annotation.ends_at}
            fill={color}
            fillOpacity={0.08}
            stroke={color}
            strokeOpacity={0.35}
            strokeWidth={1}
            ifOverflow="extendDomain"
            label={makeAreaLabel(annotation, onAnnotationClick)}
          />
        )
      })}
    </Fragment>
  )
}

export default ChartAnnotationLayer
