/**
 * ChangeMarkerLayer — vertical markers + hover popover for `meta_ads_change_events`
 * overlaid on a time-series chart (Tier 6 of the change-events linkage plan).
 *
 * Rendered as an SVG <g> *inside* an existing chart's <svg>, sharing the
 * chart's coordinate frame so the markers align with the right x-position.
 * Caller passes the chart's W/H/pad constants + the same `labels` array (ISO
 * date strings) so we can map a marker's day to a pixel position.
 *
 * Density toggle is owned by the chart (not this component) — the chart
 * shows/hides the layer entirely or passes a filter callback.
 *
 * Click on a day's badge deep-links to the Changes tab, pre-filtered to that
 * day's window so the user sees exactly the events behind the marker.
 */
import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Sparkles } from 'lucide-react'
import {
  metaChangeEventsApi,
  type ChangeEventDayBucket,
} from '../../../../services/metaChangeEventsApi'
import type { MetaScope } from '../scope'

export interface ChangeMarkerLayerProps {
  /** Chart's ISO date labels — must match the dates on the chart's x-axis. */
  labels: string[]
  /** Maps array index → pixel x position inside the chart's SVG. */
  xMap: (index: number) => number
  /** Chart's inner top + bottom edges in SVG units (for line drawing). */
  topY: number
  bottomY: number
  /** MetaScope from the dashboard — fetches markers for the same window. */
  scope: MetaScope
  refreshNonce?: number
  /** "all" = render every day with events; "significant" = only days with >0 high-impact;
   *  "off" handled by the parent (the layer just doesn't mount). */
  density?: 'all' | 'significant'
  /** When the layer is hidden, the chart suppresses it via this flag too — we
   *  still mount so the data fetch can be debounced when the user re-enables. */
  visible?: boolean
}

/**
 * Maps a marker's date string → the closest matching index in `labels`.
 * The chart's labels are the insights_daily dates (one per day in the window)
 * and the markers are aggregated by date, so the match is typically exact.
 * Fallback: nearest neighbor by day so an off-by-one in either side stays
 * visually anchored.
 */
function indexForDate(labels: string[], iso: string): number | null {
  if (labels.length === 0) return null
  // Exact hit first (cheap).
  for (let i = 0; i < labels.length; i++) {
    if (labels[i].slice(0, 10) === iso.slice(0, 10)) return i
  }
  // Nearest neighbor — single linear pass since N <= ~365.
  const target = new Date(iso).getTime()
  let bestIdx = 0
  let bestDelta = Infinity
  for (let i = 0; i < labels.length; i++) {
    const d = new Date(labels[i]).getTime()
    if (!Number.isFinite(d)) continue
    const delta = Math.abs(d - target)
    if (delta < bestDelta) {
      bestDelta = delta
      bestIdx = i
    }
  }
  // Only return a match if it's within 1 day of the target; otherwise the
  // marker is outside the chart's range and should be dropped.
  return bestDelta <= 86_400_000 ? bestIdx : null
}

