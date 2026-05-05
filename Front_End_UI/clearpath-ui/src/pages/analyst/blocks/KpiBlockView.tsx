import { ArrowUp, ArrowDown, Minus } from 'lucide-react'
import type { KpiBlock } from '../../../types/analystBlocks'
import { ConfidenceChip } from '../ConfidenceChip'
import { PinButton } from '../PinButton'
import { SectionHeader } from './SectionHeader'
import { DrillableValue } from './DrillableValue'
import { CompareToButton } from './CompareToButton'

// Phase 5 Track B2 — parse a "YYYY-MM-DD → YYYY-MM-DD" subtitle (the
// Phase 0 convention emitted by `_date_hint` in app/llm/block_adapters.py)
// into a structured range so the CompareToButton can compute prior windows
// against the actual current window. Returns undefined if the subtitle
// doesn't match the convention — the popover still works, but presets
// shift relative to today instead.
const DATE_RANGE_RE = /(\d{4}-\d{2}-\d{2})\s*(?:→|->|-->)\s*(\d{4}-\d{2}-\d{2})/
function parseSubtitleDateRange(
  subtitle?: string
): { start: string; end: string } | undefined {
  if (!subtitle) return undefined
  const m = DATE_RANGE_RE.exec(subtitle)
  if (!m) return undefined
  return { start: m[1], end: m[2] }
}

export function KpiBlockView({
  block,
  projectId,
  projectName,
  sourceMessageId,
  sourceConversationId,
  onViewPinned,
}: {
  block: KpiBlock
  projectId: number | null
  projectName?: string | null
  sourceMessageId?: number
  sourceConversationId?: number
  onViewPinned?: () => void
}) {
  // Phase 5 Track B2 — parse the date window once per block so each
  // KpiItem's CompareToButton can compute prior windows against it.
  const blockDateRange = parseSubtitleDateRange(block.subtitle)
  return (
    <div className="cla-block" data-block-id={block.block_id}>
      <SectionHeader
        eyebrow="KEY METRICS"
        title={block.title}
        subtitle={block.subtitle}
        rightSlot={
          <PinButton
            block={block}
            projectId={projectId}
            projectName={projectName}
            sourceMessageId={sourceMessageId}
            sourceConversationId={sourceConversationId}
            onViewPinned={onViewPinned}
          />
        }
      />
      <div className="cla-block-body">
        <div className="cla-kpi-grid">
          {block.items.map((item, idx) => (
            <div key={`${item.label}-${idx}`} className="cla-kpi">
              <span className="cla-kpi-label">{item.label}</span>
              {/* Phase 5 Track B2 — hover-revealed compare-to popover.
                  Positioned absolutely in the tile's top-right corner via
                  `.cla-cmp` styling; visibility flips on `.cla-kpi:hover`. */}
              <CompareToButton
                item={item}
                blockDateRange={blockDateRange}
                blockId={block.block_id}
                sourceMessageId={sourceMessageId}
              />
              {/* Phase 5 Track B1 — value drillable. The DrillableValue
                  itself renders the cla-kpi-value styling so the inline
                  ConfidenceChip + click affordance sit together. */}
              <DrillableValue
                className="cla-kpi-value"
                payload={{
                  block_id: block.block_id,
                  message_id: sourceMessageId,
                  value: item.value,
                  label: item.label,
                  format: item.format ?? 'number',
                  source_block_kind: 'kpi',
                }}
              >
                {item.value}
                {item.confidence_reasoning ? (
                  <ConfidenceChip reasoning={item.confidence_reasoning} />
                ) : null}
              </DrillableValue>
              {item.delta ? (
                <DrillableValue
                  className={
                    'cla-kpi-delta ' +
                    (item.delta_direction === 'up'
                      ? 'cla-delta-up'
                      : item.delta_direction === 'down'
                        ? 'cla-delta-down'
                        : 'cla-delta-flat')
                  }
                  payload={{
                    block_id: block.block_id,
                    message_id: sourceMessageId,
                    value: item.delta,
                    label: `${item.label} · delta`,
                    format: item.format ?? 'number',
                    source_block_kind: 'kpi',
                  }}
                >
                  {item.delta_direction === 'up' ? (
                    <ArrowUp size={10} />
                  ) : item.delta_direction === 'down' ? (
                    <ArrowDown size={10} />
                  ) : (
                    <Minus size={10} />
                  )}
                  {item.delta}
                </DrillableValue>
              ) : null}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
