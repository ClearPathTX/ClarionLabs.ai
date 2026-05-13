import { useEffect, useMemo, useRef, useState } from 'react'
import {
  ResponsiveContainer,
  LineChart,
  Line,
  BarChart,
  Bar,
  AreaChart,
  Area,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  Legend,
} from 'recharts'
import type { ChartBlock, DataPointer } from '../../../types/analystBlocks'
import { PinButton } from '../PinButton'
import { SectionHeader } from './SectionHeader'
import { useDrill } from '../DrillContext'
import ChartAnnotationLayer from '../../../components/annotations/ChartAnnotationLayer'
import ChartAnnotationHeaderChips from '../../../components/annotations/ChartAnnotationHeaderChips'
import AnnotationPopover from '../../../components/annotations/AnnotationPopover'
import AnnotationClusterPopover from '../../../components/annotations/AnnotationClusterPopover'
import AnnotationEditorModal from '../../../components/annotations/AnnotationEditorModal'
import AddAnnotationButton from '../../../components/annotations/AddAnnotationButton'
import chartAnnotationsApi, {
  type ChartAnnotation,
} from '../../../services/chartAnnotationsApi'
import { authApi } from '../../../services/authApi'

// Recharts wants rows of `{x, seriesA, seriesB, ...}`. Merge on `x`.
function mergeSeriesByX(block: ChartBlock): Array<Record<string, unknown>> {
  const byX = new Map<string | number, Record<string, unknown>>()
  for (const series of block.series) {
    for (const point of series.data) {
      const key = point.x
      const existing = byX.get(key) ?? { x: key }
      existing[series.name] = point.y
      byX.set(key, existing)
    }
  }
  return Array.from(byX.values()).sort((a, b) => {
    const ax = a.x as string | number
    const bx = b.x as string | number
    return ax < bx ? -1 : ax > bx ? 1 : 0
  })
}

/**
 * Canonical Clarion chart palette. Order encodes semantic priority:
 *   teal   = system / neutral aggregate
 *   blue   = Google Ads
 *   purple = Meta Ads
 *   amber  = warning / caution
 *   green  = healthy / positive
 *   red    = critical / negative
 * Pink/rose is forbidden in charts (reserved for brand mark + AI dot).
 */
const SERIES_COLORS = ['#00c3b4', '#3b82f6', '#a855f7', '#f59e0b', '#10b981', '#d61f1f']

/**
 * Map a series by name to a semantically-correct color when the name is
 * an obvious platform reference. Fall back to positional palette.
 */
function pickSeriesColor(seriesName: string, fallback: string): string {
  const n = seriesName.toLowerCase()
  if (n.includes('google') || n === 'g') return '#3b82f6'
  if (n.includes('meta') || n.includes('facebook') || n === 'm') return '#a855f7'
  if (n.includes('salesforce') || n.includes('sf')) return '#a855f7'
  return fallback
}

/**
 * Phase 8 Track B1 — heuristically infer the chart's platform context
 * from its title so chart annotations can default-scope to the right
 * platform on create. We only detect the three platforms the analyst
 * knows about. v1 doesn't try to detect a specific entity_id — leaving
 * it null tells the server to return cross-entity annotations only.
 */
function inferPlatformFromTitle(title: string | undefined | null): string | null {
  if (!title) return null
  const t = title.toLowerCase()
  if (/\bmeta\b|\bfacebook\b/.test(t)) return 'meta'
  if (/\bgoogle\b|\bgads\b|\bgoogle ads\b/.test(t)) return 'google'
  if (/\bctm\b|\bcalltracking\b|\bcall tracking\b/.test(t)) return 'ctm'
  return null
}

/**
 * Phase 8 Track B1 — derive the chart's [start, end] x-window from the
 * merged series. Series data may be sparse (some y values null), so we
 * scan for the first/last x where ANY series has a non-null y. Falls
 * back to the literal first/last x in the merged data when no rows
 * have a value (which would itself be an empty chart, but defend).
 */