export const ChangeMarkerLayer = ({
  labels,
  xMap,
  topY,
  bottomY,
  scope,
  refreshNonce,
  density = 'significant',
  visible = true,
}: ChangeMarkerLayerProps) => {
  const navigate = useNavigate()
  const [buckets, setBuckets] = useState<ChangeEventDayBucket[]>([])
  const [hoverDate, setHoverDate] = useState<string | null>(null)

  useEffect(() => {
    if (!visible) return
    let cancelled = false
    metaChangeEventsApi
      .summary({ ...scope })
      .then((s) => { if (!cancelled) setBuckets(s.by_day) })
      .catch(() => {})
    return () => { cancelled = true }
  }, [scope, refreshNonce, visible])

  const placed = useMemo(() => {
    if (!visible) return []
    return buckets
      .filter((b) => (density === 'significant' ? b.high_count > 0 : b.count > 0))
      .map((b) => {
        const idx = indexForDate(labels, b.date)
        if (idx == null) return null
        return { bucket: b, x: xMap(idx) }
      })
      .filter((m): m is { bucket: ChangeEventDayBucket; x: number } => m != null)
  }, [buckets, density, labels, xMap, visible])

  if (!visible || placed.length === 0) return null

  const openInChangesTab = (date: string) => {
    // Open the Changes tab pre-filtered to this single day's window.
    // start_date/end_date are honored by the change-events backend; we mirror
    // the dashboard's existing custom-range URL contract.
    const params = new URLSearchParams()
    params.set('tab', 'changes')
    params.set('range', 'custom')
    params.set('start_date', date)
    params.set('end_date', date)
    if (scope.account_id) params.set('account_id', scope.account_id)
    navigate(`/meta-dashboard?${params.toString()}`)
  }

  const hoverBucket = hoverDate
    ? placed.find((p) => p.bucket.date === hoverDate)
    : null

  return (
    <g className="mc-marker-layer">
      {placed.map(({ bucket, x }) => {
        const isHigh = bucket.high_count > 0
        const stroke = isHigh ? '#dc2626' : '#5b8def'
        return (
          <g
            key={bucket.date}
            onMouseEnter={() => setHoverDate(bucket.date)}
            onMouseLeave={() => setHoverDate(null)}
            onClick={() => openInChangesTab(bucket.date)}
            style={{ cursor: 'pointer' }}
          >
            {/* Vertical guide line — subtle, only on hover */}
            <line
              x1={x}
              x2={x}
              y1={topY}
              y2={bottomY}
              stroke={stroke}
              strokeWidth={hoverDate === bucket.date ? 1.5 : 0.8}
              strokeDasharray="2 3"
              opacity={hoverDate === bucket.date ? 0.55 : 0.25}
            />
            {/* Marker disc on the top axis with the count badge */}
            <circle
              cx={x}
              cy={topY - 8}
              r={hoverDate === bucket.date ? 8 : 6}
              fill={stroke}
              stroke="#0a0e14"
              strokeWidth={1.5}
            />
            <text
              x={x}
              y={topY - 5}
              fill="#fff"
              fontSize={9}
              fontWeight={700}
              textAnchor="middle"
              style={{ pointerEvents: 'none' }}
            >
              {bucket.count}
            </text>
            {/* Invisible larger hit target — circle alone is too small to grab */}
            <circle cx={x} cy={topY - 8} r={14} fill="transparent" />
          </g>
        )
      })}

      {/* Hover popover — rendered as a foreignObject so we get HTML layout
          inside the SVG without a parent positioning wrapper. */}
      {hoverBucket && (
        <foreignObject
          x={Math.min(hoverBucket.x + 12, Math.max(0, xMap(labels.length - 1) - 180))}
          y={topY - 4}
          width={200}
          height={92}
          style={{ pointerEvents: 'none' }}
        >
          <div
            style={{
              background: 'rgba(10, 14, 20, 0.96)',
              border: '1px solid rgba(91, 141, 239, 0.45)',
              borderRadius: 6,
              padding: '6px 9px',
              color: '#e5e7eb',
              fontSize: 11,
              lineHeight: 1.45,
              fontFamily: 'system-ui, sans-serif',
            }}
          >
            <div style={{ fontWeight: 700, marginBottom: 2 }}>
              {new Date(hoverBucket.bucket.date).toLocaleDateString(undefined, {
                weekday: 'short',
                month: 'short',
                day: 'numeric',
              })}
            </div>
            <div style={{ color: '#9ca3af' }}>
              {hoverBucket.bucket.count} change
              {hoverBucket.bucket.count === 1 ? '' : 's'}
              {hoverBucket.bucket.high_count > 0 && (
                <>
                  {' · '}
                  <span
                    style={{
                      color: '#fca5a5',
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 3,
                    }}
                  >
                    <Sparkles size={9} /> {hoverBucket.bucket.high_count} high-impact
                  </span>
                </>
              )}
            </div>
            <div style={{ marginTop: 4, color: '#5b8def', fontSize: 10 }}>
              Click to view in Changes tab →
            </div>
          </div>
        </foreignObject>
      )}
    </g>
  )
}
