/**
 * ChartAnnotationHeaderChips — Phase 8 Day 6 redesign.
 *
 * Replaces the Day 5 ChartAnnotationMarginStrip. Chips now render
 * INLINE in the chart block's title bar (next to the `+` add button
 * and pin button), not in a dedicated row above the chart. Trade-off
 * accepted: we lose the position-encoding ("chip x = annotation date")
 * in exchange for vertical space — the chart no longer compresses
 * when annotations exist.
 *
 * Overflow pattern: show the most recent annotation as a single
 * compact chip. When 2+ annotations exist, also render a "+N" pill
 * to the right. Click the "+N" → open the cluster popover listing
 * every annotation on this chart.
 *
 * Visual treatment: muted (low-saturation surface bg with a colored
 * accent strip on the left). Resting state should feel like a
 * metadata pill, not a primary action. Hover invests the chip with
 * the full category color.
 */
import type { ReactElement } from 'react'
import { useMemo } from 'react'
import { MapPin } from 'lucide-react'
import type { ChartAnnotation } from '../../services/chartAnnotationsApi'
import { CATEGORY_COLOR } from './ChartAnnotationLayer'


export interface ChartAnnotationHeaderChipsProps {
  annotations: ChartAnnotation[]
  onAnnotationClick: (a: ChartAnnotation) => void
  /** Called with ALL annotations on this chart when the user clicks
   *  the "+N" overflow pill. The parent should open the
   *  AnnotationClusterPopover so the user can pick any of them. */
  onClusterClick?: (cluster: ChartAnnotation[]) => void
}


/** Truncate a label to a hard char limit so chips stay narrow in
 *  the header. Hover-tooltip carries the full text. */
function truncate(label: string, max = 18): string {
  if (label.length <= max) return label
  return label.slice(0, max - 1) + '…'
}


export function ChartAnnotationHeaderChips({
  annotations,
  onAnnotationClick,
  onClusterClick,
}: ChartAnnotationHeaderChipsProps): ReactElement | null {
  // Sort newest-first so the visible single chip is the most recent
  // annotation (matches user expectation of "what changed lately").
  const sorted = useMemo(
    () =>
      annotations
        .slice()
        .sort(
          (a, b) =>
            new Date(b.updated_at).getTime() -
            new Date(a.updated_at).getTime(),
        ),
    [annotations],
  )

  if (sorted.length === 0) return null

  const lead = sorted[0]
  const leadColor = CATEGORY_COLOR[lead.category] ?? CATEGORY_COLOR.other
  const overflowCount = sorted.length - 1

  return (
    <div
      className="cla-ann-header-chips"
      role="list"
      aria-label="Chart annotations"
      data-testid="chart-annotation-header-chips"
    >
      <button
        type="button"
        className="cla-ann-headchip"
        style={{ ['--ann-color' as string]: leadColor }}
        onClick={() => onAnnotationClick(lead)}
        title={`${lead.label} — by ${lead.author_name}`}
        role="listitem"
        aria-label={`Annotation: ${lead.label}`}
      >
        <MapPin size={10} aria-hidden />
        <span className="cla-ann-headchip-label">{truncate(lead.label)}</span>
      </button>

      {overflowCount > 0 ? (
        <button
          type="button"
          className="cla-ann-headchip cla-ann-headchip-more"
          onClick={() => {
            if (onClusterClick) onClusterClick(sorted)
            else onAnnotationClick(sorted[0])
          }}
          title={`${overflowCount} more annotation${overflowCount === 1 ? '' : 's'} on this chart`}
          role="listitem"
          aria-label={`Show ${overflowCount} more annotations`}
        >
          +{overflowCount}
        </button>
      ) : null}
    </div>
  )
}

export default ChartAnnotationHeaderChips