function deriveWindow(
  merged: Array<Record<string, unknown>>,
  seriesNames: string[],
): { start: string; end: string } | null {
  if (merged.length === 0) return null
  const hasValue = (row: Record<string, unknown>): boolean => {
    for (const name of seriesNames) {
      const v = row[name]
      if (v !== null && v !== undefined) return true
    }
    return false
  }
  let firstIdx = -1
  let lastIdx = -1
  for (let i = 0; i < merged.length; i++) {
    if (hasValue(merged[i])) {
      if (firstIdx === -1) firstIdx = i
      lastIdx = i
    }
  }
  if (firstIdx === -1) {
    // No row has any value — fall back to the literal axis edges.
    firstIdx = 0
    lastIdx = merged.length - 1
  }
  const startX = merged[firstIdx]?.x
  const endX = merged[lastIdx]?.x
  if (startX == null || endX == null) return null
  // The window query expects ISO 8601 strings. The chart's x is
  // typically a date string already; we hand it through and let the
  // server parse. Numeric x (e.g. an aggregate index) gets stringified
  // — the server will treat the request as malformed, but charts
  // without date-like x shouldn't have surfaced annotations anyway.
  const toIso = (v: unknown): string => {
    if (typeof v === 'string') {
      // Trust it if it parses; otherwise still pass it through and let
      // the server reject — same behavior as ChartBlockView's x labels.
      const d = new Date(v)
      return Number.isNaN(d.getTime()) ? v : d.toISOString()
    }
    if (typeof v === 'number') return new Date(v).toISOString()
    return String(v)
  }
  return { start: toIso(startX), end: toIso(endX) }
}

export function ChartBlockView({
  block,
  projectId,
  projectName,
  sourceMessageId,
  sourceConversationId,
  onViewPinned,
}: {
  block: ChartBlock
  projectId: number | null
  projectName?: string | null
  sourceMessageId?: number
  sourceConversationId?: number
  onViewPinned?: () => void
}) {
  const merged = useMemo(() => mergeSeriesByX(block), [block])
  const seriesNames = useMemo(() => block.series.map((s) => s.name), [block])
  const eyebrow =
    block.chart_type === 'bar' ? 'BREAKDOWN' : 'TREND'
  const drill = useDrill()

  // ------------------------------------------------------------------
  // Phase 8 Track B1 — chart annotations overlay state.
  // ------------------------------------------------------------------
  const platformDefault = useMemo(
    () => inferPlatformFromTitle(block.title),
    [block.title],
  )
  const chartWindow = useMemo(
    () => deriveWindow(merged, seriesNames),
    [merged, seriesNames],
  )
  const [annotations, setAnnotations] = useState<ChartAnnotation[]>([])
  const [popoverFor, setPopoverFor] = useState<ChartAnnotation | null>(null)
  const [popoverAnchor, setPopoverAnchor] = useState<{ x: number; y: number } | null>(null)
  // Cluster popover state. Mutually exclusive with `popoverFor` — when
  // the user clicks a row in the cluster popover, we close the cluster
  // popover and open the single-annotation popover instead.
  const [clusterFor, setClusterFor] = useState<ChartAnnotation[] | null>(null)
  const [editing, setEditing] = useState<ChartAnnotation | null>(null)
  const [refreshToken, setRefreshToken] = useState(0)
  const chartWrapRef = useRef<HTMLDivElement>(null)

  const currentUserRaw = authApi.getUser()?.id ?? null
  const currentUserId =
    typeof currentUserRaw === 'number'
      ? currentUserRaw
      : currentUserRaw != null
        ? Number(currentUserRaw)
        : null

  useEffect(() => {
    if (!chartWindow) return
    let cancelled = false
    chartAnnotationsApi
      .listForWindow({
        start: chartWindow.start,
        end: chartWindow.end,
        platform: platformDefault,
        // v1 leaves entity_type/entity_id null — server returns
        // cross-entity rows, which is the correct default for a
        // chart-without-entity-context.
      })
      .then((rows) => {
        if (!cancelled) setAnnotations(rows)
      })
      .catch(() => {
        // Annotations are an additive overlay; failure to fetch them
        // must not break the chart. Swallow + leave the layer empty.
        if (!cancelled) setAnnotations([])
      })
    return () => {
      cancelled = true
    }
  }, [chartWindow, platformDefault, refreshToken])

  const handleAnnotationClick = (a: ChartAnnotation) => {
    setClusterFor(null)
    setPopoverFor(a)
    // Anchor the popover at the chart container's right edge so it
    // doesn't trample the click target. A future iteration can
    // capture the SVG event coords; for v1 a fixed corner is fine.
    setPopoverAnchor({ x: 12, y: 12 })
  }

  const handleClusterClick = (cluster: ChartAnnotation[]) => {
    setPopoverFor(null)
    setClusterFor(cluster)
    setPopoverAnchor({ x: 12, y: 12 })
  }

  const handleAnnotationSaved = (_a?: ChartAnnotation) => {
    void _a
    setRefreshToken((n) => n + 1)
  }

  const handleAnnotationDelete = async (a: ChartAnnotation) => {
    try {
      await chartAnnotationsApi.delete(a.id)
      setPopoverFor(null)
      setRefreshToken((n) => n + 1)
    } catch {
      // Keep the popover open so the user can retry; surface error
      // tooling can be added once the rest of the analyst surface
      // adopts a shared error toast wrapper for these flows.
    }
  }

  // Recharts dispatches per-point clicks via the parent chart's onClick.
  // The event carries `activeLabel` (x value) and `activePayload` (an
  // array of { name, value } entries — one per series at that x). We
  // build a DataPointer for the first series with a defined value at
  // that x and fire 'submit' mode so the analyst auto-drills.
  type RechartsClickEvent = {
    activeLabel?: string | number
    activePayload?: Array<{ name?: string; value?: number | string }>
  }
  const handleChartClick = (e: RechartsClickEvent | null | undefined) => {
    if (!e || !e.activePayload || e.activePayload.length === 0) return
    const point = e.activePayload.find(
      (p) => p && p.value !== undefined && p.value !== null
    )
    if (!point) return
    const xLabel = e.activeLabel !== undefined ? String(e.activeLabel) : ''
    const seriesName = point.name ?? 'value'
    const display =
      typeof point.value === 'number'
        ? Number.isInteger(point.value)
          ? point.value.toLocaleString()
          : point.value.toFixed(2)
        : String(point.value)
    const pointer: DataPointer = {
      block_id: block.block_id,
      message_id: sourceMessageId,
      value: display,
      label: xLabel
        ? `${seriesName} · ${xLabel}`
        : seriesName,
      format: 'number',
      entity_name: seriesName,
      source_block_kind: 'chart',
    }
    drill(pointer, 'submit')
  }

  const renderChart = () => {
    const common = {
      data: merged,
      margin: { top: 4, right: 8, left: 8, bottom: 4 },
      onClick: handleChartClick,
    }
    const xAxis = (
      <XAxis
        dataKey="x"
        tick={{ fill: 'rgba(240,246,255,0.42)', fontSize: 10, fontFamily: "'JetBrains Mono', monospace" }}
        axisLine={{ stroke: 'rgba(255,255,255,0.08)' }}
        tickLine={false}
      />
    )
    const yAxis = (
      <YAxis
        tick={{ fill: 'rgba(240,246,255,0.42)', fontSize: 10, fontFamily: "'JetBrains Mono', monospace" }}
        axisLine={{ stroke: 'rgba(255,255,255,0.08)' }}
        tickLine={false}
        width={48}
      />
    )
    const grid = <CartesianGrid stroke="rgba(255,255,255,0.04)" vertical={false} />
    const tooltip = (
      <Tooltip
        contentStyle={{
          background: '#16263d',
          border: '1px solid rgba(255,255,255,0.08)',
          borderRadius: 8,
          fontSize: 12,
          fontFamily: "'Inter', sans-serif",
          color: '#ffffff',
        }}
        labelStyle={{
          color: 'rgba(240,246,255,0.42)',
          fontFamily: "'JetBrains Mono', monospace",
          fontSize: 10,
          letterSpacing: '0.08em',
          textTransform: 'uppercase',
        }}
      />
    )
    const legend =
      seriesNames.length > 1 ? (
        <Legend
          wrapperStyle={{
            fontSize: 11,
            fontFamily: "'Inter', sans-serif",
            color: 'rgba(240,246,255,0.72)',
          }}
        />
      ) : null

    // Phase 8 Track B1 — annotation overlay. Recharts renders
    // ReferenceLine/Area as direct children of the parent chart,
    // and lays them in the order they appear, so we slot them
    // AFTER the grid (so the grid sits underneath) but BEFORE the
    // tooltip (so hover tooltips still paint over the markers).
    const annotationLayer = (
      <ChartAnnotationLayer
        annotations={annotations}
        xKey="x"
        onAnnotationClick={handleAnnotationClick}
        onClusterClick={handleClusterClick}
      />
    )

    if (block.chart_type === 'bar') {
      return (
        <BarChart {...common}>
          {grid}
          {annotationLayer}
          {xAxis}
          {yAxis}
          {tooltip}
          {legend}
          {seriesNames.map((name, i) => {
            const color = pickSeriesColor(
              name,
              block.series[i]?.color ?? SERIES_COLORS[i % SERIES_COLORS.length]
            )
            return <Bar key={name} dataKey={name} fill={color} radius={[3, 3, 0, 0]} />
          })}
        </BarChart>
      )
    }
    if (block.chart_type === 'area') {
      return (
        <AreaChart {...common}>
          {grid}
          {annotationLayer}
          {xAxis}
          {yAxis}
          {tooltip}
          {legend}
          {seriesNames.map((name, i) => {
            const color = pickSeriesColor(
              name,
              block.series[i]?.color ?? SERIES_COLORS[i % SERIES_COLORS.length]
            )
            return (
              <Area
                key={name}
                type="monotone"
                dataKey={name}
                stroke={color}
                fill={color}
                fillOpacity={0.18}
                strokeWidth={1.6}
              />
            )
          })}
        </AreaChart>
      )
    }
    return (
      <LineChart {...common}>
        {grid}
        {annotationLayer}
        {xAxis}
        {yAxis}
        {tooltip}
        {legend}
        {seriesNames.map((name, i) => {
          const color = pickSeriesColor(
            name,
            block.series[i]?.color ?? SERIES_COLORS[i % SERIES_COLORS.length]
          )
          return (
            <Line
              key={name}
              type="monotone"
              dataKey={name}
              stroke={color}
              strokeWidth={1.8}
              dot={false}
            />
          )
        })}
      </LineChart>
    )
  }

  return (
    <div className="cla-block" data-block-id={block.block_id}>
      <SectionHeader
        eyebrow={eyebrow}
        title={block.title}
        subtitle={block.subtitle}
        rightSlot={
          <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
            {/* Day 6 redesign: annotation chips render INLINE in the
                title bar (next to + and pin) rather than in a separate
                strip above the chart, so they don't eat vertical
                space. Overflow pattern: show one chip + "+N" pill
                that opens the cluster popover. */}
            <ChartAnnotationHeaderChips
              annotations={annotations}
              onAnnotationClick={handleAnnotationClick}
              onClusterClick={handleClusterClick}
            />
            <AddAnnotationButton
              chartTitle={block.title}
              startDefault={chartWindow?.start}
              endDefault={chartWindow?.end}
              platformDefault={platformDefault}
              onSaved={handleAnnotationSaved}
            />
            <PinButton
              block={block}
              projectId={projectId}
              projectName={projectName}
              sourceMessageId={sourceMessageId}
              sourceConversationId={sourceConversationId}
              onViewPinned={onViewPinned}
            />
          </div>
        }
      />
      <div className="cla-block-body">
        <div
          className="cla-chart-wrap"
          ref={chartWrapRef}
          style={{ position: 'relative' }}
        >
          <ResponsiveContainer width="100%" height="100%">
            {renderChart()}
          </ResponsiveContainer>
          {popoverFor ? (
            <AnnotationPopover
              annotation={popoverFor}
              currentUserId={currentUserId}
              onClose={() => setPopoverFor(null)}
              onEdit={(a) => {
                setEditing(a)
                setPopoverFor(null)
              }}
              onDelete={handleAnnotationDelete}
              anchor={popoverAnchor ?? undefined}
            />
          ) : null}
          {clusterFor ? (
            <AnnotationClusterPopover
              cluster={clusterFor}
              onClose={() => setClusterFor(null)}
              onPickAnnotation={(a) => {
                // Swap cluster popover for the single-annotation
                // popover so edit/delete flow through the existing
                // auth-gated path.
                setClusterFor(null)
                setPopoverFor(a)
              }}
              anchor={popoverAnchor ?? undefined}
            />
          ) : null}
        </div>
      </div>
      {editing ? (
        <AnnotationEditorModal
          isOpen={true}
          initial={editing}
          onClose={() => setEditing(null)}
          onSaved={(a) => {
            setEditing(null)
            handleAnnotationSaved(a)
          }}
          startDefault={chartWindow?.start}
          endDefault={chartWindow?.end}
          platformDefault={platformDefault}
        />
      ) : null}
    </div>
  )
}
